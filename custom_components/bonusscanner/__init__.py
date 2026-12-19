"""Bonusscanner: supermarktaanbiedingen in Home Assistant."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .coordinator import BonusscannerConfigEntry, BonusscannerCoordinator
from .icons import async_setup_icons
from .intents import CONF_ASSIST, async_register_intents, async_sync_sentences
from .notifications import BonusscannerNotifier
from .panel import async_register_panel, async_unregister_panel
from .receipt_scanner import ReceiptUploadView
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registreer de websocket-commando's voor het paneel."""
    async_register_websocket(hass)
    async_register_intents(hass)
    if hass.http is not None:
        hass.http.register_view(ReceiptUploadView())
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BonusscannerConfigEntry) -> bool:
    """Zet een Bonusscanner-entry op."""
    coordinator = BonusscannerCoordinator(hass, entry)
    coordinator.version = str((await async_get_integration(hass, DOMAIN)).version)
    await coordinator.storage.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.async_start_list_tracking()
    entry.async_on_unload(coordinator.async_stop)
    coordinator.notifier = BonusscannerNotifier(hass, entry, coordinator)
    await coordinator.notifier.async_start()
    entry.async_on_unload(coordinator.notifier.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    try:
        await async_register_panel(hass)
    except Exception:  # noqa: BLE001 - paneel mag de sensoren niet blokkeren
        _LOGGER.exception("Kon het BonusScanner-paneel niet in de zijbalk zetten")
    await async_setup_icons(hass, coordinator.data.source.available_stores)
    if (entry.options.get(CONF_ASSIST) or {}).get("enabled"):
        try:
            await async_sync_sentences(hass, True, coordinator.data.source.available_stores)
        except OSError as err:
            _LOGGER.warning("Assist-zinnen niet bijgewerkt: %s", err)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BonusscannerConfigEntry) -> bool:
    """Verwijder een Bonusscanner-entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.storage.async_save_now()
    if unloaded and not any(
        e.state is ConfigEntryState.LOADED
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.entry_id != entry.entry_id
    ):
        async_unregister_panel(hass)
    return unloaded
