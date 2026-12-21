import ctypes
import random
import time
from collections import Counter
from datetime import UTC, date, datetime

import pytest

import godraw.timer
from godraw.records import split_by_day
from godraw.timer import (
    CHOICE_MS,
    UNDO_MS,
    Moment,
    SavingError,
    State,
    Timer,
    system_clock,
)

SECOND = 1000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE


def ms(*args):
    return round(datetime(*args, tzinfo=UTC).timestamp() * 1000)


START = ms(2026, 11, 28, 10)


class FakeClock:
    """Time that only passes when told to."""

    def __init__(self, wall=START):
        self.wall = wall
        self.awake = 123_456

    def __call__(self):
        return Moment(self.wall, self.awake)

    def run(self, duration):
        self.wall += duration
        self.awake += duration

    def sleep(self, duration):
        self.wall += duration

    def adjust(self, difference):
        """Change the system time, like a user or time server would."""
        self.wall += difference


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def timer(clock):
    return Timer(clock)


class Saver:
    def __init__(self):
        self.saved = []
        self.error = None

    def __call__(self, segments):
        if self.error:
            raise self.error
        self.saved.append(segments)


@pytest.fixture
def saver():
    return Saver()


def per_day(segments):
    days = Counter()
    for segment in segments:
        for day, start, end in split_by_day(*segment, UTC):
            days[day] += end - start
    return days


def per_day_and_label(segments):
    times = Counter()
    for segment_start, segment_end, *label in segments:
        for day, start, end in split_by_day(segment_start, segment_end, UTC):
            times[day, *label] += end - start
    return times


def work(timer, clock, duration):
    """Let time pass with regular updates, like the running app."""
    while duration > 0:
        step = min(duration, SECOND)
        clock.run(step)
        timer.update()
        duration -= step


def test_new_timer_is_idle(timer, clock):
    clock.run(HOUR)
    assert timer.state == State.IDLE
    assert timer.elapsed_ms() == 0
    assert timer.segments == ()


def test_time_is_only_counted_while_running(timer, clock):
    timer.start()
    assert timer.state == State.RUNNING
    clock.run(10 * MINUTE)
    assert timer.elapsed_ms() == 10 * MINUTE
    timer.pause()
    assert timer.state == State.PAUSED
    clock.run(HOUR)
    assert timer.elapsed_ms() == 10 * MINUTE
    timer.start()
    assert timer.state == State.RUNNING
    clock.run(5 * MINUTE)
    assert timer.elapsed_ms() == 15 * MINUTE
    timer.pause()
    second = START + 70 * MINUTE
    assert timer.segments == (
        (START, START + 10 * MINUTE),
        (second, second + 5 * MINUTE),
    )


def test_starting_or_pausing_twice_changes_nothing(timer, clock):
    timer.pause()
    assert timer.state == State.IDLE
    timer.start()
    clock.run(MINUTE)
    timer.start()
    clock.run(MINUTE)
    assert timer.elapsed_ms() == 2 * MINUTE
    timer.pause()
    clock.run(MINUTE)
    timer.pause()
    assert timer.segments == ((START, START + 2 * MINUTE),)


def test_pausing_at_once_leaves_no_time(timer):
    timer.start()
    timer.pause()
    assert timer.state == State.IDLE
    assert timer.segments == ()


def test_regular_updates_do_not_split_the_time(timer, clock):
    timer.start()
    work(timer, clock, HOUR + 1)
    assert timer.elapsed_ms() == HOUR + 1
    timer.pause()
    assert timer.segments == ((START, START + HOUR + 1),)


def test_updating_a_stopped_timer_changes_nothing(timer, clock):
    timer.update()
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    clock.sleep(HOUR)
    timer.update()
    assert timer.segments == ((START, START + MINUTE),)
    assert timer.state == State.PAUSED


def test_sleep_is_not_counted_and_the_rest_gets_its_real_date(clock, timer):
    clock.wall = ms(2026, 11, 28, 23)
    timer.start()
    work(timer, clock, 10 * MINUTE)
    clock.sleep(ms(2026, 11, 29, 8) - clock.wall)
    work(timer, clock, 30 * MINUTE)
    assert timer.elapsed_ms() == 40 * MINUTE
    timer.pause()
    assert timer.segments == (
        (ms(2026, 11, 28, 23), ms(2026, 11, 28, 23, 10)),
        (ms(2026, 11, 29, 8), ms(2026, 11, 29, 8, 30)),
    )


def test_every_sleep_is_left_out(timer, clock):
    timer.start()
    for _ in range(3):
        work(timer, clock, MINUTE)
        clock.sleep(HOUR)
    work(timer, clock, MINUTE)
    timer.pause()
    starts = [START + index * (HOUR + MINUTE) for index in range(4)]
    assert timer.segments == tuple((start, start + MINUTE) for start in starts)


@pytest.mark.parametrize("action", ["pause", "finish", "snapshot", "set_label"])
@pytest.mark.parametrize(
    ("change", "difference"),
    [("sleep", 9 * HOUR), ("adjust", 9 * HOUR), ("adjust", -30 * HOUR)],
)
def test_changes_are_noticed_without_an_update_after_them(
    timer, clock, saver, action, change, difference
):
    start = clock.wall = ms(2026, 11, 28, 23)
    timer.start()
    work(timer, clock, 10 * MINUTE)
    getattr(clock, change)(difference)
    second = clock.wall
    clock.run(500)
    if action == "pause":
        timer.pause()
        segments = timer.segments
    elif action == "snapshot":
        segments = timer.snapshot()
    elif action == "set_label":
        timer.set_label(("A",))
        segments = timer.segments
    else:
        assert timer.finish(saver)
        (segments,) = saver.saved
    assert segments == ((start, start + 10 * MINUTE), (second, second + 500))
    other_day = date(2026, 11, 29 if difference > 0 else 27)
    assert per_day(segments) == {date(2026, 11, 28): 10 * MINUTE, other_day: 500}


