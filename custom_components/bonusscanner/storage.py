"""Lokale opslag: historie van favorieten, bespaarteller en geleerde keuzes."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .matching import normalize

STORAGE_VERSION = 1
SAVE_DELAY = 10


class BonusscannerStorage:
    """Eén bestand per entry in .storage/, met uitgesteld opslaan."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.data.{entry_id}")
        # favoriet-id -> lijst acties
        self.history: dict[str, list[dict[str, Any]]] = {}
        self.savings: list[dict[str, Any]] = []
        # zoekterm -> {actiesleutel: True (klopt) / False (hoort er niet bij)}
        self.feedback: dict[str, dict[str, bool]] = {}
        # zoekterm -> titel van de actie, om in het paneel te tonen
        self.feedback_titles: dict[str, str] = {}
        # item -> laatst ingevulde normale prijs per stuk
        self.prices: dict[str, float] = {}
        # favoriet-id -> laatst betaalde prijs per stuk van een bon {price, date, store, line}
        self.paid: dict[str, dict[str, Any]] = {}
        # acties waarvoor al een event/melding van een favoriet is geweest
        self.favorite_seen: list[str] | None = None
        # gescande kassabonnen (laatste 30 dagen)
        self.receipts: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.history = data.get("history", {})
        self.savings = data.get("savings", [])
        self.feedback = data.get("feedback", {})
        self.feedback_titles = data.get("feedback_titles", {})
        self.prices = data.get("prices", {})
        self.paid = data.get("paid", {})
        self.favorite_seen = data.get("favorite_seen")
        self.receipts = data.get("receipts", [])

    def _data(self) -> dict[str, Any]:
        return {
            "history": self.history,
            "savings": self.savings,
            "feedback": self.feedback,
            "feedback_titles": self.feedback_titles,
            "prices": self.prices,
            "paid": self.paid,
            "favorite_seen": self.favorite_seen,
            "receipts": self.receipts,
        }

    def async_schedule_save(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY)

    async def async_save_now(self) -> None:
        await self._store.async_save(self._data())

    def set_feedback(self, term: str, deal_key: str, value: bool | None, title: str | None = None) -> None:
        term = normalize(term)
        choices = self.feedback.setdefault(term, {})
        if value is None:
            choices.pop(deal_key, None)
            self.feedback_titles.pop(f"{term}|{deal_key}", None)
            if not choices:
                self.feedback.pop(term, None)
        else:
            choices[deal_key] = value
            if title:
                self.feedback_titles[f"{term}|{deal_key}"] = title
        self.async_schedule_save()

    def feedback_list(self) -> list[dict[str, Any]]:
        return [
            {
                "term": term,
                "deal_key": key,
                "value": value,
                "title": self.feedback_titles.get(f"{term}|{key}", key),
            }
            for term, choices in sorted(self.feedback.items())
            for key, value in choices.items()
        ]
