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

from factory.intake_fixtures import ALLOWED, GUIDED_ORDERS, UTTERANCES
from factory.storage import SqliteConfirmation
from returns_policy import MARKETS, exclusion

ROOT = Path(__file__).parent
ORDER_ID = re.compile(r"\bLAB-(?:NORTH|COAST)-[0-9]{4}\b", re.I | re.ASCII)
ITEM_ID = re.compile(r"\b[NC][0-9]{4}-[A-Z]\b", re.I | re.ASCII)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
HUMAN = re.compile(r"\b(?:human agent|real person|conseiller|agent humain)\b|担当者|オペレーター", re.I)
REASONS = {
    "en": ("Does not fit my desk.", "Too tall for the shelf"),
    "fr": ("Cet article ne tient pas sur mon bureau.",),
    "ja": ("机に収まりません。",),
}
CANONICAL_REASONS = {reason: reason for reasons in REASONS.values() for reason in reasons}
CANONICAL_REASONS.update({
    "Doesn't fit my desk.": REASONS["en"][0],
    "Doesn’t fit my desk.": REASONS["en"][0],
})
SHELF_REASON = {
    "en": REASONS["en"][1],
    "fr": "L’article est trop haut pour mon étagère.",
    "ja": "棚に入れるには高さがありすぎます。",
}


def translated_reason(reason, lang):
    return SHELF_REASON[lang] if reason == REASONS["en"][1] else REASONS[lang][0]


def item_name(item, lang):
    return item.get("names", {}).get(lang, item["name"])
