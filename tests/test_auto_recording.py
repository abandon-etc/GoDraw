import random
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sessions import (
    LABELS,
    START,
    Clock,
    FlakyStore,
    disk,
    is_running,
    play_auto,
    total,
)

from godraw.records import RecordChangedError, RecordStore, Source
from godraw.session import (
    MAX_UNSAVED,
    SAVE_EVERY,
    Session,
    UnsavedSessionError,
)
from godraw.timer import UNDO_MS, State

SECOND = 1000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE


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
    return Clock()


@pytest.fixture
def user():
    """What the user is doing, how often it was checked, and what happens then."""
    return SimpleNamespace(drawing=True, checks=0, meanwhile=lambda: None)


def create(store, clock, user):
    def is_drawing():
        user.checks += 1
        user.meanwhile()
        return user.drawing

    return Session(store, clock, is_drawing)


@pytest.fixture
def session(store, clock, user):
    """Drawing starts to count with the first tick."""
    session = create(store, clock, user)
    session.tick()
    return session


def run(session, clock, seconds):
    for _ in range(seconds):
        clock.run(SECOND)
        session.tick()


def draw_again(session, clock):
    """Start a new session after a long break that does not count."""
    clock.run(HOUR)
    session.tick()


@pytest.fixture
def broken(monkeypatch, store):
    """Sessions that cannot be saved, and the IDs of all that were tried."""
    broken = SimpleNamespace(ids=set(), tried=[])
    add_session = store.add_session

    def add(source, segments, *, session_id, **kwargs):
        broken.tried.append(session_id)
        if session_id in broken.ids:
            raise OSError("bad session")
        return add_session(source, segments, session_id=session_id, **kwargs)

    monkeypatch.setattr(store, "add_session", add)
    return broken


def select(path, columns, source="auto"):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            f"SELECT {columns} FROM records WHERE source = ? ORDER BY started_at, id",
            (source,),
        ).fetchall()
    finally:
        connection.close()


def times(path, source="auto"):
    """Return the saved time of each session, from first to last."""
    sessions = Counter()
    for session_id, duration in select(path, "session_id, duration_ms", source):
        sessions[session_id] += duration
    return list(sessions.values())


def labels(path):
    """Return the saved time of each category and step."""
    saved = Counter()
    for category, step, duration in select(path, "category, step, duration_ms"):
        saved[category, step] += duration
    return saved


def test_nothing_is_recorded_by_default(store, path, clock):
    session = Session(store, clock)
    run(session, clock, 60)
    session.close()
    assert disk(path) == ([], [])


def test_drawing_is_saved_regularly(path, store, clock, session):
    statements = []
    store._db.set_trace_callback(statements.append)
    for second in range(1, 60):
        run(session, clock, 1)
        lost = second * SECOND - sum(times(path))
        assert 0 <= lost < SAVE_EVERY * SECOND
        # Always the same session, with one row.
        assert len(select(path, "id")) <= 1
    saves = [text for text in statements if text.startswith("DELETE FROM records")]
    assert len(saves) == 60 / SAVE_EVERY
    assert session.auto.save_error is None


def test_nothing_is_saved_if_nothing_changed(store, path, clock, user, session):
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    assert times(path) == [SECOND]
    store.problem = "before"
    run(session, clock, 3 * SAVE_EVERY)
    assert session.auto.save_error is None


def test_time_has_the_category_and_step_of_the_small_window(path, clock, session):
    for *label, seconds in ("", "", 3), ("A", "x", 5), ("", "x", 7), ("A", "x", 2):
        session.set_label(*label)
        # It is only used from the next tick on.
        session.tick()
        run(session, clock, seconds)
    clock.run(400)
    session.set_label("B", "")
    clock.run(600)
    session.tick()
    run(session, clock, 4)
    session.close()
    assert labels(path) == {
        ("", ""): 3 * SECOND,
        ("A", "x"): 8 * SECOND,
        ("", "x"): 7 * SECOND,
        ("B", ""): 4 * SECOND,
    }
    assert times(path) == [22 * SECOND]


def test_time_never_gets_an_earlier_label_when_drawing_starts_again(
    store, path, user
):
    class MovingClock(Clock):
        def __call__(self):
            self.run(1)  # Time really passes between two reads.
            return super().__call__()

    clock = MovingClock()
    session = create(store, clock, user)
    for label, seconds in (("A", "x"), 5), (("B", ""), 10):
        session.set_label(*label)
        user.drawing = True
        session.tick()
        run(session, clock, seconds)
        user.drawing = False
        session.tick()
    session.close()
    assert session.auto.save_error is None
    saved = labels(path)
    assert set(saved) == {("A", "x"), ("B", "")}
    assert len(select(path, "id")) == 2
    segments = session.auto._segments
    assert [label for _, _, *label in segments] == [["A", "x"], ["B", ""]]


@pytest.mark.parametrize("extra, count", [(0, 1), (1, 2)])
def test_only_a_break_of_over_five_minutes_starts_a_new_session(
    path, clock, user, session, extra, count
):
    run(session, clock, 60)
    user.drawing = False
    run(session, clock, 5 * 60 - 1)
    user.drawing = True
    clock.run(SECOND + extra)
    session.tick()
    run(session, clock, 30)
    session.close()
    # The first second of the break also counts.
    parts = [61 * SECOND, 30 * SECOND]
    assert times(path) == (parts if count == 2 else [sum(parts)])
    start, end = select(path, "started_at, ended_at")[0]
    assert start == START
    assert end == START + (61 * SECOND if count == 2 else 390 * SECOND)


def test_one_wrong_check_only_costs_one_second(path, clock, user, session):
    run(session, clock, 20)
    user.drawing = False
    run(session, clock, 1)
    user.drawing = True
    run(session, clock, 20)
    session.close()
    assert times(path) == [40 * SECOND]


def test_time_of_a_session_is_exactly_what_counts(clock, user, session):
    def check(seconds):
        assert session.auto.elapsed_ms() == seconds * SECOND

    check(0)
    run(session, clock, 3)
    check(3)
    # Only the next tick decides whether this counts.
    clock.run(10 * SECOND)
    check(3)
    session.tick()
    check(13)
    clock.run(10 * SECOND + 1)
    check(13)
    session.tick()
    check(13)
    # Manual timing starts it again from zero.
    session.start()
    check(0)
    run(session, clock, 5)
    session.pause()
    check(0)
    run(session, clock, 2)
    check(1)
    session.set_timing(True, False, 5)
    run(session, clock, 2)
    check(1)
    session.set_timing(True, True, 5)
    run(session, clock, 2)
    check(2)

    # It stays until there is a new session.
    user.drawing = False
    run(session, clock, 6 * 60)
    check(3)
    user.drawing = True
    session.tick()
    check(0)
    run(session, clock, 1)
    check(1)


def test_many_quick_changes_are_one_record_with_the_right_time(
    path, clock, user, session
):
    for _ in range(600):
        user.drawing = not user.drawing
        run(session, clock, 1)
    session.close()
    assert select(path, "duration_ms") == [(300 * SECOND,)]


def test_time_ends_two_minutes_after_the_last_input(store, path, clock):
    last_input = clock.awake + 30 * SECOND
    session = Session(
        store, clock, lambda: clock.awake - last_input <= 2 * MINUTE
    )
    session.tick()
    run(session, clock, 600)
    # It is noticed at the next tick.
    assert times(path) == [(30 + 120 + 1) * SECOND]


def test_manual_time_is_never_recorded_twice(path, clock, user, session):
    run(session, clock, 10)
    clock.run(400)
    # What came since the last tick counts for neither.
    session.start()
    clock.run(600)
    checks = user.checks
    session.tick()
    run(session, clock, 20)
    # Nobody has to know what is in front.
    assert user.checks == checks
    clock.run(300)
    session.pause()
    clock.run(700)
    session.tick()
    run(session, clock, 5)
    # Even if both happen between two ticks.
    session.start()
    clock.run(300)
    session.pause()
    clock.run(700)
    session.tick()
    run(session, clock, 5)
    assert session.finish()
    session.close()
    assert times(path, "manual") == [21_200]
    # Each start of manual timing ends a session.
    assert times(path) == [10_000, 5_000, 5_000]


def test_starting_manually_does_not_lose_automatic_time(store, path, clock, session):
    run(session, clock, SAVE_EVERY + 3)
    session.start()
    run(session, clock, SAVE_EVERY)
    assert times(path) == [(SAVE_EVERY + 3) * SECOND]


def test_undoing_a_reset_does_not_count_time_twice(path, clock, session):
    session.start()
    run(session, clock, 60)
    assert session.reset()
    session.tick()
    run(session, clock, 3)
    clock.run(400)
    assert session.undo_reset()
    clock.run(600)
    session.tick()
    run(session, clock, 4)
    assert 3 * SECOND < UNDO_MS
    # It is paused, so drawing still counts, until it continues.
    session.start()
    run(session, clock, 10)
    assert session.finish()
    session.close()
    assert times(path, "manual") == [70 * SECOND]
    assert times(path) == [8 * SECOND]


@pytest.mark.parametrize(
    "sleep, total, count",
    [
        (5 * SECOND, 31, 1),
        # The second around a longer sleep is lost.
        (11 * SECOND, 30, 1),
        (4 * MINUTE, 30, 1),
        (2 * HOUR, 30, 2),
        (40 * HOUR, 30, 2),
    ],
)
def test_sleep_does_not_count(path, clock, session, sleep, total, count):
    run(session, clock, 15)
    # There is drawing before and after it.
    clock.run(400)
    clock.wall += sleep
    clock.run(600)
    session.tick()
    run(session, clock, 15)
    session.close()
    assert sum(times(path)) == total * SECOND
    assert len(times(path)) == count
    if count == 2:
        # The first session does not continue on the next day.
        assert select(path, "started_at, ended_at") == [
            (START, START + 15 * SECOND),
            (clock.wall - 15 * SECOND, clock.wall),
        ]