def test_displayed_time_never_includes_sleep(timer, clock):
    timer.start()
    clock.run(MINUTE)
    clock.sleep(HOUR)
    assert timer.elapsed_ms() == MINUTE
    timer.update()
    assert timer.elapsed_ms() == MINUTE


def test_time_around_sleep_that_cannot_be_placed_counts_after_waking_up(timer, clock):
    timer.start()
    work(timer, clock, MINUTE)
    clock.run(300)
    clock.sleep(HOUR)
    clock.run(400)
    timer.update()
    woke_up = clock.wall - 700
    timer.pause()
    assert timer.segments == ((START, START + MINUTE), (woke_up, woke_up + 700))


def test_sleep_just_after_midnight_moves_less_than_one_update(clock, timer):
    midnight = ms(2026, 11, 29)
    clock.wall = midnight - MINUTE
    timer.start()
    work(timer, clock, MINUTE + 2 * SECOND)
    clock.run(900)
    clock.sleep(30 * HOUR)
    work(timer, clock, MINUTE)
    timer.pause()
    assert per_day(timer.segments) == {
        date(2026, 11, 28): MINUTE,
        date(2026, 11, 29): 2 * SECOND,
        date(2026, 11, 30): MINUTE + 900,
    }


@pytest.mark.parametrize(
    "difference", [-30 * HOUR, -HOUR, -2 * SECOND, 2 * SECOND, HOUR, 30 * HOUR]
)
def test_changing_the_system_time_does_not_change_the_total(timer, clock, difference):
    timer.start()
    work(timer, clock, 10 * MINUTE)
    clock.adjust(difference)
    work(timer, clock, 5 * MINUTE)
    assert timer.elapsed_ms() == 15 * MINUTE
    timer.pause()
    # The rest uses the new system time.
    second = START + 10 * MINUTE + difference
    assert timer.segments == (
        (START, START + 10 * MINUTE),
        (second, second + 5 * MINUTE),
    )


def test_changing_the_system_time_during_sleep_uses_the_new_time(timer, clock):
    timer.start()
    work(timer, clock, 10 * MINUTE)
    clock.sleep(HOUR)
    clock.adjust(-3 * HOUR)
    work(timer, clock, 5 * MINUTE)
    timer.pause()
    second = START + 10 * MINUTE - 2 * HOUR
    assert timer.segments == (
        (START, START + 10 * MINUTE),
        (second, second + 5 * MINUTE),
    )


def test_changing_the_system_time_while_paused_is_harmless(timer, clock):
    timer.start()
    work(timer, clock, MINUTE)
    timer.pause()
    clock.adjust(-HOUR)
    timer.start()
    work(timer, clock, MINUTE)
    timer.pause()
    second = START + MINUTE - HOUR
    assert timer.segments == ((START, START + MINUTE), (second, second + MINUTE))


def test_small_corrections_do_not_split_until_they_add_up(timer, clock):
    timer.start()
    work(timer, clock, MINUTE)
    for _ in range(9):
        clock.adjust(100)
        work(timer, clock, MINUTE)
    assert len(timer.segments) == 0
    clock.adjust(100)
    timer.update()
    assert timer.segments == ((START, START + 10 * MINUTE),)
    work(timer, clock, MINUTE)
    timer.pause()
    second = START + 10 * MINUTE + SECOND
    assert timer.segments[1:] == ((second, second + MINUTE),)


def test_finish_saves_everything_and_resets(timer, clock, saver):
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    clock.run(MINUTE)
    timer.start()
    clock.run(MINUTE)
    assert timer.finish(saver)
    second = START + 2 * MINUTE
    assert saver.saved == [((START, START + MINUTE), (second, second + MINUTE))]
    assert timer.state == State.IDLE
    assert timer.elapsed_ms() == 0
    assert timer.segments == ()


def test_finish_works_while_paused(timer, clock, saver):
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    clock.run(HOUR)
    assert timer.finish(saver)
    assert saver.saved == [((START, START + MINUTE),)]


def test_finishing_twice_saves_once(timer, clock, saver):
    timer.start()
    clock.run(MINUTE)
    assert timer.finish(saver)
    clock.run(MINUTE)
    assert not timer.finish(saver)
    assert len(saver.saved) == 1


def test_there_is_nothing_to_finish_without_any_time(timer, saver):
    assert not timer.finish(saver)
    timer.start()
    assert not timer.finish(saver)
    assert timer.state == State.IDLE
    assert saver.saved == []


def test_timer_starts_from_zero_after_finishing(timer, clock, saver):
    timer.start()
    clock.run(MINUTE)
    timer.finish(saver)
    clock.run(HOUR)
    timer.start()
    clock.run(2 * MINUTE)
    timer.finish(saver)
    second = START + MINUTE + HOUR
    assert saver.saved[1] == ((second, second + 2 * MINUTE),)


def test_failed_save_keeps_the_time_paused_for_another_try(timer, clock, saver):
    timer.start()
    clock.run(10 * MINUTE)
    saver.error = OSError("disk full")
    for _ in range(2):
        with pytest.raises(OSError, match="disk full"):
            timer.finish(saver)
        assert timer.state == State.PAUSED
        assert timer.elapsed_ms() == 10 * MINUTE
        clock.run(HOUR)

    saver.error = None
    assert timer.finish(saver)
    assert saver.saved == [((START, START + 10 * MINUTE),)]
    assert timer.state == State.IDLE


