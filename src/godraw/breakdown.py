"""The drawing time of each category and step, for the statistics (F5)."""

from calendar import monthrange
from datetime import date, timedelta
from enum import StrEnum
from typing import NamedTuple


class Span(StrEnum):
    """The days whose time is added."""

    TODAY = "today"
    WEEK = "week"
    MONTH = "month"
    ALL = "all"


class Part(NamedTuple):
    """The time of a category in milliseconds, and of each of its steps.

    The category is empty for steps without one, and None for the time that
    has neither. An empty step is the time of the category without a step.
    """

    category: str | None
    time: int
    steps: tuple[tuple[str, int], ...]


def days_of(span: Span, today: date) -> tuple[str, str] | None:
    """Return the first and the last day of the span, as records have them,
    or None for all days. Weeks start on Monday."""
    if span == Span.ALL:
        return None
    first = last = today
    if span == Span.WEEK:
        first = today - timedelta(days=today.weekday())
        last = first + timedelta(days=6)
    elif span == Span.MONTH:
        first = today.replace(day=1)
        last = today.replace(day=monthrange(today.year, today.month)[1])
    return first.isoformat(), last.isoformat()


def breakdown(sums: dict[tuple[str, str], int]) -> list[Part]:
    """Put the time of each category and step in the order of the list: the
    longest first, then by name. What has no time is left out."""
    steps: dict[str | None, dict[str, int]] = {}
    for (category, step), time in sums.items():
        if time > 0:
            nothing = not category and not step
            steps.setdefault(None if nothing else category, {})[step] = time
    parts = [
        Part(
            category,
            sum(times.values()),
            # Nothing at all has no steps.
            tuple(sorted(times.items(), key=lambda item: (-item[1], item[0])))
            if category is not None
            else (),
        )
        for category, times in steps.items()
    ]
    return sorted(
        parts, key=lambda part: (-part.time, part.category is None, part.category or "")
    )
