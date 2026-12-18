"""Tests voor de config flow en het opzetten van de integratie."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.const import CONF_NAME, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bonusscanner.const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_WEEK,
    DEFAULT_URL,
    DOMAIN,
)

FROZEN = "2026-12-18 12:00:00+01:00"


async def test_full_flow(hass: HomeAssistant, aioclient_mock, payload_text) -> None:
    aioclient_mock.get(DEFAULT_URL, text=payload_text)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Boodschappen", CONF_URL: DEFAULT_URL}
    )
    assert result["step_id"] == "filters"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_KEYWORDS: [" "], CONF_STORES: [], CONF_WEEK: "deze"},
    )
    assert result["errors"] == {CONF_KEYWORDS: "no_keywords"}

    with patch("custom_components.bonusscanner.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_KEYWORDS: ["Koffie", "koffie"], CONF_STORES: ["PLUS"], CONF_WEEK: "beide"},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Boodschappen"
    assert result["data"] == {CONF_URL: DEFAULT_URL}
    assert result["options"] == {
        CONF_KEYWORDS: ["koffie"],
        CONF_STORES: ["PLUS"],
        CONF_WEEK: "beide",
    }


async def test_cannot_connect(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(DEFAULT_URL, status=404)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "x", CONF_URL: DEFAULT_URL}
    )
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.freeze_time(FROZEN)
async def test_setup_sensors_and_options(
    hass: HomeAssistant, aioclient_mock, payload_text
) -> None:
    aioclient_mock.get(DEFAULT_URL, text=payload_text)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Aanbiedingen",
        data={CONF_URL: DEFAULT_URL},
        options={CONF_KEYWORDS: ["koffie"], CONF_STORES: [], CONF_WEEK: "deze"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.aanbiedingen_matches")
    assert state is not None, hass.states.async_entity_ids()
    assert state.state == "2"
    assert state.attributes["unit_of_measurement"] == "offers"
    assert len(state.attributes["deals"]) == 2
    assert state.attributes["per_store"] == {"Albert Heijn": 1, "PLUS": 1}

    updated = hass.states.get("sensor.aanbiedingen_source_updated")
    assert updated.state == "2026-12-18T14:08:00+00:00"

    # Opties aanpassen herlaadt de entry met nieuwe filters.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_KEYWORDS: ["pepsi"], CONF_STORES: [], CONF_WEEK: "beide"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.aanbiedingen_matches").state == "2"
    deals = hass.states.get("sensor.aanbiedingen_matches").attributes["deals"]
    assert {d["title"] for d in deals} == {"Pepsi Max 1,5 liter", "Pepsi Regular"}

    assert await hass.config_entries.async_unload(entry.entry_id)
