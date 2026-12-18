"""Public boutique conversation. Keep only resolved fixture keys and finite dialogue cues."""
from dataclasses import dataclass
from datetime import date, timedelta
import re

from factory.conversation_signals import CONTACT, MEANINGS, normalize, signals
from factory.intake_fixtures import GUIDED_ORDERS
from returns_policy import MARKETS


LINES = {"polo": "N7101-A", "cardigan": "N7103-A", "fragrance": "C8201-A", "sweater": "C8201-B"}
PRODUCT = {line: key for key, line in LINES.items()}
NAMES = {
    "polo": r"\b(?:polos?|pique|forest green|vert foret)\b|ポロ(?:シャツ)?|鹿の子",
    "cardigan": r"\b(?:cardigans?|gilets?|merinos?|burgundy|bordeaux|cardi)\b|カーデ|メリノ|ボルドー",
    "fragrance": r"\b(?:parfums?|fragrances?|perfumes?|scent|eau de toilette|edt|flacon|cologne|amber|ambre)\b|香水|オードトワレ|フレグランス",
    "sweater": r"\b(?:pull(?:-over)?|pullovers?|sweaters?|jumpers?|knit(?:wear)?|maille|torsade|ecru)\b|ニット|セータ|エクリュ",
}
ORDER = re.compile(r"(?<![a-z0-9])(?:lab[ -]*)?(?:(north|coast)[ -]*)?([0-9]{4})(?![a-z0-9])")
LINE = re.compile(r"(?<![a-z0-9])[nc]\d{4}-[a-z](?![a-z0-9])")


@dataclass
class Reply:
    key: str
    product: str | None = None
    suggestion: str | None = None


@dataclass
class Dialog:
    focus: str | None = None
    topic: str = "general"
    hint: str | None = None
    reply: Reply | None = None


def public_items(orders):
    return {PRODUCT[item["item_id"]]: (order, item)
            for key, email in GUIDED_ORDERS.items()
            if (order := orders.get(key)) and order["customer_email"] == email
            for item in order["items"] if item["item_id"] in PRODUCT}


def references(text, catalog):
    """Resolve only public references; never fall through from an unknown ID to a name."""
    products = set()
    orders = set()
    for ref in LINE.findall(text):
        key = PRODUCT.get(ref.upper())
        if key not in catalog:
            return None
        products.add(key)
    text = LINE.sub(" ", text)
    for market, number in ORDER.findall(text):
        order = next((key for key in GUIDED_ORDERS if key.endswith(number)), None)
        if not order or (market and market.upper() not in order):
            return None
        orders.add(order)
    remainder = ORDER.sub(" ", text)
    if re.search(r"\blab\b|[0-9]{3}|(?:order|commande|注文番号)\s*#?\s*\d", remainder):
        return None
    for key, pattern in NAMES.items():
        if re.search(pattern, remainder):
            products.add(key)
    if not products <= catalog.keys() or len(orders) > 1:
        return None
    order = next(iter(orders), None)
    if order:
        members = {key for key, (o, _) in catalog.items() if o["order_id"] == order}
        if not members or not products <= members:
            return None
        if not products:
            products = members
    return products, order


def names_item(text, key, item, lang):
    if text == normalize(item.get("names", {}).get(lang, item["name"])):
        return True
    return bool(re.fullmatch(
        r"(?:the |my |mon |ma |le |la |l'|c'est |ce |cette |it's |un |une |私の|この|あの|返品は|商品は)*"
        r"(?:" + NAMES[key] + r")(?: en (?:coton pique|merinos)| torsade| shirt|です|でお願いします|をお願いします)?"
        r"(?:,? (?:alors|merci|s'il vous plait|please|then))?[.!。]*",
        text))


def local(lang, fr, en, ja):
    return {"fr": fr, "en": en, "ja": ja}[lang]


