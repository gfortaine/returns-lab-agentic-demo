"""Public actions, read-only grounding and guarded transitions into the return core."""
from datetime import date, timedelta
import re
from time import monotonic
from typing import TypedDict

from factory.intake_fixtures import GUIDED_ORDERS, PRODUCT
from returns_agent import Dialog, LANG, REASONS, item_name, item_variant
from returns_policy import MARKETS
from .guards import PRODUCT_NAMES, REMAINING, InvalidAnswer, attestation, check_query, explicit_reason, normalize
from .runtime import Busy, Unavailable, generate


class Expired(Exception):
    pass


class Fact(TypedDict):
    decision: str
    days: int
    delivery: str | None
    deadline: str | None
    remaining: int | None


def policy_facts(agent, s) -> dict[str, Fact]:
    facts = {}
    for product, (order, item) in agent.public.items():
        decision = agent.policy_reason(order, item)
        if not decision and agent.store.exists(order["order_id"], item["item_id"], scope=s.scope):
            decision = "already"
        days = MARKETS[order["market"]][0]
        delivery = order.get("delivery_date")
        end = (date.fromisoformat(delivery) + timedelta(days=days)
               if delivery and decision not in {"category", "status"} else None)
        facts[product] = Fact(decision=decision or "eligible", days=days, delivery=delivery,
                              deadline=end.isoformat() if end else None,
                              remaining=max(0, (end - agent.today).days) if end else None)
    return facts


TRANSACTIONS = {"confirm", "present", "reset"}
SHORTCUTS = {"example": "example", "item": "return", "reason": "return", "condition_ok": "attest",
             "condition_no": "refuse", "resume": "resume", "cancel": "cancel", "change": "change"}
TOPICS = {"window", "conditions", "eligibility", "variant"}
ACTIVE = {"reason", "condition", "review"}


def validate(body):
    if not isinstance(body, dict) or any(not isinstance(v, str) for k, v in body.items()
                                        if k != "session" or v is not None):
        raise ValueError()
    action, sid = body.get("action"), body.get("session")
    if (action not in TRANSACTIONS | SHORTCUTS.keys() | {"chat"} or body.get("locale", "en") not in LANG
            or (sid is not None and not re.fullmatch(r"[\w-]{32}", sid, re.ASCII))
            or (sid is None and action not in {"example", "chat"})):
        raise ValueError()
    fields = set(body) - {"session", "action", "locale"}
    if action == "chat":
        if fields != {"message"}:
            raise ValueError()
        check_query(body["message"])
    elif action in {"example", "item", "reason", "confirm"}:
        if fields != {"value"}:
            raise ValueError()
        value = body["value"]
        if action == "confirm":
            if not re.fullmatch(r"[\w-]{32}", value, re.ASCII):
                raise ValueError()
        elif value not in {"example": GUIDED_ORDERS, "item": PRODUCT, "reason": REASONS}[action]:
            raise ValueError()
    elif fields:
        raise ValueError()


def _products(agent, order_id):
    return [key for key, (order, _) in agent.public.items() if order["order_id"] == order_id]


def _simple_reply(text):
    simple = " ".join(re.sub(r"[,、。!.]", " ", text).split())
    if re.fullmatch(r"oui(?: merci)?|oui c'est (?:bien )?ca|exact(?:ement)?|c'est ca|yes(?: please)?|"
                    r"yeah|yep|that's right|yes that's right|はい|そうです|はい そうです", simple):
        return "yes"
    if re.fullmatch(r"non|non merci|no|nope|no thanks|いいえ|違います", simple):
        return "no"
    return None


