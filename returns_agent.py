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

from factory.intake_fixtures import ALLOWED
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
    stage: str = "intake"
    locale: str = "en"
    intake_source: str = "rules"
    updated: float = field(default_factory=time.monotonic)
    lock: object = field(default_factory=threading.Lock)

    def set_item(self, item_id):
        self.item_id, self.reason, self.token = item_id, None, None


class Agent:
    def __init__(self, orders_file, returns_file, model=None):
        data = json.loads(Path(orders_file).read_text(encoding="utf-8"))
        self.today = date.fromisoformat(data["reference_date"])
        self.orders = {o["order_id"]: o for o in data["orders"]}
        self.store = SqliteConfirmation(Path(returns_file), self.today)
        self.model = model
        self.sessions = {}
        self.lock = threading.Lock()

    def session(self, sid):
        with self.lock:
            now = time.monotonic()
            self.sessions = {key: value for key, value in self.sessions.items() if value.updated > now - 1800}
            if sid not in self.sessions:
                sid = secrets.token_urlsafe(24)
                if len(self.sessions) >= 500:
                    raise ValueError("Too many active sessions. Please try again later.")
                self.sessions[sid] = Session()
            s = self.sessions[sid]
            s.updated = now
            return sid, s

    def turn(self, sid=None, message="", action=None, value=None, locale=None):
        sid,s = self.session(sid)
        with s.lock:
            ans = self._turn(s, message, action, value, locale)
            return {"session":sid, "locale":s.locale, "stage":s.stage, "intake_source":s.intake_source, **ans}

    def _turn(self, s, raw_message, action, value, locale):
        message = raw_message.strip()
        if locale in LANG:
            s.locale = locale
        elif re.search(r"[ぁ-んァ-ン一-龯]", message):
            s.locale = "ja"
        elif re.search(r"\b(?:bonjour|retourner|retour|commande|article|souhaite)\b", message, re.I):
            s.locale = "fr"

        def say(key, choices=None, **kw):
            return {"message":LANG[s.locale][key].format(**kw), "choices":choices or []}

        def review():
            order = self.orders[s.verified]
            item = next(i for i in order["items"] if i["item_id"] == s.item_id)
            reason = s.reason
            if reason and not reason.endswith((".", "!", "?", "。", "！", "？")):
                reason += "。" if s.locale == "ja" else "."
            return say("review", [{"action":"confirm","value":s.token},{"action":"change"},{"action":"cancel"}],
                       item=item["name"], order=order["order_id"], market=order["market"], reason=reason)

        def items():
            return say("item", [{"action":"item","value":i["item_id"],"label":i["name"]}
                                for i in self.orders[s.verified]["items"]] + [{"action":"human"}])

        def reason_prompt():
            return say("reason", [{"action":"change"},{"action":"cancel"}],
                       reasons=", ".join(f"“{reason}”" for reason in REASONS[s.locale]))

        def handoff():
            s.token = None
            s.stage = "handoff"
            return say("handoff", [{"action":"reset"}])

        if action == "reset":
            s.intake_source = "rules"
            s.verified = s.candidate_id = None
            s.set_item(None)
            s.stage = "intake"
            return say("identity")
        if action == "cancel" or re.fullmatch(r"(?:cancel|stop|annuler|annulez|キャンセル)[.!]?", message, re.I):
            s.set_item(None)
            s.stage = "item" if s.verified else "intake"
            return say("canceled", [{"action":"change"}] if s.verified else [{"action":"reset"}])
        human = HUMAN.fullmatch(message.rstrip(".!?。！？")) if s.stage == "reason" else HUMAN.search(message)
        if action == "human" or human:
            return handoff()
        if action == "confirm":
            if (s.stage not in {"review", "done"} or not s.token or not value
                    or not hmac.compare_digest(s.token.encode(), value.encode())):
                return say("stale", review()["choices"] if s.stage == "review" else [{"action":"reset"}])
            order = self.orders[s.verified]
            item = next(i for i in order["items"] if i["item_id"] == s.item_id)
            # A token is only minted after condition attestation for the exact snapshot.
            why = self.policy(order,item,s.locale)
            if why:
                s.set_item(None)
                s.stage = "item"
                return say("denied", items()["choices"], why=why)
            receipt = self.store.commit(s.token, order, item, s.reason)
            if receipt is None:
                s.set_item(None)
                s.stage = "item"
                if self.store.exists(order["order_id"], item["item_id"]):
                    return say("already", items()["choices"])
                return say("stale", items()["choices"])
            rid = receipt.return_id
            s.stage = "done"
            return {**say("done", [{"action":"change"},{"action":"reset"}], rid=rid), "return_id":rid}
        if not s.verified:
            if s.stage == "handoff":
                return handoff()
            mid, em = ORDER_ID.search(message), EMAIL.search(message)
            if mid:
                s.candidate_id = mid.group().upper()
            if em:
                order = self.orders.get(s.candidate_id)
                known = order and hmac.compare_digest(order["customer_email"].casefold().encode(),
                                                       em.group().casefold().encode())
                if known:
                    s.verified,s.stage = order["order_id"],"item"
                    return items()
                return say("invalid")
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
            why = self.policy(order,item,s.locale)
            if why:
                return say("denied", items()["choices"], why=why)
            if self.store.exists(order["order_id"],item["item_id"]):
                return say("already", items()["choices"])
            s.set_item(wanted)
            s.stage = "reason"
            return reason_prompt()
        if s.stage == "reason":
            reason = CANONICAL_REASONS.get(message)
            if reason is None:
                return reason_prompt()
            s.reason = reason
            s.stage = "condition"
            return say("condition", [{"action":"condition_ok"},{"action":"condition_no"},{"action":"change"},{"action":"cancel"}])
        if s.stage == "condition":
            if action == "condition_no":
                s.set_item(None)
                s.stage = "item"
                return say("denied", items()["choices"], why=LANG[s.locale]["condition_fail"])
            if action == "condition_ok":
                order = self.orders[s.verified]
                item = next(i for i in order["items"] if i["item_id"] == s.item_id)
                why = self.policy(order, item, s.locale)
                if why:
                    s.set_item(None)
                    s.stage = "item"
                    return say("denied", items()["choices"], why=why)
                s.token = self.store.issue(order, item, s.reason)
                s.stage = "review"
                return review()
            return say("condition", [{"action":"condition_ok"},{"action":"condition_no"},{"action":"change"},{"action":"cancel"}])
        if s.stage == "review":
            if re.fullmatch(r"(?:no|non|いいえ)[.!]?",message,re.I):
                s.set_item(None)
                s.stage = "item"
                return say("canceled", items()["choices"])
            return review()
        if s.stage == "done":
            return items()
        return items()

    def policy(self, order, item, locale):
        copy = LANG[locale]
        if order["status"]!="delivered" or not order.get("delivery_date"):
            return copy["status"]
        market = order["market"]
        why = exclusion(market, item["category"], date.fromisoformat(order["delivery_date"]), self.today)
        return copy[why].format(days=MARKETS[market][0], market=market) if why else None