def explain(agent, lang, product, topic):
    def say(*strings):
        return local(lang, *strings)

    state = say("L’article doit être intact et complet, avec tous ses accessoires.",
                "It must be undamaged and complete, with all accessories.",
                "傷や破損がなく、付属品がすべてそろっていることが条件です。")
    if not product:
        north, coast = MARKETS["NORTH"][0], MARKETS["COAST"][0]
        windows = say(f"Après la livraison, comptez {north} jours pour le polo ou le cardigan, {coast} pour le pull.",
                      f"From delivery, allow {north} days for the polo or cardigan, {coast} for the sweater.",
                      f"配達日を0日目として、ポロシャツとカーディガンは{north}日間、ニットは{coast}日間です。")
        if topic == "window":
            return windows
        exceptions = say("Dans ces exemples, le parfum est exclu.",
                         "In these examples, fragrance is excluded.", "このデモの香水は対象外です。")
        return " ".join((state, exceptions, windows))

    order, item = agent.public[product]
    name = item.get("names", {}).get(lang, item["name"])
    market = order["market"]
    days = MARKETS[market][0]
    why = agent.policy_reason(order, item)
    if why in {"status", "category"}:
        reason = agent.policy_message(why, market, lang)
        message = say(f"{name} : {reason}.", f"{name}: {reason}.", f"{name}：{reason}。")
        if why == "category" and item["category"] == "fragrance":
            message = say("Le parfum de cette commande est exclu des retours. Je peux vérifier le pull séparément.",
                          "This order excludes fragrances from returns. I can check the sweater separately.",
                          "この注文の香水は返品対象外です。ニットは別に確認できます。")
        if why == "category" and topic == "window":
            message += say(f" Le délai de {days} jours ne s’applique donc pas à cet article.",
                           f" The {days}-day window doesn’t apply to this item.",
                           f"{days}日間の返品期間は適用されません。")
        return message

    delivery = date.fromisoformat(order["delivery_date"])
    end = delivery + timedelta(days=days)
    left = (end - agent.today).days

    def stamp(day):
        return say(day.strftime("%d/%m/%Y"), day.isoformat(), f"{day.year}年{day.month}月{day.day}日")

    dates = say(f"{name} : {days} jours après la livraison du {stamp(delivery)}, jusqu’au {stamp(end)} inclus.",
                f"{name}: {days} days from delivery on {stamp(delivery)}, through {stamp(end)} inclusive.",
                f"{name}は配達日（{stamp(delivery)}）の翌日から数えて{days}日間、{stamp(end)}までです。")
    if why == "window":
        return dates + " " + say("Le délai est dépassé, je ne peux plus accepter ce retour.",
                                 "The window has closed, so this return isn’t eligible.",
                                 "期限を過ぎているため返品できません。")
    remaining = say(f"Au {stamp(agent.today)}, il reste {left} jour{'s' if left != 1 else ''}.",
                    f"As of {stamp(agent.today)}, {left} day{'s' if left != 1 else ''} left.",
                    f"{stamp(agent.today)}時点であと{left}日です。")
    if left == 0:
        remaining = say("C’est le dernier jour.", "Today is the last day.", "本日が最終日です。")
    if topic == "window":
        return f"{dates} {remaining}"
    if topic == "conditions":
        return f"{name} — {state}"
    return f"{dates} {remaining} {state}"


def condition_prompt(lang, product, reason):
    item = {
        "polo": local(lang, "le polo", "the polo", "ポロシャツ"),
        "sweater": local(lang, "le pull", "the sweater", "ニット"),
    }[product]
    concern = {
        "too_small": local(lang, "est un peu juste", "feels too snug", "が少しきつい"),
        "too_big": local(lang, "est trop grand", "feels too big", "が大きすぎる"),
        "color": local(lang, "n’est pas de la couleur souhaitée", "isn’t the right color", "の色が合わない"),
    }[reason]
    return local(lang, f"Je comprends, {item} {concern}. Est-il intact et complet, avec tous ses accessoires ?",
                 f"Got it, {item} {concern}. Is it undamaged and complete, with all accessories?",
                 f"{item}{concern}のですね。傷や破損はなく、付属品もすべてそろっていますか？")