def test_time_after_sleep_only_counts_once_there_is_drawing(
    path, clock, user, session
):
    run(session, clock, 15)
    clock.wall += 2 * HOUR
    user.drawing = False
    run(session, clock, 40)
    user.drawing = True
    session.tick()
    run(session, clock, 5)
    session.close()
    assert times(path) == [15 * SECOND, 5 * SECOND]


@pytest.mark.parametrize("delay, counted", [(10_000, 10_000), (10_001, 0)])
def test_time_only_counts_if_it_was_checked_regularly(
    path, clock, session, delay, counted
):
    run(session, clock, 15)
    clock.run(delay)
    session.tick()
    run(session, clock, 15)
    session.close()
    assert times(path) == [30 * SECOND + counted]


def test_long_delay_also_does_not_count_if_manual_timing_starts(path, clock, session):
    run(session, clock, 15)
    clock.run(HOUR)
    session.start()
    session.close()
    assert times(path) == [15 * SECOND]


@pytest.mark.parametrize("change", [-40 * HOUR, -HOUR, -7000, 7000, HOUR, 40 * HOUR])
def test_changing_the_system_time_does_not_change_the_total(
    path, clock, session, change
):
    for _ in range(3):
        run(session, clock, 15)
        clock.wall += change
        session.tick()
    run(session, clock, 15)
    session.close()
    assert sum(times(path)) == 60 * SECOND
    assert len(times(path)) == (1 if abs(change) < MINUTE else 4)


def test_midnight_splits_the_time_but_not_the_session(store, path, clock, user):
    clock.wall = round(datetime(2026, 11, 28, 23, 59, 30).timestamp() * 1000)
    session = create(store, clock, user)
    session.tick()
    run(session, clock, 90)
    session.close()
    assert select(path, "day, duration_ms") == [
        ("2026-11-28", 30 * SECOND),
        ("2026-11-29", 60 * SECOND),
    ]
    assert times(path) == [90 * SECOND]


@pytest.mark.parametrize("problem", ["before", "after"])
def test_failed_saves_neither_lose_nor_repeat_sessions(
    store, path, clock, user, session, broken, problem
):
    run(session, clock, 15)
    store.problem = problem
    for seconds in 15, 3, 40:
        # A long break always starts a new session.
        user.drawing = False
        run(session, clock, 6 * 60)
        user.drawing = True
        session.tick()
        run(session, clock, seconds)
        assert str(session.auto.save_error) == "disk problem"
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    # The first second of each break also counts.
    expected = [16 * SECOND, 16 * SECOND, 4 * SECOND, 41 * SECOND]
    assert times(path) == expected
    # Each was always tried with the same ID.
    ids = [session_id for (session_id,) in select(path, "session_id")]
    assert ids == list(dict.fromkeys(broken.tried))
    assert all(broken.tried.count(session_id) > 1 for session_id in ids)

    draw_again(session, clock)
    run(session, clock, 5)
    session.close()
    assert times(path) == [*expected, 5 * SECOND]


@pytest.mark.parametrize("problem", ["before", "after"])
def test_time_is_not_lost_if_it_cannot_be_saved_before_a_new_session(
    store, path, clock, session, problem
):
    # Not all of it is saved yet.
    run(session, clock, SAVE_EVERY + 5)
    assert sum(times(path)) < (SAVE_EVERY + 5) * SECOND
    store.problem = problem
    draw_again(session, clock)
    assert str(session.auto.save_error) == "disk problem"
    store.problem = None
    # Without waiting for the next regular save.
    run(session, clock, 1)
    assert session.auto.save_error is None
    assert times(path) == [(SAVE_EVERY + 5) * SECOND, SECOND]
    run(session, clock, SAVE_EVERY)
    session.close()
    assert times(path) == [(SAVE_EVERY + 5) * SECOND, (SAVE_EVERY + 1) * SECOND]


def test_saving_is_tried_again_while_there_is_no_drawing(
    store, path, clock, user, session
):
    run(session, clock, 5)
    store.problem = "before"
    draw_again(session, clock)
    run(session, clock, 5)
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    assert times(path) == []
    session.start()
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    assert times(path) == [5 * SECOND, 6 * SECOND]


def test_saving_is_tried_again_every_second_without_drawing(
    path, store, clock, user, session
):
    run(session, clock, 2)
    store.problem = "before"
    draw_again(session, clock)
    user.drawing = False
    run(session, clock, 1)
    assert str(session.auto.save_error) == "disk problem"
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    assert times(path) == [2 * SECOND, SECOND]


def test_sessions_that_cannot_be_saved_do_not_affect_anything_else(
    path, clock, session, broken
):
    # Two of them, which are only partly saved.
    for _ in range(2):
        run(session, clock, SAVE_EVERY)
        broken.ids.add(select(path, "session_id")[-1][0])
        run(session, clock, 5)
        draw_again(session, clock)
    broken_times = times(path)
    for second in range(1, 60):
        run(session, clock, 1)
        saved = times(path)
        assert saved[:2] == broken_times
        assert 0 <= second * SECOND - sum(saved[2:]) < (SAVE_EVERY + 2) * SECOND
        assert str(session.auto.save_error) == "bad session"
    session.start()
    run(session, clock, 20)
    assert session.finish()
    assert times(path, "manual") == [20 * SECOND]
    assert session.save_error is None

    broken.ids.clear()
    run(session, clock, 2)
    assert session.auto.save_error is None
    session.close()
    assert times(path) == [15 * SECOND, 15 * SECOND, 59 * SECOND, SECOND]


def leave_unsaved(session, clock, store, count):
    """Record sessions of 1, 2, 3... seconds that cannot be saved yet."""
    store.problem = "before"
    for seconds in range(1, count + 1):
        draw_again(session, clock)
        run(session, clock, seconds)
    # From now on, every tick tries again.
    run(session, clock, SAVE_EVERY)


def test_error_stays_until_everything_is_saved(
    monkeypatch, path, store, clock, session
):
    leave_unsaved(session, clock, store, 2)
    assert str(session.auto.save_error) == "disk problem"

    def fail(*args, **kwargs):
        raise RuntimeError("broken")

    with monkeypatch.context() as patch:
        patch.setattr(store, "add_session", fail)
        with pytest.raises(RuntimeError, match="broken"):
            run(session, clock, 1)
        assert str(session.auto.save_error) == "disk problem"
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    session.close()
    assert times(path) == [SECOND, (2 + SAVE_EVERY + 2) * SECOND]


def test_every_tick_tries_the_next_session_until_one_fails(
    path, store, clock, user, session, broken
):
    # Each try can take a while, for example if the file is locked.
    leave_unsaved(session, clock, store, 5)
    user.drawing = False
    run(session, clock, 1)
    broken.tried.clear()
    for tries in range(1, 11):
        run(session, clock, 1)
        assert len(broken.tried) == tries
    ids = broken.tried[:5]
    assert len(set(ids)) == 5
    assert broken.tried == 2 * ids

    broken.ids.add(ids[2])
    broken.tried.clear()
    store.problem = None
    run(session, clock, 1)
    assert broken.tried == ids[:3]
    run(session, clock, 1)
    assert broken.tried == [*ids[:3], *ids[3:], ids[2]]
    run(session, clock, 1)
    assert broken.tried[5:] == [ids[2], ids[2]]
    assert str(session.auto.save_error) == "bad session"
    assert len(times(path)) == 4


def test_a_break_does_not_try_all_sessions(store, clock, session, broken):
    # Like with other ticks, each try can take a while.
    leave_unsaved(session, clock, store, 5)
    broken.tried.clear()
    draw_again(session, clock)
    assert 1 <= len(broken.tried) <= 2


@pytest.mark.parametrize("closing", [False, True])
def test_every_session_is_tried_before_an_exit(
    path, store, clock, session, broken, closing
):
    leave_unsaved(session, clock, store, 5)
    run(session, clock, 1)
    broken.tried.clear()
    session.auto.save(try_all=True)
    ids = broken.tried[:]
    assert len(ids) == len(set(ids)) == 5
    assert str(session.auto.save_error) == "disk problem"
    assert times(path) == []

    broken.tried.clear()
    broken.ids = {ids[0], ids[3]}
    store.problem = None
    session.close() if closing else session.auto.save(try_all=True)
    assert sorted(broken.tried) == sorted(ids)
    assert str(session.auto.save_error) == "bad session"
    saved = {session_id for (session_id,) in select(path, "session_id")}
    assert saved == set(ids) - broken.ids


def test_an_exit_does_not_try_more_sessions_once_errors_took_too_long(
    monkeypatch, path, store, clock, session, broken
):
    leave_unsaved(session, clock, store, 5)
    seconds = 0

    def fail(source, segments, *, session_id, **kwargs):
        nonlocal seconds
        seconds += 0.6  # For example, if another program uses the file.
        broken.tried.append(session_id)
        raise OSError("slow")

    with monkeypatch.context() as patch:
        time = SimpleNamespace(monotonic=lambda: seconds)
        patch.setattr("godraw.session.time", time)
        patch.setattr(store, "add_session", fail)
        broken.tried.clear()
        session.auto.save(try_all=True)
        assert len(broken.tried) == 2
        # The next time, the others come first, with as much time.
        session.auto.save(try_all=True)
        assert len(broken.tried) == len(set(broken.tried)) == 4
        assert str(session.auto.save_error) == "slow"
    store.problem = None
    session.close()
    assert session.auto.save_error is None
    assert len(times(path)) == 5


