# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Setup, repair, address change and options."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_DHCP, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnAuthError, GwnConnectionError
from custom_components.grandstream.backends.snmp import SnmpConfig
from custom_components.grandstream.const import DOMAIN

from .conftest import ENTRY_DATA, MAC, FakeReader

ADDRESS = {"host": "192.0.2.1", "port": 161}
HOST = {**ADDRESS, "sign_in": "community"}
HOST_V3 = {**ADDRESS, "sign_in": "user"}
COMMUNITY = {"community": "example-secret"}
USER = {
    "username": "reader",
    "auth_protocol": "sha",
    "auth_key": "example-key",
    "priv_protocol": "aes",
    "priv_key": "example-key",
}


async def _start(hass: HomeAssistant, host: dict[str, Any]) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "user")
    return await hass.config_entries.flow.async_configure(result["flow_id"], host)


async def _send(hass: HomeAssistant, result: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def test_community(hass: HomeAssistant, router: FakeReader) -> None:
    """SNMP v2c needs an address and a community."""
    result = await _start(hass, HOST)
    assert result["step_id"] == "community"
    result = await _send(hass, result, COMMUNITY)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert (result["title"], result["result"].unique_id) == ("Example router", MAC)
    assert result["data"] == ENTRY_DATA


async def test_write_community(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """A device with a separate write community gets both, and leaving it empty later removes it."""
    entry.add_to_hass(hass)
    for extra in ({"write_community": "example-writer"}, {}):
        with patch("custom_components.grandstream.coordinator.PysnmpReader", return_value=router) as reader:
            result = await _send(hass, await entry.start_reconfigure_flow(hass), HOST)
            result = await _send(hass, result, {**COMMUNITY, **extra})
        assert result["reason"] == "reconfigure_successful"
        assert entry.data == {**ENTRY_DATA, **extra}
        assert reader.call_args.args[0].write_community == extra.get("write_community", "")


async def test_community_falls_back_to_v1(hass: HomeAssistant, router: FakeReader) -> None:
    """A device that is silent on v2c is tried with v1, and that version is saved."""
    silent = FakeReader({})
    silent.error = GwnConnectionError("x")
    versions = []

    def reader(config: SnmpConfig) -> FakeReader:
        versions.append(config.version)
        return silent if config.version == "2c" else router

    with patch("custom_components.grandstream.coordinator.PysnmpReader", side_effect=reader):
        result = await _send(hass, await _start(hass, HOST), COMMUNITY)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**ENTRY_DATA, "snmp_version": "1"}
    assert versions[:2] == ["2c", "1"]
    assert silent.closed == 1


async def test_v3_is_tried_once(hass: HomeAssistant, router: FakeReader) -> None:
    """A user and keys only work with v3, so nothing else is tried."""
    router.error = GwnConnectionError("x")
    result = await _send(hass, await _start(hass, HOST_V3), USER)
    assert result["errors"] == {"base": "cannot_connect"}
    assert router.closed == 1


@pytest.mark.parametrize(("version", "method"), [("1", "community"), ("2c", "community"), ("3", "user")])
async def test_reconfigure_suggests_sign_in(hass: HomeAssistant, router: FakeReader, version: str, method: str) -> None:
    """Changing a device starts with the way it signs in now."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={**ADDRESS, "snmp_version": version})
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    suggested = {str(key): (key.description or {}).get("suggested_value") for key in result["data_schema"].schema}
    assert suggested["sign_in"] == method


async def test_v3(hass: HomeAssistant, router: FakeReader) -> None:
    """SNMP v3 needs a user."""
    result = await _start(hass, HOST_V3)
    assert result["step_id"] == "credentials"
    result = await _send(hass, result, USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**ADDRESS, "snmp_version": "3", **USER}


@pytest.mark.parametrize(
    ("change", "errors"),
    [
        ({"auth_key": "short"}, {"auth_key": "key_too_short"}),
        ({"priv_key": "short"}, {"priv_key": "key_too_short"}),
        ({"auth_protocol": "none"}, {"priv_protocol": "privacy_needs_auth"}),
    ],
)
async def test_v3_checks(
    hass: HomeAssistant, router: FakeReader, change: dict[str, str], errors: dict[str, str]
) -> None:
    """Impossible settings are explained before the device is asked."""
    result = await _start(hass, HOST_V3)
    result = await _send(hass, result, {**USER, **change})
    assert result["errors"] == errors


@pytest.mark.parametrize(
    ("error", "message", "attempts"),
    [
        (GwnConnectionError("x"), "cannot_connect_community", 2),
        (GwnAuthError("x"), "invalid_auth", 1),
        (RuntimeError("x"), "unknown", 1),
    ],
)
async def test_errors_can_be_corrected(
    hass: HomeAssistant, router: FakeReader, error: Exception, message: str, attempts: int
) -> None:
    """The form stays open after an error and works afterwards."""
    router.error = error  # type: ignore[assignment]
    result = await _send(hass, await _start(hass, HOST), COMMUNITY)
    assert result["errors"] == {"base": message}
    assert router.closed == attempts  # only silence is worth trying the other version
    router.error = None
    result = await _send(hass, result, COMMUNITY)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_other_brand(hass: HomeAssistant, router: FakeReader) -> None:
    """A device of another brand is refused."""
    router.values = {f"{oids.SYS_DESCR}.0": b"Some printer"}
    result = await _send(hass, await _start(hass, HOST), COMMUNITY)
    assert result["errors"] == {"base": "unsupported_device"}


async def test_already_configured(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """A device is only added once; its address is updated."""
    entry.add_to_hass(hass)
    result = await _send(hass, await _start(hass, {**HOST, "host": "192.0.2.9"}), COMMUNITY)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "already_configured")
    assert entry.data["host"] == "192.0.2.9"


async def test_reauth(hass: HomeAssistant, router: FakeReader) -> None:
    """New keys replace the old ones, which are never shown."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={**ADDRESS, "snmp_version": "3", **USER})
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "credentials"
    suggested = {str(key): (key.description or {}).get("suggested_value") for key in result["data_schema"].schema}
    assert suggested["username"] == "reader"
    assert suggested["auth_key"] is None

    result = await _send(hass, result, {**USER, "auth_key": "another-key"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "reauth_successful")
    assert entry.data["auth_key"] == "another-key"


async def test_reconfigure(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Address and sign-in can change, and the old secret is removed."""
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await _send(hass, result, {"host": "192.0.2.5", "port": 1161, "sign_in": "user"})
    result = await _send(hass, result, USER)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "reconfigure_successful")
    assert entry.data == {"host": "192.0.2.5", "port": 1161, "snmp_version": "3", **USER}


async def test_reconfigure_other_device(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """An entry can't be pointed at another device."""
    entry.add_to_hass(hass)
    router.values[f"{oids.GS_MAC}.0"] = b"00:00:5E:00:53:99"
    result = await _send(hass, await entry.start_reconfigure_flow(hass), HOST)
    result = await _send(hass, result, COMMUNITY)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "wrong_device")


@pytest.mark.parametrize(
    ("mac", "reason", "host"),
    [("00005e005301", "already_configured", "192.0.2.7"), ("00005e005377", "not_supported", "192.0.2.1")],
)
async def test_dhcp(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, mac: str, reason: str, host: str
) -> None:
    """A known device is followed to its new address."""
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_DHCP},
        data=DhcpServiceInfo(ip="192.0.2.7", hostname="router", macaddress=mac),
    )
    await hass.async_block_till_done()
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, reason)
    assert entry.data["host"] == host


