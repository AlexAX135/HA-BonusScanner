"""Config flow voor HA BonusScanner.

Alleen naam en bron worden hier gevraagd. Zoektermen, boodschappenlijsten,
winkels en week stel je in via het BonusScanner-paneel in de zijbalk.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME, CONF_URL
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_KEYWORDS,
    CONF_STORES,
    CONF_TODO_ENTITIES,
    CONF_WEEK,
    DEFAULT_NAME,
    DEFAULT_URL,
    DOMAIN,
    WEEK_THIS,
)
from .coordinator import BonusscannerError, async_fetch_payload

_LOGGER = logging.getLogger(__name__)

DEFAULT_OPTIONS: dict[str, Any] = {
    CONF_KEYWORDS: [],
    CONF_TODO_ENTITIES: [],
    CONF_STORES: [],
    CONF_WEEK: WEEK_THIS,
}


class BonusscannerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Stel HA BonusScanner in via de UI."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Naam en bron; de rest gaat via het paneel."""
        errors: dict[str, str] = {}
        name = DEFAULT_NAME
        url = DEFAULT_URL
        if user_input is not None:
            name = user_input[CONF_NAME].strip() or DEFAULT_NAME
            url = user_input[CONF_URL].strip()
            try:
                await async_fetch_payload(self.hass, url)
            except BonusscannerError as err:
                _LOGGER.debug("Bron niet bereikbaar: %s", err)
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=name, data={CONF_URL: url}, options=dict(DEFAULT_OPTIONS)
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=name): str,
                    vol.Required(CONF_URL, default=url): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.URL)
                    ),
                }
            ),
            errors=errors,
        )