def test_timer_can_continue_after_a_failed_save(timer, clock, saver):
    timer.start()
    clock.run(MINUTE)
    saver.error = OSError()
    with pytest.raises(OSError):
        timer.finish(saver)
    timer.start()
    clock.run(MINUTE)
    saver.error = None
    assert timer.finish(saver)
    assert per_day(saver.saved[0]).total() == 2 * MINUTE


def test_time_spent_saving_is_not_counted(timer, clock):
    def slow_save(segments):
        clock.run(5 * SECOND)
        raise OSError

    timer.start()
    clock.run(MINUTE)
    with pytest.raises(OSError):
        timer.finish(slow_save)
    assert timer.elapsed_ms() == MINUTE


@pytest.mark.parametrize("save_fails", [False, True])
@pytest.mark.parametrize(
    "action",
    ["start", "pause", "finish", "reset", "undo_reset", "set_label", "choose_label"],
)
def test_timer_refuses_to_be_used_while_saving(
    timer, clock, saver, action, save_fails
):
    # Saving can take seconds, and the user may press buttons meanwhile.
    expected = ((START, START + 10 * MINUTE),)
    saved = []

    def save(segments):
        saved.append(segments)
        with pytest.raises(SavingError):
            if action == "finish":
                timer.finish(saver)
            elif action in ("set_label", "choose_label"):
                getattr(timer, action)(("A",))
            else:
                getattr(timer, action)()
        clock.run(5 * MINUTE)
        timer.update()
        assert timer.label == ()
        assert timer.state == State.SAVING
        assert timer.elapsed_ms() == 10 * MINUTE
        assert timer.segments == expected
        if save_fails:
            raise OSError("disk full")

    timer.start()
    clock.run(10 * MINUTE)
    if save_fails:
        with pytest.raises(OSError, match="disk full"):
            timer.finish(save)
        assert timer.state == State.PAUSED
        assert timer.elapsed_ms() == 10 * MINUTE
        assert timer.segments == expected
    else:
        assert timer.finish(save)
        assert timer.state == State.IDLE
        assert timer.elapsed_ms() == 0
        assert timer.segments == ()
    assert saved == [expected]
    assert saver.saved == []


# KeyboardInterrupt is not an Exception.
@pytest.mark.parametrize("error", [None, OSError, KeyboardInterrupt])
def test_timer_can_be_used_again_after_saving(timer, clock, saver, error):
    timer.start()
    clock.run(10 * MINUTE)
    if error:
        saver.error = error()
        with pytest.raises(error):
            timer.finish(saver)
        saver.error = None
        assert timer.state == State.PAUSED
        kept = 10 * MINUTE
    else:
        assert timer.finish(saver)
        assert timer.state == State.IDLE
        kept = 0

    timer.start()
    assert timer.state == State.RUNNING
    clock.run(MINUTE)
    timer.pause()
    assert timer.state == State.PAUSED
    assert timer.finish(saver)
    assert per_day(saver.saved[-1]).total() == kept + MINUTE
    assert timer.state == State.IDLE
    assert not timer.finish(saver)


def test_reset_can_be_undone_exactly(timer, clock):
    timer.start()
    work(timer, clock, 10 * MINUTE)
    clock.sleep(HOUR)
    work(timer, clock, MINUTE)
    timer.pause()
    before = timer.segments
    assert len(before) == 2

    assert timer.reset()
    assert timer.state == State.IDLE
    assert timer.elapsed_ms() == 0
    assert timer.segments == ()
    assert timer.can_undo_reset()

    assert timer.undo_reset()
    assert timer.state == State.PAUSED
    assert timer.segments == before
    assert not timer.can_undo_reset()


def test_undoing_a_reset_while_running_leaves_the_timer_paused(timer, clock, saver):
    clock.wall = ms(2026, 11, 28, 23, 50)
    timer.start()
    work(timer, clock, 10 * MINUTE - SECOND)
    assert timer.reset()
    clock.run(5 * SECOND)
    assert timer.undo_reset()
    assert timer.state == State.PAUSED
    clock.run(HOUR)
    assert timer.elapsed_ms() == 10 * MINUTE - SECOND

    # The time until it is started again is not counted, on either day.
    timer.start()
    work(timer, clock, MINUTE)
    assert timer.finish(saver)
    assert per_day(saver.saved[0]) == {
        date(2026, 11, 28): 10 * MINUTE - SECOND,
        date(2026, 11, 29): MINUTE,
    }


@pytest.mark.parametrize(
    ("change", "difference"),
    [("sleep", 9 * HOUR), ("adjust", 9 * HOUR), ("adjust", -30 * HOUR)],
)
def test_reset_notices_changes_without_an_update_after_them(
    timer, clock, change, difference
):
    timer.start()
    work(timer, clock, 10 * MINUTE)
    getattr(clock, change)(difference)
    second = clock.wall
    clock.run(500)
    timer.reset()
    timer.undo_reset()
    assert timer.segments == ((START, START + 10 * MINUTE), (second, second + 500))


def test_resetting_without_any_time_offers_no_undo(timer):
    assert not timer.reset()
    assert not timer.can_undo_reset()
    assert not timer.undo_reset()
    timer.start()
    assert not timer.reset()
    assert timer.state == State.IDLE
    assert not timer.can_undo_reset()
    assert not timer.undo_reset()
    assert timer.state == State.IDLE


