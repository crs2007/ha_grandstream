# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Polls one device and turns its counters into rates."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import logging
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .backends.base import (
    DeviceIdentity,
    DeviceStatus,
    GwnAuthError,
    GwnBackend,
    GwnError,
    GwnUplinkError,
    GwnWriteError,
    PortCounters,
    PortStatus,
    RadioStatus,
    SystemStatus,
    WifiClient,
)
from .backends.snmp import PysnmpReader, SnmpBackend, SnmpConfig
from .const import (
    CONF_AUTH_KEY,
    CONF_AUTH_PROTOCOL,
    CONF_COMMUNITY,
    CONF_PRIV_KEY,
    CONF_PRIV_PROTOCOL,
    CONF_SNMP_VERSION,
    CONF_WRITE_COMMUNITY,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Errors and load change slowly, and every value costs a request.
HEALTH_INTERVAL = timedelta(minutes=5)

# Requests to turn off different ports of a device within this many seconds count as one command.
OFF_WINDOW = 0.5

type GrandstreamConfigEntry = ConfigEntry[GrandstreamCoordinator]


async def async_create_backend(hass: HomeAssistant, data: Mapping[str, Any]) -> GwnBackend:
    """Create the connection described by config entry data."""
    config = SnmpConfig(
        host=data[CONF_HOST],
        port=int(data.get(CONF_PORT, DEFAULT_PORT)),
        version=data[CONF_SNMP_VERSION],
        community=data.get(CONF_COMMUNITY, ""),
        write_community=data.get(CONF_WRITE_COMMUNITY, ""),
        username=data.get(CONF_USERNAME, ""),
        auth_protocol=data.get(CONF_AUTH_PROTOCOL, "none"),
        auth_key=data.get(CONF_AUTH_KEY),
        priv_protocol=data.get(CONF_PRIV_PROTOCOL, "none"),
        priv_key=data.get(CONF_PRIV_KEY),
    )
    return SnmpBackend(await hass.async_add_executor_job(PysnmpReader, config))


@dataclass(frozen=True, slots=True)
class PortRates:
    """Throughput of one interface in bits per second."""

    rx: float | None = None
    tx: float | None = None


@dataclass(frozen=True, slots=True)
class GrandstreamData:
    """What the entities read."""

    started: datetime | None
    ports: dict[str, PortStatus]
    rates: dict[str, PortRates]
    uplinks: frozenset[str]  # ports with the internet connection, if the device tells
    wifi_clients: int | None  # None if the device is no access point
    measured: float  # monotonic time of the counters


@dataclass(frozen=True, slots=True)
class HealthData:
    """Values that are read less often. Empty as long as the device does not tell them."""

    counters: dict[str, PortCounters] = field(default_factory=dict)
    system: SystemStatus = SystemStatus()
    # By port. They compare two readings, so ports without a second one are missing.
    errors_per_hour: dict[str, float] = field(default_factory=dict)  # received and sent together
    received_errors_per_hour: dict[str, float] = field(default_factory=dict)
    discards_per_hour: dict[str, float] = field(default_factory=dict)  # received and sent together
    loads: dict[str, float] = field(default_factory=dict)  # part of the link speed, in the busier direction
    cpu_percent: float | None = None
    memory_percent: float | None = None
    radios: list[RadioStatus] = field(default_factory=list)
    clients: list[WifiClient] | None = None  # None if unknown, or if the device is no access point


def counter_rate(previous: int | None, current: int | None, bits: int, seconds: float) -> float | None:
    """Return bits per second between two byte counters, None if they can't be compared."""
    if previous is None or current is None or seconds <= 0:
        return None
    delta = current - previous
    if delta < 0:
        if bits != 32:  # a 64-bit counter never overflows in practice: it was reset
            return None
        delta += 2**32
    return delta * 8 / seconds


def per_hour(previous: PortCounters, current: PortCounters, names: Iterable[str], seconds: float) -> float | None:
    """Return how much some counters grew together per hour, None if they can't be compared.

    A smaller number means that the counter was reset: four billion errors don't happen between two readings.
    """
    pairs = [(getattr(previous, name), getattr(current, name)) for name in names]
    known = [(old, new) for old, new in pairs if old is not None and new is not None]
    if not known or seconds <= 0 or any(new < old for old, new in known):
        return None
    return float(sum(new - old for old, new in known) * 3600 / seconds)


def link_load(previous: PortStatus, current: PortStatus, seconds: float) -> float | None:
    """Return how much of the link speed was used, None if that is not known.

    Counters with 32 bits can overflow several times between two readings.
    """
    if not current.link or not current.speed_mbps or previous.speed_mbps != current.speed_mbps:
        return None
    if previous.counter_bits != 64 or current.counter_bits != 64:
        return None
    rates = [
        counter_rate(previous.rx_bytes, current.rx_bytes, 64, seconds),
        counter_rate(previous.tx_bytes, current.tx_bytes, 64, seconds),
    ]
    known = [rate for rate in rates if rate is not None]
    return max(known) / (current.speed_mbps * 1_000_000) if known else None


def cpu_percent(previous: SystemStatus, current: SystemStatus) -> float | None:
    """Return how busy the processors were between two readings, None if they can't be compared."""
    if (
        previous.cpu_ticks is None
        or previous.cpu_idle_ticks is None
        or current.cpu_ticks is None
        or current.cpu_idle_ticks is None
    ):
        return None
    # The counters have 32 bits: with four processors, the idle time overflows after about four months.
    ticks = (current.cpu_ticks - previous.cpu_ticks) % 2**32
    idle = (current.cpu_idle_ticks - previous.cpu_idle_ticks) % 2**32
    return 100 * (1 - idle / ticks) if idle <= ticks and ticks else None


def memory_percent(system: SystemStatus) -> float | None:
    """Return how much of the memory is in use, None if the device does not tell."""
    if not system.memory_total or system.memory_available is None:
        return None
    return 100 * (1 - system.memory_available / system.memory_total)


class GrandstreamCoordinator(DataUpdateCoordinator[GrandstreamData]):
    """Reads the state of one device."""

    config_entry: GrandstreamConfigEntry
    identity: DeviceIdentity

    def __init__(self, hass: HomeAssistant, entry: GrandstreamConfigEntry, backend: GwnBackend) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL.total_seconds())
            ),
        )
        self._backend = backend
        self.health = HealthCoordinator(hass, self, backend)
        self._previous: tuple[float, DeviceStatus] | None = None
        self._uplinks: frozenset[str] = frozenset()
        self._firmware_outdated = False  # read it again: the device restarted, perhaps for an update
        self._wifi_clients: int | None = None
        self._off_requests: dict[str, float] = {}  # when each port was last asked to turn off
        self._change_lock = asyncio.Lock()

    async def _async_setup(self) -> None:
        """Identify the device once."""
        try:
            self.identity = await self._backend.async_probe()
        except GwnError as err:
            raise self._translate(err) from err
        if self.identity.mac != self.config_entry.unique_id:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="wrong_device")

    async def _async_update_data(self) -> GrandstreamData:
        """Read the current state."""
        try:
            status = await self._backend.async_get_status()
        except GwnError as err:
            raise self._translate(err) from err

        now = monotonic()
        rates = self._rates(now, status)
        if self._restarted(status) and self.identity.firmware:
            self._firmware_outdated = True
        self._previous = (now, status)
        if self._firmware_outdated:
            await self._async_reread_firmware()
        started = None
        if status.uptime_seconds is not None:
            started = dt_util.utcnow() - timedelta(seconds=status.uptime_seconds)
        return GrandstreamData(
            started=started,
            ports=status.ports,
            rates=rates,
            uplinks=await self._async_get_uplinks(),
            wifi_clients=await self._async_get_wifi_clients(),
            measured=now,
        )

    async def _async_reread_firmware(self) -> None:
        """Show the firmware after an update. Tried again with the next poll if it can't be read yet."""
        try:
            firmware = await self._backend.async_get_firmware()
        except GwnError as err:
            _LOGGER.debug("Could not read the firmware: %s", err)
            return
        if firmware is None:
            return
        self._firmware_outdated = False
        if firmware != self.identity.firmware:
            self.identity = replace(self.identity, firmware=firmware)
            dr.async_get(self.hass).async_get_or_create(
                config_entry_id=self.config_entry.entry_id,
                identifiers={(DOMAIN, self.identity.mac)},
                sw_version=firmware,
            )

    async def _async_get_uplinks(self) -> frozenset[str]:
        """Return the ports with the internet connection. Only shown, so a failure does not fail the update."""
        try:
            self._uplinks = frozenset(await self._backend.async_get_uplinks())
        except GwnError as err:
            _LOGGER.debug("Could not read the default route: %s", err)
        return self._uplinks

    def _restarted(self, status: DeviceStatus) -> bool:
        """Return True if the device runs for a shorter time than at the last poll."""
        return self._previous is not None and (status.uptime_seconds or 0) < (self._previous[1].uptime_seconds or 0)

    async def _async_get_wifi_clients(self) -> int | None:
        """Return the number of Wi-Fi clients. Only shown, so a failure does not fail the update."""
        try:
            self._wifi_clients = await self._backend.async_get_wifi_clients()
        except GwnError as err:
            _LOGGER.debug("Could not count the Wi-Fi clients: %s", err)
        return self._wifi_clients

    def _rates(self, now: float, status: DeviceStatus) -> dict[str, PortRates]:
        if self._previous is None or self._restarted(status):  # after a restart, the counters are new
            return {}
        then, before = self._previous
        rates = {}
        for key, port in status.ports.items():
            old = before.ports.get(key)
            if old is None or old.counter_bits != port.counter_bits:
                continue
            rates[key] = PortRates(
                rx=counter_rate(old.rx_bytes, port.rx_bytes, port.counter_bits, now - then),
                tx=counter_rate(old.tx_bytes, port.tx_bytes, port.counter_bits, now - then),
            )
        return rates

    async def async_get_controllable_ports(self) -> list[str]:
        """Return the ports that may get a switch: not the one with the internet connection."""
        uplinks = await self._backend.async_get_uplinks()
        return [
            key
            for key, port in self.data.ports.items()
            if port.physical and port.enabled is not None and key not in uplinks
        ]

    async def async_turn_port_on(self, key: str) -> None:
        """Turn a port on. Never refused, and replaces a request to turn it off that still waits."""
        self._off_requests.pop(key, None)
        await self._async_set_port_enabled(key, True)

    async def async_turn_port_off(self, key: str) -> None:
        """Turn a port off, unless other ports of the device are to be turned off at the same moment.

        A group, a label or "all switches" reaches every port at once and could cut off the network.
        Each request waits for the others, so that the first port is not turned off either.
        """
        asked = self.hass.loop.time()
        self._off_requests[key] = asked
        await asyncio.sleep(OFF_WINDOW)
        if any(abs(other - asked) < OFF_WINDOW for port, other in self._off_requests.items() if port != key):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="several_ports_off")
        if self._off_requests.get(key) != asked:  # replaced by a newer request for this port
            return
        await self._async_set_port_enabled(key, False)

    async def _async_set_port_enabled(self, key: str, enabled: bool) -> None:
        """Change the setting of a port and show the result."""
        try:
            async with self._change_lock:
                await self._backend.async_set_port_enabled(key, enabled)
        except GwnError as err:
            # Never ask for new credentials here: they still work for reading.
            reason = "port_failed"
            if isinstance(err, GwnUplinkError):
                reason = "port_is_uplink"
            elif isinstance(err, GwnWriteError):
                reason = "port_refused"
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=reason, translation_placeholders={"error": str(err)}
            ) from err
        if port := self.data.ports.get(key):
            ports = {**self.data.ports, key: replace(port, enabled=enabled)}
            self.async_set_updated_data(replace(self.data, ports=ports))
        await self.async_request_refresh()  # the link follows the setting

    @staticmethod
    def _translate(err: GwnError) -> Exception:
        if isinstance(err, GwnAuthError):
            return ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth")
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        )


