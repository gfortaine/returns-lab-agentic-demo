"""Persisted return confirmation contract (Python stdlib + SQLite only).

A quote binds a verified owner, market, order, line and exact reason for a
finite period. Only a separate, explicit confirmation of a live quote creates
a return. SQLite enforces at most one return per purchase line; a matching
retry with the committed token replays the original receipt.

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
_CATEGORY_SLUG = re.compile(r"[a-z][a-z0-9_]*")

Clock = Callable[[], datetime]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes (
    token      TEXT PRIMARY KEY,
    owner_id   TEXT NOT NULL,
    market     TEXT NOT NULL,
    order_id   TEXT NOT NULL,
    line_id    TEXT NOT NULL,
    reason     TEXT NOT NULL,
    issued_at  TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS returns (
    return_id    TEXT PRIMARY KEY,
    token        TEXT NOT NULL UNIQUE REFERENCES quotes(token),
    owner_id     TEXT NOT NULL,
    market       TEXT NOT NULL,
    order_id     TEXT NOT NULL,
    line_id      TEXT NOT NULL,
    reason       TEXT NOT NULL,
    committed_at TEXT NOT NULL,
    UNIQUE (market, order_id, line_id)
);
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
    """Open a connection with explicit transaction control and the schema."""
    conn = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(_SCHEMA)
    return conn


def _now_utc(clock: Clock) -> datetime:
    now = clock()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("clock must return an aware datetime")
    return now.astimezone(timezone.utc)


def _nonempty(*values: object) -> bool:
    return all(isinstance(v, str) and v != "" for v in values)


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
) -> Quote:
    """Persist a quote for an eligible line. Creates no return."""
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
    try:
        conn.execute(
            "INSERT INTO quotes (token, owner_id, market, order_id, line_id, reason,"
            " issued_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (token, owner_id, market, order_id, line_id, reason, now.isoformat(), expires_at),
        )
    except sqlite3.IntegrityError:
        raise Refused() from None
    return Quote(token=token, expires_at=expires_at)


_RECEIPT_COLUMNS = (
    "return_id, token, owner_id, market, order_id, line_id, reason, committed_at"
)


def _confirm_locked(
    conn: sqlite3.Connection, clock: Clock, token: str, binding: tuple
) -> Receipt:
    row = conn.execute(
        "SELECT owner_id, market, order_id, line_id, reason, expires_at"
        " FROM quotes WHERE token = ?",
        (token,),
    ).fetchone()
    if row is None or tuple(row[:5]) != binding:
        raise Refused()

    committed = conn.execute(
        f"SELECT {_RECEIPT_COLUMNS} FROM returns WHERE token = ?", (token,)
    ).fetchone()
    if committed is not None:
        return Receipt(*committed)

    now = _now_utc(clock)
    if now >= datetime.fromisoformat(row[5]):
        raise Refused()

    owner_id, market, order_id, line_id, reason = binding
    return_id = "ret_" + hashlib.sha256(
        json.dumps([market, order_id, line_id]).encode("utf-8")
    ).hexdigest()[:24]
    receipt = Receipt(
        return_id, token, owner_id, market, order_id, line_id, reason, now.isoformat()
    )
    try:
        conn.execute(
            f"INSERT INTO returns ({_RECEIPT_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                receipt.return_id, receipt.token, receipt.owner_id, receipt.market,
                receipt.order_id, receipt.line_id, receipt.reason, receipt.committed_at,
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
) -> Receipt:
    """Explicitly confirm a quote; replays the original receipt on retry."""
    if verified is not True or not isinstance(token, str) or token == "":
        raise Refused()
    binding = (owner_id, market, order_id, line_id, reason)
    # BEGIN IMMEDIATE takes the write lock up front, serialising decisions
    # across connections; UNIQUE constraints are the final guard.
    conn.execute("BEGIN IMMEDIATE")
    try:
        receipt = _confirm_locked(conn, clock, token, binding)
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return receipt


def count_returns(
    conn: sqlite3.Connection,
    market: Optional[str] = None,
    order_id: Optional[str] = None,
    line_id: Optional[str] = None,
) -> int:
    if market is None:
        return conn.execute("SELECT COUNT(*) FROM returns").fetchone()[0]
    return conn.execute(
        "SELECT COUNT(*) FROM returns WHERE market = ? AND order_id = ? AND line_id = ?",
        (market, order_id, line_id),
    ).fetchone()[0]
