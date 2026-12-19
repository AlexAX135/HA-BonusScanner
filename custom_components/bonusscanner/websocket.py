"""Websocket-commando's voor het paneel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DEFAULT_URL,
    DOMAIN,
    WEEK_OPTIONS,
)
from .coordinator import BonusscannerConfigEntry, BonusscannerError, async_fetch_payload
from .icons import async_icon_urls, async_retry_missing_icons
from .favorites import CONF_FAVORITES, clean_favorites, history_stats
from .matching import clean_keywords
from .savings import summary as savings_summary
from .intents import CONF_ASSIST, async_sentences_installed, async_sync_sentences
from .notifications import CONF_NOTIFY, NOTIFY_SCHEMA, notify_settings


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_deals)
    websocket_api.async_register_command(hass, ws_refresh)
    websocket_api.async_register_command(hass, ws_set_keywords)
    websocket_api.async_register_command(hass, ws_set_options)
    websocket_api.async_register_command(hass, ws_test_notify)
    websocket_api.async_register_command(hass, ws_set_favorites)
    websocket_api.async_register_command(hass, ws_feedback)
    websocket_api.async_register_command(hass, ws_saving)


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
    today = dt_util.now().date()
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "url": entry.data.get(CONF_URL, DEFAULT_URL),
        "keywords": options.get(CONF_KEYWORDS, []),
        "todo_entities": options.get(CONF_TODO_ENTITIES, []),
        "stores": options.get(CONF_STORES, []),
        "week": options.get(CONF_WEEK),
        "generated": data.source.generated if data else None,
        "available_stores": data.source.available_stores if data else [],
        "failed_stores": data.source.failed_stores if data else [],
        "keyword_hits": data.keyword_hits if data else [],
        "list_hits": data.list_hits if data else [],
        "hidden_keyword_hits": data.hidden_keyword_hits if data else 0,
        "hidden_list_hits": data.hidden_list_hits if data else 0,
        "last_update_success": coordinator.last_update_success,
        "notify": notify_settings(options),
        "notify_last_sent": coordinator.notifier.last_sent if coordinator.notifier else None,
        "assist": {"enabled": False, **(options.get(CONF_ASSIST) or {})},
        "favorites": options.get(CONF_FAVORITES, []),
        "favorite_hits": data.favorite_hits if data else [],
        "favorite_stats": {
            fav_id: history_stats(entries, today)
            for fav_id, entries in coordinator.storage.history.items()
        },
        "feedback": coordinator.storage.feedback_list(),
        "savings": savings_summary(coordinator.storage.savings, today),
        "prices": coordinator.storage.prices,
    }


async def _result(hass: HomeAssistant) -> dict[str, Any]:
    integration = await async_get_integration(hass, DOMAIN)
    return {
        "version": str(integration.version),
        "assist_installed": await async_sentences_installed(hass),
        "icons": async_icon_urls(hass),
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
    await async_retry_missing_icons(hass)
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


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_options",
        vol.Required("entry_id"): str,
        vol.Optional(CONF_KEYWORDS): [str],
        vol.Optional(CONF_TODO_ENTITIES): [str],
        vol.Optional(CONF_STORES): [str],
        vol.Optional(CONF_WEEK): vol.In(WEEK_OPTIONS),
        vol.Optional(CONF_URL): vol.Url(),
        vol.Optional(CONF_NOTIFY): NOTIFY_SCHEMA,
        vol.Optional(CONF_ASSIST): vol.Schema({vol.Required("enabled"): bool}),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_options(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Alle instellingen wijzigen vanuit het paneel."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_found", "Integratie niet gevonden of niet geladen")
        return

    options = dict(entry.options)
    if CONF_KEYWORDS in msg:
        options[CONF_KEYWORDS] = clean_keywords(msg[CONF_KEYWORDS])
    for key in (CONF_TODO_ENTITIES, CONF_STORES):
        if key in msg:
            options[key] = list(dict.fromkeys(msg[key]))
    if CONF_WEEK in msg:
        options[CONF_WEEK] = msg[CONF_WEEK]
    if CONF_NOTIFY in msg:
        options[CONF_NOTIFY] = {**notify_settings(options), **msg[CONF_NOTIFY]}
    if CONF_ASSIST in msg:
        coordinator = entry.runtime_data
        stores = coordinator.data.source.available_stores if coordinator.data else []
        try:
            await async_sync_sentences(hass, msg[CONF_ASSIST]["enabled"], stores)
        except OSError as err:
            connection.send_error(msg["id"], "assist_failed", str(err))
            return
        options[CONF_ASSIST] = dict(msg[CONF_ASSIST])

    data = dict(entry.data)
    url_changed = CONF_URL in msg and msg[CONF_URL] != data.get(CONF_URL, DEFAULT_URL)
    if url_changed:
        try:
            await async_fetch_payload(hass, msg[CONF_URL])
        except BonusscannerError as err:
            connection.send_error(msg["id"], "cannot_connect", str(err))
            return
        data[CONF_URL] = msg[CONF_URL]

    hass.config_entries.async_update_entry(entry, data=data, options=options)
    await entry.runtime_data.async_apply_options(refetch=url_changed)
    connection.send_result(msg["id"], await _result(hass))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/test_notify", vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_test_notify(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stuur nu een testmelding met de huidige aanbiedingen."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_found", "Integratie niet gevonden of niet geladen")
        return
    try:
        sent = await entry.runtime_data.notifier.async_send(test=True)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "notify_failed", str(err))
        return
    connection.send_result(msg["id"], {"sent": sent})


def _get_entry(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> BonusscannerConfigEntry | None:
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "not_found", "Integratie niet gevonden of niet geladen")
        return None
    return entry


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_favorites",
        vol.Required("entry_id"): str,
        vol.Required("favorites"): [dict],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_favorites(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Favorieten opslaan (de hele lijst)."""
    if (entry := _get_entry(hass, connection, msg)) is None:
        return
    try:
        favorites = clean_favorites(msg["favorites"])
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_FAVORITES: favorites})
    await entry.runtime_data.async_rematch_now()
    connection.send_result(msg["id"], await _result(hass))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/feedback",
        vol.Required("entry_id"): str,
        vol.Required("term"): str,
        vol.Required("deal_key"): str,
        # True = klopt, False = hoort er niet bij, None = keuze vergeten
        vol.Required("value"): vol.Any(None, bool),
        vol.Optional("title"): str,
    }
)
@websocket_api.async_response
async def ws_feedback(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Onthoud of een algemene actie bij een product hoort."""
    if (entry := _get_entry(hass, connection, msg)) is None:
        return
    entry.runtime_data.storage.set_feedback(msg["term"], msg["deal_key"], msg["value"], msg.get("title"))
    await entry.runtime_data.async_rematch_now()
    connection.send_result(msg["id"], await _result(hass))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/saving",
        vol.Optional("entry_id"): str,
        vol.Required("todo_entity"): str,
        vol.Required("uid"): str,
        vol.Optional("price"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0.01, max=1000))),
        vol.Optional("remove", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_saving(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Prijs invullen bij een afgevinkt item, of een besparing weghalen."""
    entries = _loaded_entries(hass)
    if "entry_id" in msg:
        entries = [e for e in entries if e.entry_id == msg["entry_id"]]
    entries.sort(key=lambda e: msg["todo_entity"] not in e.runtime_data.todo_entities)
    if not entries:
        connection.send_error(msg["id"], "not_found", "Integratie niet gevonden of niet geladen")
        return
    coordinator = entries[0].runtime_data
    if msg["remove"]:
        result: Any = coordinator.remove_saving(msg["todo_entity"], msg["uid"])
    else:
        result = coordinator.record_saving(msg["todo_entity"], msg["uid"], msg.get("price"))
    coordinator.async_update_listeners()
    connection.send_result(msg["id"], {"record": result, "savings": savings_summary(coordinator.storage.savings, dt_util.now().date())})
