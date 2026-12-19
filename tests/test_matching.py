"""Tests voor de filterlogica."""

from datetime import date

import pytest

from custom_components.bonusscanner.matching import (
    clean_keywords,
    deal_pct,
    discount,
    item_to_term,
    keyword_terms,
    list_terms,
    match_deals,
    normalize,
    parse_source,
    term_matches,
    words,
)

TODAY = date(2026, 12, 18)


def test_normalize_strips_accents_and_case():
    assert normalize("  Café   CRÈME ") == "cafe creme"


def test_clean_keywords_dedupes():
    assert clean_keywords(["Koffie", "koffie ", "", "Pepsi Max"]) == ["koffie", "pepsi max"]


def test_item_to_term_strips_quantity():
    assert item_to_term("2 melk") == "melk"
    assert item_to_term("3x Pepsi Max") == "pepsi max"
    assert item_to_term("2 × appels") == "appels"
    assert item_to_term("7up") == "7up"


def test_word_prefix_matching():
    assert term_matches(["koffie"], words("Douwe Egberts koffiebonen"))
    assert not term_matches(["ei"], words("Zeilen en touw"))
    assert term_matches(["ei"], words("Scharrel eieren 10 st"))
    assert term_matches(["bonen"], words("Douwe Egberts koffiebonen"))
    assert term_matches(["melk"], words("Chocomel chocolademelk"))
    assert not term_matches(["ham"], words("Champignons"))
    assert term_matches(["pepsi", "max"], words("PepsiMax 6-pack"))
    assert not term_matches(["pepsi", "max"], words("Pepsi Regular"))


def test_parse_source(payload):
    source = parse_source(payload, TODAY)
    assert source.total_deals == 7
    assert len(source.deals) == 6  # Lidl-deal is verlopen
    assert source.failed_stores == ["Vomar"]
    assert "image" not in source.deals[0]


def test_keyword_hits_this_week(payload):
    source = parse_source(payload, TODAY)
    hits = match_deals(source, keyword_terms(["koffie", "café"]), [], "deze")
    assert [h["title"] for h in hits] == [
        "Douwe Egberts Aroma Rood koffiebonen",
        "PLUS Koffiepads Classic",
    ]
    assert hits[0]["match"] == "koffie"
    assert hits[0]["source"] == "keyword"
    assert not any(k.startswith("_") for k in hits[0])


def test_multiword_keyword_and_week(payload):
    source = parse_source(payload, TODAY)
    assert match_deals(source, keyword_terms(["pepsi max"]), [], "deze") == []
    hits = match_deals(source, keyword_terms(["pepsi max"]), [], "beide")
    assert [h["title"] for h in hits] == ["Pepsi Max 1,5 liter"]


def test_store_filter(payload):
    source = parse_source(payload, TODAY)
    hits = match_deals(source, keyword_terms(["koffie"]), ["plus"], "beide")
    assert {h["store"] for h in hits} == {"PLUS"}


def test_list_hits(payload):
    source = parse_source(payload, TODAY)
    terms = list_terms({"todo.ah": ["2 Pepsi", "brood"], "todo.lidl": ["pepsi"]})
    assert [t.text for t in terms] == ["pepsi", "brood"]
    hits = match_deals(source, terms, [], "beide")
    assert {h["title"] for h in hits} == {"Pepsi Max 1,5 liter", "Pepsi Regular"}
    assert hits[0]["source"] == "list"
    assert hits[0]["todo_entity"] == "todo.ah"
    assert hits[0]["item"] == "2 Pepsi"


def test_no_terms_no_hits(payload):
    assert match_deals(parse_source(payload, TODAY), [], [], "beide") == []


def test_icon_candidates_prefers_svg_then_largest():
    from custom_components.bonusscanner.icons import icon_candidates, store_slug

    html = """<html><head>
      <link rel="icon" href="/favicon-16.png" sizes="16x16">
      <link rel="apple-touch-icon" href="/touch.png" sizes="180x180">
      <link rel="mask-icon" href="/mask.svg">
      <link rel="icon" type="image/svg+xml" href="https://cdn.example.org/logo.svg">
    </head></html>"""
    urls = icon_candidates(html, "https://www.example.nl/")
    assert urls[0] == "https://cdn.example.org/logo.svg"
    assert urls[1] == "https://www.example.nl/touch.png"
    assert "https://www.example.nl/mask.svg" not in urls
    assert urls[-1] == "https://www.example.nl/favicon.svg"
    assert store_slug("Gall & Gall") == "gall_gall"


def test_hits_sorted_by_discount(payload):
    source = parse_source(payload, TODAY)
    hits = match_deals(source, keyword_terms(["koffie", "pepsi"]), [], "beide")
    pcts = [discount(h) for h in hits]
    assert pcts == sorted(pcts, reverse=True)
    assert discount({"effective_pct": 0, "discount_pct": 30}) == 30
    assert discount({"effective_pct": 50, "discount_pct": None}) == 50
    assert discount({}) == 0


@pytest.mark.parametrize(
    ("text", "now", "was", "pct"),
    [
        ("2e gratis", None, None, 50),
        ("1+1 gratis", None, None, 50),
        ("2+1 gratis", None, None, 33),
        ("2e halve prijs", None, None, 25),
        ("3 halen 2 betalen", None, None, 33),
        ("2 voor 3,00", 1.5, 2.39, 37),
        ("2e 70% korting", None, None, 35),
        ("25% korting", None, None, 25),
        ("", 1.5, 2.0, 25),
        ("Op = Op", None, None, None),
    ],
)
def test_deal_pct(text, now, was, pct):
    assert deal_pct({"deal_text": text, "price_now": now, "price_was": was}) == pct


def test_second_free_beats_25_percent():
    payload = {
        "deals": [
            {"store": "PLUS", "title": "Amstel pils", "deal_text": "25% korting", "discount_pct": 25, "week": "deze"},
            {"store": "Albert Heijn", "title": "Amstel 0.0", "deal_text": "2e gratis", "week": "deze"},
        ]
    }
    hits = match_deals(parse_source(payload, TODAY), keyword_terms(["amstel"]), [], "deze")
    assert [h["store"] for h in hits] == ["Albert Heijn", "PLUS"]
    assert hits[0]["effective_pct"] == 50


def test_radler_matches_brand_deals():
    """Een soortnaam zonder merk ("radler") kan onder een merkactie vallen."""
    from custom_components.bonusscanner.matching import list_terms, match_deals, parse_source

    def deal(title, **extra):
        return {"store": "Albert Heijn", "title": title, "category": "Bier, wijn & sterk", "week": "deze", **extra}

    payload = {
        "deals": [
            deal("Alle 0.0 Grolsch, Amstel, Bavaria en Warsteiner*", deal_text="2e gratis"),
            deal("Grolsch, Amstel, Warsteiner en Alfa Pils", deal_text="25% korting"),  # pils is geen radler
            deal("Amstel cola", category="Frisdrank"),
        ]
    }
    src = parse_source(payload, date(2026, 12, 19))
    hits = match_deals(src, list_terms({"todo.x": ["Radler"]}), [], "deze", {})
    assert [h["title"] for h in hits] == ["Alle 0.0 Grolsch, Amstel, Bavaria en Warsteiner*"]
    assert hits[0]["general"] is True  # altijd als "Valt dit eronder?"
