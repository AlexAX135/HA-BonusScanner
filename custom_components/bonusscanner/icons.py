"""Winkeliconen: haalt het officiële icoon van de website van elke winkel op.

De integratie levert zelf (bijna) geen logo's mee. In plaats daarvan downloadt je
eigen Home Assistant één keer per week het grootste icoon dat een winkel op de eigen
website aanbiedt (bij voorkeur SVG, anders apple-touch-icon/PNG) en serveert het lokaal.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from html.parser import HTMLParser
import json
import logging
from pathlib import Path
import re
import time
from typing import Any
import struct
from urllib.parse import urljoin, urlparse

import aiohttp
from aiohttp import web

from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, ICONS_URL, STORE_SITES

_LOGGER = logging.getLogger(__name__)

DATA_ICONS = f"{DOMAIN}_icons"
REFRESH_AFTER = 7 * 24 * 3600
RETRY_FAILED_AFTER = 24 * 3600
MAX_BYTES = 1_000_000
MIN_PIXELS = 32
# Verhoog bij een betere zoekmethode: eerder mislukte winkels worden dan meteen opnieuw geprobeerd.
INDEX_VERSION = 3
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,image/svg+xml,image/*;q=0.9,*/*;q=0.8",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
_UNSAFE_SVG = re.compile(rb"<script|\son\w+\s*=|javascript:|<foreignObject", re.IGNORECASE)
_SLUG = re.compile(r"[^0-9a-z]+")

EXTENSIONS = {
    "image/svg+xml": "svg",
    "image/png": "png",
    "image/x-icon": "ico",
    "image/vnd.microsoft.icon": "ico",
    "image/webp": "webp",
    "image/jpeg": "jpg",
}


def bitmap_size(content: bytes) -> int | None:
    """Breedte van een PNG of ICO (grootste plaatje), anders None."""
    if content[:8] == b"\x89PNG\r\n\x1a\n" and len(content) >= 24:
        return struct.unpack(">I", content[16:20])[0]
    if content[:4] == b"\x00\x00\x01\x00" and len(content) >= 6:
        count = struct.unpack("<H", content[4:6])[0]
        widths = [content[6 + 16 * i] or 256 for i in range(count) if len(content) >= 7 + 16 * i]
        return max(widths, default=None)
    return None


def fallback_icon_urls(site: str) -> list[str]:
    """Iconendiensten voor sites die hun icoon niet aan ons geven (bijv. door botbescherming)."""
    host = urlparse(site).hostname or ""
    bare = host.removeprefix("www.")
    return [
        f"https://www.google.com/s2/favicons?domain={bare}&sz=256",
        f"https://icons.duckduckgo.com/ip3/{bare}.ico",
    ]


def store_slug(name: str) -> str:
    """Zelfde slug als het paneel: 'Gall & Gall' -> 'gall_gall'."""
    return _SLUG.sub("_", name.casefold()).strip("_")


class _IconLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link":
            return
        data = {k.lower(): (v or "") for k, v in attrs}
        rel = data.get("rel", "").lower().split()
        if "icon" in rel or "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
            if "mask-icon" not in rel and data.get("href"):
                self.links.append(data)


def icon_candidates(html: str, base_url: str) -> list[str]:
    """Kandidaat-URL's, beste eerst: SVG, dan het grootste bitmap-icoon."""
    parser = _IconLinkParser()
    try:
        parser.feed(html)
    except Exception:  # noqa: BLE001 - kapotte HTML is geen reden om te stoppen
        pass

    def score(link: dict[str, str]) -> int:
        href = link["href"].lower()
        if link.get("type") == "image/svg+xml" or href.split("?")[0].endswith(".svg"):
            return 100_000
        sizes = [int(n) for n in re.findall(r"(\d+)x\d+", link.get("sizes", ""))]
        if sizes:
            return max(sizes)
        if "apple-touch-icon" in link.get("rel", ""):
            return 180
        return 16

    ranked = sorted(parser.links, key=score, reverse=True)
    urls = [urljoin(base_url, link["href"]) for link in ranked]
    urls += [urljoin(base_url, "/apple-touch-icon.png"), urljoin(base_url, "/favicon.svg")]
    seen: dict[str, None] = {}
    for url in urls:
        if url.startswith(("http://", "https://")):
            seen.setdefault(url, None)
    return list(seen)