def test_a_reset_can_only_be_undone_once(timer, clock):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    assert timer.undo_reset()
    for _ in range(2):
        assert not timer.undo_reset()
        assert timer.segments == ((START, START + MINUTE),)


def test_only_the_last_reset_can_be_undone(timer, clock):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    timer.start()
    clock.run(2 * MINUTE)
    timer.reset()
    assert timer.undo_reset()
    assert timer.elapsed_ms() == 2 * MINUTE
    assert not timer.undo_reset()


def test_restored_time_can_be_reset_again(timer, clock):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    clock.run(UNDO_MS - 1)
    timer.undo_reset()
    assert timer.reset()
    assert timer.elapsed_ms() == 0
    # The second reset gets its full time to be undone.
    clock.run(UNDO_MS - 1)
    assert timer.undo_reset()
    assert timer.segments == ((START, START + MINUTE),)


@pytest.mark.parametrize("action", ["reset", "pause", "finish", "update"])
def test_actions_without_any_time_do_not_prevent_undo(timer, clock, saver, action):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    clock.run(UNDO_MS - 1)
    if action == "finish":
        assert not timer.finish(saver)
    else:
        assert not getattr(timer, action)()
    assert timer.can_undo_reset()
    # They do not give it more time either.
    clock.run(1)
    assert not timer.can_undo_reset()


def test_starting_after_a_reset_starts_from_zero_and_prevents_undo(timer, clock):
    timer.start()
    clock.run(10 * MINUTE)
    timer.reset()
    timer.start()
    assert not timer.can_undo_reset()
    clock.run(SECOND)
    assert not timer.undo_reset()
    assert timer.state == State.RUNNING
    assert timer.elapsed_ms() == SECOND
    timer.pause()
    assert not timer.undo_reset()
    second = START + 10 * MINUTE
    assert timer.segments == ((second, second + SECOND),)


@pytest.mark.parametrize(
    ("waited", "possible"),
    [(0, True), (UNDO_MS - 1, True), (UNDO_MS, False), (UNDO_MS + 1, False)],
)
def test_undo_expires(timer, clock, waited, possible):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    clock.run(waited)
    assert timer.can_undo_reset() == possible
    assert timer.undo_reset() == possible
    assert timer.elapsed_ms() == (MINUTE if possible else 0)
    assert timer.state == (State.PAUSED if possible else State.IDLE)


@pytest.mark.parametrize(
    ("change", "difference"),
    [("sleep", 30 * HOUR), ("adjust", 30 * HOUR), ("adjust", -30 * HOUR)],
)
def test_only_awake_time_counts_until_undo_expires(timer, clock, change, difference):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    clock.run(UNDO_MS - 1)
    getattr(clock, change)(difference)
    assert timer.can_undo_reset()
    clock.run(1)
    assert not timer.can_undo_reset()
    assert not timer.undo_reset()


@pytest.mark.parametrize("action", ["start", "reset", "undo_reset", "can_undo_reset"])
def test_undo_is_still_possible_if_the_clock_cannot_be_read(clock, action):
    working = True

    def unreliable():
        if not working:
            raise OSError("no clock")
        return clock()

    timer = Timer(unreliable)
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    working = False
    with pytest.raises(OSError, match="no clock"):
        getattr(timer, action)()
    working = True
    assert timer.state == State.IDLE
    assert timer.undo_reset()
    assert timer.segments == ((START, START + MINUTE),)


@pytest.mark.parametrize(
    ("action", "paused"),
    [
        ("start", True),
        ("pause", False),
        ("update", False),
        ("snapshot", False),
        ("finish", False),
        ("reset", False),
        ("reset", True),
        ("set_label", False),
    ],
)
def test_nothing_changes_if_the_clock_cannot_be_read(clock, saver, action, paused):
    working = True

    def unreliable():
        if not working:
            raise OSError("no clock")
        return clock()

    timer = Timer(unreliable)
    timer.set_label(("A",))
    timer.start()
    clock.run(MINUTE)
    if paused:
        timer.pause()
    state, elapsed, segments = timer.state, timer.elapsed_ms(), timer.segments
    working = False
    with pytest.raises(OSError, match="no clock"):
        if action == "finish":
            timer.finish(saver)
        elif action == "set_label":
            timer.set_label(("B",))
        else:
            getattr(timer, action)()
    working = True
    assert (timer.state, timer.elapsed_ms(), timer.segments) == (
        state,
        elapsed,
        segments,
    )
    assert timer.label == ("A",)
    assert not timer.can_undo_reset()
    assert saver.saved == []


@pytest.mark.parametrize("paused", [False, True])
@pytest.mark.parametrize("reads", [0, 1, 2])
def test_reset_never_loses_time_if_the_clock_fails_halfway(clock, reads, paused):
    reads_left = 100

    def unreliable():
        nonlocal reads_left
        if not reads_left:
            raise OSError("no clock")
        reads_left -= 1
        return clock()

    timer = Timer(unreliable)
    timer.start()
    clock.run(MINUTE)
    if paused:
        timer.pause()
    reads_left = reads
    try:
        timer.reset()
    except OSError:
        pass
    reads_left = 100
    timer.undo_reset()
    assert timer.elapsed_ms() == MINUTE


def test_snapshot_includes_the_running_segment_without_stopping(timer, clock):
    assert timer.snapshot() == ()
    timer.start()
    assert timer.snapshot() == ()
    clock.run(MINUTE)
    for _ in range(2):
        assert timer.snapshot() == ((START, START + MINUTE),)
        assert timer.segments == ()
        assert timer.state == State.RUNNING
    clock.run(MINUTE)
    timer.pause()
    first = (START, START + 2 * MINUTE)
    assert timer.snapshot() == timer.segments == (first,)
    clock.run(MINUTE)
    timer.start()
    clock.run(MINUTE)
    second = START + 3 * MINUTE
    assert timer.snapshot() == (first, (second, second + MINUTE))