async def test_options(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """The interval can be changed and is used at once."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch("custom_components.grandstream.coordinator._LOGGER"):
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"scan_interval": 60})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.update_interval.total_seconds() == 60
    assert entry.options["check_firmware"] is False  # nothing is loaded from the internet unless chosen


async def test_options_web_page(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """The link to the device can be changed and reset. An incomplete address, which breaks the setup, is refused."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def link() -> str | None:
        device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
        assert device
        return device.configuration_url

    assert link() == "http://192.0.2.1/"
    result = await hass.config_entries.options.async_init(entry.entry_id)
    for wrong in (
        "192.0.2.1",
        "switch.example:8443",
        "https://",
        "ftp://192.0.2.1",
        "http://[2001:db8::1",
        "http://a:b",
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"scan_interval": 60, "url": wrong}
        )
        assert (result["type"], result["errors"]) == (FlowResultType.FORM, {"url": "invalid_url"}), wrong
    await _send_options(hass, result, {"scan_interval": 60, "url": " https://192.0.2.1:8443 "})
    assert entry.options["url"] == "https://192.0.2.1:8443"
    assert link() == "https://192.0.2.1:8443"

    result = await hass.config_entries.options.async_init(entry.entry_id)
    await _send_options(hass, result, {"scan_interval": 60})
    assert "url" not in entry.options
    assert link() == "http://192.0.2.1/"