def present(agent, s, lang):
    """Re-render the last conversational answer without reinterpreting or issuing a quote."""
    reply = s.dialog.reply
    key, product = reply.key, reply.product

    def say(*strings):
        return local(lang, *strings)

    if key in {"conditions", "eligibility", "window"}:
        message = explain(agent, lang, product, key)
    elif key == "variant":
        item = agent.public[product][1]
        name = item.get("names", {}).get(lang, item["name"])
        color, size = item["colors"][lang], item["size"]
        message = f"{name} · {color} · {size}"
    elif key == "suggest":
        message = {
            "too_small": say("La coupe vous serre, c’est bien ça ?", "Does it feel too snug?", "少しきついということでしょうか？"),
            "too_big": say("Vous le trouvez trop ample ?", "Does it feel too roomy?", "少し大きすぎますか？"),
            "color": say("C’est la couleur qui ne vous convient pas ?", "Is it the color that doesn’t suit you?", "色が合わないということですか？"),
        }[reply.suggestion]
    else:
        message = {
            "welcome": say("Bonjour ! Dites-moi, que souhaitez-vous savoir ?", "Hi! What would you like to know?",
                           "こんにちは。何をお知りになりたいですか？"),
            "ask": say("Bien sûr ! Vous voulez connaître le délai, vérifier l’état requis ou préparer un retour ?",
                       "Of course! Would you like to check the deadline, check the condition required or start a return?",
                       "はい。返品期限や商品の状態についてのご質問ですか？ それとも返品のお手続きですか？"),
            "help": say("Je peux vérifier les délais et les conditions ou préparer un retour fictif. On regarde le polo, le cardigan, le pull ou le parfum ?",
                        "I can check deadlines and conditions or help prepare a demo return. Shall we look at the polo, cardigan, sweater or fragrance?",
                        "返品期限や条件の確認、デモの返品手続きができます。ポロシャツ、カーディガン、ニット、香水のどれにしますか？"),
            "store": say("La démo ne précise pas si le retour en boutique est possible. Je peux vérifier le délai ou l’état requis.",
                         "The demo doesn’t specify whether in-store returns are possible. I can check the deadline or required condition.",
                         "店頭返品については規定がありません。返品期限と商品の状態なら確認できます。"),
            "new": say("La démo ne dit pas qu’il faut un article neuf. Elle exige qu’il soit intact et complet, accessoires inclus.",
                       "The demo doesn’t specify whether it must be new. It must be undamaged and complete, including accessories.",
                       "新品である必要があるかは規定されていません。傷や破損がなく、付属品がそろっていることが条件です。"),
            "which": say("De quelle pièce s’agit-il : le polo, le cardigan, le parfum ou le pull ?",
                         "Which piece do you mean: the polo, cardigan, fragrance or sweater?",
                         "ポロシャツ、カーディガン、香水、ニットのどれですか？"),
            "pair": say("Le parfum ou le pull torsadé ?", "The fragrance or the cable-knit sweater?", "香水とケーブルニット、どちらですか？"),
            "private": say("Restons sur les exemples fictifs, sans coordonnées. Quelle pièce vous intéresse ?",
                           "Let’s stick to fictional examples, without personal details. Which piece interests you?",
                           "個人情報は入力せず、デモの商品名だけでお試しください。どの商品ですか？"),
            "unknown": say("Je ne peux consulter que les trois exemples de la démo. Lequel souhaitez-vous essayer ?",
                           "I can only look up the three demo orders. Which would you like to try?",
                           "確認できるのはデモの3件の注文だけです。どの注文を試しますか？"),
            "limits": say("Je n’ai pas de règle sur ce point. Je peux vérifier le délai et les conditions de retour de la démo.",
                          "The demo doesn’t cover that. I can check return windows and item condition.",
                          "デモにはその点の規定がありません。返品期限と商品の状態については確認できます。"),
            "shipping": say("Je n’ai pas d’informations sur l’envoi, les frais ou le remboursement. Je peux vérifier le délai de retour.",
                            "I don’t have shipping, fee or refund details. I can check the return window.",
                            "送料・発送・返金についてはご案内できません。返品期限なら確認できます。"),
            "exchange": say("Cette démo ne prévoit pas d’échange. Souhaitez-vous plutôt vérifier si un retour est possible ?",
                            "This demo doesn’t cover exchanges. Would you like to check return eligibility instead?",
                            "このデモでは交換はできません。返品できるか確認しますか？"),
            "care": say("Lavage, port et étiquettes ne sont pas précisés. Je ne peux donc pas trancher. L’article doit être intact et complet, accessoires inclus.",
                        "Washing, wear and tags aren’t covered, so I can’t decide on that basis. The item must be undamaged and complete, including accessories.",
                        "洗濯・着用・タグについては規定がなく、判断できません。傷や破損がなく、付属品がそろっていることが条件です。"),
            "pause": say("Je ne change rien. Voulez-vous vérifier les conditions ou préparer un retour ?",
                         "I’ve left things as they are. Check the conditions or prepare a return?",
                         "何も変更していません。条件の確認と返品のお手続き、どちらにしますか？"),
            "fit": say("Est-ce trop petit, trop grand, ou est-ce la couleur ?",
                       "Too small, too big, or is it the color?", "小さすぎる、大きすぎる、色が合わない、のどれですか？"),
            "attest": say("Si tout est en ordre, choisissez le bouton « Oui » ou écrivez « Il est intact et complet, accessoires inclus ».",
                          "If everything’s in order, use the Yes button or write “It’s undamaged and complete, with all accessories”.",
                          "問題がなければ「はい」のボタンを押すか、「傷はなく、付属品もすべて揃っています」と入力してください。"),
            "confirm": say("Rien n’a été enregistré. Pour valider, vérifiez le récapitulatif puis utilisez le bouton de confirmation.",
                           "Nothing saved. Please check the summary and use the confirmation button to save.",
                           "まだ登録していません。内容を確認し、確定ボタンを押してください。"),
            "support": say("Je suis une assistante virtuelle. La démo ne permet pas de contacter un conseiller.",
                           "I’m a virtual assistant. This demo can’t connect you to a person.",
                           "私はバーチャルアシスタントです。このデモでは担当者におつなぎできません。"),
            "fallback": say("Je n’ai pas bien compris. Voulez-vous connaître le délai ou retourner une pièce ?",
                            "I didn’t quite catch that. Are you checking a deadline or returning a piece?",
                            "もう少し教えてください。返品期限の確認ですか、それとも返品のお手続きですか？"),
        }[key]
    if key in {"confirm", "attest"}:
        current = agent._turn(s, "", "present", None, lang)
        return {**current, "message": message}
    if key == "eligibility" and s.notice and s.notice[0] == "denied":
        return {"message": message, "choices": agent._turn(s, "", "present", None, lang)["choices"]}
    return {"message": message, "choices": []}


