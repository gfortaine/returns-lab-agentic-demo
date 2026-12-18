from contextlib import closing, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from factory import confirmation_contract, vertex_intake
from factory.intake_fixtures import UTTERANCES
from returns_agent import Agent, ROOT
from server import make_handler


class ConversationTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory())
        self.path = Path(scratch) / "demo.sqlite3"
        self.agent = Agent(ROOT / "data/orders.json", self.path)
        self.handler = make_handler(self.agent)
        self.logs = self.enterContext(redirect_stdout(StringIO()))
        self.sid = None

    def post(self, status=200, **body):
        payload = json.dumps({"session": self.sid, **body}).encode()
        headers = ("POST /api/chat HTTP/1.1\r\nHost: localhost:8791\r\nContent-Type: application/json\r\n"
                   f"Content-Length: {len(payload)}\r\n\r\n")
        incoming = BytesIO(headers.encode() + payload)
        outgoing = bytearray()
        socket = SimpleNamespace(makefile=lambda *_: incoming, sendall=outgoing.extend)
        self.handler(socket, ("127.0.0.1", 1), SimpleNamespace(server_port=8791))
        head, data = outgoing.split(b"\r\n\r\n", 1)
        self.assertEqual(int(head.split()[1]), status)
        result = json.loads(data)
        if status == 200 and result["session"]:
            if self.sid:
                self.assertEqual(result["session"], self.sid)
            self.sid = result["session"]
        return result

    def chat(self, message, locale="en"):
        return self.post(action="chat", message=message, locale=locale)

    def rows(self):
        with closing(confirmation_contract.connect(str(self.path))) as db:
            return (db.execute("SELECT scope, line_id, reason FROM quotes").fetchall(),
                    db.execute("SELECT scope, line_id, reason FROM returns").fetchall())

    def test_window_followup_then_return_in_the_same_conversation(self):
        first = self.chat("Mon polo me serre aux épaules, combien de jours après la livraison pour vous le renvoyer ?", "fr")
        self.assertEqual(first["stage"], "intake")
        for part in ("18 jours", "02/10/2026", "20/10/2026", "8 jours"):
            self.assertIn(part, first["message"])
        self.assertEqual(first["view"]["focus"]["id"], "N7101-A")
        second = self.chat("et le pull ?", "fr")
        self.assertEqual(second["view"]["focus"]["id"], "C8201-B")
        for part in ("9 jours", "06/10/2026", "15/10/2026", "3 jours"):
            self.assertIn(part, second["message"])
        self.assertIn("あと3日", self.post(action="present", locale="ja")["message"])
        self.assertEqual(self.chat("alors je le renvoie", "fr")["stage"], "reason")
        fit = self.chat("The sweater swamps me")
        self.assertEqual(fit["stage"], "condition")
        self.assertEqual(fit["view"]["reason"], "It’s too big for me.")
        self.assertEqual(self.rows(), ([], []))

    def test_typed_review_correction_confirm_and_replay(self):
        self.chat("Le polo me serre. Jusqu’à quand puis-je le retourner ?", "fr")
        condition = self.chat("Alors je le renvoie", "fr")
        self.assertEqual(condition["stage"], "condition")
        self.assertEqual(condition["view"]["reason"], "C’est trop petit pour moi.")
        for text in ("oui", "intact ?", "si tout est intact et complet", "intact mais incomplet", "je confirme"):
            self.assertEqual(self.chat(text, "fr")["stage"], "condition")
        self.assertEqual(self.rows(), ([], []))
        review = self.chat("Oui, il est intact et complet, avec tous ses accessoires.", "fr")
        old = review["choices"][0]["value"]
        self.assertEqual(self.chat("Actually it’s the color")["stage"], "condition")
        self.assertEqual(self.post(action="confirm", value=old)["view"]["notice"], "stale")
        review = self.chat("はい、傷や破損はなく、付属品もすべて揃っています。", "ja")
        self.assertEqual(review["stage"], "review")
        token = review["choices"][0]["value"]
        self.assertNotEqual(token, old)
        for language in ("en", "ja", "fr"):
            translated = self.post(action="present", locale=language)
            self.assertEqual(translated["choices"][0]["value"], token)
        for message in ("yes", "je confirme", "はい", "confirm", "Would you confirm it?", "Can I exchange the sweater?"):
            self.assertNotIn("return_id", self.chat(message))
        self.assertEqual(self.post(action="resume")["choices"][0]["value"], token)
        self.post(status=400, action="chat", message="confirm", value=token)
        self.post(status=400, action="confirm", message="yes", value=token)
        self.assertEqual(self.rows()[1], [])
        saved = self.post(action="confirm", value=token)
        self.assertTrue(saved["return_id"])
        self.assertEqual(self.post(action="confirm", value=token), saved)
        self.assertEqual(self.rows()[1], [(self.sid, "N7101-A", "The color doesn’t suit me.")])
        self.assertEqual(self.post(action="present", locale="ja")["return_id"], saved["return_id"])

    def test_ambiguity_negation_and_interruptions(self):
        for text in ("I might send the polo back", "If I returned my sweater", "I don't want to return the polo",
                     "Je ne veux pas renvoyer le pull", "ポロシャツは返品したくありません", "セーターを返品しようか迷っています"):
            self.assertEqual(self.chat(text)["stage"], "intake")
        uncertain = self.chat("Polo or sweater, I want to return one")
        self.assertIn("C8201-B", uncertain["view"]["targets"])
        ambiguous = self.chat("Polo: too big or too small")
        self.assertEqual(ambiguous["view"]["reply"], "fit")
        self.assertNotIn("reason", ambiguous["view"])
        condition = self.chat("My polo feels a bit tight")
        for text, answer in (("Is the sweater washed?", "care"), ("Can I exchange my cardigan?", "exchange"),
                             ("送料は？", "shipping"), ("Et si j’ai retiré l’étiquette ?", "care"),
                             ("What’s the weather like for a sweater?", "limits"),
                             ("How long for the sweater?", "window"), ("not too big", "fit")):
            other = self.chat(text)
            self.assertEqual(other["view"]["reply"], answer)
            self.assertEqual(other["stage"], "condition")
            self.assertEqual(other["view"]["item"], "N7101-A")
            self.assertEqual(other["view"]["reason"], condition["view"]["reason"])
        corrected = self.chat("En fait, je veux retourner le pull, il est trop grand", "fr")
        self.assertEqual(corrected["view"]["item"], "C8201-B")
        self.assertEqual(corrected["view"]["reason"], "C’est trop grand pour moi.")
        self.assertEqual(self.rows(), ([], []))

    def test_examples_exceptions_and_public_scope(self):
        help_turn = self.chat("返品の条件を教えてください。", "ja")
        for part in ("18日", "9日", "付属品", "香水"):
            self.assertIn(part, help_turn["message"])
        for invalid in ("LAB-NORTH-7102", "8203", "LAB-COAST-7101", "7101 sweater"):
            result = self.chat(invalid)
            self.assertEqual(result["view"]["reply"], "unknown")
            self.assertNotIn("items", result["view"])
        late = self.chat("Return order lab north 7103")
        self.assertIn("2026-10-11", late["message"])
        self.assertEqual(late["view"]["notice"], "denied")
        pair = self.chat("注文番号8201です", "ja")
        self.assertEqual(set(pair["view"]["items"]), {"C8201-A", "C8201-B"})
        excluded = self.chat("香水を返品します", "ja")
        self.assertIn("対象外", excluded["message"])
        sweater = self.chat("What about the sweater?")
        self.assertIn("3 days left", sweater["message"])
        self.assertEqual(self.chat("I’ll send it back")["view"]["item"], "C8201-B")
        self.assertEqual(self.chat("色が似合いません", "ja")["stage"], "condition")
        quote = self.chat("Yes, it's undamaged and complete with all accessories")
        token = quote["choices"][0]["value"]
        scope = self.sid
        self.sid = None
        self.post(action="example", value="LAB-NORTH-7101")
        self.assertNotEqual(self.sid, scope)
        self.assertNotIn("return_id", self.post(action="confirm", value=token))
        self.agent.sessions[scope].updated -= 1801
        self.sid = scope
        self.assertIsNone(self.chat("return the polo")["session"])
        self.assertEqual(self.rows()[1], [])
        self.sid = None
        self.post(message="LAB-NORTH-7101 wrong@returns-lab.example")
        self.post(status=400, action="chat", message="return the polo")

    def vertex(self, generate):
        self.enterContext(patch.dict("os.environ", {"VERTEX_PROJECT": "returns-lab-demo"}))
        self.enterContext(patch.object(vertex_intake, "_attempts", 0))
        self.agent.model = vertex_intake.VertexIntent(generate=generate)
        return self.agent.model

    @staticmethod
    def response(text):
        return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}

    def test_novel_cues_are_semantic_bounded_and_advisory(self):
        packets = []

        def generate(url, body):
            self.assertIn("/locations/eu/", url)
            self.assertEqual(body["generationConfig"]["maxOutputTokens"], 384)
            self.assertEqual(body["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})
            packet = json.loads(body["contents"][0]["parts"][0]["text"])
            packets.append(packet)
            self.assertEqual(model.interpret(tuple(packet["cues"]), product=packet["product"],
                                             topic=packet["topic"], locale=packet["locale"]), {})
            return self.response('{"meaning":"too_big"}')

        model = self.vertex(generate)
        for locale, phrase, cues in [
            ("en", "My sweater sleeves swallow my hands", ["sleeve", "cover", "hand"]),
            ("fr", "Avec mon polo lever les bras devient un sport", ["raise", "arm", "effort"]),
            ("ja", "ニットの袖に指先が隠れる", ["sleeve", "hand", "cover"]),
        ]:
            self.sid = None
            answer = self.chat(phrase, locale)
            self.assertEqual(answer["intake_source"], "vertex_gemini")
            self.assertEqual(answer["view"]["suggestion"], "too_big")
            self.assertEqual(answer["stage"], "intake")
            self.assertNotIn("reason", answer["view"])
            self.assertEqual(packets[-1], {"product": "polo" if locale == "fr" else "sweater",
                                           "topic": "general", "locale": locale, "cues": cues})
            self.assertNotIn(phrase, self.logs.getvalue())
            self.assertNotIn(phrase, repr(self.agent.sessions))
            self.assertEqual(self.chat(phrase, locale), answer)
            self.assertEqual(self.chat("How long?")["intake_source"], "rules")
        self.assertEqual(len(packets), 3)
        self.assertEqual(self.rows(), ([], []))

    def test_only_latest_suggestion_can_supply_a_reason_not_attestation(self):
        phrase = "Les manches de ce polo me cachent entièrement les mains"
        offline = self.chat(phrase, "fr")
        self.assertEqual(offline["view"]["reply"], "fit")
        self.assertEqual(self.chat("Les manches sont trop longues", "fr")["view"]["item"], "N7101-A")
        self.vertex(lambda *_: self.response('{"meaning":"too_big"}'))
        for lang, yes, no in (("fr", "oui", "non"), ("en", "yes", "no"), ("ja", "はい", "いいえ")):
            self.sid = None
            self.assertEqual(self.chat(phrase, lang)["view"]["suggestion"], "too_big")
            self.assertEqual(self.chat(no, lang)["view"]["reply"], "fit")
            self.assertEqual(self.chat(yes, lang)["stage"], "intake")
            self.chat(phrase, lang)
            self.post(action="present", locale=lang)
            adopted = self.chat(yes, lang)
            self.assertEqual(adopted["intake_source"], "rules")
            self.assertEqual(adopted["stage"], "condition")
            self.assertEqual(adopted["view"]["item"], "N7101-A")
            self.assertEqual(self.post(action="present", locale="en")["view"]["reason"], "It’s too big for me.")
            self.assertEqual(self.chat(yes, lang)["view"]["reply"], "attest")
            self.chat("How long for the sweater?")
            self.assertEqual(self.chat(yes, lang)["stage"], "condition")
            self.assertEqual(self.chat("Then I’ll return it")["view"]["reply"], "which")
        self.assertEqual(self.rows(), ([], []))

    def test_review_assent_resume_and_reason_replacement(self):
        start = self.post(action="example", value="LAB-NORTH-7101", locale="fr")
        self.assertEqual(start["view"]["focus"]["id"], "N7101-A")
        self.assertIn("le polo", self.chat("Il est trop petit", "fr")["message"])
        review = self.chat("Il est intact et complet, accessoires inclus", "fr")
        old = review["choices"][0]
        for lang, phrase in (("fr", "oui je confirme"), ("en", "Yes, I confirm"), ("ja", "はい、確定して")):
            answer = self.chat(phrase, lang)
            self.assertEqual(answer["view"]["reply"], "confirm")
            self.assertIn(old, answer["choices"])
            self.assertIn(old, self.post(action="present", locale="fr")["choices"])
        self.chat("Doit-il être neuf ?", "fr")
        self.assertIn(old, self.post(action="resume")["choices"])
        self.assertEqual(self.chat("Je veux changer le motif", "fr")["stage"], "reason")
        self.assertNotIn("return_id", self.post(**old))
        self.assertEqual(self.chat("La couleur ne me convient pas", "fr")["stage"], "condition")
        new = self.chat("It's intact and complete")["choices"][0]
        self.assertNotEqual(old, new)
        self.assertEqual(self.chat("non", "fr")["view"]["notice"], "canceled")
        self.assertNotIn("return_id", self.post(**new))
        self.assertEqual(self.rows()[1], [])

    def test_boutique_questions_and_corrections(self):
        for text, reply in (("Coucou", "welcome"), ("Salut Lou", "welcome"),
                            ("Tu peux faire quoi ?", "help"), ("Je peux parler à quelqu’un ?", "support"),
                            ("Bonjour c’est pour une question sur le polo", "ask"),
                            ("Doit-il être neuf ?", "new"), ("Retour en magasin ?", "store")):
            self.assertEqual(self.chat(text, "fr")["view"]["reply"], reply)
        self.assertIn("8 jours", self.chat("Combien de temps ?", "fr")["message"])
        self.post(action="example", value="LAB-COAST-8201", locale="fr")
        self.assertEqual(self.chat("L’eau de toilette", "fr")["view"]["notice"], "denied")
        self.assertIsNone(self.chat("Le retour en boutique est possible ?", "fr")["view"]["notice"])
        self.assertEqual(self.chat("le pull alors", "fr")["view"]["item"], "C8201-B")
        self.assertEqual(self.chat("pas sûr", "fr")["view"]["reply"], "fit")
        self.assertEqual(self.chat("trop petit mais trop grand", "fr")["stage"], "reason")
        self.assertIn("trop grand", self.chat("pas trop petit mais trop grand", "fr")["view"]["reason"])
        self.assertIn("couleur", self.chat("le coloris ne me va pas", "fr")["view"]["reason"])
        self.post(action="change")
        self.assertEqual(self.chat("la maille", "fr")["view"]["item"], "C8201-B")
        self.assertEqual(self.rows(), ([], []))

    def test_contacts_unknown_text_and_order_details_never_reach_transport(self):
        sent = []

        def generate(url, body):
            sent.append(body)
            return self.response('{"meaning":"window"}')

        model = self.vertex(generate)
        stem = "My polo makes lifting my arms a workout"
        for private in ("x@private.example", "０６１２３４５６７８", "tel 555-0104", "123 Main Street",
                        "rue des fleurs", "LAB-NORTH-7101", "N7101-A", "https://private.example",
                        "注文番号７１０１", "住所は架空", "@somebody", "customer_id", "19"):
            self.chat(f"{stem} {private}")
            self.assertNotIn(private, self.logs.getvalue())
        self.assertEqual(model.interpret(("arm", "private"), product="polo", topic="general", locale="en"), {})
        self.assertEqual(model.interpret(("arm", "raise"), product="N7101-A", topic="general", locale="en"), {})
        self.assertEqual(sent, [])
        self.post(action="example", value="LAB-NORTH-7101")
        self.post(action="item", value="N7101-A")
        result = self.chat("quuxxyz lifting both arms is a workout")
        self.assertIn("8 days left", result["message"])
        self.assertEqual(result["stage"], "reason")
        self.assertEqual(len(sent), 1)
        packet = json.loads(sent[0]["contents"][0]["parts"][0]["text"])
        self.assertEqual(packet["topic"], "reason")
        for forbidden in ("quuxxyz", "LAB-", "N7101", "example", self.sid):
            self.assertNotIn(forbidden, json.dumps(sent))
        self.assertEqual(self.rows(), ([], []))

    def test_invalid_output_and_failures_share_the_legacy_budget(self):
        calls = []

        def generate(url, body):
            calls.append(url)
            if len(calls) == 1:
                self.assertNotIn("thinkingConfig", body["generationConfig"])
                self.assertEqual(body["generationConfig"]["maxOutputTokens"], 1024)
                return self.response('{"intent":"return","lang":"en"}')
            if len(calls) == 2:
                return self.response('{"meaning":"confirm"}')
            if len(calls) == 3:
                return self.response('{"meaning":"too_big","meaning":"color"}')
            if len(calls) == 4:
                return self.response('{"meaning":"window","prose":"private payload"}')
            if len(calls) == 5:
                raise TimeoutError("private payload")
            raise vertex_intake.VertexUnavailable("private payload")

        model = self.vertex(generate)
        model.predict(UTTERANCES["en"])
        for _ in range(7):
            answer = self.chat("My sweater sleeves swallow my hands")
            self.assertEqual(answer["intake_source"], "rules")
            self.assertEqual(answer["view"]["reply"], "fit")
            self.assertEqual(answer["stage"], "intake")
        self.assertEqual(vertex_intake.VertexIntent(generate=generate).predict(UTTERANCES["fr"]), {})
        self.assertEqual(len(calls), 6)
        self.assertNotIn("private payload", self.logs.getvalue())
        self.assertEqual(self.rows(), ([], []))
