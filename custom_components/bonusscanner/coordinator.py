"""DataUpdateCoordinator die deals.json ophaalt en filtert."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from datetime import timedelta
from dataclasses import dataclass, field
import json
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DOMAIN,
    REQUEST_TIMEOUT,
    WEEK_BOTH,
    WEEK_THIS,
)
from .favorites import (
    CONF_FAVORITES,
    history_key,
    match_favorites,
    meets_threshold,
    record_history,
    top_reason,
)
from .matching import (
    Source,
    item_qty,
    item_to_term,
    keyword_terms,
    list_terms,
    match_deals,
    normalize,
    parse_source,
    term_matches,
    words,
)
from .savings import (
    PRICE_HISTORY,
    PRICE_NORMAL,
    PRICE_REMEMBERED,
    compute_saving,
    make_record,
    prune,
)
from .storage import BonusscannerStorage

_LOGGER = logging.getLogger(__name__)

EVENT_FAVORITE_DEAL = f"{DOMAIN}_favorite_deal"
# Zo lang na het afvinken telt opnieuw aanvinken als "ongedaan maken".
UNDO_DAYS = 14

type BonusscannerConfigEntry = ConfigEntry[BonusscannerCoordinator]


class BonusscannerError(Exception):
    """De bron kon niet worden opgehaald of gelezen."""


@dataclass
class BonusscannerData:
    """Wat de coordinator aan de entiteiten en het paneel geeft."""

    source: Source
    keyword_hits: list[dict[str, Any]] = field(default_factory=list)
    list_hits: list[dict[str, Any]] = field(default_factory=list)
    favorite_hits: list[dict[str, Any]] = field(default_factory=list)
    # Treffers die alleen door de week- of winkelfilter wegvallen.
    hidden_keyword_hits: int = 0
    hidden_list_hits: int = 0


async def async_fetch_payload(hass: HomeAssistant, url: str) -> dict[str, Any]:
    """Haal deals.json op en parse het buiten de event loop."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT):
            response = await session.get(url)
            response.raise_for_status()
            text = await response.text()
    except (aiohttp.ClientError, TimeoutError) as err:
        raise BonusscannerError(f"Ophalen van {url} mislukt: {err}") from err

    try:
        payload = await hass.async_add_executor_job(json.loads, text)
    except ValueError as err:
        raise BonusscannerError(f"Geen geldige JSON op {url}") from err

    if not isinstance(payload, dict) or not isinstance(payload.get("deals"), list):
        raise BonusscannerError(f"Onverwacht formaat op {url}: geen 'deals'-lijst")
    return payload


