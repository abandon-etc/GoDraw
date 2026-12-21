import random
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import pytest
from sessions import (
    START,
    Clock,
    FlakyStore,
    disk,
    is_running,
    per_label,
    play,
    recorded,
    total,
)

from godraw.breakdown import Span, breakdown
from godraw.days import use_day_start
from godraw.export import Kind
from godraw.heatmap import WEEKS, Day, heat
from godraw.records import RecordStore, Source, UnfinishedConflictError
from godraw.session import SAVE_EVERY, Session, UnsavedSessionError
from godraw.timer import CHOICE_MS, UNDO_MS, SavingError, State

SECOND = 1000
MINUTE = 60 * SECOND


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
def session(store, clock):
    return Session(store, clock)


def unfinished(path):
    return disk(path)[1]


def durations(path):
    return [duration for _, _, duration, *_ in disk(path)[0]]


def test_saved_records_can_be_read_with_the_latest_first(store, clock, session):
    assert session.load_records(5) == []
    for category in ("A", "B", "C"):
        session.set_label(category, "")
        session.start()
        clock.run(SECOND)
        assert session.finish()
        clock.run(MINUTE)
    found = session.load_records(5)
    assert [record.category for record in found] == ["C", "B", "A"]
    assert found == store.load_records()
    # Only as many as asked for.
    assert session.load_records(2) == found[:2]
    assert session.load_records(0) == []


def test_session_tells_whether_its_records_were_written(store, clock, session):
    session.start()
    clock.run(SECOND)
    before = session.changes
    assert before == store.changes
    assert session.finish()
    assert session.changes == store.changes != before
    before = session.changes
    assert session.load_records(5) != []
    assert session.changes == before


def test_time_is_restored_paused_and_finished_once(store, path, clock, session):
    session.start()
    clock.run(MINUTE)
    session.pause()
    clock.run(MINUTE)
    again = Session(store, clock)
    assert again.timer.state == State.PAUSED
    assert again.timer.elapsed_ms() == MINUTE
    again.start()
    clock.run(MINUTE)
    assert again.finish()
    assert durations(path) == [2 * MINUTE]
    assert unfinished(path) == []
    assert Session(store, clock).timer.state == State.IDLE


def test_running_time_is_saved_regularly(path, clock, session):
    session.start()
    for second in range(1, 3 * SAVE_EVERY + 1):
        clock.run(SECOND)
        session.tick()
        saved = second // SAVE_EVERY * SAVE_EVERY * SECOND
        assert total(unfinished(path)) == saved
    assert session.save_error is None


def test_nothing_is_written_if_nothing_changed(store, clock, session):
    session.start()
    clock.run(MINUTE)
    session.pause()
    store.problem = "before"
    for _ in range(2 * SAVE_EVERY):
        session.tick()
    assert session.save_error is None
    store.problem = None
    session.finish()
    store.problem = "before"
    session.tick()
    assert session.save_error is None


def test_time_of_another_session_is_kept_and_reported(store, path, clock, session):
    other = (START, START + SECOND, "A", "x")
    store.save_unfinished("other", [other])
    session.start()
    clock.run(MINUTE)
    session.pause()
    assert isinstance(session.save_error, UnfinishedConflictError)
    assert session.timer.elapsed_ms() == MINUTE
    assert unfinished(path) == [other]


@pytest.mark.parametrize("problem", ["before", "after"])
def test_failed_saves_do_not_stop_the_timer_and_are_repeated(
    store, path, clock, session, problem
):
    session.start()
    clock.run(MINUTE)
    session.pause()
    session.start()
    store.problem = problem
    for _ in range(SAVE_EVERY):
        clock.run(SECOND)
        session.tick()
    assert str(session.save_error) == "disk problem"
    assert session.timer.state == State.RUNNING
    assert total(unfinished(path)) >= MINUTE  # The last save is still there.

    store.problem = None
    clock.run(SECOND)
    session.tick()  # Does not wait for the next regular save.
    assert session.save_error is None
    assert total(unfinished(path)) == session.timer.elapsed_ms()
    assert session.timer.elapsed_ms() == MINUTE + (SAVE_EVERY + 1) * SECOND


