# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Reading and interpreting SNMP values."""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import (
    GwnAuthError,
    GwnConnectionError,
    GwnError,
    GwnUnsupportedError,
    GwnUplinkError,
    GwnWriteError,
    PortCounters,
    PortStatus,
    RadioStatus,
    SystemStatus,
    WifiClient,
)
from custom_components.grandstream.backends.snmp import SnmpBackend, SnmpValue, format_mac, text
from custom_components.grandstream.coordinator import counter_rate, cpu_percent, link_load, memory_percent, per_hour

from .conftest import FakeReader, load_walk


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (bytes.fromhex("00005e005301"), "00:00:5e:00:53:01"),
        (b"abcdef", None),  # printable, but the first byte marks a multicast address
        (b"`bcdef", "60:62:63:64:65:66"),
        (b"00:00:5E:00:53:01", "00:00:5e:00:53:01"),
        (b"00-00-5E-00-53-01", "00:00:5e:00:53:01"),
        ("00005E005301", "00:00:5e:00:53:01"),
        (b"\x00" * 6, None),
        (b"\xff" * 6, None),
        (b"", None),
        (b"unknown", None),
        (None, None),
    ],
)
def test_format_mac(raw: bytes | str | None, expected: str | None) -> None:
    """Addresses arrive raw or as text."""
    assert format_mac(raw) == expected


def test_text() -> None:
    """Padding and empty values are removed."""
    assert text(b"GWN7003\x00\x00") == "GWN7003"
    assert text(b" ") is None
    assert text(None) is None


@pytest.mark.parametrize(
    ("previous", "current", "bits", "seconds", "expected"),
    [
        (0, 1000, 64, 8, 1000),
        (2**32 - 100, 100, 32, 1, 1600),  # overflow of a small counter
        (500, 100, 64, 1, None),  # reset
        (None, 100, 64, 1, None),
        (100, None, 64, 1, None),
        (0, 100, 64, 0, None),
    ],
)
def test_counter_rate(
    previous: int | None, current: int | None, bits: int, seconds: float, expected: float | None
) -> None:
    """Rates survive overflow and are unknown after a reset."""
    assert counter_rate(previous, current, bits, seconds) == expected


@pytest.mark.parametrize(
    ("previous", "current", "seconds", "expected"),
    [
        (PortCounters(10, 5), PortCounters(12, 6), 300, 36),
        (PortCounters(10, 5), PortCounters(10, 5), 300, 0),
        (PortCounters(10, None), PortCounters(12, None), 300, 24),  # only one direction is counted
        (PortCounters(10, 5), PortCounters(1, 6), 300, None),  # reset
        (PortCounters(), PortCounters(in_discards=9), 300, None),
        (PortCounters(10, 5), PortCounters(12, 6), 0, None),
    ],
)
def test_per_hour(previous: PortCounters, current: PortCounters, seconds: float, expected: float | None) -> None:
    """Both directions count, and a reset gives no value instead of a huge one."""
    assert per_hour(previous, current, ("in_errors", "out_errors"), seconds) == expected


@pytest.mark.parametrize(
    ("change", "seconds", "expected"),
    [
        ({"rx_bytes": 1_000, "tx_bytes": 9_375_000_000}, 100.0, 0.75),  # the busier direction counts
        ({"rx_bytes": None, "tx_bytes": 0}, 100.0, 0),
        ({"rx_bytes": None, "tx_bytes": None}, 100.0, None),
        ({"rx_bytes": 1_000}, 0.0, None),  # no new poll
        ({"speed_mbps": 100}, 100.0, None),  # changed in between
        ({"speed_mbps": None}, 100.0, None),
        ({"link": False}, 100.0, None),
        ({"counter_bits": 32}, 100.0, None),
    ],
)
def test_link_load(change: dict[str, Any], seconds: float, expected: float | None) -> None:
    """The load needs a steady link and counters that don't overflow."""
    port = PortStatus("GE 1", "GE 1", True, True, 1000, 0, 0, 64)
    assert link_load(port, replace(port, **change), seconds) == expected


