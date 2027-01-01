# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Baselines, rules and scores."""

from __future__ import annotations

import json

import pytest

from custom_components.grandstream.health.rules import RULES, Client, Finding, Hit, Network, Policy, Port
from custom_components.grandstream.health.score import MAX_WHILE_CRITICAL, Scores, combine, linear, unusual, weighted
from custom_components.grandstream.health.stats import KEEP, Baseline, Series

HOUR = 3600.0
START = 500_000 * HOUR
SWITCH, ROUTER = "00:00:5e:00:53:02", "00:00:5e:00:53:01"


def _evenings(days: int, usual: float = 10, evening: float = 500) -> Series:
    """Return a series that is busy for four hours a day, with two values per hour."""
    series = Series()
    for hour in range(days * 24):
        value = evening if 18 <= hour % 24 < 22 else usual
        for part in (0.1, 0.6):
            series.add(START + (hour + part) * HOUR, value + hour % 3)
    return series


def test_hours() -> None:
    """Values are kept as the average and maximum of each hour."""
    series = Series()
    assert series.latest(START) is None
    for minute, value in ((0, 1.0), (5, 2.0), (59, 6.0), (60, 5.0)):
        series.add(START + minute * 60, value)
    assert series.rows() == [[500_000, 3, 3.0, 6.0], [500_001, 1, 5.0, 5.0]]
    assert series.latest(START + 2.9 * HOUR) == 5
    assert series.latest(START + 3 * HOUR) is None
    series.add(START, 7.0)  # the clock was set back
    assert series.rows() == [[500_000, 4, 4.0, 7.0]]


def test_busy_evenings_are_normal() -> None:
    """A busy evening is compared with other evenings, not with the night."""
    series = _evenings(7)
    evening, night = START + (7 * 24 + 20) * HOUR, START + (7 * 24 + 3) * HOUR
    usual = series.baseline(evening)
    assert usual and usual.usual == pytest.approx(501, abs=1)
    assert usual.limit(5) < 520
    usual = series.baseline(night)
    assert usual and usual.limit(5) < 30


def test_learning() -> None:
    """Nothing is normal before three days, nor at an hour that is hardly known."""
    assert Series().baseline(START) is None
    assert _evenings(3).baseline(START + 71 * HOUR) is None
    assert _evenings(3).baseline(START + 72 * HOUR)
    gaps = Series()
    for day in range(7):
        gaps.add(START + day * 24 * HOUR, 1)
    assert gaps.baseline(START + (6 * 24 + 1) * HOUR)
    assert gaps.baseline(START + (6 * 24 + 12) * HOUR) is None


def test_saved_series() -> None:
    """A week is kept, survives saving, and is outdated a week later."""
    series = _evenings(9)
    rows = json.loads(json.dumps(series.rows()))
    assert len(rows) == KEEP + 1
    now = START + 9 * 24 * HOUR
    assert Series(rows).baseline(now) == series.baseline(now)
    assert not series.is_outdated(now)
    assert series.is_outdated(now + 7 * 24 * HOUR)
    assert Series().is_outdated(now)


def _judge(rule: str, port: Port, other: Port | None = None) -> Hit | None | str:
    """Return what a rule says about a port that may be connected to the router."""
    ports = {(SWITCH, "GE 1"): port}
    cables = {}
    if other:
        ports[ROUTER, "eth0"] = other
        cables = {(SWITCH, "GE 1"): (ROUTER, "eth0"), (ROUTER, "eth0"): (SWITCH, "GE 1")}
    found = {}
    for mac in (SWITCH, ROUTER):
        found |= {(mac, key): hit for key, hit in RULES[rule][0](Network(ports, cables), mac)}
    # A connection is reported once, at its first end.
    hits = [hit for hit in found.values() if hit]
    assert len(hits) <= 1
    if hits:
        return hits[0]
    return None if (ROUTER if other else SWITCH) in {mac for mac, _ in found} else "unknown"


@pytest.mark.parametrize(
    ("port", "expected"),
    [
        (Port(errors=200, speed=1000, best_speed=1000), Hit("warning", "bad_cable", {"errors": 200})),
        (
            Port(errors=200.4, speed=100, best_speed=1000),
            Hit("critical", "bad_cable_slow", {"errors": 200, "speed": 100, "best": 1000}),
        ),
        (Port(errors=200), Hit("warning", "bad_cable", {"errors": 200})),
        (Port(errors=59, speed=100, best_speed=1000), None),
        (Port(errors=0, speed=10, best_speed=1000), None),  # a sleeping computer
        (Port(speed=100, best_speed=1000), "unknown"),  # right after a restart
    ],
)
def test_bad_cable(port: Port, expected: Hit | None | str) -> None:
    """Broken packets mean a bad cable, a slow link alone does not."""
    assert _judge("bad_cable", port) == expected


@pytest.mark.parametrize(
    ("port", "other", "expected"),
    [
        (
            Port(True, 100),
            Port(True, 100),
            Hit("warning", "slow_backbone", {"speed": 100}, (SWITCH, "GE 1")),
        ),
        (Port(True, 1000), Port(True, 2500), None),
        (Port(True, 100), Port(True, None), "unknown"),
        (Port(False, None), Port(False, None), None),
        (Port(True, 100), None, None),  # not known to be one of our devices
    ],
)
def test_slow_backbone(port: Port, other: Port | None, expected: Hit | None | str) -> None:
    """Only a connection between two devices has to be fast."""
    assert _judge("slow_backbone", port, other) == expected


