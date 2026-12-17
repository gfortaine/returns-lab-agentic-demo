"""Synthetic SQLite backend; order and condition are checked upstream.

Omit scope for the permanent global ledger. For a guided synthetic run, pass
the same private secrets.token_urlsafe(24) value to exists, issue and commit.
"""
from contextlib import closing
from datetime import date, datetime, timezone

from . import confirmation_contract as contract


class SqliteConfirmation:
    def __init__(self, path, policy_today):
        if path.suffix not in {".sqlite", ".sqlite3", ".db"}:
            raise ValueError("use a separate .sqlite3 return store")
        self.path = path
        self.policy_today = policy_today
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(contract.connect(str(path))):
            pass

    @staticmethod
    def _clock():
        return datetime.now(timezone.utc)

    @staticmethod
    def _binding(order, item, reason):
        return dict(owner_id=order["order_id"], verified=True, market=order["market"],
                    order_id=order["order_id"], line_id=item["item_id"], reason=reason)

    def exists(self, order_id, item_id, *, scope=""):
        """Check for a live receipt in the given scope only, across markets."""
        contract.validate_scope(scope)
        sql = "SELECT 1 FROM returns WHERE scope = ? AND order_id = ? AND line_id = ?"
        params = (scope, order_id, item_id)
        if scope:
            sql += " AND committed_at > ?"
            params += ((self._clock() - contract.SCOPED_RECEIPT_TTL).isoformat(),)
        with closing(contract.connect(str(self.path))) as conn:
            return conn.execute(sql, params).fetchone() is not None

    def issue(self, order, item, reason, *, scope=""):
        """Return the token for a quote bound to this scope."""
        with closing(contract.connect(str(self.path))) as conn:
            quote = contract.issue_quote(
                conn, self._clock, **self._binding(order, item, reason),
                category=item["category"],
                delivery_date=date.fromisoformat(order["delivery_date"]),
                policy_today=self.policy_today,
                scope=scope,
            )
        return quote.token

    def commit(self, token, order, item, reason, *, scope=""):
        """Return a receipt on confirmation or exact replay, or None on refusal."""
        try:
            with closing(contract.connect(str(self.path))) as conn:
                return contract.confirm(conn, self._clock, token=token,
                                        scope=scope, **self._binding(order, item, reason))
        except contract.Refused:
            return None
