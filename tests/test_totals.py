import json
import os
import random
import sqlite3
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from sessions import LABELS, Clock, FlakyStore, disk

from godraw.breakdown import Span
from godraw.days import use_day_start
from godraw.records import Source, split_by_day
from godraw.session import MAX_UNSAVED, SAVE_EVERY, Session
from godraw.totals import RETRY_MS, Totals

SECOND = 1000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE
DAY = 24 * HOUR
# Windows can only convert times before the year 3001 to local dates.
TOO_LATE = round(datetime(3500, 1, 1, tzinfo=UTC).timestamp() * 1000)
# Show the totals, draw for some seconds, and show them again.
DRAW = """import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from sessions import Clock
from godraw.records import RecordStore
from godraw.session import Session

clock = Clock()
clock.wall = int(sys.argv[3])
session = Session(RecordStore(Path(sys.argv[2])), clock, lambda: True)
print(json.dumps(session.totals()))
session.tick()
for _ in range(int(sys.argv[4])):
    clock.run(1000)
    session.tick()
print(json.dumps(session.totals()))
session.close()
"""


def local(day, *time):
    """Return a local time in November 2026, where the 23rd is a Monday."""
    return round(datetime(2026, 11, day, *time).timestamp() * 1000)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "records.db"


@pytest.fixture
def store(path):
    store = FlakyStore(path)
    yield store
    store.close()


@pytest.fixture
def clock():
    clock = Clock()
    # A Wednesday.
    clock.wall = local(25, 12)
    return clock


@pytest.fixture
def user():
    return SimpleNamespace(drawing=False)


@pytest.fixture
def session(store, clock, user):
    return Session(store, clock, lambda: user.drawing)


@pytest.fixture
def reads(store, monkeypatch):
    """List what is read, and how. Reading can fail with an error."""
    reads = SimpleNamespace(error=None, weeks=[])
    load_times = store.load_times

    def load(*days):
        reads.weeks.append(days)
        if reads.error:
            raise reads.error
        return load_times(*days)

    monkeypatch.setattr(store, "load_times", load)
    return reads


def rows(path, columns="session_id, day, duration_ms"):
    """Read the file with a separate connection, so only saved data is seen."""
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            f"SELECT {columns} FROM records ORDER BY id"
        ).fetchall()
    finally:
        connection.close()


def expected(path, session, clock):
    """Calculate the totals from the file and what is not saved yet."""
    unsaved = session.auto._unsaved
    times = [
        (name, date.fromisoformat(day), duration)
        for name, day, duration in rows(path)
        if name not in unsaved
    ]
    for name, segments in unsaved.items():
        for start, end, *_ in segments:
            times += [(name, day, b - a) for day, a, b in split_by_day(start, end)]
    today = datetime.fromtimestamp(clock.wall / 1000).date()
    week = [x for x in times if x[1].isocalendar()[:2] == today.isocalendar()[:2]]
    return Totals(
        sum(duration for _, day, duration in week if day == today),
        sum(duration for _, _, duration in week),
        len({name for name, _, _ in week}),
    )


def run(session, clock, seconds):
    for _ in range(seconds):
        clock.run(SECOND)
        session.tick()


def test_there_is_nothing_at_first(session):
    assert session.totals() == Totals(today=0, week=0, count=0)


