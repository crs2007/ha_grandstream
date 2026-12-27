# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Reading and interpreting SNMP values."""

from __future__ import annotations

import pytest

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnUnsupportedError
from custom_components.grandstream.backends.snmp import SnmpBackend, format_mac, text
from custom_components.grandstream.coordinator import counter_rate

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
    assert (eth0.rx_bytes, eth0.tx_bytes, eth0.counter_bits) == (1000000, 2000000, 64)
    assert (status.ports["br-lan"].physical, status.ports["br-lan"].link) == (False, False)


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
