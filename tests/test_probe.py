# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""The recording script must not leak private data."""

from __future__ import annotations

import importlib.util
import ipaddress
import re
from types import ModuleType

import pytest

from .conftest import FIXTURES

GS = "1.3.6.1.4.1.42397"


@pytest.fixture(scope="module")
def probe() -> ModuleType:
    """Load the script."""
    spec = importlib.util.spec_from_file_location("probe", FIXTURES.parent.parent / "scripts" / "probe.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_redaction(probe: ModuleType) -> None:
    """Names, addresses and unknown text are replaced; useful values stay."""
    lines = probe.render(
        [
            ("1.3.6.1.2.1.1.1.0", b"Linux smith-home 5.4.0 GWN7003"),
            ("1.3.6.1.2.1.1.2.0", "1.3.6.1.4.1.8072.3.2.10"),
            ("1.3.6.1.2.1.1.5.0", b"smith-home"),
            ("1.3.6.1.2.1.2.2.1.2.2", b"eth0"),
            ("1.3.6.1.2.1.2.2.1.6.2", bytes.fromhex("c074ad112233")),
            ("1.3.6.1.2.1.31.1.1.1.18.2", b"Smith family"),
            (f"{GS}.1.3.1.1.0", b"GWN7003"),
            (f"{GS}.1.3.1.3.0", b"C0:74:AD:11:22:33"),
            (f"{GS}.1.3.1.4.0", b"1.0.11.63"),
            (f"{GS}.1.1.2.4.0", b"1.0.25.30"),
            (f"{GS}.1.3.1.5.0", b"203.0.113.77;198.51.100.4"),
            (f"{GS}.1.3.1.9.0", b"20ABCDEF123456"),
            (f"{GS}.1.1.3.3.1.5.1", b"Smith WiFi"),
            (f"{GS}.1.1.3.3.1.6.1", b"-61"),
            (f"{GS}.1.1.3.3.1.3.1", "192.168.1.50"),
            (f"{GS}.1.1.3.3.1.2.192.116.173.17.34.51", 1),
            (f"{GS}.1.1.3.10.0.0.55", 1),
            (f"{GS}.1.1.3.3.1.2.5.83.109.105.116.104", 1),
        ],
        probe.Redactor(),
    )
    output = "\n".join(lines)
    for private in (
        "smith",
        "c074ad",
        "c0:74",
        "203.0.113",
        "198.51",
        "20ABCDEF",
        "192.168",
        "116.173",
        "10.0.0.55",
        "109.105",
    ):
        assert private.lower() not in output.lower(), private
    assert "1.3.6.1.2.1.2.2.1.2.2 = TEXT: eth0" in lines
    assert "1.3.6.1.2.1.1.2.0 = OID: 1.3.6.1.4.1.8072.3.2.10" in lines
    assert f"{GS}.1.3.1.1.0 = TEXT: GWN7003" in lines
    assert f"{GS}.1.3.1.4.0 = TEXT: 1.0.11.63" in lines
    assert f"{GS}.1.1.2.4.0 = TEXT: 1.0.25.30" in lines
    assert f"{GS}.1.1.3.3.1.6.1 = TEXT: -61" in lines
    # A device that puts its address where the firmware belongs is still protected.
    assert "203.0" not in probe.Redactor().value(f"{GS}.1.3.1.4.0", b"203.0.113.77")
    # The same address is recognizable in both notations.
    assert "1.3.6.1.2.1.2.2.1.6.2 = HEX: 00005e005301" in lines
    assert f"{GS}.1.3.1.3.0 = TEXT: 00:00:5E:00:53:01" in lines
    assert len({line.split(" = ")[0] for line in lines}) == len(lines)


def test_fixtures_hold_no_real_addresses() -> None:
    """Only documentation addresses may be committed."""
    documentation = [ipaddress.ip_network(net) for net in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]
    files = list(FIXTURES.iterdir())
    assert files
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                continue
            kind, _, value = line.partition(" = ")[2].partition(": ")
            for mac in re.findall(r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}", value) + (
                [value] if kind == "HEX" and len(value) == 12 else []
            ):
                digits = re.sub("[:-]", "", mac).lower()
                assert digits[2:10] == "005e0053" or digits in ("0" * 12, "f" * 12), f"{path.name}: {mac}"
            if kind == "IP":
                address = ipaddress.ip_address(value)
                assert (
                    any(address in net for net in documentation)
                    or address.is_unspecified
                    or address.is_loopback
                    or value.startswith("255.")
                ), f"{path.name}: {value}"