def reason_keys(text):
    text = re.sub(r"\b(?:how long|long after|as long as|short on time|long ago|short sleeve[ds]?)\b", "", text)
    patterns = {
        "too_small": r"\b(?:small|tight|tightish|snug|narrow|short|restrictive|serree?s?|petite?s?|etroite?s?|courte?s?|moule|boudine|etrique|comprime|coince|skinny)\b|"
                     r"\b(?:can't|cannot|can barely|peux pas|impossible de) (?:button|close|fermer|bouger|respirer|breathe)\b|"
                     r"小さ|きつ|キツ|窮屈|ピチピチ|ぴちぴち|狭|短い|入らない|締め付|パツパツ",
        "too_big": r"\b(?:big|large|loose|baggy|roomy|huge|longs?|oversized|swamps?|swimming in|drowning in|grande?s?|amples?|vaste|immense|flotte|nage|longues?)\b|"
                   r"大き|でか|デカ|ぶかぶか|ブカブカ|だぶだぶ|ダボダボ|ゆる|緩い|長すぎ",
        "color": r"\b(?:colou?rs?|couleurs?|coloris|teinte|shade|hue|nuance)\b|色|カラー",
    }
    return {key for key, pattern in patterns.items() if re.search(pattern, text)}


def attestation(text):
    # A whole, affirmative declaration, never a substring of a longer statement.
    text = re.sub(r"[,、.!。]", " ", text).strip()
    text = " ".join(text.split())
    return bool(re.fullmatch(
        r"(?:(?:yes|oui) )?(?:"
        r"(?:(?:it is|it's|its|the item is|everything is) )?(?:undamaged|intact|in perfect condition|not damaged)"
        r"(?: and)? complete(?: (?:with |including )?(?:all )?(?:its |the )?accessories(?: included| present)?)?|"
        r"(?:(?:it is|it's|the item is) )?complete and (?:intact|undamaged)(?: with all accessories)?|"
        r"(?:(?:it is|it's|the item is) )?(?:undamaged|intact)(?: and| with) all (?:its )?accessories(?: included| present)?|"
        r"(?:(?:il est|elle est|c'est|l'article est|tout est|il est bien) )?intacte?(?: et)? complete?"
        r"(?: (?:avec |y compris )?(?:tous )?(?:(?:les|ses) )?accessoires(?: compris| inclus)?)?|"
        r"(?:il est |l'article est )?intact (?:et |avec )?tous (?:les|ses) accessoires(?: sont la| inclus)?|"
        r"(?:はい *)?(?:商品は)?(?:傷(?:や破損)?|破損|キズ|傷も破損)(?:が|は|も)?(?:ない|なく|なし|ありません|ありませんし|なくて) *"
        r"(?:付属品|備品)(?:が|も|は)?(?:全て|すべて|全部)?(?:(?:揃って|そろって)(?:います|る)|あります|ある|完備(?:です)?)"
        r")", text))


