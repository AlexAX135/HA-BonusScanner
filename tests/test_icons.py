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
