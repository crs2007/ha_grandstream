# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Finding which port leads to which device."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from math import sin
from random import Random
from typing import Any

from homeassistant.core import HomeAssistant
import pytest

from custom_components.grandstream.backends.base import PortStatus
from custom_components.grandstream.topology import (
    EARLY,
    MIN_POLLS,
    WINDOW,
    Pair,
    PortId,
    PortTraffic,
    Topology,
    contradicts,
    match_ports,
)

MB = 1_000_000
ROUTER, HALL, OFFICE = "router", "switch-hall", "switch-office"
INTERNET = (ROUTER, "p9")
FOUND = WINDOW / 60 * 1.5 + 2  # minutes until everything is found

# The network that was measured: what enters or leaves through the internet port, per access point.
CABLES: list[Pair] = [
    ((ROUTER, "p2"), (HALL, "p7")),
    ((ROUTER, "p4"), (OFFICE, "p6")),
    (("ap-1", "eth1"), (HALL, "p1")),
    (("ap-2", "eth1"), (OFFICE, "p1")),
    (("ap-3", "eth1"), (OFFICE, "p5")),
]


def _links(topology: Topology) -> dict[Pair, bool]:
    return {link.ends: link.manual for link in topology.links if not link.likely}


def _likely(topology: Topology) -> set[Pair]:
    return {link.ends for link in topology.links if link.likely}


def _pairs(*cables: Pair) -> set[Pair]:
    return {(min(cable), max(cable)) for cable in cables}


class Network:
    """Devices whose counters follow the traffic on their cables."""

    def __init__(self, topology: Topology, cables: list[Pair], interval: float = 30.0) -> None:
        """Connect the devices. Each cable has a different, changing traffic."""
        self.topology = topology
        self.interval = interval
        self.cables = list(cables)
        self.rates = {(min(cable), max(cable)): (40_000 * 1.6**i, 9_000 * 1.7**i) for i, cable in enumerate(cables)}
        self.counters: dict[PortId, list[float]] = {}
        self.unplugged: set[PortId] = set()
        self.speeds: dict[PortId, int] = {}
        self.silent: set[str] = set()
        self.bits = 64
        self.same_wave = False
        self.bursts: dict[Pair, int] = {}  # bytes that the second end sends at once, about every minute
        self.other: dict[PortId, tuple[float, float]] = {}
        devices = sorted({port[0] for cable in cables for port in cable})
        self.started = dict.fromkeys(devices, datetime(2027, 1, 1, tzinfo=UTC))
        self.now = 1000.0
        self.random = Random(1)  # noqa: S311
        for cable in cables:
            for port in cable:
                self.counters[port] = [5.0 * MB, 5.0 * MB]

    def add(self, port: PortId, rx: float = 0, tx: float = 0) -> None:
        """Add a port with a cable to something else, and its bytes per second."""
        self.counters[port] = [5.0 * MB, 5.0 * MB]
        self.other[port] = (rx, tx)

    def _pass_time(self, seconds: int) -> None:
        for _ in range(seconds):
            self.now += 1
            for number, (one, other) in enumerate(self.cables):
                if {one, other} & self.unplugged:
                    continue
                down, up = self.rates[min(one, other), max(one, other)]
                if self.random.random() < 1 / 60:
                    burst = self.bursts.get((one, other), 0) * self.random.uniform(0.2, 1.8)
                    self.counters[one][0] += burst
                    self.counters[other][1] += burst
                wave = 1 + 0.5 * sin(self.now / (37 + (0 if self.same_wave else 5 * number)))
                for port, received, sent in ((one, down, up), (other, up, down)):
                    self.counters[port][0] += received * wave
                    self.counters[port][1] += sent * wave
            for port, (received, sent) in self.other.items():
                self.counters[port][0] += received
                self.counters[port][1] += sent

    def poll(self, mac: str) -> None:
        """Read one device."""
        if mac in self.silent:
            self.topology.async_pause(mac)
            return
        connected = {port for cable in self.cables for port in cable} - self.unplugged | set(self.other)
        ports = {
            key: PortStatus(
                key,
                key,
                True,
                (device, key) in connected,
                self.speeds.get((device, key), 1000),
                int(rx),
                int(tx),
                self.bits,
            )
            for (device, key), (rx, tx) in self.counters.items()
            if device == mac
        }
        uplinks = {INTERNET[1]} if mac == ROUTER else set()
        self.topology.async_add_poll(mac, self.now, self.interval, self.started[mac], ports, uplinks)

    def run(self, minutes: float) -> None:
        """Poll all devices in turn, not at the same moment."""
        end = self.now + minutes * 60
        step = int(self.interval / len(self.started))
        while self.now < end:
            for mac in self.started:
                self._pass_time(step)
                self.poll(mac)


