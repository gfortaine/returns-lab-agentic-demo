"""Small return agent. The model may suggest intent, never authorize writes."""
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import hmac
import json
import re
import secrets
import threading
import time

import conversation
from factory.intake_fixtures import ALLOWED, GUIDED_ORDERS, UTTERANCES
from factory.storage import SqliteConfirmation
from returns_policy import MARKETS, exclusion

ROOT = Path(__file__).parent
ORDER_ID = re.compile(r"\bLAB-(?:NORTH|COAST)-[0-9]{4}\b", re.I | re.ASCII)
ITEM_ID = re.compile(r"\b[NC][0-9]{4}-[A-Z]\b", re.I | re.ASCII)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
HUMAN = re.compile(r"\b(?:human agent|real person|conseiller|agent humain)\b|担当者|オペレーター", re.I)
REASONS = {
    "too_small": {"fr": "C’est trop petit pour moi.", "en": "It’s too small for me.", "ja": "サイズが小さすぎました。"},
    "too_big": {"fr": "C’est trop grand pour moi.", "en": "It’s too big for me.", "ja": "サイズが大きすぎました。"},
    "color": {"fr": "La couleur ne me va pas.", "en": "The color doesn’t suit me.", "ja": "色が似合いませんでした。"},
}
# Keep prior API inputs and their original meanings out of the guided choices.
LEGACY_FIT = {"en": "Does not fit my desk.", "fr": "Cet article ne tient pas sur mon bureau.", "ja": "机に収まりません。"}
LEGACY_HEIGHT = {
    "en": "Too tall for the shelf",
    "fr": "L’article est trop haut pour mon étagère.",
    "ja": "棚に入れるには高さがありすぎます。",
}
REASON_LABELS = {text: labels for labels in (*REASONS.values(), LEGACY_FIT) for text in labels.values()}
REASON_LABELS[LEGACY_HEIGHT["en"]] = LEGACY_HEIGHT
CANONICAL_REASONS = {text: text for text in REASON_LABELS}
CANONICAL_REASONS.update({
    "Doesn't fit my desk.": LEGACY_FIT["en"],
    "Doesn’t fit my desk.": LEGACY_FIT["en"],
})


def translated_reason(reason, lang):
    return REASON_LABELS[reason][lang]


def item_name(item, lang):
    return item.get("names", {}).get(lang, item["name"])


def item_variant(item, lang):
    size = item["size"]
    if item["category"] == "apparel":
        size = LANG[lang]["size"].format(size=size)
    return f'{item["colors"][lang]} · {size}'


