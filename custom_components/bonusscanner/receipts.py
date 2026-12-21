"""Bonnetje scannen: een foto van de kassabon vult de bespaarteller met echte bedragen.

De foto gaat via de AI Task van Home Assistant naar een AI-integratie die afbeeldingen
leest (bijv. Google Gemini, OpenAI, Anthropic of lokaal Ollama). Dit bestand bevat de
logica zonder Home Assistant: het antwoord lezen en de bonregels koppelen.
"""

from __future__ import annotations

from datetime import date, timedelta
import json
import re
from typing import Any

from .matching import item_to_term, normalize, words
from .savings import compute_saving

RECEIPT_KEEP_DAYS = 30
MATCH_DAYS = 3  # afgevinkt tot zoveel dagen voor de bondatum
MIN_SCORE = 0.5

INSTRUCTIONS = """Lees deze afbeelding van een Nederlandse kassabon en geef ALLEEN JSON terug, zonder uitleg.
Het kan een foto van een papieren bon zijn, of een screenshot van een digitale bon uit een supermarkt-app
(bijv. Albert Heijn of Jumbo), waar korting vaak als "Bonus", "Actie" of "Je bespaart" bij een product staat.

Formaat:
{"store": "winkelnaam", "date": "JJJJ-MM-DD", "lines": [{"text": "regel zoals op de bon", "qty": 1, "price": 2.49, "discount": 0.0}], "total": 12.34, "total_discount": 1.20}

Regels:
- Eén item in "lines" per gekocht product. "price" is het bedrag op de productregel, voor korting.
- "qty" is het aantal (bij "2 x 1,25" is qty 2 en price 2,50). Gewogen producten: qty 1.
- Kortingsregels (bijv. "BONUS", "Actie", "korting", "2e gratis", negatieve bedragen) zijn geen eigen product:
  tel het bedrag als positief getal op bij "discount" van het product waar de korting bij hoort,
  meestal de regel erboven. Staat er alleen een totaal aan korting, zet het dan in "total_discount".
- Gebruik punten als decimaalteken. Laat statiegeld, tasjes, subtotalen, btw en betaalregels weg.
- Onbekend? Gebruik null.
"""


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d,.\-]", "", str(value))
    if text.count(",") == 1 and text.count(".") <= 1 and text.rfind(",") > text.rfind("."):
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_ai_result(data: Any) -> dict[str, Any]:
    """Maak van het AI-antwoord (tekst of dict) een nette bon. Gooit ValueError als het niets is."""
    if isinstance(data, str):
        text = data.strip()
        fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
        if fenced:
            text = fenced.group(1)
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Geen bon herkend in het antwoord")
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Geen bon herkend in het antwoord")
    lines = []
    for raw in data.get("lines") or []:
        if not isinstance(raw, dict) or not str(raw.get("text") or "").strip():
            continue
        qty = _num(raw.get("qty")) or 1.0
        price = _num(raw.get("price"))
        discount = abs(_num(raw.get("discount")) or 0.0)
        lines.append(
            {
                "text": str(raw["text"]).strip(),
                "qty": int(qty) if qty == int(qty) else qty,
                "price": round(price, 2) if price is not None else None,
                "discount": round(discount, 2),
            }
        )
    if not lines:
        raise ValueError("Geen productregels herkend. Maak de foto scherper of van dichterbij.")
    day = str(data.get("date") or "")[:10]
    try:
        date.fromisoformat(day)
    except ValueError:
        day = ""
    return {
        "store": str(data.get("store") or "").strip() or None,
        "date": day or None,
        "lines": lines,
        "total": _num(data.get("total")),
        "total_discount": abs(_num(data.get("total_discount")) or 0.0) or None,
    }


def _word_score(item_words: list[str], line_words: list[str]) -> float:
    """Hoeveel woorden van het item op de bonregel staan, ook afgekort ("halfv" voor "halfvolle")."""
    if not item_words or not line_words:
        return 0.0
    hits = 0
    for w in item_words:
        if any(
            lw == w
            or (len(lw) >= 3 and w.startswith(lw))
            or (len(w) >= 4 and lw.startswith(w[: max(4, len(w) - 2)]))
            or (len(w) >= 5 and w in lw)
            or (len(lw) >= 4 and lw in w)  # "bonen" in "koffiebonen"
            for lw in line_words
        ):
            hits += 1
    return hits / len(item_words)


def line_score(record: dict[str, Any], line: dict[str, Any]) -> float:
    line_words = words(line.get("text"))
    item = _word_score(words(item_to_term(record.get("item") or "")), line_words)
    title = _word_score([w for w in words(record.get("title")) if len(w) > 2], line_words)
    return max(item, title * 0.9)