def test_saved_time_counts_on_its_days(store, path, clock):
    def add(source, start, *minutes):
        end = start
        segments = []
        for index, length in enumerate(minutes):
            start, end = end, end + length * MINUTE
            segments.append((start, end, *LABELS[index]))
        store.add_session(source, segments)

    add(Source.MANUAL, local(22, 10), 1)
    # The first part was last week.
    add(Source.AUTO, local(22, 23, 50), 20)
    add(Source.AUTO, local(23, 0), 30)
    # With several categories and steps, it is still one session.
    add(Source.MANUAL, local(25, 9), 1, 2, 4)
    add(Source.AUTO, local(25, 10), 5)
    add(Source.MANUAL, local(26, 23, 59), 2)
    # The second part is next week.
    add(Source.MANUAL, local(29, 23, 58), 7)
    add(Source.AUTO, local(30, 8), 3)
    # This was never finished.
    store.save_unfinished("a", [(local(25, 11), local(25, 12), "", "")])
    before = path.read_bytes()

    session = Session(store, clock)
    for day, *minutes, count in (
        (22, 11, 11, 2),
        (23, 40, 10 + 30 + 12 + 2 + 2, 6),
        (24, 0, 56, 6),
        (25, 12, 56, 6),
        (26, 1, 56, 6),
        (27, 1, 56, 6),
        (29, 2, 56, 6),
        (30, 8, 8, 2),
    ):
        for time in ((0,), (12,), (23, 59, 59)):
            clock.wall = local(day, *time)
            totals = Totals(*(x * MINUTE for x in minutes), count)
            assert session.totals() == totals, (day, time)
            assert expected(path, session, clock) == totals
    assert path.read_bytes() == before


def test_totals_follow_records_that_get_another_time(store, clock, session):
    today = store.add_session(Source.MANUAL, [(local(25, 10), local(25, 11), "A", "")])
    last_week = store.add_session(
        Source.AUTO, [(local(20, 10), local(20, 10, 30), "", "")]
    )
    assert session.totals() == Totals(HOUR, HOUR, 1)
    records = {r.session_id: r for r in session.load_records(5)}
    # From today to another day of this week.
    session.edit_record(records[today], "A", "", local(24, 10), HOUR)
    assert session.totals() == Totals(0, HOUR, 1)
    # From last week to today.
    session.edit_record(records[last_week], "", "", local(25, 9), 40 * MINUTE)
    assert session.totals() == Totals(40 * MINUTE, HOUR + 40 * MINUTE, 2)
    # From this week to the next one.
    records = {r.session_id: r for r in session.load_records(5)}
    session.edit_record(records[today], "A", "", local(30, 10), HOUR)
    assert session.totals() == Totals(40 * MINUTE, 40 * MINUTE, 1)


def test_totals_follow_a_record_of_automatic_time_that_gets_another_time(
    clock, user, session
):
    user.drawing = True
    session.tick()
    run(session, clock, 25)
    assert session.totals() == Totals(25 * SECOND, 25 * SECOND, 1)
    (record,) = session.load_records(5)
    session.edit_record(record, "", "", local(24, 10), MINUTE)
    # Not the time that it had until then, see set_session().
    assert session.totals() == Totals(0, MINUTE, 1)


def test_totals_include_a_new_record(store, clock, session):
    store.add_session(Source.MANUAL, [(local(25, 10), local(25, 11), "A", "")])
    assert session.totals() == Totals(HOUR, HOUR, 1)
    session.add_record("B", "", local(25, 8), 30 * MINUTE)
    assert session.totals() == Totals(90 * MINUTE, 90 * MINUTE, 2)
    session.add_record("B", "", local(23, 8), 10 * MINUTE)
    assert session.totals() == Totals(90 * MINUTE, 100 * MINUTE, 3)
    # Not on other weeks.
    session.add_record("B", "", local(22, 8), 10 * MINUTE)
    session.add_record("B", "", local(30, 8), 10 * MINUTE)
    assert session.totals() == Totals(90 * MINUTE, 100 * MINUTE, 3)