@pytest.fixture
def topology(hass: HomeAssistant) -> Topology:
    """Return an empty map."""
    return Topology(hass)


def test_match() -> None:
    """Ports match if both directions agree."""
    traffic = {
        ("a", "1"): PortTraffic(10 * MB, 2 * MB, 1000),
        ("b", "1"): PortTraffic(2.02 * MB, 9.9 * MB, 1000),
        ("b", "2"): PortTraffic(3 * MB, 9.9 * MB, 1000),
    }
    assert match_ports(traffic) == {(("a", "1"), ("b", "1")): pytest.approx(0.01, abs=0.001)}


@pytest.mark.parametrize(
    "other",
    [
        {("b", "1"): PortTraffic(2 * MB, 9.6 * MB, 1000)},  # 4% apart
        {("b", "1"): PortTraffic(10 * MB, 2 * MB, 1000)},  # the same direction, not the opposite one
        {("b", "1"): PortTraffic(2 * MB, 10 * MB, 100)},
        {("a", "2"): PortTraffic(2 * MB, 10 * MB, 1000)},  # on the same device
        {("b", "1"): PortTraffic(2 * MB, 10 * MB), ("c", "1"): PortTraffic(2.1 * MB, 9.5 * MB)},  # two candidates
        {("b", "1"): PortTraffic(2 * MB, 10 * MB), ("b", "2"): PortTraffic(2 * MB, 10 * MB)},
    ],
)
def test_no_match(other: dict[PortId, PortTraffic]) -> None:
    """Whatever is not certain stays unknown."""
    assert match_ports({("a", "1"): PortTraffic(10 * MB, 2 * MB, 1000), **other}) == {}


def test_little_traffic_proves_nothing() -> None:
    """Nearly idle ports look alike by chance."""
    one, other = PortTraffic(90_000, 2 * MB), PortTraffic(2 * MB, 90_000)
    assert match_ports({("a", "1"): one, ("b", "1"): other}) == {}
    assert not contradicts(PortTraffic(50_000, 90_000), PortTraffic(0, 0))
    assert contradicts(PortTraffic(50_000, 200_000), PortTraffic(0, 0))


def test_finds_all_links(topology: Topology) -> None:
    """The whole network is known after two overlapping windows, and other ports are not guessed."""
    network = Network(topology, CABLES)
    network.add((HALL, "p2"), 1_000, 8_000)
    network.add((OFFICE, "p2"), 0, 400)
    network.add((ROUTER, "p3"), 0, 400)
    network.add(INTERNET, 90_000, 30_000)
    network.run(28)
    assert _links(topology) == {}
    network.run(FOUND - 28)
    assert _links(topology) == dict.fromkeys(_pairs(*CABLES), False)
    assert _likely(topology) == set()


def test_likely_links(topology: Topology) -> None:
    """The first matches show up early. They tell how long that takes, and are not remembered."""
    assert topology.wait is None
    network = Network(topology, CABLES)
    network.add((HALL, "p2"), 1_000, 8_000)
    network.run(1)
    assert topology.wait is not None
    assert 0 < topology.wait <= WINDOW * EARLY
    assert topology.links == []
    network.run(WINDOW * EARLY / 60 + 1)
    assert topology.wait is None
    assert _links(topology) == {}
    assert _likely(topology) == _pairs(*CABLES)
    assert not topology._learned

    # What the user sets, and a device that is gone, win at once.
    topology.async_connect(("ap-1", "eth1"), (OFFICE, "p8"))
    assert _likely(topology) == _pairs(*CABLES) - _pairs(CABLES[2])
    topology.async_forget("ap-2")
    assert _likely(topology) == _pairs(*CABLES) - _pairs(*CABLES[2:4])