@pytest.mark.parametrize(
    ("previous", "current", "expected"),
    [
        (SystemStatus(1000, 900), SystemStatus(2000, 1650), 25),
        (SystemStatus(1000, 900), SystemStatus(2000, 1900), 0),
        (SystemStatus(2**32 + 500, 2**32 - 100), SystemStatus(1500, 650), 25),  # the idle time overflowed
        (SystemStatus(1000, 900), SystemStatus(1000, 900), None),
        (SystemStatus(1000, 900), SystemStatus(1010, 950), None),  # more idle time than time
        (SystemStatus(), SystemStatus(1000, 900), None),
        (SystemStatus(1000, 900), SystemStatus(), None),
    ],
)
def test_cpu_percent(previous: SystemStatus, current: SystemStatus, expected: float | None) -> None:
    """The load is the share of the time that was not idle."""
    assert cpu_percent(previous, current) == (None if expected is None else pytest.approx(expected))


async def test_probe_router() -> None:
    """The vendor objects are used when they exist."""
    identity = await SnmpBackend(FakeReader(load_walk("router_synthetic.snmp"))).async_probe()
    assert identity.mac == "00:00:5e:00:53:01"
    assert (identity.name, identity.model) == ("Example router", "GWN7003")
    assert (identity.firmware, identity.serial) == ("1.0.0.1", "EXAMPLE0001")


async def test_probe_without_vendor_objects() -> None:
    """Standard objects are enough, and a factory address wins over a virtual one."""
    values = {key: value for key, value in load_walk("router_synthetic.snmp").items() if "42397" not in key}
    identity = await SnmpBackend(FakeReader(values)).async_probe()
    assert identity.mac == "00:00:5e:00:53:10"
    assert (identity.name, identity.model) == ("example-router", None)


async def test_probe_access_point() -> None:
    """Access points keep their details elsewhere; only the serial number is in the common place."""
    values = {key: value for key, value in load_walk("router_synthetic.snmp").items() if "42397" not in key}
    values |= {
        f"{oids.GS_AP_MODEL}.0": b"GWN7670",
        f"{oids.GS_AP_NAME}.0": b"Example access point",
        f"{oids.GS_AP_MAC}.0": b"00:00:5E:00:53:02",
        f"{oids.GS_AP_FIRMWARE}.0": b"1.0.0.2",
        f"{oids.GS_SERIAL}.0": b"EXAMPLE0002",
    }
    identity = await SnmpBackend(FakeReader(values)).async_probe()
    assert identity.mac == "00:00:5e:00:53:02"
    assert (identity.name, identity.model) == ("Example access point", "GWN7670")
    assert (identity.firmware, identity.serial) == ("1.0.0.2", "EXAMPLE0002")


async def test_probe_prefers_bridge_address() -> None:
    """Switches identify themselves with their bridge address."""
    values = {key: value for key, value in load_walk("router_synthetic.snmp").items() if "42397" not in key}
    values[f"{oids.DOT1D_BASE_BRIDGE_ADDRESS}.0"] = bytes.fromhex("00005e005320")
    assert (await SnmpBackend(FakeReader(values)).async_probe()).mac == "00:00:5e:00:53:20"


@pytest.mark.parametrize(
    "values",
    [
        {f"{oids.SYS_DESCR}.0": b"Some printer", f"{oids.SYS_OBJECT_ID}.0": "1.3.6.1.4.1.423970.1"},
        {f"{oids.SYS_DESCR}.0": b"GWN7003"},  # no address at all
        {},
    ],
)
async def test_probe_rejects(values: dict) -> None:
    """Other devices and devices without an address are refused."""
    with pytest.raises(GwnUnsupportedError):
        await SnmpBackend(FakeReader(values)).async_probe()


