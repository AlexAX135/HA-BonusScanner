"""DataUpdateCoordinator die deals.json ophaalt en filtert."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
import json
import logging
from typing import Any

import aiohttp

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
from .matching import Source, keyword_terms, list_terms, match_deals, parse_source

_LOGGER = logging.getLogger(__name__)

type BonusscannerConfigEntry = ConfigEntry[BonusscannerCoordinator]


class BonusscannerError(Exception):
    """De bron kon niet worden opgehaald of gelezen."""


@dataclass
class BonusscannerData:
    """Wat de coordinator aan de entiteiten en het paneel geeft."""

    source: Source
    keyword_hits: list[dict[str, Any]] = field(default_factory=list)
    list_hits: list[dict[str, Any]] = field(default_factory=list)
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

    async def _async_list_items(self) -> dict[str, list[str]]:
        """Openstaande items per gekozen to-do-lijst."""
        result: dict[str, list[str]] = {}
        for entity_id in self.todo_entities:
            if self.hass.states.get(entity_id) is None:
                continue
            try:
                response = await self.hass.services.async_call(
                    "todo",
                    "get_items",
                    {"entity_id": entity_id, "status": ["needs_action"]},
                    blocking=True,
                    return_response=True,
                )
            except HomeAssistantError as err:
                _LOGGER.debug("Kan items van %s niet lezen: %s", entity_id, err)
                continue
            items = (response or {}).get(entity_id, {}).get("items", [])
            result[entity_id] = [i.get("summary", "") for i in items]
        return result

    async def _async_build(self, source: Source) -> BonusscannerData:
        options = self.config_entry.options
        stores = options.get(CONF_STORES, [])
        week = options.get(CONF_WEEK, WEEK_THIS)
        items = await self._async_list_items()

        def _match() -> BonusscannerData:
            kw_terms = keyword_terms(options.get(CONF_KEYWORDS, []))
            li_terms = list_terms(items)
            keyword_hits = match_deals(source, kw_terms, stores, week)
            list_hits = match_deals(source, li_terms, stores, week)
            return BonusscannerData(
                source=source,
                keyword_hits=keyword_hits,
                list_hits=list_hits,
                hidden_keyword_hits=len(match_deals(source, kw_terms, [], WEEK_BOTH))
                - len(keyword_hits),
                hidden_list_hits=len(match_deals(source, li_terms, [], WEEK_BOTH))
                - len(list_hits),
            )

        return await self.hass.async_add_executor_job(_match)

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
