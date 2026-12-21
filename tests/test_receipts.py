"""Tests voor bonnetje scannen."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant

from custom_components.bonusscanner.const import CONF_KEYWORDS, CONF_STORES, CONF_TODO_ENTITIES, CONF_WEEK, DEFAULT_URL, DOMAIN
from custom_components.bonusscanner.receipts import apply_line, candidates, line_score, open_records, parse_ai_result, propose, remember_prices, undo_receipt

AI_TEXT = """Hier is de bon:
```json
{"store": "Albert Heijn", "date": "2026-12-18",
 "lines": [
  {"text": "AMSTEL RADLER 6P", "qty": 2, "price": "11,98", "discount": -3.0},
  {"text": "AH HV MELK", "qty": 1, "price": 1.19, "discount": 0},
  {"text": "DE AROMA ROOD BONEN", "qty": 2, "price": 19.98, "discount": 9.99},
  {"text": "", "qty": 1, "price": 1}
 ], "total": 33.15, "total_discount": "12,99"}
```"""


def test_parse_ai_result():
    receipt = parse_ai_result(AI_TEXT)
    assert receipt["store"] == "Albert Heijn" and receipt["date"] == "2026-12-18"
    assert [line["text"] for line in receipt["lines"]] == ["AMSTEL RADLER 6P", "AH HV MELK", "DE AROMA ROOD BONEN"]
    assert receipt["lines"][0] == {"text": "AMSTEL RADLER 6P", "qty": 2, "price": 11.98, "discount": 3.0}
    assert receipt["total_discount"] == 12.99
    with pytest.raises(ValueError):
        parse_ai_result("Ik zie geen bon.")
    with pytest.raises(ValueError):
        parse_ai_result({"lines": []})


def _record(uid, item, title="", day="2026-12-18", **extra):
    return {"uid": uid, "todo_entity": "todo.ah", "item": item, "title": title, "date": day, "price_source": "normal", **extra}


def test_matching_lines_to_items():
    receipt = parse_ai_result(AI_TEXT)
    records = [
        _record("1", "2x Amstel Radler", "Alle Grolsch, Amstel, Bavaria of Warsteiner"),
        _record("2", "halfvolle melk"),
        _record("3", "koffiebonen", "Douwe Egberts Aroma Rood koffiebonen"),
        _record("4", "kaas", day="2026-11-01"),  # te oud
    ]
    assert line_score(records[1], receipt["lines"][1]) >= 0.5  # "hv" is geen "halfvolle", maar "melk" wel
    cands = candidates(records, receipt["date"], date(2026, 12, 19))
    assert [r["uid"] for r in cands] == ["1", "2", "3"]
    proposal = propose(receipt, cands)
    assert [p["match"]["uid"] if p["match"] else None for p in proposal] == ["1", "2", "3"]
    # Korting op de bon zonder item: als extra voorstellen.
    # Andere winkel dan op de bon: twijfelgeval valt weg.
    plus = [{**cands[1], "store": "PLUS"}]
    assert propose(receipt, plus)[1]["match"] is None
    proposal = propose(receipt, cands[:1])
    assert proposal[2]["match"] is None and proposal[2]["extra"] is True
    assert proposal[1]["extra"] is False  # geen korting


def test_open_items_are_proposed():
    receipt = parse_ai_result(AI_TEXT)
    opened = open_records({"todo.ah": [{"uid": "9", "summary": "halfvolle melk"}, {"uid": "8", "summary": "2x Amstel Radler"}]})
    proposal = propose(receipt, [_record("1", "2x Amstel Radler")] + opened)
    assert proposal[0]["match"]["uid"] == "1" and proposal[0]["match"]["open"] is False  # afgevinkt gaat voor
    assert proposal[1]["match"] == {"todo_entity": "todo.ah", "uid": "9", "score": 0.5, "open": True}


def test_remember_prices():
    receipt = {**parse_ai_result(AI_TEXT), "id": "x"}
    favorites = [
        {"id": "f1", "name": "Douwe Egberts koffiebonen", "aliases": ["aroma rood"]},
        {"id": "f2", "name": "kaas"},
    ]
    prices: dict = {}
    paid = {"f1": {"price": 8.0, "date": "2026-12-01"}}
    assert remember_prices(receipt, {1: "halfvolle melk"}, favorites, prices, paid) == 2
    assert prices == {"halfvolle melk": 1.19}
    assert paid["f1"] == {"price": 9.99, "date": "2026-12-18", "store": "Albert Heijn", "line": "DE AROMA ROOD BONEN", "receipt": "x"}
    assert "f2" not in paid
    # Een oudere bon overschrijft de laatst betaalde prijs niet.
    remember_prices({**receipt, "date": "2026-11-01"}, {}, favorites, prices, paid)
    assert paid["f1"]["date"] == "2026-12-18"


def test_undo_receipt():
    receipt = {**parse_ai_result(AI_TEXT), "id": "x"}
    favorites = [{"id": "f1", "name": "Douwe Egberts koffiebonen", "aliases": ["aroma rood"]}]
    prices = {"halfvolle melk": 1.05}
    paid = {"f1": {"price": 8.0, "date": "2026-12-01"}}
    record = {"uid": "1", "amount": 0.9, "price": 1.8, "price_source": "remembered", "estimate": True}
    savings = [record, {"uid": "bon:x:2", "receipt": "x", "amount": 9.99}, {"uid": "bon:y:0", "receipt": "y"}]
    remember_prices(receipt, {1: "halfvolle melk"}, favorites, prices, paid)
    apply_line(record, receipt["lines"][0], "x")
    assert record["price_source"] == "receipt"

    assert undo_receipt(receipt, savings, prices, paid) == {"removed": 1, "restored": 1}
    assert [r["uid"] for r in savings] == ["1", "bon:y:0"]
    assert record == {"uid": "1", "amount": 0.9, "price": 1.8, "price_source": "remembered", "estimate": True}
    assert prices == {"halfvolle melk": 1.05}
    assert paid == {"f1": {"price": 8.0, "date": "2026-12-01"}}


def test_undo_receipt_keeps_later_changes_and_old_receipts():
    receipt = {**parse_ai_result(AI_TEXT), "id": "x"}
    favorites = [{"id": "f1", "name": "Douwe Egberts koffiebonen", "aliases": ["aroma rood"]}]
    prices: dict = {}
    paid: dict = {}
    remember_prices(receipt, {1: "halfvolle melk"}, favorites, prices, paid)
    prices["halfvolle melk"] = 1.25  # later zelf ingevuld
    assert undo_receipt(receipt, [], prices, paid) == {"removed": 0, "restored": 0}
    assert prices == {"halfvolle melk": 1.25} and paid == {}

    # Bon van voor 0.11.4: geen undo-gegevens bewaard.
    hit = {"store": "AH", "deal_text": "25% korting", "price_was": 2.0, "price_now": 1.5}
    record = {"uid": "1", "hit": hit, "qty": 2, "amount": 3.0, "price": 5.99, "price_source": "receipt", "estimate": False, "receipt": "x", "receipt_line": "AMSTEL"}
    paid = {"f1": {"price": 9.99, "date": "2026-12-18", "store": "Albert Heijn", "line": "DE AROMA ROOD BONEN"}}
    old = {k: v for k, v in receipt.items() if k != "undo"}
    assert undo_receipt(old, [record], {"x": 1.0}, paid)["restored"] == 1
    assert record["amount"] == 1.0 and record["price_source"] == "feed" and "receipt" not in record
    assert paid == {}


@pytest.fixture(autouse=True)
def no_icon_downloads():
    with patch("custom_components.bonusscanner.icons.IconManager.async_update"):
        yield


@pytest.mark.freeze_time("2026-12-18 12:00:00+01:00")
async def test_scan_and_confirm(hass: HomeAssistant, aioclient_mock, payload_text, hass_client, hass_ws_client, tmp_path) -> None:
    hass.config.media_dirs = {"local": str(tmp_path)}
    aioclient_mock.get(DEFAULT_URL, text=payload_text)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="BonusScanner",
        data={CONF_URL: DEFAULT_URL},
        options={CONF_KEYWORDS: [], CONF_TODO_ENTITIES: [], CONF_STORES: [], CONF_WEEK: "deze"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    coordinator.storage.savings.append(
        {**_record("1", "2x Amstel Radler", "Alle Grolsch, Amstel"), "amount": 1.2, "estimate": True}
    )
    hass.states.async_set("todo.ah", "1")
    update_calls = async_mock_service(hass, "todo", "update_item")
    coordinator.async_list_items = AsyncMock(return_value={"todo.ah": [{"uid": "9", "summary": "halfvolle melk"}]})
    client = await hass_client()

    # Zonder AI Task: duidelijke fout.
    form = aiohttp.FormData()
    form.add_field("file", b"jpgdata", filename="bon.jpg", content_type="image/jpeg")
    resp = await client.post("/api/bonusscanner/receipt", data=form)
    assert resp.status == 422
    assert "AI Task" in (await resp.json())["message"]

    hass.config.components.add("ai_task")
    hass.states.async_set("ai_task.google_ai_task", "unknown", {"supported_features": 3})
    generate = AsyncMock(return_value=SimpleNamespace(data=AI_TEXT))
    with patch("custom_components.bonusscanner.receipt_scanner._async_generate", generate):
        form = aiohttp.FormData()
        form.add_field("file", b"jpgdata", filename="bon.jpg", content_type="image/jpeg")
        resp = await client.post("/api/bonusscanner/receipt", data=form)
        body = await resp.json()
    assert resp.status == 200, body
    receipt = body["receipt"]
    attachment = generate.call_args.kwargs["attachments"][0]["media_content_id"]
    assert attachment == f"media-source://media_source/local/bonusscanner/bonnen/{receipt['id']}.jpg"
    assert (tmp_path / "bonusscanner" / "bonnen" / f"{receipt['id']}.jpg").read_bytes() == b"jpgdata"
    assert receipt["proposal"][0]["match"]["uid"] == "1"
    assert receipt["proposal"][2]["extra"] is True
    assert body["receipts"][0]["candidates"][0]["uid"] == "1"
    assert receipt["proposal"][1]["match"]["open"] is True
    assert body["receipts"][0]["candidates"][-1] == {"todo_entity": "todo.ah", "uid": "9", "item": "halfvolle melk", "open": True}

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id(
        {
            "type": f"{DOMAIN}/receipt_confirm",
            "entry_id": entry.entry_id,
            "receipt_id": receipt["id"],
            "links": [
                {"line": 0, "todo_entity": "todo.ah", "uid": "1"},
                {"line": 1, "todo_entity": "todo.ah", "uid": "9", "open": True},
                {"line": 2, "extra": True},
            ],
        }
    )
    msg = await ws.receive_json()
    assert msg["success"], msg
    assert msg["result"]["applied"] == 2
    assert msg["result"]["checked"] == 1
    assert coordinator.storage.prices == {"amstel radler": 5.99, "halfvolle melk": 1.19}
    assert update_calls[0].data == {"entity_id": "todo.ah", "item": "9", "status": "completed"}
    savings = msg["result"]["entries"][0]["savings"]
    assert savings["month"]["exact"] == 12.99 and savings["month"]["estimated"] == 0
    record = coordinator.storage.savings[0]
    assert record["price"] == 5.99 and record["price_source"] == "receipt" and not record["estimate"]

    await ws.send_json_auto_id({"type": f"{DOMAIN}/receipt_delete", "entry_id": entry.entry_id, "receipt_id": receipt["id"]})
    msg = await ws.receive_json()
    assert not (tmp_path / "bonusscanner" / "bonnen" / f"{receipt['id']}.jpg").exists()
    assert msg["success"], msg
    assert msg["result"]["removed"] == 1 and msg["result"]["restored"] == 1
    # De bon is weg: extra korting weg, schatting terug, onthouden prijzen terug.
    assert coordinator.storage.receipts == []
    assert not any(r["uid"].startswith("bon:") for r in coordinator.storage.savings)
    record = coordinator.storage.savings[0]
    assert record["amount"] == 1.2 and record["estimate"] is True and "receipt" not in record
    assert coordinator.storage.prices == {}
    assert msg["result"]["entries"][0]["savings"]["month"]["exact"] == 0

    await ws.send_json_auto_id({"type": f"{DOMAIN}/receipt_delete", "entry_id": entry.entry_id, "receipt_id": receipt["id"]})
    assert not (await ws.receive_json())["success"]


async def test_resolve_ai_task(hass) -> None:
    """Kies de ingestelde AI Task, anders de eerste die foto's kan lezen."""
    from custom_components.bonusscanner.receipt_scanner import ai_task_entities, resolve_ai_task

    hass.states.async_set("ai_task.tekst", "unknown", {"supported_features": 1})
    assert resolve_ai_task(hass, None) is None
    hass.states.async_set("ai_task.zien_b", "unknown", {"supported_features": 3})
    hass.states.async_set("ai_task.zien_a", "unknown", {"supported_features": 7})
    assert ai_task_entities(hass) == ["ai_task.zien_a", "ai_task.zien_b"]
    assert resolve_ai_task(hass, None) == "ai_task.zien_a"
    assert resolve_ai_task(hass, "ai_task.zien_b") == "ai_task.zien_b"