def test_reset_is_saved_at_once_so_a_crash_cannot_bring_the_time_back(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    session.tick()
    session.pause()
    assert total(unfinished(path)) == MINUTE
    assert session.reset()
    assert unfinished(path) == []
    after_crash = Session(store, clock)
    assert after_crash.timer.state == State.IDLE
    assert not after_crash.undo_reset()


@pytest.mark.parametrize("running", [False, True])
@pytest.mark.parametrize("problem", ["before", "after"])
def test_reset_only_happens_if_it_can_be_saved(
    store, path, clock, session, problem, running
):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    if not running:
        session.pause()
    store.problem = problem
    with pytest.raises(sqlite3.OperationalError, match="disk problem"):
        session.reset()
    assert session.timer.state == State.PAUSED
    assert session.timer.elapsed_ms() == MINUTE
    assert session.timer.label == ("A", "x")
    assert not session.timer.can_undo_reset()

    # Even if it was removed, the time is saved again.
    store.problem = None
    session.tick()
    assert per_label(unfinished(path)) == {("A", "x"): MINUTE}
    assert session.reset()
    assert unfinished(path) == []


@pytest.mark.parametrize("action", ["reset", "undo_reset"])
def test_file_is_not_changed_if_there_is_nothing_to_do(store, session, action):
    store.problem = "before"
    assert not getattr(session, action)()


def test_undo_is_saved_at_once(store, path, clock, session):
    session.start()
    clock.run(MINUTE)
    session.reset()
    clock.run(UNDO_MS - 1)
    assert session.undo_reset()
    assert total(unfinished(path)) == MINUTE
    assert Session(store, clock).timer.elapsed_ms() == MINUTE


def test_failed_save_after_undo_is_repeated_with_the_latest_time(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    session.reset()
    store.problem = "before"
    assert session.undo_reset()
    assert session.save_error
    session.start()
    clock.run(SECOND)
    store.problem = None
    session.tick()
    assert session.save_error is None
    assert total(unfinished(path)) == MINUTE + SECOND


def test_starting_after_a_reset_saves_the_new_time(path, clock, session):
    session.start()
    clock.run(MINUTE)
    session.reset()
    session.start()
    clock.run(SECOND)
    session.pause()
    assert total(unfinished(path)) == SECOND
    assert session.finish()
    assert durations(path) == [SECOND]


def test_first_save_already_uses_the_new_id(store, path):
    class MovingClock(Clock):
        def __call__(self):
            self.run(1)  # Time really passes between two reads.
            return super().__call__()

    session = Session(store, MovingClock())
    for _ in range(2):
        session.start()
        session.pause()
        assert session.save_error is None
        assert session.finish()
    assert len(durations(path)) == 2


def test_every_session_gets_its_own_record(path, clock, session):
    for duration in (MINUTE, 2 * MINUTE):
        session.start()
        clock.run(duration)
        assert session.finish()
        assert not session.finish()
    assert durations(path) == [MINUTE, 2 * MINUTE]


@pytest.mark.parametrize("problem", ["before", "after"])
def test_failed_finish_can_be_repeated_or_continued(
    store, path, clock, session, problem
):
    session.start()
    clock.run(MINUTE)
    store.problem = problem
    for _ in range(2):
        with pytest.raises(sqlite3.OperationalError, match="disk problem"):
            session.finish()
        assert session.timer.state == State.PAUSED
        assert session.timer.elapsed_ms() == MINUTE
    store.problem = None
    session.tick()
    assert total(unfinished(path)) == MINUTE

    session.start()
    clock.run(SECOND)
    assert session.finish()
    assert durations(path) == [MINUTE + SECOND]
    assert unfinished(path) == []


def test_new_time_after_a_reset_does_not_replace_a_saved_record(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    # The user may have seen the record, and only reset the timer because of it.
    assert session.reset()
    session.start()
    clock.run(SECOND)
    assert session.finish()
    assert durations(path) == [MINUTE, SECOND]


def test_time_restored_by_undo_replaces_its_saved_record(store, path, clock, session):
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    assert session.reset()
    assert session.undo_reset()
    session.start()
    clock.run(SECOND)
    assert session.finish()
    assert durations(path) == [MINUTE + SECOND]


def test_record_has_the_right_source_category_and_step(path, clock, session):
    session.set_label("category", "step")
    session.start()
    clock.run(SECOND)
    session.finish()
    connection = sqlite3.connect(path)
    rows = connection.execute("SELECT source, category, step FROM records").fetchall()
    connection.close()
    assert rows == [("manual", "category", "step")]


def test_new_label_is_saved_at_once_and_only_used_from_then_on(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    session.set_label("A", "x")
    change = START + MINUTE
    assert unfinished(path) == [(START, change, "", "")]
    clock.run(SECOND)
    session.pause()
    segments = [(START, change, "", ""), (change, change + SECOND, "A", "x")]
    assert unfinished(path) == segments

    # Nothing has to be saved while the timer is paused.
    store.problem = "before"
    session.set_label("B", "")
    assert session.save_error is None
    assert session.timer.label == ("B", "")
    assert unfinished(path) == segments


@pytest.mark.parametrize("problem", ["before", "after"])
def test_label_still_changes_if_saving_fails_and_saving_is_repeated(
    store, path, clock, session, problem
):
    session.start()
    clock.run(MINUTE)
    store.problem = problem
    session.set_label("A", "x")
    assert str(session.save_error) == "disk problem"
    assert session.timer.label == ("A", "x")
    assert session.timer.state == State.RUNNING

    store.problem = None
    clock.run(SECOND)
    session.tick()
    assert session.save_error is None
    assert per_label(unfinished(path)) == {("", ""): MINUTE, ("A", "x"): SECOND}


def test_nothing_changes_if_the_clock_fails_while_the_label_changes(store, path):
    clock = UnreliableClock()
    session = Session(store, clock)
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    clock.reads_left = 0
    with pytest.raises(OSError, match="no clock"):
        session.set_label("B", "")
    clock.reads_left = 1000
    assert session.timer.label == ("A", "x")
    session.pause()
    assert per_label(unfinished(path)) == {("A", "x"): MINUTE}


def test_restored_time_keeps_its_labels_but_nothing_is_selected(
    store, path, clock, session
):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    session.set_label("B", "")
    clock.run(SECOND)
    session.pause()
    saved = unfinished(path)
    store.close()

    store = FlakyStore(path)
    again = Session(store, clock)
    assert again.timer.label == ("", "")
    assert list(again.timer.segments) == saved
    # It is the same as in the file, so nothing has to be saved.
    store.problem = "before"
    for _ in range(2 * SAVE_EVERY):
        again.tick()
    assert again.save_error is None

    store.problem = None
    again.start()
    clock.run(2 * SECOND)
    again.set_label("A", "x")
    clock.run(3 * SECOND)
    assert again.finish()
    store.close()
    assert unfinished(path) == []
    assert recorded(path) == {
        ("A", "x"): MINUTE + 3 * SECOND,
        ("B", ""): SECOND,
        ("", ""): 2 * SECOND,
    }


def test_time_with_several_labels_is_one_session_and_then_nothing_is_selected(
    path, clock, session
):
    session.start()
    for label in (("A", "x"), ("B", ""), ("A", "x")):
        session.set_label(*label)
        clock.run(MINUTE)
    assert session.finish()
    assert session.timer.label == ("", "")
    assert recorded(path) == {("A", "x"): 2 * MINUTE, ("B", ""): MINUTE}
    connection = sqlite3.connect(path)
    count = "SELECT count(*), count(DISTINCT session_id) FROM records"
    assert connection.execute(count).fetchone() == (2, 1)
    connection.close()

    session.start()
    clock.run(SECOND)
    assert session.finish()
    assert recorded(path)["", ""] == SECOND


def test_first_choice_is_saved_at_once_for_all_time(store, path, clock, session):
    session.start()
    clock.run(MINUTE)
    session.pause()
    assert per_label(unfinished(path)) == {("", ""): MINUTE}
    for label in (("A", ""), ("A", "x")):
        session.choose_label(*label)
        assert session.timer.label == label
        assert unfinished(path) == [(START, START + MINUTE, *label)]
    store.close()

    # Another start does not select it again, but keeps it.
    store = FlakyStore(path)
    again = Session(store, clock)
    assert again.timer.label == ("", "")
    again.choose_label("B", "")
    again.start()
    clock.run(SECOND)
    assert again.finish()
    store.close()
    assert recorded(path) == {("A", "x"): MINUTE, ("B", ""): SECOND}


def test_first_choice_is_also_used_for_time_from_before_a_restart(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    session.pause()
    store.close()
    store = FlakyStore(path)
    again = Session(store, clock)
    again.choose_label("A", "x")
    assert unfinished(path) == [(START, START + MINUTE, "A", "x")]
    store.close()


@pytest.mark.parametrize("problem", ["before", "after"])
def test_choice_is_used_for_all_time_even_if_saving_fails(
    store, path, clock, session, problem
):
    session.start()
    clock.run(MINUTE)
    session.save()
    store.problem = problem
    session.choose_label("A", "")
    assert str(session.save_error) == "disk problem"
    # Either all of it or nothing was saved.
    label = ("", "") if problem == "before" else ("A", "")
    assert unfinished(path) == [(START, START + MINUTE, *label)]
    session.choose_label("A", "x")
    assert session.timer.label == ("A", "x")

    store.problem = None
    clock.run(SECOND)
    session.tick()
    assert session.save_error is None
    assert unfinished(path) == [(START, START + MINUTE + SECOND, "A", "x")]


@pytest.mark.parametrize("reads", range(3))
def test_nothing_changes_if_the_clock_fails_during_a_choice(store, path, reads):
    clock = UnreliableClock()
    session = Session(store, clock)
    session.start()
    clock.run(MINUTE)
    session.save()
    clock.reads_left = reads
    try:
        session.choose_label("A", "x")
    except OSError:
        label = ("", "")
        assert reads < 2
    else:
        # Only saving it failed.
        label = ("A", "x")
        assert session.save_error
    clock.reads_left = 1000
    assert session.timer.label == label
    session.tick()
    assert session.save_error is None
    session.pause()
    assert per_label(unfinished(path)) == {label: MINUTE}


def test_choices_never_change_records(path, clock, session):
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    before = recorded(path)
    session.choose_label("A", "x")
    session.start()
    clock.run(SECOND)
    session.choose_label("B", "x")
    assert recorded(path) == before == {("", ""): MINUTE}


def test_choices_do_not_change_manual_time_while_manual_timing_is_off(
    store, path, clock
):
    session = Session(store, clock, lambda: True)
    session.start()
    clock.run(MINUTE)
    session.set_timing(False, True, 5)
    for label in (("A", ""), ("A", "x")):
        session.choose_label(*label)
        assert session.timer.label == label
    for _ in range(4):
        session.tick()
        clock.run(SECOND)
    session.close()
    assert recorded(path) == {("A", "x"): 3 * SECOND}
    assert per_label(unfinished(path)) == {("", ""): MINUTE}

    # It can be changed again once it is shown.
    store = FlakyStore(path)
    session = Session(store, clock)
    session.set_timing(False, True, 5)
    session.choose_label("A", "")
    session.set_timing(True, True, 5)
    session.choose_label("A", "x")
    session.close()
    assert per_label(unfinished(path)) == {("A", "x"): MINUTE}


@pytest.mark.parametrize("problem", ["before", "after"])
def test_failed_finish_keeps_all_labels_for_another_try(
    store, path, clock, session, problem
):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    session.set_label("B", "")
    clock.run(SECOND)
    store.problem = problem
    with pytest.raises(sqlite3.OperationalError, match="disk problem"):
        session.finish()
    assert session.timer.label == ("B", "")

    store.problem = None
    session.set_label("", "x")
    session.start()
    clock.run(2 * SECOND)
    assert session.finish()
    assert unfinished(path) == []
    assert recorded(path) == {
        ("A", "x"): MINUTE,
        ("B", ""): SECOND,
        ("", "x"): 2 * SECOND,
    }


@pytest.mark.parametrize("started", [False, True])
def test_reset_removes_the_label_even_without_any_time(store, session, started):
    session.set_label("A", "x")
    if started:
        session.start()
    store.problem = "before"  # There is nothing to save.
    assert not session.reset()
    assert session.timer.state == State.IDLE
    assert session.timer.label == ("", "")


def test_reset_without_any_time_keeps_the_label_if_the_clock_fails(store):
    clock = UnreliableClock()
    session = Session(store, clock)
    session.set_label("A", "x")
    clock.reads_left = 0
    with pytest.raises(OSError, match="no clock"):
        session.reset()
    assert session.timer.label == ("A", "x")


def test_reset_without_any_time_does_not_affect_undo(path, clock, session):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    assert session.reset()
    session.set_label("B", "")
    assert not session.reset()
    assert session.timer.label == ("", "")
    assert session.undo_reset()
    assert session.timer.label == ("A", "x")
    assert per_label(unfinished(path)) == {("A", "x"): MINUTE}


def test_every_tick_updates_the_timer_so_time_keeps_its_date(path, clock, session):
    session.start()
    for _ in range(SAVE_EVERY - 1):
        clock.run(SECOND)
        session.tick()
    fell_asleep = clock.wall
    clock.wall += 60 * MINUTE
    woke_up = clock.wall
    clock.run(SECOND)
    session.pause()
    assert [times for *times, _, _ in unfinished(path)] == [
        [START, fell_asleep],
        [woke_up, woke_up + SECOND],
    ]


def test_time_that_cannot_be_read_is_not_ignored(store, path, clock, session):
    session.start()
    clock.run(MINUTE)
    session.pause()
    other = sqlite3.connect(path)
    other.execute("BEGIN EXCLUSIVE")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        Session(store, clock)
    other.close()
    assert Session(store, clock).timer.elapsed_ms() == MINUTE


def test_nothing_is_saved_while_finishing(store, path, clock, session):
    # The record is already saved, so saving the time again would restore it
    # after a crash, and prevent saving the next session.
    add_session = store.add_session

    def add_and_tick(*args, **kwargs):
        add_session(*args, **kwargs)
        assert session.timer.state == State.SAVING
        for _ in range(SAVE_EVERY):
            session.tick()
        with pytest.raises(SavingError):
            session.reset()
        with pytest.raises(SavingError):
            session.set_label("A", "x")
        assert unfinished(path) == []

    store.add_session = add_and_tick
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    session.start()
    clock.run(SECOND)
    session.pause()
    assert session.save_error is None
    assert total(unfinished(path)) == SECOND


def test_damaged_time_is_reported_and_new_time_can_be_saved(store, path, clock):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    session = Session(store, clock)
    assert "unfinished_damaged_1" in str(session.damaged)
    assert session.timer.state == State.IDLE
    session.start()
    clock.run(SECOND)
    session.pause()
    assert session.save_error is None
    again = Session(store, clock)
    assert again.damaged is None
    assert again.timer.elapsed_ms() == SECOND


def test_closing_saves_the_running_time_and_unlocks_the_file(path, clock, session):
    session.start()
    clock.run(SECOND)
    session.close()
    assert total(unfinished(path)) == SECOND
    session.close()
    RecordStore(path).close()


def test_closing_confirms_a_reset(path, clock, session):
    session.start()
    clock.run(SECOND)
    session.reset()
    session.close()
    assert unfinished(path) == []


def test_file_is_unlocked_even_if_the_last_save_fails(store, path, clock, session):
    session.start()
    clock.run(SECOND)
    store.problem = "before"
    session.close()
    assert str(session.save_error) == "disk problem"
    RecordStore(path).close()


def test_damaged_file_does_not_stop_the_timer_or_closing(
    store, path, clock, session, monkeypatch
):
    def fail(*args):
        raise sqlite3.DatabaseError("damaged")

    session.start()
    clock.run(SECOND)
    monkeypatch.setattr(store, "save_unfinished", fail)
    session.pause()
    assert str(session.save_error) == "damaged"
    assert session.timer.elapsed_ms() == SECOND
    session.close()
    RecordStore(path).close()


def test_other_programs_using_the_file_do_not_block_for_long(path, clock, session):
    session.start()
    clock.run(MINUTE)
    other = sqlite3.connect(path)
    other.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    session.pause()
    assert "locked" in str(session.save_error)
    for action in (session.reset, lambda: session.finish()):
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            action()
    assert time.monotonic() - started < 2
    other.close()
    session.tick()
    assert session.save_error is None
    assert total(unfinished(path)) == MINUTE


class UnreliableClock(Clock):
    reads_left = 1000

    def __call__(self):
        if not self.reads_left:
            raise OSError("no clock")
        self.reads_left -= 1
        return super().__call__()


def test_error_is_cleared_even_if_there_is_nothing_new_to_save(store):
    clock = UnreliableClock()
    session = Session(store, clock)
    clock.reads_left = 1
    session.start()
    assert str(session.save_error) == "no clock"
    clock.reads_left = 1000
    session.tick()
    assert session.save_error is None


def test_failed_start_does_not_separate_restored_time_from_its_record(store, path):
    clock = UnreliableClock()
    session = Session(store, clock)
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    session.reset()
    clock.reads_left = 0
    with pytest.raises(OSError, match="no clock"):
        session.start()
    clock.reads_left = 1000
    assert session.undo_reset()
    assert session.finish()
    assert durations(path) == [MINUTE]


@pytest.mark.parametrize("reads", range(4))
def test_reset_is_complete_or_undone_if_the_clock_fails(store, path, reads):
    clock = UnreliableClock()
    session = Session(store, clock)
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    clock.reads_left = reads
    try:
        done = session.reset()
    except OSError:
        done = False
    clock.reads_left = 1000
    session.pause()
    left = 0 if done else MINUTE
    assert session.timer.elapsed_ms() == left
    assert total(unfinished(path)) == left
    assert session.timer.can_undo_reset() == done
    assert session.timer.label == (("", "") if done else ("A", "x"))


@pytest.mark.parametrize("seed", range(20))
def test_random_use_matches_the_file(store, path, seed):
    # The time of each label.
    expected, reset_time, finished = Counter(), Counter(), Counter()
    # Saved by finish() although it reported an error. Finishing the same
    # time again replaces it. After a reset, new time does not.
    reported_as_failed = Counter()
    # What the file can still contain, if a choice could not be saved.
    earlier = []
    was_running = False
    before = disk(path), None
    awake = choice_until = 0

    for session, action, result in play(store, seed, 300):
        if action == "tick":
            awake += SECOND
        if action == "choose_label" and set(expected) == {("", "")}:
            choice_until = awake + CHOICE_MS
        elif (
            action == "set_label"
            or (action == "reset" and result in (True, False))
            or (action == "finish" and result is True)
        ):
            choice_until = 0
        if action == "tick" and was_running:
            expected[session.timer.label] += SECOND
        elif action == "choose_label" and expected and awake < choice_until:
            earlier.append(expected)
            expected = Counter({session.timer.label: expected.total()})
        elif action == "start" and not was_running:
            reset_time = Counter()
            if not expected:
                finished += reported_as_failed
                reported_as_failed = Counter()
        elif action == "reset" and result is True:
            reset_time, expected = expected, Counter()
            assert unfinished(path) == []
        elif action == "undo_reset" and result:
            reset_time, expected = Counter(), reset_time
        elif action == "finish" and result is True:
            finished += expected
            expected, reported_as_failed = Counter(), Counter()
        elif action == "finish" and result and store.problem == "after":
            reported_as_failed = expected.copy()
        assert session.timer.elapsed_ms() == expected.total()
        assert recorded(path) == finished + reported_as_failed

        saved = per_label(unfinished(path))
        assert any(saved <= time for time in (expected, *earlier))
        if not session.save_error:
            earlier.clear()
        if result is False:
            # There was nothing to do, so nothing was saved either. The file can
            # still miss time, because an earlier action failed.
            assert (disk(path), session.save_error) == before
        elif not store.problem:
            assert session.save_error is None
            lost = expected.total() - saved.total()
            assert lost <= SAVE_EVERY * SECOND
            if action != "tick" or not is_running(session):
                assert lost == 0
        before = disk(path), session.save_error
        was_running = is_running(session)
    assert finished


CRASH = """
import faulthandler, os, sqlite3, sys
from pathlib import Path
faulthandler.dump_traceback_later(30, exit=True)
sys.path.insert(0, sys.argv[1])
from sessions import FlakyStore, play

store = FlakyStore(Path(sys.argv[2]))
left = int(sys.argv[4])

def trace(statement):
    global left
    left -= 1
    if left == 0:
        os.kill(os.getpid(), 9)

store._db.set_trace_callback(trace)
for _ in play(store, int(sys.argv[3]), int(sys.argv[5])):
    print(".", end="", flush=True)
os.kill(os.getpid(), 9)
"""


@pytest.mark.parametrize("seed", range(20))
def test_a_crash_keeps_what_was_saved_before_or_after_the_last_action(tmp_path, seed):
    steps = 150
    path = tmp_path / "complete" / "records.db"
    store = FlakyStore(path)
    states = [disk(path)]
    statements = []
    store._db.set_trace_callback(statements.append)
    for _ in play(store, seed, steps):
        states.append(disk(path))
    store.close()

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


# Changing the category and step of records.


def test_finished_record_can_be_changed_at_once(store, path, clock, session):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    (record,) = session.load_records(5)
    session.change_record(record, "B", "")
    assert recorded(path) == {("B", ""): MINUTE}
    # Also while new time is running, which is another session.
    session.set_label("A", "x")
    session.start()
    clock.run(SECOND)
    (record,) = session.load_records(5)
    session.change_record(record, "", "y")
    assert recorded(path) == {("", "y"): MINUTE}
    assert session.timer.state == State.RUNNING
    assert session.timer.label == ("A", "x")
    clock.run(SECOND)
    assert session.finish()
    assert recorded(path) == {("", "y"): MINUTE, ("A", "x"): 2 * SECOND}


def test_record_is_not_changed_while_finishing_again_would_replace_it(
    store, path, clock, session
):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    # It was saved, but the timer still has its time.
    (record,) = session.load_records(5)
    assert session.timer.state == State.PAUSED
    with pytest.raises(UnsavedSessionError):
        session.change_record(record, "B", "")
    session.start()
    clock.run(SECOND)
    with pytest.raises(UnsavedSessionError):
        session.change_record(record, "B", "")
    assert recorded(path) == {("A", "x"): MINUTE}
    assert session.timer.state == State.RUNNING

    assert session.finish()
    (record,) = session.load_records(5)
    session.change_record(record, "B", "")
    assert recorded(path) == {("B", ""): MINUTE + SECOND}


def test_record_is_not_changed_while_a_reset_of_its_time_can_be_undone(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    (record,) = session.load_records(5)
    # The record stays, and undo would let the time be finished again.
    assert session.reset()
    clock.run(UNDO_MS - 1)
    with pytest.raises(UnsavedSessionError):
        session.change_record(record, "B", "")
    assert recorded(path) == {("", ""): MINUTE}
    clock.run(1)
    session.change_record(record, "B", "")
    assert recorded(path) == {("B", ""): MINUTE}
    assert not session.undo_reset()


# Deleting records.


def test_finished_record_can_be_deleted_at_once(store, path, clock, session):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    session.set_label("B", "")
    clock.run(SECOND)
    assert session.finish()
    assert session.totals() == (MINUTE + SECOND, MINUTE + SECOND, 1)
    records = {(r.category, r.step): r for r in session.load_records(5)}
    session.delete_record(records["A", "x"])
    assert recorded(path) == {("B", ""): SECOND}
    assert session.totals() == (SECOND, SECOND, 1)
    # Also while new time is running, which is another session.
    session.set_label("C", "")
    session.start()
    clock.run(SECOND)
    session.delete_record(records["B", ""])
    assert recorded(path) == {}
    assert session.totals() == (0, 0, 0)
    assert session.timer.state == State.RUNNING
    assert session.timer.label == ("C", "")
    clock.run(SECOND)
    assert session.finish()
    assert recorded(path) == {("C", ""): 2 * SECOND}
    assert session.totals() == (2 * SECOND, 2 * SECOND, 1)


def test_record_is_not_deleted_while_finishing_again_would_replace_it(
    store, path, clock, session
):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    # It was saved, but the timer still has its time.
    (record,) = session.load_records(5)
    assert session.timer.state == State.PAUSED
    with pytest.raises(UnsavedSessionError):
        session.delete_record(record)
    session.start()
    clock.run(SECOND)
    with pytest.raises(UnsavedSessionError):
        session.delete_record(record)
    assert recorded(path) == {("A", "x"): MINUTE}
    assert session.timer.state == State.RUNNING

    assert session.finish()
    (record,) = session.load_records(5)
    session.delete_record(record)
    assert recorded(path) == {}
    # Nothing brings it back.
    assert not session.finish()
    assert recorded(path) == {}


def test_record_is_not_deleted_while_a_reset_of_its_time_can_be_undone(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    (record,) = session.load_records(5)
    # The record stays, and undo would let the time be finished again.
    assert session.reset()
    clock.run(UNDO_MS - 1)
    with pytest.raises(UnsavedSessionError):
        session.delete_record(record)
    assert recorded(path) == {("", ""): MINUTE}
    clock.run(1)
    session.delete_record(record)
    assert recorded(path) == {}
    assert not session.undo_reset()


def local(day, clock):
    return round(datetime.fromisoformat(f"{day} {clock}").timestamp() * 1000)


# Changing the time of records, and adding new ones.


def test_finished_record_can_get_another_time_at_once(store, path, clock, session):
    clock.wall = local("2026-12-09", "12:00:00")
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    assert session.totals() == (MINUTE, MINUTE, 1)
    (record,) = session.load_records(5)
    start = local("2026-12-09", "09:30:00")
    session.edit_record(record, "B", "", start, 2 * MINUTE)
    assert disk(path)[0] == [(start, start + 2 * MINUTE, 2 * MINUTE, "B", "")]
    assert session.totals() == (2 * MINUTE, 2 * MINUTE, 1)
    # Also while new time is running, which is another session.
    session.set_label("C", "")
    session.start()
    clock.run(SECOND)
    (record,) = session.load_records(5)
    session.edit_record(record, "B", "", start, 3 * MINUTE)
    assert disk(path)[0] == [(start, start + 3 * MINUTE, 3 * MINUTE, "B", "")]
    assert session.totals() == (3 * MINUTE, 3 * MINUTE, 1)
    assert session.timer.state == State.RUNNING
    assert session.timer.label == ("C", "")


def test_record_gets_no_other_time_while_finishing_again_would_replace_it(
    store, path, clock, session
):
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    # It was saved, but the timer still has its time.
    (record,) = session.load_records(5)
    assert session.timer.state == State.PAUSED
    with pytest.raises(UnsavedSessionError):
        session.edit_record(record, "A", "x", record.started_at, 2 * MINUTE)
    session.start()
    clock.run(SECOND)
    with pytest.raises(UnsavedSessionError):
        session.edit_record(record, "A", "x", record.started_at, 2 * MINUTE)
    assert durations(path) == [MINUTE]
    assert session.timer.state == State.RUNNING

    assert session.finish()
    (record,) = session.load_records(5)
    session.edit_record(record, "A", "x", record.started_at, 2 * MINUTE)
    assert durations(path) == [2 * MINUTE]


def test_record_gets_no_other_time_while_a_reset_of_its_time_can_be_undone(
    store, path, clock, session
):
    session.start()
    clock.run(MINUTE)
    store.problem = "after"
    with pytest.raises(sqlite3.OperationalError):
        session.finish()
    store.problem = None
    (record,) = session.load_records(5)
    # The record stays, and undo would let the time be finished again.
    assert session.reset()
    clock.run(UNDO_MS - 1)
    with pytest.raises(UnsavedSessionError):
        session.edit_record(record, "", "", record.started_at, 2 * MINUTE)
    assert durations(path) == [MINUTE]
    clock.run(1)
    session.edit_record(record, "", "", record.started_at, 2 * MINUTE)
    assert durations(path) == [2 * MINUTE]
    assert not session.undo_reset()


def test_new_record_is_added_while_the_timer_runs(store, path, clock, session):
    clock.wall = local("2026-12-09", "12:00:00")
    session.set_label("A", "x")
    session.start()
    clock.run(MINUTE)
    # Manual time only counts when it is finished.
    assert session.totals() == (0, 0, 0)
    start = local("2026-12-09", "08:00:00")
    record = session.add_record("B", "", start, 5 * MINUTE)
    assert record.source == Source.MANUAL
    assert session.load_records(5) == [record]
    assert session.totals() == (5 * MINUTE, 5 * MINUTE, 1)
    assert session.timer.state == State.RUNNING
    assert session.timer.label == ("A", "x")
    clock.run(SECOND)
    assert session.finish()
    assert recorded(path) == {("B", ""): 5 * MINUTE, ("A", "x"): MINUTE + SECOND}
    assert session.totals() == (6 * MINUTE + SECOND, 6 * MINUTE + SECOND, 2)


@pytest.mark.parametrize(
    "span, days",
    [
        (Span.TODAY, ("2026-12-09", "2026-12-09")),
        (Span.WEEK, ("2026-12-07", "2026-12-13")),
        (Span.MONTH, ("2026-12-01", "2026-12-31")),
        (Span.ALL, None),
    ],
)
def test_sums_are_of_the_days_around_the_day_of_the_clock(
    session, store, clock, monkeypatch, span, days
):
    asked = []
    times = {("A", "x"): 5}
    monkeypatch.setattr(store, "load_sums", lambda days: asked.append(days) or times)
    clock.wall = local("2026-12-09", "23:59:59")
    assert session.load_sums(span) is times
    assert asked == [days]


def test_sums_are_of_the_next_day_right_after_midnight(
    session, store, clock, monkeypatch
):
    asked = []
    monkeypatch.setattr(store, "load_sums", lambda days: asked.append(days) or {})
    clock.wall = local("2026-12-13", "23:59:59")
    session.load_sums(Span.WEEK)
    clock.run(1000)
    session.load_sums(Span.WEEK)
    session.load_sums(Span.TODAY)
    clock.wall = local("2027-01-01", "00:00:00")
    session.load_sums(Span.MONTH)
    assert asked == [
        ("2026-12-07", "2026-12-13"),
        ("2026-12-14", "2026-12-20"),
        ("2026-12-14", "2026-12-14"),
        ("2027-01-01", "2027-01-31"),
    ]


def test_days_of_the_sums_and_the_heat_begin_at_the_chosen_hour(
    session, store, clock, monkeypatch
):
    use_day_start(4)
    asked = []
    monkeypatch.setattr(store, "load_sums", lambda days: asked.append(days) or {})
    clock.wall = local("2026-12-14", "03:59:59")
    assert session.today() == date(2026, 12, 13)
    session.load_sums(Span.TODAY)
    session.load_sums(Span.WEEK)
    assert session.load_heat()[-1][-1].date == date(2026, 12, 13)
    clock.run(1000)
    assert session.today() == date(2026, 12, 14)
    session.load_sums(Span.WEEK)
    assert asked == [
        ("2026-12-13", "2026-12-13"),
        ("2026-12-07", "2026-12-13"),
        ("2026-12-14", "2026-12-20"),
    ]


def test_copies_and_exports_are_named_after_the_calendar_day(
    session, clock, tmp_path
):
    use_day_start(4)
    clock.wall = local("2026-12-09", "01:00:00")
    assert session.today() == date(2026, 12, 8)
    assert session.calendar_day() == date(2026, 12, 9)
    session.back_up(tmp_path / "settings.ini", tmp_path / "copies")
    assert session.backup_day == date(2026, 12, 9)
    assert names(tmp_path / "copies") == ["2026-12-09"]
    exported = session.export(tmp_path, Kind.TABLE)
    assert "2026-12-09" in exported.name


def test_sums_have_what_was_finished_and_not_what_is_still_timed(
    session, store, clock
):
    clock.wall = local("2026-12-09", "10:00:00")
    session.set_label("A", "x")
    session.start()
    clock.run(90_000)
    assert session.load_sums(Span.TODAY) == {}
    session.finish()
    for span in Span:
        assert session.load_sums(span) == {("A", "x"): 90_000}
    # Another day.
    clock.wall = local("2026-12-10", "10:00:00")
    assert session.load_sums(Span.TODAY) == {}
    assert session.load_sums(Span.WEEK) == {("A", "x"): 90_000}


def test_sums_that_cannot_be_read_raise_the_error(session, store, monkeypatch):
    def fail(days):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(store, "load_sums", fail)
    with pytest.raises(sqlite3.OperationalError):
        session.load_sums(Span.WEEK)


def test_heat_is_of_the_year_until_the_day_of_the_clock(
    session, store, clock, monkeypatch
):
    asked = []
    times = {"2026-12-09": 5, "2026-12-08": 20, "2025-12-08": 7}

    def load(first, last):
        asked.append((first, last))
        return times

    monkeypatch.setattr(store, "load_day_times", load)
    clock.wall = local("2026-12-09", "23:59:59")
    today = date(2026, 12, 9)
    assert session.load_heat() == heat(times, today)
    assert asked == [("2025-12-08", "2026-12-09")]
    weeks = session.load_heat()
    assert len(weeks) == WEEKS and weeks[-1][-1] == Day(today, 5, 1)
    assert weeks[-1][-2] == Day(date(2026, 12, 8), 20, 4)
    assert weeks[0][0] == Day(date(2025, 12, 8), 7, 2)
    # Right after midnight, it ends on the next day.
    clock.run(1000)
    assert session.load_heat()[-1][-1] == Day(date(2026, 12, 10), 0, 0)
    assert asked[-1] == ("2025-12-08", "2026-12-10")
    # And in the next week, it starts a week later.
    clock.wall = local("2026-12-14", "00:00:00")
    assert len(session.load_heat()[-1]) == 1
    assert asked[-1] == ("2025-12-15", "2026-12-14")


def test_heat_has_what_was_finished_and_not_what_is_still_timed(session, clock):
    clock.wall = local("2026-12-09", "10:00:00")
    session.set_label("A", "x")
    session.start()
    clock.run(90_000)
    assert sum(day.time for week in session.load_heat() for day in week) == 0
    session.finish()
    assert session.load_heat()[-1][-1] == Day(date(2026, 12, 9), 90_000, 4)
    clock.wall = local("2026-12-10", "10:00:00")
    last = session.load_heat()[-1]
    assert last[-2:] == [Day(date(2026, 12, 9), 90_000, 4), Day(date(2026, 12, 10), 0, 0)]


def test_heat_that_cannot_be_read_raises_the_error(session, store, monkeypatch):
    def fail(first, last):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(store, "load_day_times", fail)
    with pytest.raises(sqlite3.OperationalError):
        session.load_heat()


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_records_and_settings_are_copied_for_the_day_of_the_clock(
    session, clock, path, tmp_path
):
    settings = tmp_path / "settings.ini"
    settings.write_bytes(b"[General]\n")
    folder = tmp_path / "copies"
    clock.wall = local("2026-12-08", "23:59:59")
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    session.back_up(settings, folder)
    assert session.backup_error is None
    assert session.backup_day == date(2026, 12, 9)
    assert names(folder) == ["2026-12-09"]
    assert names(folder / "2026-12-09") == ["records.db", "settings.ini"]
    assert disk(folder / "2026-12-09" / "records.db") == disk(path)
    assert len(disk(path)[0]) == 2
    # Once for each day.
    session.back_up(settings, folder)
    assert session.backup_day == date(2026, 12, 9)
    clock.wall = local("2026-12-10", "00:00:00")
    session.back_up(settings, folder)
    assert names(folder) == ["2026-12-09", "2026-12-10"]
    assert session.backup_error is None
    assert session.backup_day == date(2026, 12, 10)


@pytest.mark.parametrize("error", [OSError, sqlite3.OperationalError])
def test_copy_that_fails_is_reported_and_stops_nothing(
    session, clock, store, path, tmp_path, monkeypatch, error
):
    folder = tmp_path / "copies"

    def fail(target):
        raise error("no room")

    session.back_up(tmp_path / "settings.ini", tmp_path / "earlier")
    assert session.backup_day
    monkeypatch.setattr(store, "copy_to", fail)
    session.back_up(tmp_path / "settings.ini", folder)
    assert isinstance(session.backup_error, error)
    # Not the day of the copy in the other folder.
    assert session.backup_day is None
    assert names(folder) == []
    # Timing and saving go on.
    session.start()
    clock.run(MINUTE)
    assert session.finish()
    assert durations(path) == [MINUTE]
    assert session.save_error is None
    # The next copy that works says so.
    monkeypatch.undo()
    session.back_up(tmp_path / "settings.ini", folder)
    assert session.backup_error is None
    assert session.backup_day.isoformat() in names(folder)
    assert len(names(folder)) == 1


def test_folder_for_the_copies_that_cannot_be_made_is_reported(session, tmp_path):
    (tmp_path / "taken").write_bytes(b"a file")
    session.back_up(tmp_path / "settings.ini", tmp_path / "taken" / "copies")
    assert isinstance(session.backup_error, OSError)
    assert (tmp_path / "taken").read_bytes() == b"a file"


def test_session_has_no_error_and_no_day_of_a_copy_before_it_made_one(session):
    assert session.backup_error is None
    assert session.backup_day is None


def test_other_errors_of_a_copy_are_not_hidden(session, store, tmp_path, monkeypatch):
    def fail(target):
        raise ValueError("a mistake in the code")

    monkeypatch.setattr(store, "copy_to", fail)
    with pytest.raises(ValueError):
        session.back_up(tmp_path / "settings.ini", tmp_path / "copies")
    assert session.backup_error is None


def test_what_a_day_had_is_the_time_of_each_category_and_step_of_it(
    session, store, monkeypatch
):
    asked = []
    sums = {("A", "x"): 50 * MINUTE, ("A", ""): 20 * MINUTE, ("", ""): 10 * MINUTE}
    monkeypatch.setattr(store, "load_sums", lambda days: asked.append(days) or sums)
    parts = session.load_day_parts(date(2026, 11, 30))
    assert asked == [("2026-11-30", "2026-11-30")]
    assert parts == breakdown(sums)
    assert [part.category for part in parts] == ["A", None]


def test_what_a_day_had_is_read_from_the_saved_records(session):
    for day, category, step, minutes in (
        ("2026-11-30", "A", "x", 30),
        ("2026-11-30", "A", "y", 10),
        ("2026-12-01", "B", "x", 5),
    ):
        session.add_record(category, step, local(day, "12:00:00"), minutes * MINUTE)
    (part,) = session.load_day_parts(date(2026, 11, 30))
    assert part.category == "A" and part.time == 40 * MINUTE
    assert part.steps == (("x", 30 * MINUTE), ("y", 10 * MINUTE))
