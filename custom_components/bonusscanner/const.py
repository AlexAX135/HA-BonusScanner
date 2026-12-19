"""Constanten voor de Bonusscanner-integratie."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "bonusscanner"

DEFAULT_URL: Final = "https://siebekoo.github.io/bonusscanner/deals.json"
DEFAULT_NAME: Final = "BonusScanner"
DEFAULT_SCAN_INTERVAL: Final = timedelta(hours=6)
REQUEST_TIMEOUT: Final = 60

CONF_KEYWORDS: Final = "keywords"
CONF_TODO_ENTITIES: Final = "todo_entities"
CONF_STORES: Final = "stores"
CONF_WEEK: Final = "week"

WEEK_THIS: Final = "deze"
WEEK_NEXT: Final = "volgende"
WEEK_BOTH: Final = "beide"
WEEK_OPTIONS: Final = [WEEK_THIS, WEEK_NEXT, WEEK_BOTH]

SOURCE_KEYWORD: Final = "keyword"
SOURCE_LIST: Final = "list"
SOURCE_FAVORITE: Final = "favorite"

# Maximaal aantal treffers per sensor-attribuut. De volledige bron (honderden KB)
# komt nooit in een attribuut; het paneel haalt alle treffers via websocket op.
MAX_ATTRIBUTE_DEALS: Final = 50

PANEL_URL_PATH: Final = "bonusscanner"
PANEL_TITLE: Final = "BonusScanner"
PANEL_ICON: Final = "mdi:sale"
PANEL_COMPONENT: Final = "bonusscanner-panel"
STATIC_URL: Final = "/bonusscanner_static"
ICONS_URL: Final = "/bonusscanner_icons"
CARD_URL: Final = f"{STATIC_URL}/card.js"

# Websites van de winkels, om het officiële icoon op te halen.
STORE_SITES: Final = {
    "albert heijn": "https://www.ah.nl/",
    "jumbo": "https://www.jumbo.com/",
    "lidl": "https://www.lidl.nl/",
    "aldi": "https://www.aldi.nl/",
    "plus": "https://www.plus.nl/",
    "dirk": "https://www.dirk.nl/",
    "hoogvliet": "https://www.hoogvliet.com/",
    "dekamarkt": "https://www.dekamarkt.nl/",
    "vomar": "https://www.vomar.nl/",
    "spar": "https://www.spar.nl/",
    "etos": "https://www.etos.nl/",
    "kruidvat": "https://www.kruidvat.nl/",
    "action": "https://www.action.com/nl-nl/",
    "gall & gall": "https://www.gall.nl/",
    "makro": "https://www.makro.nl/",
}
