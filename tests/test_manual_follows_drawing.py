"""Manual timing that stops and continues by itself, with the drawing."""

import random
import sqlite3
from collections import Counter
from types import SimpleNamespace

import pytest
from sessions import LABELS, Clock, FlakyStore, disk, is_running, total

from godraw.records import Source
from godraw.session import Session
from godraw.timer import State

SECOND = 1000
HOUR = 3600 * SECOND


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


@pytest.fixture
def session(store, clock, user):
    """Manual timing follows the drawing."""

    def is_drawing():
        user.checks += 1
        user.meanwhile()
        return user.drawing

    session = Session(store, clock, is_drawing)
    session.set_following(True)
    return session


def run(session, clock, seconds):
    for _ in range(seconds):
        clock.run(SECOND)
        session.tick()


def times(path):
    """Return the saved time of each source."""
    connection = sqlite3.connect(path)
    try:
        return Counter(
            dict(
                connection.execute(
                    "SELECT source, SUM(duration_ms) FROM records GROUP BY source"
                )
            )
        )
    finally:
        connection.close()


def sessions(path):
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT session_id FROM records").fetchall()
    finally:
        connection.close()


def stop(session, clock, user):
    """Time 5 seconds, and 1 more until it is found that drawing ended."""
    session.start()
    run(session, clock, 5)
    user.drawing = False
    run(session, clock, 5)
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == 6 * SECOND


def test_manual_timing_does_not_follow_drawing_by_default(store, clock, user):
    def is_drawing():
        user.checks += 1
        return user.drawing

    session = Session(store, clock, is_drawing)
    session.set_timing(True, False, 5)
    user.drawing = False
    session.start()
    run(session, clock, 60)
    assert is_running(session)
    assert not session.following
    assert session.timer.elapsed_ms() == 60 * SECOND
    session.pause()
    user.drawing = True
    run(session, clock, 60)
    assert session.timer.state == State.PAUSED
    assert user.checks == 0


def test_manual_timing_stops_without_drawing(path, clock, user, session):
    session.start()
    run(session, clock, 10)
    assert is_running(session)
    user.drawing = False
    run(session, clock, 30)
    assert session.timer.state == State.PAUSED
    # Until the check that found none, like automatic time.
    assert session.timer.elapsed_ms() == 11 * SECOND
    # It is saved at once.
    assert total(disk(path)[1]) == 11 * SECOND
    assert session.save_error is None


def test_manual_timing_continues_with_drawing(path, clock, user, session):
    stop(session, clock, user)
    user.drawing = True
    run(session, clock, 1)
    assert is_running(session)
    # From the check that found it.
    assert session.timer.elapsed_ms() == 6 * SECOND
    run(session, clock, 4)
    assert session.timer.elapsed_ms() == 10 * SECOND
    assert session.finish()
    session.close()
    assert times(path) == {Source.MANUAL: 10 * SECOND}


def test_it_starts_to_follow_while_the_time_is_running(clock, user, store):
    session = Session(store, clock, lambda: user.drawing)
    user.drawing = False
    session.start()
    run(session, clock, 5)
    session.set_following(True)
    assert is_running(session)
    run(session, clock, 1)
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == 6 * SECOND


def test_time_does_not_stop_before_there_is_any(clock, user, session):
    # Otherwise, there would be nothing left that could continue.
    user.drawing = False
    session.start()
    session.tick()
    assert is_running(session)
    run(session, clock, 1)
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == SECOND
    user.drawing = True
    run(session, clock, 1)
    assert is_running(session)


def test_long_time_without_drawing_does_not_end_the_manual_session(
    path, clock, user, session
):
    stop(session, clock, user)
    clock.run(3 * HOUR)
    run(session, clock, 5)
    assert session.timer.state == State.PAUSED
    user.drawing = True
    run(session, clock, 5)
    assert session.finish()
    session.close()
    assert len(set(sessions(path))) == 1
    assert times(path) == {Source.MANUAL: (6 + 4) * SECOND}


def test_pause_of_the_user_also_ends_with_drawing(path, clock, user, session):
    session.start()
    run(session, clock, 5)
    session.pause()
    user.drawing = False
    run(session, clock, 30)
    assert session.timer.state == State.PAUSED
    user.drawing = True
    run(session, clock, 5)
    assert is_running(session)
    assert session.timer.elapsed_ms() == (5 + 4) * SECOND
    # Never as automatic time.
    assert not session.auto.elapsed_ms()


