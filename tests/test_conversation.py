"""Exercise the HTTP workflow and ADK runner without live inference."""
from contextlib import closing, redirect_stdout
from io import BytesIO, StringIO
from itertools import count
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from google.adk.events import Event
from google.genai import types

from factory import confirmation_contract
from lou_orchestrator import runtime
from returns_agent import Agent, ROOT
import server


class ConversationTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        self.path = Path(scratch) / "demo.sqlite3"
        self.agent = Agent(ROOT / "data/orders.json", self.path)
        # Do not make protocol/content cases compete for wall-clock rate tokens.
        self.enterContext(patch.object(server, "monotonic", side_effect=count(0, 5).__next__))
        self.enterContext(patch.object(server, "_inference_limit", server._ChatRateLimit(10, 12)))
        self.handler = server.make_handler(self.agent)
        self.logs = self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.dict("os.environ", {"VERTEX_PROJECT": "returns-lab-demo"}))
        vertex = MagicMock(spec=runtime.Client)
        self.client = self.enterContext(patch.object(runtime, "Client"))
        self.client.return_value.__enter__.return_value = vertex
        vertex.vertexai = True
        vertex.aio.models.generate_content = AsyncMock(side_effect=self.generate)
        self.sid = None
        self.calls = []
        self.fields = {}
        self.failure = None

    def generate(self, *, model, contents, config):
        self.assertEqual(len(contents), 1)
        packet = json.loads(contents[0].parts[0].text)
        self.calls.append((model, packet, config))
        if isinstance(self.failure, Exception):
            raise self.failure
        prose = {"en": "Which detail shall we look at next?", "fr": "On regarde ensemble ?",
                 "ja": "どこを確認しましょうか？"}
        data = dict(locale=packet["locale"], message=prose[packet["locale"]])
        data.update(packet.get("shortcut", {}))
        data.update(self.fields)
        data.setdefault("decision", packet["facts"].get(data.get("focus"), {}).get("decision", "none"))
        if "message" not in self.fields:
            if data["intent"] in {"window", "eligibility"} and data["decision"] == "eligible":
                data["message"] = {"fr": "Il vous reste {remaining}.", "en": "You have {remaining} left.",
                                   "ja": "あと{remaining}です。"}[packet["locale"]]
            if data["intent"] == "suggest":
                data["message"] = {
                    "too_small": {"fr": "Est-il trop petit ?", "en": "Is it too small?", "ja": "小さすぎますか？"},
                    "color": {"fr": "C’est la couleur ?", "en": "Is it the color?", "ja": "色が合いませんか？"},
                }[data["reason"]][packet["locale"]]
        raw = json.dumps(data)
        if self.failure == "duplicate":
            raw = raw[:-1] + ',"locale":"en"}'
        if self.failure == "missing":
            del data["reason"]
            raw = json.dumps(data)
        content = types.Content(role="model", parts=[types.Part(text=raw)])
        if self.failure == "extra_part":
            content.parts.append(types.Part(text="extra"))
        usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=121, candidates_token_count=35, thoughts_token_count=10)
        return types.GenerateContentResponse(
            usage_metadata=None if self.failure == "no_proof" else usage,
            candidates=[types.Candidate(content=content, finish_reason=(
                types.FinishReason.MAX_TOKENS if self.failure == "truncated" else types.FinishReason.STOP))],
        )

    def post(self, status=200, *, expected_calls=None, **body):
        payload = json.dumps({"session": self.sid, **body}).encode()
        headers = ("POST /api/chat HTTP/1.1\r\nHost: localhost:8791\r\nContent-Type: application/json\r\n"
                   f"Content-Length: {len(payload)}\r\n\r\n")
        incoming = BytesIO(headers.encode() + payload)
        outgoing = bytearray()
        socket = SimpleNamespace(makefile=lambda *_: incoming, sendall=outgoing.extend)
        before = len(self.calls)
        self.handler(socket, ("127.0.0.1", 1), SimpleNamespace(server_port=8791))
        head, data = outgoing.split(b"\r\n\r\n", 1)
        self.assertEqual(int(head.split()[1]), status, data)
        result = json.loads(data)
        silent = body.get("action") in {"present", "reset", "confirm"}
        if expected_calls is None:
            expected_calls = int(not silent and status in {200, 503})
        self.assertEqual(len(self.calls) - before, expected_calls)
        if status == 200 and result["session"]:
            if self.sid:
                self.assertEqual(result["session"], self.sid)
            self.sid = result["session"]
        if status != 200 or silent:
            self.assertNotIn("message", result)
        else:
            self.assertTrue(result["message"])
            self.assertTrue(result["turn_id"])
        self.fields = {}
        self.failure = None
        return result

    def chat(self, text, intent, focus="none", reason="none", lang="en", status=200, **fields):
        self.fields = dict(intent=intent, focus=focus, reason=reason, **fields)
        return self.post(status, action="chat", message=text, locale=lang)

    def rows(self):
        with closing(confirmation_contract.connect(str(self.path))) as db:
            return (db.execute("SELECT scope, line_id, reason FROM quotes").fetchall(),
                    db.execute("SELECT scope, line_id, reason FROM returns").fetchall())

    def test_mandatory_vertex_repeats_and_native_final_diagnostics(self):
        ids = set()
        for reply in ("Shall we look at a piece?", "What can I check for you?") * 4:
            result = self.chat("Hi Lou", "welcome", message=reply)
            self.assertEqual(result["message"], reply)
            ids.add(result["turn_id"])
        self.assertEqual(len(ids), 8)
        model, packet, config = self.calls[-1]
        self.assertEqual(model, "gemini-3.8-flash")
        self.assertEqual(packet["query"], "Hi Lou")
        self.assertEqual(config.thinking_config.thinking_level, types.ThinkingLevel.LOW)
        self.assertEqual(config.max_output_tokens, 512)
        self.assertEqual(config.response_mime_type, "application/json")
        args = self.client.call_args.kwargs
        self.assertEqual((args["vertexai"], args["project"], args["location"]), (True, "returns-lab-demo", "eu"))
        options = args["http_options"]
        self.assertEqual(options.base_url, "https://aiplatform.eu.rep.googleapis.com")
        self.assertEqual((options.api_version, options.retry_options.attempts), ("v1", 1))
        events = [json.loads(line) for line in self.logs.getvalue().splitlines()]
        self.assertEqual(len(events), 16)
        for turn_id in ids:
            pair = [e for e in events if e["turn_id"] == turn_id]
            self.assertEqual([e["phase"] for e in pair], ["model", "final"])
            for e in pair:
                self.assertTrue(e["native_final"])
                self.assertEqual((e["responses"], e["input_tokens"], e["output_tokens"], e["thought_tokens"]),
                                 (1, 121, 35, 10))
        for private in ("Hi Lou", reply, self.sid):
            self.assertNotIn(private, self.logs.getvalue())
            self.assertNotIn(private, repr(self.agent.sessions[self.sid].dialog))

    def test_intermediate_model_and_tool_events_require_a_native_final(self):
        original = runtime.Runner.run_async
        include_final = True

        async def events(runner, **kwargs):
            self.assertEqual(kwargs["run_config"].max_llm_calls, 2)
            yield Event(author="lou", finish_reason=types.FinishReason.STOP,
                        usage_metadata=types.GenerateContentResponseUsageMetadata(
                            prompt_token_count=90, candidates_token_count=8),
                        content=types.Content(role="model", parts=[
                            types.Part.from_function_call(name="lookup", args={})]))
            yield Event(author="lou", content=types.Content(role="user", parts=[
                types.Part.from_function_response(name="lookup", response={"result": "not an answer"})]))
            if include_final:
                async for event in original(runner, **kwargs):
                    yield event

        with patch.object(runtime.Runner, "run_async", events):
            result = self.chat("Hi", "welcome", message="How can I help?")
            self.assertEqual(result["message"], "How can I help?")
            logs = [json.loads(line) for line in self.logs.getvalue().splitlines()]
            self.assertEqual([(e["phase"], e["responses"], e["native_final"]) for e in logs],
                             [("model", 1, False), ("model", 2, True), ("final", 2, True)])
            self.assertEqual([(e["input_tokens"], e["output_tokens"], e["thought_tokens"]) for e in logs],
                             [(90, 8, 0), (121, 35, 10), (211, 43, 10)])
            for event in logs:
                self.assertEqual((event["turn_id"], event["provider"], event["model"]),
                                 (result["turn_id"], "vertex_eu", runtime.MODEL))
                self.assertGreaterEqual(event["elapsed_ms"], 0)
            self.failure = "no_proof"
            self.chat("Hi", "welcome", status=503)
            include_final = False
            self.post(503, expected_calls=0, action="chat", message="Hi")
        self.assertNotIn("not an answer", self.logs.getvalue())
        self.assertEqual(self.rows(), ([], []))

    def test_inference_burst_refill_and_backoff_allow_confirmation(self):
        with patch.object(server, "monotonic", return_value=100) as clock:
            self.chat("My polo is too big", "return", "polo", "too_big")
            token = self.post(action="condition_ok")["choices"][0]
            for _ in range(8):
                self.chat("I confirm", "assent", "polo")
            self.post(429, action="cancel")
            self.assertIn(token, self.post(action="present")["choices"])
            clock.return_value += 10
            self.failure = TimeoutError()
            self.post(503, action="cancel")
            self.post(429, action="cancel")
            receipt = self.post(**token)
            self.assertTrue(receipt["return_id"])
            self.assertEqual(self.post(**token), receipt)
            clock.return_value += 3
            self.chat("Hi", "welcome")
            self.assertEqual(len(self.rows()[1]), 1)

    def test_window_followup_then_return_in_the_same_conversation(self):
        query = "Mon polo me serre aux épaules, combien de jours après la livraison pour vous le renvoyer ?"
        first = self.chat(query, "window", "polo", "too_small", "fr")
        self.assertEqual(first["stage"], "intake")
        self.assertEqual(first["message"], "Il vous reste 8 jours.")
        self.assertEqual(first["view"]["focus"]["id"], "N7101-A")
        for result, dates in ((first, (18, "2026-10-02", "2026-10-20", 8)),
                              (self.chat("et le pull ?", "window", "sweater", lang="fr"),
                               (9, "2026-10-06", "2026-10-15", 3))):
            fact, = result["view"]["facts"]
            self.assertEqual(tuple(fact[k] for k in ("days", "delivery", "deadline", "remaining")), dates)
        self.assertEqual(self.calls[-1][1]["state"]["topic"], "window")
        self.assertNotIn(query, str(self.calls[-1][1]))
        translated = self.post(action="present", locale="ja")
        self.assertEqual(translated["view"]["focus"]["id"], "C8201-B")
        self.assertEqual(translated["view"]["facts"][0]["name"], "ケーブルニット")
        self.assertEqual(self.chat("alors je le renvoie", "return", "sweater", lang="fr")["stage"], "reason")
        fit = self.chat("The sweater swamps me", "suggest", "sweater", "too_big", message="Is it too big?")
        self.assertEqual(fit["stage"], "reason")
        fit = self.chat("yes", "yes", "sweater")
        self.assertEqual(fit["stage"], "condition")
        self.assertEqual(fit["view"]["reason"], "It’s too big for me.")
        self.assertEqual(self.rows(), ([], []))

    def test_duration_input_and_verified_marker_in_each_locale(self):
        for lang, phrase, focus, expected in (
            ("fr", "J’ai 30 jours pour le polo ?", "polo", "Il vous reste 8 jours."),
            ("en", "Do I have 10 days for the sweater?", "sweater", "You have 3 days left."),
            ("ja", "ニットはあと３日ですか？", "sweater", "あと3日です。"),
        ):
            reply = self.chat(phrase, "window", focus, lang=lang)
            self.assertEqual(reply["message"], expected)
            self.assertTrue(self.calls[-1][1]["question"])
            self.assertEqual(self.calls[-1][1]["query"], phrase)
        for message in ("You have 30 days.", "Look at the details.", "{remaining} plus {remaining}.",
                        "You have {remaining} and a week left.", "You have {deadline} left."):
            self.chat("How long for my polo?", "window", "polo", status=503, message=message)
        self.chat("How long for my cardigan?", "window", "cardigan", status=503,
                  message="You have {remaining} left.")
        self.chat("How long for my polo?", "window", "sweater", status=503)
        self.chat("How long for my polo?", "window", "polo", status=503, decision="category")

    def test_yes_after_eligible_timing_offers_reasons_without_selecting(self):
        self.chat("Combien de jours me reste-t-il pour retourner ce polo ?", "window", "polo", lang="fr",
                  message="Il vous reste {remaining}. Souhaitez-vous le renvoyer ?")
        question = "Pour quelle raison souhaitez-vous renvoyer ce polo ?"
        result = self.chat("Oui", "yes", "polo", lang="fr", message=question)
        view = result["view"]
        self.assertEqual(result["message"], question)
        self.assertEqual((result["stage"], view["reply"], view["focus"]["id"]), ("intake", "fit", "N7101-A"))
        self.assertIn("too_small", {r["key"] for r in view["reasons"]})
        self.assertNotIn("item", view)
        self.assertNotIn("reason", view)
        self.assertEqual(self.rows(), ([], []))

        condition = self.post(action="reason", value="too_small", locale="fr")
        self.assertEqual(condition["stage"], "condition")
        self.chat("Et le polo ?", "eligibility", "polo", lang="fr")
        self.assertEqual(self.chat("Oui", "yes", "polo", lang="fr")["view"]["reply"], "attest")

    def test_blocked_item_followup_is_a_question_not_a_selection(self):
        denied = self.chat("香水を返品したいです", "return", "fragrance", lang="ja",
                           message="香水は返品対象外です。")
        self.assertEqual(denied["view"]["notice"], "denied")
        result = self.chat("ニットは？", "eligibility", "sweater", lang="ja",
                           message="ニットはあと{remaining}あります。")
        self.assertTrue(self.calls[-1][1]["question"])
        self.assertEqual(self.calls[-1][1]["named"], ["sweater"])
        self.assertEqual(result["message"], "ニットはあと3日あります。")
        self.assertEqual((result["stage"], result["view"]["item"]), ("item", None))
        self.assertEqual(result["view"]["facts"][0]["remaining"], 3)
        self.chat("ニットは？", "return", "sweater", lang="ja", status=503)
        self.assertIsNone(self.post(action="present")["view"]["item"])
        offered = self.chat("はい", "yes", "sweater", lang="ja")
        self.assertEqual((offered["stage"], offered["view"]["item"], offered["view"]["reply"]), ("item", None, "fit"))
        self.assertEqual(offered["view"]["focus"]["id"], "C8201-B")
        self.chat("香水は？", "eligibility", "fragrance", lang="ja")
        self.assertNotIn("reasons", self.chat("はい", "yes", "fragrance", lang="ja")["view"])

    def test_inferred_fit_requires_a_precise_question_and_latest_assent(self):
        query = "Quand je tends les bras, mes mains disparaissent dans les manches de ce polo."
        self.chat(query, "return", "polo", "too_big", "fr", status=503)
        self.chat(query, "suggest", "polo", "too_big", "fr", status=503, message="Que souhaitez-vous faire ?")
        prose = "Votre polo serait-il un peu trop grand\u202f?"
        result = self.chat(query, "suggest", "polo", "too_big", "fr", message=prose)
        self.assertEqual(result["message"], prose)
        self.assertEqual(result["view"]["suggestion"], "too_big")
        self.assertFalse(self.calls[-1][1]["question"])
        self.assertIsNone(self.calls[-1][1]["explicit_reason"])
        self.assertEqual(result["stage"], "intake")
        self.chat("Et le pull ?", "eligibility", "sweater", lang="fr")
        self.assertEqual(self.chat("oui", "yes", "sweater", lang="fr")["stage"], "intake")
        self.chat(query, "suggest", "polo", "too_big", "fr", message=prose)
        adopted = self.chat("Oui !", "yes", "polo", lang="fr")
        self.assertEqual(adopted["view"]["reason"], "C’est trop grand pour moi.")
        self.assertEqual(adopted["stage"], "condition")
        self.assertEqual(self.rows(), ([], []))

    def test_french_conditions_then_explicit_fit_and_shortcut(self):
        self.chat("Quelles sont les conditions de retour ?", "conditions", lang="fr",
                  message="L’article doit être intact et complet, avec tous ses accessoires.")
        prose = "Je comprends. Est‑il intact et complet, avec tous ses accessoires\u202f?"
        result = self.chat("Je veux retourner mon polo, il est trop petit.", "return", "polo", "too_small",
                           "fr", message=prose)
        self.assertEqual(result["message"], prose)
        self.assertEqual(self.calls[-1][1]["explicit_reason"], "too_small")
        self.assertEqual(result["stage"], "condition")
        self.post(action="change")
        self.chat("Le polo ou le pull ?", "which", lang="fr")
        self.post(action="item", value="C8201-B")
        result = self.post(action="reason", value="color")
        self.assertNotIn("query", self.calls[-1][1])
        self.assertEqual(result["view"]["item"], "C8201-B")
        self.assertEqual(result["view"]["reason"], "La couleur ne me va pas.")

    def test_model_alone_cannot_cancel_switch_or_supply_a_reason(self):
        self.chat("My polo is too big", "return", "polo", "too_big")
        review = self.post(action="condition_ok")
        for query, intent, focus, reason in (
            ("Just browsing", "cancel", "polo", "none"),
            ("Can I cancel?", "cancel", "polo", "none"),
            ("No change please", "return", "sweater", "none"),
            ("My polo is too small", "return", "polo", "color"),
            ("I don't want to return the sweater", "return", "sweater", "none"),
            ("How does the sweater fit?", "return", "sweater", "too_big"),
        ):
            self.chat(query, intent, focus, reason, status=503)
        self.assertEqual(self.post(action="present")["choices"], review["choices"])
        self.assertEqual(self.chat("Cancel my return", "cancel", "polo")["view"]["notice"], "canceled")
        self.assertEqual(self.rows()[1], [])

    def test_typed_review_correction_confirm_and_replay(self):
        self.chat("Le polo me serre. Jusqu’à quand puis-je le retourner ?", "window", "polo", "too_small", "fr")
        condition = self.chat("Alors je le renvoie", "return", "polo", lang="fr")
        self.assertEqual(condition["view"]["reason"], "C’est trop petit pour moi.")
        for text, intent in (("oui", "yes"), ("intact ?", "conditions"), ("si tout est intact et complet", "pause"),
                             ("intact mais incomplet", "pause"), ("je confirme", "assent")):
            self.assertEqual(self.chat(text, intent, "polo", lang="fr")["stage"], "condition")
        self.assertEqual(self.rows(), ([], []))
        review = self.chat("Oui, il est intact et complet, avec tous ses accessoires.", "attest", "polo", lang="fr")
        old = review["choices"][0]["value"]
        self.assertEqual(self.chat("Actually it’s the color", "return", "polo", "color")["stage"], "condition")
        self.assertEqual(self.post(action="confirm", value=old)["view"]["notice"], "stale")
        review = self.chat("はい、傷や破損はなく、付属品もすべて揃っています。", "attest", "polo", lang="ja")
        self.assertEqual(review["stage"], "review")
        token = review["choices"][0]["value"]
        self.assertNotEqual(token, old)
        for language in ("en", "ja", "fr"):
            self.assertEqual(self.post(action="present", locale=language)["choices"][0]["value"], token)
        for message, intent in (("yes", "yes"), ("je confirme", "assent"), ("はい", "yes"), ("I confirm", "assent"),
                                ("Would you confirm it?", "assent"), ("Can I exchange the sweater?", "limits")):
            self.assertNotIn("return_id", self.chat(message, intent, "polo"))
        self.assertEqual(self.post(action="resume")["choices"][0]["value"], token)
        self.post(status=400, action="chat", message="confirm", value=token)
        self.post(status=400, action="confirm", message="yes", value=token)
        self.assertEqual(self.rows()[1], [])
        saved = self.post(action="confirm", value=token)
        self.assertTrue(saved["return_id"])
        self.assertEqual(self.post(action="confirm", value=token), saved)
        self.assertEqual(self.rows()[1], [(self.sid, "N7101-A", "The color doesn’t suit me.")])
        self.assertEqual(self.post(action="present", locale="ja")["return_id"], saved["return_id"])
        for secret in (old, token, self.sid, "LAB-", "N7101", "@", saved["return_id"]):
            self.assertNotIn(secret, str([packet for _, packet, _ in self.calls]) + self.logs.getvalue())

    def test_ambiguity_negation_and_interruptions(self):
        for text in ("I might send the polo back", "If I returned my sweater", "I don't want to return the polo",
                     "Je ne veux pas renvoyer le pull", "ポロシャツは返品したくありません", "セーターを返品しようか迷っています"):
            self.assertEqual(self.chat(text, "pause")["stage"], "intake")
        uncertain = self.chat("Polo or sweater, I want to return one", "which")
        self.assertIn("C8201-B", uncertain["view"]["targets"])
        self.chat("Polo or sweater", "return", "polo", status=503)
        ambiguous = self.chat("Polo: too big or too small", "fit", "polo")
        self.assertEqual(ambiguous["view"]["reply"], "fit")
        self.assertNotIn("reason", ambiguous["view"])
        condition = self.chat("My polo feels a bit tight", "return", "polo", "too_small")
        for text in ("Is the sweater washed?", "Can I exchange my cardigan?", "送料は？",
                     "Et si j’ai retiré l’étiquette ?", "What’s the weather like for a sweater?"):
            other = self.chat(text, "limits")
            self.assertEqual(other["stage"], "condition")
            self.assertEqual(other["view"]["item"], "N7101-A")
            self.assertEqual(other["view"]["reason"], condition["view"]["reason"])
        self.chat("How long for the sweater?", "window", "sweater")
        self.assertEqual(self.chat("Then I’ll return it", "which")["view"]["reply"], "which")
        self.chat("It's intact and complete", "attest", "polo", status=503)
        corrected = self.chat("En fait, je veux retourner le pull, il est trop grand", "return", "sweater", "too_big", "fr")
        self.assertEqual(corrected["view"]["item"], "C8201-B")
        self.assertEqual(corrected["view"]["reason"], "C’est trop grand pour moi.")
        self.assertEqual(self.rows(), ([], []))

    def test_examples_exceptions_and_public_scope(self):
        help_turn = self.chat("返品の条件を教えてください。", "conditions", lang="ja")
        self.assertEqual({f["days"] for f in help_turn["view"]["facts"]}, {18, 9})
        self.assertIn("all_accessories", self.calls[-1][1]["required"])
        self.post(action="example", value="LAB-NORTH-7103")
        late = self.post(action="item", value="N7103-A")
        self.assertEqual(late["view"]["facts"][0]["deadline"], "2026-10-11")
        self.assertEqual(late["view"]["notice"], "denied")
        pair = self.post(action="example", value="LAB-COAST-8201", locale="ja")
        self.assertEqual(set(pair["view"]["items"]), {"C8201-A", "C8201-B"})
        excluded = self.post(action="item", value="C8201-A")
        self.assertEqual(excluded["view"]["facts"][0]["decision"], "category")
        self.assertIsNone(excluded["view"]["facts"][0]["deadline"])
        sweater = self.chat("What about the sweater?", "eligibility", "sweater")
        self.assertEqual(sweater["view"]["facts"][0]["remaining"], 3)
        self.assertEqual(self.chat("I’ll send it back", "return", "sweater")["view"]["item"], "C8201-B")
        self.assertEqual(self.chat("色が似合いません", "return", "sweater", "color", "ja")["stage"], "condition")
        quote = self.chat("Yes, it's undamaged and complete with all accessories", "attest", "sweater")
        token = quote["choices"][0]["value"]
        scope = self.sid
        self.sid = None
        self.post(action="example", value="LAB-NORTH-7101")
        self.assertNotEqual(self.sid, scope)
        self.assertNotIn("return_id", self.post(action="confirm", value=token))
        self.agent.sessions[scope].updated -= 1801
        self.sid = scope
        self.post(409, action="chat", message="return the polo")
        self.assertEqual(self.rows()[1], [])

    def test_only_latest_suggestion_can_supply_a_reason_not_attestation(self):
        phrase = "My polo is staging a tiny rebellion whenever I reach for the sky"
        for lang, yes, no in (("fr", "oui", "non"), ("en", "yes", "no"), ("ja", "はい", "いいえ")):
            self.sid = None
            result = self.chat(phrase, "suggest", "polo", "too_small", lang)
            self.assertEqual(self.calls[-1][1]["query"], phrase)
            self.assertNotIn(phrase, repr(self.agent.sessions) + self.logs.getvalue())
            self.assertEqual(result["view"]["suggestion"], "too_small")
            self.assertEqual(self.chat(no, "no", "polo", lang=lang)["view"]["reply"], "fit")
            self.assertEqual(self.chat(yes, "yes", "polo", lang=lang)["stage"], "intake")
            self.chat(phrase, "suggest", "polo", "color", lang)
            self.post(action="present", locale=lang)
            adopted = self.chat(yes, "yes", "polo", lang=lang)
            self.assertEqual(adopted["stage"], "condition")
            self.assertEqual(adopted["view"]["item"], "N7101-A")
            self.assertEqual(self.post(action="present", locale="en")["view"]["reason"], "The color doesn’t suit me.")
            self.assertEqual(self.chat(yes, "yes", "polo", lang=lang)["view"]["reply"], "attest")
            self.chat("How long for the sweater?", "window", "sweater")
            self.assertEqual(self.chat(yes, "yes", lang=lang)["stage"], "condition")
        self.assertEqual(self.rows(), ([], []))

    def test_review_assent_resume_and_reason_replacement(self):
        start = self.post(action="example", value="LAB-NORTH-7101", locale="fr")
        self.assertEqual(start["view"]["focus"]["id"], "N7101-A")
        self.chat("Il est trop petit", "return", "polo", "too_small", "fr")
        review = self.chat("Il est intact et complet, accessoires inclus", "attest", "polo", lang="fr")
        old = review["choices"][0]
        for lang, phrase in (("fr", "oui je confirme"), ("en", "Yes, I confirm"), ("ja", "はい、確定して")):
            answer = self.chat(phrase, "assent", "polo", lang=lang)
            self.assertEqual(answer["view"]["reply"], "confirm")
            self.assertIn(old, answer["choices"])
            self.assertIn(old, self.post(action="present", locale="fr")["choices"])
        self.chat("Doit-il être neuf ?", "limits", "polo", lang="fr")
        self.assertIn(old, self.post(action="resume")["choices"])
        self.assertEqual(self.chat("Je veux changer le motif", "change_reason", "polo", lang="fr")["stage"], "reason")
        self.assertNotIn("return_id", self.post(**old))
        self.assertEqual(self.chat("La couleur ne me convient pas", "return", "polo", "color", "fr")["stage"], "condition")
        new = self.chat("It's intact and complete", "attest", "polo")["choices"][0]
        self.assertNotEqual(old, new)
        self.assertEqual(self.chat("non", "no", "polo", lang="fr")["view"]["notice"], "canceled")
        self.assertNotIn("return_id", self.post(**new))
        self.assertEqual(self.rows()[1], [])

    def test_boutique_questions_and_corrections(self):
        for text, reply in (("Coucou", "welcome"), ("Salut Lou", "welcome"),
                            ("Tu peux faire quoi ?", "help"), ("Je peux parler à quelqu’un ?", "limits"),
                            ("Bonjour c’est pour une question sur le polo", "ask"),
                            ("Doit-il être neuf ?", "limits"), ("Retour en magasin ?", "limits")):
            self.assertEqual(self.chat(text, reply, lang="fr")["view"]["reply"], reply)
        self.assertEqual(self.chat("Combien de temps ?", "window", "polo", lang="fr")["view"]["facts"][0]["remaining"], 8)
        self.post(action="example", value="LAB-COAST-8201", locale="fr")
        self.assertEqual(self.chat("L’eau de toilette", "return", "fragrance")["view"]["notice"], "denied")
        self.assertIsNone(self.chat("Le retour en boutique est possible ?", "limits")["view"]["notice"])
        self.assertEqual(self.chat("le pull alors", "return", "sweater")["view"]["item"], "C8201-B")
        self.assertEqual(self.chat("pas sûr", "fit", "sweater")["view"]["reply"], "fit")
        self.assertEqual(self.chat("trop petit mais trop grand", "fit", "sweater")["stage"], "reason")
        corrected = self.chat("pas trop petit mais trop grand", "return", "sweater", "too_big", "fr")
        self.assertIn("trop grand", corrected["view"]["reason"])
        color = self.chat("le coloris ne me va pas", "return", "sweater", "color", "fr")
        self.assertIn("couleur", color["view"]["reason"])
        self.post(action="change")
        self.assertEqual(self.chat("la maille", "return", "sweater")["view"]["item"], "C8201-B")
        self.assertEqual(self.rows(), ([], []))

    def test_contacts_unknown_text_and_order_details_never_reach_transport(self):
        for private in ("x@private.example", "０６１２３４５６７８", "tel 555-0104", "123 Main Street",
                        "rue des fleurs", "LAB-NORTH-7101", "N7101-A", "https://private.example",
                        "注文番号７１０１", "住所は架空", "@somebody", "customer_id", "19", "x" * 241,
                        "LAB-NORTH-7102", "8203", "LAB-COAST-7101", "7101 sweater", "abc at private dot example",
                        "7101 days", "A30 jours", "30 12 days", "30 days 12 days", "tel 30 jours",
                        "注文番号３０日間", "30 days @somebody", "id 15 days", "30 jours 12"):
            self.post(400, action="chat", message=f"My polo {private}")
        self.assertNotIn("My polo", self.logs.getvalue())
        self.assertEqual(self.calls, [])
        self.chat("hi " * 80, "welcome")

    def test_invalid_actions_and_legacy_http_cannot_bypass_inference(self):
        for action in (None, "start", "example", "present", "reset", "resume", "confirm", "condition_ok",
                       "item", "change", "cancel", "human", "reason"):
            self.post(400, action=action, message="unexpected", value="LAB-NORTH-7101")
        self.post(400, message="return the polo")
        self.post(400, action="example", value="LAB-NORTH-7102")
        self.post(400, action="chat", message="hello", locale="xx")
        self.post(400, action="start", value="LAB-NORTH-7101")
        self.post(400, action="chat", message="Hi", value=None)
        self.assertEqual(self.agent.sessions, {})
        self.assertEqual(self.calls, [])
        self.post(action="example", value="LAB-NORTH-7101")
        for action in ("condition_ok", "item", "change", "cancel", "present", "reset", "resume"):
            self.post(400, action=action, message="hidden")
        self.assertEqual(self.post(action="present")["stage"], "item")

    def test_shortcuts_refusal_cancel_and_reset(self):
        self.post(action="example", value="LAB-NORTH-7101")
        self.post(400, action="item", value="C8201-B")
        self.post(400, action="condition_ok")
        self.post(action="item", value="N7101-A")
        self.post(action="reason", value="too_small")
        denied = self.post(action="condition_no")
        self.assertTrue(denied["view"]["condition_failed"])
        self.post(action="change")
        self.post(action="item", value="N7101-A")
        self.post(action="reason", value="color")
        token = self.post(action="condition_ok")["choices"][0]
        self.assertEqual(self.post(action="cancel")["view"]["notice"], "canceled")
        self.assertNotIn("return_id", self.post(**token))
        self.post(action="reset")
        self.post(409, **token)
        self.assertEqual(self.rows()[1], [])
        self.assertNotIn("LAB-", str([packet for _, packet, _ in self.calls]))

    def test_invalid_output_and_failures_leave_attestation_retryable(self):
        self.failure = TimeoutError("private payload")
        self.chat("Hello", "welcome", status=503)
        self.assertEqual(self.agent.sessions, {})
        self.chat("My polo is too big", "return", "polo", "too_big")
        snapshot = repr(self.agent.sessions)
        for failure in ("duplicate", "missing", "truncated", "extra_part", "no_proof",
                        TimeoutError("private payload"), RuntimeError("private payload")):
            self.failure = failure
            self.post(503, action="condition_ok", locale="fr")
            self.assertEqual(repr(self.agent.sessions), snapshot)
        for invalid in ({"extra": True}, {"intent": "confirm"}, {"locale": "ja"}, {"focus": "sweater"},
                        {"reason": "other"}, {"decision": "category"}, {"message": "Your return is confirmed."},
                        {"message": "You have 30 days."}, {"message": "Visit https://private.example"}):
            self.fields = invalid
            self.post(503, action="condition_ok")
            self.assertEqual(repr(self.agent.sessions), snapshot)
        self.chat("香水を返品したいです", "return", "fragrance", lang="ja", status=503,
                  message="香水は衛生上の理由で返品対象外です。")
        self.assertEqual(repr(self.agent.sessions), snapshot)
        self.chat("I confirm", "attest", "polo", status=503)
        self.chat("Just a question", "ask", status=503, message="Just a question")
        self.assertEqual(self.rows(), ([], []))
        self.assertNotIn("private payload", self.logs.getvalue())
        review = self.post(action="condition_ok")
        self.assertEqual(review["stage"], "review")
        self.assertEqual(len(self.rows()[0]), 1)
        self.failure = TimeoutError()
        self.post(503, action="cancel")
        self.assertIn(review["choices"][0], self.post(action="present")["choices"])

    def test_busy_has_no_inference_or_state(self):
        with patch.object(runtime._slots, "acquire", return_value=False):
            self.post(429, action="chat", message="Hi")
        self.assertEqual(self.agent.sessions, {})
        self.assertEqual(self.chat("Hi", "welcome")["stage"], "intake")
