# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Finds which port leads to which device.

The devices name no neighbours over SNMP. But what leaves one end of a cable arrives at the other
end, so two ports whose counters grow by the same amounts, in both directions, are connected.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import combinations
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from .backends.base import PortStatus
from .const import DOMAIN

WINDOW = 1200.0  # seconds: in 10 minutes, bursts still make the ends of a cable differ by up to 11%
MIN_POLLS = 20  # per window: a slowly polled device needs longer ones
MIN_BYTES = 100_000  # in each direction, or nearly idle ports would look alike
MAX_DIFFERENCE = 0.03  # between the ends of a cable
MIN_RIVAL_DIFFERENCE = 0.10  # any other pair must differ by more, or nothing is certain
WINDOWS = 2  # in a row, to believe or to drop a link. Each starts in the middle of the one before.
EARLY = 0.25  # part of a window after which its first matches are shown as likely

_SAVE_DELAY = 1  # changes are rare, and finding a lost link again takes long
_SAMPLES = 40  # per window
_LOOK_STEP = 0.05  # part of a window between two looks for likely links
_RESTARTED = timedelta(minutes=1)  # the start time moves a little with every poll

type PortId = tuple[str, str]  # MAC address of the device, key of the port
type Pair = tuple[PortId, PortId]  # in ascending order


@dataclass(frozen=True, slots=True)
class PortTraffic:
    """What one connected port transferred within a window, in bytes."""

    rx: float
    tx: float
    speed: int | None = None


@dataclass(frozen=True, slots=True)
class Link:
    """A known connection between two devices."""

    ends: Pair
    manual: bool
    difference: float | None = None  # of the traffic when it was last compared
    likely: bool = False  # found in a part of a window: shown, but not remembered


def _pair(one: PortId, other: PortId) -> Pair:
    return (one, other) if one < other else (other, one)


def _directions(one: PortTraffic, other: PortTraffic) -> tuple[tuple[float, float], tuple[float, float]]:
    return (one.tx, other.rx), (other.tx, one.rx)


def _relative(sent: float, received: float) -> float:
    larger = max(sent, received)
    return abs(sent - received) / larger if larger else 0.0


def _speeds_differ(one: PortTraffic, other: PortTraffic) -> bool:
    return bool(one.speed and other.speed and one.speed != other.speed)


def difference(one: PortTraffic, other: PortTraffic) -> float:
    """Return how much two ports differ as ends of one cable: 0 is equal, 1 is nothing in common."""
    if _speeds_differ(one, other):
        return 1.0
    return max(_relative(*direction) for direction in _directions(one, other))


def contradicts(one: PortTraffic, other: PortTraffic) -> bool:
    """Return True if two ports can't be the ends of one cable. Little traffic proves nothing."""
    return _speeds_differ(one, other) or any(
        max(direction) >= MIN_BYTES and _relative(*direction) > MIN_RIVAL_DIFFERENCE
        for direction in _directions(one, other)
    )


def match_ports(traffic: Mapping[PortId, PortTraffic]) -> dict[Pair, float]:
    """Return the pairs of ports that must be connected, with their difference.

    A pair counts only if no other port comes close to either end. A device that only passes on the
    traffic of another one makes three ports alike, so these stay unknown.
    """
    alike: dict[PortId, list[PortId]] = {port: [] for port in traffic}
    differences: dict[Pair, float] = {}
    for one, other in combinations(sorted(traffic), 2):
        if one[0] == other[0]:  # the same device
            continue
        found = difference(traffic[one], traffic[other])
        if found <= MIN_RIVAL_DIFFERENCE:
            alike[one].append(other)
            alike[other].append(one)
            differences[one, other] = found
    return {
        (one, other): found
        for (one, other), found in differences.items()
        if found <= MAX_DIFFERENCE
        and len(alike[one]) == len(alike[other]) == 1
        and min(min(direction) for direction in _directions(traffic[one], traffic[other])) >= MIN_BYTES
    }


@dataclass(slots=True)
class _History:
    """The counters of one port since it was connected."""

    speed: int | None
    times: list[float] = field(default_factory=list)
    counters: list[tuple[int, int]] = field(default_factory=list)  # received, sent

    def is_reset(self, now: tuple[int, int]) -> bool:
        """Return True if the counters started again."""
        return any(new < old for new, old in zip(now, self.counters[-1], strict=True))

    def at(self, time: float, max_gap: float) -> tuple[float, float] | None:
        """Return the counters at a time between two polls, None if they are not known well enough."""
        index = bisect_left(self.times, time)
        if index == len(self.times):
            return None
        after = self.times[index]
        if after == time:
            return self.counters[index]
        if index == 0 or after - self.times[index - 1] > max_gap:
            return None
        before = self.times[index - 1]
        part = (time - before) / (after - before)
        old, new = self.counters[index - 1], self.counters[index]
        return old[0] + (new[0] - old[0]) * part, old[1] + (new[1] - old[1]) * part

    def traffic(self, start: float, end: float) -> PortTraffic | None:
        """Return about what was transferred in a window, None if the port was not connected all the time.

        This is the growth from the average of the first half to that of the second half, which is half
        of the traffic if that is steady. The counters at the start and end alone would not do: the ends
        of a cable are read at different moments, and a burst in between makes them differ by a lot.
        """
        step = (end - start) / _SAMPLES
        counters = []
        for number in range(_SAMPLES):
            found = self.at(start + (number + 0.5) * step, max_gap=(end - start) / 4)
            if found is None:
                return None
            counters.append(found)
        half = _SAMPLES // 2
        rx, tx = (2 * (sum(values[half:]) - sum(values[:half])) / half for values in zip(*counters, strict=True))
        return PortTraffic(rx, tx, self.speed)

    def forget_before(self, time: float) -> None:
        """Drop what no later window needs."""
        index = max(0, bisect_left(self.times, time) - 1)
        del self.times[:index], self.counters[:index]