class BonusscannerCoordinator(DataUpdateCoordinator[BonusscannerData]):
    """Haalt periodiek de bron op en zoekt treffers.

    De bron wordt elke 6 uur opgehaald. Verandert een gekozen boodschappenlijst,
    dan wordt alleen opnieuw gezocht in de al opgehaalde (afgeslankte) bron.
    """

    config_entry: BonusscannerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: BonusscannerConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )
        self._source: Source | None = None
        self.version: str | None = None
        self.notifier: Any = None
        self.storage = BonusscannerStorage(hass, entry.entry_id)
        # (lijst, uid) -> item met actie, om afvinken als besparing te tellen.
        self._open_deals: dict[tuple[str, str], dict[str, Any]] = {}
        self._unsub_lists: Callable[[], None] | None = None
        self._rematch_debouncer = Debouncer(
            hass,
            _LOGGER,
            cooldown=2,
            immediate=False,
            function=self._async_rematch,
            background=True,
        )

    @property
    def source(self) -> Source | None:
        """De opgehaalde (afgeslankte) bron met alle aanbiedingen."""
        return self._source

    @property
    def favorites(self) -> list[dict[str, Any]]:
        return list(self.config_entry.options.get(CONF_FAVORITES, []))

    @property
    def todo_entities(self) -> list[str]:
        return list(self.config_entry.options.get(CONF_TODO_ENTITIES, []))

    @callback
    def async_start_list_tracking(self) -> None:
        """Zoek opnieuw zodra een gekozen boodschappenlijst verandert."""
        if self._unsub_lists is not None:
            self._unsub_lists()
            self._unsub_lists = None
        if not self.todo_entities:
            return

        @callback
        def _on_change(event: Event[EventStateChangedData]) -> None:
            self._rematch_debouncer.async_schedule_call()

        self._unsub_lists = async_track_state_change_event(
            self.hass, self.todo_entities, _on_change
        )

    @callback
    def async_stop(self) -> None:
        """Ruim listeners op bij het unloaden."""
        if self._unsub_lists is not None:
            self._unsub_lists()
            self._unsub_lists = None
        self._rematch_debouncer.async_shutdown()

    async def async_apply_options(self, refetch: bool = False) -> None:
        """Pas gewijzigde instellingen toe zonder de entry te herladen."""
        self.async_start_list_tracking()
        if self.notifier is not None:
            self.notifier.async_setup_triggers()
        if refetch or self._source is None:
            await self.async_refresh()
        else:
            await self._async_rematch()

    async def _async_list_items(
        self, entities: Iterable[str] | None = None, status: str = "needs_action"
    ) -> dict[str, list[dict[str, str]]]:
        """Items (uid en tekst) per to-do-lijst, standaard de openstaande."""
        result: dict[str, list[dict[str, str]]] = {}
        for entity_id in self.todo_entities if entities is None else entities:
            if self.hass.states.get(entity_id) is None:
                continue
            try:
                response = await self.hass.services.async_call(
                    "todo",
                    "get_items",
                    {"entity_id": entity_id, "status": [status]},
                    blocking=True,
                    return_response=True,
                )
            except HomeAssistantError as err:
                _LOGGER.debug("Kan items van %s niet lezen: %s", entity_id, err)
                continue
            items = (response or {}).get(entity_id, {}).get("items", [])
            result[entity_id] = [
                {"uid": str(i.get("uid", "")), "summary": i.get("summary", "")} for i in items
            ]
        return result

    async def async_list_items(self) -> dict[str, list[dict[str, str]]]:
        """Openstaande items op de gekoppelde lijsten."""
        return await self._async_list_items()

    async def async_complete_item(self, todo_entity: str, uid: str) -> bool:
        """Vink een item op een to-do-lijst af (bijv. omdat het op de bon staat)."""
        if self.hass.states.get(todo_entity) is None:
            return False
        try:
            await self.hass.services.async_call(
                "todo",
                "update_item",
                {"entity_id": todo_entity, "item": uid, "status": "completed"},
                blocking=True,
            )
        except (HomeAssistantError, vol.Invalid) as err:
            _LOGGER.debug("Kan %s op %s niet afvinken: %s", uid, todo_entity, err)
            return False
        return True

    async def _async_build(self, source: Source) -> BonusscannerData:
        options = self.config_entry.options
        stores = options.get(CONF_STORES, [])
        week = options.get(CONF_WEEK, WEEK_THIS)
        favorites = self.favorites
        items = await self._async_list_items()
        summaries = {e: [i["summary"] for i in its] for e, its in items.items()}
        feedback = {term: dict(choices) for term, choices in self.storage.feedback.items()}

        def _match() -> BonusscannerData:
            kw_terms = keyword_terms(options.get(CONF_KEYWORDS, []))
            li_terms = list_terms(summaries)
            keyword_hits = match_deals(source, kw_terms, stores, week, feedback)
            list_hits = match_deals(source, li_terms, stores, week, feedback)
            return BonusscannerData(
                source=source,
                keyword_hits=keyword_hits,
                list_hits=list_hits,
                favorite_hits=match_favorites(source, favorites, stores, feedback),
                hidden_keyword_hits=len(match_deals(source, kw_terms, [], WEEK_BOTH, feedback))
                - len(keyword_hits),
                hidden_list_hits=len(match_deals(source, li_terms, [], WEEK_BOTH, feedback))
                - len(list_hits),
            )

        data = await self.hass.async_add_executor_job(_match)
        today = dt_util.now().date()
        self._apply_favorites(data, favorites, today)
        await self._async_track_savings(items, data, today)
        return data

    # ---------- favorieten ----------

    @callback
    def _apply_favorites(
        self, data: BonusscannerData, favorites: list[dict[str, Any]], today: Any
    ) -> None:
        """Topdeals en drempels bepalen, historie bijwerken, events sturen."""
        by_id = {f["id"]: f for f in favorites}
        per_fav: dict[str, list[dict[str, Any]]] = {}
        for hit in data.favorite_hits:
            fav = by_id.get(hit.get("favorite_id") or "")
            if fav is None:
                continue
            entries = self.storage.history.get(fav["id"], [])
            reason = top_reason(hit, entries, today)
            hit["top"] = reason is not None
            hit["top_reason"] = reason
            hit["meets"] = meets_threshold(hit, fav)
            hit["notify"] = bool(fav.get("notify", True))
            per_fav.setdefault(fav["id"], []).append(hit)
        data.favorite_hits.sort(
            key=lambda h: (not h.get("meets"), not h.get("top"), -float(h.get("effective_pct") or h.get("discount_pct") or 0))
        )

        changed = False
        for fav_id, hits in per_fav.items():
            if record_history(self.storage.history.setdefault(fav_id, []), hits, today):
                changed = True
        # Historie van verwijderde favorieten opruimen.
        for fav_id in [f for f in self.storage.history if f not in by_id]:
            del self.storage.history[fav_id]
            changed = True

        alarm = {history_key(h): h for h in data.favorite_hits if h.get("meets")}
        seen = self.storage.favorite_seen
        if seen is None:
            # Eerste keer: wat er nu al is niet als nieuw melden.
            self.storage.favorite_seen = sorted(alarm)
            changed = True
        else:
            for key, hit in alarm.items():
                if key not in seen:
                    self.hass.bus.async_fire(
                        EVENT_FAVORITE_DEAL,
                        {
                            "entry_id": self.config_entry.entry_id,
                            "favorite": hit.get("favorite"),
                            "favorite_id": hit.get("favorite_id"),
                            "store": hit.get("store"),
                            "title": hit.get("title"),
                            "deal_text": hit.get("deal_text"),
                            "discount": hit.get("effective_pct") or hit.get("discount_pct"),
                            "price": hit.get("price_now"),
                            "top": hit.get("top"),
                            "valid_from": hit.get("valid_from"),
                            "valid_until": hit.get("valid_until"),
                            "url": hit.get("url"),
                        },
                    )
            if set(seen) != set(alarm):
                self.storage.favorite_seen = sorted(alarm)
                changed = True
        if changed:
            self.storage.async_schedule_save()

    # ---------- bespaarteller ----------

    def _fallback_price(self, term: str) -> tuple[str, float] | None:
        """Normale prijs per stuk als je niets invult: favoriet, eerder ingevuld, historie."""
        term_words = words(term)
        favs = [f for f in self.favorites if term_matches(words(f["name"]), term_words)]
        for fav in favs:
            if fav.get("normal_price"):
                return (PRICE_NORMAL, float(fav["normal_price"]))
        if self.storage.prices.get(term):
            return (PRICE_REMEMBERED, float(self.storage.prices[term]))
        for fav in favs:
            if (self.storage.paid.get(fav["id"]) or {}).get("price"):
                return (PRICE_REMEMBERED, float(self.storage.paid[fav["id"]]["price"]))
        for fav in favs:
            for entry in reversed(self.storage.history.get(fav["id"], [])):
                if entry.get("w"):
                    return (PRICE_HISTORY, float(entry["w"]))
        return None

    def _find_saving(self, todo_entity: str, uid: str) -> dict[str, Any] | None:
        return next(
            (
                r
                for r in reversed(self.storage.savings)
                if r.get("uid") == uid and r.get("todo_entity") == todo_entity
            ),
            None,
        )

    @callback
    def record_saving(
        self,
        todo_entity: str,
        uid: str,
        price: float | None = None,
        info: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Tel een afgevinkt item met actie, of vul later de prijs in."""
        today = dt_util.now().date()
        record = self._find_saving(todo_entity, uid)
        if record is not None:
            if price is None:
                return record
            term = record.get("term") or normalize(record.get("item"))
            record.update(compute_saving(record.get("hit") or {}, int(record.get("qty") or 1), price))
            self.storage.prices[term] = round(float(price), 2)
        else:
            info = info or self._open_deals.get((todo_entity, uid))
            if info is None:
                return None
            hit, summary = info["hit"], info["summary"]
            term = item_to_term(summary)
            saving = compute_saving(hit, item_qty(summary), price, self._fallback_price(term))
            record = make_record(hit, summary, todo_entity, uid, saving, today)
            self.storage.savings.append(record)
            if price is not None:
                self.storage.prices[term] = round(float(price), 2)
        prune(self.storage.savings, today)
        self.storage.async_schedule_save()
        return record

    @callback
    def remove_saving(self, todo_entity: str, uid: str) -> bool:
        before = len(self.storage.savings)
        self.storage.savings[:] = [
            r for r in self.storage.savings if not (r.get("uid") == uid and r.get("todo_entity") == todo_entity)
        ]
        if len(self.storage.savings) != before:
            self.storage.async_schedule_save()
            return True
        return False

    async def _async_track_savings(
        self, items: dict[str, list[dict[str, str]]], data: BonusscannerData, today: Any
    ) -> None:
        """Afgevinkte items met een geldige actie tellen als besparing."""
        today_iso = today.isoformat()
        best: dict[str, dict[str, Any]] = {}
        for hit in data.list_hits:
            if str(hit.get("valid_from") or "")[:10] > today_iso:
                continue  # nog niet geldig
            best.setdefault(item_to_term(hit.get("item") or ""), hit)

        new_open: dict[tuple[str, str], dict[str, Any]] = {}
        open_keys: set[tuple[str, str]] = set()
        for entity, its in items.items():
            for item in its:
                key = (entity, item["uid"])
                open_keys.add(key)
                hit = best.get(item_to_term(item["summary"]))
                if hit is not None:
                    new_open[key] = {"summary": item["summary"], "hit": hit}

        # Weer opengezet kort na het afvinken: besparing terugdraaien.
        cutoff = (today - timedelta(days=UNDO_DAYS)).isoformat()
        for record in list(self.storage.savings):
            key = (record.get("todo_entity"), record.get("uid"))
            if key in open_keys and record.get("date", "") >= cutoff:
                self.remove_saving(*key)  # type: ignore[arg-type]

        gone = [k for k in self._open_deals if k not in open_keys and k[0] in items]
        if gone:
            completed = await self._async_list_items({e for e, _ in gone}, "completed")
            for key in gone:
                uids = {i["uid"] for i in completed.get(key[0], [])}
                if key[1] in uids:
                    self.record_saving(key[0], key[1], info=self._open_deals[key])
        self._open_deals = new_open

    async def _async_rematch(self) -> None:
        if self._source is None:
            return
        self.async_set_updated_data(await self._async_build(self._source))

    async def async_rematch_now(self) -> None:
        """Zoek direct opnieuw in de al opgehaalde bron (na gewijzigde zoektermen)."""
        await self._async_rematch()

    async def _async_update_data(self) -> BonusscannerData:
        url = self.config_entry.data.get(CONF_URL, DEFAULT_URL)
        try:
            payload = await async_fetch_payload(self.hass, url)
        except BonusscannerError as err:
            raise UpdateFailed(str(err)) from err

        # Afslanken in de executor; daarna is de grote payload weg.
        self._source = await self.hass.async_add_executor_job(
            parse_source, payload, dt_util.now().date()
        )
        return await self._async_build(self._source)
