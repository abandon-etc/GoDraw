"""The drawing time of each day of the last year, for the heat map (F5)."""

from datetime import date, timedelta
from typing import NamedTuple

# This week and the 52 before it.
WEEKS = 53
# How many shades a day with time can have.
LEVELS = 4


class Day(NamedTuple):
    """The time of a day in milliseconds, and how it compares with the
    longest day: 0 without time, else from 1 to LEVELS."""

    date: date
    time: int
    level: int


def _monday(today: date) -> date:
    return today - timedelta(days=today.weekday(), weeks=WEEKS - 1)


def days_of_year(today: date) -> tuple[str, str]:
    """Return the first and the last day of the heat map, as records have
    them: the Monday of the first of its weeks, and today."""
    return _monday(today).isoformat(), today.isoformat()


def heat(times: dict[str, int], today: date) -> list[list[Day]]:
    """Return the days of each week from Monday on, with the oldest week
    first. The last week ends today.

    A day is in the quarter of the longest of these days that its time
    reaches. Other days are not looked at, and no time is less than none.
    """
    first = _monday(today)
    dates = [first + timedelta(days=n) for n in range((today - first).days + 1)]
    shown = [max(0, times.get(day.isoformat(), 0)) for day in dates]
    longest = max(shown)
    days = [
        # Rounded up, so that any time has a shade.
        Day(day, time, -(-LEVELS * time // longest) if time else 0)
        for day, time in zip(dates, shown)
    ]
    return [days[start : start + 7] for start in range(0, len(days), 7)]