def test_automatic_time_counts_at_once_and_only_once(
    store, path, clock, user, session, reads
):
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    store.add_session(Source.AUTO, [(local(24, 8), local(24, 9), "", "")])
    assert session.totals() == Totals(HOUR, 2 * HOUR, 2)
    user.drawing = True
    session.tick()
    # It has no time yet.
    assert session.totals() == Totals(HOUR, 2 * HOUR, 2)
    for second in range(1, 3 * SAVE_EVERY + 5):
        run(session, clock, 1)
        time = second * SECOND
        assert session.totals() == Totals(HOUR + time, 2 * HOUR + time, 3)
        assert expected(path, session, clock) == session.totals()
    assert session.auto._unsaved
    session.auto.save()
    assert not session.auto._unsaved
    assert session.totals() == Totals(HOUR + time, 2 * HOUR + time, 3)

    # It stays after the drawing, and another session is added to it.
    user.drawing = False
    run(session, clock, 10 * 60)
    time += SECOND
    assert session.totals() == Totals(HOUR + time, 2 * HOUR + time, 3)
    user.drawing = True
    run(session, clock, 6)
    time += 5 * SECOND
    assert session.totals() == Totals(HOUR + time, 2 * HOUR + time, 4)
    assert expected(path, session, clock) == session.totals()
    # The file was only read once.
    assert reads.weeks == [("2026-11-23", "2026-11-29")]
    before = session.totals()
    session.close()
    store.__init__(path)
    again = Session(store, clock)
    assert again.totals() == before


@pytest.mark.parametrize("problem", ["before", "after"])
def test_time_that_could_not_be_saved_counts_once(
    store, path, clock, user, session, problem
):
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    user.drawing = True
    session.tick()
    run(session, clock, SAVE_EVERY + 2)
    # Either nothing more is saved, or only an error is reported.
    store.problem = problem
    for count in range(1, MAX_UNSAVED + 3):
        for _ in range(SAVE_EVERY + 2):
            run(session, clock, 1)
            assert session.totals() == expected(path, session, clock)
        assert session.totals().count == 1 + min(count, MAX_UNSAVED)
        clock.run(HOUR)
    assert len(session.auto._unsaved) == MAX_UNSAVED
    store.problem = None
    run(session, clock, 1)
    totals = session.totals()
    assert session.auto._unsaved == {}
    assert totals == expected(path, session, clock)
    # Nothing is left out: the first second of each part does not count.
    parts = MAX_UNSAVED + 2
    drawn = SAVE_EVERY + 2 + (SAVE_EVERY + 2) * parts - (parts - 1)
    assert totals.week == HOUR + drawn * SECOND


def test_failed_reads_do_not_lose_or_repeat_unsaved_sessions(
    store, path, clock, user, session, reads
):
    reads.error = sqlite3.OperationalError("database is locked")
    store.problem = "after"
    user.drawing = True
    for _ in range(3):
        session.tick()
        run(session, clock, SAVE_EVERY + 1)
        assert session.totals() is None
        clock.run(HOUR)
    assert len(session.auto._unsaved) == 3
    assert len(rows(path)) >= 1
    reads.error = None
    totals = session.totals()
    assert totals == expected(path, session, clock)
    assert totals == Totals(*[3 * (SAVE_EVERY + 1) * SECOND] * 2, 3)


def test_manual_time_only_counts_when_it_is_finished(
    store, path, clock, session, reads
):
    nothing = Totals(0, 0, 0)
    session.start()
    run(session, clock, 60)
    assert session.totals() == nothing
    session.pause()
    run(session, clock, 60)
    assert session.totals() == nothing
    session.reset()
    assert session.totals() == nothing
    session.undo_reset()
    session.start()
    run(session, clock, 30)
    assert session.totals() == nothing
    session.set_label("A", "x")
    run(session, clock, 30)
    assert session.finish()
    assert session.totals() == Totals(2 * MINUTE, 2 * MINUTE, 1)
    assert expected(path, session, clock) == session.totals()
    assert not session.finish()
    session.start()
    run(session, clock, 5)
    session.reset()
    assert session.totals() == Totals(2 * MINUTE, 2 * MINUTE, 1)


def test_manual_time_does_not_count_if_nothing_was_saved(store, clock, session):
    session.start()
    run(session, clock, 60)
    store.problem = "before"
    for _ in range(2):
        with pytest.raises(sqlite3.OperationalError):
            session.finish()
        assert session.totals() == Totals(0, 0, 0)
    store.problem = None
    session.finish()
    assert session.totals() == Totals(MINUTE, MINUTE, 1)