async def test_status() -> None:
    """Interfaces and uptime are read."""
    status = await SnmpBackend(FakeReader(load_walk("router_synthetic.snmp"))).async_get_status()
    assert status.uptime_seconds == 86400  # of the device, not of its SNMP service
    assert list(status.ports) == ["lo", "eth0", "br-lan"]
    eth0 = status.ports["eth0"]
    assert (eth0.physical, eth0.link, eth0.speed_mbps) == (True, True, 1000)
    assert [port.enabled for port in status.ports.values()] == [True, True, False]
    assert (eth0.rx_bytes, eth0.tx_bytes, eth0.counter_bits) == (1000000, 2000000, 64)
    assert (status.ports["br-lan"].physical, status.ports["br-lan"].link) == (False, False)


@pytest.mark.parametrize(
    ("name", "kind", "connector", "expected"),
    [
        ("eth0", 6, 1, True),
        ("eth0.4", 6, 1, True),  # GWN7003: has its own link speed
        ("GE 1", 6, None, True),  # GWN7711P: does not report connectors
        ("GE 1", 117, None, True),
        ("eth0", 6, 2, False),
        ("eth0", None, 1, False),
        ("Vlan 1", 53, None, False),
        ("lo", 24, 2, False),
        ("tunl0", 131, 1, False),
        ("wifi0", 1, 1, False),
        *(
            (name, 6, 1, False)
            for name in (
                *("br-lan", "br-lan.80", "dummy0", "erspan0", "gretap0", "ifb0", "lan_int2_if", "nas10"),
                *("ath0", "bond0", "br-lan0_zone0", "mld-wifi0", "mld0", "ovs-system", "wan_int2_if"),
            )
        ),
    ],
)
async def test_physical_ports(name: str, kind: int | None, connector: int | None, expected: bool) -> None:
    """Routers and access points claim a connector for internal interfaces; switches never report one."""
    values = {f"{oids.IF_DESCR}.1": name.encode(), f"{oids.IF_OPER_STATUS}.1": 1}
    if kind is not None:
        values[f"{oids.IF_TYPE}.1"] = kind
    if connector is not None:
        values[f"{oids.IF_CONNECTOR_PRESENT}.1"] = connector
    status = await SnmpBackend(FakeReader(values)).async_get_status()
    assert status.ports[name].physical is expected


@pytest.mark.parametrize(
    ("link", "speed", "child", "expected"),
    [
        (1, 0, b"eth0.4", False),  # GWN7003: always up, without a speed, above the real ports
        (1, 1000, b"eth0.4", True),
        (2, 0, b"eth0.4", True),
        (1, 0, b"eth1", True),
    ],
)
async def test_parent_of_ports(link: int, speed: int, child: bytes, expected: bool) -> None:
    """The interface that carries the ports is not a port itself."""
    values: dict = {}
    for index, name, state, mbps in ((1, b"eth0", link, speed), (2, child, 1, 1000)):
        values |= {
            f"{oids.IF_DESCR}.{index}": name,
            f"{oids.IF_TYPE}.{index}": 6,
            f"{oids.IF_OPER_STATUS}.{index}": state,
            f"{oids.IF_HIGH_SPEED}.{index}": mbps,
        }
    status = await SnmpBackend(FakeReader(values)).async_get_status()
    assert [port.physical for port in status.ports.values()] == [expected, True]


