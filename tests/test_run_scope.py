from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from factory import confirmation_contract as contract
from factory.storage import SqliteConfirmation


class RunScopeTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        self.path = Path(scratch) / "runs.sqlite3"
        self.start = self.now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        self.scope, self.other = (secrets.token_urlsafe(24) for _ in range(2))
        self.order = dict(order_id="LAB-ORDER", market="NORTH", delivery_date="2026-01-02")
        self.item = dict(item_id="LAB-LINE", category="furniture")
        self.reason = "Does not fit"
        self.binding = dict(
            owner_id="LAB-ORDER", verified=True, market="NORTH",
            order_id="LAB-ORDER", line_id="LAB-LINE", reason=self.reason,
        )
        self.enterContext(patch.object(SqliteConfirmation, "_clock", lambda _: self.now))

    def store(self):
        return SqliteConfirmation(self.path, self.start.date())

    def issue(self, conn, **kwargs):
        return contract.issue_quote(
            conn, lambda: self.now, **self.binding, category=self.item["category"],
            delivery_date=self.start.date(), **kwargs,
        ).token

    def test_adapter_isolates_runs_without_changing_global_uniqueness(self):
        store = self.store()
        args = self.order, self.item, self.reason
        ids = self.order["order_id"], self.item["item_id"]
        scoped = store.issue(*args, scope=self.scope)
        self.assertIsNone(store.commit(scoped, *args))
        self.assertIsNone(store.commit(scoped, *args, scope=self.other))
        first = store.commit(scoped, *args, scope=self.scope)
        self.assertIsNotNone(first)
        self.assertTrue(store.exists(*ids, scope=self.scope))
        self.assertFalse(store.exists(*ids, scope=self.other))
        self.assertFalse(store.exists(*ids))

        reopened = self.store()
        self.assertEqual(reopened.commit(scoped, *args, scope=self.scope), first)
        self.assertIsNone(reopened.commit(scoped, *args, scope=self.other))
        self.assertIsNone(reopened.commit(scoped, self.order, self.item, "Other",
                                          scope=self.scope))
        duplicate = reopened.issue(*args, scope=self.scope)
        self.assertIsNone(reopened.commit(duplicate, *args, scope=self.scope))
        coast_args = dict(self.order, market="COAST"), self.item, self.reason
        coast = reopened.commit(reopened.issue(*coast_args, scope=self.scope),
                                *coast_args, scope=self.scope)
        second = reopened.commit(reopened.issue(*args, scope=self.other),
                                 *args, scope=self.other)
        global_token = reopened.issue(*args)
        self.assertIsNone(reopened.commit(global_token, *args, scope=self.scope))
        global_receipt = reopened.commit(global_token, *args)
        self.assertEqual(len({r.return_id for r in (first, coast, second, global_receipt)}), 4)
        self.assertTrue(reopened.exists(*ids))
        self.assertIsNone(reopened.commit(reopened.issue(*args), *args))

    def test_malformed_scopes_refuse_without_writing(self):
        store = self.store()
        args = self.order, self.item, self.reason
        token = store.issue(*args)
        with closing(contract.connect(str(self.path))) as conn:
            for scope in ("short", "a" * 33, "a" * 31 + "=", "a" * 31 + "\n", None):
                with self.subTest(scope=scope):
                    with self.assertRaises(contract.Refused):
                        store.exists(self.order["order_id"], self.item["item_id"], scope=scope)
                    with self.assertRaises(contract.Refused):
                        self.issue(conn, scope=scope)
                    with self.assertRaises(contract.Refused):
                        contract.confirm(conn, lambda: self.now, token=token,
                                         **self.binding, scope=scope)
                    self.assertIsNone(store.commit(token, *args, scope=scope))
            self.assertEqual(conn.execute("SELECT token FROM quotes").fetchall(), [(token,)])
            self.assertEqual(contract.count_returns(conn), 0)

    def test_concurrent_quotes_compete_for_one_scoped_slot(self):
        with closing(contract.connect(str(self.path))) as conn:
            tokens = [self.issue(conn, scope=self.scope) for _ in range(2)]
        ready = Barrier(2, timeout=5)

        def commit(token):
            with closing(contract.connect(str(self.path))) as conn:
                ready.wait()
                try:
                    return contract.confirm(conn, lambda: self.now, token=token,
                                            **self.binding, scope=self.scope)
                except contract.Refused:
                    return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(commit, tokens))
        self.assertEqual(sum(receipt is not None for receipt in receipts), 1)

    def test_scoped_cleanup_uses_commit_time_and_never_removes_global_rows(self):
        store = self.store()
        args = self.order, self.item, self.reason
        with closing(contract.connect(str(self.path))) as conn:
            global_orphan = self.issue(conn)
            scoped_orphan = self.issue(conn, scope=self.other)
            scoped_token = self.issue(conn, scope=self.scope)
            global_token = self.issue(conn)
            self.now += timedelta(minutes=4)
            global_receipt = store.commit(global_token, *args)
            scoped_receipt = store.commit(scoped_token, *args, scope=self.scope)
            self.assertIsNotNone(scoped_receipt)

            self.now = self.start + timedelta(minutes=30)
            self.issue(conn)
            tokens = {row[0] for row in conn.execute("SELECT token FROM quotes")}
            self.assertIn(global_orphan, tokens)
            self.assertNotIn(scoped_orphan, tokens)
            self.assertIn(scoped_token, tokens)
            self.assertEqual(store.commit(scoped_token, *args, scope=self.scope), scoped_receipt)

            self.now = self.start + timedelta(minutes=34)
            self.issue(conn, scope=self.other)
            self.assertIsNone(store.commit(scoped_token, *args, scope=self.scope))
            self.assertFalse(store.exists(self.order["order_id"], self.item["item_id"],
                                          scope=self.scope))
            self.assertEqual(conn.execute("SELECT token FROM returns").fetchall(), [(global_token,)])
            self.assertIsNone(conn.execute("SELECT 1 FROM quotes WHERE token = ?",
                                           (scoped_token,)).fetchone())
            self.assertIsNotNone(conn.execute("SELECT 1 FROM quotes WHERE token = ?",
                                             (global_orphan,)).fetchone())
            self.assertEqual(store.commit(global_token, *args), global_receipt)
            self.assertIsNone(store.commit(global_orphan, *args))
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_sweep_is_rate_limited_across_connections_and_rolls_back_with_issue(self):
        with closing(contract.connect(str(self.path))) as conn:
            expired = self.issue(conn, scope=self.scope)
            self.now += contract.QUOTE_TTL - timedelta(seconds=1)
            kept = self.issue(conn)
        with closing(contract.connect(str(self.path))) as conn:
            self.now += timedelta(seconds=1)
            self.issue(conn, scope=self.other)
            self.assertIn((expired,), conn.execute("SELECT token FROM quotes").fetchall())

            self.now += timedelta(seconds=59)
            with self.assertRaises(contract.Refused):
                self.issue(conn, token_factory=lambda: kept)
            self.assertIn((expired,), conn.execute("SELECT token FROM quotes").fetchall())
            self.issue(conn)
            self.assertNotIn((expired,), conn.execute("SELECT token FROM quotes").fetchall())

    def test_expired_scoped_receipt_cannot_replay_between_sweeps(self):
        store = self.store()
        args = self.order, self.item, self.reason
        ids = self.order["order_id"], self.item["item_id"]
        old = store.issue(*args, scope=self.scope)
        first = store.commit(old, *args, scope=self.scope)
        self.assertIsNotNone(first)
        self.now += contract.SCOPED_RECEIPT_TTL - timedelta(seconds=1)
        current = store.issue(*args, scope=self.scope)
        self.assertEqual(store.commit(old, *args, scope=self.scope), first)
        self.assertIsNone(store.commit(current, *args, scope=self.scope))

        self.now += timedelta(seconds=1)
        self.assertIsNone(store.commit(old, *args, scope=self.scope))
        self.assertFalse(store.exists(*ids, scope=self.scope))
        self.assertIsNotNone(store.commit(current, *args, scope=self.scope))
        self.assertTrue(store.exists(*ids, scope=self.scope))

    def test_legacy_database_preserves_quotes_receipts_and_global_slots(self):
        with closing(sqlite3.connect(self.path)) as legacy, legacy:
            legacy.executescript("""
                CREATE TABLE quotes (
                    token TEXT PRIMARY KEY, owner_id TEXT NOT NULL, market TEXT NOT NULL,
                    order_id TEXT NOT NULL, line_id TEXT NOT NULL, reason TEXT NOT NULL,
                    issued_at TEXT NOT NULL, expires_at TEXT NOT NULL
                );
                CREATE TABLE returns (
                    return_id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE REFERENCES quotes(token),
                    owner_id TEXT NOT NULL, market TEXT NOT NULL, order_id TEXT NOT NULL,
                    line_id TEXT NOT NULL, reason TEXT NOT NULL, committed_at TEXT NOT NULL,
                    UNIQUE (market, order_id, line_id)
                );
                """)
            values = ("LAB-ORDER", "NORTH", "LAB-ORDER", "LAB-LINE", self.reason)
            for token, line_id in (("legacy-committed", "LAB-LINE"), ("legacy-live", "LAB-LINE-2")):
                legacy.execute("INSERT INTO quotes VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                    token, *values[:3], line_id, self.reason, self.start.isoformat(),
                    (self.start + contract.QUOTE_TTL).isoformat(),
                ))
            legacy.execute("INSERT INTO returns VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           ("ret_legacy", "legacy-committed", *values, self.start.isoformat()))

        store = self.store()
        args = self.order, self.item, self.reason
        self.assertTrue(store.exists("LAB-ORDER", "LAB-LINE"))
        self.assertEqual(store.commit("legacy-committed", *args).return_id, "ret_legacy")
        self.assertIsNone(store.commit(store.issue(*args), *args))
        self.assertIsNotNone(store.commit(store.issue(*args, scope=self.scope),
                                          *args, scope=self.scope))
        second_line = dict(self.item, item_id="LAB-LINE-2")
        self.assertIsNotNone(store.commit("legacy-live", self.order, second_line, self.reason))
        with closing(contract.connect(str(self.path))) as conn:
            self.assertEqual(contract.count_returns(conn), 3)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
