"""Tests voor de Assist-intents en het installeren van de zinnen."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import intent

from custom_components.bonusscanner.const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DEFAULT_URL,
    DOMAIN,
)

FROZEN = "2026-12-18 12:00:00+01:00"


@pytest.fixture(autouse=True)
def no_icon_downloads():
    with patch("custom_components.bonusscanner.icons.IconManager.async_update"):
        yield


@pytest.fixture
async def entry(hass: HomeAssistant, aioclient_mock, payload_text) -> MockConfigEntry:
    hass.states.async_set("todo.albert_heijn", "2")

    async def get_items(call: ServiceCall):
        return {"todo.albert_heijn": {"items": [{"summary": s, "status": "needs_action"} for s in ("2 pepsi", "brood")]}}

    hass.services.async_register("todo", "get_items", get_items, supports_response=SupportsResponse.ONLY)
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


async def _ask(hass, name, **slots) -> str:
    response = await intent.async_handle(hass, "test", name, {k: {"value": v} for k, v in slots.items()}, language="nl")
    return response.speech["plain"]["speech"]


@pytest.mark.freeze_time(FROZEN)
async def test_intents(hass: HomeAssistant, entry) -> None:
    text = await _ask(hass, "BonusScannerDeals")
    assert text.startswith("Ik heb 3 aanbiedingen voor je. Eén, bij Albert Heijn: Douwe Egberts Aroma Rood koffiebonen, 1 plus 1 gratis. Twee, bij ")

    assert "Ik zie nu geen aanbiedingen bij Vomar" in await _ask(hass, "BonusScannerDeals", store="Vomar")

    text = await _ask(hass, "BonusScannerSearch", product="pepsi")
    assert text == "Ja, voor pepsi heb ik 1 aanbieding. Bij Albert Heijn: Pepsi Regular, voor 1 euro 50."
    # Pepsi Max is pas volgende week in de aanbieding (week-instelling: deze week).
    assert "niet in de aanbieding" in await _ask(hass, "BonusScannerSearch", product="pepsi max")
    assert await _ask(hass, "BonusScannerSearch", product="kaviaar") == "Nee, kaviaar is nu niet in de aanbieding."

    text = await _ask(hass, "BonusScannerListDeals")
    assert text == "1 item van je lijst is in de aanbieding. 2 pepsi, bij Albert Heijn."

    assert "nog geen favorieten" in await _ask(hass, "BonusScannerFavorites")

    # Favorieten worden in het algemene overzicht apart en eerst genoemd.
    entry.runtime_data.data.favorite_hits = [
        {"favorite": "Mayo", "store": "PLUS", "title": "Alle Calvé mayonaise", "deal_text": "1+1 gratis", "meets": True, "top": True, "effective_pct": 50},
        {"favorite": "Kaas", "store": "Aldi", "title": "Blauwe kaas", "deal_text": "OP=OP", "meets": True, "effective_pct": 20},
        {"favorite": "Thee", "store": "Jumbo", "title": "Pickwick", "deal_text": "2e gratis", "meets": False},
    ]
    text = await _ask(hass, "BonusScannerDeals")
    assert text.startswith(
        "Van je favorieten zijn er 2 in de aanbieding. Eén, Mayo, topdeal, bij Plus: 1 plus 1 gratis. "
        "Twee, Kaas, bij Aldi: op is op. Verder heb ik 3 andere aanbiedingen voor je."
    ), text
    text = await _ask(hass, "BonusScannerDeals", store="Vomar")
    assert "Ik zie nu geen aanbiedingen bij Vomar" in text
    entry.runtime_data.data.favorite_hits = []
    assert "nog niets met een aanbieding afgevinkt" in await _ask(hass, "BonusScannerSavings")
    text = await _ask(hass, "BonusScannerCheapest")
    assert text.startswith("Bij Albert Heijn: daar is 1 item van je lijst in de aanbieding")


@pytest.mark.freeze_time(FROZEN)
async def test_sentences_install_and_remove(hass: HomeAssistant, entry, hass_ws_client) -> None:
    reloads = async_mock_service(hass, "conversation", "reload")
    client = await hass_ws_client(hass)
    target = Path(hass.config.path("custom_sentences", "nl", "bonusscanner.yaml"))

    await client.send_json_auto_id({"type": f"{DOMAIN}/set_options", "entry_id": entry.entry_id, "assist": {"enabled": True}})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["assist_installed"] is True
    assert msg["result"]["entries"][0]["assist"]["enabled"] is True
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert {"Albert Heijn", "PLUS"} <= set(data["lists"]["store"]["values"])
    assert len(reloads) == 1

    await client.send_json_auto_id({"type": f"{DOMAIN}/set_options", "entry_id": entry.entry_id, "assist": {"enabled": False}})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["assist_installed"] is False
    assert not target.exists()
    assert len(reloads) == 2

    # Een eigen bestand met dezelfde naam wordt niet overschreven.
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("language: nl\n", encoding="utf-8")
    await client.send_json_auto_id({"type": f"{DOMAIN}/set_options", "entry_id": entry.entry_id, "assist": {"enabled": True}})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "assist_failed"
    assert target.read_text(encoding="utf-8") == "language: nl\n"
    target.unlink()


def test_speak() -> None:
    from custom_components.bonusscanner.intents import speak

    assert speak("Heineken en Amstel 0.0% (Bijv. Premium pilsener blik)") == "Heineken en Amstel 0.0 procent"
    assert speak("Alle Grolsch multipacks*") == "Alle Grolsch multipacks"
    assert speak("PLUS") == "Plus"
    assert speak("1+1 gratis") == "1 plus 1 gratis"
    assert speak("2e halve prijs") == "2de halve prijs"
    assert speak("OP=OP") == "op is op"
    assert speak("Nu €0,99") == "Nu 99 cent"
    assert speak("2 voor €3,99") == "2 voor 3 euro 99"
    assert speak("€ 5") == "5 euro"
    assert speak("1,50 euro korting") == "1 euro 50 korting"
    assert speak("OP = OP") == "op is op"


@pytest.mark.parametrize(
    ("sentence", "intent_name", "slots"),
    [
        ("wat is er in de aanbieding", "BonusScannerDeals", {}),
        ("wat is er deze week in de bonus bij de Jumbo", "BonusScannerDeals", {"store": "Jumbo"}),
        ("is cola zero in de aanbieding bij Lidl", "BonusScannerSearch", {"product": "cola zero", "store": "Lidl"}),
        ("zijn er aanbiedingen voor pindakaas", "BonusScannerSearch", {"product": "pindakaas"}),
        ("wat van mijn boodschappenlijst is in de aanbieding", "BonusScannerListDeals", {}),
        ("waar is mijn boodschappenlijst het goedkoopst", "BonusScannerCheapest", {}),
        ("is er iets van mijn favorieten in de aanbieding", "BonusScannerFavorites", {}),
        ("welke van mijn favorieten zijn in de bonus", "BonusScannerFavorites", {}),
        ("hoeveel heb ik deze maand bespaard", "BonusScannerSavings", {}),
    ],
)
def test_sentences(sentence, intent_name, slots) -> None:
    hassil = pytest.importorskip("hassil")
    from custom_components.bonusscanner.intents import SENTENCES_FILE

    text = SENTENCES_FILE.read_text(encoding="utf-8").replace("      - __STORES__", '      - "Jumbo"\n      - "Lidl"')
    # Zoals de standaard-Assist: de zin met de meeste vaste woorden wint.
    result = hassil.recognize_best(sentence, hassil.Intents.from_dict(yaml.safe_load(text)))
    assert result is not None and result.intent.name == intent_name
    assert {k: v.value for k, v in result.entities.items()} == slots
