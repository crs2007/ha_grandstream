# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Setup, updates, failures and removal."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.grandstream import _fingerprint
from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnAuthError, GwnConnectionError, PortStatus
from custom_components.grandstream.backends.snmp import SnmpValue
from custom_components.grandstream.const import DOMAIN
from custom_components.grandstream.coordinator import HEALTH_INTERVAL, HealthData
from custom_components.grandstream.diagnostics import async_get_config_entry_diagnostics
from custom_components.grandstream.entity import SFP_ICON, is_poe, is_sfp, port_label
from custom_components.grandstream.topology import DATA_TOPOLOGY

from .conftest import MAC, FakeReader

OTHER_MAC = "00:00:5e:00:53:02"
PORT_KEYS = ("link", "speed", "rx", "tx")


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, platform: str, key: str) -> str | None:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{MAC}_{key}")
    assert entity_id, key
    state = hass.states.get(entity_id)
    return state.state if state else None


async def test_setup_and_unload(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """A router gets a device and entities, and is released again."""
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
    assert device
    assert (device.name, device.model, device.sw_version) == ("Example router", "GWN7003", "1.0.0.1")

    assert _state(hass, "binary_sensor", "online") == "on"
    assert _state(hass, "binary_sensor", "port_eth0_link") == "on"
    assert _state(hass, "sensor", "uptime") not in (None, "unknown", "unavailable")
    # Values of a port wait until the user wants them; virtual interfaces get nothing.
    assert _state(hass, "sensor", "port_eth0_rx") is None
    registry = er.async_get(hass)
    entities = {entity.unique_id: entity for entity in er.async_entries_for_config_entry(registry, entry.entry_id)}
    keys = ("online", "uptime", "health_score", *(f"port_eth0_{key}" for key in PORT_KEYS))
    assert set(entities) == {f"{MAC}_{key}" for key in keys}
    # Nothing is rated before the integration knows what is normal.
    score = hass.states.get(entities[f"{MAC}_health_score"].entity_id)
    assert score and (score.state, score.attributes["learning"]) == ("unknown", True)
    # Ports are listed by name, apart from the diagnostic values of the device.
    link = entities[f"{MAC}_port_eth0_link"]
    assert (link.original_name, link.entity_category) == ("ETH 0", None)

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert router.closed == 1


@pytest.mark.parametrize(
    ("host", "url"),
    [
        ("192.0.2.1", "http://192.0.2.1/"),
        ("my_switch.example", "http://my_switch.example/"),
        ("2001:db8::1", "http://[2001:db8::1]/"),
        ("fe80::1%eth0", "http://[fe80::1%eth0]/"),
    ],
)
async def test_web_page(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, host: str, url: str) -> None:
    """The device page links to the device, whatever kind of address it has."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "host": host})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
    assert device
    assert device.configuration_url == url


@pytest.mark.parametrize(
    ("name", "number", "label"),
    [
        ("eth0.10", 2, "Port 2"),
        ("eth0.10", None, "ETH 0.10"),
        ("lan1", None, "LAN 1"),
        ("GE 1", None, "GE 1"),
        ("Interface 3", None, "Interface 3"),
        ("port", None, "port"),
    ],
)
def test_port_label(name: str, number: int | None, label: str) -> None:
    """Socket numbers win; other names of routers are made readable, those of switches already are."""
    port = PortStatus(name, name, True, True, 1000, 0, 0, 64, number)
    assert port_label(port) == label


@pytest.mark.parametrize(
    ("model", "name", "number", "expected"),
    [
        ("GWN7003", "eth0.4", 9, False),
        ("GWN7003", "eth0.5", 10, True),
        ("GWN7003", "ae_wan", 11, True),
        ("GWN7003", "eth0.5", None, False),
        ("GWN7002", "eth0.5", 10, False),
        (None, "GE 1", None, False),
        (None, "SFP 1", None, True),
    ],
)
def test_is_sfp(model: str | None, name: str, number: int | None, expected: bool) -> None:
    """SFP sockets are known by their number on a router, or by their name."""
    assert is_sfp(model, PortStatus(name, name, True, True, 1000, 0, 0, 64, number)) is expected


@pytest.mark.parametrize(
    ("model", "name", "number", "powering", "expected"),
    [
        ("GWN7711P", "GE 4", 4, None, True),
        ("GWN7711P", "GE 5", 5, None, False),
        ("GWN7711P", "GE 5", 5, False, False),  # Grandstream's table can list it anyway
        ("GWN7711", "GE 1", 1, None, None),
        ("GWN7710R", "GE 1", 1, None, True),
        ("GWN7803P", "GE 24", None, None, True),
        ("GWN7803P", "SFP 1", None, None, False),
        ("GWN7721P", "GE 1", 1, None, None),
        ("GWN7721P", "GE 1", 1, False, True),
        (None, "GE 1", 1, None, None),
    ],
)
def test_is_poe(model: str | None, name: str, number: int | None, powering: bool | None, expected: bool | None) -> None:
    """PoE ports are known by the model, else by what the device tells. Otherwise nothing is claimed."""
    port = PortStatus(name, name, True, True, 1000, 0, 0, 64, number, powering=powering)
    assert is_poe(model, port) is expected


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_power_over_ethernet(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """A PoE port gets its entities once the device tells its power, such as after a firmware update."""
    router.values = {key: value for key, value in router.values.items() if not key.startswith("1.3.6.1.2.1.31.")}
    router.values[f"{oids.GS_MODEL}.0"] = b"GWN7711P"
    for index in (4, 5):
        router.values |= {
            f"{oids.IF_DESCR}.{index}": f"GE {index}".encode(),
            f"{oids.IF_TYPE}.{index}": 6,
            f"{oids.IF_OPER_STATUS}.{index}": 1,
        }
    for table in (oids.IF_DESCR, oids.IF_TYPE, oids.IF_OPER_STATUS):
        for index in (1, 2, 3):
            router.values.pop(f"{table}.{index}", None)
    await _setup(hass, entry)

    registry = er.async_get(hass)
    links = {
        port: registry.async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_GE {port}_link") for port in (4, 5)
    }
    states = {port: hass.states.get(link) for port, link in links.items() if link}
    assert {port: state.attributes["poe"] for port, state in states.items() if state} == {4: True, 5: False}
    assert registry.async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_GE 4_poe") is None

    router.values |= {f"{oids.PSE_PORT_STATUS}.1.4": 3}
    router.values |= {f"{oids.GS_PSE_PORT_POWER}.4": 5400, f"{oids.GS_PSE_PORT_POWER}.5": 0}
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor", "port_GE 4_poe") == "on"
    assert _state(hass, "sensor", "port_GE 4_poe_power") == "5.4"
    names = {
        entity.original_name
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if "_poe" in entity.unique_id
    }
    assert names == {"Port 4 PoE", "Port 4 PoE power"}  # and none for port 5

    # Nothing is known about the power: not the last state, which can be wrong by now.
    del router.values[f"{oids.PSE_PORT_STATUS}.1.4"], router.values[f"{oids.GS_PSE_PORT_POWER}.4"]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor", "port_GE 4_poe") == "unknown"
    assert _state(hass, "sensor", "port_GE 4_poe_power") == "unknown"


async def test_port_icons(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Link and switch show the socket. The icon is in the state, so that open pages show it without a reload."""
    for oid, value in (
        (oids.IF_NAME, b"SFP 1"),
        (oids.IF_TYPE, 6),
        (oids.IF_OPER_STATUS, 1),
        (oids.IF_ADMIN_STATUS, 1),
    ):
        router.values[f"{oid}.3"] = value
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0", "SFP 1"]})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def icons() -> dict[str | None, str]:
        entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        states = {
            e.original_name: hass.states.get(e.entity_id)
            for e in entities
            if e.unique_id.endswith(("_link", "_enabled"))
        }
        return {name: state.attributes["icon"] for name, state in states.items() if state}

    expected = {
        "ETH 0": "mdi:ethernet",
        "ETH 0 enabled": "mdi:ethernet",
        "SFP 1": "grandstream:sfp",
        "SFP 1 enabled": "grandstream:sfp",
    }
    assert icons() == expected
    await _switch(hass, entry, "turn_off")
    assert icons() == expected | {"ETH 0 enabled": "mdi:ethernet-off"}


@pytest.mark.parametrize(
    ("link", "speed", "expected"),
    [(1, 1000, 1000), (1, 100, 100), (1, 0, None), (1, None, None), (2, 1000, None)],
)
async def test_link_speed(
    hass: HomeAssistant,
    router: FakeReader,
    entry: MockConfigEntry,
    link: int,
    speed: int | None,
    expected: int | None,
) -> None:
    """A link tells its speed, which colors its icon, but only while it is up and the speed is known."""
    router.values[f"{oids.IF_OPER_STATUS}.2"] = link
    router.values.pop(f"{oids.IF_HIGH_SPEED}.2", None)
    if speed is not None:
        router.values[f"{oids.IF_HIGH_SPEED}.2"] = speed
    await _setup(hass, entry)

    entity_id = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_eth0_link")
    assert entity_id
    state = hass.states.get(entity_id)
    assert state
    assert state.state == ("on" if link == 1 else "off")
    assert state.attributes["link_speed"] == expected


def test_fingerprint(tmp_path: Path) -> None:
    """Changed files get a new address, or browsers would go on with the old ones."""
    for name in ("cards.js", "map.js"):
        (tmp_path / name).write_text("old")
    old = _fingerprint(tmp_path)
    assert _fingerprint(tmp_path) == old
    (tmp_path / "map.js").write_text("new")
    assert _fingerprint(tmp_path) != old


async def test_frontend_modules(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator, router: FakeReader, entry: MockConfigEntry
) -> None:
    """The user interface is told to load the cards and the device icons of this version, and gets them."""
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")  # the real one needs a package that is not installed for tests
    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda *_: None, [])
    assert await async_setup_component(hass, DOMAIN, {})
    urls = hass.data[DATA_EXTRA_MODULE_URL].urls
    folders, names = zip(*(url.rsplit("/", 1) for url in urls), strict=True)
    assert sorted(names) == ["cards.js", "device-icons.js", "health.js", "map.js"]
    assert len(set(folders)) == 1  # the files import each other

    client = await hass_client_no_auth()
    scripts = {}
    for url in urls:
        response = await client.get(url)
        assert response.status == HTTPStatus.OK
        assert "javascript" in response.headers["Content-Type"]
        scripts[url.rsplit("/", 1)[1]] = await response.text()
    prefix, name = SFP_ICON.split(":")
    script = scripts["device-icons.js"]
    assert f"window.customIcons.{prefix} =" in script
    assert f'name === "{name}"' in script
    # The colors find entities by their translation key and read the speed of a link.
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0"]})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    keys = {entity.translation_key for entity in entities if entity.domain != "sensor"}
    assert keys == {"online", "port_link", "port_enabled"}
    for key in keys:
        assert f"  {key}: {{" in script
    assert "link_speed" in script


