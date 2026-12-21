"""The drawing time of today and this week (F5)."""

import sqlite3
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from typing import NamedTuple

from godraw.days import day_of
from godraw.records import RecordStore, split_by_day
from godraw.timer import Moment, Segments

# How long to wait after the file could not be read, without sleep. Each
# attempt can take half a second if another program uses it.
RETRY_MS = 10_000


class Totals(NamedTuple):
    """The times are in milliseconds, and count is the sessions of this week.

    Weeks start on Monday, when that day begins, see day_of(). If a session
    crosses the start of a day, each day has its own part of the time. So it
    can be in two weeks, but counts only once in each.
    """

    today: int
    week: int
    count: int


class WeekTimes:
    """Adds the saved time of this week and the latest time of some sessions.

    The file is only read for the first time, in another week, and after
    read_again().
    """

    def __init__(self, store: RecordStore, clock: Callable[[], Moment]):
        self._store = store
        self._clock = clock
        # The first day of the week in _saved, or None if it has to be read.
        self._monday: date | None = None
        # The time of each session on each day.
        self._saved: dict[str, dict[str, int]] = {}
        self._latest: dict[str, dict[str, int]] = {}
        # These are not in _latest yet, with the hour at which days begin for
        # them, which is also where they are split when they are saved.
        self._changed: dict[str, tuple[Segments, int]] = {}
        self._retry_at = 0

    def set_session(self, session_id: str, segments: Segments, hour: int) -> None:
        """Use this instead of what is saved for the session, now and later.
        Its days begin at the hour, like where it is split when it is saved.

        So it never counts twice, no matter whether or when it is saved.
        """
        # The rest is done later, so that this cannot fail.
        self._changed[session_id] = segments, hour

    def read_again(self) -> None:
        self._monday = None

    def forget(self, session_id: str) -> None:
        """Count what is saved for the session again, instead of what
        set_session() gave, and read the file again. Only for a session that
        is never saved again, because its records can be different now."""
        self._changed.pop(session_id, None)
        self._latest.pop(session_id, None)
        self.read_again()

    def totals(self) -> Totals | None:
        """Return the current totals, or None if the file cannot be read now."""
        now = self._clock()
        today = day_of(now.wall)
        monday = today - timedelta(days=today.weekday())
        days = [str(monday + timedelta(days=number)) for number in range(7)]
        if monday != self._monday:
            if now.awake < self._retry_at:
                return None
            try:
                self._saved = self._store.load_times(days[0], days[-1])
            except (OSError, sqlite3.Error):
                self._retry_at = now.awake + RETRY_MS
                return None
            self._monday = monday
        for session_id, (segments, hour) in self._changed.items():
            times = self._latest[session_id] = Counter()
            for start, end, *_ in segments:
                for day, part_start, part_end in split_by_day(start, end, hour=hour):
                    times[str(day)] += part_end - part_start
        self._changed.clear()
        # The time of each session on the days of this week.
        sessions = [
            [times.get(day, 0) for day in days]
            for times in (self._saved | self._latest).values()
        ]
        return Totals(
            sum(times[today.weekday()] for times in sessions),
            sum(map(sum, sessions)),
            sum(map(any, sessions)),
        )
