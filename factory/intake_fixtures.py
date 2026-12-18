"""Exact synthetic messages permitted for Vertex intake."""

UTTERANCES = {
    "en": "I would like to return an item of clothing.",
    "fr": "Je souhaite retourner un vêtement.",
    "ja": "衣類を返品したいです。",
}
ALLOWED = frozenset(UTTERANCES.values())
GUIDED_ORDERS = {
    "LAB-NORTH-7101": "demo@returns-lab.example",
    "LAB-NORTH-7103": "north-late@returns-lab.example",
    "LAB-COAST-8201": "coast@returns-lab.example",
}
INTENTS = frozenset({"return", "human", "unsupported", "uncertain"})
LOCALES = frozenset({"fr", "en", "ja"})
