# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""What is normal: hourly values of the last week, compared with the same time of day."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from statistics import median
from typing import Any

KEEP = 7 * 24  # hours
LEARNING = 3 * 24  # hours until there is anything to compare with
_MIN_VALUES = 6  # of the 9 that three days have: a port can be unused at some hours
_NORMAL = 1.4826  # turns the median deviation into a standard deviation, if values vary evenly


@dataclass(frozen=True, slots=True)
class Baseline:
    """What a value usually is at this time of day."""

    usual: float
    spread: float

    def limit(self, floor: float) -> float:
        """Return the highest value that is still normal. The floor is for values that hardly ever change."""
        return self.usual + max(4 * self.spread, floor)


@dataclass(slots=True)
class _Hour:
    hour: int  # since 1970
    count: int
    mean: float
    highest: float


class Series:
    """The hourly average and maximum of one value."""

    def __init__(self, rows: list[list[Any]] | None = None) -> None:
        """Start empty, or with saved rows."""
        self._hours = deque((_Hour(*row) for row in rows or []), maxlen=KEEP + 1)  # and the current one

    def add(self, time: float, value: float) -> None:
        """Add a value to its hour."""
        hour = int(time // 3600)
        while self._hours and self._hours[-1].hour > hour:  # the clock was wrong before
            self._hours.pop()
        if not self._hours or self._hours[-1].hour < hour:
            self._hours.append(_Hour(hour, 1, value, value))
            return
        now = self._hours[-1]
        now.count += 1
        now.mean += (value - now.mean) / now.count
        now.highest = max(now.highest, value)

    def latest(self, time: float) -> float | None:
        """Return the average of this hour, or of the one before. None if both are missing."""
        if not self._hours or self._hours[-1].hour < time // 3600 - 1:
            return None
        return self._hours[-1].mean

    def highest(self, time: float) -> float | None:
        """Return the highest value of the last week."""
        return max((row.highest for row in self._hours if time // 3600 - row.hour <= KEEP), default=None)

    def baseline(self, time: float) -> Baseline | None:
        """Return what is usual at this time of day, give or take an hour. None if too little is known."""
        now = int(time // 3600)
        if not self._hours or now - self._hours[0].hour < LEARNING:
            return None
        ages = ((now - row.hour, row.mean) for row in self._hours)
        values = [value for age, value in ages if 23 <= age <= KEEP and (age + 1) % 24 <= 2]
        if len(values) < _MIN_VALUES:
            return None
        usual = median(values)
        return Baseline(usual, _NORMAL * median(abs(value - usual) for value in values))

    def is_outdated(self, time: float) -> bool:
        """Return True if there was no value for a week."""
        return not self._hours or time // 3600 - self._hours[-1].hour > KEEP

    def means(self, time: float) -> list[tuple[int, float]]:
        """Return the averages of the last week, each with the time at which its hour began."""
        return [(row.hour * 3600, row.mean) for row in self._hours if time // 3600 - row.hour <= KEEP]

    def rows(self) -> list[list[Any]]:
        """Return what is saved."""
        return [[row.hour, row.count, round(row.mean, 3), round(row.highest, 3)] for row in self._hours]
