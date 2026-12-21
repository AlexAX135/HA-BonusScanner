"""Bonnetje scannen in Home Assistant: upload, AI Task en bevestigen."""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING, Any
import uuid

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .receipts import INSTRUCTIONS, candidates, open_records, parse_ai_result, propose, prune_receipts, undo_receipt

if TYPE_CHECKING:
    from .coordinator import BonusscannerCoordinator

_LOGGER = logging.getLogger(__name__)

CONF_RECEIPTS = "receipts"
RECEIPT_URL = f"/api/{DOMAIN}/receipt"
SUBDIR = Path(DOMAIN) / "bonnen"
MAX_IMAGE = 15 * 1024 * 1024


# AITaskEntityFeature: GENERATE_DATA = 1, SUPPORT_ATTACHMENTS = 2
_READS_PHOTOS = 1 | 2

NO_AI_TASK = (
    "Geen AI Task gevonden die foto's kan lezen. Voeg een AI-integratie toe, bijvoorbeeld "
    "Google Generative AI (gratis tier), en kies die in BonusScanner bij Instellingen → Bonnetje scannen."
)


def ai_task_entities(hass: HomeAssistant) -> list[str]:
    """AI Task-entiteiten die data kunnen maken uit een foto."""
    return sorted(
        s.entity_id
        for s in hass.states.async_all("ai_task")
        if (int(s.attributes.get("supported_features") or 0) & _READS_PHOTOS) == _READS_PHOTOS
    )


def preferred_ai_task(hass: HomeAssistant) -> str | None:
    """De AI Task die bij Instellingen → Systeem → AI Task is gekozen."""
    try:
        from homeassistant.components.ai_task.const import DATA_PREFERENCES  # noqa: PLC0415

        return hass.data[DATA_PREFERENCES].gen_data_entity_id
    except (ImportError, KeyError, AttributeError):
        return None


def resolve_ai_task(hass: HomeAssistant, configured: str | None) -> str | None:
    """Gekozen entiteit, anders die van Home Assistant, anders de eerste die foto's leest."""
    capable = ai_task_entities(hass)
    for candidate in (configured, preferred_ai_task(hass)):
        if candidate and candidate in capable:
            return candidate
    return capable[0] if capable else None


