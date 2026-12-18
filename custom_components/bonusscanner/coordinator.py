"""DataUpdateCoordinator die deals.json ophaalt en filtert."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_WEEK,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DOMAIN,
    REQUEST_TIMEOUT,
    WEEK_THIS,
)
from .matching import FilterResult, filter_deals

_LOGGER = logging.getLogger(__name__)

type BonusscannerConfigEntry = ConfigEntry[BonusscannerCoordinator]


class BonusscannerError(Exception):
    """De bron kon niet worden opgehaald of gelezen."""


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


class BonusscannerCoordinator(DataUpdateCoordinator[FilterResult]):
    """Haalt periodiek de bron op en bewaart alleen de treffers."""

    config_entry: BonusscannerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: BonusscannerConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )

    async def _async_update_data(self) -> FilterResult:
        entry = self.config_entry
        url = entry.data.get(CONF_URL, DEFAULT_URL)
        try:
            payload = await async_fetch_payload(self.hass, url)
        except BonusscannerError as err:
            raise UpdateFailed(str(err)) from err

        # Filteren gebeurt ook in de executor; daarna wordt de grote payload
        # weggegooid en houden we alleen de treffers vast.
        return await self.hass.async_add_executor_job(
            filter_deals,
            payload,
            entry.options.get(CONF_KEYWORDS, []),
            entry.options.get(CONF_STORES, []),
            entry.options.get(CONF_WEEK, WEEK_THIS),
            dt_util.now().date(),
        )
