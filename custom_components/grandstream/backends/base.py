# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""What every backend offers, independent of the protocol behind it."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field


class GwnError(Exception):
    """Base class for backend errors."""


class GwnConnectionError(GwnError):
    """The device did not answer."""


class GwnAuthError(GwnError):
    """The device rejected the credentials."""


class GwnUnsupportedError(GwnError):
    """The device answers, but is not a Grandstream networking device."""


class GwnWriteError(GwnError):
    """The device refused to change a setting, or did not keep the change."""


class GwnUplinkError(GwnWriteError):
    """The port carries the internet connection, so it is not turned off."""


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
    enabled: bool | None = None  # the setting, not the link: a port without a cable can be enabled
    powering: bool | None = None  # supplies power over the cable (PoE), None if the device does not tell
    power_watts: float | None = None


@dataclass(frozen=True, slots=True)
class PortCounters:
    """What went wrong on a port since the device started, and its broadcasts. None if the device does not count it."""

    in_errors: int | None = None
    out_errors: int | None = None
    in_discards: int | None = None
    out_discards: int | None = None
    in_broadcast: int | None = None


@dataclass(frozen=True, slots=True)
class SystemStatus:
    """CPU time since the device started, in ticks of all processors together, and memory in kB."""

    cpu_ticks: int | None = None
    cpu_idle_ticks: int | None = None
    memory_total: int | None = None
    memory_available: int | None = None


@dataclass(frozen=True, slots=True)
class RadioStatus:
    """One radio of an access point."""

    key: str
    channel: int | None = None


@dataclass(frozen=True, slots=True)
class WifiClient:
    """A client of an access point. Its address stays in memory: never store, log or show it."""

    mac: str = field(repr=False)
    signal: int  # higher is better. The unit is not known, but it is not dBm.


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
    async def async_get_firmware(self) -> str | None:
        """Read the installed firmware, which changes with an update. Raises a GwnError if there is no answer."""

    @abstractmethod
    async def async_get_status(self) -> DeviceStatus:
        """Read the current state. Raises a GwnError if the device does not answer."""

    @abstractmethod
    async def async_get_uptime(self) -> float | None:
        """Return the seconds since the device started. Raises a GwnError if there is no answer."""

    @abstractmethod
    async def async_get_counters(self, keys: Iterable[str]) -> dict[str, PortCounters]:
        """Read the error counters of these ports, as far as the device lists them."""

    @abstractmethod
    async def async_get_system(self) -> SystemStatus:
        """Read the load of the device, as far as it tells."""

    @abstractmethod
    async def async_get_uplinks(self) -> set[str]:
        """Return the keys of the ports with the internet connection, as far as the device tells."""

    @abstractmethod
    async def async_get_wifi_clients(self) -> int | None:
        """Return the number of connected Wi-Fi clients, or None if the device is no access point."""

    @abstractmethod
    async def async_get_radios(self) -> list[RadioStatus]:
        """Return the radios of an access point. Other devices have none."""

    @abstractmethod
    async def async_get_client_signals(self) -> list[WifiClient] | None:
        """Return the clients whose signal is known, or None if the device is no access point."""

    @abstractmethod
    async def async_set_port_enabled(self, key: str, enabled: bool) -> None:
        """Turn a port on or off. Raises a GwnError if the device does not confirm the change."""

    @abstractmethod
    def close(self) -> None:
        """Release the connection."""