def _packet(agent, s, body, lang, facts):
    action, value = body["action"], body.get("value")
    d = s.dialog
    active = PRODUCT.get(s.item_id)
    reason = next((key for key, labels in REASONS.items() if s.reason in labels.values()), None)
    state = dict(stage=s.stage, active=active, reason=reason, focus=d.focus, topic=d.topic,
                 notice=s.notice[0] if s.notice else None,
                 hint=d.hint, last=d.reply, suggestion=d.suggestion, selection=_products(agent, s.verified))
    packet = dict(locale=lang, state=state, facts=facts, today=agent.today.isoformat(),
                  required=["undamaged", "complete", "all_accessories"])
    if action == "chat":
        text = normalize(body["message"])
        named = [key for key, pattern in PRODUCT_NAMES.items() if re.search(pattern, text)]
        question = bool(re.search(r"\?|^(?:can i|could i|is it|how|what|when (?:can|do|is)|why|est-ce|puis-je|"
                                  r"combien|comment|pourquoi)\b|(?:ですか|ますか|でしょうか)。?$", text))
        declaration = (s.stage == "condition" and d.focus == active and d.reply not in {"which", "suggest"}
                       and attestation(body["message"]))
        packet.update(query=body["message"], declaration=declaration, named=named, question=question,
                      simple_reply=_simple_reply(text), explicit_reason=explicit_reason(text),
                      remaining_marker=REMAINING)
        return packet

    shortcut = dict(intent=SHORTCUTS[action], focus=active or "none", reason="none")
    if action == "example":
        products = _products(agent, value)
        if not products:
            raise ValueError()
        packet["selection"] = products
        shortcut["focus"] = products[0] if len(products) == 1 else "none"
    elif action == "item":
        choices = state["selection"] if s.stage == "item" else ()
        if d.reply == "which":
            choices = agent.public.keys()
        if PRODUCT[value] not in choices:
            raise ValueError()
        shortcut["focus"] = PRODUCT[value]
    elif action == "reason":
        if not ((s.stage == "reason" and not d.reply) or d.reply in {"suggest", "fit"}) or not d.focus:
            raise ValueError()
        shortcut.update(focus=d.focus, reason=value)
    elif action in {"condition_ok", "condition_no"}:
        if s.stage != "condition" or d.reply not in {None, "attest"} or active != d.focus:
            raise ValueError()
    elif action == "change":
        if s.stage not in ACTIVE | {"item"}:
            raise ValueError()
    elif s.stage not in ACTIVE:
        raise ValueError()
    packet["shortcut"] = shortcut
    return packet


