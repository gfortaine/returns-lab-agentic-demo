"""Exact synthetic messages permitted for Vertex intake."""

ALLOWED = frozenset({
    "I would like to send a lamp back.",
    "Je souhaite renvoyer une lampe.",
    "ランプを返品したいです。",
})
INTENTS = frozenset({"return", "human", "unsupported", "uncertain"})
LOCALES = frozenset({"fr", "en", "ja"})
