# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Turns the checks of a device, or of the whole network, into scores from 0 (bad) to 100 (good)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .stats import Baseline

RELIABILITY = {"port_errors": 30, "link_changes": 20, "restarts": 20, "device_links": 15, "load": 15}
INTERNET = {"internet_link": 40, "latency": 25, "internet_port": 20, "packet_loss": 15}
WIFI = {"client_signal": 40, "channel_changes": 10}
OVERALL = {"reliability": 40, "internet": 30, "wifi": 30}

MAX_WHILE_CRITICAL = 49


def linear(value: float | None, good: float, bad: float) -> float | None:
    """Return 100 up to the good limit, 0 from the bad one on, and evenly in between."""
    if value is None:
        return None
    return 100 * min(1.0, max(0.0, (bad - value) / (bad - good)))


def unusual(value: float | None, baseline: Baseline | None, floor: float) -> float | None:
    """Return 100 for a normal value, and 0 if it is five times as far from the usual one as that allows."""
    if value is None or baseline is None:
        return None
    allowed = baseline.limit(floor) - baseline.usual
    return linear(value - baseline.usual, allowed, 5 * allowed)


def worst(values: Iterable[float | None]) -> float | None:
    """Return the lowest known value: one bad port matters, however many good ones there are."""
    return min((value for value in values if value is not None), default=None)


def weighted(values: Mapping[str, float | None], weights: Mapping[str, int]) -> float | None:
    """Return the average of the known values, None if there is none."""
    known = {key: value for key in weights if (value := values.get(key)) is not None}
    if not known:
        return None
    return sum(value * weights[key] for key, value in known.items()) / sum(weights[key] for key in known)


@dataclass(frozen=True, slots=True)
class Scores:
    """The result of all checks. None is a check that is not possible."""

    checks: Mapping[str, float | None]
    critical: bool = False  # something serious was found

    @property
    def reliability(self) -> float | None:
        """Return how well the device and its cables work."""
        return weighted(self.checks, RELIABILITY)

    @property
    def internet(self) -> float | None:
        """Return how well the internet connection works, None for a device without one."""
        return weighted(self.checks, INTERNET)

    @property
    def wifi(self) -> float | None:
        """Return how well the Wi-Fi works, None for a device that is no access point."""
        return weighted(self.checks, WIFI)

    @property
    def overall(self) -> float | None:
        """Return one score for everything."""
        parts = {"reliability": self.reliability, "internet": self.internet, "wifi": self.wifi}
        score = weighted(parts, OVERALL)
        return score if score is None or not self.critical else min(score, MAX_WHILE_CRITICAL)


def combine(devices: Iterable[Scores]) -> Scores:
    """Return the scores of several devices together: each check counts where it is worst."""
    scores = list(devices)
    keys = (*RELIABILITY, *INTERNET, *WIFI)
    checks = {key: worst(device.checks.get(key) for device in scores) for key in keys}
    return Scores(checks, any(device.critical for device in scores))