def test_wrong_likely_link(topology: Topology) -> None:
    """A likely link disappears as soon as its ends differ, or one of them has no link."""
    network = Network(topology, CABLES)
    network.run(WINDOW * EARLY / 60 + 2)
    assert _likely(topology) == _pairs(*CABLES)
    network.silent = {"ap-3"}
    network.unplugged = {("ap-2", "eth1")}
    network.cables = [cable for cable in CABLES if cable != CABLES[3]]
    network.add((OFFICE, "p1"), 200_000, 0)
    network.run(3)
    assert _likely(topology) == _pairs(*CABLES) - _pairs(CABLES[3])  # a silent device proves nothing


@pytest.mark.parametrize("seed", range(5))
def test_bursts(topology: Topology, seed: int) -> None:
    """The ends of a cable are read at different moments, so each burst first shows at one end only."""
    network = Network(topology, CABLES)
    network.random = Random(seed)  # noqa: S311
    network.bursts = {CABLES[1]: 40 * MB}
    network.run(FOUND)
    assert set(_links(topology)) == _pairs(*CABLES)


def test_alike_for_a_while(topology: Topology) -> None:
    """Two cables that carry the same amounts by chance are told apart once they no longer do."""
    network = Network(topology, CABLES)
    network.same_wave = True
    one, other = ((min(cable), max(cable)) for cable in CABLES[2:4])
    before = network.rates[one]
    network.rates[one] = network.rates[other]
    network.run(FOUND)
    assert set(_links(topology)) == _pairs(*CABLES) - {one, other}
    network.rates[one] = before
    network.run(FOUND)
    assert set(_links(topology)) == _pairs(*CABLES)


def test_internet_port_is_left_out(topology: Topology) -> None:
    """What passes through the internet port is not a cable to a device."""
    network = Network(topology, [(INTERNET, (HALL, "p7"))])
    network.run(FOUND)
    assert topology.links == []


def test_passing_on_is_ambiguous(topology: Topology) -> None:
    """A switch with a single busy device makes three ports alike."""
    cables: list[Pair] = [((ROUTER, "p2"), (HALL, "p7")), ((HALL, "p1"), ("ap-1", "eth1"))]
    network = Network(topology, cables)
    network.rates = dict.fromkeys(network.rates, (40_000, 9_000))
    network.same_wave = True
    network.run(40)
    assert topology.links == []


@pytest.mark.parametrize("interval", [15.0, 30.0, 120.0])
def test_update_intervals(topology: Topology, interval: float) -> None:
    """Slowly polled devices need longer windows."""
    network = Network(topology, CABLES, interval)
    network.run((max(WINDOW, MIN_POLLS * interval) * 1.5 + 3 * interval) / 60)
    assert set(_links(topology)) == _pairs(*CABLES)


def test_small_counters_are_not_used(topology: Topology) -> None:
    """A 32-bit counter can overflow without notice."""
    network = Network(topology, CABLES)
    network.bits = 32
    network.run(FOUND)
    assert topology.links == []


def test_missed_polls(topology: Topology) -> None:
    """A device that is silent for a moment, or gone for long, does not stop the others."""
    network = Network(topology, CABLES)
    network.run(2)
    network.silent = {"ap-1"}
    network.run(0.5)
    network.silent = set()
    network.run(FOUND)
    assert set(_links(topology)) == _pairs(*CABLES)

    other = Topology(topology._store.hass)
    network = Network(other, CABLES)
    network.run(2)
    network.silent = {"ap-1"}
    network.run(FOUND)
    assert set(_links(other)) == _pairs(*CABLES) - _pairs(CABLES[2])


def test_moved_cable(topology: Topology) -> None:
    """The new place is found, and the old one is forgotten."""
    network = Network(topology, CABLES)
    network.run(FOUND)
    old, new = CABLES[2], (("ap-1", "eth1"), (HALL, "p3"))
    network.counters[HALL, "p3"] = [0.0, 0.0]
    network.cables[2] = new
    network.rates[new] = network.rates.pop((min(old), max(old)))
    network.run(45)
    assert set(_links(topology)) == _pairs(*CABLES) - _pairs(old) | _pairs(new)