def test_an_exit_saves_everything_it_can_even_if_that_takes_long(
    monkeypatch, path, store, clock, session, broken
):
    leave_unsaved(session, clock, store, 5)
    broken.tried.clear()
    session.auto.save(try_all=True)
    ids = broken.tried[:]
    store.problem = None
    broken.ids.add(ids[1])
    seconds = 0
    add_session = store.add_session

    def add_slowly(*args, session_id, **kwargs):
        nonlocal seconds
        seconds += 0.1 if session_id in broken.ids else 2
        return add_session(*args, session_id=session_id, **kwargs)

    time = SimpleNamespace(monotonic=lambda: seconds)
    monkeypatch.setattr("godraw.session.time", time)
    monkeypatch.setattr(store, "add_session", add_slowly)
    session.close()
    assert str(session.auto.save_error) == "bad session"
    saved = {session_id for (session_id,) in select(path, "session_id")}
    assert saved == set(ids) - broken.ids


def test_too_many_unsaved_sessions_continue_the_last_one(
    path, store, clock, session, broken
):
    leave_unsaved(session, clock, store, MAX_UNSAVED + 10)
    assert len(set(broken.tried)) == MAX_UNSAVED
    assert times(path) == []
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    saved = times(path)
    separate = [seconds * SECOND for seconds in range(1, MAX_UNSAVED)]
    assert saved[:-1] == separate
    total = sum(range(1, MAX_UNSAVED + 11)) + SAVE_EVERY + 1
    assert sum(saved) == total * SECOND

    draw_again(session, clock)
    run(session, clock, 5)
    session.close()
    assert times(path) == [*saved, 5 * SECOND]


def test_after_a_crash_everything_counts_once(store, path, clock, user, session):
    run(session, clock, 25)
    session.start()
    run(session, clock, 15)
    # Without closing it.
    again = create(store, clock, user)
    restored = again.timer.elapsed_ms()
    assert 5 * SECOND < restored <= 15 * SECOND
    again.tick()
    run(again, clock, 25)
    assert 15 * SECOND < times(path)[1] <= 25 * SECOND
    # This time, not all of it was saved.
    last = create(store, clock, user)
    last.tick()
    last.start()
    run(last, clock, 10)
    assert last.finish()
    last.close()
    assert times(path, "manual") == [restored + 10 * SECOND]
    assert times(path)[0] == 25 * SECOND
    assert len(times(path)) == 2


def test_closing_saves_the_rest_and_unlocks_the_file(path, clock, session):
    run(session, clock, 5)
    assert times(path) == []
    session.close()
    assert times(path) == [5 * SECOND]
    session.close()
    RecordStore(path).close()
    assert times(path) == [5 * SECOND]


@pytest.mark.parametrize("failing", ["save_unfinished", "add_session"])
def test_closing_saves_the_other_time_if_one_cannot_be_saved(
    monkeypatch, path, store, clock, session, failing
):
    # The automatic time cannot be saved when manual timing starts, and both
    # are not long enough to be saved regularly.
    run(session, clock, 3)
    store.problem = "before"
    session.start()
    run(session, clock, 4)
    store.problem = None
    assert disk(path) == ([], [])

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("disk problem")

    monkeypatch.setattr(store, failing, fail)
    session.close()
    manual = [end - start for start, end, *_ in disk(path)[1]]
    errors = session.save_error, session.auto.save_error
    if failing == "save_unfinished":
        assert (manual, times(path)) == ([], [3 * SECOND])
        assert str(errors[0]) == "disk problem" and errors[1] is None
    else:
        assert (manual, times(path)) == ([4 * SECOND], [])
        assert errors[0] is None and str(errors[1]) == "disk problem"


def test_file_is_unlocked_even_if_the_last_save_fails(store, path, clock, session):
    run(session, clock, 5)
    store.problem = "before"
    session.close()
    assert str(session.auto.save_error) == "disk problem"
    assert session.save_error is None
    RecordStore(path).close()


@pytest.mark.parametrize("drawing", [True, False])
@pytest.mark.parametrize("reads", range(4))
def test_recording_continues_after_the_clock_failed(
    store, path, user, reads, drawing
):
    class UnreliableClock(Clock):
        reads_left = None

        def __call__(self):
            if self.reads_left is not None:
                if not self.reads_left:
                    raise OSError("no clock")
                self.reads_left -= 1
            return super().__call__()

    clock = UnreliableClock()
    session = create(store, clock, user)
    session.tick()
    run(session, clock, 15)
    user.drawing = drawing
    session.set_label("A", "x")
    clock.run(SECOND)
    clock.reads_left = reads
    try:
        session.tick()
    except OSError:
        pass
    clock.reads_left = None
    run(session, clock, 15)
    session.close()
    expected = 31 if drawing else 16
    assert abs(sum(times(path)) - expected * SECOND) <= SECOND


def set_timing(session, manual=True, automatic=True, break_minutes=5):
    session.set_timing(manual, automatic, break_minutes)


@pytest.mark.parametrize("minutes", [1, 7, 120])
@pytest.mark.parametrize("extra, count", [(0, 1), (1, 2)])
def test_break_limit_can_be_chosen(path, clock, session, minutes, extra, count):
    set_timing(session, break_minutes=minutes)
    run(session, clock, 15)
    clock.run(minutes * MINUTE + extra)
    session.tick()
    run(session, clock, 15)
    session.close()
    assert sum(times(path)) == 30 * SECOND
    assert len(times(path)) == count


@pytest.mark.parametrize("old, new, count", [(5, 3, 2), (3, 5, 1), (4, 4, 1)])
def test_changed_break_limit_is_used_from_the_next_tick(
    path, clock, user, session, old, new, count
):
    set_timing(session, break_minutes=old)
    run(session, clock, 15)
    user.drawing = False
    run(session, clock, 4 * 60 - 1)
    before = select(path, "*")
    set_timing(session, break_minutes=new)
    assert select(path, "*") == before
    user.drawing = True
    run(session, clock, 1)
    run(session, clock, 15)
    session.close()
    assert sum(times(path)) == (15 + 1 + 15) * SECOND
    assert len(times(path)) == count
    # An earlier session does not change, even if it would now be another one.
    assert count == 1 or select(path, "*")[0] == before[0]


def test_changing_settings_does_not_interrupt_drawing(
    path, store, clock, session, broken
):
    for minutes in range(1, 60):
        clock.run(400)
        set_timing(session, break_minutes=minutes)
        clock.run(600)
        set_timing(session, break_minutes=121 - minutes)
        session.tick()
    # It also does not save each time, which can take a while if it fails.
    assert len(broken.tried) == 60 // SAVE_EVERY
    session.close()
    assert times(path) == [59 * SECOND]


def test_changing_settings_does_not_interrupt_manual_timing(path, clock, session):
    session.start()
    for minutes in range(1, 31):
        clock.run(400)
        set_timing(session, automatic=minutes % 2 == 0, break_minutes=minutes)
        assert session.timer.state == State.RUNNING
        clock.run(600)
        session.tick()
    assert session.finish()
    session.close()
    assert times(path, "manual") == [30 * SECOND]
    assert times(path) == []


def test_turning_automatic_timing_off_ends_it_and_saves_at_once(
    path, clock, user, session
):
    run(session, clock, 5)
    clock.run(400)
    set_timing(session, automatic=False)
    # Only until the last tick.
    assert times(path) == [5 * SECOND]
    assert not session.auto.running
    checks = user.checks
    clock.run(600)
    session.tick()
    run(session, clock, 60)
    session.start()
    run(session, clock, 5)
    session.pause()
    run(session, clock, 5)
    # Nobody checks what the user is doing.
    assert user.checks == checks
    session.close()
    assert times(path) == [5 * SECOND]


def test_turning_automatic_timing_off_also_saves_time_before_a_short_stop(
    path, clock, user, session
):
    run(session, clock, 3)
    user.drawing = False
    run(session, clock, 2)
    assert times(path) == []
    set_timing(session, automatic=False)
    assert times(path) == [4 * SECOND]


