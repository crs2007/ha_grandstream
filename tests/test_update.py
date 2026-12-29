# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Installed and newest firmware."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnConnectionError
from custom_components.grandstream.const import DOMAIN, FIRMWARE_URL
from custom_components.grandstream.firmware import Firmware, parse_firmware_page

from .conftest import ENTRY_DATA, MAC, FakeReader, load_walk

NOTES = "https://firmware.grandstream.com/Release_Note_"


def _row(models: str, version: str, more: str = "", beta: str = "") -> str:
    """Return a row in the style of the page."""
    return (
        f'<tr style="height: 9px;"><td style="width: 9px;"><span><a href="/p">{models}</a></span></td>\n'
        f'<td><p><span><a href="https://firmware.grandstream.com/Release_X_{version}.zip">{version}</a><br>{more}'
        f"</span></p></td>\n<td>firmware.grandstream.com/x/{version.replace('.', '_')}</td><td>{beta}</td></tr>"
    )


PAGE = "<table><tr><th>Model</th><th>General Firmware</th></tr>" + "".join(
    (
        _row(
            "GWN7001/7002/7003",
            "1.0.0.12",
            f'<a href="{NOTES}GWN700x_1.0.0.12.pdf">Release Notes</a><p>Warning: Downgrading from 1.0.0.6 …</p>',
        ),
        _row("GWN7711(P)</a><br><a>GWN7710R", "1.0.7.17", beta='<a href="/beta">1.0.9.21</a><sup>BETA</sup>'),
        _row("GWN7803 Pro<br>GWN7803PL&nbsp;Pro", "1.0.17.11"),
        _row("GWN7803(P)", "1.0.17.12"),
        # The row of an old router also has the firmware of access points.
        _row("GWN7000", "1.0.9.6", f'1.0.9.13 <a href="{NOTES}GWN7600_1.0.9.13.pdf">Release Notes</a>'),
        _row("GWN7600<br>GWN7600LR<br>", "1.0.25.33", f'<a href="{NOTES}GWNAP_1.0.25.33.pdf">Release Notes</a>'),
        _row("GXP2170", "1.0.11.84"),
        "<tr><td>GWN7999</td><td>Coming soon</td></tr><tr><td>GWN7998</td></tr>",
    )
)


def test_parse_firmware_page() -> None:
    """Every spelling of the models is understood. Beta versions and other products are left out."""
    router = Firmware("1.0.0.12", f"{NOTES}GWN700x_1.0.0.12.pdf")
    access_point = Firmware("1.0.25.33", f"{NOTES}GWNAP_1.0.25.33.pdf")
    assert parse_firmware_page(PAGE) == {
        **dict.fromkeys(("GWN7001", "GWN7002", "GWN7003"), router),
        **dict.fromkeys(("GWN7711", "GWN7711P", "GWN7710R"), Firmware("1.0.7.17")),
        **dict.fromkeys(("GWN7803PRO", "GWN7803PLPRO"), Firmware("1.0.17.11")),
        **dict.fromkeys(("GWN7803", "GWN7803P"), Firmware("1.0.17.12")),
        "GWN7000": Firmware("1.0.9.6"),
        **dict.fromkeys(("GWN7600", "GWN7600LR"), access_point),
    }


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, check: bool = True) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"check_firmware": check})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


def _entity_id(hass: HomeAssistant, mac: str = MAC) -> str | None:
    return er.async_get(hass).async_get_entity_id("update", DOMAIN, f"{mac}_firmware")


def _state(hass: HomeAssistant) -> State:
    entity_id = _entity_id(hass)
    assert entity_id
    state = hass.states.get(entity_id)
    assert state
    return state