def topic_of(text):
    if re.search(r"\b(?:delais?|jours?|quand|combien|dates?|reste\w*|temps|tard|expire\w*|limite|livraison|"
                 r"days?|when|how long|how much time|time left|deadline|window|late|until|delivery|delivered|last day)\b|"
                 r"何日|いつ|日数|期限|期間|配達|届いて|間に合|あとどれ|何週間", text):
        return "window"
    if re.search(r"\b(?:condition[s]?|etat|politique|policy|rules?|regles?|exceptions?|exclu\w*|restrictions?|"
                 r"accessori\w*|accessoires?|damaged|endommage\w*|abime\w*|incomplet\w*|manque\w*|missing)\b|"
                 r"条件|状態|対象外|除外|例外|付属|破損|傷|ルール", text):
        return "conditions"
    if re.search(r"\b(?:eligib\w*|possible|still return|returnable|accept\w*|reprenez|repris|retournable|droit de)\b|"
                 r"返品(?:は|が)?(?:でき|出来|可能|対象)|返せ", text):
        return "eligibility"
    return None


def limitation(text):
    for key, pattern in {
        "store": r"\b(?:boutique|magasin|sur place|in.store|at (?:the |a )?(?:store|shop)|physical store)\b|店頭|店舗|お店",
        "new": r"\b(?:neuve?s?|neufs?|brand new|be new|as new|like new)\b|新品",
        "exchange": r"\b(?:exchang\w*|swap\w*|echang\w*|remplace\w*|replace\w*|another size|autre taille)\b|交換|サイズ変更",
        "shipping": r"\b(?:ship\w*|postage|carrier|courier|tracking|return label|post office|drop.off|fees?|cost\w*|free|price|refund\w*|"
                    r"where (?:do|can|should) i (?:send|return)|frais|gratuit\w*|prix|cout\w*|pay\w*|poste|transporteur|exped\w*|envoi|ou (?:envoyer|renvoyer|deposer)|"
                    r"rembours\w*|etiquette de retour|colis|suivi)\b|送料|発送|配送|郵送|送り先|返金|料金|無料|返送先|伝票",
        "care": r"\b(?:wash\w*|worn|wore|wear|tags?|labels?|packaging|box|unopened|used|tried on|lav\w*|porte[es]?|"
                r"etiquettes?|emballage|boite|ouvert\w*|essaye\w*|utilise\w*)\b|洗|着用|着た|タグ|開封|試着|箱|包装",
        "support": r"\b(?:human|agent|person|conseiller\w*|humain\w*|quelqu'un|someone|somebody)\b|担当者|オペレーター|人と話",
        "limits": r"\b(?:weather|meteo|music|musique|recipe|recette|joke|blague|football|stock|discount|poem|poeme|"
                  r"t-shirt|trousers|jeans?|shoes?|chaussures?|pantalon|jacket|veste|chemise|overshirt|surchemise|"
                  r"hat|chapeau|skirt|jupe|coat|manteau|socks|chaussettes)\b|天気|レシピ|在庫|ズボン|靴|ジャケット|コート",
    }.items():
        if re.search(pattern, text):
            return key
    return None


def interpret(agent, s, words, product, reasons):
    """Return a clarification or information topic, never a workflow step."""
    model = getattr(agent.model, "interpret", None)
    if model and (product or set(words) & {"clock", "calendar", "send_back", "parts"}):
        topic = s.stage if s.stage in {"reason", "condition", "review"} else s.dialog.topic
        prediction = model(words, product=product or "unspecified", topic=topic, locale=s.locale)
        meaning = prediction.get("meaning") if isinstance(prediction, dict) and len(prediction) == 1 else None
        if isinstance(meaning, str) and meaning in MEANINGS and meaning != "unknown":
            if product or meaning not in reasons:
                source = getattr(agent.model, "source", None)
                s.intake_source = "vertex_gemini" if source == "vertex_gemini" else "local_model"
                return Reply("suggest", product, meaning) if meaning in reasons else Reply(meaning, product)
    cues = set(words)
    if cues & {"clock", "late", "calendar"}:
        return Reply("window", product)
    if cues & {"missing", "original", "parts"}:
        return Reply("conditions", product)
    if product and cues & {"raise", "movement", "shoulder", "cover", "tent", "room", "fasten", "pressure",
                           "pale", "complexion", "submerge", "hang", "inside", "sleeve", "breath", "stretch"}:
        return Reply("fit", product)
    if "acceptable" in cues:
        return Reply("eligibility", product)
    return Reply("fallback")


