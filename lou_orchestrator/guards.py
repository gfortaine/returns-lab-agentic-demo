"""Reject unsafe input before inference and validate untrusted model output."""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    locale: Literal["fr", "en", "ja"]
    intent: Literal[
        "welcome", "help", "ask", "window", "conditions", "eligibility", "variant",
        "limits", "pause", "which", "fit", "suggest", "example", "return", "yes",
        "no", "attest", "refuse", "assent", "change", "change_reason", "cancel", "resume",
    ]
    focus: Literal["none", "polo", "cardigan", "fragrance", "sweater"]
    reason: Literal["none", "too_small", "too_big", "color"]
    decision: Literal["none", "eligible", "window", "category", "status", "already"]
    message: str


class QuestionAnswer(Answer):
    intent: Literal["welcome", "help", "ask", "window", "conditions", "eligibility", "variant",
                    "limits", "pause", "which", "fit", "suggest", "assent"]


class InvalidAnswer(Exception):
    """The provider did not produce a usable native final."""


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field")
    return obj


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return " ".join(text.translate(str.maketrans("àâäçéèêëîïôöùûü", "aaaceeeeiioouuu")).split())


CONTACT = re.compile(
    r"[\d_]|[^\W\d_]\.[^\W\d_]|www|https?|\b[a-z]{24,}\b|"
    r"\b(?:e-?mail|mail|tel|telephone|phone|mobile|address|adresse|street|avenue|road|"
    r"rue|boulevard|lane|postcode|postal|zipcode|contact|call me|my name|je m'appelle|account|password|"
    r"identifiant|username|handle|dot com|point fr|gmail|token|id|identifier|numero|ref|reference|"
    r"secret|bearer|api key|cle api|code|lab|order number|order no|customer number|"
    r"birthdate|date of birth|date de naissance|surname|nom de famille|mon nom|prenom|passport|iban)\b|"
    r"\b\w+ (?:at|arobase) \w+ (?:dot|point) \w+|"
    r"メール|連絡先|電話|住所|番地|丁目|氏名|名前|アドレス|アカウント|パスワード|番号|トークン|生年月日"
)
PLAIN = re.compile(r"""[a-zà-öø-ÿœぁ-ヿ一-龯々ー\s'‘’"“”«».,?!:;()、。…「」・‐–—-]+""")
DURATION = re.compile(r"(?<!\S)[1-9][0-9]? (?:days?|jours?)\b|"
                      r"(?:(?<!\S)|(?<=あと)|(?<=残り)|(?<=は))[1-9][0-9]?日(?:間|以内|後|前|(?=です|ある|あり|[?。 ]|$))")
REMAINING = "{remaining}"


def check_query(text):
    normalized = normalize(text)
    # Exempt one explicitly labelled duration, not a bare number or a sequence of groups.
    screened = DURATION.sub(" ", normalized, count=1)
    if (not 0 < len(text) <= 240 or len(normalized) > 240 or not PLAIN.fullmatch(screened)
            or not any(c.isalpha() for c in normalized) or CONTACT.search(screened)
            or re.search(r"[a-z]{20,}|(?:[a-z]+-){3,}", normalized)):
        raise ValueError("Use a short fictional question without personal details or identifiers.")


PRODUCT_NAMES = {
    "polo": r"\b(?:polo|forest green|vert foret)\b|ポロ|フォレストグリーン",
    "cardigan": r"\b(?:cardigan|gilet|merino|merinos|burgundy|bordeaux)\b|カーデ|メリノ|ボルドー",
    "sweater": r"\b(?:sweater|jumper|pull|maille|ecru)\b|ニット|セータ|エクリュ",
    "fragrance": r"\b(?:fragrance|parfum|perfume|eau de toilette|amber|ambre)\b|香水|オードトワレ|アンバー",
}
CONCERNS = {
    "too_small": r"\b(?:small|tight|snug|short|narrow|petite?s?|serre\w*|etroite?|courte?s?|(?:un peu|trop) juste)\b|小さ|きつ|キツ|窮屈|短い",
    "too_big": r"\b(?:big|large|loose|roomy|long|oversized|grande?s?|amples?|longues?)\b|大き|ゆる|緩い|長すぎ",
    "color": r"\b(?:colou?r|shade|hue|couleur|coloris|teinte|nuance)\b|色|カラー",
}


def explicit_reason(text):
    """Evidence for adopting a reason; other descriptions still go to Lou for clarification."""
    if re.search(r"\b(?:not|pas)\b|ではなく|じゃなく", text):
        text = re.split(r"\b(?:but|mais|rather|plutot)\b|ではなく|じゃなく", text)[-1]
    text = re.sub(r"\b(?:how long|long after|(?:long|short) sleeves?)\b", "", text)
    matches = [key for key, pattern in CONCERNS.items() if re.search(pattern, text)]
    if len(matches) != 1 or re.search(r"\b(?:not|pas|ni|neither) (?:too |trop )?(?:small|big|tight|loose|"
                                     r"petit|grand|serre|ample|la couleur)|じゃない|ではない|くない", text):
        return None
    if matches[0] == "color" and not re.search(
            r"\b(?:not|don't|doesn't|wrong|dislike|actually|instead|reason|pas|motif|plutot|en fait)\b|"
            r"合わ|合いません|違う|気に入ら|嫌|^(?:the |la )?(?:colou?r|couleur|色)[.!。]?$", text):
        return None
    return matches[0]


