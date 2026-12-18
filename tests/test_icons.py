"""Tests voor het ophalen van winkeliconen."""

from homeassistant.core import HomeAssistant

from custom_components.bonusscanner.icons import IconManager

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h24v24H0z" fill="#0050aa"/>' + b" " * 100 + b"</svg>"
EVIL = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script>' + b" " * 100 + b"</svg>"


async def test_downloads_svg_icon(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        "https://www.lidl.nl/",
        text='<link rel="icon" type="image/svg+xml" href="/static/logo.svg">',
    )
    aioclient_mock.get("https://www.lidl.nl/static/logo.svg", content=SVG, headers={"Content-Type": "image/svg+xml"})
    aioclient_mock.get("https://www.jumbo.com/", text='<link rel="icon" href="/evil.svg">')
    aioclient_mock.get("https://www.jumbo.com/evil.svg", content=EVIL, headers={"Content-Type": "image/svg+xml"})
    aioclient_mock.get("https://www.jumbo.com/apple-touch-icon.png", status=404)
    aioclient_mock.get("https://www.jumbo.com/favicon.svg", status=404)
    aioclient_mock.get("https://www.google.com/s2/favicons?domain=jumbo.com&sz=256", status=404)
    aioclient_mock.get("https://icons.duckduckgo.com/ip3/jumbo.com.ico", status=404)

    manager = IconManager(hass)
    await manager.async_load()
    manager.stores.update({"Lidl", "Jumbo", "Onbekende winkel"})
    await manager.async_update()

    urls = manager.urls()
    assert urls["lidl"].startswith("/bonusscanner_icons/lidl.svg?v=")
    assert "jumbo" not in urls  # onveilige SVG geweigerd
    assert (manager.directory / "lidl.svg").read_bytes() == SVG

    # Tweede keer: niets opnieuw ophalen.
    calls = aioclient_mock.call_count
    await manager.async_update()
    assert aioclient_mock.call_count == calls


async def test_falls_back_to_icon_service(hass: HomeAssistant, aioclient_mock) -> None:
    import struct

    def png(width: int) -> bytes:
        return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", width, width) + b"\x00" * 200

    aioclient_mock.get("https://www.plus.nl/", status=403)
    aioclient_mock.get("https://www.plus.nl/apple-touch-icon.png", status=403)
    aioclient_mock.get("https://www.plus.nl/favicon.svg", status=403)
    aioclient_mock.get(
        "https://www.google.com/s2/favicons?domain=plus.nl&sz=256",
        content=png(16),
        headers={"Content-Type": "image/png"},
    )
    aioclient_mock.get(
        "https://icons.duckduckgo.com/ip3/plus.nl.ico",
        content=png(64),
        headers={"Content-Type": "image/png"},
    )

    manager = IconManager(hass)
    await manager.async_load()
    # Eerder mislukt met de oude methode: wordt meteen opnieuw geprobeerd.
    manager.index["plus"] = {"checked": 9_999_999_999}
    manager.stores.add("PLUS")
    await manager.async_update()
    assert manager.urls()["plus"].startswith("/bonusscanner_icons/plus.png?v=")
    assert (manager.directory / "plus.png").read_bytes() == png(64)


async def test_icon_view(hass: HomeAssistant, hass_client_no_auth) -> None:
    from homeassistant.setup import async_setup_component

    from custom_components.bonusscanner.icons import async_setup_icons

    from unittest.mock import patch

    assert await async_setup_component(hass, "http", {})
    with patch("custom_components.bonusscanner.icons.IconManager.async_update"):
        manager = await async_setup_icons(hass, ["Lidl"])
    manager.directory.mkdir(parents=True, exist_ok=True)
    (manager.directory / "lidl.svg").write_bytes(SVG)
    manager.index["lidl"] = {"file": "lidl.svg", "fetched": 1}

    client = await hass_client_no_auth()
    resp = await client.get("/api/bonusscanner/icon/lidl")
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "image/svg+xml"
    assert await resp.read() == SVG
    assert (await client.get("/api/bonusscanner/icon/jumbo")).status == 404
    assert (await client.get("/api/bonusscanner/icon/..%2Findex")).status in (400, 404)
