from contextlib import closing, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from factory import confirmation_contract, vertex_intake
from factory.intake_fixtures import ALLOWED, UTTERANCES
from returns_agent import Agent, ROOT
import server


class FixtureTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        self.store_path = Path(scratch) / "showcase.sqlite3"
        self.agent = Agent(ROOT / "data/orders.json", self.store_path)

    def count_returns(self):
        with closing(confirmation_contract.connect(str(self.store_path))) as conn:
            return confirmation_contract.count_returns(conn)

    def identify(self, order, email_name):
        return self.agent.turn(message=f"{order} {email_name}@returns-lab.example", locale="en")

    def polo_condition(self):
        verified = self.identify("LAB-NORTH-7101", "demo")
        sid = verified["session"]
        picked = self.agent.turn(sid, action="item", value="N7101-A")
        self.assertEqual(picked["stage"], "reason")
        self.assertEqual(self.agent.turn(sid, message="It’s too big for me.")["stage"], "condition")
        return sid

    def attest(self, sid):
        review = self.agent.turn(sid, action="condition_ok")
        self.assertEqual(review["stage"], "review")
        self.assertNotIn("return_id", review)
        return next(choice["value"] for choice in review["choices"] if choice["action"] == "confirm")

    def test_attest_confirm_and_retry(self):
        sid = self.polo_condition()
        self.assertNotIn("return_id", self.agent.turn(sid, action="confirm", value="guessed"))
        token = self.attest(sid)
        self.assertNotIn("return_id", self.agent.turn(sid, message="yes"))
        self.assertEqual(self.count_returns(), 0)

        first = self.agent.turn(sid, action="confirm", value=token)
        self.assertEqual(first["stage"], "done")
        self.assertTrue(first["return_id"])
        self.assertEqual(self.count_returns(), 1)

        retry = self.agent.turn(sid, action="confirm", value=token)
        self.assertEqual(retry, first)
        reopened = Agent(ROOT / "data/orders.json", self.store_path)
        order = reopened.orders["LAB-NORTH-7101"]
        receipt = reopened.store.commit(token, order, order["items"][0], "It’s too big for me.")
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt.return_id, first["return_id"])
        duplicate = reopened.turn(message="LAB-NORTH-7101 demo@returns-lab.example")
        reply = reopened.turn(duplicate["session"], action="item", value="N7101-A")
        self.assertIn("already exists", reply["message"])
        self.assertEqual(self.count_returns(), 1)

    def test_wrong_email_discloses_nothing(self):
        known = self.identify("LAB-NORTH-7101", "unmatched")
        unknown = self.identify("LAB-NORTH-7999", "unmatched")
        self.assertEqual({k: v for k, v in known.items() if k != "session"},
                         {k: v for k, v in unknown.items() if k != "session"})
        self.assertEqual(known["stage"], "intake")
        self.assertEqual(known["choices"], [])
        self.assertNotIn("return_id", known)
        self.assertNotIn("Cotton piqué polo", known["message"])
        self.assertNotIn("items", known["view"])
        self.assertNotIn("variants", known["view"])
        self.assertEqual(self.count_returns(), 0)

    def test_chat_keeps_contacts_and_reason_out_of_intake(self):
        phrase = UTTERANCES["en"]
        seen = []

        def predict(message):
            seen.append(message)
            return {"intent": "return", "lang": "en"}

        self.agent.model = SimpleNamespace(predict=predict)
        sid = self.agent.turn(message=phrase)["session"]
        self.agent.turn(sid, message="555-0104")
        self.agent.turn(sid, message=f" {phrase}")
        self.agent.turn(sid, message="LAB-NORTH-7101 demo@returns-lab.example")
        self.agent.turn(sid, action="item", value="N7101-A")
        self.agent.turn(sid, message=phrase)
        self.assertEqual(seen, [phrase])

    def test_only_predefined_reasons_progress_and_are_saved(self):
        cases = [
            ("en", "LAB-NORTH-7101", "demo", "N7101-A", "It’s too small for me."),
            ("fr", "LAB-NORTH-7102", "boundary", "N7102-A", "La couleur ne me va pas."),
            ("ja", "LAB-COAST-8201", "coast", "C8201-B", "サイズが大きすぎました。"),
        ]
        for locale, order, email, item, canonical in cases:
            with self.subTest(locale=locale):
                sid = self.identify(order, email)["session"]
                picked = self.agent.turn(sid, action="item", value=item, locale=locale)
                self.assertEqual(picked["stage"], "reason")
                self.assertIn(canonical, picked["message"])
                for invalid in (f"{canonical} private@personal.example",
                                f"{item} private@personal.example", "Call a human agent at 555-0104"):
                    rejected = self.agent.turn(sid, message=invalid, locale=locale)
                    self.assertEqual(rejected, picked)
                self.assertEqual(self.agent.turn(sid, action="condition_ok")["stage"], "reason")
                with closing(confirmation_contract.connect(str(self.store_path))) as conn:
                    self.assertEqual(conn.execute("SELECT reason FROM quotes WHERE line_id = ?", (item,)).fetchall(), [])
                    self.assertEqual(conn.execute("SELECT reason FROM returns WHERE line_id = ?", (item,)).fetchall(), [])

                self.assertEqual(self.agent.turn(sid, message=canonical)["stage"], "condition")
                token = self.attest(sid)
                receipt = self.agent.turn(sid, action="confirm", value=token)
                self.assertEqual(receipt["stage"], "done")
                with closing(confirmation_contract.connect(str(self.store_path))) as conn:
                    self.assertEqual(conn.execute("SELECT reason FROM quotes WHERE line_id = ?", (item,)).fetchall(),
                                     [(canonical,)])
                    self.assertEqual(conn.execute("SELECT reason FROM returns WHERE line_id = ?", (item,)).fetchall(),
                                     [(canonical,)])

    def test_apparel_reasons_translate_through_review_and_receipt(self):
        reasons = {
            "too_small": {"fr": "C’est trop petit pour moi.", "en": "It’s too small for me.", "ja": "サイズが小さすぎました。"},
            "too_big": {"fr": "C’est trop grand pour moi.", "en": "It’s too big for me.", "ja": "サイズが大きすぎました。"},
            "color": {"fr": "La couleur ne me va pas.", "en": "The color doesn’t suit me.", "ja": "色が似合いませんでした。"},
        }
        knit = {
            "fr": ("Pull torsadé", "Écru · Taille S"),
            "en": ("Cable-knit sweater", "Ecru · Size S"),
            "ja": ("ケーブルニット", "エクリュ · Sサイズ"),
        }
        for key, translations in reasons.items():
            for language, value in translations.items():
                with self.subTest(key=key, language=language):
                    start = self.agent.turn(action="start", value="LAB-COAST-8201", locale=language)
                    sid = start["session"]
                    picked = self.agent.turn(sid, action="item", value="C8201-B")
                    offered = {r["key"]: (r["label"], r["value"]) for r in picked["view"]["reasons"]}
                    self.assertEqual(offered, {k: (v[language], v[language]) for k, v in reasons.items()})
                    self.assertIn(value, picked["message"])
                    self.assertEqual(self.agent.turn(sid, message=offered[key][1])["view"]["reason"], value)
                    review = self.agent.turn(sid, action="condition_ok")
                    self.assertIn(knit[language][0], review["message"])
                    token = next(c["value"] for c in review["choices"] if c["action"] == "confirm")
                    for locale, translated in translations.items():
                        localized = self.agent.turn(sid, action="present", locale=locale)
                        self.assertIn(translated, localized["message"])
                        self.assertEqual(localized["view"]["reason"], translated)
                        self.assertIn(knit[locale][1], localized["message"])
                        self.assertIn({"action": "confirm", "value": token}, localized["choices"])
                    done = self.agent.turn(sid, action="confirm", value=token)
                    for locale, translated in translations.items():
                        receipt = self.agent.turn(sid, action="present", locale=locale)
                        self.assertEqual(receipt["return_id"], done["return_id"])
                        view = receipt["view"]
                        self.assertEqual(view["item"], "C8201-B")
                        self.assertEqual(view["reason"], translated)
                        self.assertEqual((view["items"][view["item"]], view["variants"][view["item"]]), knit[locale])
        self.assertEqual(self.count_returns(), 9)

    def test_legacy_reasons_are_accepted_but_never_suggested_or_reinterpreted(self):
        fit = "Does not fit my desk."
        height = "Too tall for the shelf"
        for old in (fit, "Doesn't fit my desk.", "Doesn’t fit my desk.", "Cet article ne tient pas sur mon bureau.",
                    "机に収まりません。", height):
            with self.subTest(old=old):
                sid = self.identify("LAB-NORTH-7101", "demo")["session"]
                picked = self.agent.turn(sid, action="item", value="N7101-A")
                self.assertNotIn(old, picked["message"])
                self.assertNotIn(old, [r["value"] for r in picked["view"]["reasons"]])
                self.assertEqual(self.agent.turn(sid, message=old, locale="en")["stage"], "condition")
                token = self.attest(sid)
                review = self.agent.turn(sid, action="present", locale="en")
                self.assertEqual(review["view"]["reason"], height if old == height else fit)
                canonical = fit if old in ("Doesn't fit my desk.", "Doesn’t fit my desk.") else old
                with closing(confirmation_contract.connect(str(self.store_path))) as conn:
                    self.assertEqual(conn.execute("SELECT reason FROM quotes WHERE token = ?", (token,)).fetchone(),
                                     (canonical,))

    def test_market_eligibility(self):
        cases = [
            ("LAB-NORTH-7102", "boundary", "N7102-A", None),
            ("LAB-NORTH-7102", "boundary", "N7102-B", "excluded in NORTH"),
            ("LAB-NORTH-7103", "north-late", "N7103-A", "18-day"),
            ("LAB-COAST-8201", "coast", "C8201-A", "excluded in COAST"),
            ("LAB-COAST-8201", "coast", "C8201-B", None),
            ("LAB-COAST-8202", "coast-edge", "C8202-A", None),
            ("LAB-COAST-8203", "coast-late", "C8203-A", "9-day"),
            ("LAB-COAST-8204", "pending", "C8204-A", "hasn't been delivered"),
        ]
        for order, email, item, denial in cases:
            with self.subTest(item=item):
                sid = self.identify(order, email)["session"]
                result = self.agent.turn(sid, action="item", value=item)
                if denial is None:
                    self.assertEqual(result["stage"], "reason")
                    self.agent.turn(sid, message="The color doesn’t suit me.")
                    self.attest(sid)
                else:
                    self.assertEqual(result["stage"], "item")
                    self.assertIn(denial, result["message"])
        self.assertEqual(self.count_returns(), 0)

    def test_non_confirming_paths_do_not_write(self):
        sid = self.polo_condition()
        refusal = self.agent.turn(sid, action="condition_no")
        self.assertEqual(refusal["stage"], "item")
        self.assertTrue(all(choice["action"] != "confirm" for choice in refusal["choices"]))

        sid = self.polo_condition()
        token = self.attest(sid)
        self.agent.turn(sid, action="cancel")
        stale = self.agent.turn(sid, action="confirm", value=token)
        self.assertNotIn("return_id", stale)
        self.assertIn("no longer applies", stale["message"])
        self.assertEqual(self.count_returns(), 0)

    def test_guided_locale_refresh_preserves_quote_and_receipt(self):
        self.agent.model = SimpleNamespace(
            source="vertex_gemini",
            predict=lambda _: {"intent": "unsupported", "lang": "en"},
        )
        with patch.object(self.agent.model, "predict", wraps=self.agent.model.predict) as predict:
            start = self.agent.turn(action="start", value="LAB-NORTH-7101", locale="fr")
            sid = start["session"]
            self.assertEqual(start["stage"], "item")
            self.assertEqual(start["view"]["items"]["N7101-A"], "Polo en coton piqué")
            self.assertEqual(start["view"]["variants"]["N7101-A"], "Vert forêt · Taille M")
            self.assertIn({"action": "item", "value": "N7101-A", "label": "Polo en coton piqué"}, start["choices"])
            reason = self.agent.turn(sid, action="item", value="N7101-A", locale="fr")
            small = next(choice for choice in reason["view"]["reasons"] if choice["key"] == "too_small")
            self.assertEqual(small["value"], "C’est trop petit pour moi.")
            self.agent.turn(sid, message=small["value"], locale="fr")
            token = self.attest(sid)
            live = self.agent.sessions[sid]
            snapshot = (live.verified, live.item_id, live.reason, live.token, live.stage, live.locale)
            with (patch.object(self.agent.store, "issue") as issue,
                  patch.object(self.agent.store, "commit") as commit,
                  patch.object(self.agent.store, "exists") as exists):
                review = self.agent.turn(sid, action="present", locale="ja",
                                         message="cancel", value=token)
                self.assertEqual(review["stage"], "review")
                self.assertEqual(review["locale"], "ja")
                self.assertEqual(review["view"]["reason"], "サイズが小さすぎました。")
                self.assertIn("コットン鹿の子ポロシャツ", review["message"])
                self.assertIn("フォレストグリーン · Mサイズ", review["message"])
                self.assertIn({"action": "confirm", "value": token}, review["choices"])
                self.assertNotIn("return_id", review)
                self.assertEqual(
                    (live.verified, live.item_id, live.reason, live.token, live.stage, live.locale), snapshot)
                issue.assert_not_called()
                commit.assert_not_called()
                exists.assert_not_called()
            self.assertEqual(self.count_returns(), 0)
            done = self.agent.turn(sid, action="confirm", value=token, locale="ja")
            with patch.object(self.agent.store, "commit") as commit:
                refresh = self.agent.turn(sid, action="present", locale="en")
                commit.assert_not_called()
            self.assertEqual(refresh["stage"], "done")
            self.assertEqual(refresh["return_id"], done["return_id"])
            self.assertNotIn("confirm", [choice["action"] for choice in refresh["choices"]])
            self.assertEqual(self.count_returns(), 1)
            predict.assert_called_once_with(UTTERANCES["fr"])

    def test_guided_blocked_scenarios_refresh_and_keep_item_choices(self):
        cases = [
            ("LAB-NORTH-7103", "N7103-A", "18-day", "18日間", None),
            ("LAB-COAST-8201", "C8201-A", "excluded in COAST", "対象外", "C8201-B"),
        ]
        for order, item, english, japanese, alternate in cases:
            with self.subTest(order=order):
                start = self.agent.turn(action="start", value=order, locale="en")
                sid = start["session"]
                self.assertEqual(self.agent.turn(sid, action="present", locale="fr")["stage"], "item")
                blocked = self.agent.turn(sid, action="item", value=item)
                self.assertIn(english, blocked["message"])
                french = self.agent.turn(sid, action="present", locale="fr")
                self.assertEqual(french["message"], "Les parfums ne sont pas repris dans cet exemple."
                                 if alternate else "Le délai de retour de 18 jours est dépassé.")
                refreshed = self.agent.turn(sid, action="present", locale="ja")
                self.assertEqual(refreshed["view"]["notice"], "denied")
                self.assertIn(japanese, refreshed["message"])
                self.assertEqual(refreshed["stage"], "item")
                if alternate:
                    self.assertEqual(refreshed["view"]["items"][item], "オードトワレ")
                    self.assertEqual(refreshed["view"]["variants"][item], "アンバー · 50 ml")
                    picked = self.agent.turn(sid, action="item", value=alternate, locale="ja")
                    self.assertIsNone(picked["view"]["notice"])
                    self.assertEqual(picked["stage"], "reason")
                else:
                    self.assertEqual(refreshed["view"]["items"][item], "メリノウールカーディガン")
                    self.assertEqual(refreshed["view"]["variants"][item], "ボルドー · Lサイズ")
        self.assertEqual(self.count_returns(), 0)
        sessions = len(self.agent.sessions)
        self.assertIsNone(self.agent.turn("expired-session", action="present", locale="fr")["session"])
        with self.assertRaises(ValueError):
            self.agent.turn(action="start", value="LAB-NORTH-7102")
        self.assertEqual(len(self.agent.sessions), sessions)


