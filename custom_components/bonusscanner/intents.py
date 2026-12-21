"""Assist: vragen over aanbiedingen die de standaard-Assist niet kent.

Items op een to-do-lijst zetten kan Assist zelf al; deze intents voegen toe:
- BonusScannerDeals: wat is er in de aanbieding (eventueel bij één winkel)?
- BonusScannerSearch: is <product> in de aanbieding?
- BonusScannerListDeals: wat van mijn boodschappenlijst is in de aanbieding?
- BonusScannerCheapest: waar is mijn boodschappenlijst het voordeligst?
- BonusScannerFavorites: is er iets van mijn favorieten in de aanbieding?
- BonusScannerSavings: hoeveel heb ik deze maand bespaard?

De Nederlandse zinnen staan in sentences/nl.yaml. Het paneel zet ze desgewenst in
<config>/custom_sentences/nl/. Een AI-assistent (LLM) kan de intents ook zonder
die zinnen gebruiken.
"""

from __future__ import annotations

from collections import defaultdict
import logging
from pathlib import Path
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, intent

from .const import CONF_STORES, CONF_WEEK, DOMAIN, WEEK_THIS
from .matching import keyword_terms, match_deals, normalize

_LOGGER = logging.getLogger(__name__)

CONF_ASSIST = "assist"
SENTENCES_FILE = Path(__file__).parent / "sentences" / "nl.yaml"
SENTENCES_TARGET = ("custom_sentences", "nl", "bonusscanner.yaml")
MARKER = "# Beheerd door BonusScanner"
MAX_SPOKEN = 3


def _entries(hass: HomeAssistant) -> list[Any]:
    return [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED and e.runtime_data.data is not None
    ]


def _discount(hit: dict[str, Any]) -> float:
    for key in ("effective_pct", "discount_pct"):
        value = hit.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return 0.0


def _euro(value: Any) -> str:
    """Bedrag zoals je het zegt: "99 cent", "2 euro", "1 euro 50"."""
    if not isinstance(value, (int, float)):
        return ""
    cents = round(value * 100)
    euros, rest = divmod(cents, 100)
    if euros == 0:
        return f"{rest} cent"
    return f"{euros} euro" + (f" {rest}" if rest else "")


_MONEY = re.compile(r"€\s*(\d+)(?:[,.](\d{1,2}))?|(\d+)(?:[,.](\d{1,2}))?\s*(?:€|euro\b)", re.IGNORECASE)


def _money_words(m: re.Match[str]) -> str:
    whole, frac = (m[1], m[2]) if m[1] is not None else (m[3], m[4])
    return _euro(int(whole) + int((frac or "0").ljust(2, "0")) / 100)


def _saving(hit: dict[str, Any]) -> float:
    now, was = hit.get("price_now"), hit.get("price_was")
    if isinstance(now, (int, float)) and isinstance(was, (int, float)) and was > now:
        return was - now
    return 0.0


_ORDINALS = ("Eén", "Twee", "Drie", "Vier", "Vijf")
_PARENS = re.compile(r"\s*\([^)]*\)")
_CAPS = re.compile(r"\b[A-Z]{4,}\b")


def speak(text: Any) -> str:
    """Maak tekst geschikt om voor te lezen."""
    out = _PARENS.sub("", str(text or ""))  # "(Bijv. Premium pilsener blik)"
    out = re.sub(r"\bop\s*=\s*op\b", "op is op", out, flags=re.IGNORECASE)  # OP=OP
    out = _MONEY.sub(_money_words, out)  # €0,99 -> 99 cent
    out = out.replace("*", "").replace("€", "").replace("%", " procent").replace("=", " is ")
    out = re.sub(r"\s*\+\s*", " plus ", out)  # 1+1 gratis
    out = re.sub(r"\b(\d+)e\b", r"\1de", out)  # 2e gratis
    out = _CAPS.sub(lambda m: m[0].capitalize(), out)  # PLUS, SPAR
    return " ".join(out.split()).strip(" ,.")


def _spoken(hit: dict[str, Any]) -> str:
    """Eén aanbieding als losse zin: winkel vooraan, dan product en actie."""
    deal = hit.get("deal_text") or (_euro(hit.get("price_now")) and f"voor {_euro(hit.get('price_now'))}")
    deal = speak(deal)
    return f"bij {speak(hit.get('store'))}: {speak(hit.get('title'))}{', ' + deal if deal else ''}."