@pytest.mark.parametrize("first", ["00005e005310", None])
async def test_socket_numbers(first: str | None) -> None:
    """A GWN7003 gives its sockets consecutive addresses, in another order than its interface names."""
    interfaces = [
        ("eth0", first, 0),
        ("eth0.1", "00005e005315", 0),
        ("eth0.4", "00005e005318", 1000),
        ("eth0.6", "00aabb012340", 0),
        ("eth0.7", "00aabb012340", 0),
        ("eth0.9", "00005e005310", 0),
        ("eth0.10", "00005e005311", 1000),
        ("eth0.11", "00005e0053f0", 1000),  # an address set by the user
        ("ae_wan", "00005e00531a", 0),
        ("br-lan", "00005e005310", 0),
    ]
    values: dict = {}
    for index, (name, mac, speed) in enumerate(interfaces, 1):
        values |= {
            f"{oids.IF_DESCR}.{index}": name.encode(),
            f"{oids.IF_TYPE}.{index}": 6,
            f"{oids.IF_CONNECTOR_PRESENT}.{index}": 1,
            f"{oids.IF_OPER_STATUS}.{index}": 1 if speed or name == "eth0" else 2,
            f"{oids.IF_HIGH_SPEED}.{index}": speed,
            f"{oids.IF_PHYS_ADDRESS}.{index}": bytes.fromhex(mac or ""),
        }
    ports = (await SnmpBackend(FakeReader(values)).async_get_status()).ports
    expected = {"eth0.1": 6, "eth0.4": 9, "eth0.9": 1, "eth0.10": 2, "eth0.11": None, "ae_wan": 11}
    if first is None:
        expected = dict.fromkeys(expected)
    assert {key: port.number for key, port in ports.items() if port.physical} == expected


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["GE 1", "GE 2", "Vlan 1"], [1, 2, None]),  # GWN7711P
        (["GE 1", "GE 2", "XGE 1"], [None, None, None]),  # "Port 1" could be two sockets
        (["GE 1", "GE 1"], [None, None]),
        (["eth0", "eth1"], [None, None]),
    ],
)
async def test_numbers_in_names(names: list[str], expected: list[int | None]) -> None:
    """A switch tells its socket numbers in the names of its ports, if all have the same kind of name."""
    status = await SnmpBackend(FakeReader(_switch_values(*names))).async_get_status()
    assert [port.number for port in status.ports.values()] == expected


def _switch_values(*names: str) -> dict[str, SnmpValue]:
    """Return a switch with these ports."""
    values: dict[str, SnmpValue] = {}
    for index, name in enumerate(names, 1):
        values |= {
            f"{oids.IF_DESCR}.{index}": name.encode(),
            f"{oids.IF_TYPE}.{index}": 53 if name.startswith("Vlan") else 6,
            f"{oids.IF_OPER_STATUS}.{index}": 1,
        }
    return values


# Port 1 supplies 5.4 W, port 2 searches for a device, port 3 can't supply power.
PSE_STATES: dict[str, SnmpValue] = {f"{oids.PSE_PORT_STATUS}.1.1": 3, f"{oids.PSE_PORT_STATUS}.1.2": 2}
PSE_POWER: dict[str, SnmpValue] = {f"{oids.GS_PSE_PORT_POWER}.{port}": power for port, power in ((1, 5400), (2, 0))}


@pytest.mark.parametrize(
    ("power", "expected"),
    [
        ({}, [(None, None)] * 3),
        (PSE_STATES, [(True, None), (False, None), (None, None)]),
        (PSE_POWER, [(True, 5.4), (False, 0), (None, None)]),
        (PSE_STATES | PSE_POWER, [(True, 5.4), (False, 0), (None, None)]),
        # The state decides: a device can take so little that the power is rounded to 0.
        (PSE_STATES | {f"{oids.GS_PSE_PORT_POWER}.1": 0}, [(True, 0), (False, None), (None, None)]),
        ({f"{oids.PSE_PORT_STATUS}.1.1": b"?"}, [(None, None)] * 3),
    ],
)
@pytest.mark.parametrize("names", [("GE 1", "GE 2", "GE 3"), ("GE 1", "GE 2", "XGE 1")])
async def test_power_over_ethernet(names: tuple[str, ...], power: dict[str, SnmpValue], expected: list) -> None:
    """Ports tell if they supply power, as far as the device knows, also next to ports of another kind."""
    status = await SnmpBackend(FakeReader(_switch_values(*names) | power)).async_get_status()
    assert [(port.powering, port.power_watts) for port in status.ports.values()] == expected


async def test_power_only_for_sockets() -> None:
    """An interface without a socket supplies no power, even if its number is in the table."""
    values = _switch_values("GE 1", "Vlan 2") | {f"{oids.PSE_PORT_STATUS}.1.2": 3}
    status = await SnmpBackend(FakeReader(values)).async_get_status()
    assert [port.powering for port in status.ports.values()] == [None, None]


