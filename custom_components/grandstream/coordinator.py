# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Polls one device and turns its counters into rates."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace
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
    PortStatus,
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