@pytest.mark.parametrize("action", ["snapshot", "set_label"])
def test_clock_is_read_only_once(clock, action):
    # Otherwise, sleep between two reads could be missed.
    reads = 0

    def counting():
        nonlocal reads
        reads += 1
        return clock()

    timer = Timer(counting)
    timer.start()
    clock.run(MINUTE)
    reads = 0
    if action == "snapshot":
        timer.snapshot()
    else:
        timer.set_label(("A",))
    assert reads == 1


def test_snapshot_is_empty_after_a_reset_and_full_again_after_undo(timer, clock):
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    # So a crash confirms the reset, like exiting does.
    assert timer.snapshot() == ()
    timer.undo_reset()
    assert timer.snapshot() == ((START, START + MINUTE),)


def test_restored_timer_is_paused_and_can_continue(clock, saver):
    segments = ((START, START + MINUTE), (START - HOUR, START - HOUR + SECOND))
    # A restart of the computer also restarts the awake clock.
    clock.wall += 30 * HOUR
    clock.awake = 5
    loaded = list(segments)
    timer = Timer(clock, loaded)
    assert timer.state == State.PAUSED
    assert timer.segments == timer.snapshot() == segments
    assert not timer.can_undo_reset()
    clock.run(HOUR)
    assert timer.elapsed_ms() == MINUTE + SECOND

    third = clock.wall
    timer.start()
    clock.run(MINUTE)
    assert timer.finish(saver)
    assert saver.saved == [(*segments, (third, third + MINUTE))]
    assert loaded == list(segments)


def test_new_label_is_only_used_from_then_on(timer, clock):
    assert timer.label == ()
    timer.start()
    clock.run(MINUTE)
    timer.set_label(("A", "B"))
    assert timer.label == ("A", "B")
    assert timer.state == State.RUNNING
    assert timer.elapsed_ms() == MINUTE
    first = (START, START + MINUTE)
    assert timer.segments == (first,)

    clock.run(SECOND)
    second = (START + MINUTE, START + MINUTE + SECOND, "A", "B")
    assert timer.snapshot() == (first, second)
    timer.set_label(("C",))
    clock.run(HOUR)
    timer.pause()
    third = (second[1], second[1] + HOUR, "C")
    assert timer.segments == (first, second, third)
    assert timer.elapsed_ms() == MINUTE + SECOND + HOUR


def test_label_can_be_changed_while_the_timer_is_not_running(timer, clock):
    timer.set_label(("A",))
    assert timer.state == State.IDLE
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    clock.run(HOUR)
    for label in (("B",), ("C",)):
        timer.set_label(label)
        assert timer.state == State.PAUSED
        assert timer.segments == ((START, START + MINUTE, "A"),)
    timer.start()
    second = clock.wall
    clock.run(SECOND)
    timer.pause()
    assert timer.segments == (
        (START, START + MINUTE, "A"),
        (second, second + SECOND, "C"),
    )


def test_time_is_only_split_if_the_label_changes_and_never_into_nothing(
    timer, clock
):
    timer.set_label(("A",))
    timer.start()
    timer.set_label(("B",))
    clock.run(MINUTE)
    timer.set_label(("B",))
    clock.run(MINUTE)
    for label in (("C",), (), ("D",)):
        timer.set_label(label)
    middle = START + 2 * MINUTE
    assert timer.segments == ((START, middle, "B"),)
    clock.run(MINUTE)
    timer.pause()
    assert timer.segments == (
        (START, middle, "B"),
        (middle, middle + MINUTE, "D"),
    )


def test_both_parts_keep_the_label_if_sleep_splits_the_time(timer, clock):
    timer.set_label(("A",))
    timer.start()
    work(timer, clock, MINUTE)
    clock.sleep(HOUR)
    woke_up = clock.wall
    work(timer, clock, SECOND)
    timer.pause()
    assert timer.segments == (
        (START, START + MINUTE, "A"),
        (woke_up, woke_up + SECOND, "A"),
    )


@pytest.mark.parametrize("no_label", [(), ("", "")])
def test_label_is_removed_once_the_time_is_finished(clock, saver, no_label):
    timer = Timer(clock, no_label=no_label)
    assert timer.label == no_label
    timer.set_label(("A", "B"))
    # Nothing was saved, so the label is still needed.
    assert not timer.finish(saver)
    assert timer.label == ("A", "B")
    timer.start()
    clock.run(MINUTE)
    saver.error = OSError()
    with pytest.raises(OSError):
        timer.finish(saver)
    assert timer.label == ("A", "B")

    saver.error = None
    assert timer.finish(saver)
    assert saver.saved == [((START, START + MINUTE, "A", "B"),)]
    assert timer.label == no_label
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    second = START + MINUTE
    assert timer.segments == ((second, second + MINUTE, *no_label),)


@pytest.mark.parametrize("no_label", [(), ("", "")])
@pytest.mark.parametrize("started", [False, True])
def test_reset_removes_the_label_even_without_any_time(clock, no_label, started):
    timer = Timer(clock, no_label=no_label)
    timer.set_label(("A", "B"))
    if started:
        timer.start()
    assert not timer.reset()
    assert timer.state == State.IDLE
    assert timer.label == no_label
    assert not timer.can_undo_reset()


