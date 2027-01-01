# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""What is wrong in the network. The rules know nothing about Home Assistant."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from ..topology import PortId

# Starting values, to be tuned on real devices.
MAX_ERRORS = 60  # received per hour: a good cable has none
HIGH_LOAD = 0.7  # part of the link speed
GIGABIT = 1000  # Mbit/s, which all Grandstream networking devices have
# Wi-Fi signals in the unit of the access points, which is not known. Higher is better, and it is not dBm.
WEAK_SIGNAL = 20
MUCH_BETTER = 15
STUCK_AFTER = 6  # samples in a row

WIFI = "wifi"  # takes the place of the port in what is found about the Wi-Fi of an access point


@dataclass(frozen=True, slots=True)
class Port:
    """What the rules know about a port. None is unknown, which is neither good nor bad."""

    link: bool | None = None
    speed: int | None = None  # Mbit/s
    best_speed: int | None = None  # within the last week
    errors: float | None = None  # received per hour
    load: float | None = None  # part of the link speed, in the busier direction
    discards: float | None = None  # per hour
    many_discards: bool | None = None  # more than usual at this time of day


@dataclass(frozen=True, slots=True)
class Client:
    """What the rules know about a Wi-Fi client. Not its address, so that nobody can store it by mistake."""

    signal: int
    better: int | None = None  # the best signal at another access point within the last week
    where: str | None = None  # the MAC address of that access point
    stuck: int = 0  # samples in a row in which it should have moved there

    @property
    def should_move(self) -> bool:
        """Return True if the signal is weak here and was much better elsewhere.

        A client that was never heard better is at a place without good Wi-Fi: moving would not help.
        """
        return self.signal < WEAK_SIGNAL and self.better is not None and self.better >= self.signal + MUCH_BETTER


@dataclass(frozen=True, slots=True)
class Network:
    """The ports of all devices that are loaded, and the certain connections, listed under both ends."""

    ports: Mapping[PortId, Port]
    cables: Mapping[PortId, PortId]
    clients: Mapping[str, Sequence[Client]] = field(default_factory=dict)  # by access point, if it told them now


@dataclass(frozen=True, slots=True)
class Hit:
    """Something wrong at a port, or with the Wi-Fi of an access point."""

    severity: Literal["warning", "critical"]
    text: str  # translation key
    evidence: Mapping[str, int] = field(default_factory=dict)  # for the text
    other: PortId | None = None  # the other end of the cable, or the better access point


# Each rule returns the ports of one device that it can judge. A port it leaves out keeps its state.
type Rule = Callable[[Network, str], Iterator[tuple[str, Hit | None]]]


def _ports(network: Network, mac: str) -> Iterator[tuple[str, Port]]:
    return ((key, port) for (device, key), port in network.ports.items() if device == mac)


def bad_cable(network: Network, mac: str) -> Iterator[tuple[str, Hit | None]]:
    """Find ports that receive broken packets. A slower link than before makes a broken wire likely."""
    for key, port in _ports(network, mac):
        if port.errors is None:
            continue
        hit = None
        if port.errors >= MAX_ERRORS:
            errors = round(port.errors)
            if port.speed and port.best_speed and port.speed < port.best_speed:
                evidence = {"errors": errors, "speed": port.speed, "best": port.best_speed}
                hit = Hit("critical", "bad_cable_slow", evidence)
            else:
                hit = Hit("warning", "bad_cable", {"errors": errors})
        yield key, hit


def slow_backbone(network: Network, mac: str) -> Iterator[tuple[str, Hit | None]]:
    """Find slow connections between two devices, each at its first end only.

    A slow port alone means nothing: a sleeping computer or a television also makes one.
    """
    for key, port in _ports(network, mac):
        end = (mac, key)
        other = network.cables.get(end)
        if other is None or other < end or port.link is False:
            yield key, None
            continue
        far = network.ports.get(other)
        if far is None or not port.speed or not far.speed:
            continue
        speed = min(port.speed, far.speed)
        yield key, Hit("warning", "slow_backbone", {"speed": speed}, other) if speed < GIGABIT else None


def congested_port(network: Network, mac: str) -> Iterator[tuple[str, Hit | None]]:
    """Find busy ports that drop packets. With little load, a drop is probably only a filtered VLAN."""
    for key, port in _ports(network, mac):
        if port.load is None:
            continue
        if port.load <= HIGH_LOAD:
            yield key, None
        elif port.many_discards is not None and port.discards is not None:
            evidence = {"load": round(port.load * 100), "discards": round(port.discards)}
            yield key, Hit("warning", "congested_port", evidence) if port.many_discards else None


def sticky_client(network: Network, mac: str) -> Iterator[tuple[str, Hit | None]]:
    """Find access points with a client that should use another one. The text is about the weakest."""
    if (clients := network.clients.get(mac)) is None:
        return
    stuck = [client for client in clients if client.stuck >= STUCK_AFTER]
    client = min(stuck, key=lambda client: client.signal, default=None)
    if client is None or client.better is None or client.where is None:
        yield WIFI, None
        return
    evidence = {"signal": client.signal, "better": client.better}
    yield WIFI, Hit("warning", "sticky_client", evidence, (client.where, WIFI))


@dataclass(frozen=True, slots=True)
class Policy:
    """How many samples in a row it takes to believe something. There is one every 5 minutes."""

    raise_after: int
    clear_after: int


RULES: dict[str, tuple[Rule, Policy]] = {
    "bad_cable": (bad_cable, Policy(12, 288)),
    "slow_backbone": (slow_backbone, Policy(3, 12)),
    "congested_port": (congested_port, Policy(3, 24)),
    "sticky_client": (sticky_client, Policy(1, 6)),  # the samples before are counted for each client
}


@dataclass(slots=True)
class Finding:
    """What one rule thinks about one port over time."""

    bad: int = 0  # samples in a row
    good: int = 0
    active: bool = False
    card: bool = False  # the user was told
    judged: float = 0  # time of the last sample
    hit: Hit | None = None  # what the user is told

    def update(self, time: float, hit: Hit | None, policy: Policy) -> bool:
        """Add a sample. Returns True if the finding begins or ends."""
        self.judged = time
        self.bad, self.good = (self.bad + 1, 0) if hit else (0, self.good + 1)
        # New numbers alone don't change the text, or it would change every few minutes.
        if hit and (not self.active or not self.hit or (hit.text, hit.other) != (self.hit.text, self.hit.other)):
            self.hit = hit
        before = self.active
        if self.bad >= policy.raise_after:
            self.active = True
        elif self.good >= policy.clear_after:
            self.active = False
        return self.active != before

    def to_dict(self) -> dict[str, Any]:
        """Return what is saved."""
        hit = self.hit
        return {
            "bad": self.bad,
            "good": self.good,
            "active": self.active,
            "card": self.card,
            "judged": self.judged,
            "hit": hit and [hit.severity, hit.text, dict(hit.evidence), hit.other],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Finding:
        """Return a saved finding."""
        hit = None
        if data["hit"]:
            severity, text, evidence, other = data["hit"]
            hit = Hit(severity, text, evidence, tuple(other) if other else None)
        return cls(**{**data, "hit": hit})