def test_user_can_continue_time_that_stopped(clock, user, session):
    stop(session, clock, user)
    session.start()
    assert is_running(session)
    # But without drawing, it stops again with the next check.
    run(session, clock, 3)
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == 7 * SECOND


def test_time_left_from_before_continues_with_drawing(path, clock, user, session):
    stop(session, clock, user)
    session.close()
    store = FlakyStore(path)
    session = Session(store, clock, lambda: user.drawing)
    try:
        assert session.timer.state == State.PAUSED
        session.set_following(True)
        run(session, clock, 5)
        assert session.timer.state == State.PAUSED
        user.drawing = True
        run(session, clock, 5)
        assert is_running(session)
        assert session.timer.elapsed_ms() == (6 + 4) * SECOND
        assert not session.auto.elapsed_ms()
    finally:
        session.close()


def test_nothing_is_recorded_automatically_while_there_is_manual_time(
    path, clock, user, session
):
    stop(session, clock, user)
    assert not session.auto.running
    run(session, clock, 30)
    assert not session.auto.running
    user.drawing = True
    run(session, clock, 30)
    assert is_running(session)
    assert not session.auto.running
    assert session.finish()
    session.close()
    assert times(path) == {Source.MANUAL: (6 + 29) * SECOND}


def test_continuing_by_itself_saves_automatic_time_like_the_user_would(
    path, store, clock, user
):
    session = Session(store, clock, lambda: user.drawing)
    session.start()
    run(session, clock, 5)
    session.pause()
    run(session, clock, 10)
    assert session.auto.elapsed_ms() == 9 * SECOND
    session.set_following(True)
    run(session, clock, 5)
    assert is_running(session)
    # It starts from zero, and what there was is a record.
    assert not session.auto.elapsed_ms()
    assert times(path) == {Source.AUTO: 9 * SECOND}
    assert session.timer.elapsed_ms() == (5 + 4) * SECOND


@pytest.mark.parametrize("automatic", [True, False])
def test_every_tick_checks_once_while_there_is_manual_time(
    clock, user, session, automatic
):
    def check(seconds, checks):
        user.checks = 0
        run(session, clock, seconds)
        assert user.checks == checks

    session.set_timing(True, automatic, 5)
    # Without manual time, only automatic timing needs to know.
    check(30, 30 if automatic else 0)
    session.start()
    check(30, 30)
    user.drawing = False
    # Not once for each kind of timing.
    check(30, 30)
    assert session.timer.state == State.PAUSED
    user.drawing = True
    check(30, 30)
    assert is_running(session)
    session.pause()
    check(30, 30)
    session.finish()
    check(30, 30 if automatic else 0)
    session.start()
    session.set_following(False)
    check(30, 0)
    session.pause()
    check(30, 30 if automatic else 0)


def test_manual_time_follows_while_automatic_timing_is_off(
    path, clock, user, session
):
    session.set_timing(True, False, 5)
    stop(session, clock, user)
    user.drawing = True
    run(session, clock, 5)
    assert is_running(session)
    assert session.finish()
    session.close()
    assert times(path) == {Source.MANUAL: (6 + 4) * SECOND}


def test_time_that_was_finished_does_not_start_again(path, clock, user, session):
    stop(session, clock, user)
    assert session.finish()
    user.drawing = True
    run(session, clock, 30)
    assert session.timer.state == State.IDLE
    # It is recorded automatically again.
    assert session.auto.elapsed_ms() == 29 * SECOND
    session.close()
    assert times(path) == {Source.MANUAL: 6 * SECOND, Source.AUTO: 29 * SECOND}


def test_time_that_could_not_be_finished_still_follows(store, clock, user, session):
    stop(session, clock, user)
    store.problem = "before"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    assert session.timer.state == State.PAUSED
    user.drawing = True
    run(session, clock, 5)
    assert is_running(session)
    assert session.timer.elapsed_ms() == (6 + 4) * SECOND


def test_time_that_was_reset_does_not_start_again_unless_that_is_undone(
    clock, user, session
):
    stop(session, clock, user)
    assert session.reset()
    user.drawing = True
    run(session, clock, 2)
    assert session.timer.state == State.IDLE
    assert session.undo_reset()
    assert session.timer.state == State.PAUSED
    run(session, clock, 3)
    assert is_running(session)
    assert session.timer.elapsed_ms() == (6 + 2) * SECOND


