"""Tests voor de filterlogica."""

from datetime import date

from custom_components.bonusscanner.matching import clean_keywords, filter_deals, normalize

TODAY = date(2026, 12, 18)


def test_normalize_strips_accents_and_case():
    assert normalize("  Café   CRÈME ") == "cafe creme"


def test_clean_keywords_dedupes():
    assert clean_keywords(["Koffie", "koffie ", "", "Pepsi Max"]) == ["koffie", "pepsi max"]


def test_this_week_all_stores(payload):
    result = filter_deals(payload, ["koffie", "café"], [], "deze", TODAY)
    titles = [h["title"] for h in result.hits]
    # Lidl-deal is verlopen, PLUS-duplicaat telt één keer.
    assert titles == ["Douwe Egberts Aroma Rood koffiebonen", "PLUS Koffiepads Classic"]
    assert result.hits[0]["keyword"] == "koffie"
    assert "image" not in result.hits[0]
    assert result.failed_stores == ["Vomar"]
    assert result.total_deals == 6


def test_multiword_keyword_and_week(payload):
    result = filter_deals(payload, ["pepsi max"], [], "deze", TODAY)
    assert result.hits == []
    result = filter_deals(payload, ["pepsi max"], [], "beide", TODAY)
    assert [h["title"] for h in result.hits] == ["Pepsi Max 1,5 liter"]


def test_store_filter(payload):
    result = filter_deals(payload, ["koffie"], ["plus"], "beide", TODAY)
    assert {h["store"] for h in result.hits} == {"PLUS"}


def test_no_keywords_no_hits(payload):
    assert filter_deals(payload, [], [], "beide", TODAY).hits == []