def respond(agent, s, action, raw, value, reasons):
    lang = s.locale
    d = s.dialog
    active = PRODUCT.get(s.item_id)
    previous = d.reply
    clarifying = previous is not None and previous.key in {"which", "pair"}
    side_item = active and d.focus and active != d.focus
    context = None if clarifying else d.focus or active
    if not context and not clarifying and s.stage == "item" and s.verified and not s.notice:
        items = agent.orders[s.verified]["items"]
        if len(items) == 1:
            context = PRODUCT.get(items[0]["item_id"])

    def answer(key, product=None):
        s.notice = None
        d.reply = Reply(key, product)
        return present(agent, s, lang)

    def which(pair=False, topic=None, hint=None):
        d.topic, d.hint = topic or "general", hint
        return answer("pair" if pair else "which")

    def select(product, reason=None):
        order_id = agent.public[product][0]["order_id"]
        if s.verified != order_id:
            open_order(order_id)
        d.focus, d.hint, d.topic = product, None, "general"
        picked = step("item", LINES[product])
        if s.notice and s.notice[0] == "denied":
            d.reply = Reply("eligibility", product)
            return present(agent, s, lang)
        if s.stage == "reason" and reason:
            return step(None, canonical=reasons[reason][lang])
        return picked

    def step(action, value=None, canonical=""):
        d.reply = None
        return agent._turn(s, canonical, action, value, lang)

    def open_order(order_id):
        if order_id not in GUIDED_ORDERS or agent.orders[order_id]["customer_email"] != GUIDED_ORDERS[order_id]:
            raise ValueError("Expected a public demo order.")
        s.verified, s.stage, s.notice = order_id, "item", None
        s.set_item(None)
        items = agent.orders[order_id]["items"]
        d.focus = PRODUCT.get(items[0]["item_id"]) if len(items) == 1 else None
        d.hint = None
        d.topic = "general"

    if action == "example":
        open_order(value)
        return step("present")
    if action == "resume":
        d.focus, d.topic, d.hint = active, "general", None
        return step("present") if s.verified else answer("welcome")

    text = normalize(raw)
    if CONTACT.search(text) or re.search(r"\d(?:[\s().-]*\d){5}", text):
        return answer("private")
    refs = references(text, agent.public)
    if refs is None:
        return answer("unknown")
    products, order = refs
    limit = limitation(text)
    if limit:
        return answer(limit)
    if re.fullmatch(r"(?:bonjour|salut|coucou|bonsoir|hello|hi|hey|こんにちは|こんばんは)(?:,? lou|ルー)?[!.。]*", text):
        return answer("welcome")
    if re.search(r"\b(?:aide|aider|help|faire quoi|que (?:peux|pouvez)|what can you do|"
                 r"(?:quels?|which|what) (?:articles?|vetements?|garments?|items?|products?|pieces?)|"
                 r"(?:articles?|vetements?|garments?|items?) (?:available|disponibles?))\b|何ができ|ヘルプ|商品一覧|どんな商品", text) and not products:
        return answer("help")
    if re.search(r"\b(?:question (?:sur|about|regarding)|ask about|renseignement sur)\b|について質問", text) and len(products) == 1 and not topic_of(text):
        d.focus = next(iter(products))
        d.hint, d.topic = None, "general"
        return answer("ask", d.focus)

    simple = " ".join(re.sub(r"[,、。!.]", " ", text).split())
    yes = re.fullmatch(r"(?:oui|oui c'est (?:bien )?ca|exact(?:ement)?|c'est ca|yes|yeah|yep|that's right|yes that's right|はい|そうです|はい そうです)", simple)
    no = re.fullmatch(r"(?:non|non merci|no|nope|no thanks|いいえ|違います)", simple)
    if side_item and (yes or no):
        return which()
    if previous and previous.key == "suggest" and (yes or no):
        if no:
            return answer("fit", previous.product)
        return select(previous.product, previous.suggestion)
    if (re.fullmatch(r"(?:(?:please |i want to )?cancel(?: my| the)?(?: return| request)?|stop|"
                     r"(?:(?:je veux|je souhaite) |j')?annul(?:er|e|ez)(?: (?:mon|le) retour)?|"
                     r"(?:返品を)?キャンセル(?:します|して|したい)?|取り消して)", simple)
            or (no and s.stage == "review")):
        s.dialog = Dialog()
        return step("cancel")
    if active and s.stage in {"review", "condition", "reason"} and re.fullmatch(
            r"(?:(?:je veux|je souhaite|je voudrais) )?(?:modifier|changer|corriger|change) (?:le |mon |de )?motif|"
            r"(?:(?:i want to |please )?(?:change|edit|correct) (?:the |my |my return |the return )?reason)|"
            r"(?:返品)?理由を(?:変更|変え|直し)(?:たい|します|したい|て)?(?:です)?", simple):
        return select(active)
    if s.stage == "review" and (yes or re.fullmatch(
            r"(?:(?:oui|yes|ok|はい) *)?(?:ok|d'accord|je confirme(?: le retour)?|confirmer|confirm(?: it)?|i confirm|"
            r"確定(?:して|します|してください)?|確認しました|お願いします)", simple)):
        if side_item:
            return which()
        d.focus, d.topic = active, "general"
        return answer("confirm")
    if s.stage == "condition" and (yes or (no and previous)):
        return answer("attest")
    if re.fullmatch(r"(?:change (?:the )?item|changer d'article|商品を選び直す)[!.。]*", text) and s.verified:
        s.dialog = Dialog()
        return step("change")

    text = re.sub(r"^(?:no|non)[, ]+((?:i meant|actually|plutot|je voulais dire)\b)", r"\1", text)
    question = bool(re.search(
        r"\?|\b(?:can i|could i|can you|would you|may i|should i|would i|is (?:it|the|my)|do you|what|how|why|whether|"
        r"est.ce|puis.je|peut.on|pourrais.je|je peux|vous pouvez|pouvez.vous|comment|pourquoi|quel(?:le)?s?)\b|^does |"
        r"ですか|ますか|かな|でしょうか|どう|教えて", text))
    topic = topic_of(text)
    conditional = bool(re.search(
        r"\b(?:if|suppose|supposing|might|maybe|perhaps|hypothetical\w*|unsure|uncertain|not sure|thinking|"
        r"possibly|consider\w*|wonder\w*|not certain|probably|si|peut.etre|eventuellement|hesite\w*|imagin\w*|"
        r"suppos\w*|au cas ou|pas sur\w*|sais pas|incertain\w*|je me demande|ou pas)\b|"
        r"もし|かも|たら|なら|場合|迷っ|わから|分から|検討|自信|悩ん|かどうか", text))
    followup = bool(re.search(r"^(?:et |what about|how about|and |quid |idem|same for)|(?:は|なら)(?:どう)?[?。]?$", text))
    intent = bool(re.search(
        r"\b(?:retourn(?:e|er|ons)|renvo(?:ie|yer|yons)|rendre|rends|faire un retour|je souhaite un retour|"
        r"je veux un retour|preparer (?:le|un|mon) retour|retour (?:du|de mon)|return(?:ing)?|send .{1,36}back|send back|take .{1,30}back)\b|"
        r"返品|返送|返したい|返します|返す", text))
    corrected = bool(re.search(r"\b(?:actually|instead|rather|meant|correction|sorry|en fait|plutot|finalement|pardon|je voulais dire)\b|やっぱり|訂正|ではなく|じゃなく|間違", text))
    if len(products) > 1 and corrected:
        tail = re.split(r"\b(?:instead (?!of)|actually|rather|meant|en fait|plutot|finalement|je voulais dire)\b|ではなく|じゃなく", text)[-1]
        alternatives = {key for key in products if re.search(NAMES[key], tail)}
        if len(alternatives) == 1:
            products = alternatives
            text = tail
    reasons_found = reason_keys(text)
    # Correcting a reason is distinct from asserting two conflicting reasons.
    if (len(reasons_found) > 1 and (corrected or re.search(r"\b(?:pas|not)\b", text))
            and not re.search(r"\b(?:or|ou|and|et)\b|または", text)):
        parts = re.split(r"\b(?:but|mais|actually|plutot|rather|instead)\b|ではなく|じゃなく", text)
        if len(parts) > 1 and len(reason_keys(parts[-1])) == 1:
            text = parts[-1]
            reasons_found = reason_keys(text)
            corrected = True
    named = next(iter(products)) if len(products) == 1 else None
    product = named or (None if products else context)
    reason = next(iter(reasons_found)) if len(reasons_found) == 1 else None
    canonical = next((key for key, labels in reasons.items() if raw.strip() in labels.values()), None)
    if canonical:
        reason = canonical
    if s.stage == "condition" and attestation(text) and not (question or conditional or clarifying):
        if side_item:
            return which()
        return step("condition_ok")
    if s.stage in {"condition", "review"} and not (question or conditional) and not products:
        if re.fullmatch(r"(?:no|non|いいえ)[.。!]?", text) and s.stage == "condition":
            return step("condition_no")
        if re.fullmatch(r"(?:it(?:'s| is) |il est |l'article est )?(?:damaged|incomplete|abime|endommage|incomplet|"
                        r"missing (?:an )?accessor(?:y|ies)|il manque un accessoire|傷があります|付属品がありません)[.。!]?", text):
            if s.stage == "review":
                s.stage, s.token = "condition", None
            return step("condition_no")

    # A disliked color is a reason, not a negated request.
    negative_text = re.sub(r"(?:ne me (?:plait|va|convient) pas|ne va pas|(?:je )?n'aime pas (?:la|sa) couleur|"
                           r"(?:doesn't|does not) (?:suit me|fit)|(?:don't|do not) like (?:the |this )?colou?r|"
                           r"(?:can't|cannot|can barely|peux pas) (?:button|close|fermer|bouger|respirer|breathe)|"
                           r"似合わない|気に入らない)", "", text)
    negated = not canonical and bool(re.search(
        r"\b(?:not|never|no|don't|dont|can't|cannot|won't|avoid|keep|keeping|garde|garder|pas|jamais|sans|aucun|ni|non|"
        r"ne .{1,32}plus|veux plus|surtout pas|rien)\b|n't|"
        r"しない|しません|したくな|したくあり|じゃない|くない|くありません|ではない|やめ|不要|返品せず|返品しなく", negative_text))
    if (conditional or negated) and not (question and (topic or intent)):
        if product and not intent and (reasons_found or re.search(r"\b(?:taille|size|fit|motif|reason)\b|サイズ|理由", text)):
            if not active:
                d.focus, d.hint = product, None
            return answer("fit", active or product)
        if s.stage == "condition" and not intent:
            return answer("attest")
        if s.stage == "reason" and not intent:
            return answer("fit", active)
        return answer("pause")
    if len(products) > 1:
        if order and products == {"sweater", "fragrance"} and not active and not (question or conditional or topic):
            open_order(order)
            return step("present")
        return which(products == {"sweater", "fragrance"}, topic)

    if question and not intent and not topic and re.search(
            r"\b(?:quelle (?:est la )?(?:taille|couleur)|what (?:size|colou?r)|which (?:size|colou?r))\b|何色|サイズは", text):
        if named:
            d.focus, d.hint = named, None
        return answer("variant", product) if product else which()
    if followup and named and not topic and not reason:
        topic = d.topic if d.topic != "general" else "eligibility"
    if question and not topic and (intent or reason or re.search(r"\b(?:possible|allowed|eligible|retour|encore)\b|返品", text)):
        topic = "eligibility"
    if topic:
        if topic == "eligibility" and not product:
            return which(s.verified == "LAB-COAST-8201", topic)
        if not (conditional or negated):
            if named and named != d.focus:
                d.hint = None
            if product:
                d.focus = product
            if reason and product and not active:
                d.hint = reason
            d.topic = topic
        return answer(topic, product)

    bare = named and names_item(text, named, agent.public[named][1], lang)
    if order and not active and not (intent or reason or question):
        open_order(order)
        d.focus = named
        return step("present")
    if named and bare and not (intent or reason) and d.topic != "general" and not corrected:
        d.focus, d.hint = named, None
        return answer(d.topic, named)
    if question and named and re.fullmatch(r"(?:the |my |le |mon )?(?:" + NAMES[named] + r")\s*\?", text):
        d.focus, d.hint = named, None
        return answer("eligibility", named)

    if active and named and named != active and not (intent or corrected or bare):
        return answer("pause")
    if side_item and not named and (intent or reasons_found):
        return which()
    if side_item and not named and not question:
        return answer("pause")
    if len(reasons_found) > 1 or (not reason and re.search(
            r"\b(?:sizing|size|taille|coupe|va mal|ne me va pas|doesn't fit|does not fit)\b|サイズ|合わない", text)):
        if product:
            if not active:
                d.focus, d.hint = product, None
            return answer("fit", product)
        return which()
    if reason and not canonical and re.search(
            r"\b(?:love|like the|great|perfect|beautiful|adore|j'aime|tres bien|parfait|belle)\b|好き|ぴったり", negative_text):
        return answer("pause")

    if not (reason or bare or corrected) and (words := signals(text)):
        s.notice = None
        if named and not active:
            d.focus, d.hint, d.topic = named, None, "general"
        d.reply = interpret(agent, s, words, product, reasons)
        if d.reply.key in {"window", "conditions", "eligibility"}:
            d.topic = d.reply.key
        return present(agent, s, lang)

    if not question and (intent or reason or bare or (corrected and named) or (order and named)):
        if not product:
            return which(s.verified == "LAB-COAST-8201", hint=reason)
        if not reason and ((product == d.focus and intent) or (clarifying and named)):
            reason = d.hint
        if active == product and s.stage in {"condition", "review", "done"} and not reason:
            d.focus, d.topic = active, "general"
            return step("present")
        return select(product, reason)

    if s.stage == "condition" and re.search(r"\b(?:yes|oui|ok|intact|complete|complet|undamaged|confirm)\b|はい|大丈夫|問題", text):
        return answer("attest")

    if s.stage == "reason" and not question:
        return answer("fit", active)
    return answer("fallback")