LANG = {
    "en": {
        "size": "Size {size}",
        "identity": "Use the demo order number and its fictional email address. Don’t enter personal details.",
        "invalid": "I couldn’t find a match. Please check the demo order number and fictional email address.",
        "item": "Which item would you like to return?",
        "reason": "Why would you like to return it?\n{reasons}",
        "condition": "Is the item undamaged and complete, including all accessories?",
        "review": "Please check your demo return: {item} ({variant}), order {order}. Reason: {reason} Confirm to save it, or change or cancel it.",
        "done": "Your demo return is confirmed. Reference: {rid}. Nothing will be charged, refunded or shipped.",
        "denied": "I can’t accept this return: {why}.",
        "already": "A demo return already exists for this item. Nothing new was saved.",
        "stale": "That confirmation no longer applies. Please review the current request; nothing was created.",
        "canceled": "No return was created. You can start again when ready.",
        "handoff": "This demo has no support channel. No one was contacted and no return was created.",
        "status": "the order hasn't been delivered",
        "window": "the {days}-day return window has closed",
        "chemical": "chemical treatments are excluded in {market}",
        "fragrance": "fragrances are excluded in {market}",
        "condition_fail": "the item must be undamaged and include all its parts and accessories",
    },
    "fr": {
        "size": "Taille {size}",
        "identity": "Utilisez le numéro et l’adresse e-mail de la commande fictive, sans saisir de données personnelles.",
        "invalid": "Je n’ai pas trouvé de correspondance. Vérifiez le numéro et l’adresse e-mail de la commande fictive.",
        "item": "Quel article souhaitez-vous retourner\u00a0?",
        "reason": "Pourquoi souhaitez-vous le retourner\u00a0?\n{reasons}",
        "condition": "L’article est-il intact et complet, avec tous ses accessoires\u00a0?",
        "review": "Vérifiez votre retour fictif\u00a0: {item} ({variant}), commande {order}. Motif\u00a0: {reason} Vous pouvez confirmer, modifier ou annuler.",
        "done": "Votre retour fictif est confirmé. Référence\u00a0: {rid}. Aucun paiement, remboursement ni envoi.",
        "denied": "{why}.",
        "already": "Un retour fictif existe déjà pour cet article. Rien de nouveau n’a été enregistré.",
        "stale": "Cette confirmation n’est plus valable. Vérifiez la demande actuelle ; aucun retour n’a été créé.",
        "canceled": "Aucun retour n’a été créé. Vous pouvez recommencer quand vous le souhaitez.",
        "handoff": "Cette démo ne propose pas de support. Personne n’a été contacté et aucun retour n’a été créé.",
        "status": "Votre commande n’a pas encore été livrée",
        "window": "Le délai de retour de {days} jours est dépassé",
        "chemical": "Les traitements chimiques ne sont pas repris dans cet exemple",
        "fragrance": "Les parfums ne sont pas repris dans cet exemple",
        "condition_fail": "L’article doit être intact et complet, avec tous ses accessoires",
    },
    "ja": {
        "size": "{size}サイズ",
        "identity": "デモ用の注文番号と架空のメールアドレスをお使いください。個人情報は入力しないでください。",
        "invalid": "注文が見つかりませんでした。デモ用の注文番号とメールアドレスをご確認ください。",
        "item": "どの商品を返品しますか？",
        "reason": "返品の理由をお聞かせください。\n{reasons}",
        "condition": "商品に傷や破損がなく、付属品もすべてそろっていますか？",
        "review": "デモの返品内容をご確認ください。{item}（{variant}）、注文番号：{order}。理由：{reason}確定、変更、キャンセルができます。",
        "done": "デモの返品を受け付けました。受付番号：{rid}。支払い・返金・発送は行われません。",
        "denied": "申し訳ありません。{why}。",
        "already": "この商品のデモ返品は登録済みです。新しい返品は保存されていません。",
        "stale": "この確認は無効です。最新の内容をご確認ください。返品依頼は作成していません。",
        "canceled": "返品依頼は作成されませんでした。いつでも最初からやり直せます。",
        "handoff": "このデモにはサポート窓口がありません。連絡や返品の作成は行われていません。",
        "status": "注文がまだ配達されていません",
        "window": "{days}日間の返品受付期間を過ぎています",
        "chemical": "この例では衣類用の薬剤は返品対象外です",
        "fragrance": "この例では香水は返品対象外です",
        "condition_fail": "傷や破損がなく、付属品がすべてそろった商品のみ返品できます",
    },
}


@dataclass
class Session:
    verified: str | None = None
    candidate_id: str | None = None
    item_id: str | None = None
    reason: str | None = None
    token: str | None = None
    return_id: str | None = None
    notice: tuple[str, str | None] | None = None
    stage: str = "intake"
    locale: str = "en"
    intake_source: str = "rules"
    updated: float = field(default_factory=time.monotonic)
    lock: object = field(default_factory=threading.Lock)
    scope: str = ""
    dialog: conversation.Dialog = field(default_factory=conversation.Dialog)

    def set_item(self, item_id):
        self.item_id, self.reason, self.token, self.return_id = item_id, None, None, None