def test_undo_restores_the_label_and_those_of_the_time(timer, clock):
    timer.set_label(("A",))
    timer.start()
    clock.run(MINUTE)
    timer.set_label(("B",))
    clock.run(MINUTE)
    assert timer.reset()
    assert timer.label == ()

    # Neither a new label nor another reset without any time matters.
    timer.set_label(("C",))
    assert not timer.reset()
    timer.set_label(("D",))
    assert timer.undo_reset()
    assert timer.label == ("B",)
    middle = START + MINUTE
    assert timer.segments == (
        (START, middle, "A"),
        (middle, middle + MINUTE, "B"),
    )


@pytest.mark.parametrize("started", [False, True])
def test_label_does_not_change_if_undo_is_not_possible(timer, clock, started):
    timer.set_label(("A",))
    timer.start()
    clock.run(MINUTE)
    timer.reset()
    timer.set_label(("B",))
    if started:
        timer.start()
    else:
        clock.run(UNDO_MS)
    assert not timer.undo_reset()
    assert timer.label == ("B",)


def test_restored_time_keeps_its_labels_but_new_time_has_none(clock, saver):
    restored = ((START - HOUR, START - MINUTE, "A", "B"), (START - 5, START, "", "C"))
    timer = Timer(clock, restored, no_label=("", ""))
    assert timer.label == ("", "")
    assert timer.segments == timer.snapshot() == restored
    assert timer.elapsed_ms() == HOUR - MINUTE + 5
    timer.start()
    clock.run(MINUTE)
    assert timer.finish(saver)
    assert saver.saved == [(*restored, (START, START + MINUTE, "", ""))]


@pytest.fixture
def labelled(clock):
    """Like the timer of a session, with a category and a step."""
    return Timer(clock, no_label=("", ""))


@pytest.mark.parametrize("paused", [False, True])
def test_first_choice_is_also_used_for_all_earlier_time(labelled, clock, paused):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    clock.run(HOUR)
    second = clock.wall
    timer.start()
    clock.run(SECOND)
    if paused:
        timer.pause()
    state = timer.state
    timer.choose_label(("A", "x"))
    assert timer.label == ("A", "x")
    assert timer.state == state
    first = (START, START + MINUTE, "A", "x")
    assert timer.snapshot() == (first, (second, second + SECOND, "A", "x"))
    assert timer.elapsed_ms() == MINUTE + SECOND

    # It is not split, because all of it has the same label.
    if not paused:
        clock.run(HOUR)
        assert timer.snapshot() == (first, (second, clock.wall, "A", "x"))


@pytest.mark.parametrize(
    "labels",
    [
        [("A", "")],
        [("", "x")],
        [("A", "x")],
        [("A", ""), ("", "")],
        [("", ""), ("A", "")],
        [("", ""), ("", "x"), ("", "")],
    ],
)
@pytest.mark.parametrize("paused", [False, True])
def test_choice_is_only_used_from_then_on_if_anything_was_selected_before(
    labelled, clock, labels, paused
):
    timer = labelled
    timer.start()
    for label in labels:
        timer.set_label(label)
        clock.run(MINUTE)
    if paused:
        timer.pause()
    before = timer.snapshot()
    assert len(before) == len(labels)
    for label in (("B", "y"), ("", ""), ("C", "y")):
        timer.choose_label(label)
        assert timer.label == label
        assert timer.snapshot() == before
    timer.start()
    start = clock.wall
    clock.run(SECOND)
    assert timer.snapshot() == (*before, (start, clock.wall, "C", "y"))


def test_choices_soon_after_the_first_are_also_used_for_all_time(labelled, clock):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    for label, wait in (
        (("A", ""), 0),
        (("A", "x"), SECOND),
        (("B", "x"), SECOND),
        (("B", "y"), CHOICE_MS - 2 * SECOND - 1),
    ):
        clock.run(wait)
        timer.choose_label(label)
        assert timer.snapshot() == ((START, clock.wall, *label),)

    # Only the first one counts, so this was not extended.
    clock.run(1)
    change = clock.wall
    timer.choose_label(("C", "y"))
    clock.run(SECOND)
    assert timer.snapshot() == (
        (START, change, "B", "y"),
        (change, clock.wall, "C", "y"),
    )


def test_choices_also_count_soon_after_the_first_while_paused(labelled, clock):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.pause()
    timer.choose_label(("A", ""))
    clock.run(SECOND)
    timer.choose_label(("A", "x"))
    assert timer.snapshot() == ((START, START + MINUTE, "A", "x"),)
    timer.start()
    second = clock.wall
    clock.run(SECOND)
    timer.choose_label(("B", "x"))
    first = (START, START + MINUTE, "B", "x")
    assert timer.snapshot() == (first, (second, clock.wall, "B", "x"))
    clock.run(CHOICE_MS - 2 * SECOND)
    timer.choose_label(("C", "x"))
    assert timer.snapshot() == (first, (second, clock.wall, "B", "x"))


def test_cancelled_choice_does_not_count_as_the_first(labelled, clock):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.choose_label(("A", "x"))
    clock.run(CHOICE_MS - 1)
    timer.choose_label(("", ""))
    assert timer.snapshot() == ((START, clock.wall, "", ""),)
    clock.run(HOUR)
    for label in (("B", ""), ("B", "x")):
        timer.choose_label(label)
        assert timer.snapshot() == ((START, clock.wall, *label),)
        clock.run(CHOICE_MS - 1)


def test_cancelling_later_does_not_change_earlier_time(labelled, clock):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.choose_label(("A", ""))
    clock.run(CHOICE_MS)
    first = (START, clock.wall, "A", "")
    timer.choose_label(("", ""))
    assert timer.snapshot() == (first,)
    clock.run(SECOND)
    second = (first[1], clock.wall, "", "")
    timer.choose_label(("B", "x"))
    assert timer.snapshot() == (first, second)


