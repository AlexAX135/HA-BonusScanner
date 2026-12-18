"""Filterlogica voor aanbiedingen, zonder afhankelijkheid van Home Assistant."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
import re
from typing import Any
import unicodedata

from .const import SOURCE_KEYWORD, SOURCE_LIST, WEEK_BOTH

# Velden die we van elke aanbieding bewaren. Alles daarbuiten (afbeeldingen,
# interne sleutels) laten we weg om geheugen en attributen klein te houden.
DEAL_FIELDS = (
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

_WORD_SPLIT = re.compile(r"[^0-9a-z]+")
# "2 melk", "2x melk", "2 × melk", "3 st. appels" -> alleen de productnaam.
_LEADING_QTY = re.compile(r"^\s*\d+(?:[.,]\d+)?\s*(?:x|×|st\.?|stuks)?\s+", re.IGNORECASE)


def normalize(text: Any) -> str:
    """Maak tekst vergelijkbaar: kleine letters, geen accenten, enkele spaties."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())


def words(text: Any) -> list[str]:
    """Splits genormaliseerde tekst in woorden."""
    return [w for w in _WORD_SPLIT.split(normalize(text)) if w]


def clean_keywords(keywords: Iterable[str]) -> list[str]:
    """Verwijder lege en dubbele zoekwoorden, met behoud van volgorde."""
    seen: dict[str, None] = {}
    for keyword in keywords:
        norm = normalize(keyword)
        if norm:
            seen.setdefault(norm, None)
    return list(seen)


def item_to_term(summary: str) -> str:
    """Maak van een boodschappenlijst-item een zoekterm (zonder aantal vooraan)."""
    return normalize(_LEADING_QTY.sub("", summary or ""))


# Vanaf deze lengte mag een zoekwoord ook midden in een woord staan, zodat
# Nederlandse samenstellingen werken ("bonen" in "koffiebonen"). Kortere woorden
# moeten aan het begin staan, anders vindt "ei" ook "zeilen".
MIN_INFIX_LEN = 4


def _word_matches(word: str, title_words: list[str]) -> bool:
    if len(word) >= MIN_INFIX_LEN:
        return any(word in tw for tw in title_words)
    return any(tw.startswith(word) for tw in title_words)


def term_matches(term_words: list[str], title_words: list[str]) -> bool:
    """Elk woord van de zoekterm moet in de titel voorkomen.

    "koffie" vindt "koffiebonen", "bonen" vindt "koffiebonen", "ei" vindt "eieren"
    maar niet "zeilen". "pepsi max" vindt ook "PepsiMax".
    """
    if not term_words:
        return False
    if all(_word_matches(w, title_words) for w in term_words):
        return True
    joined = "".join(term_words)
    return len(term_words) > 1 and len(joined) >= MIN_INFIX_LEN and joined in "".join(title_words)


@dataclass
class Source:
    """De bron, teruggebracht tot wat we nodig hebben."""

    generated: str | None
    available_stores: list[str]
    failed_stores: list[str]
    total_deals: int
    deals: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Term:
    """Een zoekterm met herkomst."""

    text: str
    source: str = SOURCE_KEYWORD
    todo_entity: str | None = None
    item: str | None = None


def _is_expired(deal: dict[str, Any], today: date) -> bool:
    valid_until = deal.get("valid_until")
    if not valid_until:
        return False
    try:
        return date.fromisoformat(str(valid_until)[:10]) < today
    except ValueError:
        return False


def parse_source(payload: dict[str, Any], today: date) -> Source:
    """Lees deals.json en houd alleen geldige aanbiedingen met de nodige velden over."""
    raw = [d for d in payload.get("deals") or [] if isinstance(d, dict)]
    store_status = payload.get("stores") or {}

    deals: list[dict[str, Any]] = []
    for deal in raw:
        if _is_expired(deal, today):
            continue
        slim = {name: deal.get(name) for name in DEAL_FIELDS}
        slim["_key"] = deal.get("key") or normalize(deal.get("title"))
        slim["_words"] = words(deal.get("title"))
        deals.append(slim)

    available = sorted(
        {*store_status.keys(), *(d.get("store") for d in raw if d.get("store"))}
    )
    failed = sorted(
        name
        for name, status in store_status.items()
        if isinstance(status, dict) and status.get("ok") is False
    )
    return Source(
        generated=payload.get("generated"),
        available_stores=available,
        failed_stores=failed,
        total_deals=len(raw),
        deals=deals,
    )


def match_deals(
    source: Source,
    terms: Iterable[Term],
    stores: Iterable[str],
    week: str,
) -> list[dict[str, Any]]:
    """Zoek aanbiedingen die bij de zoektermen passen.

    Een lege winkellijst betekent: alle winkels.
    """
    prepared = [(t, words(t.text)) for t in terms]
    prepared = [(t, w) for t, w in prepared if w]
    store_filter = {normalize(s) for s in stores if normalize(s)}

    hits: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    if not prepared:
        return hits

    for deal in source.deals:
        store = deal.get("store") or ""
        if store_filter and normalize(store) not in store_filter:
            continue
        if week != WEEK_BOTH and deal.get("week") and deal.get("week") != week:
            continue
        term = next(
            (t for t, w in prepared if term_matches(w, deal["_words"])), None
        )
        if term is None:
            continue
        dedupe_key = (store, deal["_key"], str(deal.get("week") or ""))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        hit = {k: v for k, v in deal.items() if not k.startswith("_")}
        hit["match"] = term.text
        hit["source"] = term.source
        if term.source == SOURCE_LIST:
            hit["todo_entity"] = term.todo_entity
            hit["item"] = term.item
        hits.append(hit)

    hits.sort(
        key=lambda h: (
            -discount(h),
            normalize(h["store"]),
            normalize(h["title"]),
        )
    )
    return hits


def discount(deal: dict[str, Any]) -> float:
    """Korting in procenten: effectieve korting, anders de genoemde korting."""
    for key in ("effective_pct", "discount_pct"):
        value = deal.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return 0.0


def keyword_terms(keywords: Iterable[str]) -> list[Term]:
    """Vaste zoektermen."""
    return [Term(text=k, source=SOURCE_KEYWORD) for k in clean_keywords(keywords)]


def list_terms(items_per_list: dict[str, list[str]]) -> list[Term]:
    """Zoektermen uit de openstaande items van to-do-lijsten."""
    terms: list[Term] = []
    seen: set[str] = set()
    for entity_id, items in items_per_list.items():
        for summary in items:
            text = item_to_term(summary)
            if not text or text in seen:
                continue
            seen.add(text)
            terms.append(
                Term(text=text, source=SOURCE_LIST, todo_entity=entity_id, item=summary)
            )
    return terms
