"""The hour at which each day begins (F22), so that drawing after midnight
can count for the day before. Only records saved after a change follow it."""

from datetime import date, datetime, timedelta, tzinfo

# The hours that the user can choose from: midnight until noon.
START_HOURS = range(13)

_start = 0


def use_day_start(hour: int) -> None:
    """Let days begin at this hour. Raises ValueError for another one."""
    global _start
    if hour not in START_HOURS:
        raise ValueError(f"A day cannot begin at {hour}.")
    _start = hour


def day_start() -> int:
    return _start


def day_of(ms: int, tz: tzinfo | None = None, hour: int | None = None) -> date:
    """Return the day of a time in milliseconds since the epoch.

    That is the date as many hours earlier on the clock as days begin after
    midnight: at the hour, or else the one that is used now. Uses the system
    time zone by default.
    """
    hour = _start if hour is None else hour
    return (datetime.fromtimestamp(ms / 1000, tz) - timedelta(hours=hour)).date()