@pytest.mark.parametrize("error", [GwnAuthError("noAccess"), GwnConnectionError("no answer")])
async def test_power_fails(error: GwnError) -> None:
    """If only the power can't be read, it is unknown and the rest still works."""

    class Reader(FakeReader):
        async def walk(self, oid: str) -> dict[str, SnmpValue]:
            if oid == oids.GS_PSE_PORT_POWER:
                raise error
            return await super().walk(oid)

    status = await SnmpBackend(Reader(_switch_values("GE 1") | PSE_STATES | PSE_POWER)).async_get_status()
    assert [(port.link, port.powering, port.power_watts) for port in status.ports.values()] == [(True, None, None)]


async def test_status_of_simple_device() -> None:
    """Small counters, missing names, equal names and unknown states work."""
    status = await SnmpBackend(
        FakeReader(
            {
                f"{oids.SYS_UPTIME}.0": 200,
                f"{oids.IF_DESCR}.1": b"port",
                f"{oids.IF_DESCR}.2": b"port",
                f"{oids.IF_OPER_STATUS}.1": 1,
                f"{oids.IF_OPER_STATUS}.2": 4,
                f"{oids.IF_OPER_STATUS}.3": 5,
                f"{oids.IF_IN_OCTETS}.1": 5,
                f"{oids.IF_OUT_OCTETS}.1": 6,
            }
        )
    ).async_get_status()
    assert status.uptime_seconds == 2
    assert list(status.ports) == ["port", "port_2", "Interface 3"]
    assert status.ports["port"].counter_bits == 32
    assert (status.ports["port"].rx_bytes, status.ports["port"].tx_bytes) == (5, 6)
    assert status.ports["port_2"].link is None
    assert status.ports["port"].enabled is None


ADMIN = f"{oids.IF_ADMIN_STATUS}.2"


async def _backend() -> tuple[SnmpBackend, FakeReader]:
    reader = FakeReader(load_walk("router_synthetic.snmp"))
    backend = SnmpBackend(reader)
    await backend.async_get_status()
    return backend, reader


async def test_wifi_clients() -> None:
    """Only access points count their clients, and only by row, without reading who they are."""
    backend, reader = await _backend()
    assert await backend.async_get_wifi_clients() is None

    values: dict[str, SnmpValue] = {f"{oids.GS_AP_MAC}.0": b"00:00:5E:00:53:02"}
    reader = FakeReader(values)
    backend = SnmpBackend(reader)
    assert await backend.async_get_wifi_clients() == 0
    values |= {f"{oids.GS_AP_CLIENTS}.1": 1, f"{oids.GS_AP_CLIENTS}.2": 2}
    assert await backend.async_get_wifi_clients() == 2
    reader.error = GwnConnectionError("no answer")
    with pytest.raises(GwnConnectionError):
        await backend.async_get_wifi_clients()


def _access_point(*signals: int) -> FakeReader:
    """Return an access point with two radios and a client for each signal."""
    values: dict[str, SnmpValue] = {
        f"{oids.GS_AP_MAC}.0": b"00:00:5E:00:53:02",
        f"{oids.GS_AP_RADIO_CHANNEL}.1": 11,
        f"{oids.GS_AP_RADIO_CHANNEL}.2": 36,
    }
    for row, signal in enumerate(signals, 1):
        values[f"{oids.GS_AP_CLIENT_MAC}.{row}"] = f"00:00:5E:00:54:{row:02X}".encode()
        values[f"{oids.GS_AP_CLIENT_SIGNAL}.{row}"] = signal
    return FakeReader(values)


async def test_radios() -> None:
    """Only access points have radios. A radio that is turned off has no channel."""
    backend, _ = await _backend()
    assert await backend.async_get_radios() == []
    reader = _access_point()
    backend = SnmpBackend(reader)
    assert await backend.async_get_radios() == [RadioStatus("1", 11), RadioStatus("2", 36)]
    reader.values[f"{oids.GS_AP_RADIO_CHANNEL}.2"] = 0
    assert await backend.async_get_radios() == [RadioStatus("1", 11), RadioStatus("2", None)]