async def test_off_by_default(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """Nothing is loaded from the internet unless the user wants it, and the entity goes away with the option."""
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _entity_id(hass) is None
    assert aioclient_mock.call_count == 0

    for check in (True, False):
        hass.config_entries.async_update_entry(entry, options={"check_firmware": check})
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert (_entity_id(hass) is not None) is check


async def test_update_and_restart(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """An update is shown until the device runs it. The device tells that only after its restart."""
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    await _setup(hass, entry)
    state = _state(hass)
    assert state.state == "on"
    assert (state.attributes["installed_version"], state.attributes["latest_version"]) == ("1.0.0.1", "1.0.0.12")
    assert state.attributes["release_url"] == f"{NOTES}GWN700x_1.0.0.12.pdf"
    assert state.attributes["supported_features"] == 0  # it can't be installed from here

    # After the restart, the version is not there at first.
    firmware = f"{oids.GS_FIRMWARE}.0"
    router.values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 100
    del router.values[firmware]
    await entry.runtime_data.async_refresh()
    assert _state(hass).attributes["installed_version"] == "1.0.0.1"
    router.values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 3100
    router.values[firmware] = b"1.0.0.12"
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass).state == "off"
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
    assert device
    assert (device.name, device.model, device.sw_version) == ("Example router", "GWN7003", "1.0.0.12")


async def test_firmware_unreadable_after_restart(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """If only the firmware can't be read, the other values are still updated."""
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    await _setup(hass, entry)
    router.values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 100
    with patch.object(entry.runtime_data._backend, "async_get_firmware", side_effect=GwnConnectionError("no answer")):
        await entry.runtime_data.async_refresh()
    assert entry.runtime_data.last_update_success
    assert _state(hass).attributes["installed_version"] == "1.0.0.1"


@pytest.mark.parametrize(
    ("model", "firmware", "expected"),
    [
        (b"GWN7711P", b"1.0.7.9", "on"),  # 17 is more than 9
        (b"GWN7711P", b"1.0.7.17", "off"),
        (b"GWN7711P", b"1.0.9.21", "off"),  # a beta version is newer than the released one
        (b"GWN7803PL Pro", b"1.0.17.9", "on"),
        (b"GWN7999", b"1.0.0.1", "unknown"),
    ],
)
async def test_models(
    hass: HomeAssistant,
    router: FakeReader,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    model: bytes,
    firmware: bytes,
    expected: str,
) -> None:
    """Only a newer version for exactly this model is an update."""
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    router.values[f"{oids.GS_MODEL}.0"] = model
    router.values[f"{oids.GS_FIRMWARE}.0"] = firmware
    await _setup(hass, entry)
    assert _state(hass).state == expected


async def test_page_fails(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """The device works without the page, which is tried again. A known answer is kept."""

    async def later(**time: int) -> None:
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(**time))
        await hass.async_block_till_done(wait_background_tasks=True)

    aioclient_mock.get(FIRMWARE_URL, exc=TimeoutError())
    await _setup(hass, entry)
    assert _state(hass).state == "unknown"
    assert _state(hass).attributes["installed_version"] == "1.0.0.1"
    assert _state(hass).attributes["release_url"] == FIRMWARE_URL

    aioclient_mock.clear_requests()
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    await later(hours=1, minutes=1)
    assert _state(hass).state == "on"

    for answer in ({"status": 503}, {"text": "<html>A new design</html>"}):
        aioclient_mock.clear_requests()
        aioclient_mock.get(FIRMWARE_URL, **answer)
        await later(days=3)
        assert aioclient_mock.call_count == 1
        assert _state(hass).state == "on"


async def test_check_now(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """The button "Check for updates" of Home Assistant loads the page at once."""
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    await _setup(hass, entry)
    assert await async_setup_component(hass, "homeassistant", {})
    aioclient_mock.clear_requests()
    aioclient_mock.get(FIRMWARE_URL, text=PAGE.replace("1.0.0.12", "1.0.0.13"))
    await hass.services.async_call("homeassistant", "update_entity", {"entity_id": _entity_id(hass)}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _state(hass).attributes["latest_version"] == "1.0.0.13"


async def test_devices_share_the_page(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The page is loaded once, and tells nothing about the devices."""
    aioclient_mock.get(FIRMWARE_URL, text=PAGE)
    other_mac = "00:00:5e:00:53:02"
    readers = {host: FakeReader(load_walk("router_synthetic.snmp")) for host in ("192.0.2.1", "192.0.2.2")}
    readers["192.0.2.2"].values[f"{oids.GS_MAC}.0"] = other_mac.encode()
    with patch("custom_components.grandstream.coordinator.PysnmpReader", side_effect=lambda c: readers[c.host]):
        for host, mac in (("192.0.2.1", MAC), ("192.0.2.2", other_mac)):
            await _setup(hass, MockConfigEntry(domain=DOMAIN, unique_id=mac, data={**ENTRY_DATA, "host": host}))
    for mac in (MAC, other_mac):
        entity_id = _entity_id(hass, mac)
        assert entity_id
        state = hass.states.get(entity_id)
        assert state
        assert state.state == "on"
    assert aioclient_mock.call_count == 1
    method, url, data, _headers = aioclient_mock.mock_calls[0]
    assert (method.lower(), str(url), data) == ("get", FIRMWARE_URL, None)