@pytest.mark.parametrize("difference", [-HOUR, HOUR])
@pytest.mark.parametrize("sleep", [False, True])
def test_only_awake_time_decides_what_is_soon(labelled, clock, difference, sleep):
    timer = labelled
    timer.start()
    work(timer, clock, MINUTE)
    timer.choose_label(("A", ""))
    if sleep:
        clock.sleep(abs(difference))
    else:
        clock.adjust(difference)
    clock.run(CHOICE_MS - 1)
    timer.choose_label(("B", "x"))
    total = MINUTE + CHOICE_MS - 1
    assert timer.elapsed_ms() == total
    segments = timer.snapshot()
    assert {segment[2:] for segment in segments} == {("B", "x")}
    assert sum(end - start for start, end, *_ in segments) == total
    clock.run(1)
    timer.choose_label(("C", ""))
    assert {segment[2:] for segment in timer.snapshot()} == {("B", "x")}


def test_choice_without_any_time_is_only_used_from_then_on(labelled, clock):
    timer = labelled
    timer.choose_label(("A", ""))
    timer.start()
    timer.choose_label(("B", ""))
    clock.run(SECOND)
    timer.choose_label(("B", "x"))
    clock.run(SECOND)
    middle = START + SECOND
    assert timer.snapshot() == (
        (START, middle, "B", ""),
        (middle, clock.wall, "B", "x"),
    )


def test_set_label_never_changes_earlier_time(labelled, clock):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.choose_label(("A", "x"))
    clock.run(SECOND)
    first = (START, clock.wall, "A", "x")
    # For example, because the category was renamed. The next choice does not
    # belong to the first one any more.
    timer.set_label(("", "x"))
    assert timer.snapshot() == (first,)
    clock.run(SECOND)
    second = (first[1], clock.wall, "", "x")
    timer.choose_label(("B", "x"))
    assert timer.snapshot() == (first, second)


@pytest.mark.parametrize("action", ["finish", "reset"])
def test_choices_for_new_time_do_not_belong_to_the_earlier_first_one(
    labelled, clock, saver, action
):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.choose_label(("A", "x"))
    clock.run(SECOND)
    assert timer.finish(saver) if action == "finish" else timer.reset()
    start = clock.wall
    timer.choose_label(("B", ""))
    timer.start()
    clock.run(SECOND)
    timer.choose_label(("C", ""))
    clock.run(SECOND)
    assert timer.snapshot() == (
        (start, start + SECOND, "B", ""),
        (start + SECOND, clock.wall, "C", ""),
    )
    if action == "finish":
        assert saver.saved == [((START, start, "A", "x"),)]


@pytest.mark.parametrize("chosen", [False, True])
@pytest.mark.parametrize("between", [False, True])
def test_undo_restores_the_time_and_then_only_a_first_choice_changes_it(
    labelled, clock, chosen, between
):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    if chosen:
        timer.choose_label(("A", "x"))
    assert timer.reset()
    if between:
        # There is no time that it could change.
        timer.choose_label(("B", ""))
    assert timer.undo_reset()
    label = ("A", "x") if chosen else ("", "")
    assert timer.label == label
    assert timer.snapshot() == ((START, START + MINUTE, *label),)
    timer.choose_label(("C", "y"))
    label = ("A", "x") if chosen else ("C", "y")
    assert timer.snapshot() == ((START, START + MINUTE, *label),)


def test_choice_can_still_be_changed_if_finishing_failed(labelled, clock, saver):
    timer = labelled
    timer.start()
    clock.run(MINUTE)
    timer.choose_label(("A", ""))
    saver.error = OSError()
    with pytest.raises(OSError):
        timer.finish(saver)
    saver.error = None
    timer.choose_label(("A", "x"))
    assert timer.finish(saver)
    assert saver.saved == [((START, START + MINUTE, "A", "x"),)]


@pytest.mark.parametrize("label", [("", ""), ("", "x"), ("A", "")])
def test_first_choice_is_also_used_for_restored_time(clock, label):
    restored = ((START - HOUR, START - MINUTE, "", ""), (START - 5, START, *label))
    timer = Timer(clock, restored, no_label=("", ""))
    timer.choose_label(("B", "y"))
    assert timer.snapshot() == tuple(
        (start, end, *(("B", "y") if label == ("", "") else old))
        for start, end, *old in restored
    )


@pytest.mark.parametrize("time", ["none", "running", "paused"])
@pytest.mark.parametrize("chosen", ["no", "soon before", "long before"])
def test_nothing_changes_if_the_clock_fails_during_a_choice(time, chosen):
    class UnreliableClock(FakeClock):
        reads_left = 1000

        def __call__(self):
            if not self.reads_left:
                raise OSError("no clock")
            self.reads_left -= 1
            return super().__call__()

    # The last one has enough reads for the choice.
    for reads in range(4):
        clock = UnreliableClock()
        timer = Timer(clock, no_label=("", ""))
        if time != "none":
            timer.start()
            clock.run(MINUTE)
        if chosen != "no":
            timer.choose_label(("A", "x"))
            clock.run(SECOND if chosen == "soon before" else CHOICE_MS)
        if time == "paused":
            timer.pause()
        before = timer.label, timer.snapshot()
        clock.reads_left = reads
        try:
            timer.choose_label(("B", "y"))
        except OSError:
            assert reads < 3
            clock.reads_left = 1000
            assert (timer.label, timer.snapshot()) == before
            timer.choose_label(("B", "y"))
        clock.reads_left = 1000
        assert timer.label == ("B", "y")
        labels = {segment[2:] for segment in timer.snapshot()}
        if time != "none":
            assert (("B", "y") in labels) == (chosen != "long before")