async def _send_options(hass: HomeAssistant, result: Any, data: dict[str, Any]) -> None:
    result = await hass.config_entries.options.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def _offered(result: Any) -> list[dict[str, str]] | None:
    for field, selector in result["data_schema"].schema.items():
        if field == "controlled_ports":
            return selector.config["options"]
    return None


async def test_options_ports(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Ports are offered under the name the user knows; choosing one adds its switch."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    assert [e for e in registry.entities.values() if e.domain == "switch"] == []

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert _offered(result) == [{"value": "eth0", "label": "ETH 0"}]
    link = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_eth0_link")
    assert link
    registry.async_update_entity(link, name="Printer")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert _offered(result) == [{"value": "eth0", "label": "Printer (ETH 0)"}]

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 60, "controlled_ports": ["eth0"]}
    )
    await hass.async_block_till_done()
    assert entry.options == {"scan_interval": 60, "check_firmware": False, "controlled_ports": ["eth0"]}
    assert registry.async_get_entity_id("switch", DOMAIN, f"{MAC}_port_eth0_enabled")


async def test_options_uplink(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """The port with the internet connection is not offered."""
    router.values[f"{oids.CIDR_DEFAULT_ROUTE_IF_INDEX}.192.0.2.254"] = 2
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _offered(await hass.config_entries.options.async_init(entry.entry_id)) is None


async def test_options_of_silent_device(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Changing the interval while the device is silent does not lose the chosen ports."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0"]})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    router.error = GwnConnectionError("no answer")
    assert _offered(await hass.config_entries.options.async_init(entry.entry_id)) == [
        {"value": "eth0", "label": "ETH 0"}
    ]
    await hass.config_entries.async_unload(entry.entry_id)
    assert _offered(await hass.config_entries.options.async_init(entry.entry_id)) == [
        {"value": "eth0", "label": "ETH 0"}
    ]


async def test_options_latency(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Only a router is asked for a latency sensor. The choice can be changed while it is silent, and removed."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "latency_sensor" not in result["data_schema"].schema

    router.values[f"{oids.CIDR_DEFAULT_ROUTE_IF_INDEX}.192.0.2.254"] = 2
    await entry.runtime_data.async_refresh()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "latency_sensor" in result["data_schema"].schema
    await _send_options(hass, result, {"scan_interval": 60, "latency_sensor": "sensor.example_ping"})
    assert entry.options["latency_sensor"] == "sensor.example_ping"

    await hass.config_entries.async_unload(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "latency_sensor" in result["data_schema"].schema
    await _send_options(hass, result, {"scan_interval": 60})
    assert "latency_sensor" not in entry.options