def _enumerate(parts: list[str]) -> str:
    """Genummerde zinnen, zodat duidelijk is waar de volgende aanbieding begint."""
    if len(parts) == 1:
        return parts[0][0].upper() + parts[0][1:]
    return " ".join(f"{_ORDINALS[i]}, {p}" for i, p in enumerate(parts))


def _best(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for hit in hits:
        seen.setdefault(f"{hit.get('store')}|{hit.get('title')}", hit)
    return sorted(seen.values(), key=lambda h: -_discount(h))


def _favorite_best(entries: list[Any], store: str | None = None) -> list[tuple[str, dict[str, Any]]]:
    """Beste aanbieding per favoriet die aan de drempel voldoet, topdeals eerst."""
    per_fav: dict[str, dict[str, Any]] = {}
    for entry in entries:
        for hit in _filter_store(entry.runtime_data.data.favorite_hits, store):
            if not hit.get("meets"):
                continue
            name = hit.get("favorite") or hit.get("match") or ""
            current = per_fav.get(name)
            if current is None or (hit.get("top"), _discount(hit)) > (current.get("top"), _discount(current)):
                per_fav[name] = hit
    return sorted(per_fav.items(), key=lambda kv: (not kv[1].get("top"), -_discount(kv[1])))


def _favorite_part(name: str, hit: dict[str, Any]) -> str:
    deal = speak(hit.get("deal_text"))
    top = "topdeal, " if hit.get("top") else ""
    return f"{speak(name)}, {top}bij {speak(hit.get('store'))}{': ' + deal if deal else ''}."


def _filter_store(hits: list[dict[str, Any]], store: str | None) -> list[dict[str, Any]]:
    if not store:
        return hits
    wanted = normalize(store)
    return [h for h in hits if normalize(h.get("store") or "") == wanted]


def _say(intent_obj: intent.Intent, text: str) -> intent.IntentResponse:
    response = intent_obj.create_response()
    response.async_set_speech(text)
    return response


class _Base(intent.IntentHandler):
    def _entries_or_error(self, intent_obj: intent.Intent) -> list[Any]:
        entries = _entries(intent_obj.hass)
        if not entries:
            raise intent.IntentHandleError("BonusScanner heeft nog geen aanbiedingen geladen")
        return entries


class DealsIntent(_Base):
    intent_type = "BonusScannerDeals"
    description = "Noemt de beste supermarktaanbiedingen voor de vaste zoektermen en de boodschappenlijst, optioneel bij één winkel."

    @property
    def slot_schema(self) -> dict:
        return {vol.Optional("store"): cv.string}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        slots = self.async_validate_slots(intent_obj.slots)
        store = slots.get("store", {}).get("value")
        hits = []
        entries = self._entries_or_error(intent_obj)
        for entry in entries:
            hits += entry.runtime_data.data.list_hits + entry.runtime_data.data.keyword_hits
        favorites = _favorite_best(entries, store)
        fav_keys = {f"{h.get('store')}|{h.get('title')}" for _, h in favorites}
        hits = [h for h in _best(_filter_store(hits, store)) if f"{h.get('store')}|{h.get('title')}" not in fav_keys]
        where = f" bij {speak(store)}" if store else ""
        fav_text = ""
        if favorites:
            # Favorieten eerst, en duidelijk als favorieten benoemd.
            parts = [_favorite_part(name, hit) for name, hit in favorites[:MAX_SPOKEN]]
            noun = "favoriet" if len(favorites) == 1 else "favorieten"
            fav_text = f"Van je favorieten {'is' if len(favorites) == 1 else 'zijn'} er {len(favorites)}{where} in de aanbieding. {_enumerate(parts)}"
            if len(favorites) > MAX_SPOKEN:
                fav_text += f" En nog {len(favorites) - MAX_SPOKEN} {noun} in BonusScanner."
            if not hits:
                return _say(intent_obj, fav_text)
            fav_text += " "
        if not hits:
            return _say(intent_obj, f"Ik zie nu geen aanbiedingen{where} voor je zoektermen of boodschappenlijst.")
        top = [_spoken(h) for h in hits[:MAX_SPOKEN]]
        noun = "aanbieding" if len(hits) == 1 else "aanbiedingen"
        intro = f"{fav_text}Verder heb ik {len(hits)} andere {noun}{where} voor je." if fav_text else f"Ik heb {len(hits)} {noun}{where} voor je."
        if len(hits) > MAX_SPOKEN:
            intro += f" Dit zijn de beste {len(top)}."
            more = f" De andere {len(hits) - MAX_SPOKEN} staan in BonusScanner."
        else:
            more = ""
        return _say(intent_obj, f"{intro} {_enumerate(top)}{more}")


class SearchIntent(_Base):
    intent_type = "BonusScannerSearch"
    description = "Zoekt of een product nu in de aanbieding is bij de supermarkten, ook als het geen vaste zoekterm is."

    @property
    def slot_schema(self) -> dict:
        return {vol.Required("product"): cv.string, vol.Optional("store"): cv.string}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        slots = self.async_validate_slots(intent_obj.slots)
        product = slots["product"]["value"].strip()
        store = slots.get("store", {}).get("value")
        # "is er iets van mijn favorieten/boodschappenlijst ..." valt soms in de vrije-tekstzin.
        if "mijn favorieten" in normalize(product):
            return await FavoritesIntent().async_handle(intent_obj)
        if "mijn boodschappen" in normalize(product):
            return await ListDealsIntent().async_handle(intent_obj)
        hits: list[dict[str, Any]] = []
        for entry in self._entries_or_error(intent_obj):
            source = entry.runtime_data.source
            if source is None:
                continue
            options = entry.options
            stores = [store] if store else options.get(CONF_STORES, [])
            hits += await intent_obj.hass.async_add_executor_job(
                match_deals, source, keyword_terms([product]), stores, options.get(CONF_WEEK, WEEK_THIS)
            )
        hits = _best(hits)
        where = f" bij {speak(store)}" if store else ""
        if not hits:
            return _say(intent_obj, f"Nee, {product} is nu niet in de aanbieding{where}.")
        top = [_spoken(h) for h in hits[:MAX_SPOKEN]]
        more = f" Er zijn nog {len(hits) - MAX_SPOKEN} andere." if len(hits) > MAX_SPOKEN else ""
        count = f"{len(hits)} aanbiedingen" if len(hits) > 1 else "1 aanbieding"
        return _say(intent_obj, f"Ja, voor {product}{where} heb ik {count}. {_enumerate(top)}{more}")


class ListDealsIntent(_Base):
    intent_type = "BonusScannerListDeals"
    description = "Noemt welke items op de boodschappenlijst nu in de aanbieding zijn en waar."

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        per_item: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entry in self._entries_or_error(intent_obj):
            for hit in entry.runtime_data.data.list_hits:
                per_item[hit.get("item") or hit.get("match")].append(hit)
        if not per_item:
            return _say(intent_obj, "Er staat nu niets van je boodschappenlijst in de aanbieding.")
        parts = []
        for item, hits in sorted(per_item.items(), key=lambda kv: -_discount(_best(kv[1])[0])):
            best = _best(hits)[0]
            deal = speak(best.get("deal_text"))
            parts.append(f"{speak(item)}, bij {speak(best.get('store'))}{': ' + deal if deal else ''}.")
        count = len(parts)
        more = f" En nog {count - MAX_SPOKEN} in BonusScanner." if count > MAX_SPOKEN else ""
        noun = "item" if count == 1 else "items"
        return _say(intent_obj, f"{count} {noun} van je lijst {'is' if count == 1 else 'zijn'} in de aanbieding. {_enumerate(parts[:MAX_SPOKEN])}{more}")


class CheapestIntent(_Base):
    intent_type = "BonusScannerCheapest"
    description = "Vertelt bij welke supermarkt de meeste items van de boodschappenlijst in de aanbieding zijn en hoeveel je bespaart."

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        per_store: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for entry in self._entries_or_error(intent_obj):
            for hit in entry.runtime_data.data.list_hits:
                item = hit.get("item") or hit.get("match") or ""
                current = per_store[hit.get("store") or "?"].get(item)
                # Per winkel per item de grootste besparing tellen.
                if current is None or _saving(hit) > _saving(current):
                    per_store[hit.get("store") or "?"][item] = hit
        if not per_store:
            return _say(intent_obj, "Er staat nu niets van je boodschappenlijst in de aanbieding, dus het maakt niet uit waar je heen gaat.")
        ranking = sorted(
            ((store, len(items), sum(_saving(h) for h in items.values())) for store, items in per_store.items()),
            key=lambda r: (-r[1], -r[2]),
        )
        store, count, saving = ranking[0]
        store = speak(store)
        text = f"Bij {store}: daar {'is' if count == 1 else 'zijn'} {count} {'item' if count == 1 else 'items'} van je lijst in de aanbieding"
        text += f" en bespaar je ongeveer {_euro(saving)}." if saving else "."
        if len(ranking) > 1:
            nxt, ncount, _ = ranking[1]
            text += f" Daarna {speak(nxt)}, met {ncount}."
        return _say(intent_obj, text)


class FavoritesIntent(_Base):
    intent_type = "BonusScannerFavorites"
    description = "Noemt welke favorieten nu in de aanbieding zijn, topdeals eerst."

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        entries = self._entries_or_error(intent_obj)
        if not any(e.runtime_data.favorites for e in entries):
            return _say(intent_obj, "Je hebt nog geen favorieten. Voeg ze toe in het BonusScanner-paneel.")
        ordered = _favorite_best(entries)
        if not ordered:
            return _say(intent_obj, "Er is nu niets van je favorieten in de aanbieding.")
        parts = [_favorite_part(name, hit) for name, hit in ordered[:MAX_SPOKEN]]
        count = len(ordered)
        more = f" En nog {count - MAX_SPOKEN} in BonusScanner." if count > MAX_SPOKEN else ""
        noun = "favoriet is" if count == 1 else "favorieten zijn"
        return _say(intent_obj, f"{count} {noun} in de aanbieding. {_enumerate(parts)}{more}")


class SavingsIntent(_Base):
    intent_type = "BonusScannerSavings"
    description = "Vertelt hoeveel je deze maand met aanbiedingen hebt bespaard."

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        from homeassistant.util import dt as dt_util

        from .savings import summary

        total = estimated = 0.0
        actions = 0
        for entry in self._entries_or_error(intent_obj):
            month = summary(entry.runtime_data.storage.savings, dt_util.now().date())["month"]
            total += month["total"]
            estimated += month["estimated"]
            actions += month["actions"]
        if not actions:
            return _say(intent_obj, "Je hebt deze maand nog niets met een aanbieding afgevinkt.")
        text = f"Deze maand heb je ongeveer {_euro(total)} bespaard met {actions} {'aanbieding' if actions == 1 else 'aanbiedingen'}."
        if estimated:
            text += f" Daarvan is {_euro(estimated)} geschat."
        return _say(intent_obj, text)


HANDLERS = (DealsIntent, SearchIntent, ListDealsIntent, CheapestIntent, FavoritesIntent, SavingsIntent)


@callback
def async_register_intents(hass: HomeAssistant) -> None:
    for handler in HANDLERS:
        intent.async_register(hass, handler())


def _target(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(*SENTENCES_TARGET))


def _write_sentences(target: Path, stores: list[str]) -> bool:
    text = SENTENCES_FILE.read_text(encoding="utf-8")
    values = "\n".join(f'      - "{s}"' for s in sorted(set(stores)) if '"' not in s)
    text = text.replace("      - __STORES__", values or '      - "Albert Heijn"')
    if target.exists() and target.read_text(encoding="utf-8") == text:
        return False
    if target.exists() and MARKER not in target.read_text(encoding="utf-8"):
        raise OSError(f"{target} bestaat al en is niet van BonusScanner")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return True


def _remove_sentences(target: Path) -> bool:
    if target.exists() and MARKER in target.read_text(encoding="utf-8"):
        target.unlink()
        return True
    return False


async def async_sync_sentences(hass: HomeAssistant, enabled: bool, stores: list[str]) -> bool:
    """Zet de Assist-zinnen in custom_sentences of haal ze weg. True als er iets veranderde."""
    target = _target(hass)
    if enabled:
        changed = await hass.async_add_executor_job(_write_sentences, target, stores)
    else:
        changed = await hass.async_add_executor_job(_remove_sentences, target)
    if changed and hass.services.has_service("conversation", "reload"):
        await hass.services.async_call("conversation", "reload", {}, blocking=True)
    return changed


async def async_sentences_installed(hass: HomeAssistant) -> bool:
    target = _target(hass)
    return await hass.async_add_executor_job(
        lambda: target.exists() and MARKER in target.read_text(encoding="utf-8")
    )
