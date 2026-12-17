"""Adapter for the synthetic SQLite backend; order and condition are checked upstream."""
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

    def exists(self, order_id, item_id):
        with closing(contract.connect(str(self.path))) as conn:
            return conn.execute(
                "SELECT 1 FROM returns WHERE order_id = ? AND line_id = ?",
                (order_id, item_id),
            ).fetchone() is not None

    def issue(self, order, item, reason):
        with closing(contract.connect(str(self.path))) as conn:
            quote = contract.issue_quote(
                conn, self._clock, **self._binding(order, item, reason),
                category=item["category"],
                delivery_date=date.fromisoformat(order["delivery_date"]),
                policy_today=self.policy_today,
            )
        return quote.token

    def commit(self, token, order, item, reason):
        try:
            with closing(contract.connect(str(self.path))) as conn:
                return contract.confirm(conn, self._clock, token=token,
                                        **self._binding(order, item, reason))
        except contract.Refused:
            return None