def test_system_clock_moves_with_real_time():
    before = system_clock()
    assert abs(before.wall - time.time() * 1000) < 1000
    time.sleep(0.2)
    after = system_clock()
    assert 150 <= after.awake - before.awake <= 2000
    assert before.awake > 0


def test_system_clock_failure_is_reported(monkeypatch):
    class Broken:
        @staticmethod
        def QueryUnbiasedInterruptTime(_):
            ctypes.set_last_error(5)
            return 0

    monkeypatch.setattr(godraw.timer, "_kernel32", Broken)
    with pytest.raises(OSError) as error:
        system_clock()
    assert error.value.winerror == 5


@pytest.mark.parametrize("seed", range(40))
def test_random_use_matches_a_separate_calculation(seed, saver):
    rng = random.Random(seed)
    clock = FakeClock(START + rng.randrange(48 * HOUR))
    timer = Timer(clock)
    expected = Counter()
    sessions = []
    running = False
    label = reset_label = ()
    reset_time = None
    undo_until = choice_until = 0

    for _ in range(300):
        action = rng.choice(
            ["work"] * 4
            + ["sleep", "adjust", "start", "start", "pause", "finish"]
            + ["reset", "undo", "undo", "restart", "label"]
            + ["choice", "choice", "choice"]
        )
        if action == "work":
            for _ in range(rng.randrange(1, 4)):
                duration = rng.choice(
                    [1, 999, UNDO_MS - 1, CHOICE_MS - 1, MINUTE, HOUR, 7 * HOUR]
                )
                if running:
                    end = clock.wall + duration
                    for day, start, stop in split_by_day(clock.wall, end, UTC):
                        expected[day, *label] += stop - start
                clock.run(duration)
                # Not always, because the actions must notice changes too.
                if rng.random() < 0.5:
                    timer.update()
        elif action in ("sleep", "adjust"):
            # Make sure the app was up to date, so the dates are exact. Any
            # next action must notice the change, so do not update after it.
            timer.update()
            if action == "sleep":
                clock.sleep(rng.randrange(SECOND, 40 * HOUR))
            else:
                clock.adjust(
                    rng.choice([-1, 1]) * rng.randrange(SECOND, 40 * HOUR)
                )
        elif action == "start":
            timer.start()
            running = True
            reset_time = None
        elif action == "pause":
            timer.pause()
            running = False
        elif action == "reset":
            assert timer.reset() == bool(expected.total())
            running = False
            if expected.total():
                reset_time = expected
                reset_label = label
                undo_until = clock.awake + UNDO_MS
                expected = Counter()
            label = ()
            choice_until = 0
        elif action == "undo":
            possible = reset_time is not None and clock.awake < undo_until
            assert timer.undo_reset() == possible
            if possible:
                expected = reset_time
                label = reset_label
                reset_time = None
        elif action == "label":
            label = rng.choice([(), ("A",), ("A", "B"), ("C",)])
            timer.set_label(label)
            choice_until = 0
        elif action == "choice":
            label = rng.choice([(), ("A",), ("A", "B"), ("C",)])
            if expected and all(old == [] for _, *old in expected):
                choice_until = clock.awake + CHOICE_MS
            if clock.awake < choice_until:
                days = Counter()
                for (day, *_), duration in expected.items():
                    days[day, *label] += duration
                expected = days
            timer.choose_label(label)
        elif action == "restart":
            segments = timer.snapshot()
            clock.run(rng.randrange(HOUR))
            clock.awake = rng.randrange(HOUR)
            timer = Timer(clock, segments)
            running = False
            label = ()
            reset_time = None
            choice_until = 0
        else:
            running = False
            saver.error = OSError() if rng.random() < 0.4 else None
            if saver.error and expected.total():
                with pytest.raises(OSError):
                    timer.finish(saver)
            else:
                assert timer.finish(saver) == bool(expected.total())
                if expected.total():
                    sessions.append(expected)
                    expected = Counter()
                    label = ()
                    choice_until = 0

        assert timer.label == label
        assert timer.can_undo_reset() == (
            reset_time is not None and clock.awake < undo_until
        )
        assert timer.elapsed_ms() == expected.total()
        if running:
            assert timer.state == State.RUNNING
        else:
            assert timer.state == (State.PAUSED if expected else State.IDLE)
            assert per_day_and_label(timer.segments) == expected
        assert all(start < end for start, end, *_ in timer.segments)

    assert [per_day_and_label(segments) for segments in saver.saved] == sessions
    assert sessions


@pytest.mark.parametrize("seed", range(20))
def test_random_changes_between_updates_never_change_the_total(seed):
    rng = random.Random(seed)
    clock = FakeClock()
    timer = Timer(clock)
    timer.start()
    total = 0
    for _ in range(500):
        action = rng.choice(["run", "run", "sleep", "adjust", "update"])
        if action == "run":
            duration = rng.randrange(2 * SECOND)
            clock.run(duration)
            total += duration
        elif action == "sleep":
            clock.sleep(rng.randrange(3 * SECOND))
        elif action == "adjust":
            clock.adjust(rng.randrange(-3 * SECOND, 3 * SECOND))
        else:
            timer.update()
        assert timer.elapsed_ms() == total
    timer.pause()
    assert all(start < end for start, end in timer.segments)
    assert sum(end - start for start, end in timer.segments) == total
