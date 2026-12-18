"""Sensoren voor Bonusscanner."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_KEYWORDS, CONF_STORES, CONF_WEEK, DOMAIN, MAX_ATTRIBUTE_DEALS
from .coordinator import BonusscannerConfigEntry, BonusscannerCoordinator

PARALLEL_UPDATES = 0

# De bron publiceert tijden zonder tijdzone; het project draait in Nederland.
SOURCE_TZ = ZoneInfo("Europe/Amsterdam")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BonusscannerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Voeg de sensoren toe."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            BonusscannerMatchesSensor(coordinator),
            BonusscannerUpdatedSensor(coordinator),
        ]
    )


class BonusscannerEntity(CoordinatorEntity[BonusscannerCoordinator]):
    """Basis voor Bonusscanner-entiteiten."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BonusscannerCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Bonusscanner",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://github.com/Siebekoo/bonusscanner",
        )


class BonusscannerMatchesSensor(BonusscannerEntity, SensorEntity):
    """Aantal aanbiedingen dat op je zoekwoorden matcht."""

    # Treffers niet in de database opslaan; alleen het aantal wordt bewaard.
    _unrecorded_attributes = frozenset({"deals", "per_store"})

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "matches")

    @property
    def native_value(self) -> int:
        return len(self.coordinator.data.hits)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        options = self.coordinator.config_entry.options
        return {
            "deals": data.hits[:MAX_ATTRIBUTE_DEALS],
            "truncated": len(data.hits) > MAX_ATTRIBUTE_DEALS,
            "per_store": dict(Counter(h["store"] for h in data.hits)),
            "keywords": options.get(CONF_KEYWORDS, []),
            "stores": options.get(CONF_STORES, []),
            "week": options.get(CONF_WEEK),
            "failed_stores": data.failed_stores,
        }


class BonusscannerUpdatedSensor(BonusscannerEntity, SensorEntity):
    """Wanneer de bron voor het laatst is bijgewerkt."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "source_updated")

    @property
    def native_value(self) -> datetime | None:
        generated = self.coordinator.data.generated
        if not generated:
            return None
        try:
            value = datetime.fromisoformat(generated)
        except ValueError:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=SOURCE_TZ)
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        return {"total_deals": data.total_deals, "stores": data.available_stores}
