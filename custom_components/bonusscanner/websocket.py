"""Websocket-commando's voor het paneel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration

from .const import CONF_KEYWORDS, CONF_STORES, CONF_TODO_ENTITIES, CONF_WEEK, DOMAIN
from .coordinator import BonusscannerConfigEntry
from .matching import clean_keywords


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_deals)
    websocket_api.async_register_command(hass, ws_refresh)
    websocket_api.async_register_command(hass, ws_set_keywords)


def _loaded_entries(hass: HomeAssistant) -> list[BonusscannerConfigEntry]:
    return [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]


def _entry_payload(entry: BonusscannerConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    data = coordinator.data
    options = entry.options
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "keywords": options.get(CONF_KEYWORDS, []),
        "todo_entities": options.get(CONF_TODO_ENTITIES, []),
        "stores": options.get(CONF_STORES, []),
        "week": options.get(CONF_WEEK),
        "generated": data.source.generated if data else None,
        "available_stores": data.source.available_stores if data else [],
        "failed_stores": data.source.failed_stores if data else [],
        "keyword_hits": data.keyword_hits if data else [],
        "list_hits": data.list_hits if data else [],
        "last_update_success": coordinator.last_update_success,
    }


async def _result(hass: HomeAssistant) -> dict[str, Any]:
    integration = await async_get_integration(hass, DOMAIN)
    return {
        "version": str(integration.version),
        "entries": [_entry_payload(e) for e in _loaded_entries(hass)],
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/deals"})
@websocket_api.async_response
async def ws_deals(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Alle treffers van alle BonusScanner-entries."""
    connection.send_result(msg["id"], await _result(hass))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/refresh"})
@websocket_api.async_response
async def ws_refresh(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Haal de bron opnieuw op en geef de nieuwe treffers terug."""
    for entry in _loaded_entries(hass):
        await entry.runtime_data.async_refresh()
    connection.send_result(msg["id"], await _result(hass))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_keywords",
        vol.Required("entry_id"): str,
        vol.Required("keywords"): [str],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_keywords(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Vaste zoektermen wijzigen vanuit het paneel."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_found", "Integratie niet gevonden of niet geladen")
        return
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_KEYWORDS: clean_keywords(msg["keywords"])}
    )
    await entry.runtime_data.async_rematch_now()
    connection.send_result(msg["id"], await _result(hass))
