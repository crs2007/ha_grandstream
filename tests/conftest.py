# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Shared test helpers."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.grandstream.backends.base import GwnConnectionError, GwnError, GwnWriteError
from custom_components.grandstream.backends.snmp import SnmpValue
from custom_components.grandstream.const import DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"
MAC = "00:00:5e:00:53:01"
ENTRY_DATA = {"host": "192.0.2.1", "port": 161, "snmp_version": "2c", "community": "example-secret"}


def load_walk(name: str) -> dict[str, SnmpValue]:
    """Read a recording made by scripts/probe.py."""
    values: dict[str, SnmpValue] = {}
    for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        oid, _, rest = line.partition(" = ")
        kind, _, raw = rest.partition(": ")
        values[oid] = {"INT": int, "HEX": bytes.fromhex, "TEXT": str.encode}.get(kind, str)(raw)
    return values


class FakeReader:
    """A device that answers from a dictionary."""

    def __init__(self, values: dict[str, SnmpValue]) -> None:
        """Start with the given values."""
        self.values = values
        self.error: GwnError | None = None
        self.closed = 0
        self.writes: list[tuple[str, int]] = []
        self.gets: list[str] = []
        self.requests = 0  # of all kinds of reading
        self.refuses = False
        self.forgets = False
        self.silent = False

    async def walk(self, oid: str) -> dict[str, SnmpValue]:
        """Return everything below oid."""
        found = self._below(oid)
        self.requests += len(found) + 1  # the last answer is outside
        return found

    def _below(self, oid: str) -> dict[str, SnmpValue]:
        if self.error:
            raise self.error
        return {key[len(oid) + 1 :]: value for key, value in self.values.items() if key.startswith(f"{oid}.")}

    async def scalar(self, oid: str) -> SnmpValue | None:
        """Return the first value below oid."""
        self.requests += 1
        return next(iter(self._below(oid).values()), None)

    async def get(self, oid: str) -> SnmpValue | None:
        """Return the value of one object."""
        self.gets.append(oid)
        self.requests += 1
        if self.error:
            raise self.error
        return self.values.get(oid)

    async def write(self, oid: str, value: int) -> None:
        """Change a value, unless the device refuses or forgets it."""
        if self.error:
            raise self.error
        if self.refuses:
            raise GwnWriteError("noAccess")
        self.writes.append((oid, value))
        if not self.forgets:
            self.values[oid] = value
        if self.silent:
            raise GwnConnectionError("no answer to the change")

    def close(self) -> None:
        """Count how often the connection was released."""
        self.closed += 1


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration."""


@pytest.fixture
def router() -> Generator[FakeReader]:
    """Replace the network with a synthetic router."""
    reader = FakeReader(load_walk("router_synthetic.snmp"))
    with patch("custom_components.grandstream.coordinator.PysnmpReader", return_value=reader):
        yield reader


@pytest.fixture
def entry() -> MockConfigEntry:
    """Return a configured router."""
    return MockConfigEntry(domain=DOMAIN, title="Example router", unique_id=MAC, data=ENTRY_DATA)


@pytest.fixture
def entity_registry_enabled_by_default() -> Generator[None]:
    """Turn on entities that are disabled by default."""
    with patch("homeassistant.helpers.entity.Entity.entity_registry_enabled_default", return_value=True):
        yield