@pytest.mark.parametrize("action", ["finish", "reset"])
def test_manual_time_counts_if_it_was_saved_despite_an_error(
    store, path, clock, session, action
):
    session.start()
    run(session, clock, 60)
    assert session.totals() == Totals(0, 0, 0)
    store.problem = "after"
    for _ in range(2):
        with pytest.raises(sqlite3.OperationalError):
            session.finish()
        # It is in the file, and trying again replaces it.
        assert session.totals() == Totals(MINUTE, MINUTE, 1)
        assert expected(path, session, clock) == session.totals()
    store.problem = None
    if action == "finish":
        session.start()
        run(session, clock, 30)
        # Until it is finished, the new time does not count.
        assert session.totals() == Totals(MINUTE, MINUTE, 1)
    getattr(session, action)()
    time = MINUTE + (30 * SECOND if action == "finish" else 0)
    assert session.totals() == Totals(time, time, 1)
    assert expected(path, session, clock) == session.totals()


def test_manual_and_automatic_time_are_added(path, clock, user, session):
    user.drawing = True
    session.tick()
    run(session, clock, 10)
    session.start()
    run(session, clock, 20)
    assert session.totals() == Totals(10 * SECOND, 10 * SECOND, 1)
    session.pause()
    session.tick()
    run(session, clock, 5)
    # Manual timing ended the first automatic session.
    assert session.totals() == Totals(15 * SECOND, 15 * SECOND, 2)
    session.finish()
    assert session.totals() == Totals(35 * SECOND, 35 * SECOND, 3)
    assert expected(path, session, clock) == session.totals()


@pytest.mark.parametrize("problem", [None, "before", "after"])
@pytest.mark.parametrize("day", [26, 30])
def test_running_session_is_split_at_midnight(
    store, path, clock, user, session, reads, day, problem
):
    """The 30th is a Monday, so it also starts a new week."""
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    # The clock was wrong when this was saved.
    store.add_session(Source.AUTO, [(local(day, 8), local(day, 9), "", "")])
    store.problem = problem
    clock.wall = local(day, 0) - 25 * SECOND
    user.drawing = True
    session.tick()
    run(session, clock, 24)
    time = 24 * SECOND
    if day == 26:
        assert session.totals() == Totals(HOUR + time, 2 * HOUR + time, 3)
    else:
        assert session.totals() == Totals(time, HOUR + time, 2)
    for second in range(40):
        run(session, clock, 1)
        today = HOUR + second * SECOND
        # The other part was yesterday.
        week = today + (HOUR + 25 * SECOND if day == 26 else 0)
        # At midnight, it has no time on the new day yet.
        count = 3 if day == 26 else 2 if second else 1
        assert session.totals() == Totals(today, week, count)
        assert expected(path, session, clock) == session.totals()
    assert len(reads.weeks) == (1 if day == 26 else 2)


def test_today_ends_at_the_hour_the_day_begins(store, clock, session):
    use_day_start(4)
    # Drawing on Wednesday night counts for Tuesday.
    store.add_session(Source.AUTO, [(local(25, 1), local(25, 2), "", "")])
    clock.wall = local(25, 3, 59)
    assert session.totals() == Totals(HOUR, HOUR, 1)
    clock.wall = local(25, 4)
    assert session.totals() == Totals(0, HOUR, 1)


def test_week_begins_on_monday_at_the_hour_the_day_begins(store, clock, session):
    use_day_start(4)
    # The 30th is a Monday, and this is Sunday night.
    store.add_session(Source.AUTO, [(local(30, 3), local(30, 3, 30), "", "")])
    clock.wall = local(30, 3, 45)
    assert session.totals() == Totals(30 * MINUTE, 30 * MINUTE, 1)
    clock.wall = local(30, 4)
    assert session.totals() == Totals(0, 0, 0)


