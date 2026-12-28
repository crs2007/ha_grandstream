# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""What every backend offers, independent of the protocol behind it."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class GwnError(Exception):
    """Base class for backend errors."""


class GwnConnectionError(GwnError):
    """The device did not answer."""


class GwnAuthError(GwnError):
    """The device rejected the credentials."""


class GwnUnsupportedError(GwnError):
    """The device answers, but is not a Grandstream networking device."""


@dataclass(frozen=True, slots=True)
class DeviceIdentity:
    """What stays the same for a device between restarts."""

    mac: str
    name: str | None = None
    model: str | None = None
    firmware: str | None = None
    serial: str | None = None


@dataclass(frozen=True, slots=True)
class PortStatus:
    """One network interface; counters are totals, not rates."""

    key: str
    name: str
    physical: bool
    link: bool | None
    speed_mbps: int | None
    rx_bytes: int | None
    tx_bytes: int | None
    counter_bits: int
    number: int | None = None  # of the socket, if the device tells it


@dataclass(frozen=True, slots=True)
class DeviceStatus:
    """One poll of a device."""

    uptime_seconds: float | None
    ports: dict[str, PortStatus]


class GwnBackend(ABC):
    """A connection to one device."""

    @abstractmethod
    async def async_probe(self) -> DeviceIdentity:
        """Identify the device. Raises a GwnError if that is not possible."""

    @abstractmethod
    async def async_get_status(self) -> DeviceStatus:
        """Read the current state. Raises a GwnError if the device does not answer."""

    @abstractmethod
    def close(self) -> None:
        """Release the connection."""
