"""Bespaarteller: wat een afgevinkt item met actie je opleverde."""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

from .matching import discount, normalize

SAVINGS_KEEP_DAYS = 3 * 365

# Waar de prijs per stuk vandaan komt. Alleen "exact" en "feed" zijn zeker.
PRICE_EXACT = "exact"  # zelf ingevuld bij het afvinken
PRICE_FEED = "feed"  # oude prijs uit de actie
PRICE_NORMAL = "normal"  # normale prijs van de favoriet
PRICE_REMEMBERED = "remembered"  # eerder ingevuld voor dit item
PRICE_HISTORY = "history"  # laatst bekende oude prijs uit de historie
ESTIMATED = {PRICE_NORMAL, PRICE_REMEMBERED, PRICE_HISTORY}

_GROUP_RULES = [
    re.compile(r"(\d+)\s*\+\s*(\d+)"),  # 1+1 -> groepjes van 2
    re.compile(r"(\d+)\s*halen"),
    re.compile(r"(\d+)\s*voor de prijs van"),
    re.compile(r"(\d+)e\b"),
    re.compile(r"(\d+)\s*(?:stuks|st\.?|x)?\s*voor\b"),
]


def group_size(hit: dict[str, Any]) -> int:
    """Hoeveel stuks je samen moet kopen voor de actie ("2e gratis" = 2)."""
    qty = hit.get("min_qty")
    if isinstance(qty, int) and qty > 1:
        return qty
    text = normalize(hit.get("deal_text"))
    for i, pattern in enumerate(_GROUP_RULES):
        m = pattern.search(text)
        if m:
            n = int(m[1]) + int(m[2]) if i == 0 else int(m[1])
            return max(1, min(n, 24))
    return 1


def needs_price(hit: dict[str, Any]) -> bool:
    """Weten we de prijs per stuk niet zeker? Dan vraagt de kaart erom."""
    was = hit.get("price_was")
    return bool(hit.get("general")) or not (isinstance(was, (int, float)) and was > 0)


def compute_saving(
    hit: dict[str, Any],
    qty: int,
    price: float | None = None,
    fallback: tuple[str, float] | None = None,
) -> dict[str, Any]:
    """Besparing voor één afgevinkt item.

    ``price`` is de zelf ingevulde normale prijs per stuk. ``fallback`` is
    (bron, prijs) als die er niet is: normale prijs van de favoriet, eerder
    ingevulde prijs of historie. Bij een algemene actie hoort de prijs in de feed
    bij een voorbeeldproduct, dus die gebruiken we niet.
    """
    pct = discount(hit) / 100
    group = group_size(hit)
    eligible = qty if group <= 1 else (qty // group) * group
    was = hit.get("price_was")
    now = hit.get("price_now")
    source: str | None = None
    unit: float | None = None
    if price is not None and price > 0:
        source, unit = PRICE_EXACT, float(price)
    elif not hit.get("general") and isinstance(was, (int, float)) and was > 0:
        source, unit = PRICE_FEED, float(was)
    elif fallback and fallback[1] and fallback[1] > 0:
        source, unit = fallback[0], float(fallback[1])

    amount: float | None = None
    if (
        source == PRICE_FEED
        and group <= 1
        and isinstance(now, (int, float))
        and 0 < now < unit  # type: ignore[operator]
    ):
        amount = (unit - now) * qty  # type: ignore[operator]
    elif unit is not None and pct:
        amount = pct * unit * eligible
    return {
        "qty": qty,
        "eligible": eligible,
        "pct": round(pct * 100) if pct else None,
        "price": unit,
        "price_source": source,
        "estimate": source in ESTIMATED,
        "amount": round(amount, 2) if amount is not None else None,
    }


def make_record(
    hit: dict[str, Any], item: str, todo_entity: str, uid: str, saving: dict[str, Any], today: date
) -> dict[str, Any]:
    return {
        "uid": uid,
        "todo_entity": todo_entity,
        "item": item,
        "term": normalize(hit.get("match") or item),
        "store": hit.get("store"),
        "title": hit.get("title"),
        "deal_text": hit.get("deal_text"),
        "general": bool(hit.get("general")),
        "needs_price": needs_price(hit),
        "date": today.isoformat(),
        "hit": {k: hit.get(k) for k in ("store", "title", "deal_text", "price_now", "price_was", "min_qty", "effective_pct", "discount_pct", "general", "match", "deal_key")},
        **saving,
    }


def prune(records: list[dict[str, Any]], today: date) -> None:
    cutoff = (today - timedelta(days=SAVINGS_KEEP_DAYS)).isoformat()
    records[:] = [r for r in records if r.get("date", "") >= cutoff]


def summary(records: list[dict[str, Any]], today: date) -> dict[str, Any]:
    """Totalen per maand en dit jaar."""
    months: dict[str, dict[str, Any]] = {}
    for r in records:
        month = str(r.get("date", ""))[:7]
        m = months.setdefault(month, {"month": month, "exact": 0.0, "estimated": 0.0, "actions": 0, "unpriced": 0})
        m["actions"] += 1
        amount = r.get("amount")
        if amount is None:
            m["unpriced"] += 1
        elif r.get("estimate"):
            m["estimated"] += amount
        else:
            m["exact"] += amount
    for m in months.values():
        m["exact"] = round(m["exact"], 2)
        m["estimated"] = round(m["estimated"], 2)
        m["total"] = round(m["exact"] + m["estimated"], 2)
    this_month = today.isoformat()[:7]
    year = today.isoformat()[:4]
    current = months.get(this_month) or {"month": this_month, "exact": 0.0, "estimated": 0.0, "actions": 0, "unpriced": 0, "total": 0.0}
    return {
        "month": current,
        "year_total": round(sum(m["total"] for k, m in months.items() if k.startswith(year)), 2),
        "months": [months[k] for k in sorted(months)][-12:],
        "recent": sorted(records, key=lambda r: r.get("date", ""), reverse=True)[:15],
    }