def same_as_saved(store, clock, session):
    """Return whether the totals are what the file has for today and this
    week, and what they would be after a restart."""
    totals = session.totals()
    return (
        totals.today == sum(session.load_sums(Span.TODAY).values())
        and totals.week == sum(session.load_sums(Span.WEEK).values())
        and Session(store, clock).totals() == totals
    )


def draw(session, clock, user, seconds):
    """Draw for this many seconds from now, and stop."""
    user.drawing = True
    session.tick()
    run(session, clock, seconds - 1)
    user.drawing = False
    run(session, clock, 1)


def test_totals_are_what_is_saved_after_another_hour_for_the_day(
    store, path, clock, user, session
):
    clock.wall = local(26, 1)
    draw(session, clock, user, 1801)
    run(session, clock, 60)
    assert rows(path, "day, duration_ms") == [("2026-11-26", 1_801_000)]
    # Now that day only begins at 3, it is still the 25th.
    clock.wall = local(26, 2, 30)
    use_day_start(3)
    run(session, clock, 120)
    assert session.totals() == Totals(0, 1_801_000, 1)
    assert same_as_saved(store, clock, session)
    # A new session, after a break, is on the days that begin at 3.
    draw(session, clock, user, 60)
    run(session, clock, 20)
    assert rows(path, "day, duration_ms") == [
        ("2026-11-26", 1_801_000),
        ("2026-11-25", MINUTE),
    ]
    assert session.totals() == Totals(MINUTE, 1_861_000, 2)
    assert same_as_saved(store, clock, session)


def test_saved_session_keeps_its_day_with_another_hour_for_the_day(
    store, path, clock, user, session
):
    clock.wall = local(26, 1)
    draw(session, clock, user, 1800)
    run(session, clock, 60)
    clock.wall = local(26, 10)
    use_day_start(4)
    written = store.changes
    run(session, clock, 2 * SAVE_EVERY)
    assert store.changes == written
    assert rows(path, "day, duration_ms") == [("2026-11-26", 1_800_000)]
    assert session.totals() == Totals(1_800_000, 1_800_000, 1)
    assert same_as_saved(store, clock, session)


def test_session_that_goes_on_keeps_the_hour_it_began_with(
    store, path, clock, user, session
):
    clock.wall = local(26, 3, 59)
    user.drawing = True
    session.tick()
    run(session, clock, 29)
    # It is not split at 4, where the days begin from now on.
    use_day_start(4)
    run(session, clock, 61)
    user.drawing = False
    run(session, clock, 20)
    assert rows(path, "day, duration_ms") == [("2026-11-26", 91_000)]
    assert session.totals() == Totals(91_000, 91_000, 1)
    assert same_as_saved(store, clock, session)


def test_automatic_time_that_is_saved_at_once_keeps_its_day(
    store, path, clock, user, session
):
    clock.wall = local(26, 1)
    draw(session, clock, user, 65)
    assert rows(path, "day, duration_ms") == [("2026-11-26", 59_000)]
    use_day_start(3)
    # Starting the timer saves the rest of the automatic time first.
    session.start()
    assert rows(path, "day, duration_ms") == [("2026-11-26", 65_000)]
    assert session.totals() == Totals(0, 65_000, 1)
    assert same_as_saved(store, clock, session)


def test_session_that_could_not_be_saved_keeps_its_hour(
    store, path, clock, user, session
):
    clock.wall = local(26, 3, 50)
    store.problem = "before"
    draw(session, clock, user, 60)
    run(session, clock, 20)
    use_day_start(4)
    # Another session after a break, still not saved.
    clock.run(10 * MINUTE)
    draw(session, clock, user, 60)
    store.problem = None
    run(session, clock, 20)
    # The first one began at 3:50 before days began at 4.
    assert rows(path, "day, duration_ms") == [
        ("2026-11-26", MINUTE),
        ("2026-11-26", MINUTE),
    ]
    assert same_as_saved(store, clock, session)


