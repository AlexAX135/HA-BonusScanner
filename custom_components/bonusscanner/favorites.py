"""Favorieten: producten die je volgt, met drempel, historie en topdeals."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
import uuid

import voluptuous as vol

from .const import SOURCE_FAVORITE, WEEK_BOTH
from .matching import Source, Term, discount, match_deals, normalize, words

CONF_FAVORITES = "favorites"

# Historie: na zoveel acties zeggen we iets over "top".
MIN_HISTORY = 6
TOP_SHARE = 0.2  # beste 20%
PRICE_WINDOW_DAYS = 182
HISTORY_KEEP_DAYS = 730
FEED_TOP_TAG = "beste prijs in 4 weken"


def _price(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(str(value).replace(",", "."))


FAVORITE_SCHEMA = vol.Schema(
    {
        vol.Optional("id"): str,
        vol.Required("name"): vol.All(str, vol.Strip, vol.Length(min=1, max=80)),
        vol.Optional("aliases", default=list): [str],
        vol.Optional("exclude", default=list): [str],
        vol.Optional("stores", default=list): [str],
        vol.Optional("normal_price"): vol.Any(None, vol.All(_price, vol.Any(None, vol.Range(min=0, max=1000)))),
        vol.Optional("min_pct"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=1, max=99))),
        vol.Optional("max_price"): vol.Any(None, vol.All(_price, vol.Any(None, vol.Range(min=0, max=1000)))),
        vol.Optional("only_top", default=False): bool,
        vol.Optional("notify", default=True): bool,
    }
)


def clean_favorites(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Valideer en geef nieuwe favorieten een id."""
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        fav = FAVORITE_SCHEMA(dict(item))
        fav["id"] = fav.get("id") or uuid.uuid4().hex[:10]
        if fav["id"] in seen:
            fav["id"] = uuid.uuid4().hex[:10]
        seen.add(fav["id"])
        fav["aliases"] = [a for a in dict.fromkeys(normalize(a) for a in fav["aliases"]) if a]
        fav["exclude"] = [e for e in dict.fromkeys(normalize(e) for e in fav["exclude"]) if e]
        fav["stores"] = list(dict.fromkeys(fav["stores"]))
        for key in ("normal_price", "min_pct", "max_price"):
            fav.setdefault(key, None)
        result.append(fav)
    return result


def favorite_terms(fav: dict[str, Any]) -> list[Term]:
    texts = [fav["name"], *fav.get("aliases", [])]
    return [
        Term(text=t, source=SOURCE_FAVORITE, favorite_id=fav["id"])
        for t in dict.fromkeys(normalize(t) for t in texts)
        if t
    ]


def unit_price(hit: dict[str, Any], normal_price: float | None = None) -> float | None:
    """Wat je per stuk betaalt met de actie, als dat te bepalen is."""
    pct = discount(hit) / 100
    was = hit.get("price_was")
    now = hit.get("price_now")
    if isinstance(was, (int, float)) and was > 0 and pct:
        return round(was * (1 - pct), 2)
    if isinstance(now, (int, float)) and now > 0 and (hit.get("min_qty") or 1) <= 1:
        return float(now)
    if normal_price and pct:
        return round(normal_price * (1 - pct), 2)
    return None


def match_favorites(
    source: Source,
    favorites: list[dict[str, Any]],
    stores: list[str],
    feedback: dict[str, dict[str, bool]] | None = None,
) -> list[dict[str, Any]]:
    """Alle acties per favoriet, beide weken. Zonder eigen winkels gelden de algemene."""
    hits: list[dict[str, Any]] = []
    for fav in favorites:
        exclude = [words(e) for e in fav.get("exclude", [])]
        found = match_deals(source, favorite_terms(fav), fav.get("stores") or stores, WEEK_BOTH, feedback)
        for hit in found:
            title_words = words(hit.get("title"))
            if any(ex and all(w in title_words for w in ex) for ex in exclude):
                continue
            hit["favorite"] = fav["name"]
            hit["unit_price_deal"] = unit_price(hit, fav.get("normal_price"))
            hits.append(hit)
    return hits


# ---------- historie ----------


