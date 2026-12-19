"""Meldingen bij (nieuwe) aanbiedingen voor vaste zoektermen en de boodschappenlijst."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PANEL_URL_PATH, SOURCE_FAVORITE, SOURCE_KEYWORD, SOURCE_LIST
from .matching import normalize

if TYPE_CHECKING:
    from .coordinator import BonusscannerConfigEntry, BonusscannerCoordinator

_LOGGER = logging.getLogger(__name__)

CONF_NOTIFY = "notify"
WHEN_SCHEDULE = "schedule"  # op vaste dagen en tijd
WHEN_NEW = "new"  # direct zodra er een nieuwe treffer is
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DEFAULT_NOTIFY: dict[str, Any] = {
    "enabled": False,
    "services": [],
    "when": WHEN_SCHEDULE,
    "days": ["mon"],
    "time": "08:00",
    "sources": [SOURCE_FAVORITE, SOURCE_KEYWORD, SOURCE_LIST],
    "only_new": True,
    "max_items": 10,
}


def _time(value: Any) -> str:
    text = str(value)
    try:
        hour, minute = (int(p) for p in text.split(":")[:2])
    except ValueError as err:
        raise vol.Invalid("tijd moet UU:MM zijn") from err
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise vol.Invalid("tijd moet UU:MM zijn")
    return f"{hour:02d}:{minute:02d}"


NOTIFY_SCHEMA = vol.Schema(
    {
        vol.Optional("enabled"): bool,
        vol.Optional("services"): [str],
        vol.Optional("when"): vol.In([WHEN_SCHEDULE, WHEN_NEW]),
        vol.Optional("days"): [vol.In(DAYS)],
        vol.Optional("time"): _time,
        vol.Optional("sources"): [vol.In([SOURCE_FAVORITE, SOURCE_KEYWORD, SOURCE_LIST])],
        vol.Optional("only_new"): bool,
        vol.Optional("max_items"): vol.All(int, vol.Range(min=1, max=50)),
    }
)


def notify_settings(options: dict[str, Any]) -> dict[str, Any]:
    """Meldingsinstellingen met standaardwaarden."""
    return {**DEFAULT_NOTIFY, **(options.get(CONF_NOTIFY) or {})}


def hit_key(hit: dict[str, Any]) -> str:
    """Herkenbare sleutel per aanbieding (per actieperiode)."""
    return "|".join(
        (normalize(hit.get("store") or ""), normalize(hit.get("title") or ""), str(hit.get("valid_until") or hit.get("week") or ""))
    )


def _discount(hit: dict[str, Any]) -> float:
    for key in ("effective_pct", "discount_pct"):
        value = hit.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return 0.0


def _euro(value: Any) -> str:
    return f"€ {value:.2f}".replace(".", ",") if isinstance(value, (int, float)) else ""


def format_line(hit: dict[str, Any]) -> str:
    parts = [hit.get("deal_text") or "", _euro(hit.get("price_now"))]
    until = hit.get("valid_until")
    if until:
        try:
            parts.append("t/m " + dt_util.parse_date(str(until)[:10]).strftime("%d-%m"))
        except (TypeError, ValueError, AttributeError):
            pass
    detail = ", ".join(p for p in parts if p)
    if hit.get("source") == SOURCE_FAVORITE:
        prefix = "⭐ Topdeal: " if hit.get("top") else "⭐ "
    else:
        prefix = "🛒 " if hit.get("source") == SOURCE_LIST else ""
    return f"{prefix}{hit.get('title')} ({hit.get('store')}){': ' + detail if detail else ''}"


def build_message(hits: list[dict[str, Any]], max_items: int, only_new: bool) -> tuple[str, str]:
    count = len(hits)
    noun = "aanbieding" if count == 1 else "aanbiedingen"
    title = f"BonusScanner: {count} {'nieuwe ' if only_new else ''}{noun}"
    lines = [format_line(h) for h in hits[:max_items]]
    if count > max_items:
        lines.append(f"… en nog {count - max_items} in BonusScanner")
    return title, "\n".join(lines)


class BonusscannerNotifier:
    """Verstuurt meldingen volgens de instellingen in het paneel."""

    def __init__(self, hass: HomeAssistant, entry: BonusscannerConfigEntry, coordinator: BonusscannerCoordinator) -> None:
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.notified.{entry.entry_id}")
        self._seen: set[str] = set()
        self._initialized = False
        self.last_sent: str | None = None
        self._unsubs: list[Callable[[], None]] = []

    @property
    def settings(self) -> dict[str, Any]:
        return notify_settings(self.entry.options)

    async def async_start(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self._seen = set(stored.get("seen", []))
            self.last_sent = stored.get("last_sent")
            self._initialized = True
        self.async_setup_triggers()

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    @callback
    def async_setup_triggers(self) -> None:
        """(Her)start de tijd- en updatetriggers na gewijzigde instellingen."""
        self.async_stop()
        settings = self.settings
        if not settings["enabled"]:
            return
        if settings["when"] == WHEN_SCHEDULE:
            hour, minute = (int(p) for p in settings["time"].split(":"))
            self._unsubs.append(
                async_track_time_change(self.hass, self._on_time, hour=hour, minute=minute, second=0)
            )
        else:
            self._unsubs.append(self.coordinator.async_add_listener(self._on_update))
            if not self._initialized:
                # Eerste keer: wat er nu al is niet melden, alleen wat er straks bijkomt.
                self._remember(self._hits())

    @callback
    def _on_time(self, now: Any) -> None:
        if DAYS[dt_util.as_local(now).weekday()] in self.settings["days"]:
            self.hass.async_create_task(self.async_send(), eager_start=True)

    @callback
    def _on_update(self) -> None:
        if self.coordinator.last_update_success and self.coordinator.data:
            self.hass.async_create_task(self.async_send(), eager_start=True)

    def _hits(self) -> list[dict[str, Any]]:
        data = self.coordinator.data
        if data is None:
            return []
        sources = self.settings["sources"]
        favorites = [
            h for h in data.favorite_hits if h.get("meets") and h.get("notify", True)
        ]
        hits = [
            *(favorites if SOURCE_FAVORITE in sources else []),
            *(data.list_hits if SOURCE_LIST in sources else []),
            *(data.keyword_hits if SOURCE_KEYWORD in sources else []),
        ]
        unique: dict[str, dict[str, Any]] = {}
        for hit in hits:
            unique.setdefault(hit_key(hit), hit)
        return sorted(
            unique.values(),
            key=lambda h: (
                h.get("source") != SOURCE_FAVORITE,
                not h.get("top"),
                -_discount(h),
                h.get("store") or "",
                h.get("title") or "",
            ),
        )

    def _remember(self, hits: list[dict[str, Any]]) -> None:
        # Alleen huidige aanbiedingen onthouden; oude acties vallen vanzelf weg.
        self._seen = {hit_key(h) for h in hits}
        self._initialized = True
        self.hass.async_create_task(self._async_save(), eager_start=False)

    async def _async_save(self) -> None:
        await self._store.async_save({"seen": sorted(self._seen), "last_sent": self.last_sent})

    async def async_send(self, test: bool = False) -> int:
        """Stuur een melding. Geeft het aantal gemelde aanbiedingen terug."""
        settings = self.settings
        hits = self._hits()
        only_new = settings["only_new"] or settings["when"] == WHEN_NEW
        to_send = [h for h in hits if hit_key(h) not in self._seen] if only_new and not test else hits
        if not to_send:
            if test:
                await self._async_notify(settings["services"], "BonusScanner", "Test: er zijn nu geen aanbiedingen voor je zoektermen of lijst.")
            return 0
        title, message = build_message(to_send, settings["max_items"], only_new and not test)
        if test:
            title = f"Test – {title}"
        await self._async_notify(settings["services"], title, message)
        self.last_sent = dt_util.now().isoformat(timespec="minutes")
        if not test:
            self._remember(hits)
        else:
            self.hass.async_create_task(self._async_save(), eager_start=False)
        return len(to_send)

    async def _async_notify(self, services: list[str], title: str, message: str) -> None:
        if not services:
            raise HomeAssistantError("Kies eerst een apparaat of meldingsdienst")
        data = {"url": f"/{PANEL_URL_PATH}", "clickAction": f"/{PANEL_URL_PATH}", "tag": "bonusscanner"}
        errors: list[str] = []
        for service in services:
            if not self.hass.services.has_service("notify", service):
                errors.append(f"notify.{service} bestaat niet")
                continue
            payload = {"title": title, "message": message}
            try:
                await self.hass.services.async_call("notify", service, {**payload, "data": data}, blocking=True)
            except (HomeAssistantError, vol.Invalid):
                # Niet elke meldingsdienst kent 'data' (link bij aantikken).
                try:
                    await self.hass.services.async_call("notify", service, payload, blocking=True)
                except (HomeAssistantError, vol.Invalid) as err:
                    errors.append(f"notify.{service}: {err}")
        if errors:
            _LOGGER.warning("BonusScanner-melding niet overal verstuurd: %s", "; ".join(errors))
            if len(errors) == len(services):
                raise HomeAssistantError("; ".join(errors))