def attestation(text):
    # A whole, affirmative declaration, never a substring of a longer statement.
    text = " ".join(re.sub(r"[,、.!。]", " ", normalize(text)).split())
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


# Only the server may supply a duration or report a transaction.
CLAIM = re.compile(
    r"\b(?:days?|weeks?|months?|tomorrow|yesterday|jours?|semaines?|mois|demain|hier|"
    r"january|february|march|april|may \d|june|july|august|september|october|november|december|"
    r"janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|"
    r"confirmed|approved|saved|registered|processed|submitted|accepted|created|guaranteed|"
    r"return is (?:complete|valid|successful)|"
    r"confirmee?s?|enregistree?s?|validee?s?|acceptee?s?|cree[es]*|"
    r"refund\w*|rembours\w*|shipped|free|gratuit\w*|euros?|dollars?|support|contacted|"
    r"paid|charged|payment|paiement|money|agent will|transferred|expedie\w*|"
    r"(?:un|anti)?hygien\w*|sanitary|sanitaires?)\b|衛生|"
    r"日間|[一二三四五六七八九十〇年月]日|週間|明日|昨日|返金|無料|料金|連絡|発送|"
    r"確定し[また]|承りました|登録し[また]|完了|受け付けました"
)


def check_answer(answer, packet):
    text = normalize(answer.message.replace(REMAINING, " "))
    query = normalize(packet.get("query", ""))
    fact = packet["facts"].get(answer.focus, {})
    decision = fact.get("decision", "none")
    timed = answer.intent in {"window", "eligibility"} and decision == "eligible"
    denied = re.search(r"\b(?:ineligible|excluded|exclue?s?|(?:not|isn't|pas|plus) eligible|"
                       r"cannot be returned|can't be returned|window has closed|delai est depasse)\b|対象外|返品できません", text)
    positive = re.search(r"\b(?:eligible|can be returned|can return it|peut etre retourne)\b|返品できます", text)
    obligation = re.search(r"\b(?:must|required|obligatoire\w*|il faut|doit etre)\b|必須", text)
    if obligation and (answer.intent != "conditions" or not re.search(
            r"\b(?:undamaged|complete|intacte?|complet|accessories|accessoires)\b|付属品|破損|傷", text)
            or re.search(r"\b(?:tags?|labels?|etiquettes?|unworn|washed|packaging|emballage|neuf|neuve)\b|タグ|新品", text)):
        raise InvalidAnswer()
    if (answer.locale != packet["locale"] or answer.decision != decision
            or (answer.focus != "none" and answer.focus not in packet["facts"])
            or answer.message.count(REMAINING) != int(timed)
            or (denied and decision in {"eligible", "none"})
            or (positive and not denied and decision != "eligible")
            or not 3 <= len(answer.message) <= 180 or not PLAIN.fullmatch(text)
            or not any(c.isalpha() for c in text) or not unicodedata.normalize("NFKC", answer.message).isprintable()
            or CONTACT.search(text) or CLAIM.search(text)
            or bool(re.search(r"[ぁ-んァ-ン一-龯]", text)) != (answer.locale == "ja")
            or (answer.locale == "fr" and re.search(r"\b(?:your|the|you|would|which|what|shall|hello)\b", text))
            or (answer.locale == "en" and re.search(r"\b(?:vous|votre|quel|quelle|pourquoi|bonjour)\b", text))
            or text.strip(" .!?。") == query.strip(" .!?。") or (len(query) >= 16 and query in text)
            or (answer.intent in {"which", "fit", "suggest"} and not re.search(r"\?|(?:です|ます)か。?$", text))
            or (answer.intent == "which" and answer.focus != "none")
            or (answer.intent in {"return", "fit", "suggest", "variant"} and answer.focus == "none")
            or (answer.intent == "suggest" and (answer.reason == "none" or decision != "eligible"
                                                or not re.search(CONCERNS[answer.reason], text)))
            or (answer.reason != "none" and (answer.focus == "none" or answer.intent not in
                {"return", "suggest", "window", "conditions", "eligibility"}))):
        raise InvalidAnswer()
    if any(getattr(answer, key) != value for key, value in packet.get("shortcut", {}).items()):
        raise InvalidAnswer()
    if timed:
        days = fact["remaining"]
        unit = {"en": " day" if days == 1 else " days", "fr": " jour" if days == 1 else " jours", "ja": "日"}
        answer.message = answer.message.replace(REMAINING, f"{days}{unit[answer.locale]}")
    return answer
