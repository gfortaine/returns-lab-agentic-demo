"""Persisted return confirmation contract (Python stdlib + SQLite only).

A quote binds a verified owner, market, order, line and exact reason for a
finite period. Only a separate, explicit confirmation of a live quote creates
a return. SQLite enforces at most one return per purchase line; a matching
retry with the committed token replays the original receipt.

The default empty scope is the permanent global ledger. For synthetic guided
runs only, callers can supply a private, server-generated secrets.token_urlsafe(24)
scope. Each scope has independent purchase-line slots, and the same scope is
required to confirm or replay a quote. Scoped receipts are replayable for 30
minutes from commit, even after the quote expires. Quote issuance sweeps expired
receipts and expired quotes without a retained receipt at most once per minute
per database. Global rows are never swept.

The caller checks delivered status and collects explicit condition attestation
before quoting. Eligibility uses the shared fictional UTC calendar policy.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from returns_policy import MARKETS, exclusion

PUBLIC_ERROR = "The return request could not be completed."
QUOTE_TTL = timedelta(minutes=5)
SCOPED_RECEIPT_TTL = timedelta(minutes=30)
_SWEEP_INTERVAL = timedelta(minutes=1)
_CATEGORY_SLUG = re.compile(r"[a-z][a-z0-9_]*")
_SESSION_SCOPE = re.compile(r"[A-Za-z0-9_-]{32}")

Clock = Callable[[], datetime]

_RECEIPT_COLUMNS = (
    "return_id, token, owner_id, market, order_id, line_id, reason, committed_at"
)
_QUOTES_SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes (
    token      TEXT PRIMARY KEY,
    owner_id   TEXT NOT NULL,
    market     TEXT NOT NULL,
    order_id   TEXT NOT NULL,
    line_id    TEXT NOT NULL,
    reason     TEXT NOT NULL,
    issued_at  TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    scope      TEXT NOT NULL DEFAULT ''
)
"""
_RETURNS_SCHEMA = """
CREATE TABLE IF NOT EXISTS returns (
    return_id    TEXT PRIMARY KEY,
    token        TEXT NOT NULL UNIQUE REFERENCES quotes(token),
    owner_id     TEXT NOT NULL,
    market       TEXT NOT NULL,
    order_id     TEXT NOT NULL,
    line_id      TEXT NOT NULL,
    reason       TEXT NOT NULL,
    committed_at TEXT NOT NULL,
    scope        TEXT NOT NULL DEFAULT '',
    UNIQUE (scope, market, order_id, line_id)
)
"""


class Refused(Exception):
    """Single non-disclosing refusal for every expected failure."""

    def __init__(self) -> None:
        super().__init__(PUBLIC_ERROR)


@dataclass(frozen=True)
class Quote:
    token: str
    expires_at: str


@dataclass(frozen=True)
class Receipt:
    return_id: str
    token: str
    owner_id: str
    market: str
    order_id: str
    line_id: str
    reason: str
    committed_at: str


