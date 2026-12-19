"""Tests voor de config flow, sensoren, paneel en websocket."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.helpers import device_registry as dr
from homeassistant import config_entries
from homeassistant.components import frontend
from homeassistant.const import CONF_NAME, CONF_URL
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.bonusscanner.const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DEFAULT_URL,
    DOMAIN,
    PANEL_URL_PATH,
)

FROZEN = "2026-12-18 12:00:00+01:00"


@pytest.fixture(autouse=True)
def no_icon_downloads():
    """Geen echte iconen ophalen in tests."""
    with patch("custom_components.bonusscanner.icons.IconManager.async_update"):
        yield


@pytest.fixture
def fake_todo(hass: HomeAssistant):
    """Een nep-to-do-lijst met get_items."""
    items = {"todo.albert_heijn": ["2 pepsi", "brood"]}
    hass.states.async_set("todo.albert_heijn", str(len(items["todo.albert_heijn"])))

    async def get_items(call: ServiceCall):
        ids = call.data["entity_id"]
        ids = [ids] if isinstance(ids, str) else ids
        return {
            i: {"items": [{"summary": s, "status": "needs_action"} for s in items.get(i, [])]}
            for i in ids
        }

    hass.services.async_register(
        "todo", "get_items", get_items, supports_response=SupportsResponse.ONLY
    )
    return items


async def test_full_flow(hass: HomeAssistant, aioclient_mock, payload_text) -> None:
    aioclient_mock.get(DEFAULT_URL, text=payload_text)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with patch("custom_components.bonusscanner.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_NAME: "Boodschappen", CONF_URL: DEFAULT_URL}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Boodschappen"
    assert result["data"] == {CONF_URL: DEFAULT_URL}
    assert result["options"] == {
        CONF_KEYWORDS: [],
        CONF_TODO_ENTITIES: [],
        CONF_STORES: [],
        CONF_WEEK: "deze",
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
async def test_setup_sensors_panel_ws_and_options(
    hass: HomeAssistant, aioclient_mock, payload_text, fake_todo, hass_ws_client
) -> None:
    aioclient_mock.get(DEFAULT_URL, text=payload_text)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="BonusScanner",
        data={CONF_URL: DEFAULT_URL},
        options={
            CONF_KEYWORDS: ["koffie"],
            CONF_TODO_ENTITIES: ["todo.albert_heijn"],
            CONF_STORES: [],
            CONF_WEEK: "deze",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.bonusscanner_fixed_search_terms")
    assert state is not None, hass.states.async_entity_ids()
    assert state.state == "2"
    assert state.attributes["unit_of_measurement"] == "offers"
    assert state.attributes["per_store"] == {"Albert Heijn": 1, "PLUS": 1}

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert device.sw_version == "0.11.3"

    lst = hass.states.get("sensor.bonusscanner_shopping_list")
    assert lst.state == "1"  # alleen Pepsi Regular is deze week
    assert lst.attributes["deals"][0]["item"] == "2 pepsi"

    updated = hass.states.get("sensor.bonusscanner_source_updated")
    assert updated.state == "2026-12-18T14:08:00+00:00"

    # Paneel staat in de zijbalk.
    assert PANEL_URL_PATH in hass.data[frontend.DATA_PANELS]

    # Websocket geeft alle treffers.
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/deals"})
    msg = await client.receive_json()
    assert msg["success"]
    data = msg["result"]["entries"][0]
    assert len(data["keyword_hits"]) == 2
    assert len(data["list_hits"]) == 1
    assert data["hidden_list_hits"] == 1  # Pepsi Max is pas volgende week
    assert msg["result"]["version"] == "0.11.3"
    assert "icons" in msg["result"]

    # Vaste zoektermen wijzigen vanuit het paneel.
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/set_keywords", "entry_id": entry.entry_id, "keywords": ["Pepsi", " "]}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    assert entry.options[CONF_KEYWORDS] == ["pepsi"]
    assert msg["result"]["entries"][0]["keywords"] == ["pepsi"]
    assert hass.states.get("sensor.bonusscanner_fixed_search_terms").state == "1"
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/set_keywords", "entry_id": "onbekend", "keywords": []}
    )
    assert not (await client.receive_json())["success"]

    # Boodschappenlijst verandert: opnieuw zoeken zonder de bron op te halen.
    calls = aioclient_mock.call_count
    fake_todo["todo.albert_heijn"].append("koffiepads")
    hass.states.async_set("todo.albert_heijn", "3")
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.bonusscanner_shopping_list").state == "2"
    assert aioclient_mock.call_count == calls

    # Alle instellingen via het paneel.
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_options",
            "entry_id": entry.entry_id,
            "keywords": ["pepsi"],
            "todo_entities": [],
            "stores": ["Albert Heijn"],
            "week": "beide",
        }
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    assert entry.options == {
        CONF_KEYWORDS: ["pepsi"],
        CONF_TODO_ENTITIES: [],
        CONF_STORES: ["Albert Heijn"],
        CONF_WEEK: "beide",
    }
    deals = hass.states.get("sensor.bonusscanner_fixed_search_terms").attributes["deals"]
    assert {d["title"] for d in deals} == {"Pepsi Max 1,5 liter", "Pepsi Regular"}
    assert hass.states.get("sensor.bonusscanner_shopping_list").state == "0"
    # Lijst niet meer gevolgd: wijziging triggert geen nieuwe zoekactie meer.
    fake_todo["todo.albert_heijn"].append("pepsi")
    hass.states.async_set("todo.albert_heijn", "4")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.bonusscanner_shopping_list").state == "0"

    # Onbereikbare nieuwe bron wordt geweigerd.
    aioclient_mock.get("https://example.org/kapot.json", status=500)
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/set_options", "entry_id": entry.entry_id, "url": "https://example.org/kapot.json"}
    )
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "cannot_connect"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert PANEL_URL_PATH not in hass.data[frontend.DATA_PANELS]
