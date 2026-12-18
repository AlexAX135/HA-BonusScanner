"""Paneel in de zijbalk."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback

from .const import (
    DOMAIN,
    PANEL_COMPONENT,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_URL,
    CARD_URL,
)

_LOGGER = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).parent / "frontend"
_STATIC_KEY = f"{DOMAIN}_static_registered"


_CARD_KEY = f"{DOMAIN}_card_url"


def _version() -> str:
    """Cache-buster op basis van de nieuwste wijzigingstijd in frontend/."""
    return str(int(max(f.stat().st_mtime for f in FRONTEND_DIR.glob("*.js"))))


async def async_register_panel(hass: HomeAssistant) -> None:
    """Registreer het paneel (en de statische bestanden) één keer."""
    if not hass.data.get(_STATIC_KEY):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), cache_headers=False)]
        )
        hass.data[_STATIC_KEY] = True

    version = await hass.async_add_executor_job(_version)

    # Dashboardkaart en bsi:-iconset: automatisch geladen, geen handmatige resource nodig.
    if not hass.data.get(_CARD_KEY):
        urls = [f"{CARD_URL}?v={version}", f"{STATIC_URL}/iconset.js?v={version}"]
        for url in urls:
            frontend.add_extra_js_url(hass, url)
        hass.data[_CARD_KEY] = urls

    if PANEL_URL_PATH in hass.data.get(frontend.DATA_PANELS, {}):
        return

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/panel.js?v={version}",
        require_admin=False,
        config={},
    )
    _LOGGER.info("BonusScanner-paneel staat in de zijbalk op /%s", PANEL_URL_PATH)


@callback
def async_unregister_panel(hass: HomeAssistant) -> None:
    """Haal het paneel uit de zijbalk."""
    if PANEL_URL_PATH in hass.data.get(frontend.DATA_PANELS, {}):
        frontend.async_remove_panel(hass, PANEL_URL_PATH)
    for url in hass.data.pop(_CARD_KEY, None) or []:
        frontend.remove_extra_js_url(hass, url)
