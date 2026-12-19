"""Tests voor meldingen bij aanbiedingen."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.util import dt as dt_util

from custom_components.bonusscanner.const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DEFAULT_URL,
    DOMAIN,
)
from custom_components.bonusscanner.notifications import build_message, format_line, hit_key


@pytest.fixture(autouse=True)
def no_icon_downloads():
    with patch("custom_components.bonusscanner.icons.IconManager.async_update"):
        yield


@pytest.fixture
def todo(hass: HomeAssistant):
    items = {"todo.albert_heijn": ["brood"]}
    hass.states.async_set("todo.albert_heijn", "1")

    async def get_items(call: ServiceCall):
        ids = call.data["entity_id"]
        ids = [ids] if isinstance(ids, str) else ids
        return {i: {"items": [{"summary": s, "status": "needs_action"} for s in items.get(i, [])]} for i in ids}

    hass.services.async_register("todo", "get_items", get_items, supports_response=SupportsResponse.ONLY)
    return items


async def _setup(hass, aioclient_mock, payload_text) -> MockConfigEntry:
    aioclient_mock.get(DEFAULT_URL, text=payload_text)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="BonusScanner",
        data={CONF_URL: DEFAULT_URL},
        options={CONF_KEYWORDS: ["koffie"], CONF_TODO_ENTITIES: ["todo.albert_heijn"], CONF_STORES: [], CONF_WEEK: "deze"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_message_format():
    hit = {"title": "Pepsi", "store": "Albert Heijn", "deal_text": "1+1 gratis", "price_now": 1.5, "valid_until": "2026-12-21", "source": "list"}
    assert format_line(hit) == "🛒 Pepsi (Albert Heijn): 1+1 gratis, € 1,50, t/m 21-12"
    title, message = build_message([hit, {**hit, "title": "Cola", "source": "keyword"}], 1, True)
    assert title == "BonusScanner: 2 nieuwe aanbiedingen"
    assert message.splitlines()[1] == "… en nog 1 in BonusScanner"
    assert hit_key(hit) == hit_key({**hit, "title": "PEPSI"})


@pytest.mark.freeze_time("2026-12-18 12:00:00+01:00")
async def test_test_notify_and_schedule(hass: HomeAssistant, aioclient_mock, payload_text, todo, hass_ws_client) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_telefoon")
    entry = await _setup(hass, aioclient_mock, payload_text)
    client = await hass_ws_client(hass)

    # Zonder apparaat: nette foutmelding.
    await client.send_json_auto_id({"type": f"{DOMAIN}/test_notify", "entry_id": entry.entry_id})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "notify_failed"

    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_options",
            "entry_id": entry.entry_id,
            "notify": {"enabled": True, "services": ["mobile_app_telefoon"], "days": ["mon", "fri"], "time": "8:30"},
        }
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    notify = msg["result"]["entries"][0]["notify"]
    assert notify["time"] == "08:30" and notify["when"] == "schedule" and notify["only_new"] is True

    await client.send_json_auto_id({"type": f"{DOMAIN}/test_notify", "entry_id": entry.entry_id})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["sent"] == 2
    assert calls[-1].data["title"].startswith("Test – BonusScanner: 2 aanbiedingen")
    assert calls[-1].data["data"]["url"] == "/bonusscanner"

    # Vrijdag 08:30: eerste geplande melding met de twee treffers.
    friday = dt_util.as_utc(datetime(2026, 12, 25, 8, 30, 0, tzinfo=dt_util.get_default_time_zone()))
    async_fire_time_changed(hass, friday)
    await hass.async_block_till_done()
    assert len(calls) == 2
    assert calls[-1].data["title"] == "BonusScanner: 2 nieuwe aanbiedingen"

    # Volgende week maandag: niets nieuws, dus geen melding.
    async_fire_time_changed(hass, friday + timedelta(days=3))
    await hass.async_block_till_done()
    assert len(calls) == 2


@pytest.mark.freeze_time("2026-12-18 12:00:00+01:00")
async def test_direct_on_new_hit(hass: HomeAssistant, aioclient_mock, payload_text, todo, hass_ws_client) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_telefoon")
    entry = await _setup(hass, aioclient_mock, payload_text)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_options",
            "entry_id": entry.entry_id,
            "notify": {"enabled": True, "services": ["mobile_app_telefoon"], "when": "new", "sources": ["list"]},
        }
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert calls == []  # wat er al was, wordt niet gemeld

    todo["todo.albert_heijn"].append("pepsi")
    hass.states.async_set("todo.albert_heijn", "2")
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls) == 1
    assert "Pepsi Regular" in calls[0].data["message"]
