"""Constanten voor de Bonusscanner-integratie."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "bonusscanner"

DEFAULT_URL: Final = "https://siebekoo.github.io/bonusscanner/deals.json"
DEFAULT_NAME: Final = "Aanbiedingen"
DEFAULT_SCAN_INTERVAL: Final = timedelta(hours=6)
REQUEST_TIMEOUT: Final = 60

CONF_KEYWORDS: Final = "keywords"
CONF_STORES: Final = "stores"
CONF_WEEK: Final = "week"

WEEK_THIS: Final = "deze"
WEEK_NEXT: Final = "volgende"
WEEK_BOTH: Final = "beide"
WEEK_OPTIONS: Final = [WEEK_THIS, WEEK_NEXT, WEEK_BOTH]

# Maximaal aantal treffers dat als attribuut wordt getoond. De volledige bron
# (honderden KB) komt nooit in een attribuut terecht.
MAX_ATTRIBUTE_DEALS: Final = 50