def _media_dir(hass: HomeAssistant) -> tuple[str, Path]:
    if not hass.config.media_dirs:
        raise HomeAssistantError("Home Assistant heeft geen mediamap om de foto in op te slaan")
    key, path = next(iter(hass.config.media_dirs.items()))
    return key, Path(path)


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _unlink(paths: list[Path]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


async def _async_generate(hass: HomeAssistant, **kwargs: Any) -> Any:
    """AI Task aanroepen (pas importeren als die er is)."""
    from homeassistant.components.ai_task import async_generate_data  # noqa: PLC0415

    return await async_generate_data(hass, **kwargs)


async def async_scan_receipt(
    hass: HomeAssistant, coordinator: BonusscannerCoordinator, content: bytes, content_type: str
) -> dict[str, Any]:
    """Sla de foto op, laat de AI Task hem lezen en stel koppelingen voor."""
    configured = (coordinator.config_entry.options.get(CONF_RECEIPTS) or {}).get("ai_task_entity") or None
    entity_id = resolve_ai_task(hass, configured) if "ai_task" in hass.config.components else None
    if entity_id is None:
        raise HomeAssistantError(NO_AI_TASK)
    key, root = _media_dir(hass)
    receipt_id = uuid.uuid4().hex[:12]
    ext = mimetypes.guess_extension(content_type or "", strict=False) or ".jpg"
    relative = SUBDIR / f"{receipt_id}{ext}"
    await hass.async_add_executor_job(_write, root / relative, content)
    media_id = f"media-source://media_source/{key}/{relative.as_posix()}"

    try:
        result = await _async_generate(
            hass,
            task_name="BonusScanner kassabon",
            entity_id=entity_id,
            instructions=INSTRUCTIONS,
            attachments=[{"media_content_id": media_id, "media_content_type": content_type or "image/jpeg"}],
        )
        parsed = parse_ai_result(result.data)
    except (ValueError, HomeAssistantError) as err:
        await hass.async_add_executor_job(_unlink, [root / relative])
        raise HomeAssistantError(f"Bon niet gelezen: {err}") from err

    today = dt_util.now().date()
    receipt = {
        "id": receipt_id,
        "created": dt_util.now().isoformat(timespec="seconds"),
        "file": relative.as_posix(),
        "status": "pending",
        **parsed,
    }
    # Nog open items op je lijsten: die kun je met de bon meteen afvinken.
    opened = open_records(await coordinator.async_list_items())
    receipt["open_items"] = [{k: r[k] for k in ("todo_entity", "uid", "item")} for r in opened]
    receipt["proposal"] = propose(receipt, candidates(coordinator.storage.savings, parsed["date"], today) + opened)
    storage = coordinator.storage
    storage.receipts.append(receipt)
    old = prune_receipts(storage.receipts, today)
    if old:
        await hass.async_add_executor_job(_unlink, [root / r["file"] for r in old if r.get("file")])
    storage.async_schedule_save()
    return receipt


async def async_delete_receipt(
    hass: HomeAssistant, coordinator: BonusscannerCoordinator, receipt_id: str
) -> dict[str, int] | None:
    """Bon en foto weggooien. Was de bon al bevestigd, dan gaan zijn bedragen en prijzen terug."""
    storage = coordinator.storage
    receipt = next((r for r in storage.receipts if r["id"] == receipt_id), None)
    if receipt is None:
        return None
    result = {"removed": 0, "restored": 0}
    if receipt.get("status") == "confirmed":
        result = undo_receipt(receipt, storage.savings, storage.prices, storage.paid)
    storage.receipts.remove(receipt)
    if receipt.get("file") and hass.config.media_dirs:
        _, root = _media_dir(hass)
        await hass.async_add_executor_job(_unlink, [root / receipt["file"]])
    storage.async_schedule_save()
    coordinator.async_update_listeners()
    return result


def receipt_payload(coordinator: BonusscannerCoordinator) -> list[dict[str, Any]]:
    """Laatste bonnen voor het paneel, met per open bon de items die erbij kunnen horen."""
    today = dt_util.now().date()
    out = []
    for receipt in sorted(coordinator.storage.receipts, key=lambda r: r.get("created", ""), reverse=True)[:10]:
        item = {k: v for k, v in receipt.items() if k != "file"}
        if receipt.get("status") == "pending":
            item["candidates"] = [
                {k: r.get(k) for k in ("uid", "todo_entity", "item", "store", "date", "amount", "estimate", "deal_text")}
                for r in candidates(coordinator.storage.savings, receipt.get("date"), today)
            ] + [{**r, "open": True} for r in receipt.get("open_items") or []]
        out.append(item)
    return out


class ReceiptUploadView(HomeAssistantView):
    """POST multipart: file (foto) en optioneel entry_id."""

    url = RECEIPT_URL
    name = f"api:{DOMAIN}:receipt"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        data = await request.post()
        upload = data.get("file")
        if upload is None or not hasattr(upload, "file"):
            return self.json_message("Geen foto meegestuurd", 400)
        content = upload.file.read(MAX_IMAGE + 1)
        if len(content) > MAX_IMAGE:
            return self.json_message("Foto is te groot (max. 15 MB)", 413)
        if not (upload.content_type or "").startswith("image/"):
            return self.json_message("Alleen foto's", 415)
        entries = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED and (not data.get("entry_id") or e.entry_id == data.get("entry_id"))
        ]
        if not entries:
            return self.json_message("Integratie niet gevonden of niet geladen", 404)
        coordinator = entries[0].runtime_data
        try:
            receipt = await async_scan_receipt(hass, coordinator, content, upload.content_type)
        except HomeAssistantError as err:
            return self.json_message(str(err), 422)
        return self.json({"receipt": receipt, "receipts": receipt_payload(coordinator)})