def test_session_that_comes_back_after_a_reset_keeps_its_hour(
    store, path, clock, user, session
):
    clock.wall = local(26, 3, 50)
    draw(session, clock, user, 60)
    run(session, clock, 20)
    assert session.auto.reset()
    use_day_start(4)
    assert session.auto.undo_reset()
    run(session, clock, 20)
    assert rows(path, "day, duration_ms") == [("2026-11-26", MINUTE)]
    assert session.totals() == Totals(0, MINUTE, 1)
    assert same_as_saved(store, clock, session)


def test_session_reset_after_another_hour_comes_back_with_its_own(
    store, path, clock, user, session
):
    clock.wall = local(26, 3, 50)
    draw(session, clock, user, 60)
    run(session, clock, 20)
    use_day_start(4)
    assert session.auto.reset()
    assert session.auto.undo_reset()
    run(session, clock, 20)
    assert rows(path, "day, duration_ms") == [("2026-11-26", MINUTE)]
    assert same_as_saved(store, clock, session)


def test_time_that_was_deleted_stays_deleted_with_another_hour_for_the_day(
    clock, user, session
):
    clock.wall = local(25, 3, 59)
    user.drawing = True
    session.tick()
    run(session, clock, 119)
    user.drawing = False
    run(session, clock, 1)
    (record,) = session.load_records(10)
    session.delete_record(record)
    assert session.totals() == Totals(0, 0, 0)
    use_day_start(4)
    assert session.totals() == Totals(0, 0, 0)


def test_changes_of_the_system_time_show_another_day_or_week(
    store, path, clock, user, session, reads
):
    for day in (16, 18, 24, 25, 27):
        start = local(day, 8)
        store.add_session(Source.AUTO, [(start, start + day * MINUTE, "", "")])
    user.drawing = True
    for days, minutes, weeks in (
        (0, (25, 24 + 25 + 27), 1),
        (2, (27, 24 + 25 + 27), 1),
        (-3, (24, 24 + 25 + 27), 1),
        (-6, (18, 16 + 18), 2),
        (-2, (16, 16 + 18), 2),
        (9, (25, 24 + 25 + 27), 3),
        (300, (0, 0), 4),
        (-300, (25, 24 + 25 + 27), 5),
    ):
        clock.wall += days * DAY
        totals = session.totals()
        session.tick()
        assert session.totals() == totals
        run(session, clock, 2)
        assert session.totals() == expected(path, session, clock)
        assert totals.week >= minutes[1] * MINUTE
        assert len(reads.weeks) == weeks
        # Time since the last change is not added again.
        added = session.totals().today - totals.today
        assert added == 2 * SECOND
        assert totals.today // MINUTE == minutes[0]