def history_key(hit: dict[str, Any]) -> str:
    return "|".join(
        (
            normalize(hit.get("store")),
            str(hit.get("deal_key") or normalize(hit.get("title"))),
            str(hit.get("valid_until") or hit.get("week") or ""),
        )
    )


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def record_history(entries: list[dict[str, Any]], hits: list[dict[str, Any]], today: date) -> bool:
    """Voeg nieuwe acties toe aan de historie van één favoriet. True als er iets veranderde."""
    known = {e["k"] for e in entries}
    changed = False
    for hit in hits:
        key = history_key(hit)
        if key in known:
            continue
        known.add(key)
        entries.append(
            {
                "k": key,
                "d": (hit.get("valid_from") or today.isoformat())[:10],
                "s": hit.get("store"),
                "t": hit.get("title"),
                "x": hit.get("deal_text"),
                "p": discount(hit) or None,
                "n": hit.get("price_now"),
                "w": hit.get("price_was"),
                "u": hit.get("unit_price_deal"),
            }
        )
        changed = True
    cutoff = today - timedelta(days=HISTORY_KEEP_DAYS)
    before = len(entries)
    entries[:] = [e for e in entries if (_day(e.get("d")) or today) >= cutoff]
    return changed or len(entries) != before


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[index]


def top_reason(hit: dict[str, Any], entries: list[dict[str, Any]], today: date) -> str | None:
    """Waarom dit een topdeal is ("history", "price" of "feed"), of None."""
    key = history_key(hit)
    others = [e for e in entries if e["k"] != key]
    pct = discount(hit)
    if len(others) >= MIN_HISTORY:
        pcts = [float(e["p"]) for e in others if e.get("p")]
        if pct and pcts and pct >= _quantile(pcts, 1 - TOP_SHARE) and pct > _quantile(pcts, 0.5):
            return "history"
        price = hit.get("unit_price_deal")
        window = today - timedelta(days=PRICE_WINDOW_DAYS)
        prices = [
            float(e["u"]) for e in others if e.get("u") and (_day(e.get("d")) or today) >= window
        ]
        if price and len(prices) >= MIN_HISTORY // 2 and price < min(prices):
            return "price"
        return None
    if any(normalize(t) == FEED_TOP_TAG for t in hit.get("tags") or []):
        return "feed"
    return None


def meets_threshold(hit: dict[str, Any], fav: dict[str, Any]) -> bool:
    """Haalt deze actie de drempel van de favoriet?"""
    if fav.get("only_top") and not hit.get("top"):
        return False
    min_pct = fav.get("min_pct")
    if min_pct and discount(hit) < min_pct:
        return False
    max_price = fav.get("max_price")
    if max_price:
        price = hit.get("unit_price_deal")
        if price is None or price > max_price:
            return False
    return True


def history_stats(entries: list[dict[str, Any]], today: date) -> dict[str, Any]:
    """Samenvatting voor de Favorieten-tab."""
    dated = sorted((e for e in entries if _day(e.get("d"))), key=lambda e: e["d"])
    pcts = [float(e["p"]) for e in dated if e.get("p")]
    per_store: dict[str, list[date]] = {}
    for e in dated:
        per_store.setdefault(e.get("s") or "?", []).append(_day(e["d"]))  # type: ignore[arg-type]
    stores = []
    for store, days in per_store.items():
        unique = sorted(set(days))
        gaps = [(b - a).days for a, b in zip(unique, unique[1:]) if (b - a).days >= 4]
        stores.append(
            {
                "store": store,
                "count": len(unique),
                "every_weeks": round(sum(gaps) / len(gaps) / 7, 1) if gaps else None,
                "last": unique[-1].isoformat(),
                "weeks_ago": max(0, (today - unique[-1]).days // 7),
            }
        )
    stores.sort(key=lambda s: (-s["count"], s["store"]))
    # Sparkline: hoogste korting per week, laatste 52 weken.
    weeks: dict[str, float] = {}
    since = today - timedelta(days=364)
    for e in dated:
        d = _day(e["d"])
        if d and d >= since and e.get("p"):
            monday = (d - timedelta(days=d.weekday())).isoformat()
            weeks[monday] = max(weeks.get(monday, 0.0), float(e["p"]))
    prices = [float(e["u"]) for e in dated if e.get("u")]
    return {
        "count": len(dated),
        "enough": len(dated) >= MIN_HISTORY,
        "avg_pct": round(sum(pcts) / len(pcts)) if pcts else None,
        "max_pct": round(max(pcts)) if pcts else None,
        "top_from": round(_quantile(pcts, 1 - TOP_SHARE)) if len(pcts) >= MIN_HISTORY else None,
        "best_price": min(prices) if prices else None,
        "first": dated[0]["d"] if dated else None,
        "stores": stores,
        "weeks": [{"week": w, "pct": round(p)} for w, p in sorted(weeks.items())],
        "recent": [
            {k: e.get(k) for k in ("d", "s", "t", "x", "p", "u")} for e in dated[-8:][::-1]
        ],
    }