@pytest.mark.parametrize(
    "off, count",
    [
        (1, 1),
        (600, 1),
        (9000, 1),
        (30 * SECOND, 1),
        (5 * MINUTE, 1),
        (5 * MINUTE + 1, 2),
        (2 * HOUR, 2),
    ],
)
@pytest.mark.parametrize("ticks", [False, True])
def test_time_while_automatic_timing_is_off_never_counts(
    path, clock, session, off, count, ticks
):
    run(session, clock, 5)
    set_timing(session, automatic=False)
    if ticks:
        run(session, clock, off // SECOND)
        clock.run(off % SECOND)
    else:
        clock.run(off)
    set_timing(session, automatic=True)
    session.tick()
    run(session, clock, 5)
    session.close()
    # The break is the time without drawing, so also until the last tick.
    assert times(path) == ([10 * SECOND] if count == 1 else 2 * [5 * SECOND])


def test_switching_automatic_timing_quickly_only_costs_the_time_between_ticks(
    path, clock, session
):
    for _ in range(20):
        run(session, clock, 2)
        for automatic in 3 * (False, True):
            clock.run(100)
            set_timing(session, automatic=automatic)
        clock.run(400)
        session.tick()
    session.close()
    assert times(path) == [40 * SECOND]


def test_time_is_still_saved_after_automatic_timing_was_turned_off(
    path, store, clock, session, broken
):
    leave_unsaved(session, clock, store, 3)
    broken.tried.clear()
    set_timing(session, automatic=False)
    assert len(broken.tried) == 1
    # Not again if something else changes.
    for minutes in 1, 2, 3:
        set_timing(session, automatic=False, break_minutes=minutes)
    assert len(broken.tried) == 1
    run(session, clock, 5)
    assert len(broken.tried) == 6
    # Also not when it is turned on again.
    set_timing(session)
    assert len(broken.tried) == 6
    set_timing(session, automatic=False)
    assert len(broken.tried) == 7
    assert str(session.auto.save_error) == "disk problem"
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    assert times(path) == [SECOND, 2 * SECOND, (3 + SAVE_EVERY) * SECOND]


@pytest.mark.parametrize("closing", [False, True])
def test_every_session_is_also_tried_before_an_exit_if_automatic_timing_is_off(
    path, store, clock, session, broken, closing
):
    leave_unsaved(session, clock, store, 3)
    set_timing(session, automatic=False)
    store.problem = None
    session.close() if closing else session.auto.save(try_all=True)
    assert session.auto.save_error is None
    assert len(times(path)) == 3


def test_turning_manual_timing_off_pauses_it_at_once(path, clock, user, session):
    session.start()
    run(session, clock, 5)
    clock.run(300)
    set_timing(session, manual=False)
    assert session.timer.state == State.PAUSED
    assert total(disk(path)[1]) == 5300
    # From now on, it cannot be started, and drawing counts again.
    clock.run(700)
    session.tick()
    for _ in range(3):
        session.start()
        run(session, clock, 1)
    assert session.timer.state == State.PAUSED
    set_timing(session)
    assert session.timer.state == State.PAUSED
    run(session, clock, 2)
    assert total(disk(path)[1]) == session.timer.elapsed_ms() == 5300
    session.start()
    run(session, clock, 1)
    assert session.finish()
    session.close()
    assert times(path, "manual") == [6300]
    assert times(path) == [5 * SECOND]


def test_turning_manual_timing_off_does_not_start_anything(clock, session):
    set_timing(session, manual=False)
    session.start()
    run(session, clock, 5)
    set_timing(session)
    assert session.timer.state == State.IDLE
    assert session.timer.elapsed_ms() == 0


def test_paused_time_and_its_label_stay_while_manual_timing_is_off(
    store, path, clock, user, session
):
    session.set_label("A", "x")
    session.start()
    run(session, clock, 5)
    session.pause()
    before = session.timer.segments, disk(path)[1]
    set_timing(session, manual=False)
    run(session, clock, 20)
    assert (session.timer.segments, disk(path)[1]) == before
    assert session.timer.label == ("A", "x")
    session.close()
    store.close()

    # It is also still there after a restart without manual timing.
    again = RecordStore(path)
    session = create(again, clock, user)
    set_timing(session, manual=False)
    run(session, clock, 20)
    session.start()
    assert session.timer.state == State.PAUSED
    session.close()
    assert disk(path)[1] == before[1]
    assert times(path, "manual") == []
    RecordStore(path).close()


@pytest.mark.parametrize("wait, possible", [(0, True), (UNDO_MS, False)])
def test_reset_can_only_be_undone_in_time_if_manual_timing_is_off(
    path, clock, session, wait, possible
):
    session.start()
    run(session, clock, 5)
    assert session.reset()
    set_timing(session, manual=False)
    clock.run(wait)
    set_timing(session)
    assert session.undo_reset() == possible
    assert session.timer.state == (State.PAUSED if possible else State.IDLE)
    assert total(disk(path)[1]) == (5 * SECOND if possible else 0)


@pytest.mark.parametrize("problem", ["before", "after"])
def test_manual_time_is_not_lost_if_it_cannot_be_saved_when_turned_off(
    store, path, clock, session, problem
):
    session.start()
    run(session, clock, 5)
    store.problem = problem
    set_timing(session, manual=False)
    run(session, clock, 3)
    assert str(session.save_error) == "disk problem"
    assert session.timer.elapsed_ms() == 5 * SECOND
    store.problem = None
    run(session, clock, 1)
    assert session.save_error is None
    assert total(disk(path)[1]) == 5 * SECOND


def test_timing_is_turned_off_even_if_the_clock_fails(store, path, user):
    class UnreliableClock(Clock):
        works = True

        def __call__(self):
            if not self.works:
                raise OSError("no clock")
            return super().__call__()

    clock = UnreliableClock()
    session = create(store, clock, user)
    session.tick()
    run(session, clock, 5)
    session.start()
    run(session, clock, 5)
    clock.works = False
    with pytest.raises(OSError, match="no clock"):
        set_timing(session, manual=False, automatic=False)
    assert session.timer.state == State.RUNNING
    clock.works = True
    checks = user.checks
    # It is paused later, and also nothing is checked.
    run(session, clock, 3)
    assert session.timer.state == State.PAUSED
    assert user.checks == checks
    session.close()
    assert total(disk(path)[1]) == 6 * SECOND
    assert times(path) == [5 * SECOND]


@pytest.mark.parametrize("error", [OSError, RuntimeError, MemoryError])
@pytest.mark.parametrize("failed", [1, 30])
def test_failed_checks_do_not_count_and_do_not_stop_anything(
    path, clock, user, session, error, failed
):
    def fail():
        raise error("secret.exe")

    run(session, clock, 15)
    user.meanwhile = fail
    run(session, clock, failed)
    assert not session.auto.running
    assert session.save_error is session.auto.save_error is None
    user.meanwhile = lambda: None
    run(session, clock, 15)
    session.close()
    # Like without drawing, the first one ends it.
    assert times(path) == [(15 + 1 + 14) * SECOND]


def test_manual_timing_continues_while_checks_fail(path, clock, user, session):
    def fail():
        raise OSError("secret.exe")

    user.meanwhile = fail
    for _ in range(3):
        session.start()
        run(session, clock, 5)
        session.pause()
        run(session, clock, 15)
    assert total(disk(path)[1]) == 15 * SECOND
    assert session.finish()
    session.close()
    assert times(path, "manual") == [15 * SECOND]
    assert times(path) == []


def test_every_tick_checks_once_unless_nothing_can_be_recorded(
    clock, user, session
):
    def check(seconds, checks):
        user.checks = 0
        run(session, clock, seconds)
        assert user.checks == checks

    check(1, 1)
    check(30, 30)
    user.drawing = False
    check(30, 30)
    session.start()
    check(30, 0)
    session.pause()
    check(30, 30)
    set_timing(session, automatic=False)
    check(30, 0)
    set_timing(session, manual=False)
    check(30, 30)


@pytest.mark.parametrize("change", ["off", "manual"])
def test_changes_during_a_check_are_used_at_once(
    path, clock, user, session, change
):
    run(session, clock, 5)
    user.meanwhile = (
        session.start if change == "manual"
        else lambda: set_timing(session, automatic=False)
    )
    run(session, clock, 1)
    assert not session.auto.running
    user.meanwhile = lambda: None
    run(session, clock, 5)
    session.close()
    # Only until the last tick, and never also as manual time.
    assert times(path) == [5 * SECOND]
    assert total(disk(path)[1]) == (5 * SECOND if change == "manual" else 0)


def test_turning_timing_off_does_not_disturb_saving(
    monkeypatch, path, store, clock, session
):
    # Saving does not run an event loop, but nothing should depend on that.
    session.start()
    run(session, clock, 5)
    add_session = store.add_session

    def add(*args, session_id, **kwargs):
        set_timing(session, manual=False, automatic=False)
        session.tick()
        return add_session(*args, session_id=session_id, **kwargs)

    monkeypatch.setattr(store, "add_session", add)
    assert session.finish()
    assert session.timer.state == State.IDLE
    assert times(path, "manual") == [5 * SECOND]


@pytest.mark.parametrize("seed", range(20))
def test_manual_and_automatic_time_never_overlap(
    monkeypatch, store, clock, user, seed
):
    rng = random.Random(seed)
    saved = {}
    add_session = store.add_session

    def add(source, segments, *, session_id, **kwargs):
        saved[session_id] = source, segments
        return add_session(source, segments, session_id=session_id, **kwargs)

    monkeypatch.setattr(store, "add_session", add)
    session = create(store, clock, user)
    switches = [True, True]
    for _ in range(1500):
        clock.run(rng.choice([1, 50, 400, 400, 1000, 1000, 3000]))
        store.problem = rng.choice([None] * 8 + ["before", "after"])
        action = rng.choice(
            ["tick"] * 8 + ["start", "start", "pause", "finish", "undo_reset"]
            + ["user", "set_label", "choose_label", "switch", "switch", "switch"]
        )
        if action == "user":
            user.drawing = rng.random() < 0.8
        elif action == "switch":
            switches[rng.randrange(2)] ^= True
            set_timing(session, *switches, rng.choice([1, 5, 120]))
            assert switches[0] or not is_running(session)
            assert switches[1] or not session.auto.running
        else:
            arguments = rng.choice(LABELS) if action.endswith("_label") else ()
            try:
                getattr(session, action)(*arguments)
            except sqlite3.OperationalError:
                pass
        assert not (is_running(session) and session.auto.running)
    store.problem = None
    # This replaces what could not be saved of it before.
    session.finish()
    session.close()
    assert session.auto.save_error is None
    segments = sorted(
        (start, end, source)
        for source, parts in saved.values()
        for start, end, *_ in parts
    )
    found = Counter()
    for start, end, source in segments:
        found[source] += end - start
    assert min(found[Source.MANUAL], found[Source.AUTO]) > MINUTE
    for (_, end, _), (start, _, _) in zip(segments, segments[1:]):
        assert end <= start


@pytest.mark.parametrize("seed", range(30))
def test_random_use_matches_a_simple_model(store, path, clock, user, seed):
    def fail():
        raise OSError("secret.exe")

    rng = random.Random(seed)
    session = create(store, clock, user)
    expected = Counter()
    # The time of each session.
    sessions = []
    # The label and time of the last tick, if drawing counted from then on.
    counting = None
    ticked_at = drawn_at = 0
    manual, automatic, break_minutes = True, True, 5
    for _ in range(600):
        store.problem = rng.choice([None] * 8 + ["before", "after"])
        action = rng.choice(
            ["tick"] * 14
            + ["start", "start", "pause", "pause", "finish", "reset", "undo_reset"]
            + ["set_label", "choose_label", "wait", "user", "user", "clock"]
            + ["timing", "timing"]
        )
        if action == "timing":
            manual, automatic = rng.random() < 0.7, rng.random() < 0.7
            break_minutes = rng.choice([1, 5, 15])
            session.set_timing(manual, automatic, break_minutes)
            if not automatic:
                counting = None
        elif action == "wait":
            clock.run(rng.choice([1, 300, 700, 9000, 30 * SECOND, 10 * MINUTE]))
        elif action == "user":
            user.drawing = rng.random() < 0.7
        elif action == "clock":
            # Sleep, or a change of the system time.
            clock.wall += rng.choice([-HOUR, -3000, 3000, MINUTE, 6 * MINUTE, HOUR])
        elif action == "tick":
            clock.run(rng.choice([900, 1000, 1000, 1000, 1100]))
            # What happens if this checks whether there is drawing.
            change = rng.choice([None] * 12 + ["fail", "start", "off"])
            user.meanwhile = {
                None: lambda: None,
                "fail": fail,
                "start": session.start,
                "off": lambda: session.set_timing(manual, False, break_minutes),
            }[change]
            checked = automatic and not is_running(session)
            started = checked and manual and change == "start"
            if checked and change == "off":
                automatic = False
            if started or not automatic:
                counting = None
            if started:
                # Manual timing ends the session.
                sessions.append(0)
            if counting and abs(clock.wall - ticked_at) <= 10 * SECOND:
                label, since = counting
                expected[label] += clock.awake - since
                sessions[-1] += clock.awake - since
            ticked_at = clock.wall
            drawing = checked and automatic and not started and user.drawing
            drawing = drawing and change != "fail"
            if drawing:
                if abs(clock.wall - drawn_at) > break_minutes * MINUTE:
                    sessions.append(0)
                drawn_at = clock.wall
            counting = (session.timer.label, clock.awake) if drawing else None
            session.tick()
            assert session.auto.elapsed_ms() == (sessions or [0])[-1]
        else:
            arguments = rng.choice(LABELS) if action.endswith("_label") else ()
            if action == "start" and manual:
                counting = None
                sessions.append(0)
            try:
                getattr(session, action)(*arguments)
            except sqlite3.OperationalError:
                pass
        saved = labels(path)
        assert saved <= expected
        if action == "tick" and not store.problem:
            assert (expected - saved).total() <= SAVE_EVERY * 10 * SECOND
    store.problem = None
    session.close()
    assert session.auto.save_error is None
    assert labels(path) == expected
    assert expected
    assert sorted(times(path)) == sorted(filter(None, sessions))


CRASH = """
import faulthandler, os, sys
from pathlib import Path
faulthandler.dump_traceback_later(30, exit=True)
sys.path.insert(0, sys.argv[1])
from sessions import FlakyStore, play_auto

store = FlakyStore(Path(sys.argv[2]))
left = int(sys.argv[4])

def trace(statement):
    global left
    left -= 1
    if left == 0:
        os.kill(os.getpid(), 9)

store._db.set_trace_callback(trace)
for _ in play_auto(store, int(sys.argv[3]), int(sys.argv[5])):
    print(".", end="", flush=True)
os.kill(os.getpid(), 9)
"""


@pytest.mark.parametrize("seed", range(10))
def test_a_crash_keeps_what_was_saved_before_or_after_the_last_tick(tmp_path, seed):
    steps = 150
    path = tmp_path / "complete" / "records.db"
    store = FlakyStore(path)
    states = [disk(path)]
    statements = []
    store._db.set_trace_callback(statements.append)
    for _ in play_auto(store, seed, steps):
        states.append(disk(path))
    store.close()
    assert len({str(state) for state in states}) > 5

    path = tmp_path / "crashed" / "records.db"
    statement = random.Random(seed).randrange(len(statements)) + 1
    arguments = [Path(__file__).parent, path, seed, statement, steps]
    result = subprocess.run(
        [sys.executable, "-c", CRASH, *map(str, arguments)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (result.returncode, result.stderr) == (9, "")
    done = len(result.stdout)
    assert done < steps
    RecordStore(path).close()
    assert disk(path) in states[done : done + 2]


def all_records(path):
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT * FROM records ORDER BY id").fetchall()
    finally:
        connection.close()


def saved_sessions(path):
    """Return every record without its ID, which changes when it is saved again."""
    return sorted(record[1:] for record in all_records(path))


def test_finishing_saves_the_time_and_starts_again_from_zero(path, clock, session):
    run(session, clock, 25)
    assert session.auto.finish()
    assert session.auto.elapsed_ms() == 0
    assert times(path) == [25 * SECOND]
    # Time counts from the first tick of drawing.
    run(session, clock, 3)
    assert session.auto.elapsed_ms() == 2 * SECOND
    session.close()
    assert times(path) == [25 * SECOND, 2 * SECOND]


def test_finishing_without_time_does_nothing(path, clock, user, session):
    assert not session.auto.finish()
    run(session, clock, 4)
    assert session.auto.finish()
    user.drawing = False
    run(session, clock, 2)
    assert not session.auto.finish()
    session.close()
    assert times(path) == [4 * SECOND]


def test_finished_time_that_cannot_be_saved_is_kept_and_tried_again(
    store, path, clock, user, session
):
    run(session, clock, 5)
    store.problem = "before"
    assert session.auto.finish()
    assert session.auto.elapsed_ms() == 0
    assert session.auto.save_error
    user.drawing = False
    store.problem = None
    run(session, clock, 1)
    assert not session.auto.save_error
    assert times(path) == [5 * SECOND]


def test_finishing_continues_if_too_many_sessions_wait_to_be_saved(
    store, clock, session
):
    leave_unsaved(session, clock, store, MAX_UNSAVED)
    elapsed = session.auto.elapsed_ms()
    assert elapsed > 0
    assert not session.auto.finish()
    assert session.auto.elapsed_ms() == elapsed
    store.problem = None
    assert session.auto.finish()
    assert session.auto.elapsed_ms() == 0


def test_resetting_removes_only_this_session(store, path, clock, user, session):
    store.add_session(Source.MANUAL, [(START - HOUR, START - HOUR + 5000, "A", "x")])
    run(session, clock, 30)
    draw_again(session, clock)
    before = all_records(path)
    assert len(before) == 2
    run(session, clock, 25)
    assert len(all_records(path)) == 3
    assert session.auto.reset()
    assert session.auto.elapsed_ms() == 0
    # At once, so that it is also gone after a crash.
    assert all_records(path) == before
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    session.close()
    assert all_records(path) == before


def test_resetting_also_removes_time_that_could_not_be_saved(
    monkeypatch, store, path, clock, user, session
):
    add_session = store.add_session
    monkeypatch.setattr(store, "add_session", Mock(side_effect=OSError("full")))
    run(session, clock, 12)
    assert session.auto.save_error
    assert session.auto.reset()
    assert session.auto.save_error is None
    monkeypatch.setattr(store, "add_session", add_session)
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    session.close()
    assert disk(path) == ([], [])


def test_resetting_keeps_other_sessions_that_wait_to_be_saved(
    path, clock, user, session, broken
):
    run(session, clock, 12)
    broken.ids.add(broken.tried[-1])
    draw_again(session, clock)
    run(session, clock, 4)
    assert session.auto.reset()
    assert session.auto.save_error
    broken.ids.clear()
    user.drawing = False
    run(session, clock, 1)
    assert session.auto.save_error is None
    session.close()
    assert times(path) == [12 * SECOND]


def test_resetting_without_time_does_nothing(monkeypatch, store, path, clock, user):
    session = create(store, clock, user)
    monkeypatch.setattr(store, "delete_session", Mock())
    assert not session.auto.reset()
    run(session, clock, 1)
    assert not session.auto.reset()
    store.delete_session.assert_not_called()
    assert not session.auto.can_undo_reset()


@pytest.mark.parametrize("problem", ["before", "after"])
def test_a_failed_reset_keeps_the_time_and_saves_it_again(
    store, path, clock, user, session, problem
):
    run(session, clock, 30)
    user.drawing = False
    run(session, clock, 1)
    session.auto.save()
    before = saved_sessions(path)
    store.problem = problem
    with pytest.raises(sqlite3.OperationalError):
        session.auto.reset()
    store.problem = None
    assert session.auto.elapsed_ms() == 31 * SECOND
    assert not session.auto.can_undo_reset()
    assert session.totals().count == 1
    # Even if it was removed, the next tick saves it again.
    run(session, clock, 1)
    assert saved_sessions(path) == before
    # Then it can still be reset.
    assert session.auto.reset()
    assert disk(path) == ([], [])


def test_undo_brings_back_the_same_session(path, clock, user, session):
    run(session, clock, 30)
    session.auto.save()
    before = saved_sessions(path)
    assert session.auto.reset()
    user.drawing = False
    run(session, clock, 2)
    assert session.auto.can_undo_reset()
    assert session.auto.undo_reset()
    assert session.auto.elapsed_ms() == 30 * SECOND
    # At once, so that a crash cannot lose it.
    assert saved_sessions(path) == before
    assert not session.auto.can_undo_reset()
    assert not session.auto.undo_reset()
    # Drawing again soon continues it.
    user.drawing = True
    run(session, clock, 5)
    session.close()
    assert times(path) == [34 * SECOND]


def test_undo_is_only_possible_for_a_while_without_sleep(clock, user, session):
    run(session, clock, 10)
    user.drawing = False
    assert session.auto.reset()
    clock.wall += HOUR
    session.tick()
    clock.run(UNDO_MS - 1)
    session.tick()
    assert session.auto.can_undo_reset()
    clock.run(1)
    assert not session.auto.can_undo_reset()
    assert not session.auto.undo_reset()
    assert session.auto.elapsed_ms() == 0


def test_drawing_again_ends_undo(path, clock, user, session):
    run(session, clock, 10)
    assert session.auto.reset()
    session.tick()
    assert not session.auto.can_undo_reset()
    assert not session.auto.undo_reset()
    run(session, clock, 3)
    session.close()
    assert times(path) == [3 * SECOND]


def test_undo_saves_the_session_before_others_that_wait(
    path, clock, user, session, broken
):
    run(session, clock, 12)
    broken.ids.add(broken.tried[-1])
    draw_again(session, clock)
    run(session, clock, 4)
    user.drawing = False
    run(session, clock, 1)
    saved = times(path)
    assert len(saved) == 2
    assert session.auto.reset()
    assert times(path) == saved[:1]
    assert session.auto.undo_reset()
    # With the last second, which could not be saved before.
    assert times(path) == [saved[0], 5 * SECOND]
    assert session.auto.save_error


def test_undone_time_that_cannot_be_saved_is_tried_again(
    store, path, clock, user, session
):
    run(session, clock, 6)
    assert session.auto.reset()
    store.problem = "before"
    assert session.auto.undo_reset()
    assert session.auto.save_error
    assert session.auto.elapsed_ms() == 6 * SECOND
    store.problem = None
    user.drawing = False
    run(session, clock, 1)
    assert session.auto.save_error is None
    assert times(path) == [6 * SECOND]


def test_totals_leave_out_a_reset_session_until_undo(clock, user, session):
    run(session, clock, 30)
    draw_again(session, clock)
    run(session, clock, 20)
    user.drawing = False
    before = session.totals()
    assert before.count == 2
    assert session.auto.reset()
    assert session.totals() == (before.today - 20 * SECOND, before.week - 20 * SECOND, 1)
    assert session.auto.undo_reset()
    assert session.totals() == before


def test_starting_manually_saves_automatic_time_and_starts_it_from_zero(
    path, clock, user, session
):
    session.set_label("A", "x")
    run(session, clock, 20)
    session.start()
    assert session.auto.elapsed_ms() == 0
    # At once, and the selection stays for the manual time.
    assert times(path) == [20 * SECOND]
    assert session.timer.label == ("A", "x")
    run(session, clock, 10)
    session.pause()
    # Drawing again soon is a new session.
    run(session, clock, 5)
    assert session.totals().count == 2
    assert session.finish()
    session.close()
    assert times(path) == [20 * SECOND, 4 * SECOND]
    assert times(path, "manual") == [10 * SECOND]


def test_continuing_manual_timing_also_starts_automatic_time_from_zero(
    path, clock, user, session
):
    session.start()
    run(session, clock, 10)
    session.pause()
    run(session, clock, 7)
    assert session.auto.elapsed_ms() == 6 * SECOND
    session.start()
    assert session.auto.elapsed_ms() == 0
    assert times(path) == [6 * SECOND]
    run(session, clock, 3)
    session.close()
    assert times(path) == [6 * SECOND]


def test_starting_manually_ends_undo_of_automatic_time(path, clock, user, session):
    run(session, clock, 10)
    user.drawing = False
    assert session.auto.reset()
    session.start()
    assert not session.auto.can_undo_reset()
    assert not session.auto.undo_reset()
    session.close()
    assert times(path) == []


def test_automatic_time_that_cannot_be_saved_also_starts_from_zero(
    store, path, clock, user, session
):
    run(session, clock, 5)
    store.problem = "before"
    session.start()
    assert session.auto.elapsed_ms() == 0
    assert session.auto.save_error
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    assert times(path) == [5 * SECOND]


def test_manual_timing_does_not_overlap_automatic_time_that_has_to_stay(
    store, path, clock, user, session
):
    leave_unsaved(session, clock, store, MAX_UNSAVED)
    elapsed = session.auto.elapsed_ms()
    # What came since the last tick does not count either.
    clock.run(400)
    session.start()
    run(session, clock, 10)
    assert session.auto.elapsed_ms() == elapsed
    store.problem = None
    session.close()
    assert times(path, "manual") == []
    assert sum(times(path)) == sum(range(1, MAX_UNSAVED)) * SECOND + elapsed


def remind(session, minutes=5, enabled=True):
    session.set_reminder(enabled, minutes)
    # The time counts from the next tick.
    session.tick()


def test_reminder_is_off_at_first(session, clock, user):
    user.drawing = False
    run(session, clock, 3600)
    assert not session.reminder.enabled and not session.reminder.due
    # Other settings do not turn it on.
    set_timing(session, automatic=False)
    set_timing(session)
    run(session, clock, 3600)
    assert not session.reminder.enabled and not session.reminder.due


def test_reminder_is_due_after_the_minutes_without_drawing(session, clock, user):
    remind(session)
    run(session, clock, 600)
    assert not session.reminder.due
    user.drawing = False
    run(session, clock, 299)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due
    # Drawing withdraws it.
    user.drawing = True
    run(session, clock, 1)
    assert not session.reminder.due
    user.drawing = False
    run(session, clock, 299)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due


def test_reminder_comes_again_after_it_was_dismissed(session, clock, user):
    remind(session, 1)
    user.drawing = False
    run(session, clock, 60)
    assert session.reminder.due
    session.reminder.dismiss()
    assert not session.reminder.due
    run(session, clock, 59)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due


@pytest.mark.parametrize("drawing", [False, True])
def test_reminder_does_not_check_more_often(session, clock, user, drawing):
    user.drawing = drawing
    remind(session)
    before = user.checks
    run(session, clock, 400)
    assert user.checks == before + 400
    assert session.reminder.due != drawing


def test_manual_timing_is_drawing_for_the_reminder(session, clock, user):
    remind(session)
    user.drawing = False
    run(session, clock, 200)
    session.start()
    before = user.checks
    run(session, clock, 400)
    # It is not checked meanwhile.
    assert user.checks == before
    assert not session.reminder.due
    session.pause()
    run(session, clock, 299)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due
    session.start()
    run(session, clock, 1)
    assert not session.reminder.due


def test_failed_checks_are_no_drawing_for_the_reminder(session, clock, user):
    def fail():
        raise OSError("cannot find out")

    remind(session)
    user.meanwhile = fail
    run(session, clock, 299)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due


def test_reminder_needs_automatic_timing(session, clock, user):
    remind(session)
    user.drawing = False
    run(session, clock, 300)
    assert session.reminder.due
    set_timing(session, automatic=False)
    assert not session.reminder.due
    before = user.checks
    run(session, clock, 3600)
    # Nothing is checked for it.
    assert user.checks == before
    assert not session.reminder.due
    # Not even if it is turned on again, or with manual timing.
    session.set_reminder(True, 1)
    session.start()
    run(session, clock, 30)
    session.pause()
    run(session, clock, 3600)
    assert user.checks == before
    assert not session.reminder.due
    # The time before does not count.
    set_timing(session)
    run(session, clock, 60)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due


def test_turning_manual_timing_off_does_not_change_the_reminder(session, clock, user):
    remind(session)
    user.drawing = False
    run(session, clock, 200)
    set_timing(session, manual=False)
    run(session, clock, 99)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due
    set_timing(session, manual=False, break_minutes=7)
    assert session.reminder.due


def test_reminder_keeps_counting_when_it_is_set_again(session, clock, user):
    remind(session)
    user.drawing = False
    run(session, clock, 120)
    # For example because another setting changed.
    session.set_reminder(True, 5)
    set_timing(session, break_minutes=9)
    run(session, clock, 179)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due
    # Fewer minutes are used from the next tick.
    session.reminder.dismiss()
    run(session, clock, 150)
    session.set_reminder(True, 2)
    assert not session.reminder.due
    run(session, clock, 1)
    assert session.reminder.due
    session.set_reminder(False, 2)
    assert not session.reminder.due
    run(session, clock, 3600)
    assert not session.reminder.due


def test_reminder_does_not_change_what_is_recorded(store, clock, user, path):
    def play(reminding):
        user.drawing = True
        session = create(store, clock, user)
        if reminding:
            session.set_reminder(True, 1)
        for second in range(900):
            user.drawing = second % 300 < 120
            clock.run(SECOND)
            session.tick()
        return total(session.auto._segments), session.reminder.due

    assert play(False) == (360 * SECOND, False)
    assert play(True) == (360 * SECOND, True)


# Changing the category and step of records.


def test_changing_a_record_of_the_session_that_is_going_on_finishes_it_first(
    path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    # Not all of its time is saved yet.
    assert 15 * SECOND < record.duration_ms < 25 * SECOND
    session.set_label("A", "x")
    session.change_record(record, "B", "y")
    assert select(path, "category, step, duration_ms") == [("B", "y", 25 * SECOND)]
    # Like when the user finishes it.
    assert session.auto.elapsed_ms() == 0
    assert session.timer.label == ("", "")
    assert session.auto.save_error is None

    # More drawing is a new session from the next tick, and the change stays.
    run(session, clock, 3 * SAVE_EVERY + 1)
    session.close()
    assert times(path) == [25 * SECOND, 3 * SAVE_EVERY * SECOND]
    assert labels(path) == {
        ("B", "y"): 25 * SECOND,
        ("", ""): 3 * SAVE_EVERY * SECOND,
    }


def test_changing_one_of_several_records_of_the_session_that_is_going_on(
    path, clock, session
):
    # Each is used from the next tick.
    for label in (("A", "x"), ("A", "y"), ("B", "x")):
        session.set_label(*label)
        run(session, clock, 12)
    records = {(r.category, r.step): r for r in session.load_records(5)}
    assert set(records) == {("", ""), ("A", "x"), ("A", "y"), ("B", "x")}
    # It becomes one with another, and with the time that was not saved yet.
    session.change_record(records["B", "x"], "A", "x")
    assert labels(path) == {
        ("", ""): SECOND,
        ("A", "x"): 23 * SECOND,
        ("A", "y"): 12 * SECOND,
    }
    assert times(path) == [36 * SECOND]
    assert session.auto.elapsed_ms() == 0


def test_changing_a_record_does_not_change_the_totals(clock, session):
    run(session, clock, 25)
    before = session.totals()
    assert before == (25 * SECOND, 25 * SECOND, 1)
    session.change_record(session.load_records(5)[0], "B", "")
    assert session.totals() == before
    # Also when the file is read again.
    session._times.read_again()
    assert session.totals() == before
    # Only more drawing is another session, from the next tick.
    run(session, clock, 1)
    assert session.totals() == before
    run(session, clock, 5)
    assert session.totals() == (30 * SECOND, 30 * SECOND, 2)


def test_changing_a_record_of_an_earlier_session_does_not_finish_this_one(
    path, clock, session
):
    run(session, clock, 15)
    draw_again(session, clock)
    run(session, clock, 15)
    earlier = session.load_records(5)[-1]
    assert earlier.duration_ms == 15 * SECOND
    session.set_label("A", "x")
    session.change_record(earlier, "B", "")
    assert session.auto.elapsed_ms() == 15 * SECOND
    assert session.timer.label == ("A", "x")
    # This session goes on, and is still saved as one.
    run(session, clock, 15)
    session.close()
    assert times(path) == [15 * SECOND, 30 * SECOND]
    assert labels(path)["B", ""] == 15 * SECOND


def test_changing_a_manual_record_does_not_finish_automatic_timing(
    path, clock, session
):
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    run(session, clock, 15)
    elapsed = session.auto.elapsed_ms()
    assert elapsed > 0
    manual = session.load_records(5)[-1]
    assert manual.source == Source.MANUAL
    session.set_label("A", "x")
    session.change_record(manual, "B", "")
    assert session.auto.elapsed_ms() == elapsed
    assert session.timer.label == ("A", "x")
    assert select(path, "category, duration_ms", "manual") == [("B", MINUTE)]


def test_record_is_not_changed_while_its_session_cannot_be_saved(
    store, path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    before = all_records(path)
    session.set_label("A", "x")
    store.problem = "before"
    for _ in range(2):
        # Saving it later would bring back what it was.
        with pytest.raises(UnsavedSessionError):
            session.change_record(record, "B", "")
        assert all_records(path) == before
        assert str(session.auto.save_error) == "disk problem"
        # It was still finished, like when the user does that and saving fails.
        assert session.auto.elapsed_ms() == 0
        assert session.timer.label == ("", "")

    # Once it is saved, it can be changed.
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    earlier = session.load_records(5)[-1]
    assert earlier.duration_ms == 25 * SECOND
    session.change_record(earlier, "B", "")
    run(session, clock, 1)
    session.close()
    assert labels(path) == {("B", ""): 25 * SECOND, ("", ""): SECOND}


def test_record_is_not_changed_if_its_session_cannot_be_finished(
    monkeypatch, path, clock, user, session
):
    run(session, clock, 25)
    # All of it is saved, but it would go on if there is drawing again soon.
    # Time counts until the tick without drawing.
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    (record,) = session.load_records(5)
    assert record.duration_ms == 26 * SECOND
    before = all_records(path)
    session.set_label("A", "x")
    # Like when too many sessions wait to be saved. It goes on, and more time
    # would be saved with what it was.
    monkeypatch.setattr(session.auto, "finish", lambda: False)
    with pytest.raises(UnsavedSessionError):
        session.change_record(record, "B", "")
    assert all_records(path) == before
    assert session.auto.elapsed_ms() == 26 * SECOND
    assert session.timer.label == ("A", "x")


def test_record_that_a_reset_removed_is_not_changed_until_it_is_back(
    path, clock, user, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    assert session.auto.reset()
    user.drawing = False
    run(session, clock, 1)
    with pytest.raises(RecordChangedError):
        session.change_record(record, "B", "")
    assert all_records(path) == []
    # Undo is still possible, and then it is the record that was read.
    assert session.auto.undo_reset()
    session.change_record(record, "B", "")
    session.close()
    assert labels(path) == {("B", ""): 25 * SECOND}


def test_errors_of_changing_a_record_are_passed_on(path, clock, session):
    run(session, clock, 25)
    draw_again(session, clock)
    run(session, clock, 5)
    earlier = session.load_records(5)[-1]
    before = all_records(path)
    other = sqlite3.connect(path)
    other.execute("BEGIN IMMEDIATE")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        session.change_record(earlier, "B", "")
    other.rollback()
    other.close()
    assert all_records(path) == before
    with pytest.raises(UnicodeEncodeError):
        session.change_record(earlier, "\ud800", "")
    assert all_records(path) == before
    session.change_record(earlier, "B", "")
    assert labels(path)["B", ""] == 25 * SECOND


# Deleting records.


def test_deleting_a_record_of_the_session_that_is_going_on_finishes_it_first(
    path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    # Not all of its time is saved yet.
    assert 15 * SECOND < record.duration_ms < 25 * SECOND
    assert session.totals() == (25 * SECOND, 25 * SECOND, 1)
    session.set_label("A", "x")
    session.delete_record(record)
    assert all_records(path) == []
    assert session.totals() == (0, 0, 0)
    # Like when the user finishes it, so none of its time is saved again.
    assert session.auto.elapsed_ms() == 0
    assert session.timer.label == ("", "")
    assert session.auto.save_error is None

    # More drawing is a new session from the next tick.
    run(session, clock, 3 * SAVE_EVERY + 1)
    assert session.totals() == (3 * SAVE_EVERY * SECOND, 3 * SAVE_EVERY * SECOND, 1)
    session.close()
    assert times(path) == [3 * SAVE_EVERY * SECOND]


def test_deleting_one_of_several_records_of_the_session_that_is_going_on(
    path, clock, session
):
    # Each is used from the next tick.
    for label in (("A", "x"), ("A", "y"), ("B", "x")):
        session.set_label(*label)
        run(session, clock, 12)
    records = {(r.category, r.step): r for r in session.load_records(5)}
    assert set(records) == {("", ""), ("A", "x"), ("A", "y"), ("B", "x")}
    # The others keep all of their time, also what was not saved yet.
    session.delete_record(records["A", "x"])
    assert labels(path) == {
        ("", ""): SECOND,
        ("A", "y"): 12 * SECOND,
        ("B", "x"): 11 * SECOND,
    }
    assert times(path) == [24 * SECOND]
    assert session.auto.elapsed_ms() == 0
    assert session.totals() == (24 * SECOND, 24 * SECOND, 1)


def test_deleting_records_of_an_earlier_session_changes_the_totals(clock, session):
    session.set_label("A", "x")
    run(session, clock, 20)
    draw_again(session, clock)
    run(session, clock, 5)
    assert session.totals() == (25 * SECOND, 25 * SECOND, 2)
    # This one is not saved yet.
    first, second = session.load_records(5)
    assert [(r.category, r.duration_ms) for r in (first, second)] == [
        ("A", 19 * SECOND),
        ("", SECOND),
    ]
    session.delete_record(first)
    assert session.totals() == (6 * SECOND, 6 * SECOND, 2)
    session.delete_record(second)
    assert session.totals() == (5 * SECOND, 5 * SECOND, 1)
    # Also when the file is read again, and while this one goes on.
    session._times.read_again()
    assert session.totals() == (5 * SECOND, 5 * SECOND, 1)
    run(session, clock, 5)
    assert session.totals() == (10 * SECOND, 10 * SECOND, 1)


def test_deleting_a_record_of_an_earlier_session_does_not_finish_this_one(
    path, clock, session
):
    run(session, clock, 15)
    draw_again(session, clock)
    run(session, clock, 15)
    earlier = session.load_records(5)[-1]
    assert earlier.duration_ms == 15 * SECOND
    session.set_label("A", "x")
    session.delete_record(earlier)
    assert session.auto.elapsed_ms() == 15 * SECOND
    assert session.timer.label == ("A", "x")
    # This session goes on, and is still saved as one.
    run(session, clock, 15)
    session.close()
    assert times(path) == [30 * SECOND]


def test_deleting_a_manual_record_does_not_finish_automatic_timing(
    path, clock, session
):
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    run(session, clock, 15)
    elapsed = session.auto.elapsed_ms()
    assert elapsed > 0
    manual = session.load_records(5)[-1]
    assert manual.source == Source.MANUAL
    assert session.totals() == (MINUTE + elapsed, MINUTE + elapsed, 2)
    session.set_label("A", "x")
    session.delete_record(manual)
    assert session.auto.elapsed_ms() == elapsed
    assert session.timer.label == ("A", "x")
    assert select(path, "*", "manual") == []
    assert session.totals() == (elapsed, elapsed, 1)


def test_record_is_not_deleted_while_its_session_cannot_be_saved(
    store, path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    before, totals = all_records(path), session.totals()
    session.set_label("A", "x")
    store.problem = "before"
    for _ in range(2):
        # Saving it later would bring it back.
        with pytest.raises(UnsavedSessionError):
            session.delete_record(record)
        assert all_records(path) == before
        assert str(session.auto.save_error) == "disk problem"
        # It was still finished, like when the user does that and saving fails.
        assert session.auto.elapsed_ms() == 0
        assert session.timer.label == ("", "")
        assert session.totals() == totals
        # It can still be saved, but it is not going on any more, so the
        # question about deleting it does not say that it would end.
        assert session.auto.will_save(record.session_id)
        assert not session.auto.is_going_on(record.session_id)

    # Once it is saved, it can be deleted.
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    earlier = session.load_records(5)[-1]
    assert earlier.duration_ms == 25 * SECOND
    session.delete_record(earlier)
    run(session, clock, 1)
    session.close()
    assert labels(path) == {("", ""): SECOND}


def test_record_is_not_deleted_if_its_session_cannot_be_finished(
    monkeypatch, path, clock, user, session
):
    run(session, clock, 25)
    # All of it is saved, but it would go on if there is drawing again soon.
    # Time counts until the tick without drawing.
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    (record,) = session.load_records(5)
    assert record.duration_ms == 26 * SECOND
    before = all_records(path)
    session.set_label("A", "x")
    # Like when too many sessions wait to be saved. It goes on, and saving it
    # again would bring the record back.
    monkeypatch.setattr(session.auto, "finish", lambda: False)
    with pytest.raises(UnsavedSessionError):
        session.delete_record(record)
    assert all_records(path) == before
    assert session.auto.elapsed_ms() == 26 * SECOND
    assert session.timer.label == ("A", "x")


def test_record_that_a_reset_removed_is_not_deleted_until_it_is_back(
    path, clock, user, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    assert session.auto.reset()
    user.drawing = False
    run(session, clock, 1)
    with pytest.raises(RecordChangedError):
        session.delete_record(record)
    assert all_records(path) == []
    # Undo is still possible, and then it is the record that was read.
    assert session.auto.undo_reset()
    assert session.totals() == (25 * SECOND, 25 * SECOND, 1)
    session.delete_record(record)
    assert session.totals() == (0, 0, 0)
    assert not session.auto.can_undo_reset()
    session.close()
    assert all_records(path) == []


def test_errors_of_deleting_a_record_are_passed_on(path, clock, session):
    run(session, clock, 25)
    draw_again(session, clock)
    run(session, clock, 5)
    earlier = session.load_records(5)[-1]
    before, totals = all_records(path), session.totals()
    other = sqlite3.connect(path)
    other.execute("BEGIN IMMEDIATE")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        session.delete_record(earlier)
    other.rollback()
    other.close()
    assert all_records(path) == before
    assert session.totals() == totals
    session.delete_record(earlier)
    assert all_records(path) == []
    assert session.totals() == (5 * SECOND, 5 * SECOND, 1)


# Changing the time of records, and adding new ones.


def test_record_of_the_session_that_is_going_on_gets_another_time_once_finished(
    path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    # Not all of its time is saved yet.
    assert 15 * SECOND < record.duration_ms < 25 * SECOND
    session.set_label("A", "x")
    start = record.started_at + 30 * MINUTE
    session.edit_record(record, "", "", start, MINUTE)
    assert select(path, "category, started_at, ended_at, duration_ms") == [
        ("", start, start + MINUTE, MINUTE)
    ]
    # Like when the user finishes it.
    assert session.auto.elapsed_ms() == 0
    assert session.timer.label == ("", "")
    assert session.auto.save_error is None

    # More drawing is a new session from the next tick, and the change stays.
    run(session, clock, 3 * SAVE_EVERY + 1)
    session.close()
    assert select(path, "started_at, duration_ms")[-1] == (start, MINUTE)
    assert sorted(times(path)) == [3 * SAVE_EVERY * SECOND, MINUTE]


def test_texts_alone_are_changed_with_the_time_that_was_not_saved_yet(
    path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    assert record.duration_ms < 25 * SECOND
    # Without other times, these do not change.
    session.edit_record(record, "B", "y", None, None)
    assert select(path, "category, step, duration_ms") == [("B", "y", 25 * SECOND)]
    assert session.auto.elapsed_ms() == 0


@pytest.mark.parametrize("kept", ["start", "duration", "both"])
def test_time_that_is_kept_is_all_of_the_time_once_finished(path, clock, session, kept):
    """The editor gives None for what the user did not change, and the user
    can go on drawing while it is open."""
    run(session, clock, 25)
    (record,) = session.load_records(5)
    assert record.duration_ms < 25 * SECOND
    run(session, clock, 60)
    start = record.started_at - MINUTE if kept == "duration" else None
    duration = MINUTE if kept == "start" else None
    session.edit_record(record, "B", "", start, duration)
    saved = (
        record.started_at if start is None else start,
        85 * SECOND if duration is None else duration,
    )
    assert select(path, "category, started_at, duration_ms") == [("B", *saved)]
    assert session.auto.elapsed_ms() == 0


def test_record_gets_no_other_time_while_its_session_cannot_be_saved(
    store, path, clock, session
):
    run(session, clock, 25)
    (record,) = session.load_records(5)
    before, totals = all_records(path), session.totals()
    store.problem = "before"
    for _ in range(2):
        # Saving it later would bring back what it was.
        with pytest.raises(UnsavedSessionError):
            session.edit_record(record, "", "", record.started_at, MINUTE)
        assert all_records(path) == before
        assert session.totals() == totals
        # It was still finished, like when the user does that and saving fails.
        assert session.auto.elapsed_ms() == 0

    # Once it is saved, it can get another time.
    store.problem = None
    run(session, clock, 1)
    assert session.auto.save_error is None
    earlier = session.load_records(5)[-1]
    assert earlier.duration_ms == 25 * SECOND
    session.edit_record(earlier, "", "", earlier.started_at, MINUTE)
    assert select(path, "duration_ms")[0] == (MINUTE,)


def test_record_gets_no_other_time_if_its_session_cannot_be_finished(
    monkeypatch, path, clock, user, session
):
    run(session, clock, 25)
    user.drawing = False
    run(session, clock, SAVE_EVERY)
    (record,) = session.load_records(5)
    before = all_records(path)
    # Like when too many sessions wait to be saved. It goes on, and saving it
    # again would bring back what it was.
    monkeypatch.setattr(session.auto, "finish", lambda: False)
    with pytest.raises(UnsavedSessionError):
        session.edit_record(record, "", "", record.started_at, MINUTE)
    assert all_records(path) == before
    assert session.auto.elapsed_ms() == 26 * SECOND


def test_adding_a_record_does_not_finish_automatic_timing(store, path, clock, user):
    clock.wall = round(datetime(2026, 12, 9, 12).timestamp() * 1000)
    session = create(store, clock, user)
    session.tick()
    session.set_label("A", "x")
    run(session, clock, 15)
    elapsed = session.auto.elapsed_ms()
    assert elapsed > 0
    totals = session.totals()
    start = round(datetime(2026, 12, 9, 8).timestamp() * 1000)
    record = session.add_record("B", "", start, MINUTE)
    assert session.auto.elapsed_ms() == elapsed
    assert session.timer.label == ("A", "x")
    assert select(path, "session_id, category, duration_ms", "manual") == [
        (record.session_id, "B", MINUTE)
    ]
    assert session.totals() == (totals.today + MINUTE, totals.week + MINUTE, 2)


def test_only_the_session_with_time_that_finish_ends_is_going_on(
    clock, user, session
):
    auto = session.auto
    run(session, clock, 25)
    (first,) = session.load_records(5)
    assert auto.is_going_on(first.session_id)
    # Also while there is no drawing, until a long break.
    user.drawing = False
    run(session, clock, 3)
    assert auto.is_going_on(first.session_id)
    user.drawing = True
    draw_again(session, clock)
    run(session, clock, 25)
    latest, earlier = session.load_records(5)
    assert earlier.session_id == first.session_id
    assert auto.is_going_on(latest.session_id)
    assert not auto.is_going_on(earlier.session_id)
    assert not auto.is_going_on("other")
    # Not once it is finished, and not the next one before it has time.
    assert auto.finish()
    assert not auto.is_going_on(latest.session_id)
    assert not any(auto.is_going_on(r.session_id) for r in session.load_records(5))
    # Nor after a reset.
    run(session, clock, 25)
    (newest, *_) = session.load_records(5)
    assert auto.is_going_on(newest.session_id)
    assert auto.reset()
    assert not auto.is_going_on(newest.session_id)


# Changing or deleting several records at once.


def test_records_of_the_session_that_is_going_on_are_changed_together_once_finished(
    path, clock, session
):
    run(session, clock, 25)
    draw_again(session, clock)
    run(session, clock, 25)
    # The later one goes on, and not all of its time is saved yet.
    latest, earlier = session.load_records(5)
    assert latest.duration_ms < 25 * SECOND
    session.set_label("A", "x")
    session.change_records([latest, earlier], "B", "y")
    assert select(path, "category, step, duration_ms") == [
        ("B", "y", 25 * SECOND),
        ("B", "y", 25 * SECOND),
    ]
    # Like when the user finishes it.
    assert session.auto.elapsed_ms() == 0
    assert session.timer.label == ("", "")


def test_no_record_is_changed_or_deleted_while_one_session_cannot_be_saved(
    store, path, clock, session
):
    run(session, clock, 25)
    draw_again(session, clock)
    run(session, clock, 25)
    latest, earlier = session.load_records(5)
    before, totals = all_records(path), session.totals()
    store.problem = "before"
    with pytest.raises(UnsavedSessionError):
        session.change_records([earlier, latest], "B", "y")
    with pytest.raises(UnsavedSessionError):
        session.delete_records([earlier, latest])
    assert all_records(path) == before
    assert session.totals() == totals


def test_deleting_records_together_changes_the_totals(clock, session):
    session.set_label("A", "x")
    run(session, clock, 20)
    draw_again(session, clock)
    run(session, clock, 5)
    assert session.totals() == (25 * SECOND, 25 * SECOND, 2)
    session.delete_records(session.load_records(5))
    assert session.totals() == (5 * SECOND, 5 * SECOND, 1)
    # Also when the file is read again.
    session._times.read_again()
    assert session.totals() == (5 * SECOND, 5 * SECOND, 1)


def test_records_deleted_together_do_not_come_back(path, clock, session):
    run(session, clock, 25)
    draw_again(session, clock)
    run(session, clock, 25)
    # The page lists the one that goes on first.
    latest, earlier = session.load_records(5)
    assert session.auto.is_going_on(latest.session_id)
    session.delete_records([latest, earlier])
    assert session.auto.elapsed_ms() == 0
    assert all_records(path) == []
    # More drawing is a new session, and the deleted time stays gone.
    run(session, clock, 3 * SAVE_EVERY + 1)
    session.close()
    assert times(path) == [3 * SAVE_EVERY * SECOND]


def test_deleting_records_of_two_sessions_leaves_out_the_time_of_both(clock, session):
    run(session, clock, 20)
    draw_again(session, clock)
    run(session, clock, 30)
    draw_again(session, clock)
    run(session, clock, 5)
    assert session.totals() == (55 * SECOND, 55 * SECOND, 3)
    # The one that goes on is not saved yet.
    earlier = session.load_records(5)
    assert len({record.session_id for record in earlier}) == 2
    session.delete_records(earlier)
    assert session.totals() == (5 * SECOND, 5 * SECOND, 1)
