"""Sensoren voor Bonusscanner."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DOMAIN,
    MAX_ATTRIBUTE_DEALS,
)
from .coordinator import BonusscannerConfigEntry, BonusscannerCoordinator
from .savings import summary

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
            BonusscannerListMatchesSensor(coordinator),
            BonusscannerFavoritesSensor(coordinator),
            BonusscannerSavingsSensor(coordinator),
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
            manufacturer="BonusScanner",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://github.com/Siebekoo/bonusscanner",
            sw_version=coordinator.version,
        )


class _HitsSensor(BonusscannerEntity, SensorEntity):
    """Basis: aantal treffers met een beperkte lijst als attribuut."""

    # Treffers niet in de database opslaan; alleen het aantal wordt bewaard.
    _unrecorded_attributes = frozenset({"deals", "per_store", "truncated"})

    def _hits(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    @property
    def native_value(self) -> int:
        return len(self._hits())

    def _base_attributes(self) -> dict[str, Any]:
        hits = self._hits()
        options = self.coordinator.config_entry.options
        return {
            "deals": hits[:MAX_ATTRIBUTE_DEALS],
            "truncated": len(hits) > MAX_ATTRIBUTE_DEALS,
            "per_store": dict(Counter(h["store"] for h in hits)),
            "stores": options.get(CONF_STORES, []),
            "week": options.get(CONF_WEEK),
        }


class BonusscannerMatchesSensor(_HitsSensor):
    """Aanbiedingen voor je vaste zoektermen."""

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "matches")

    def _hits(self) -> list[dict[str, Any]]:
        return self.coordinator.data.keyword_hits

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            **self._base_attributes(),
            "keywords": self.coordinator.config_entry.options.get(CONF_KEYWORDS, []),
        }


class BonusscannerListMatchesSensor(_HitsSensor):
    """Aanbiedingen voor items die al op je boodschappenlijst staan."""

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "list_matches")

    def _hits(self) -> list[dict[str, Any]]:
        return self.coordinator.data.list_hits

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            **self._base_attributes(),
            "todo_entities": self.coordinator.config_entry.options.get(
                CONF_TODO_ENTITIES, []
            ),
        }


class BonusscannerFavoritesSensor(_HitsSensor):
    """Favorieten die nu de drempel halen."""

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "favorites")

    def _hits(self) -> list[dict[str, Any]]:
        return [h for h in self.coordinator.data.favorite_hits if h.get("meets")]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        hits = self._hits()
        return {
            **self._base_attributes(),
            "favorites": [f["name"] for f in self.coordinator.favorites],
            "top_deals": sum(1 for h in hits if h.get("top")),
        }


class BonusscannerSavingsSensor(BonusscannerEntity, SensorEntity):
    """Bespaard deze maand, met geschatte bedragen apart."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "EUR"
    _attr_suggested_display_precision = 2
    _unrecorded_attributes = frozenset({"months", "recent"})

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "savings_month")

    def _summary(self) -> dict[str, Any]:
        return summary(self.coordinator.storage.savings, dt_util.now().date())

    @property
    def native_value(self) -> float:
        return self._summary()["month"]["total"]

    @property
    def last_reset(self) -> datetime:
        return dt_util.start_of_local_day().replace(day=1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self._summary()
        month = data["month"]
        return {
            "exact": month["exact"],
            "estimated": month["estimated"],
            "actions": month["actions"],
            "without_price": month["unpriced"],
            "year_total": data["year_total"],
            "months": data["months"],
        }


class BonusscannerUpdatedSensor(BonusscannerEntity, SensorEntity):
    """Wanneer de bron voor het laatst is bijgewerkt."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BonusscannerCoordinator) -> None:
        super().__init__(coordinator, "source_updated")

    @property
    def native_value(self) -> datetime | None:
        generated = self.coordinator.data.source.generated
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
        source = self.coordinator.data.source
        return {
            "total_deals": source.total_deals,
            "stores": source.available_stores,
            "failed_stores": source.failed_stores,
        }