def _guard(s, answer, packet):
    if "shortcut" in packet:
        return
    intent, focus = answer.intent, answer.focus
    active = PRODUCT.get(s.item_id)
    text = normalize(packet["query"])
    named = packet["named"]
    if (packet["simple_reply"] or intent in {"yes", "no"}) and intent != packet["simple_reply"]:
        raise InvalidAnswer()
    if (intent == "example" or (intent == "return" and packet["declaration"])
            or (intent in {"resume", "change_reason", "refuse", "cancel"} and s.stage not in ACTIVE)
            or (intent == "change" and not s.verified)
            or (intent == "attest" and (not packet["declaration"] or focus != active))
            or (intent in {"yes", "no"} and s.dialog.suggestion and focus not in {"none", s.dialog.focus})
            or (intent == "refuse" and (s.stage not in {"condition", "review"} or active != focus))
            or (answer.reason != "none" and intent != "suggest" and answer.reason != packet["explicit_reason"])):
        raise InvalidAnswer()
    if intent in {"return", "suggest", "fit"} | TOPICS:
        # An unresolved comparison or a side question is not permission to switch items.
        if ((named and focus not in named) or (len(named) > 1 and not re.search(
                r"\b(?:instead|meant|rather|plutot|en fait)\b|ではなく|じゃなく", text))
                or (not named and s.dialog.focus and focus not in {"none", s.dialog.focus})
                or (intent in {"return", "suggest"} and not named
                    and (focus != s.dialog.focus or (active and focus != active) or s.dialog.reply == "which"))):
            raise InvalidAnswer()
    if intent not in {"cancel", "change", "change_reason", "return", "refuse"}:
        return
    if packet["question"] or re.search(
            r"\b(?:maybe|might|perhaps|if|not sure|(?:don't|do not|no|not) (?:want|wish|change|return|send|damaged)|"
            r"never|peut-etre|si|pas sur|ne veux pas|ne souhaite pas|pas (?:changer|retourner|abime))\b|"
            r"迷っ|したくな|しません|しない", text):
        raise InvalidAnswer()
    if intent == "cancel" and not re.fullmatch(
            r"(?:(?:please |i want to )?cancel(?: (?:my |the )?(?:return|request))?|stop|"
            r"(?:(?:je veux|je souhaite) |j')?annul(?:er|e|ez)(?: (?:mon|le) retour)?|"
            r"(?:返品を)?キャンセル(?:します|して|したい)?|取り消して)[.!。]*", text):
        raise InvalidAnswer()
    if intent in {"change", "change_reason"}:
        if not re.search(r"\b(?:change|edit|correct|modifier|changer|corriger)\b|変更|変え|選び直", text):
            raise InvalidAnswer()
        if (intent == "change_reason") != bool(re.search(r"\b(?:reason|motif)\b|理由", text)):
            raise InvalidAnswer()
    if intent == "refuse" and not re.search(
            r"\b(?:damaged|incomplete|missing|abime|endommage|incomplet|manque)\b|傷があ|付属品がな|破損して", text):
        raise InvalidAnswer()
    if intent == "return" and answer.reason == "none":
        request = re.search(r"\b(?:return|send\b.*\bback|retour|retourn\w*|renvo\w*|rendre)\b|返品|返送|返したい", text)
        selection = named and re.fullmatch(
            r"(?:the |my |mon |le |la |l'|ce |cette )?(?:" + PRODUCT_NAMES[focus] +
            r")(?: alors| please|です|でお願いします)?[.!。]*", text)
        if not request and not selection:
            raise InvalidAnswer()


def _apply(agent, s, answer, body, lang, facts):
    intent = answer.intent
    focus = None if answer.focus == "none" else answer.focus
    reason = None if answer.reason == "none" else answer.reason
    active, previous = PRODUCT.get(s.item_id), s.dialog
    s.locale, s.notice = lang, None

    def step(action, value=None, message=""):
        agent._turn(s, message, action, value, lang)

    def open_order(order_id):
        # Only identities matched in agent.public are selectable.
        s.verified, s.stage = order_id, "item"
        s.set_item(None)

    if intent == "example":
        open_order(body["value"])
        s.dialog = Dialog(focus)
    elif intent == "resume":
        s.dialog = Dialog(active)
    elif intent == "change":
        s.dialog = Dialog()
        step("change")
    elif intent == "cancel":
        s.dialog = Dialog()
        step("cancel")
    elif intent == "attest":
        s.dialog = Dialog(active)
        step("condition_ok")
    elif intent == "refuse" or (intent == "no" and previous.reply in {None, "attest", "confirm"}
                                and s.stage in {"condition", "review"}):
        s.dialog = Dialog(active)
        if intent == "no" and s.stage == "review":
            step("cancel")
            s.dialog = Dialog()
        else:
            s.stage, s.token = "condition", None
            step("condition_no")
    elif intent in {"return", "change_reason"} or (intent == "yes" and previous.reply == "suggest"):
        if intent == "yes":
            focus, reason = previous.focus, previous.suggestion
        elif intent == "change_reason":
            focus = active
        elif focus == previous.focus and previous.hint:
            reason = reason or previous.hint
        s.dialog = Dialog(focus)
        if intent == "return" and active == focus and not reason and s.stage in {"condition", "review", "done"}:
            return
        order, item = agent.public[focus]
        if order["order_id"] != s.verified:
            open_order(order["order_id"])
        step("item", item["item_id"])
        if s.stage == "reason" and reason:
            step(None, message=REASONS[reason][lang])
    elif intent in {"yes", "no", "assent"}:
        if (intent == "yes" and s.stage in {"intake", "item"} and not s.item_id
                and previous.reply in {"window", "eligibility"} and previous.focus
                and facts[previous.focus]["decision"] == "eligible"):
            s.dialog = Dialog(previous.focus, reply="fit")
        elif previous.reply == "suggest" and intent == "no":
            s.dialog = Dialog(previous.focus, reply="fit")
        elif previous.reply == "which" or (active and previous.focus != active):
            s.dialog = Dialog(reply="which")
        else:
            reply = {"condition": "attest", "review": "confirm"}.get(s.stage, "pause")
            s.dialog = Dialog(active or previous.focus, reply=reply)
    elif intent == "which":
        s.dialog = Dialog(reply="which")
    elif intent in TOPICS:
        s.dialog = Dialog(focus, topic=intent, hint=reason, reply=intent)
    else:
        s.dialog = Dialog(focus or previous.focus, reply=intent,
                          suggestion=reason if intent == "suggest" else None)