async def test_client_signals() -> None:
    """Signals are read with the addresses they belong to. A signal in another unit is left out."""
    backend, _ = await _backend()
    assert await backend.async_get_client_signals() is None
    assert await SnmpBackend(_access_point()).async_get_client_signals() == []

    reader = _access_point(14, 0, -70, 67)
    reader.values |= {f"{oids.GS_AP_CLIENT_MAC}.5": b"", f"{oids.GS_AP_CLIENT_SIGNAL}.5": 30}
    clients = await SnmpBackend(reader).async_get_client_signals()
    assert clients == [WifiClient("00:00:5e:00:54:01", 14), WifiClient("00:00:5e:00:54:04", 67)]
    assert "00:00:5e" not in repr(clients)


async def test_client_leaves_while_reading() -> None:
    """The signal of one client is never taken for the one of another."""
    reader = _access_point(14, 40, 67)
    walk = reader.walk

    async def leave(oid: str) -> dict[str, SnmpValue]:
        if oid == oids.GS_AP_CLIENT_SIGNAL:  # the second client is gone, and the third one takes its row
            for column in (oids.GS_AP_CLIENT_MAC, oids.GS_AP_CLIENT_SIGNAL):
                reader.values[f"{column}.2"] = reader.values.pop(f"{column}.3")
        return await walk(oid)

    with patch.object(reader, "walk", leave):
        clients = await SnmpBackend(reader).async_get_client_signals()
    assert clients == [WifiClient("00:00:5e:00:54:01", 14)]


async def test_wifi_requests() -> None:
    """Every row costs requests, so only what is needed is read."""
    reader = _access_point(*range(20, 37))
    backend = SnmpBackend(reader)
    await backend.async_get_wifi_clients()
    reader.requests = 0
    await backend.async_get_radios()
    assert len(await backend.async_get_client_signals() or []) == 17
    assert reader.requests == 3 + 3 * 18


COUNTERS = {
    f"{oids.IF_IN_ERRORS}.2": 1,
    f"{oids.IF_OUT_ERRORS}.2": 2,
    f"{oids.IF_IN_DISCARDS}.2": 3,
    f"{oids.IF_OUT_DISCARDS}.2": 4,
    f"{oids.IF_HC_IN_BROADCAST}.2": 5,
}


async def test_counters() -> None:
    """Only the ports asked for are read, with one request for each value."""
    backend, reader = await _backend()
    reader.values |= COUNTERS | {f"{oids.IF_IN_ERRORS}.7": 9}
    assert await backend.async_get_counters(["eth0", "gone"]) == {"eth0": PortCounters(1, 2, 3, 4, 5)}
    assert sorted(reader.gets) == sorted(COUNTERS)

    reader.values = {}
    assert await backend.async_get_counters(["eth0"]) == {"eth0": PortCounters()}


CPU = {f"{oids.CPU_IDLE}.0": 900, f"{oids.CPU_WAIT}.0": 10} | {f"{oid}.0": 6 for oid in oids.CPU_BUSY}
MEMORY = {f"{oids.MEM_TOTAL}.0": 1000, f"{oids.MEM_FREE}.0": 300}


