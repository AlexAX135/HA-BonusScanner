"""Bonusscanner: supermarktaanbiedingen in Home Assistant."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import BonusscannerConfigEntry, BonusscannerCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: BonusscannerConfigEntry) -> bool:
    """Zet een Bonusscanner-entry op."""
    coordinator = BonusscannerCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BonusscannerConfigEntry) -> bool:
    """Verwijder een Bonusscanner-entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