class IconManager:
    """Houdt de gedownloade iconen bij."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.directory = Path(hass.config.path(DOMAIN, "icons"))
        self.index: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self.stores: set[str] = set()

    @property
    def _index_file(self) -> Path:
        return self.directory / "index.json"

    def _load_index(self) -> dict[str, dict[str, Any]]:
        self.directory.mkdir(parents=True, exist_ok=True)
        try:
            return json.loads(self._index_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, filename: str | None, content: bytes | None) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if filename and content is not None:
            for old in self.directory.glob(f"{filename.rsplit('.', 1)[0]}.*"):
                if old.name != filename and old.name != "index.json":
                    old.unlink(missing_ok=True)
            (self.directory / filename).write_bytes(content)
        self._index_file.write_text(json.dumps(self.index, indent=1), encoding="utf-8")

    async def async_load(self) -> None:
        self.index = await self.hass.async_add_executor_job(self._load_index)

    @callback
    def urls(self) -> dict[str, str]:
        """Slug -> lokale URL van het icoon."""
        return {
            slug: f"{ICONS_URL}/{info['file']}?v={int(info.get('fetched', 0))}"
            for slug, info in self.index.items()
            if info.get("file")
        }

    async def _async_fetch_icon(self, site: str) -> tuple[bytes, str] | None:
        session = async_get_clientsession(self.hass)
        html, base = "", site
        try:
            async with asyncio.timeout(20), session.get(site, headers=HEADERS) as resp:
                if resp.status == 200:
                    html = await resp.text(errors="replace")
                    base = str(resp.url)
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Homepage %s niet bereikbaar: %s", site, err)

        small: tuple[bytes, str] | None = None
        for url in [*icon_candidates(html, base), *fallback_icon_urls(site)]:
            try:
                async with asyncio.timeout(20), session.get(url, headers=HEADERS) as resp:
                    if resp.status != 200:
                        continue
                    content_type = (
                        resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
                    )
                    content = b""
                    async for chunk in resp.content.iter_chunked(65536):
                        content += chunk
                        if len(content) > MAX_BYTES:
                            break
            except (aiohttp.ClientError, TimeoutError):
                continue
            if len(content) > MAX_BYTES or len(content) < 100:
                continue
            if content_type not in EXTENSIONS:
                if url.split("?")[0].lower().endswith(".svg") and content.lstrip().startswith(b"<"):
                    content_type = "image/svg+xml"
                else:
                    continue
            if content_type == "image/svg+xml" and (
                b"<svg" not in content[:2048].lower() or _UNSAFE_SVG.search(content)
            ):
                continue
            if content_type != "image/svg+xml":
                width = bitmap_size(content)
                if width is not None and width < MIN_PIXELS:
                    # Klein icoon alleen bewaren als niets beters gevonden wordt.
                    if small is None and width >= 16:
                        small = (content, EXTENSIONS[content_type])
                    continue
            return content, EXTENSIONS[content_type]
        return small

    async def async_update(self, force: bool = False, retry_failed: bool = False) -> None:
        """Haal ontbrekende of verouderde iconen op."""
        async with self._lock:
            now = time.time()
            changed = False
            for store in sorted(self.stores):
                site = STORE_SITES.get(store.casefold())
                if not site:
                    continue
                slug = store_slug(store)
                info = self.index.get(slug, {})
                age = now - info.get("checked", 0)
                missing = not info.get("file")
                outdated_method = missing and info.get("v") != INDEX_VERSION
                if (
                    not force
                    and not outdated_method
                    and not (retry_failed and missing)
                    and age < (RETRY_FAILED_AFTER if missing else REFRESH_AFTER)
                ):
                    continue
                result = await self._async_fetch_icon(site)
                if result is None:
                    _LOGGER.debug("Geen bruikbaar icoon gevonden voor %s", store)
                    info = {**info, "checked": now, "v": INDEX_VERSION}
                    filename = None
                    content = None
                else:
                    content, ext = result
                    filename = f"{slug}.{ext}"
                    info = {
                        "file": filename,
                        "fetched": now,
                        "checked": now,
                        "site": site,
                        "v": INDEX_VERSION,
                    }
                self.index[slug] = info
                await self.hass.async_add_executor_job(self._save, filename, content)
                changed = True
            if changed:
                _LOGGER.debug("Winkeliconen bijgewerkt: %s", list(self.urls()))


CONTENT_TYPES = {"svg": "image/svg+xml", "png": "image/png", "ico": "image/x-icon", "webp": "image/webp", "jpg": "image/jpeg"}


class IconView(HomeAssistantView):
    """Vaste URL per winkel (/api/bonusscanner/icon/<slug>), ongeacht het bestandstype.

    Zo kunnen paneel en dashboardkaart het icoon altijd vinden, ook als hun
    gegevens van vóór de download zijn. Zonder login, net als andere afbeeldingen.
    """

    url = "/api/bonusscanner/icon/{slug}"
    name = "api:bonusscanner:icon"
    requires_auth = False

    def __init__(self, manager: IconManager) -> None:
        self.manager = manager

    async def get(self, request: web.Request, slug: str) -> web.StreamResponse:
        info = self.manager.index.get(slug) if _SLUG_OK.fullmatch(slug) else None
        filename = info.get("file") if info else None
        if not filename:
            return web.Response(status=404)
        path = self.manager.directory / filename
        ext = filename.rsplit(".", 1)[-1]
        return web.FileResponse(
            path,
            headers={"Content-Type": CONTENT_TYPES.get(ext, "application/octet-stream"), "Cache-Control": "max-age=3600"},
        )


_SLUG_OK = re.compile(r"[0-9a-z_]{1,40}")


async def async_setup_icons(hass: HomeAssistant, stores: list[str]) -> IconManager:
    """Start (één keer) de iconenbeheerder en voeg winkels toe."""
    manager: IconManager | None = hass.data.get(DATA_ICONS)
    if manager is None:
        manager = IconManager(hass)
        hass.data[DATA_ICONS] = manager
        await manager.async_load()
        await hass.http.async_register_static_paths(
            [StaticPathConfig(ICONS_URL, str(manager.directory), cache_headers=False)]
        )
        hass.http.register_view(IconView(manager))
        async_track_time_interval(
            hass,
            lambda _now: hass.async_create_background_task(
                manager.async_update(), f"{DOMAIN}_icons"
            ),
            timedelta(hours=12),
            cancel_on_shutdown=True,
        )
    manager.stores.update(stores)
    hass.async_create_background_task(manager.async_update(), f"{DOMAIN}_icons")
    return manager


@callback
def async_icon_urls(hass: HomeAssistant) -> dict[str, str]:
    manager: IconManager | None = hass.data.get(DATA_ICONS)
    return manager.urls() if manager else {}


async def async_retry_missing_icons(hass: HomeAssistant) -> None:
    """Probeer ontbrekende iconen direct opnieuw (knop Vernieuwen)."""
    manager: IconManager | None = hass.data.get(DATA_ICONS)
    if manager is not None:
        await manager.async_update(retry_failed=True)