def _presentation(agent, s, lang, facts):
    view = agent._view(s, lang)
    d = s.dialog
    if d.reply:
        view["reply"] = d.reply
    if d.suggestion:
        view["suggestion"] = d.suggestion
    if d.reply == "which":
        view["targets"] = {item["item_id"]: item_name(item, lang) for _, item in agent.public.values()}
    if d.focus:
        _, item = agent.public[d.focus]
        view["focus"] = dict(id=item["item_id"], name=item_name(item, lang), variant=item_variant(item, lang))
        if d.reply in TOPICS and facts[d.focus]["decision"] == "eligible":
            view["can_prepare"] = True
    if d.reply in TOPICS or (s.notice and s.notice[0] in {"denied", "already"}):
        view["facts"] = [
            dict(fact, name=item_name(agent.public[key][1], lang), today=agent.today.isoformat())
            for key, fact in facts.items() if not d.focus or key == d.focus
        ]
    if s.notice and s.notice[1] == "condition_fail":
        view.pop("facts", None)
        view["condition_failed"] = True
    result = dict(session=s.scope, locale=lang, stage=s.stage, choices=[], view=view)
    if s.stage == "review" and d.reply in {None, "confirm"}:
        result["choices"].append({"action": "confirm", "value": s.token})
    if s.stage == "done":
        result["return_id"] = s.return_id
    return result


def turn(agent, body, trace, inference_limit):
    validate(body)
    action = body["action"]
    fresh = body.get("session") is None
    sid, s = agent.session(body.get("session"), create=fresh, guided=True, touch=False)
    if not sid or s.scope != sid:
        raise Expired()
    if not s.lock.acquire(blocking=False):
        raise Busy()
    keep = not fresh
    try:
        lang = body.get("locale", s.locale)
        if action == "reset":
            keep = False
            return {"session": None}
        if action == "confirm":
            agent._turn(s, "", "confirm", body["value"], lang)
            s.dialog = Dialog(PRODUCT.get(s.item_id))
        facts = policy_facts(agent, s) if action != "confirm" or s.notice else {}
        if action not in TRANSACTIONS:
            packet = _packet(agent, s, body, lang, facts)
            if not inference_limit.admit():
                raise Busy()
            try:
                answer = generate(packet, trace)
                _guard(s, answer, packet)
            except (TimeoutError, Unavailable, InvalidAnswer):
                inference_limit.backoff()
                raise
            _apply(agent, s, answer, body, lang, facts)
        result = _presentation(agent, s, lang, facts)
        if action not in TRANSACTIONS:
            result.update(message=answer.message, turn_id=trace.turn_id, intake_source="vertex_gemini")
        keep = True
        s.updated = monotonic()
        return result
    finally:
        if not keep:
            with agent.lock:
                agent.sessions.pop(sid, None)
        s.lock.release()