def candidates(records: list[dict[str, Any]], receipt_day: str | None, today: date) -> list[dict[str, Any]]:
    """Afgevinkte items die bij deze bon kunnen horen (nog niet via een bon bevestigd)."""
    try:
        day = date.fromisoformat(receipt_day) if receipt_day else today
    except ValueError:
        day = today
    lo = (day - timedelta(days=MATCH_DAYS)).isoformat()
    hi = (day + timedelta(days=1)).isoformat()
    return [
        r
        for r in records
        if lo <= str(r.get("date", "")) <= hi and r.get("price_source") != "receipt" and not str(r.get("uid", "")).startswith("bon:")
    ]


def _store_factor(receipt: dict[str, Any], record: dict[str, Any]) -> float:
    """Andere winkel dan op de bon: minder waarschijnlijk."""
    a, b = normalize(receipt.get("store")), normalize(record.get("store"))
    if not a or not b:
        return 1.0
    return 1.0 if a in b or b in a or a.split()[0] == b.split()[0] else 0.6


def open_records(items: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    """Items die nog op een lijst staan; bij bevestigen van de bon worden ze afgevinkt."""
    return [
        {"todo_entity": entity, "uid": item["uid"], "item": item["summary"], "open": True}
        for entity, its in items.items()
        for item in its
        if item.get("uid")
    ]


def propose(receipt: dict[str, Any], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Koppel elke bonregel aan hooguit één item (beste score eerst, afgevinkte voor open)."""
    pairs = sorted(
        (
            (line_score(r, line) * _store_factor(receipt, r), i, r)
            for i, line in enumerate(receipt["lines"])
            for r in records
        ),
        key=lambda p: (-p[0], bool(p[2].get("open"))),
    )
    used_lines: set[int] = set()
    used_records: set[tuple[str, str]] = set()
    result: dict[int, dict[str, Any]] = {}
    for score, i, r in pairs:
        key = (r.get("todo_entity"), r.get("uid"))
        if score < MIN_SCORE or i in used_lines or key in used_records:
            continue
        used_lines.add(i)
        used_records.add(key)  # type: ignore[arg-type]
        result[i] = {
            "todo_entity": r.get("todo_entity"),
            "uid": r.get("uid"),
            "score": round(score, 2),
            "open": bool(r.get("open")),
        }
    out = []
    for i, line in enumerate(receipt["lines"]):
        match = result.get(i)
        out.append(
            {
                "line": i,
                "match": match,
                # Korting op de bon zonder afgevinkt item: voorstellen als extra besparing.
                "extra": match is None and line["discount"] > 0,
            }
        )
    return out


def unit_price(line: dict[str, Any]) -> float | None:
    price = line.get("price")
    qty = line.get("qty") or 1
    if price is None or not qty:
        return None
    return round(float(price) / float(qty), 2)


FAVORITE_SCORE = 0.75


def favorites_for_line(line: dict[str, Any], favorites: list[dict[str, Any]], item: str | None = None) -> list[str]:
    """Favorieten (id) die bij een bonregel horen, via de bontekst of het gekoppelde lijstitem."""
    texts = [line.get("text") or ""] + ([item] if item else [])
    out = []
    for fav in favorites:
        names = [fav.get("name") or "", *(fav.get("aliases") or [])]
        if any(
            line_score({"item": name}, {"text": text}) >= FAVORITE_SCORE for name in names if name for text in texts
        ):
            out.append(fav["id"])
    return out


def remember_prices(
    receipt: dict[str, Any],
    linked_items: dict[int, str],
    favorites: list[dict[str, Any]],
    prices: dict[str, float],
    paid: dict[str, dict[str, Any]],
) -> int:
    """Prijzen van de bon onthouden: per gekoppeld lijstitem en per favoriet (laatst betaald).

    Wat er overschreven wordt, komt in ``receipt["undo"]``, zodat het verwijderen van
    de bon het weer kan terugzetten.
    """
    count = 0
    day = receipt.get("date") or str(receipt.get("created", ""))[:10]
    undo = receipt.setdefault("undo", {"prices": {}, "paid": {}})
    for i, line in enumerate(receipt["lines"]):
        price = unit_price(line)
        if not price or price <= 0:
            continue
        item = linked_items.get(i)
        if item and (term := item_to_term(item)):
            undo["prices"].setdefault(term, {"before": prices.get(term), "set": price})
            undo["prices"][term]["set"] = price
            prices[term] = price
            count += 1
        for fav_id in favorites_for_line(line, favorites, item):
            if (paid.get(fav_id) or {}).get("date", "") > day:
                continue  # er is al een nieuwere bon
            if fav_id not in undo["paid"]:
                undo["paid"][fav_id] = paid.get(fav_id)
            paid[fav_id] = {
                "price": price,
                "date": day,
                "store": receipt.get("store"),
                "line": line.get("text"),
                "receipt": receipt.get("id"),
            }
            count += 1
    return count


_RECEIPT_FIELDS = ("amount", "price", "price_source", "estimate", "receipt", "receipt_line")


def apply_line(record: dict[str, Any], line: dict[str, Any], receipt_id: str) -> None:
    """Werk een besparing bij met de echte bedragen van de bon."""
    if record.get("receipt") != receipt_id:
        # Bewaren wat er stond, om bij het verwijderen van de bon terug te zetten.
        record["before_receipt"] = {k: record.get(k) for k in _RECEIPT_FIELDS if k in record}
    record["amount"] = round(float(line.get("discount") or 0.0), 2)
    record["price"] = unit_price(line)
    record["price_source"] = "receipt"
    record["estimate"] = False
    record["receipt"] = receipt_id
    record["receipt_line"] = line.get("text")


def undo_receipt(
    receipt: dict[str, Any],
    savings: list[dict[str, Any]],
    prices: dict[str, float],
    paid: dict[str, dict[str, Any]],
) -> dict[str, int]:
    """Draai terug wat een bevestigde bon deed. Afgevinkte items blijven afgevinkt.

    - Extra besparingen van de bon (korting buiten je lijst) verdwijnen.
    - Besparingen die de bon exact maakte, krijgen hun oude bedrag terug. Bij bonnen
      van voor deze versie is dat oude bedrag niet bewaard; dan wordt het opnieuw
      uitgerekend uit de actie, zoals bij afvinken.
    - Onthouden prijzen en "laatst betaald" gaan terug naar wat er stond, behalve als
      een nieuwere bon of een zelf ingevulde prijs ze al heeft vervangen.
    """
    receipt_id = receipt.get("id")
    restored = 0
    before = len(savings)
    savings[:] = [r for r in savings if not str(r.get("uid", "")).startswith(f"bon:{receipt_id}:")]
    removed = before - len(savings)

    for record in savings:
        if record.get("receipt") != receipt_id:
            continue
        for key in _RECEIPT_FIELDS:
            record.pop(key, None)
        prev = record.pop("before_receipt", None)
        if prev is not None:
            record.update(prev)
        else:
            record.update(compute_saving(record.get("hit") or {}, int(record.get("qty") or 1)))
        restored += 1

    undo = receipt.get("undo")
    if undo is not None:
        for term, change in (undo.get("prices") or {}).items():
            if prices.get(term) != change.get("set"):
                continue  # later aangepast: laten staan
            if change.get("before") is None:
                prices.pop(term, None)
            else:
                prices[term] = change["before"]
        for fav_id, prev_paid in (undo.get("paid") or {}).items():
            if (paid.get(fav_id) or {}).get("receipt") != receipt_id:
                continue
            if prev_paid is None:
                paid.pop(fav_id, None)
            else:
                paid[fav_id] = prev_paid
    else:
        # Bon van voor deze versie: "laatst betaald" herkennen aan winkel, datum en regel.
        day = receipt.get("date") or str(receipt.get("created", ""))[:10]
        texts = {line.get("text") for line in receipt.get("lines") or []}
        for fav_id, entry in list(paid.items()):
            if entry.get("date") == day and entry.get("store") == receipt.get("store") and entry.get("line") in texts:
                paid.pop(fav_id)

    return {"removed": removed, "restored": restored}


def extra_record(line: dict[str, Any], receipt: dict[str, Any], index: int, today: date) -> dict[str, Any]:
    """Besparing voor korting op de bon die niet bij een afgevinkt item hoort."""
    return {
        "uid": f"bon:{receipt['id']}:{index}",
        "todo_entity": None,
        "item": line["text"],
        "term": normalize(line["text"]),
        "store": receipt.get("store"),
        "title": line["text"],
        "deal_text": "korting op de bon",
        "general": False,
        "needs_price": False,
        "date": receipt.get("date") or today.isoformat(),
        "hit": {},
        "qty": line.get("qty") or 1,
        "eligible": line.get("qty") or 1,
        "pct": None,
        "price": unit_price(line),
        "price_source": "receipt",
        "estimate": False,
        "amount": round(float(line.get("discount") or 0.0), 2),
        "receipt": receipt["id"],
        "receipt_line": line["text"],
    }


def prune_receipts(receipts: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """Bonnen ouder dan 30 dagen weghalen; geeft de weggehaalde terug (om de foto te wissen)."""
    cutoff = (today - timedelta(days=RECEIPT_KEEP_DAYS)).isoformat()
    old = [r for r in receipts if str(r.get("created", ""))[:10] < cutoff]
    receipts[:] = [r for r in receipts if r not in old]
    return old