class Agent:
    def __init__(self, orders_file, returns_file, model=None):
        data = json.loads(Path(orders_file).read_text(encoding="utf-8"))
        self.today = date.fromisoformat(data["reference_date"])
        self.orders = {o["order_id"]: o for o in data["orders"]}
        self.public = conversation.public_items(self.orders)
        self.store = SqliteConfirmation(Path(returns_file), self.today)
        self.model = model
        self.sessions = {}
        self.lock = threading.Lock()

    def session(self, sid, *, create=True, guided=False):
        with self.lock:
            now = time.monotonic()
            self.sessions = {key: value for key, value in self.sessions.items() if value.updated > now - 1800}
            if sid not in self.sessions:
                if not create:
                    return None, Session()
                sid = secrets.token_urlsafe(24)
                if len(self.sessions) >= 500:
                    raise ValueError("Too many active sessions. Please try again later.")
                self.sessions[sid] = Session(scope=sid if guided else "")
            s = self.sessions[sid]
            s.updated = now
            return sid, s

    def turn(self, sid=None, message="", action=None, value=None, locale=None):
        guided = action == "start"
        chat = action in {"chat", "example", "resume"}
        if guided and (sid is not None or not isinstance(value, str) or value not in GUIDED_ORDERS or message):
            raise ValueError("Expected a public demo scenario and a new session.")
        if chat and (not isinstance(message, str) or len(message) > 1000 or
                     (action == "chat" and (not message.strip() or value is not None)) or
                     (action != "chat" and message) or
                     (action == "example" and value not in GUIDED_ORDERS) or
                     (action == "resume" and (not sid or value is not None))):
            raise ValueError("Expected a public conversation turn.")
        if action == "confirm" and message:
            raise ValueError("Confirmation is a dedicated action.")
        sid,s = self.session(sid, create=action != "present" and not (chat and sid is not None),
                             guided=guided or chat)
        with s.lock:
            s.intake_source = "rules"
            if chat and sid is None:
                ans = {"message": LANG[locale if locale in LANG else s.locale]["stale"], "choices": []}
            elif chat:
                if not s.scope:
                    raise ValueError("Expected a public session.")
                if locale in LANG:
                    s.locale = locale
                elif re.search(r"[ぁ-んァ-ン一-龯]", message):
                    s.locale = "ja"
                elif re.search(r"\b(?:bonjour|mon|retourner|retour|commande|article|souhaite|je|jours|pull)\b", message, re.I):
                    s.locale = "fr"
                ans = conversation.respond(self, s, action, message, value, REASONS)
            elif action == "present" and s.dialog.reply:
                ans = conversation.present(self, s, locale if locale in LANG else s.locale)
            elif guided:
                locale = locale if locale in LANG else "fr"
                self._turn(s, UTTERANCES[locale], None, None, locale)
                # Known guided intent takes precedence over the advisory intake classification.
                s.stage = "intake"
                ans = self._turn(s, f"{value} {GUIDED_ORDERS[value]}", None, None, locale)
            else:
                if action != "present":
                    focus = conversation.PRODUCT.get(s.item_id) if action == "condition_no" else None
                    s.dialog = conversation.Dialog(focus=focus)
                ans = self._turn(s, message, action, value, locale)
                if s.scope and action == "item" and value in conversation.PRODUCT and s.verified:
                    if any(item["item_id"] == value for item in self.orders[s.verified]["items"]):
                        s.dialog.focus = conversation.PRODUCT[value]
            lang = locale if action == "present" and locale in LANG else s.locale
            if s.scope and s.stage == "condition" and not s.notice and not s.dialog.reply:
                key = next((key for key, labels in REASONS.items() if s.reason in labels.values()), None)
                product = conversation.PRODUCT.get(s.item_id)
                if key and product in {"polo", "sweater"}:
                    ans["message"] = conversation.condition_prompt(lang, product, key)
            return {"session":sid, "locale":lang, "stage":s.stage, "intake_source":s.intake_source,
                    **ans, "view":self._view(s, lang)}

    def _view(self, s, lang):
        view = {"notice": s.notice[0] if s.notice else None}
        if s.verified:
            order = self.orders[s.verified]
            view.update(order=order["order_id"], market=order["market"],
                        items={i["item_id"]: item_name(i, lang) for i in order["items"]},
                        variants={i["item_id"]: item_variant(i, lang) for i in order["items"]},
                        item=s.item_id)
        reply = s.dialog.reply
        if reply:
            view["reply"] = reply.key
            if reply.suggestion:
                view["suggestion"] = reply.suggestion
            if reply.key in {"which", "pair"}:
                view["targets"] = {item["item_id"]: item_name(item, lang)
                                   for order, item in self.public.values()
                                   if reply.key == "which" or order["order_id"] == "LAB-COAST-8201"}
        focus = conversation.PRODUCT.get(s.item_id) or s.dialog.focus
        if s.scope and focus in self.public:
            order, item = self.public[focus]
            view["focus"] = {"id": item["item_id"], "name": item_name(item, lang),
                             "variant": item_variant(item, lang)}
            if reply and reply.product == focus and not self.policy_reason(order, item):
                view["can_prepare"] = True
        if s.stage == "reason" or (reply and reply.key in {"fit", "suggest"}):
            view["reasons"] = [
                {"key":key, "value":labels[lang], "label":labels[lang]}
                for key, labels in REASONS.items()
            ]
        if s.reason:
            view["reason"] = translated_reason(s.reason, lang)
        return view

    def _turn(self, s, raw_message, action, value, locale):
        message = "" if action == "present" else raw_message.strip()
        if action == "present":
            lang = locale if locale in LANG else s.locale
        else:
            s.notice = None
            if locale in LANG:
                s.locale = locale
            elif re.search(r"[ぁ-んァ-ン一-龯]", message):
                s.locale = "ja"
            elif re.search(r"\b(?:bonjour|retourner|retour|commande|article|souhaite)\b", message, re.I):
                s.locale = "fr"
            lang = s.locale

        def say(key, choices=None, **kw):
            return {"message":LANG[lang][key].format(**kw), "choices":choices or []}

        def review():
            order = self.orders[s.verified]
            item = next(i for i in order["items"] if i["item_id"] == s.item_id)
            reason = translated_reason(s.reason, lang)
            if reason and not reason.endswith((".", "!", "?", "。", "！", "？")):
                reason += "。" if lang == "ja" else "."
            return say("review", [{"action":"confirm","value":s.token},{"action":"change"},{"action":"cancel"}],
                       item=item_name(item, lang), variant=item_variant(item, lang),
                       order=order["order_id"], reason=reason)

        def items():
            return say("item", [{"action":"item","value":i["item_id"],
                                 "label":item_name(i, lang)}
                                for i in self.orders[s.verified]["items"]] + [{"action":"human"}])

        def reason_prompt():
            return say("reason", [{"action":"change"},{"action":"cancel"}],
                       reasons="\n".join(f"- {reason[lang]}" for reason in REASONS.values()))

        def condition():
            return say("condition", [{"action":"condition_ok"},{"action":"condition_no"},
                                     {"action":"change"},{"action":"cancel"}])

        def done():
            return {**say("done", [{"action":"change"},{"action":"reset"}], rid=s.return_id),
                    "return_id":s.return_id}

        def notice(key, choices, why=None):
            s.notice = (key, why)
            return show_notice(key, choices, why)

        def show_notice(key, choices, why):
            if why:
                market = self.orders[s.verified]["market"]
                return say(key, choices, why=self.policy_message(why, market, lang))
            return say(key, choices)

        def handoff():
            s.token = None
            s.stage = "handoff"
            return say("handoff", [{"action":"reset"}])

        if action == "present":
            if s.stage == "done":
                return done()
            current = {
                "item": items, "reason": reason_prompt, "condition": condition, "review": review,
                "handoff": lambda: say("handoff", [{"action":"reset"}]),
            }.get(s.stage, lambda: say("identity"))()
            if s.notice:
                key, why = s.notice
                return show_notice(key, current["choices"], why)
            return current

        if action == "reset":
            s.intake_source = "rules"
            s.verified = s.candidate_id = None
            s.set_item(None)
            s.stage = "intake"
            return say("identity")
        if action == "cancel" or re.fullmatch(r"(?:cancel|stop|annuler|annulez|キャンセル)[.!]?", message, re.I):
            s.set_item(None)
            s.stage = "item" if s.verified else "intake"
            return notice("canceled", [{"action":"change"}] if s.verified else [{"action":"reset"}])
        human = HUMAN.fullmatch(message.rstrip(".!?。！？")) if s.stage == "reason" else HUMAN.search(message)
        if action == "human" or human:
            return handoff()
        if action == "confirm":
            if (s.stage not in {"review", "done"} or not s.token or not value
                    or not hmac.compare_digest(s.token.encode(), value.encode())):
                return notice("stale", review()["choices"] if s.stage == "review" else [{"action":"reset"}])
            order = self.orders[s.verified]
            item = next(i for i in order["items"] if i["item_id"] == s.item_id)
            # A token is only minted after condition attestation for the exact snapshot.
            why = self.policy_reason(order,item)
            if why:
                s.set_item(None)
                s.stage = "item"
                return notice("denied", items()["choices"], why)
            receipt = self.store.commit(s.token, order, item, s.reason, scope=s.scope)
            if receipt is None:
                s.set_item(None)
                s.stage = "item"
                if self.store.exists(order["order_id"], item["item_id"], scope=s.scope):
                    return notice("already", items()["choices"])
                return notice("stale", items()["choices"])
            s.return_id = receipt.return_id
            s.stage = "done"
            return done()
        if not s.verified:
            if s.stage == "handoff":
                return handoff()
            mid, em = ORDER_ID.search(message), EMAIL.search(message)
            if mid:
                s.candidate_id = mid.group().upper()
            if em:
                order = self.orders.get(s.candidate_id)
                email = order["customer_email"].casefold() if order else None
                if (email and (not s.scope or email == GUIDED_ORDERS.get(s.candidate_id))
                        and hmac.compare_digest(email.encode(), em.group().casefold().encode())):
                    s.verified,s.stage = order["order_id"],"item"
                    return items()
                return notice("invalid", [])
            if self.model and raw_message in ALLOWED:
                pred = self.model.predict(raw_message)
                if pred.get("intent") in {"return","human","unsupported","uncertain"}:
                    s.intake_source = getattr(self.model, "source", "local_model")
                if not locale and pred.get("lang") in LANG:
                    s.locale = pred["lang"]
                if pred.get("intent") in {"human","unsupported"}:
                    return handoff()
            return say("identity")
        if s.stage == "handoff":
            return handoff()
        mid = ITEM_ID.fullmatch(message) if s.stage == "reason" else ITEM_ID.search(message)
        if action == "change":
            s.set_item(None)
            s.stage = "item"
            return items()
        if action == "item" or (mid and s.stage in {"item","condition","reason","review","done"}):
            wanted = value if action == "item" else mid.group().upper()
            s.set_item(None)
            s.stage = "item"
            order = self.orders[s.verified]
            item = next((i for i in order["items"] if i["item_id"] == wanted),None)
            if not item:
                return items()
            why = self.policy_reason(order,item)
            if why:
                return notice("denied", items()["choices"], why)
            if self.store.exists(order["order_id"], item["item_id"], scope=s.scope):
                return notice("already", items()["choices"])
            s.set_item(wanted)
            s.stage = "reason"
            return reason_prompt()
        if s.stage == "reason":
            reason = CANONICAL_REASONS.get(message)
            if reason is None:
                return reason_prompt()
            s.reason = reason
            s.stage = "condition"
            return condition()
        if s.stage == "condition":
            if action == "condition_no":
                s.set_item(None)
                s.stage = "item"
                return notice("denied", items()["choices"], "condition_fail")
            if action == "condition_ok":
                order = self.orders[s.verified]
                item = next(i for i in order["items"] if i["item_id"] == s.item_id)
                why = self.policy_reason(order, item)
                if why:
                    s.set_item(None)
                    s.stage = "item"
                    return notice("denied", items()["choices"], why)
                s.token = self.store.issue(order, item, s.reason, scope=s.scope)
                s.stage = "review"
                return review()
            return condition()
        if s.stage == "review":
            if re.fullmatch(r"(?:no|non|いいえ)[.!]?",message,re.I):
                s.set_item(None)
                s.stage = "item"
                return notice("canceled", items()["choices"])
            return review()
        if s.stage == "done":
            return items()
        return items()

    def policy(self, order, item, locale):
        market = order["market"]
        why = self.policy_reason(order, item)
        return self.policy_message(why, market, locale) if why else None

    @staticmethod
    def policy_message(why, market, locale):
        days, excluded = MARKETS[market]
        return LANG[locale][excluded if why == "category" else why].format(days=days, market=market)

    def policy_reason(self, order, item):
        if order["status"]!="delivered" or not order.get("delivery_date"):
            return "status"
        return exclusion(order["market"], item["category"], date.fromisoformat(order["delivery_date"]), self.today)