class GuardTests(unittest.TestCase):
    expected_utterances = {
        "en": "I would like to return an item of clothing.",
        "fr": "Je souhaite retourner un vêtement.",
        "ja": "衣類を返品したいです。",
    }

    def test_exact_clothing_intake_allowlist(self):
        self.assertEqual(UTTERANCES, self.expected_utterances)
        self.assertEqual(ALLOWED, frozenset(self.expected_utterances.values()))

    def test_vertex_allowlist_and_budget(self):
        english = self.expected_utterances["en"]
        french = self.expected_utterances["fr"]
        japanese = self.expected_utterances["ja"]
        sent = []

        def fake_generate(url, body):
            self.assertTrue(url.startswith("https://aiplatform.eu.rep.googleapis.com/"))
            self.assertTrue(url.endswith("/locations/eu/publishers/google/models/gemini-3.8-flash:generateContent"))
            text = body["contents"][0]["parts"][0]["text"]
            sent.append(text)
            if text != english:
                raise vertex_intake.VertexUnavailable("test_failure")
            return {"candidates": [{"finishReason": "STOP", "content": {
                "parts": [{"text": json.dumps({"intent": "return", "lang": "en"})}]
            }}]}

        with (patch.dict("os.environ", {"VERTEX_PROJECT": "returns-lab-demo"}),
              patch.object(vertex_intake, "_attempts", 0), redirect_stdout(StringIO())):
            model = vertex_intake.VertexIntent(generate=fake_generate)
            for text in ("unrelated", english.lower(), f" {english}",
                         f"{english} demo@returns-lab.example", "555-0104"):
                self.assertEqual(model.predict(text), {})
            self.assertEqual(sent, [])

            expected = {"intent": "return", "lang": "en"}
            self.assertEqual(model.predict(english), expected)
            self.assertEqual(model.predict(english), expected)
            other = vertex_intake.VertexIntent(generate=fake_generate)
            for adapter, text in [(model, french), (other, japanese), (other, french),
                                  (model, japanese), (model, french), (other, english)]:
                self.assertEqual(adapter.predict(text), {})
            self.assertEqual(sent, [english, french, japanese, french, japanese, french])
            self.assertEqual(model.predict(english), expected)
            self.assertEqual(len(sent), 6)

    def test_public_chat_guards(self):
        origin = "https://preview.returns-lab.example"
        agent = SimpleNamespace(turn=lambda **_: {"stage": "intake", "locale": "en", "intake_source": "rules"})
        handler = server.make_handler(agent, extra_origins=(origin,), public_preview=True)

        def request(*headers, body=b"{}"):
            lines = ["POST /api/chat HTTP/1.1", "Host: localhost:8791",
                     "Content-Type: application/json", f"Content-Length: {len(body)}", *headers]
            incoming = BytesIO(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
            outgoing = bytearray()
            socket = SimpleNamespace(makefile=lambda *_: incoming, sendall=outgoing.extend)
            handler(socket, ("127.0.0.1", 1), SimpleNamespace(server_port=8791))
            return int(outgoing.split(b" ", 2)[1]), bytes(outgoing)

        with patch.object(server, "monotonic", return_value=0) as clock, redirect_stdout(StringIO()):
            with patch.object(server, "_public_chat_limit", server._ChatRateLimit()):
                self.assertEqual(request(f"Origin: {origin}/")[0], 403)
                self.assertEqual(request(f"Origin: {origin.upper()}")[0], 403)
                self.assertEqual(request(f"Origin: {origin}", f"Origin: {origin}")[0], 403)
                self.assertEqual(request(f"Origin: {origin}", "Sec-Fetch-Site: cross-site")[0], 403)
                self.assertEqual(request("Origin: http://localhost:8791")[0], 200)
                self.assertEqual(request(f"Origin: {origin}", body=b"{}" + b" " * 8190)[0], 200)
                self.assertEqual(request(f"Origin: {origin}", body=b"{}" + b" " * 8191)[0], 400)
                self.assertEqual(request(f"Origin: {origin}", body=b'{"action":"present","locale":"ja"}')[0], 200)
            with patch.object(server, "_public_chat_limit", server._ChatRateLimit()):
                for _ in range(30):
                    self.assertEqual(request(f"Origin: {origin}")[0], 200)
                status, raw = request(f"Origin: {origin}")
                self.assertEqual(status, 429)
                self.assertIn(b"Retry-After: 1", raw)
                clock.return_value = 0.25
                self.assertEqual(request(f"Origin: {origin}")[0], 429)
                clock.return_value = 0.5
                self.assertEqual(request(f"Origin: {origin}")[0], 200)
                self.assertEqual(request(f"Origin: {origin}")[0], 429)


if __name__ == "__main__":
    unittest.main()