LANG = {
    "en": {
        "identity": "To start a return, please enter the order ID and the email used to place the order.",
        "invalid": "I couldn't verify those details. Please check the order ID and purchase email and try again.",
        "item": "Which item would you like to return? Select it below or type its item ID.",
        "reason": "Type one of these fictional return reasons exactly: {reasons}",
        "condition": "Is the item complete and undamaged, with all components included?",
        "review": "Review this demo return: {item} from {order} ({market}). Reason: {reason} Confirm to save it, or change or cancel it.",
        "done": "Demo return saved. Receipt: {rid}. No payment, refund or shipment was made.",
        "denied": "This item isn't eligible: {why}.",
        "already": "A demo return already exists for this item. Nothing new was saved.",
        "stale": "That confirmation no longer applies. Please review the current request; nothing was created.",
        "canceled": "No return was created. You can start again when ready.",
        "handoff": "This demo has no support channel. No one was contacted and no return was created.",
        "status": "the order hasn't been delivered",
        "window": "it is outside the {days}-day return window",
        "category": "this category is excluded in {market}",
        "condition_fail": "the item must be complete and undamaged, with all components",
    },
    "fr": {
        "identity": "Pour commencer, indiquez le numéro de commande et l’adresse e-mail utilisée à l’achat.",
        "invalid": "Je n’ai pas pu vérifier ces informations. Vérifiez le numéro de commande et l’e-mail d’achat, puis réessayez.",
        "item": "Quel article souhaitez-vous retourner ? Choisissez-le ci-dessous ou saisissez sa référence.",
        "reason": "Saisissez exactement l’un des motifs de retour fictifs suivants : {reasons}",
        "condition": "L’article est-il complet, intact et accompagné de tous ses composants ?",
        "review": "Vérifiez ce retour fictif : {item}, commande {order} ({market}). Motif : {reason} Confirmez pour l’enregistrer, ou modifiez-le ou annulez-le.",
        "done": "Retour fictif enregistré. Reçu : {rid}. Aucun paiement, remboursement ni envoi n’a été effectué.",
        "denied": "Cet article ne peut pas être retourné : {why}.",
        "already": "Un retour fictif existe déjà pour cet article. Rien de nouveau n’a été enregistré.",
        "stale": "Cette confirmation n’est plus valable. Vérifiez la demande actuelle ; aucun retour n’a été créé.",
        "canceled": "Aucun retour n’a été créé. Vous pouvez recommencer quand vous le souhaitez.",
        "handoff": "Cette démo ne propose pas de support. Personne n’a été contacté et aucun retour n’a été créé.",
        "status": "la commande n’a pas été livrée",
        "window": "le délai de retour de {days} jours est dépassé",
        "category": "cette catégorie est exclue dans {market}",
        "condition_fail": "l’article doit être complet, intact et accompagné de tous ses composants",
    },
    "ja": {
        "identity": "返品手続きには、注文番号と購入時のメールアドレスを入力してください。",
        "invalid": "注文を確認できませんでした。注文番号と購入時のメールアドレスを確認して、再入力してください。",
        "item": "返品する商品を選ぶか、商品番号を入力してください。",
        "reason": "次の架空の返品理由をそのまま入力してください：{reasons}",
        "condition": "商品に破損がなく、部品や付属品がすべてそろっていますか？",
        "review": "デモの返品内容をご確認ください：{item}、注文番号 {order}（{market}）。理由：{reason}保存するには確定してください。変更やキャンセルもできます。",
        "done": "デモの返品を保存しました。受付番号：{rid}。支払い、返金、発送は行われていません。",
        "denied": "この商品は返品できません：{why}。",
        "already": "この商品のデモ返品は登録済みです。新しい返品は保存されていません。",
        "stale": "この確認は無効です。最新の内容をご確認ください。返品依頼は作成していません。",
        "canceled": "返品依頼は作成されませんでした。いつでも最初からやり直せます。",
        "handoff": "このデモにはサポート窓口がありません。連絡や返品の作成は行われていません。",
        "status": "注文がまだ配達されていません",
        "window": "{days}日間の返品期限を過ぎています",
        "category": "{market}では対象外のカテゴリです",
        "condition_fail": "破損がなく、すべての部品や付属品がそろっている必要があります",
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

    def set_item(self, item_id):
        self.item_id, self.reason, self.token, self.return_id = item_id, None, None, None


class Agent:
    def __init__(self, orders_file, returns_file, model=None):
        data = json.loads(Path(orders_file).read_text(encoding="utf-8"))
        self.today = date.fromisoformat(data["reference_date"])
        self.orders = {o["order_id"]: o for o in data["orders"]}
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
        if guided and (sid is not None or not isinstance(value, str) or value not in GUIDED_ORDERS or message):
            raise ValueError("Expected a public demo scenario and a new session.")
        sid,s = self.session(sid, create=action != "present", guided=guided)
        with s.lock:
            if guided:
                locale = locale if locale in LANG else "fr"
                self._turn(s, UTTERANCES[locale], None, None, locale)
                # Known guided intent takes precedence over the advisory intake classification.
                s.stage = "intake"
                ans = self._turn(s, f"{value} {GUIDED_ORDERS[value]}", None, None, locale)
            else:
                ans = self._turn(s, message, action, value, locale)
            lang = locale if action == "present" and locale in LANG else s.locale
            return {"session":sid, "locale":lang, "stage":s.stage, "intake_source":s.intake_source,
                    **ans, "view":self._view(s, lang)}

    def _view(self, s, lang):
        view = {"notice": s.notice[0] if s.notice else None}
        if s.verified:
            order = self.orders[s.verified]
            view.update(order=order["order_id"], market=order["market"],
                        items={i["item_id"]: item_name(i, lang) for i in order["items"]},
                        item=s.item_id)
        if s.stage == "reason":
            view["reasons"] = [
                {"key":"desk", "value":REASONS[lang][0], "label":REASONS[lang][0]},
                {"key":"shelf", "value":REASONS["en"][1], "label":SHELF_REASON[lang]},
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
            reason = translated_reason(s.reason, lang) if action == "present" else s.reason
            if reason and not reason.endswith((".", "!", "?", "。", "！", "？")):
                reason += "。" if lang == "ja" else "."
            return say("review", [{"action":"confirm","value":s.token},{"action":"change"},{"action":"cancel"}],
                       item=item_name(item, lang) if action == "present" else item["name"],
                       order=order["order_id"], market=order["market"], reason=reason)

        def items():
            return say("item", [{"action":"item","value":i["item_id"],
                                 "label":item_name(i, lang) if action == "present" else i["name"]}
                                for i in self.orders[s.verified]["items"]] + [{"action":"human"}])

        def reason_prompt():
            return say("reason", [{"action":"change"},{"action":"cancel"}],
                       reasons=", ".join(f"“{reason}”" for reason in REASONS[lang]))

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
                return say(key, choices, why=LANG[lang][why].format(days=MARKETS[market][0], market=market))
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
        return LANG[locale][why].format(days=MARKETS[market][0], market=market) if why else None

    def policy_reason(self, order, item):
        if order["status"]!="delivered" or not order.get("delivery_date"):
            return "status"
        return exclusion(order["market"], item["category"], date.fromisoformat(order["delivery_date"]), self.today)
