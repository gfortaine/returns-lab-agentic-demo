from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory.confirmation_contract import connect
from returns_agent import Agent, ROOT


ORDER = "LAB-NORTH-7101"
ITEM = "N7101-A"
REASON = "It’s too small for me."


class GuidedScopeTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        self.path = Path(scratch) / "returns.sqlite3"
        self.agent = Agent(ROOT / "data/orders.json", self.path, model=None)

    def start(self):
        started = self.agent.turn(action="start", value=ORDER, locale="en")
        self.assertEqual(started["stage"], "item")
        return started["session"]

    def quote(self, sid):
        self.assertEqual(self.agent.turn(sid, action="item", value=ITEM)["stage"], "reason")
        self.assertEqual(self.agent.turn(sid, message=REASON)["stage"], "condition")
        review = self.agent.turn(sid, action="condition_ok")
        self.assertEqual(review["stage"], "review")
        return next(choice["value"] for choice in review["choices"] if choice["action"] == "confirm")

    def confirm(self, sid, token):
        return self.agent.turn(sid, action="confirm", value=token)

    def records(self):
        with closing(connect(str(self.path))) as conn:
            return (
                set(conn.execute("SELECT scope, token FROM quotes")),
                set(conn.execute("SELECT scope, token, return_id FROM returns")),
            )

    def test_two_anonymous_sessions_complete_the_same_fixture_and_retry(self):
        first_sid = self.start()
        first_token = self.quote(first_sid)
        first = self.confirm(first_sid, first_token)
        self.assertEqual(first["stage"], "done")

        second_sid = self.start()
        self.assertNotEqual(first_sid, second_sid)
        second_token = self.quote(second_sid)
        refused = self.confirm(second_sid, first_token)
        self.assertEqual(refused["view"]["notice"], "stale")
        self.assertNotIn("return_id", refused)
        second = self.confirm(second_sid, second_token)
        self.assertEqual(second["stage"], "done")
        self.assertNotEqual(first["return_id"], second["return_id"])
        self.assertEqual(self.confirm(first_sid, first_token), first)
        self.assertEqual(self.confirm(second_sid, second_token), second)
        self.assertEqual(self.records(), (
            {(first_sid, first_token), (second_sid, second_token)},
            {(first_sid, first_token, first["return_id"]),
             (second_sid, second_token, second["return_id"])},
        ))

    def test_present_does_not_write_or_change_the_confirmation(self):
        sid = self.start()
        self.assertEqual(self.agent.turn(sid, action="present", locale="fr")["stage"], "item")
        self.assertEqual(self.records(), (set(), set()))

        token = self.quote(sid)
        before = self.records()
        review = self.agent.turn(sid, action="present", value=token, locale="ja")
        self.assertEqual((review["stage"], review["locale"]), ("review", "ja"))
        self.assertIn({"action": "confirm", "value": token}, review["choices"])
        self.assertEqual(self.records(), before)

        receipt = self.confirm(sid, token)
        before = self.records()
        done = self.agent.turn(sid, action="present", locale="fr")
        self.assertEqual(done["return_id"], receipt["return_id"])
        self.assertEqual(self.records(), before)

    def test_reset_keeps_the_scope_and_cannot_enter_non_guided_fixtures(self):
        sid = self.start()
        token = self.quote(sid)
        self.assertEqual(self.confirm(sid, token)["stage"], "done")
        before = self.records()
        self.assertEqual(self.agent.turn(sid, action="reset")["stage"], "intake")
        self.assertNotIn("return_id", self.confirm(sid, token))
        rejected = self.agent.turn(sid, message="LAB-NORTH-7102 boundary@returns-lab.example")
        self.assertEqual(rejected["view"]["notice"], "invalid")
        self.assertEqual(rejected["stage"], "intake")
        self.assertEqual(self.agent.turn(sid, message=f"{ORDER} demo@returns-lab.example")["stage"], "item")
        duplicate = self.agent.turn(sid, action="item", value=ITEM)
        self.assertEqual(duplicate["view"]["notice"], "already")
        self.assertEqual(self.records(), before)

    def test_start_rejects_client_chosen_session_and_non_guided_order(self):
        supplied = "a" * 32
        with self.assertRaises(ValueError):
            self.agent.turn(supplied, action="start", value=ORDER)
        with self.assertRaises(ValueError):
            self.agent.turn(action="start", value="LAB-NORTH-7102")
        with self.assertRaises(ValueError):
            self.agent.turn(action="start", value=ORDER, message="unexpected")
        self.assertIsNone(self.agent.turn(supplied, action="present", locale="fr")["session"])

        generic = self.agent.turn(supplied, message=f"{ORDER} demo@returns-lab.example")
        sid = generic["session"]
        self.assertNotEqual(sid, supplied)
        token = self.quote(sid)
        receipt = self.confirm(sid, token)
        self.assertEqual(self.records(), ({("", token)}, {("", token, receipt["return_id"])}))
        guided = self.start()
        self.assertEqual(self.confirm(guided, self.quote(guided))["stage"], "done")