async def test_removes_virtual_interfaces(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Entities that early versions created for virtual interfaces go away; others stay."""
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for key in ("lo_link", "br-lan_rx", "br-lan_5_link", "eth0_link", "eth9_link"):
        registry.async_get_or_create("sensor", DOMAIN, f"{MAC}_port_{key}", config_entry=entry)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    left = [
        key
        for key in ("lo_link", "br-lan_rx", "br-lan_5_link", "eth0_link", "eth9_link")
        if registry.async_get_entity_id("sensor", DOMAIN, f"{MAC}_port_{key}")
    ]
    assert left == ["br-lan_5_link", "eth0_link", "eth9_link"]


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_rates(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Throughput needs two polls and is unknown after a restart."""
    with patch("custom_components.grandstream.coordinator.monotonic", return_value=1000.0):
        await _setup(hass, entry)
    assert _state(hass, "sensor", "port_eth0_speed") == "1000"
    assert _state(hass, "sensor", "port_eth0_rx") == "unknown"

    async def poll(at: float) -> None:
        with patch("custom_components.grandstream.coordinator.monotonic", return_value=at):
            await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()

    router.values[f"{oids.IF_HC_IN_OCTETS}.2"] = 1_000_000 + 10_000_000
    router.values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 8_641_000
    await poll(1010.0)
    assert float(_state(hass, "sensor", "port_eth0_rx") or 0) == 8.0  # Mbit/s
    assert float(_state(hass, "sensor", "port_eth0_tx") or 1) == 0.0

    router.values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 100
    await poll(1020.0)
    assert _state(hass, "sensor", "port_eth0_rx") == "unknown"


HEALTH: dict[str, SnmpValue] = {
    f"{oids.IF_IN_ERRORS}.2": 100,
    f"{oids.IF_OUT_ERRORS}.2": 0,
    f"{oids.CPU_IDLE}.0": 9000,
    f"{oids.CPU_BUSY[0]}.0": 1000,
    f"{oids.MEM_TOTAL}.0": 1000,
    f"{oids.MEM_AVAILABLE}.0": 400,
}


async def _read_health(hass: HomeAssistant, entry: MockConfigEntry, at: float) -> None:
    with patch("custom_components.grandstream.coordinator.monotonic", return_value=at):
        await entry.runtime_data.health.async_refresh()
    await hass.async_block_till_done()


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_health(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Errors and load need two readings and are unknown after a restart."""
    router.values |= HEALTH
    with patch("custom_components.grandstream.coordinator.monotonic", return_value=1000.0):
        await _setup(hass, entry)
    assert _state(hass, "sensor", "memory") == "60.0"
    assert _state(hass, "sensor", "cpu") == "unknown"
    assert _state(hass, "sensor", "port_eth0_errors") == "unknown"

    router.values |= {f"{oids.HR_SYSTEM_UPTIME}.0": 8_670_000, f"{oids.IF_IN_ERRORS}.2": 110}
    router.values |= {f"{oids.CPU_IDLE}.0": 9900, f"{oids.CPU_BUSY[0]}.0": 1100}
    await _read_health(hass, entry, 1300.0)
    assert float(_state(hass, "sensor", "cpu") or 0) == pytest.approx(10)
    assert float(_state(hass, "sensor", "port_eth0_errors") or 0) == 120

    # The counters can be higher than before although the device restarted.
    router.values |= {f"{oids.HR_SYSTEM_UPTIME}.0": 100, f"{oids.IF_IN_ERRORS}.2": 500, f"{oids.CPU_IDLE}.0": 10_000}
    await _read_health(hass, entry, 1600.0)
    assert _state(hass, "sensor", "cpu") == "unknown"
    assert _state(hass, "sensor", "port_eth0_errors") == "unknown"
    assert _state(hass, "sensor", "memory") == "60.0"

    router.values |= {f"{oids.HR_SYSTEM_UPTIME}.0": 30_100, f"{oids.CPU_IDLE}.0": 10_100}
    await _read_health(hass, entry, 1900.0)
    assert float(_state(hass, "sensor", "port_eth0_errors") or 1) == 0
    assert _state(hass, "sensor", "cpu") == "0.0"


async def test_health_is_disabled(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """The sensors wait until the user wants them, and exist only for what the device reports."""
    router.values |= HEALTH
    await _setup(hass, entry)
    registry = er.async_get(hass)
    for key in ("cpu", "memory", "port_eth0_errors"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{MAC}_{key}")
        assert entity_id
        entity = registry.async_get(entity_id)
        assert entity
        assert (entity.disabled, entity.entity_category) == (True, EntityCategory.DIAGNOSTIC)
    assert not registry.async_get_entity_id("sensor", DOMAIN, f"{MAC}_port_br-lan_errors")


async def test_health_every_five_minutes(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Polls leave the extra values alone, and sensors appear once the device reports them."""
    await _setup(hass, entry)
    router.gets.clear()
    await entry.runtime_data.async_refresh()
    assert router.gets == []

    router.values |= HEALTH
    async_fire_time_changed(hass, dt_util.utcnow() + HEALTH_INTERVAL + HEALTH_INTERVAL / 10)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(router.gets) == 14  # 5 for the port, 7 for the CPU and 2 for the memory
    registry = er.async_get(hass)
    for key in ("cpu", "memory", "port_eth0_errors"):
        assert registry.async_get_entity_id("sensor", DOMAIN, f"{MAC}_{key}"), key


@pytest.mark.parametrize("error", [GwnAuthError("noAccess"), GwnConnectionError("no answer")])
@pytest.mark.parametrize("refused", [oids.HR_SYSTEM_UPTIME, oids.IF_OUT_ERRORS, oids.CPU_WAIT])
async def test_health_fails(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, refused: str, error: Exception
) -> None:
    """If the device refuses the extra values, everything else works and nobody is asked for credentials."""
    router.values |= HEALTH
    await _setup(hass, entry)

    async def refuse(oid: str) -> SnmpValue | None:
        if oid.startswith(refused):
            raise error
        return router.values.get(oid)

    with patch.object(router, "get", refuse), patch.object(router, "scalar", refuse):
        await _read_health(hass, entry, 1300.0)
    health = entry.runtime_data.health
    assert health.last_update_success
    if refused == oids.HR_SYSTEM_UPTIME:
        assert health.data == HealthData()
    else:
        assert bool(health.data.counters) is (refused != oids.IF_OUT_ERRORS)
        assert (health.data.memory_percent is None) is (refused != oids.IF_OUT_ERRORS)
    assert _state(hass, "binary_sensor", "online") == "on"
    assert not hass.config_entries.flow.async_progress()


@pytest.mark.parametrize("error", [GwnAuthError("noAccess"), GwnConnectionError("no answer")])
@pytest.mark.parametrize("refused", [oids.GS_AP_RADIO_CHANNEL, oids.GS_AP_CLIENT_MAC, oids.GS_AP_CLIENT_SIGNAL])
async def test_wifi_values_fail(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, refused: str, error: Exception
) -> None:
    """If an access point refuses its radios or clients, everything else works."""
    router.values |= HEALTH | {
        f"{oids.GS_AP_MAC}.0": b"00:00:5E:00:53:01",
        f"{oids.GS_AP_RADIO_CHANNEL}.1": 11,
        f"{oids.GS_AP_CLIENT_MAC}.1": b"00:00:5E:00:54:01",
        f"{oids.GS_AP_CLIENT_SIGNAL}.1": 40,
    }
    await _setup(hass, entry)
    walk = router.walk

    async def refuse(oid: str) -> dict[str, SnmpValue]:
        if oid == refused:
            raise error
        return await walk(oid)

    with patch.object(router, "walk", refuse):
        await _read_health(hass, entry, 1300.0)
    health = entry.runtime_data.health
    assert health.last_update_success
    assert health.data.counters
    assert bool(health.data.radios) is (refused != oids.GS_AP_RADIO_CHANNEL)
    assert (health.data.clients is None) is (refused != oids.GS_AP_RADIO_CHANNEL)
    assert _state(hass, "binary_sensor", "online") == "on"
    assert not hass.config_entries.flow.async_progress()


async def test_device_offline(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Values disappear while the device is silent and come back by themselves."""
    await _setup(hass, entry)
    router.error = GwnConnectionError("no answer")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor", "online") == "off"
    assert _state(hass, "binary_sensor", "port_eth0_link") == "unavailable"

    router.error = None
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor", "online") == "on"
    assert _state(hass, "binary_sensor", "port_eth0_link") == "on"


async def test_new_and_missing_interface(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """An interface that appears later gets entities; one that disappears is unavailable."""
    await _setup(hass, entry)
    for oid, value in ((oids.IF_NAME, b"eth1"), (oids.IF_TYPE, 6), (oids.IF_OPER_STATUS, 2)):
        router.values[f"{oid}.3"] = value
    del router.values[f"{oids.IF_OPER_STATUS}.2"]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor", "port_eth1_link") == "off"
    assert _state(hass, "binary_sensor", "port_eth0_link") == "unavailable"


async def test_setup_retries(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """A silent device is tried again later, and the connection is released."""
    router.error = GwnConnectionError("no answer")
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert router.closed == 1


async def test_rejected_credentials(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Rejected credentials start the repair flow."""
    router.error = GwnAuthError("wrong digest")
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()] == [SOURCE_REAUTH]


async def test_other_device_at_address(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Values of another device are never shown under the wrong name."""
    router.values[f"{oids.GS_MAC}.0"] = b"00:00:5E:00:53:99"
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_diagnostics(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """Diagnostics help without telling who the user is."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "write_community": "example-writer"})
    hass.config_entries.async_update_entry(entry, options={"url": "https://router.example"})
    router.values |= HEALTH
    await _setup(hass, entry)
    topology = hass.data[DATA_TOPOLOGY]
    topology.async_connect((OTHER_MAC, "p1"), (MAC, "eth0"))
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["identity"]["model"] == "GWN7003"
    assert result["wifi_clients"] is None
    assert result["health"]["counters"]["eth0"]["in_errors"] == 100
    assert result["health"]["system"]["memory_total"] == 1000
    ends = [{"device": 0, "port": "eth0"}, {"device": 1, "port": "p1"}]
    assert result["links"] == [{"ends": ends, "manual": True, "difference": None}]
    assert [port["key"] for port in result["ports"]] == ["lo", "eth0", "br-lan"]
    for private in (
        "192.0.2.1",
        "example-secret",
        "example-writer",
        "router.example",
        MAC,
        OTHER_MAC,
        "EXAMPLE0001",
        "Example router",
    ):
        assert private not in str(result)


async def _switch(hass: HomeAssistant, entry: MockConfigEntry, action: str) -> None:
    entity_id = er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{MAC}_port_eth0_enabled")
    await hass.services.async_call("switch", action, {"entity_id": entity_id}, blocking=True)
    await hass.async_block_till_done()


async def test_port_switch(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """A chosen port can be turned off and on; virtual interfaces never can."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0", "br-lan"]})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    switches = [e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.domain == "switch"]
    assert [(e.unique_id, e.original_name) for e in switches] == [(f"{MAC}_port_eth0_enabled", "ETH 0 enabled")]
    assert switches[0].entity_category is EntityCategory.CONFIG

    assert _state(hass, "switch", "port_eth0_enabled") == "on"
    await _switch(hass, entry, "turn_off")
    assert _state(hass, "switch", "port_eth0_enabled") == "off"
    await _switch(hass, entry, "turn_on")
    assert _state(hass, "switch", "port_eth0_enabled") == "on"
    oid = f"{oids.IF_ADMIN_STATUS}.2"
    assert router.writes == [(oid, 2), (oid, 1)]

    # A port that is no longer chosen loses its switch, and keeps its other entities.
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": []})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("switch", DOMAIN, f"{MAC}_port_eth0_enabled") is None
    assert _state(hass, "binary_sensor", "port_eth0_link") == "on"


async def _three_switches(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> list[str]:
    """Set up a router with three controlled ports and return their switches."""
    for index in (20, 21):
        for table in (oids.IF_DESCR, oids.IF_NAME):
            router.values[f"{table}.{index}"] = f"eth{index - 19}".encode()
        for column in ("1.3.6.1.2.1.2.2.1", "1.3.6.1.2.1.31.1.1.1"):
            for oid in [oid for oid in router.values if oid.startswith(f"{column}.") and oid.endswith(".2")]:
                router.values.setdefault(f"{oid.rpartition('.')[0]}.{index}", router.values[oid])
        router.values[f"1.3.6.1.2.1.2.2.1.6.{index}"] = bytes.fromhex(f"00005e0053{index:02x}")
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0", "eth1", "eth2"]})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    switches = [e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "switch"]
    assert [hass.states.get(switch).state for switch in switches] == ["on"] * 3
    return switches


@pytest.mark.parametrize("command", ["all", "list", "toggle", "group", "label"])
async def test_one_command_does_not_turn_off_many_ports(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, command: str
) -> None:
    """No port is turned off, not even the first one. Turning them all on is always possible."""
    switches = await _three_switches(hass, router, entry)
    await async_setup_component(hass, "homeassistant", {})
    domain, action, target = "switch", "turn_off", {"entity_id": switches}
    if command == "all":
        target = {"entity_id": "all"}
    elif command == "toggle":
        domain, action = "homeassistant", "toggle"
    elif command == "group":
        await async_setup_component(hass, "group", {"group": {"ports": {"entities": switches}}})
        await hass.async_block_till_done()
        domain, target = "homeassistant", {"entity_id": "group.ports"}
    elif command == "label":
        label = lr.async_get(hass).async_create("Ports").label_id
        for switch in switches:
            er.async_get(hass).async_update_entity(switch, labels={label})
        target = {"label_id": label}
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(domain, action, target, blocking=True)
    assert caught.value.translation_key == "several_ports_off"
    await hass.async_block_till_done()
    assert router.writes == []
    assert [hass.states.get(switch).state for switch in switches] == ["on"] * 3

    await hass.services.async_call("switch", "turn_on", {"entity_id": "all"}, blocking=True)
    assert sorted(router.writes) == [(f"{oids.IF_ADMIN_STATUS}.{index}", 1) for index in (2, 20, 21)]


async def test_ports_turn_off_one_after_another(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry
) -> None:
    """An automation can turn off one port, and also several in a row."""
    switches = await _three_switches(hass, router, entry)
    steps = [{"action": "switch.turn_off", "target": {"entity_id": switch}} for switch in switches[:2]]
    automation = {"triggers": {"trigger": "event", "event_type": "night"}, "actions": steps}
    assert await async_setup_component(hass, "automation", {"automation": automation})
    hass.bus.async_fire("night")
    await hass.async_block_till_done()
    assert [hass.states.get(switch).state for switch in switches] == ["off", "off", "on"]
    assert [value for _, value in router.writes] == [2, 2]


async def test_separate_calls_at_the_same_moment(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry
) -> None:
    """Some voice assistants send one call per switch. Each also counts for the one after it."""
    switches = await _three_switches(hass, router, entry)

    async def turn_off(switch: str, delay: float) -> None:
        await asyncio.sleep(delay)
        await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)

    calls = [turn_off(switch, number * 0.3) for number, switch in enumerate(switches)]
    results = await asyncio.gather(*calls, return_exceptions=True)
    assert [type(result) for result in results] == [ServiceValidationError] * 3
    assert router.writes == []


async def test_turning_on_replaces_a_waiting_turn_off(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry
) -> None:
    """The last request wins: the port must not go off after it was turned on."""
    switch = (await _three_switches(hass, router, entry))[0]
    off = hass.async_create_task(hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True))
    await asyncio.sleep(0.1)
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await off
    assert [value for _, value in router.writes] == [1]
    assert hass.states.get(switch).state == "on"


@pytest.mark.parametrize("problem", ["port_failed", "port_is_uplink", "port_refused"])
async def test_port_switch_fails(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, problem: str) -> None:
    """The user learns why a port did not change, and is not asked for new credentials."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0"]})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    if problem == "port_failed":
        router.error = GwnAuthError("authorizationError")
    elif problem == "port_is_uplink":
        router.values[f"{oids.CIDR_DEFAULT_ROUTE_IF_INDEX}.192.0.2.254"] = 2
    else:
        router.refuses = True
    with pytest.raises(HomeAssistantError) as caught:
        await _switch(hass, entry, "turn_off")
    assert caught.value.translation_key == problem
    assert router.writes == []
    assert _state(hass, "switch", "port_eth0_enabled") == "on"
    assert hass.config_entries.flow.async_progress() == []