@dataclass(slots=True)
class _Device:
    """What is remembered of a device."""

    interval: float
    measured: float
    started: datetime | None
    online: bool = True
    links: dict[str, bool | None] = field(default_factory=dict)
    history: dict[str, _History] = field(default_factory=dict)

    def add(self, time: float, ports: Mapping[str, PortStatus], uplinks: Iterable[str]) -> None:
        """Add the counters of one poll."""
        self.measured = time
        self.links = {key: port.link for key, port in ports.items()}
        usable = {
            key: port
            for key, port in ports.items()
            # 32-bit counters can overflow several times between two polls.
            if port.physical and port.link and port.counter_bits == 64 and key not in uplinks
        }
        for key in self.history.keys() - usable.keys():
            del self.history[key]
        for key, port in usable.items():
            if port.rx_bytes is None or port.tx_bytes is None:
                self.history.pop(key, None)
                continue
            now = (port.rx_bytes, port.tx_bytes)
            history = self.history.get(key)
            if history is None or history.speed != port.speed_mbps or history.is_reset(now):
                history = self.history[key] = _History(port.speed_mbps)
            history.times.append(time)
            history.counters.append(now)


class Topology:
    """The connections between all devices: found by comparing traffic, or set by the user."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start without any connection."""
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.topology")
        self._learned: dict[Pair, float | None] = {}
        self._manual: dict[PortId, PortId | None] = {}  # None: something that is not one of our devices
        self._devices: dict[str, _Device] = {}
        self._start: float | None = None  # of the current window
        self._looked: float | None = None  # when a part of the current window was last compared
        self._likely: dict[Pair, float] = {}
        self._agreed: dict[Pair, int] = {}  # windows in a row
        self._contradicted: dict[Pair, int] = {}
        self._listeners: list[CALLBACK_TYPE] = []

    async def async_load(self) -> None:
        """Read the connections that were known before the restart."""
        data = await self._store.async_load() or {}
        self._learned = {_pair((a, b), (c, d)): None for a, b, c, d in data.get("learned", [])}
        self._manual = {(mac, key): tuple(other) if other else None for mac, key, other in data.get("manual", [])}

    @callback
    def _async_save(self) -> None:
        self._store.async_delay_save(
            lambda: {
                "learned": [[*one, *other] for one, other in self._learned],
                "manual": [[*port, list(other) if other else None] for port, other in self._manual.items()],
            },
            _SAVE_DELAY,
        )

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call a function after every poll and every change. Returns a function that stops it."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _async_notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @property
    def links(self) -> list[Link]:
        """Return all known connections. What the user set replaces what was found."""
        manual = {_pair(port, other) for port, other in self._manual.items() if other}
        links = [Link(pair, True) for pair in sorted(manual)]
        taken = set(self._manual)
        for pair in sorted(self._learned):
            if not taken & set(pair):
                links.append(Link(pair, False, self._learned[pair]))
        taken.update(port for pair in self._learned for port in pair)
        for pair in sorted(self._likely):
            if not taken & set(pair):
                links.append(Link(pair, False, self._likely[pair], likely=True))
        return links

    @property
    def wait(self) -> float | None:
        """Return the seconds until the first comparison, None if there was one."""
        if self._start is None or self._looked is not None:
            return None
        online = [device.measured for device in self._devices.values() if device.online]
        return max(0.0, self._start + self._length * EARLY - min(online)) if online else None

    def is_manual(self, port: PortId) -> bool:
        """Return True if the user set what this port is connected to."""
        return port in self._manual

    @callback
    def async_connect(self, port: PortId, other: PortId | None) -> None:
        """Set what a port is connected to: another port, or None for something else."""
        self._release(port)
        if other:
            self._release(other)
            self._manual[other] = port
        self._manual[port] = other
        self._async_save()
        self._async_notify()

    @callback
    def async_set_automatic(self, port: PortId) -> None:
        """Forget what the user set for a port, also at its other end."""
        self._release(port)
        self._async_save()
        self._async_notify()

    def _release(self, port: PortId) -> None:
        if other := self._manual.pop(port, None):
            self._manual.pop(other, None)

    @callback
    def async_forget(self, mac: str) -> None:
        """Forget a device that was removed."""
        self._devices.pop(mac, None)
        for port in [port for port in self._manual if port[0] == mac]:
            self._release(port)
        for pair in [pair for pair in (*self._learned, *self._likely) if mac in (pair[0][0], pair[1][0])]:
            self._drop(pair)
        self._async_save()
        self._async_notify()

    def _drop(self, pair: Pair) -> None:
        self._learned.pop(pair, None)
        self._likely.pop(pair, None)
        self._agreed.pop(pair, None)
        self._contradicted.pop(pair, None)

    @callback
    def async_pause(self, mac: str) -> None:
        """Go on without a device that does not answer or is not loaded. Its connections stay."""
        if device := self._devices.get(mac):
            device.online = False
        self._async_notify()

    @callback
    def async_add_poll(
        self,
        mac: str,
        measured: float,
        interval: float,
        started: datetime | None,
        ports: Mapping[str, PortStatus],
        uplinks: Iterable[str],
    ) -> None:
        """Add the counters of a device, and compare all devices if a window is over."""
        device = self._devices.get(mac)
        if device and started and device.started and started - device.started > _RESTARTED:
            device = None  # its counters are new, even if they are already higher than before
        if device is None:
            device = self._devices[mac] = _Device(interval, measured, started)
            # Devices start one after another: wait for the last one instead of losing the first window.
            if self._start is None or measured - self._start < self._length / 2:
                self._start = measured
        elif device.online and measured <= device.measured:  # nothing was read, only a setting changed
            self._async_notify()
            return
        device.online = True
        device.interval = interval
        device.started = started
        device.add(measured, ports, uplinks)
        self._compare()
        self._async_notify()

    @property
    def _length(self) -> float:
        return max(WINDOW, MIN_POLLS * max(device.interval for device in self._devices.values() if device.online))

    def _compare(self) -> None:
        """Compare the traffic of all devices as far as they all were read."""
        start = self._start
        end = min(device.measured for device in self._devices.values() if device.online)
        length = self._length
        if start is None:
            return
        if end - start < length:
            since = end - self._looked if self._looked is not None else length
            if end - start >= length * EARLY and since >= length * _LOOK_STEP:
                self._looked = end
                self._guess(self._transferred(start, end))
            return
        self._start = end - length / 2
        traffic = self._transferred(start, end)
        for device in self._devices.values():
            for history in device.history.values():
                history.forget_before(self._start)
        before = set(self._learned)
        self._drop_wrong_links(traffic)
        matches = match_ports(traffic)
        self._agreed = {pair: self._agreed.get(pair, 0) + 1 for pair in matches}
        for pair, found in matches.items():
            if pair in self._learned or self._agreed[pair] >= WINDOWS:
                for old in [old for old in self._learned if old != pair and set(old) & set(pair)]:
                    self._drop(old)
                self._learned[pair] = found
        self._looked = end
        self._guess(traffic)
        if set(self._learned) != before:
            self._async_save()

    def _transferred(self, start: float, end: float) -> dict[PortId, PortTraffic]:
        """Return the traffic of all ports that can be compared and were not set by the user."""
        return {
            (mac, key): transferred
            for mac, device in self._devices.items()
            for key, history in device.history.items()
            if (mac, key) not in self._manual and (transferred := history.traffic(start, end))
        }

    def _is_wrong(self, pair: Pair, traffic: Mapping[PortId, PortTraffic]) -> bool | None:
        """Return whether two ports can't be connected, None if nothing tells."""
        one, other = pair
        if one in traffic and other in traffic:
            return contradicts(traffic[one], traffic[other])
        links = {device.links.get(key) for mac, key in pair if (device := self._devices.get(mac)) and device.online}
        return True if links == {True, False} else None  # both ends of a cable lose the link together

    def _drop_wrong_links(self, traffic: Mapping[PortId, PortTraffic]) -> None:
        """Forget found connections that were clearly wrong in several windows in a row."""
        for pair in list(self._learned):
            wrong = self._is_wrong(pair, traffic)
            if wrong is None:
                continue
            self._contradicted[pair] = self._contradicted.get(pair, 0) + 1 if wrong else 0
            if self._contradicted[pair] >= WINDOWS:
                self._drop(pair)

    def _guess(self, traffic: Mapping[PortId, PortTraffic]) -> None:
        """Remember what is likely connected, until it is certain or wrong."""
        matches = match_ports(traffic)
        matched = {port for pair in matches for port in pair}
        self._likely = {
            pair: found
            for pair, found in self._likely.items()
            if not matched & set(pair) and not self._is_wrong(pair, traffic)
        } | matches


DATA_TOPOLOGY: HassKey[Topology] = HassKey(DOMAIN)