def test_wrong_link_is_dropped(topology: Topology) -> None:
    """A device that was replaced by something else loses its link, though nothing takes its place."""
    network = Network(topology, CABLES)
    network.run(FOUND)
    network.cables.remove(CABLES[2])
    network.add((HALL, "p1"), 0, 50_000)
    network.add(("ap-1", "eth1"), 20_000, 5_000)
    network.run(32)
    assert set(_links(topology)) == _pairs(*CABLES)  # once can be a coincidence
    network.run(10)
    assert set(_links(topology)) == _pairs(*CABLES) - _pairs(CABLES[2])


def test_one_end_without_link(topology: Topology) -> None:
    """A cable loses the link at both ends, so a link at one end only is another cable."""
    network = Network(topology, CABLES)
    network.run(FOUND)
    network.unplugged = {("ap-1", "eth1"), (HALL, "p1")}
    network.run(40)
    assert set(_links(topology)) == _pairs(*CABLES)  # unplugged, but still known

    network.cables.remove(CABLES[2])
    network.unplugged = {("ap-1", "eth1")}
    network.add((HALL, "p1"), 0, 10)
    network.run(FOUND)
    assert set(_links(topology)) == _pairs(*CABLES) - _pairs(CABLES[2])


def test_restarted_device(topology: Topology) -> None:
    """Counters that start again are not compared with older ones."""
    network = Network(topology, CABLES)
    network.run(16)
    network.started["ap-1"] += timedelta(days=1)
    network.counters["ap-1", "eth1"] = [6.0 * MB * 100, 6.0 * MB * 100]  # already higher than before
    network.counters["ap-2", "eth1"] = [0.0, 0.0]  # only reset
    network.run(45)
    assert set(_links(topology)) == _pairs(*CABLES)


def test_manual_choice(topology: Topology) -> None:
    """What the user sets wins, is symmetrical, and gives the found link back when undone."""
    changes: list[int] = []
    stop = topology.async_add_listener(lambda: changes.append(1))
    network = Network(topology, CABLES)
    network.run(FOUND)
    changes.clear()

    port, wrong = ("ap-1", "eth1"), (OFFICE, "p8")
    topology.async_connect(port, wrong)
    assert changes == [1]
    links = _links(topology)
    assert links[port, wrong] is True
    assert (min(CABLES[2]), max(CABLES[2])) not in links
    network.run(FOUND)  # traffic does not change it
    assert _links(topology)[port, wrong] is True

    topology.async_connect(wrong, None)
    assert topology.is_manual(wrong)
    assert not topology.is_manual(port)
    topology.async_connect(port, None)
    assert set(_links(topology)) == _pairs(*CABLES) - _pairs(CABLES[2])
    topology.async_set_automatic(port)
    topology.async_set_automatic(wrong)
    assert _links(topology) == dict.fromkeys(_pairs(*CABLES), False)

    stop()
    changes.clear()
    topology.async_set_automatic(port)
    assert changes == []


def test_manual_link_resolves_others(topology: Topology) -> None:
    """A port that the user set is no longer a candidate for others."""
    traffic: dict[str, Any] = {
        "router": PortTraffic(2 * MB, 10 * MB),
        "ap": PortTraffic(10 * MB, 2 * MB),
        "copy": PortTraffic(10 * MB, 2 * MB),
    }
    ports = {(name, "p"): value for name, value in traffic.items()}
    assert match_ports(ports) == {}
    del ports["copy", "p"]
    assert set(match_ports(ports)) == {(("ap", "p"), ("router", "p"))}


async def test_remembered(hass: HomeAssistant, topology: Topology, hass_storage: dict[str, Any]) -> None:
    """Connections are there right after a restart, until their device is removed."""
    network = Network(topology, CABLES)
    network.run(FOUND)
    topology.async_connect((HALL, "p4"), ("other", "p1"))
    topology.async_connect((HALL, "p5"), None)
    await _save(topology)

    restarted = Topology(hass)
    await restarted.async_load()
    assert _links(restarted) == _links(topology)
    assert restarted.is_manual((HALL, "p5"))

    restarted.async_forget("other")
    assert not restarted.is_manual((HALL, "p4"))
    restarted.async_forget(OFFICE)
    assert set(_links(restarted)) == _pairs(CABLES[0], CABLES[2])
    await _save(restarted)
    assert OFFICE not in str(hass_storage["grandstream.topology"]["data"])


async def _save(topology: Topology) -> None:
    """Write now instead of a few seconds later."""
    data = topology._store._data
    assert data
    await topology._store.async_save(data["data_func"]())
