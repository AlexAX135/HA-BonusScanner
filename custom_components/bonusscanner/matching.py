"""Filterlogica voor aanbiedingen, zonder afhankelijkheid van Home Assistant."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
import unicodedata

from .const import WEEK_BOTH

# Velden die we van elke treffer bewaren. Alles daarbuiten (afbeeldingen,
# interne sleutels) laten we weg om attributen klein te houden.
HIT_FIELDS = (
    "store",
    "title",
    "deal_text",
    "price_now",
    "price_was",
    "size",
    "valid_from",
    "valid_until",
    "discount_pct",
    "week",
    "url",
)


def normalize(text: Any) -> str:
    """Maak tekst vergelijkbaar: kleine letters, geen accenten, enkele spaties."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())


def clean_keywords(keywords: Iterable[str]) -> list[str]:
    """Verwijder lege en dubbele zoekwoorden, met behoud van volgorde."""
    seen: dict[str, None] = {}
    for keyword in keywords:
        norm = normalize(keyword)
        if norm:
            seen.setdefault(norm, None)
    return list(seen)


@dataclass
class FilterResult:
    """Uitkomst van het filteren van de bron."""

    generated: str | None
    available_stores: list[str]
    failed_stores: list[str]
    total_deals: int
    hits: list[dict[str, Any]] = field(default_factory=list)


def _is_expired(deal: dict[str, Any], today: date) -> bool:
    valid_until = deal.get("valid_until")
    if not valid_until:
        return False
    try:
        return date.fromisoformat(str(valid_until)[:10]) < today
    except ValueError:
        return False


def filter_deals(
    payload: dict[str, Any],
    keywords: Iterable[str],
    stores: Iterable[str],
    week: str,
    today: date,
) -> FilterResult:
    """Filter de deals uit deals.json op zoekwoorden, winkels en week.

    - Zoekwoorden worden zonder hoofdletters en accenten in de titel gezocht.
      Een zoekwoord van meerdere woorden matcht als alle woorden voorkomen.
    - Een lege winkellijst betekent: alle winkels.
    - Verlopen aanbiedingen worden overgeslagen.
    """
    deals = payload.get("deals") or []
    store_status = payload.get("stores") or {}

    available = sorted(
        {*store_status.keys(), *(d.get("store") for d in deals if d.get("store"))}
    )
    failed = sorted(
        name
        for name, status in store_status.items()
        if isinstance(status, dict) and status.get("ok") is False
    )

    words_per_keyword = [
        (kw, kw.split()) for kw in clean_keywords(keywords)
    ]
    store_filter = {normalize(s) for s in stores if normalize(s)}

    hits: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    if words_per_keyword:
        for deal in deals:
            if not isinstance(deal, dict):
                continue
            store = deal.get("store") or ""
            if store_filter and normalize(store) not in store_filter:
                continue
            if week != WEEK_BOTH and deal.get("week") and deal.get("week") != week:
                continue
            if _is_expired(deal, today):
                continue

            title = normalize(deal.get("title"))
            matched = next(
                (kw for kw, words in words_per_keyword if all(w in title for w in words)),
                None,
            )
            if matched is None:
                continue

            dedupe_key = (store, deal.get("key") or title, str(deal.get("week") or ""))
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            hit = {name: deal.get(name) for name in HIT_FIELDS}
            hit["keyword"] = matched
            hits.append(hit)

    hits.sort(
        key=lambda h: (
            normalize(h["store"]),
            -(h.get("discount_pct") or 0),
            normalize(h["title"]),
        )
    )

    return FilterResult(
        generated=payload.get("generated"),
        available_stores=available,
        failed_stores=failed,
        total_deals=len(deals),
        hits=hits,
    )
