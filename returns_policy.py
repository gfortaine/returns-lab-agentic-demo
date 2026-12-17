"""Fictional market policy, measured in UTC calendar days."""
from datetime import date

MARKETS = {
    "NORTH": (18, "chemical"),
    "COAST": (9, "fragrance"),
}


def exclusion(market: str, category: str, delivery: date, today: date) -> str | None:
    days, blocked = MARKETS[market]
    if not 0 <= (today - delivery).days <= days:
        return "window"
    if category == blocked:
        return "category"
    return None
