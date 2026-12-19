"""Tests voor algemene acties, favorieten, historie en de bespaarteller."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events, async_fire_time_changed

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
    WEEK_BOTH,
)
from custom_components.bonusscanner.favorites import (
    clean_favorites,
    history_stats,
    meets_threshold,
    record_history,
    top_reason,
)
from custom_components.bonusscanner.matching import (
    Term,
    brand_matches,
    general_brands,
    item_qty,
    match_deals,
    parse_source,
)
from custom_components.bonusscanner.savings import compute_saving, group_size, needs_price, summary

TODAY = date(2026, 12, 18)


@pytest.mark.parametrize(
    ("title", "brands"),
    [
        ("Alle Grolsch, Amstel, Bavaria of Warsteiner multipacks of kratten*", [["grolsch"], ["amstel"], ["bavaria"], ["warsteiner"]]),
        ("Amstel, Birra Moretti, Hertog Jan, Bud of Grolsch", [["amstel"], ["birra", "moretti"], ["hertog", "jan"], ["bud"], ["grolsch"]]),
        ("Heineken, Grolsch en Amstel Pils en 0.0% (Bijv. Premium pilsener bier blik)", [["heineken"], ["grolsch"], ["amstel"]]),
        ("Alle AH Meloenen", [["meloenen"]]),
        ("Alle A-merk olijfolie of azijn", []),
        ("Douwe Egberts Aroma Rood koffiebonen", None),
        ("Amstel Pilsener krat", None),
    ],
)
def test_general_brands(title, brands):
    assert general_brands(title) == brands


def test_brand_matching():
    brands = general_brands("Amstel, Birra Moretti, Hertog Jan, Bud of Grolsch")
    assert brand_matches(brands, ["amstel", "radler"])
    assert brand_matches(brands, ["moretti"])
    assert brand_matches(brands, ["bud"])
    assert not brand_matches(brands, ["budweiser"])  # alleen hele woorden
    assert not brand_matches(brands, ["jan", "linders"])
    assert not brand_matches(general_brands("Alle A-merk handzeep"), ["ariel"])


def test_general_deal_matches_specific_item(payload):
    source = parse_source(payload, TODAY)
    hits = match_deals(source, [Term("amstel radler")], [], WEEK_BOTH)
    assert [h["title"] for h in hits] == ["Alle Grolsch, Amstel, Bavaria of Warsteiner multipacks of kratten*"]
    assert hits[0]["general"] is True and hits[0]["confirmed"] is False
    key = hits[0]["deal_key"]

    confirmed = match_deals(source, [Term("amstel radler")], [], WEEK_BOTH, {"amstel radler": {key: True}})
    assert confirmed[0]["general"] is False and confirmed[0]["confirmed"] is True
    assert match_deals(source, [Term("amstel radler")], [], WEEK_BOTH, {"amstel radler": {key: False}}) == []
    # Een keuze geldt alleen voor die zoekterm.
    assert match_deals(source, [Term("amstel")], [], WEEK_BOTH, {"amstel radler": {key: False}})


def test_item_qty():
    assert item_qty("6x Amstel") == 6
    assert item_qty("2 melk") == 2
    assert item_qty("Amstel") == 1


def _hit(pct, store="AH", key="k", until="2026-01-01", **extra):
    return {"store": store, "deal_key": key, "valid_until": until, "effective_pct": pct, **extra}


def test_history_and_top():
    entries: list = []
    start = TODAY - timedelta(weeks=30)
    for i in range(8):
        day = start + timedelta(weeks=4 * i)
        assert record_history(entries, [_hit(25, key=f"k{i}", until=day.isoformat(), valid_from=day.isoformat())], TODAY)
    # Zelfde actie nog eens: geen nieuwe regel.
    assert not record_history(entries, [_hit(25, key="k0", until=start.isoformat(), valid_from=start.isoformat())], TODAY)
    assert len(entries) == 8

    assert top_reason(_hit(50, key="new"), entries, TODAY) == "history"
    assert top_reason(_hit(25, key="new"), entries, TODAY) is None  # gewone korting

    stats = history_stats(entries, TODAY)
    assert stats["enough"] and stats["avg_pct"] == 25
    assert stats["stores"][0]["every_weeks"] == 4.0


def test_top_from_feed_while_history_is_empty():
    assert top_reason(_hit(25, tags=["Beste prijs in 4 weken"]), [], TODAY) == "feed"
    assert top_reason(_hit(25), [], TODAY) is None


def test_thresholds():
    fav = clean_favorites([{"name": "Amstel Radler", "min_pct": 30}])[0]
    assert fav["id"] and fav["aliases"] == [] and fav["notify"] is True
    assert not meets_threshold(_hit(25), fav)
    assert meets_threshold(_hit(50), fav)
    fav = {**fav, "min_pct": None, "max_price": 1.0}
    assert meets_threshold(_hit(50, unit_price_deal=0.6), fav)
    assert not meets_threshold(_hit(50, unit_price_deal=None), fav)
    assert not meets_threshold(_hit(50, unit_price_deal=0.6), {**fav, "only_top": True})


def test_saving_amounts():
    two_free = {"deal_text": "2e gratis", "effective_pct": 50, "general": True, "price_now": 9.99, "price_was": 12.0}
    assert group_size(two_free) == 2 and needs_price(two_free)
    # Prijs zelf ingevuld: 5 stuks, 4 vallen in de actie, 2 gratis.
    saving = compute_saving(two_free, 5, price=1.19)
    assert saving["amount"] == 2.38 and saving["price_source"] == "exact" and not saving["estimate"]
    # Algemene actie: de prijs uit de feed hoort bij een voorbeeldproduct.
    assert compute_saving(two_free, 2)["amount"] is None
    est = compute_saving(two_free, 2, fallback=("normal", 1.0))
    assert est["amount"] == 1.0 and est["estimate"]

    simple = {"deal_text": "25% korting", "discount_pct": 25, "price_now": 2.99, "price_was": 3.99}
    assert not needs_price(simple)
    assert compute_saving(simple, 2)["amount"] == 2.0

    totals = summary(
        [
            {"date": "2026-12-01", **compute_saving(simple, 2)},
            {"date": "2026-12-02", **est},
            {"date": "2026-12-03", **compute_saving(two_free, 2)},
            {"date": "2026-11-03", **compute_saving(simple, 1)},
        ],
        TODAY,
    )
    assert totals["month"] == {"month": "2026-12", "exact": 2.0, "estimated": 1.0, "actions": 3, "unpriced": 1, "total": 3.0}
    assert totals["year_total"] == 4.0


# ---------- in Home Assistant ----------


@pytest.fixture(autouse=True)
def no_icon_downloads():
    with patch("custom_components.bonusscanner.icons.IconManager.async_update"):
        yield


@pytest.fixture
def todo(hass: HomeAssistant):
    items = {"todo.albert_heijn": [{"uid": "1", "summary": "6x Amstel Radler", "status": "needs_action"}]}
    hass.states.async_set("todo.albert_heijn", "1")

    async def get_items(call: ServiceCall):
        ids = call.data["entity_id"]
        ids = [ids] if isinstance(ids, str) else ids
        status = call.data.get("status") or ["needs_action"]
        return {i: {"items": [it for it in items.get(i, []) if it["status"] in status]} for i in ids}

    hass.services.async_register("todo", "get_items", get_items, supports_response=SupportsResponse.ONLY)
    return items


async def _setup(hass, aioclient_mock, payload_text) -> MockConfigEntry:
    aioclient_mock.get(DEFAULT_URL, text=payload_text)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="BonusScanner",
        data={CONF_URL: DEFAULT_URL},
        options={CONF_KEYWORDS: [], CONF_TODO_ENTITIES: ["todo.albert_heijn"], CONF_STORES: [], CONF_WEEK: "deze"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _change_list(hass, todo):
    open_items = [i for i in todo["todo.albert_heijn"] if i["status"] == "needs_action"]
    hass.states.async_set("todo.albert_heijn", str(len(open_items)))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.freeze_time("2026-12-18 12:00:00+01:00")
async def test_favorites_feedback_and_savings(hass: HomeAssistant, aioclient_mock, payload_text, todo, hass_ws_client) -> None:
    entry = await _setup(hass, aioclient_mock, payload_text)
    client = await hass_ws_client(hass)
    events = async_capture_events(hass, f"{DOMAIN}_favorite_deal")

    # De algemene actie staat bij het lijst-item, als "valt mogelijk onder".
    await client.send_json_auto_id({"type": f"{DOMAIN}/deals"})
    result = (await client.receive_json())["result"]["entries"][0]
    (hit,) = result["list_hits"]
    assert hit["general"] and hit["item"] == "6x Amstel Radler"

    # Favoriet toevoegen: topdeal via het feed-label, drempel gehaald.
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/set_favorites", "entry_id": entry.entry_id, "favorites": [{"name": "Amstel Radler", "min_pct": 20, "normal_price": "1,19"}]}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    result = msg["result"]["entries"][0]
    fav = result["favorites"][0]
    assert fav["normal_price"] == 1.19
    (fhit,) = result["favorite_hits"]
    assert fhit["meets"] and fhit["top"] and fhit["top_reason"] == "feed"
    assert result["favorite_stats"][fav["id"]]["count"] == 1
    # Nieuwe favoriet die nu in de aanbieding is: één event, daarna niet opnieuw.
    assert len(events) == 1 and events[0].data["favorite"] == "Amstel Radler" and events[0].data["top"]
    await entry.runtime_data.async_rematch_now()
    assert len(events) == 1
    await hass.async_block_till_done()
    assert hass.states.get("sensor.bonusscanner_favorites_on_sale").state == "1"

    # "Klopt": bevestigd en zichtbaar in de geleerde keuzes.
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/feedback", "entry_id": entry.entry_id, "term": "amstel radler", "deal_key": hit["deal_key"], "value": True, "title": hit["title"]}
    )
    result = (await client.receive_json())["result"]["entries"][0]
    assert result["list_hits"][0]["confirmed"] and not result["list_hits"][0]["general"]
    assert result["feedback"] == [{"term": "amstel radler", "deal_key": hit["deal_key"], "value": True, "title": hit["title"]}]

    # Afvinken telt als besparing: 6 stuks, 25% van de normale prijs van de favoriet.
    todo["todo.albert_heijn"][0]["status"] = "completed"
    await _change_list(hass, todo)
    coordinator = entry.runtime_data
    (record,) = coordinator.storage.savings
    assert record["price_source"] == "normal" and record["estimate"] and record["amount"] == round(0.25 * 1.19 * 6, 2)

    # Prijs alsnog invullen maakt het exact en onthoudt de prijs.
    await client.send_json_auto_id({"type": f"{DOMAIN}/saving", "todo_entity": "todo.albert_heijn", "uid": "1", "price": 1.25})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["record"]["amount"] == 1.88 and not msg["result"]["record"]["estimate"]
    assert msg["result"]["savings"]["month"]["exact"] == 1.88
    assert coordinator.storage.prices["amstel radler"] == 1.25

    # Weer openzetten draait de besparing terug.
    todo["todo.albert_heijn"][0]["status"] = "needs_action"
    await _change_list(hass, todo)
    assert coordinator.storage.savings == []

    # Niet bij elkaar: de actie verdwijnt bij dit item.
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/feedback", "entry_id": entry.entry_id, "term": "amstel radler", "deal_key": hit["deal_key"], "value": False}
    )
    result = (await client.receive_json())["result"]["entries"][0]
    assert result["list_hits"] == []