class HealthCoordinator(DataUpdateCoordinator[HealthData]):
    """Reads errors, load and Wi-Fi signals of the same device, less often.

    It never fails: whether the device answers is up to the other coordinator, and not every device has these values.
    """

    def __init__(self, hass: HomeAssistant, device: GrandstreamCoordinator, backend: GwnBackend) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=device.config_entry,
            name=f"{device.name} health",
            update_interval=HEALTH_INTERVAL,
        )
        self.data = HealthData()
        self._device = device
        self._backend = backend
        self._previous: tuple[float, float, HealthData, GrandstreamData] | None = None  # when, uptime, values, poll

    async def _async_update_data(self) -> HealthData:
        """Read the values and compare them with the reading before."""
        try:
            # First, because the counters start again with the device. A silent device is asked nothing else.
            uptime = await self._backend.async_get_uptime() or 0
        except GwnError as err:
            _LOGGER.debug("Could not read the uptime: %s", err)
            return HealthData()
        now = monotonic()
        ports = [key for key, port in self._device.data.ports.items() if port.physical]
        counters = await self._read("error counters", self._backend.async_get_counters(ports)) or {}
        system = await self._read("CPU and memory", self._backend.async_get_system()) or SystemStatus()
        data = HealthData(
            counters=counters,
            system=system,
            memory_percent=memory_percent(system),
            radios=await self._read("radios", self._backend.async_get_radios()) or [],
            clients=await self._read("signals of the Wi-Fi clients", self._backend.async_get_client_signals()),
        )
        poll = self._device.data
        if self._previous is not None and uptime >= self._previous[1]:
            then, _, before, old_poll = self._previous

            def grown(*names: str) -> dict[str, float]:
                rates = {
                    key: per_hour(before.counters[key], port, names, now - then)
                    for key, port in counters.items()
                    if key in before.counters
                }
                return {key: value for key, value in rates.items() if value is not None}

            loads = {
                key: link_load(old_poll.ports[key], poll.ports[key], poll.measured - old_poll.measured)
                for key in ports
                if key in old_poll.ports and key in poll.ports
            }
            data = replace(
                data,
                errors_per_hour=grown("in_errors", "out_errors"),
                received_errors_per_hour=grown("in_errors"),
                discards_per_hour=grown("in_discards", "out_discards"),
                loads={key: value for key, value in loads.items() if value is not None},
                cpu_percent=cpu_percent(before.system, system),
            )
        self._previous = (now, uptime, data, poll)
        return data

    @staticmethod
    async def _read[T](what: str, values: Awaitable[T]) -> T | None:
        """Return the values, or None if the device refuses them."""
        try:
            return await values
        except GwnError as err:
            _LOGGER.debug("Could not read %s: %s", what, err)
            return None