def connect(path: str, timeout: float = 30.0) -> sqlite3.Connection:
    """Open a connection, atomically upgrading legacy global-only stores."""
    conn = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if not _schema_ready(conn):
            conn.execute("BEGIN IMMEDIATE")
            with conn:
                if not _schema_ready(conn):
                    _initialize_schema(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _schema_ready(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'scoped_cleanup'"
    ).fetchone() is not None


def _initialize_schema(conn: sqlite3.Connection) -> None:
    conn.execute(_QUOTES_SCHEMA)
    if not any(row[1] == "scope" for row in conn.execute("PRAGMA table_info(quotes)")):
        conn.execute("ALTER TABLE quotes ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
    conn.execute(_RETURNS_SCHEMA)
    if not any(row[1] == "scope" for row in conn.execute("PRAGMA table_info(returns)")):
        # SQLite cannot replace the legacy uniqueness constraint in place.
        conn.execute("ALTER TABLE returns RENAME TO legacy_returns")
        conn.execute(_RETURNS_SCHEMA)
        conn.execute(
            f"INSERT INTO returns ({_RECEIPT_COLUMNS})"
            f" SELECT {_RECEIPT_COLUMNS} FROM legacy_returns"
        )
        conn.execute("DROP TABLE legacy_returns")
    conn.execute("CREATE INDEX returns_scope_lookup ON returns (scope, order_id, line_id)")
    conn.execute(
        "CREATE INDEX scoped_returns_committed ON returns (committed_at) WHERE scope <> ''"
    )
    conn.execute(
        "CREATE INDEX scoped_quotes_expiry ON quotes (expires_at) WHERE scope <> ''"
    )
    conn.execute(
        "CREATE TABLE scoped_cleanup (id INTEGER PRIMARY KEY CHECK (id = 1),"
        " next_sweep_at TEXT NOT NULL)"
    )


def _now_utc(clock: Clock) -> datetime:
    now = clock()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("clock must return an aware datetime")
    return now.astimezone(timezone.utc)


def _nonempty(*values: object) -> bool:
    return all(isinstance(v, str) and v != "" for v in values)


def validate_scope(scope: str) -> None:
    """Require the empty default or the format of secrets.token_urlsafe(24)."""
    if not isinstance(scope, str) or (scope != "" and _SESSION_SCOPE.fullmatch(scope) is None):
        raise Refused()


def _sweep_scoped_locked(conn: sqlite3.Connection, now: datetime) -> None:
    claim = conn.execute(
        "INSERT INTO scoped_cleanup (id, next_sweep_at) VALUES (1, ?)"
        " ON CONFLICT (id) DO UPDATE SET next_sweep_at = excluded.next_sweep_at"
        " WHERE next_sweep_at <= ?",
        ((now + _SWEEP_INTERVAL).isoformat(), now.isoformat()),
    )
    if not claim.rowcount:
        return
    conn.execute(
        "DELETE FROM returns WHERE scope <> '' AND committed_at <= ?",
        ((now - SCOPED_RECEIPT_TTL).isoformat(),),
    )
    conn.execute(
        "DELETE FROM quotes WHERE scope <> '' AND expires_at <= ?"
        " AND NOT EXISTS (SELECT 1 FROM returns WHERE returns.token = quotes.token)",
        (now.isoformat(),),
    )


def issue_quote(
    conn: sqlite3.Connection,
    clock: Clock,
    *,
    owner_id: str,
    verified: bool,
    market: str,
    order_id: str,
    line_id: str,
    reason: str,
    category: str,
    delivery_date: date,
    policy_today: Optional[date] = None,
    token_factory: Optional[Callable[[], str]] = None,
    scope: str = "",
) -> Quote:
    """Persist a quote for an eligible line, bound to the optional run scope."""
    validate_scope(scope)
    if verified is not True or market not in MARKETS:
        raise Refused()
    if not _nonempty(owner_id, order_id, line_id, reason):
        raise Refused()
    if not isinstance(category, str) or _CATEGORY_SLUG.fullmatch(category) is None:
        raise Refused()
    # datetime subclasses date; require a plain calendar date.
    if type(delivery_date) is not date:
        raise Refused()
    now = _now_utc(clock)
    # The fixture date is supplied by the server, never by an HTTP client.
    # Quote expiry and committed-at timestamps still use the real injected clock.
    if policy_today is not None and type(policy_today) is not date:
        raise Refused()
    if exclusion(market, category, delivery_date, policy_today or now.date()):
        raise Refused()
    token = (token_factory or (lambda: secrets.token_urlsafe(24)))()
    expires_at = (now + QUOTE_TTL).isoformat()
    conn.execute("BEGIN IMMEDIATE")
    try:
        with conn:
            _sweep_scoped_locked(conn, now)
            conn.execute(
                "INSERT INTO quotes (token, owner_id, market, order_id, line_id, reason,"
                " issued_at, expires_at, scope) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (token, owner_id, market, order_id, line_id, reason, now.isoformat(),
                 expires_at, scope),
            )
    except sqlite3.IntegrityError:
        raise Refused() from None
    return Quote(token=token, expires_at=expires_at)


def _confirm_locked(
    conn: sqlite3.Connection, clock: Clock, token: str, binding: tuple
) -> Receipt:
    row = conn.execute(
        "SELECT owner_id, market, order_id, line_id, reason, scope, expires_at"
        " FROM quotes WHERE token = ?",
        (token,),
    ).fetchone()
    if row is None or tuple(row[:6]) != binding:
        raise Refused()

    owner_id, market, order_id, line_id, reason, scope = binding
    committed = conn.execute(
        f"SELECT {_RECEIPT_COLUMNS} FROM returns WHERE token = ?", (token,)
    ).fetchone()
    if committed is not None:
        receipt = Receipt(*committed)
        if scope:
            expires_at = datetime.fromisoformat(receipt.committed_at) + SCOPED_RECEIPT_TTL
            if _now_utc(clock) >= expires_at:
                raise Refused()
        return receipt

    now = _now_utc(clock)
    if now >= datetime.fromisoformat(row[6]):
        raise Refused()

    slot = (market, order_id, line_id)
    if scope:
        # The indexed slot can be reused at the TTL boundary between sweeps.
        conn.execute(
            "DELETE FROM returns WHERE scope = ? AND market = ? AND order_id = ?"
            " AND line_id = ? AND committed_at <= ?",
            (scope, *slot, (now - SCOPED_RECEIPT_TTL).isoformat()),
        )
    identity = (scope, *slot) if scope else slot
    return_id = "ret_" + hashlib.sha256(json.dumps(identity).encode("utf-8")).hexdigest()[:24]
    receipt = Receipt(
        return_id, token, owner_id, market, order_id, line_id, reason, now.isoformat()
    )
    try:
        conn.execute(
            f"INSERT INTO returns ({_RECEIPT_COLUMNS}, scope) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                receipt.return_id, receipt.token, receipt.owner_id, receipt.market,
                receipt.order_id, receipt.line_id, receipt.reason, receipt.committed_at, scope,
            ),
        )
    except sqlite3.IntegrityError:
        # Another quote already committed a return for this purchase line.
        raise Refused() from None
    return receipt


def confirm(
    conn: sqlite3.Connection,
    clock: Clock,
    *,
    token: str,
    owner_id: str,
    verified: bool,
    market: str,
    order_id: str,
    line_id: str,
    reason: str,
    scope: str = "",
) -> Receipt:
    """Confirm a live quote, or replay a retained receipt with the exact binding."""
    validate_scope(scope)
    if verified is not True or not isinstance(token, str) or token == "":
        raise Refused()
    binding = (owner_id, market, order_id, line_id, reason, scope)
    # BEGIN IMMEDIATE takes the write lock up front, serialising decisions
    # across connections; UNIQUE constraints are the final guard.
    conn.execute("BEGIN IMMEDIATE")
    with conn:
        return _confirm_locked(conn, clock, token, binding)


def count_returns(
    conn: sqlite3.Connection,
    market: Optional[str] = None,
    order_id: Optional[str] = None,
    line_id: Optional[str] = None,
) -> int:
    """Count stored rows across all scopes, including any not yet swept."""
    if market is None:
        return conn.execute("SELECT COUNT(*) FROM returns").fetchone()[0]
    return conn.execute(
        "SELECT COUNT(*) FROM returns WHERE market = ? AND order_id = ? AND line_id = ?",
        (market, order_id, line_id),
    ).fetchone()[0]