def test_saved_days_stay_the_same_in_another_time_zone(path):
    def draw(zone, start, seconds):
        # A running process keeps its time zone, so this starts new ones.
        arguments = [Path(__file__).parent, path, start, seconds]
        result = subprocess.run(
            [sys.executable, "-c", DRAW, *map(str, arguments)],
            env=os.environ | {"TZ": zone},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert (result.returncode, result.stderr) == (0, "")
        return [Totals(*json.loads(line)) for line in result.stdout.splitlines()]

    # This is the start of Monday in China (UTC+8), and still Sunday in UTC.
    midnight = round(datetime(2026, 11, 29, 16, tzinfo=UTC).timestamp() * 1000)
    monday = Totals(20 * SECOND, 20 * SECOND, 1)
    start = midnight - 10 * SECOND
    assert draw("CST-8", start, 30) == [Totals(0, 0, 0), monday]
    saved = rows(path, "*")
    sunday, later = Totals(10 * SECOND, 10 * SECOND, 1), midnight + MINUTE
    with_more = Totals(15 * SECOND, 15 * SECOND, 2)
    assert draw("UTC0", later, 5) == [sunday, with_more]
    assert draw("CST-8", later + MINUTE, 0) == [monday, monday]
    assert rows(path, "*")[:-1] == saved
    days = [(day, time // SECOND) for _, day, time in rows(path)]
    assert days == [("2026-11-29", 10), ("2026-11-30", 20), ("2026-11-29", 5)]


def test_sleep_does_not_count(store, path, clock, user, session):
    user.drawing = True
    session.tick()
    run(session, clock, 5)
    # The computer sleeps during midnight.
    clock.wall += 14 * HOUR
    assert session.totals() == Totals(0, 5 * SECOND, 1)
    session.tick()
    run(session, clock, 3)
    assert session.totals() == Totals(3 * SECOND, 8 * SECOND, 2)
    assert expected(path, session, clock) == session.totals()


@pytest.mark.parametrize(
    "error",
    [
        OSError("problem"),
        sqlite3.OperationalError("database is locked"),
        sqlite3.DatabaseError("malformed"),
    ],
)
def test_unknown_totals_are_not_zero(
    store, path, clock, user, session, reads, error
):
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    reads.error = error
    user.drawing = True
    session.tick()
    # Each attempt can take long, so there are only a few.
    for second in range(25):
        assert session.totals() is None
        assert session.totals() is None
        assert len(reads.weeks) == 1 + second // (RETRY_MS // SECOND)
        run(session, clock, 1)
    # Time during sleep does not matter.
    clock.wall += HOUR
    assert session.totals() is None
    attempts = len(reads.weeks)
    reads.error = None
    run(session, clock, RETRY_MS // SECOND - 6)
    assert session.totals() is None
    assert len(reads.weeks) == attempts
    run(session, clock, 1)
    totals = session.totals()
    assert len(reads.weeks) == attempts + 1
    assert totals == expected(path, session, clock)
    assert totals.week > HOUR
    # Errors do not matter any more, until it has to be read again.
    reads.error = error
    run(session, clock, 60)
    assert session.totals() == expected(path, session, clock)
    assert len(reads.weeks) == attempts + 1


def test_totals_are_unknown_if_the_file_cannot_be_read_after_finish(
    path, clock, session, reads
):
    assert session.totals() == Totals(0, 0, 0)
    session.start()
    run(session, clock, 60)
    reads.error = sqlite3.OperationalError("database is locked")
    session.finish()
    assert session.totals() is None
    reads.error = None
    run(session, clock, RETRY_MS // SECOND - 1)
    assert session.totals() is None
    run(session, clock, 1)
    assert session.totals() == Totals(MINUTE, MINUTE, 1)


def test_another_week_is_unknown_until_it_can_be_read(
    store, path, clock, user, session, reads
):
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    assert session.totals() == Totals(HOUR, HOUR, 1)
    reads.error = sqlite3.OperationalError("database is locked")
    clock.wall = local(30, 0) - 5 * SECOND
    user.drawing = True
    session.tick()
    run(session, clock, 4)
    assert session.totals() == Totals(4 * SECOND, HOUR + 4 * SECOND, 2)
    run(session, clock, 3)
    assert session.totals() is None
    reads.error = None
    clock.run(RETRY_MS)
    assert session.totals() == Totals(2 * SECOND, 2 * SECOND, 1)
    assert expected(path, session, clock) == session.totals()


def test_file_that_another_program_changes_is_only_unknown_for_a_while(
    path, clock, session, store
):
    other = sqlite3.connect(path)
    other.execute("BEGIN EXCLUSIVE")
    assert session.totals() is None
    other.rollback()
    other.close()
    clock.run(RETRY_MS)
    assert session.totals() == Totals(0, 0, 0)


def test_damaged_records_are_unknown(path, clock, session):
    other = sqlite3.connect(path)
    other.execute(
        "INSERT INTO records (session_id, source, category, step, day, started_at, "
        "ended_at, duration_ms) VALUES "
        "(CAST(x'ff' AS TEXT), 'auto', '', '', '2026-11-25', 0, 1, 1)"
    )
    other.commit()
    other.close()
    before = path.read_bytes()
    assert session.totals() is None
    assert path.read_bytes() == before


def test_totals_are_unknown_while_the_clock_cannot_be_read(
    store, clock, session, monkeypatch
):
    def fail(clock):
        raise OSError("problem")

    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    for _ in range(2):
        with monkeypatch.context() as context:
            context.setattr(Clock, "__call__", fail)
            assert session.totals() is None
        assert session.totals() == Totals(HOUR, HOUR, 1)


def test_totals_are_unknown_while_the_system_time_is_too_late(
    store, clock, session, reads
):
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    now = clock.wall
    for _ in range(2):
        clock.wall = TOO_LATE
        run(session, clock, 2)
        assert session.totals() is None
        clock.wall = now
        assert session.totals() == Totals(HOUR, HOUR, 1)
    assert len(reads.weeks) == 1


def test_totals_stay_unknown_if_some_time_is_too_late_to_be_saved(
    store, path, clock, user, session
):
    store.add_session(Source.MANUAL, [(local(25, 8), local(25, 9), "", "")])
    assert session.totals() == Totals(HOUR, HOUR, 1)
    now, clock.wall = clock.wall, TOO_LATE
    user.drawing = True
    session.tick()
    run(session, clock, 2 * SAVE_EVERY)
    assert session.totals() is None
    # Any number would leave out that time, even after another session.
    clock.wall = now
    for _ in range(2):
        for _ in range(2 * SAVE_EVERY):
            run(session, clock, 1)
            assert session.totals() is None
            assert isinstance(session.auto.save_error, OSError)
        clock.run(HOUR)

    # Only what could be saved is left after a restart.
    session.close()
    store.__init__(path)
    again = Session(store, clock)
    assert again.totals() == expected(path, again, clock)
    assert again.totals().today > HOUR


def test_problem_with_the_totals_does_not_affect_recording(
    path, clock, user, session, monkeypatch
):
    def fail(*args):
        raise OSError("problem")

    monkeypatch.setattr("godraw.totals.split_by_day", fail)
    user.drawing = True
    session.tick()
    run(session, clock, 2 * SAVE_EVERY)
    assert session.auto.save_error is None
    assert disk(path)[0][0][2] >= SAVE_EVERY * SECOND


@pytest.mark.parametrize("seed", range(30))
def test_random_use_always_has_the_right_totals(store, path, clock, user, reads, seed):
    rng = random.Random(seed)
    # Close to the end of a week.
    clock.wall = local(29, 23, 55)
    for day in range(16, 31, 2):
        store.add_session(Source.AUTO, [(local(day, 8), local(day, 9), "", "")])
    saved = rows(path, "*")
    session = Session(store, clock, lambda: user.drawing)
    unknown = 0
    for _ in range(300):
        store.problem = rng.choice([None] * 6 + ["before", "after"])
        reads.error = rng.choice([None] * 6 + [OSError("problem")])
        user.drawing = rng.random() < 0.7
        action = rng.choice(
            ["tick"] * 12
            + ["start", "pause", "finish", "finish", "reset", "undo_reset"]
            + ["set_label", "break", "change", "save"]
        )
        arguments = rng.choice(LABELS) if action == "set_label" else ()
        if action == "break":
            clock.run(rng.choice([20 * SECOND, 10 * MINUTE]))
        elif action == "change":
            clock.wall += rng.choice([-DAY, -HOUR, HOUR, DAY, 7 * DAY])
        else:
            if action == "tick":
                clock.run(SECOND)
            try:
                getattr(session, action)(*arguments)
            except sqlite3.OperationalError:
                pass
        totals = session.totals()
        if totals is None:
            unknown += 1
        else:
            assert totals == expected(path, session, clock), action
    assert unknown < 250
    store.problem = reads.error = None
    clock.run(RETRY_MS)
    session.auto.save(try_all=True)
    totals = session.totals()
    assert session.auto._unsaved == {}
    assert totals == expected(path, session, clock)
    assert rows(path, "*")[: len(saved)] == saved