@pytest.mark.parametrize(
    ("port", "expected"),
    [
        (
            Port(load=0.9, discards=5000, many_discards=True),
            Hit("warning", "congested_port", {"load": 90, "discards": 5000}),
        ),
        (Port(load=0.9, discards=5000, many_discards=False), None),
        (Port(load=0.9, discards=5000), "unknown"),  # still learning
        (Port(load=0.1, discards=5000, many_discards=True), None),  # probably a filtered VLAN
        (Port(discards=5000, many_discards=True), "unknown"),
    ],
)
def test_congested_port(port: Port, expected: Hit | None | str) -> None:
    """Dropped packets matter only on a busy port."""
    assert _judge("congested_port", port) == expected


@pytest.mark.parametrize(
    ("signal", "better", "expected"),
    [(19, 34, True), (19, 33, False), (20, 60, False), (5, None, False)],
)
def test_should_move(signal: int, better: int | None, expected: bool) -> None:
    """A weak signal matters only if another access point is much better. Else there is a gap in the Wi-Fi."""
    assert Client(signal, better, ROUTER).should_move is expected


def test_sticky_client() -> None:
    """There is one result for each access point, about its weakest client that was stuck for long enough."""

    def judge(*clients: Client) -> list[tuple[str, Hit | None]]:
        return list(RULES["sticky_client"][0](Network({}, {}, {SWITCH: clients}), SWITCH))

    assert list(RULES["sticky_client"][0](Network({}, {}), SWITCH)) == []  # not known now
    assert judge() == [("wifi", None)]
    assert judge(Client(5), Client(6, 60, ROUTER, stuck=5)) == [("wifi", None)]
    hit = Hit("warning", "sticky_client", {"signal": 12, "better": 50}, (ROUTER, "wifi"))
    assert judge(Client(5), Client(15, 60, ROUTER, stuck=9), Client(12, 50, ROUTER, stuck=6)) == [("wifi", hit)]


def test_finding_needs_time() -> None:
    """A finding begins and ends after several samples in a row, also across a restart."""
    policy = Policy(3, 2)
    hit = Hit("warning", "slow_backbone", {"speed": 100}, (SWITCH, "GE 1"))
    finding = Finding()
    assert [finding.update(1, sample, policy) for sample in (hit, hit, None, hit, hit)] == [False] * 5
    finding = Finding.from_dict(json.loads(json.dumps(finding.to_dict())))
    assert finding.hit == hit
    assert finding.update(2, hit, policy)
    assert finding.active
    assert not finding.update(3, None, policy)
    assert not finding.update(4, hit, policy)
    assert [finding.update(5, None, policy) for _ in range(3)] == [False, True, False]
    assert (finding.active, finding.judged) == (False, 5)
    assert Finding.from_dict(Finding().to_dict()) == Finding()


def test_finding_keeps_its_text() -> None:
    """New numbers don't change what the user reads, a new conclusion does."""
    policy = Policy(1, 9)
    finding = Finding()
    first = Hit("warning", "bad_cable", {"errors": 100})
    finding.update(1, first, policy)
    finding.update(2, Hit("warning", "bad_cable", {"errors": 120}), policy)
    assert finding.hit == first
    slow = Hit("critical", "bad_cable_slow", {"errors": 120, "speed": 100, "best": 1000})
    assert not finding.update(3, slow, policy)
    assert finding.hit == slow


def test_linear() -> None:
    """Values between the limits give a part of the points, whichever side is good."""
    assert [linear(value, 10, 200) for value in (0, 10, 105, 200, 900)] == [100, 100, 50, 0, 0]
    assert [linear(value, 1000, 100) for value in (2500, 1000, 550, 10)] == [100, 100, 50, 0]
    assert linear(None, 0, 1) is None


def test_unusual() -> None:
    """A value is compared with what is usual."""
    baseline = Baseline(20, 1)
    assert [unusual(value, baseline, 10) for value in (5, 30, 50, 70, 200)] == [100, 100, 50, 0, 0]
    assert unusual(5, None, 10) is None
    assert unusual(None, baseline, 10) is None


def test_scores() -> None:
    """Missing checks are left out, and something serious limits the score."""
    assert weighted({}, {"a": 1}) is None
    assert weighted({"a": 0, "b": 100, "c": None}, {"a": 30, "b": 70, "c": 900}) == 70
    empty = Scores({})
    assert (empty.reliability, empty.internet, empty.wifi, empty.overall) == (None, None, None, None)
    checks = {"port_errors": 0.0, "link_changes": 100.0, "restarts": 100.0, "device_links": 100.0, "load": 100.0}
    switch = Scores(checks)
    assert (switch.reliability, switch.internet, switch.overall) == (70, None, 70)
    assert Scores(checks, critical=True).overall == MAX_WHILE_CRITICAL
    router = Scores({"port_errors": 100, "internet_link": 0})
    assert router.overall == pytest.approx(100 * 40 / 70)
    access_point = Scores({"port_errors": 100, "client_signal": 50, "channel_changes": 100})
    assert access_point.wifi == 60
    assert access_point.overall == pytest.approx((100 * 40 + 60 * 30) / 70)
    network = combine([switch, router, access_point])
    assert (network.reliability, network.internet, network.wifi, network.critical) == (70, 0, 60, False)
    assert network.overall == pytest.approx((70 * 40 + 0 * 30 + 60 * 30) / 100)
    assert combine([switch, Scores({}, critical=True)]).critical
    assert combine([]).overall is None