def test_manual_time_does_not_follow_while_manual_timing_is_off(
    clock, user, session
):
    stop(session, clock, user)
    session.set_timing(False, True, 5)
    user.drawing = True
    run(session, clock, 5)
    assert session.timer.state == State.PAUSED
    assert session.auto.running
    session.set_timing(True, True, 5)
    run(session, clock, 5)
    assert is_running(session)
    assert session.timer.elapsed_ms() == (6 + 4) * SECOND


def test_time_that_stopped_stays_paused_once_it_does_not_follow(
    clock, user, session
):
    stop(session, clock, user)
    session.set_following(False)
    assert session.timer.state == State.PAUSED
    user.drawing = True
    run(session, clock, 30)
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == 6 * SECOND
    assert session.auto.running


def test_failed_checks_are_no_drawing_for_manual_time(clock, user, session):
    def fail():
        raise OSError("secret.exe")

    session.start()
    run(session, clock, 5)
    user.meanwhile = fail
    run(session, clock, 5)
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == 6 * SECOND
    user.meanwhile = lambda: None
    run(session, clock, 5)
    assert is_running(session)
    assert session.timer.elapsed_ms() == 10 * SECOND


def test_manual_time_that_stopped_is_no_drawing_for_the_reminder(
    clock, user, session
):
    session.set_reminder(True, 5)
    session.start()
    run(session, clock, 400)
    assert not session.reminder.due
    user.drawing = False
    run(session, clock, 299)
    assert not session.reminder.due
    run(session, clock, 2)
    assert session.reminder.due
    user.drawing = True
    run(session, clock, 1)
    assert not session.reminder.due


def test_time_is_saved_although_stopping_could_not_save_it(
    path, store, clock, user, session
):
    session.start()
    run(session, clock, 5)
    user.drawing = False
    store.problem = "before"
    run(session, clock, 1)
    assert session.timer.state == State.PAUSED
    assert session.save_error
    store.problem = None
    run(session, clock, 1)
    assert session.save_error is None
    assert total(disk(path)[1]) == 6 * SECOND


@pytest.mark.parametrize("seed", range(20))
def test_random_use_never_runs_without_drawing_and_never_overlaps(
    monkeypatch, store, clock, user, session, seed
):
    rng = random.Random(seed)
    saved = {}
    writes = []
    add_session = store.add_session
    save_unfinished = store.save_unfinished

    def add(source, segments, *, session_id, **kwargs):
        saved[session_id] = source, segments
        return add_session(source, segments, session_id=session_id, **kwargs)

    def save(*args):
        writes.append(args)
        return save_unfinished(*args)

    monkeypatch.setattr(store, "add_session", add)
    monkeypatch.setattr(store, "save_unfinished", save)
    switches = [True, True, True]
    stopped = continued = 0
    for _ in range(1500):
        clock.run(rng.choice([1, 50, 400, 400, 1000, 1000, 3000]))
        store.problem = rng.choice([None] * 8 + ["before", "after"])
        action = rng.choice(
            ["tick"] * 10 + ["start", "start", "pause", "finish", "reset"]
            + ["undo_reset", "user", "user", "set_label", "choose_label", "switch"]
        )
        writes.clear()
        state = session.timer.state
        if action == "user":
            user.drawing = rng.random() < 0.6
        elif action == "switch":
            # Mostly with manual timing that follows.
            switches = [rng.random() < p for p in (0.8, 0.5, 0.8)]
            session.set_timing(*switches[:2], 5)
            session.set_following(switches[2])
        else:
            arguments = rng.choice(LABELS) if action.endswith("_label") else ()
            try:
                getattr(session, action)(*arguments)
            except sqlite3.OperationalError:
                pass
        if action == "tick":
            # The manual time, also if it stopped or continued.
            assert len(writes) <= 1
            if switches[0] and switches[2] and state != State.IDLE:
                # What the check found is what counts until the next one.
                assert is_running(session) == user.drawing
                stopped += state == State.RUNNING and not user.drawing
                continued += state == State.PAUSED and user.drawing
            else:
                assert session.timer.state == state
        assert not (is_running(session) and session.auto.running)
    assert min(stopped, continued) > 3
    store.problem = None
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
    assert min(found[Source.MANUAL], found[Source.AUTO]) > 30 * SECOND
    for (_, end, _), (start, _, _) in zip(segments, segments[1:]):
        assert end <= start
