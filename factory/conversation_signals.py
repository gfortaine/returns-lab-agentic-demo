"""A closed vocabulary for the optional interpreter. Never forward matched text."""
import re
import unicodedata

PRODUCTS = ("polo", "cardigan", "fragrance", "sweater")
TOPICS = ("general", "window", "conditions", "eligibility", "reason", "condition", "review")
MEANINGS = frozenset({"window", "conditions", "eligibility", "too_small", "too_big", "color", "unknown"})


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return " ".join(text.translate(str.maketrans("àâäçéèêëîïôöùûü", "aaaceeeeiioouuu")).split())


CONTACT = re.compile(
    r"[@/\\_+%=]|[^\W\d_]\.[^\W\d_]|www|https?|(?:\[\s*at\s*\])|"
    r"\b(?:e-?mail|mail|tel|telephone|phone|mobile|address|adresse|street|avenue|road|"
    r"rue|boulevard|lane|postcode|postal|zipcode|contact|call me|my name|je m'appelle|account|password|"
    r"identifiant|username|handle|dot com|point fr|gmail|token|id|identifier|numero de client)\b|"
    r"メール|連絡先|電話|住所|番地|丁目|氏名|名前|アドレス|アカウント|パスワード|〒"
)

# The values sent over the wire are the keys, not words copied out of the input.
# Keep word order, including modifiers that can reverse the meaning of a cue.
_LEXICON = {
    "negative": r"\b(?:no|not|never|pas|plus|jamais|sans|without)\b|n't|ない|ません",
    "excess": r"\b(?:too|very|much|trop|beaucoup|way|really)\b|すぎ|過ぎ",
    "insufficient": r"\b(?:barely|enough|hardly|little|peu|assez|a peine)\b|やっと|足り",
    "movement": r"\b(?:move|moving|movement|bouger|mouvement|bend|plier)\b|動か|動き|曲げ",
    "raise": r"\b(?:raise|raising|lift|lifting|lever|leve|soulever|monter)\b|上げ|あげ",
    "effort": r"\b(?:workout|struggle|battle|effort|hard|difficile|mal|lutte|sport)\b|大変|つらい",
    "stretch": r"\b(?:stretch\w*|tir\w*|pulls|strain\w*|tendue?|baille|gap\w*)\b|突っ張|つっぱ|引っ張",
    "fasten": r"\b(?:close|button\w*|fasten|fermer|bouton\w*)\b|ボタン|閉ま",
    "breath": r"\b(?:breath\w*|respir\w*|souffle)\b|息",
    "pressure": r"\b(?:squeez\w*|dig\w*|pinch\w*|cuts?|comprim\w*|pinc\w*|marque\w*|etouff\w*)\b|食い込|締め",
    "sleeve": r"\b(?:sleeves?|manches?)\b|袖|そで",
    "hand": r"\b(?:hands?|mains?|fingers?|doigts?)\b|指先|手のひら|手",
    "arm": r"\b(?:arms?|bras|armpits?|aisselles?)\b|腕|脇",
    "shoulder": r"\b(?:shoulders?|epaules?)\b|肩",
    "neck": r"\b(?:neck|throat|cou|gorge|collar|col)\b|首|襟",
    "torso": r"\b(?:chest|waist|torso|poitrine|ventre|buste)\b|胸|お腹",
    "room": r"\b(?:room|space|place|marge|espace|aisance|spare)\b|余裕|隙間",
    "second_person": r"\b(?:two|double|both|deux|another|autre|second)\b|二人|もう一人",
    "inside": r"\b(?:inside|fit|fits|dedans|rentre\w*|tenir|loger|house)\b|入る|中に",
    "submerge": r"\b(?:drown\w*|swim\w*|nag\w*|flott\w*|float\w*|noi[ey]\w*|noy\w*)\b|泳|埋もれ",
    "cover": r"\b(?:hide\w*|hid\w*|cover\w*|cach\w*|couvr\w*|disappear\w*|disparai\w*|aval\w*|swallow\w*)\b|隠れ|隠す|すっぽり",
    "hang": r"\b(?:hang\w*|dangle\w*|pend\w*|tomb\w*|fall\w*|drop\w*)\b|落ち|垂れ",
    "tent": r"\b(?:tent|tente|parachute|blanket|couverture|robe|dress|sac|bag)\b|テント|毛布|ワンピース",
    "complexion": r"\b(?:skin|complexion|teint|mine|face|visage|peau)\b|顔色|肌",
    "pale": r"\b(?:pale|dull|fade|terne|drab|sickly|blafard\w*|grey|washes)\b|くす|青白",
    "shade": r"\b(?:shade|tone|hue|tint|nuance|ton|teinte|darker|lighter|fonce|clair)\b|色味|明る|暗い",
    "match": r"\b(?:match\w*|suit\w*|flatter\w*|accord\w*|assort\w*|jure)\b|似合|合わ",
    "clock": r"\b(?:clock|tick\w*|time|temps|compteur|sablier|montre|chrono|countdown|rebours)\b|時間|時計",
    "late": r"\b(?:late|miss\w*|latecomer|rate|loupe|tard|retard|passe|depass\w*)\b|遅|間に合",
    "calendar": r"\b(?:calendar|calendrier|tomorrow|demain|weekend|week|semaine|date|mois|month)\b|週|明日|カレンダー",
    "still": r"\b(?:still|yet|encore|toujours|left|reste\w*|already|deja)\b|まだ|もう",
    "acceptable": r"\b(?:possible|chance|qualif\w*|ok|fine|acceptable|allowed|permit\w*|droit|valable|accepte\w*|jouable|bon)\b|大丈夫|可能|平気",
    "original": r"\b(?:original|pristine|new|neuf|neuve|origine|initial|mint|perfect|parfait)\b|新品|元の",
    "missing": r"\b(?:missing|lost|lack\w*|perdu|manque\w*|oubli\w*)\b|紛失|なくし",
    "parts": r"\b(?:pieces?|parts?|bits?|elements?|extras?|ensemble|set)\b|部品|一式",
    "like": r"\b(?:like|as|comme|looks|ressemble|on dirait)\b|みたい|まるで|ような",
    "send_back": r"\b(?:return\w*|back|retour\w*|renvo\w*|repr\w*)\b|返品|返す",
    "query": r"\?|ですか|ますか",
}
_WORDS = re.compile("|".join(f"(?P<{key}>{pattern})" for key, pattern in _LEXICON.items()))
MAX_SIGNALS = 12


def signals(text):
    if (len(text) > 240 or CONTACT.search(text) or any(c.isnumeric() for c in text)
            or re.search(r"[^\w\s'?,.!-]|[a-z]-[a-z]|(?:lab|order|commande|ref|code)\b|注文番号", text)):
        return ()
    words = tuple(match.lastgroup for match in _WORDS.finditer(text))
    if not 2 <= len(words) <= MAX_SIGNALS or set(words) <= {"negative", "query", "send_back", "excess", "like"}:
        return ()
    return words


def valid_signals(words, product, topic, locale):
    return (isinstance(words, tuple) and 2 <= len(words) <= MAX_SIGNALS
            and all(isinstance(word, str) and word in _LEXICON for word in words)
            and product in (*PRODUCTS, "unspecified") and topic in TOPICS and locale in ("fr", "en", "ja"))
