"""Config flow voor Bonusscanner."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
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
    WEEK_OPTIONS,
    WEEK_THIS,
)
from .coordinator import BonusscannerConfigEntry, BonusscannerError, async_fetch_payload
from .matching import clean_keywords

_LOGGER = logging.getLogger(__name__)


def _stores_from_payload(payload: dict[str, Any]) -> list[str]:
    stores = set((payload.get("stores") or {}).keys())
    stores.update(d.get("store") for d in payload.get("deals", []) if isinstance(d, dict) and d.get("store"))
    return sorted(stores)


def _filter_schema(stores: list[str], defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(
                CONF_KEYWORDS, default=defaults.get(CONF_KEYWORDS, [])
            ): TextSelector(TextSelectorConfig(multiple=True)),
            vol.Optional(
                CONF_TODO_ENTITIES, default=defaults.get(CONF_TODO_ENTITIES, [])
            ): EntitySelector(EntitySelectorConfig(domain="todo", multiple=True)),
            vol.Optional(
                CONF_STORES, default=defaults.get(CONF_STORES, [])
            ): SelectSelector(
                SelectSelectorConfig(
                    options=stores,
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            vol.Required(
                CONF_WEEK, default=defaults.get(CONF_WEEK, WEEK_THIS)
            ): SelectSelector(
                SelectSelectorConfig(
                    options=WEEK_OPTIONS,
                    translation_key=CONF_WEEK,
                    mode=SelectSelectorMode.LIST,
                )
            ),
        }
    )


def _clean_filters(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_KEYWORDS: clean_keywords(user_input.get(CONF_KEYWORDS, [])),
        CONF_TODO_ENTITIES: list(user_input.get(CONF_TODO_ENTITIES, [])),
        CONF_STORES: list(user_input.get(CONF_STORES, [])),
        CONF_WEEK: user_input.get(CONF_WEEK, WEEK_THIS),
    }


class BonusscannerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Stel Bonusscanner in via de UI."""

    VERSION = 1

    def __init__(self) -> None:
        self._name = DEFAULT_NAME
        self._url = DEFAULT_URL
        self._stores: list[str] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Stap 1: naam en bron."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._name = user_input[CONF_NAME].strip() or DEFAULT_NAME
            self._url = user_input[CONF_URL].strip()
            try:
                payload = await async_fetch_payload(self.hass, self._url)
            except BonusscannerError as err:
                _LOGGER.debug("Bron niet bereikbaar: %s", err)
                errors["base"] = "cannot_connect"
            else:
                self._stores = _stores_from_payload(payload)
                return await self.async_step_filters()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=self._name): str,
                    vol.Required(CONF_URL, default=self._url): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.URL)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_filters(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Stap 2: zoekwoorden, winkels en week."""
        errors: dict[str, str] = {}
        if user_input is not None:
            filters = _clean_filters(user_input)
            if not filters[CONF_KEYWORDS] and not filters[CONF_TODO_ENTITIES]:
                errors["base"] = "no_terms"
            else:
                return self.async_create_entry(
                    title=self._name,
                    data={CONF_URL: self._url},
                    options=filters,
                )

        return self.async_show_form(
            step_id="filters",
            data_schema=_filter_schema(self._stores, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(entry: BonusscannerConfigEntry) -> BonusscannerOptionsFlow:
        """Opties: filters later aanpassen."""
        return BonusscannerOptionsFlow()


class BonusscannerOptionsFlow(OptionsFlowWithReload):
    """Pas zoekwoorden, winkels en week aan."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            filters = _clean_filters(user_input)
            if not filters[CONF_KEYWORDS] and not filters[CONF_TODO_ENTITIES]:
                errors["base"] = "no_terms"
            else:
                return self.async_create_entry(data=filters)

        stores: list[str] = []
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is not None and coordinator.data is not None:
            stores = list(coordinator.data.source.available_stores)
        stores = sorted({*stores, *self.config_entry.options.get(CONF_STORES, [])})

        return self.async_show_form(
            step_id="init",
            data_schema=_filter_schema(stores, user_input or dict(self.config_entry.options)),
            errors=errors,
        )