@pytest.mark.parametrize(
    ("values", "expected", "used", "requests"),
    [
        ({}, SystemStatus(), None, 2),
        (CPU, SystemStatus(940, 910), None, 8),
        ({f"{oids.CPU_IDLE}.0": 900}, SystemStatus(900, 900), None, 8),
        ({f"{oids.CPU_IDLE}.0": 0}, SystemStatus(), None, 2),  # the SNMP service has just started
        (MEMORY, SystemStatus(None, None, 1000, 300), 70, 6),
        (
            MEMORY | {f"{oids.MEM_BUFFERS}.0": 50, f"{oids.MEM_CACHED}.0": 150},
            SystemStatus(None, None, 1000, 500),
            50,
            6,
        ),
        (CPU | MEMORY | {f"{oids.MEM_AVAILABLE}.0": 400}, SystemStatus(940, 910, 1000, 400), 60, 9),
        ({f"{oids.MEM_TOTAL}.0": 1000}, SystemStatus(memory_total=1000), None, 4),
        ({f"{oids.MEM_TOTAL}.0": 0}, SystemStatus(memory_total=0), None, 2),
    ],
)
async def test_system(values: dict[str, SnmpValue], expected: SystemStatus, used: float | None, requests: int) -> None:
    """CPU and memory are read as far as they exist, and a device without them is asked only twice."""
    reader = FakeReader(values)
    system = await SnmpBackend(reader).async_get_system()
    assert system == expected
    assert memory_percent(system) == (None if used is None else pytest.approx(used))
    assert len(reader.gets) == requests


async def test_set_port() -> None:
    """Only the setting of the chosen port is written."""
    backend, reader = await _backend()
    await backend.async_set_port_enabled("eth0", False)
    assert (await backend.async_get_status()).ports["eth0"].enabled is False
    await backend.async_set_port_enabled("eth0", True)
    assert (await backend.async_get_status()).ports["eth0"].enabled is True
    assert reader.writes == [(ADMIN, 2), (ADMIN, 1)]


async def test_set_port_answer_lost() -> None:
    """A change that took effect is no error, even if its answer did not arrive."""
    backend, reader = await _backend()
    reader.silent = True
    await backend.async_set_port_enabled("eth0", False)
    assert (await backend.async_get_status()).ports["eth0"].enabled is False


async def test_uplink_stays_on() -> None:
    """The port with the internet connection can be turned on, but not off."""
    backend, reader = await _backend()
    assert await backend.async_get_uplinks() == set()
    reader.values[f"{oids.CIDR_DEFAULT_ROUTE_IF_INDEX}.192.0.2.254"] = 2
    assert await backend.async_get_uplinks() == {"eth0"}
    with pytest.raises(GwnUplinkError):
        await backend.async_set_port_enabled("eth0", False)
    assert reader.writes == []
    await backend.async_set_port_enabled("eth0", True)
    assert reader.writes == [(ADMIN, 1)]


async def test_other_routes_are_no_uplink() -> None:
    """A route to a network inside does not count, nor does the old table, where a GWN7711P always says 1."""
    backend, reader = await _backend()
    reader.values["1.3.6.1.2.1.4.24.4.1.5.10.0.0.0.255.0.0.0.0.0.0.0.0"] = 2
    reader.values["1.3.6.1.2.1.4.21.1.2.0.0.0.0"] = 2
    assert await backend.async_get_uplinks() == set()


async def test_renumbered_port() -> None:
    """After a restart the number may belong to another port, which must not be touched."""
    backend, reader = await _backend()
    reader.values[f"{oids.IF_NAME}.2"] = b"eth1"
    with pytest.raises(GwnError, match="renumbered"):
        await backend.async_set_port_enabled("eth0", False)
    assert reader.writes == []


async def test_set_port_fails() -> None:
    """Every way in which a device does not follow is an error."""
    backend, reader = await _backend()
    with pytest.raises(GwnError, match="does not list"):
        await backend.async_set_port_enabled("eth9", False)
    reader.forgets = True
    with pytest.raises(GwnWriteError, match="did not keep"):
        await backend.async_set_port_enabled("eth0", False)
    reader.silent = True  # a GWN7711P whose community may only read
    with pytest.raises(GwnWriteError, match="no answer to the change"):
        await backend.async_set_port_enabled("eth0", False)
    reader.refuses = True
    with pytest.raises(GwnWriteError, match="noAccess"):
        await backend.async_set_port_enabled("eth0", False)
    reader.error = GwnConnectionError("no answer")
    with pytest.raises(GwnConnectionError):
        await backend.async_set_port_enabled("eth0", False)
