"""When the reminder of the focus mode (F2) is due."""

import pytest
from sessions import Clock

from godraw.session import DEFAULT_REMIND_MINUTES, MAX_DELAY_MS, Reminder

SECOND = 1000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def reminder(clock):
    """Reminds after 5 minutes. The time counts from the first tick."""
    reminder = Reminder(clock)
    reminder.set(True, 5)
    reminder.tick(False)
    return reminder


def wait(reminder, clock, duration, drawing=False, step=SECOND):
    for _ in range(duration // step):
        clock.run(step)
        reminder.tick(drawing)


def test_it_is_off_at_first(clock):
    reminder = Reminder(clock)
    assert reminder.idle_minutes == 0
    assert (reminder.enabled, reminder.minutes) == (False, DEFAULT_REMIND_MINUTES)
    assert DEFAULT_REMIND_MINUTES == 5
    wait(reminder, clock, HOUR)
    assert not reminder.due and reminder.idle_minutes == 0


def test_it_is_due_after_the_minutes_without_drawing(reminder, clock):
    assert not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due
    # Until something is done about it.
    wait(reminder, clock, HOUR)
    assert reminder.due


def test_ticks_can_be_irregular(reminder, clock):
    wait(reminder, clock, 294 * SECOND, step=7 * SECOND)
    assert not reminder.due
    wait(reminder, clock, 7 * SECOND, step=7 * SECOND)
    assert reminder.due


def test_drawing_starts_the_time_again(reminder, clock):
    wait(reminder, clock, 4 * MINUTE)
    wait(reminder, clock, SECOND, drawing=True)
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due
    # It also withdraws the reminder.
    wait(reminder, clock, SECOND, drawing=True)
    assert not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_it_is_never_due_while_drawing(reminder, clock):
    wait(reminder, clock, HOUR, drawing=True)
    assert not reminder.due


def test_it_comes_again_after_it_was_dismissed(reminder, clock):
    wait(reminder, clock, 5 * MINUTE)
    reminder.dismiss()
    assert not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due
    # Every time.
    wait(reminder, clock, 2 * MINUTE)
    reminder.dismiss()
    assert not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_dismissing_also_starts_the_time_again_before_it_is_due(reminder, clock):
    wait(reminder, clock, 3 * MINUTE)
    reminder.dismiss()
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_it_tells_the_whole_minutes_without_drawing(reminder, clock):
    assert reminder.idle_minutes == 0
    wait(reminder, clock, MINUTE - SECOND)
    assert reminder.idle_minutes == 0
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 1
    wait(reminder, clock, 4 * MINUTE - SECOND)
    assert reminder.idle_minutes == 4 and not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 5 and reminder.due
    # They go on while it is due.
    wait(reminder, clock, HOUR + 59 * SECOND)
    assert reminder.idle_minutes == 65 and reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 66


def test_dismissing_does_not_start_the_minutes_without_drawing_again(
    reminder, clock
):
    wait(reminder, clock, 5 * MINUTE)
    reminder.dismiss()
    assert reminder.idle_minutes == 5
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert reminder.idle_minutes == 9 and not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 10 and reminder.due
    # Also before it is due, and more than once.
    reminder.dismiss()
    wait(reminder, clock, 3 * MINUTE)
    reminder.dismiss()
    assert reminder.idle_minutes == 13
    wait(reminder, clock, 5 * MINUTE)
    assert reminder.idle_minutes == 18 and reminder.due


def test_drawing_starts_the_minutes_without_drawing_again(reminder, clock):
    wait(reminder, clock, 7 * MINUTE)
    reminder.dismiss()
    wait(reminder, clock, SECOND, drawing=True)
    assert reminder.idle_minutes == 0 and not reminder.due
    wait(reminder, clock, HOUR, drawing=True)
    assert reminder.idle_minutes == 0
    # The time of the last dismissal does not count any more.
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert reminder.idle_minutes == 4 and not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 5 and reminder.due


@pytest.mark.parametrize("change", [MAX_DELAY_MS + 1, -HOUR])
def test_long_time_between_two_ticks_starts_the_minutes_again(
    reminder, clock, change
):
    wait(reminder, clock, 7 * MINUTE)
    reminder.dismiss()
    clock.wall += change
    reminder.tick(False)
    assert reminder.idle_minutes == 0 and not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert reminder.idle_minutes == 4 and not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 5 and reminder.due


def test_turning_it_off_starts_the_minutes_without_drawing_again(reminder, clock):
    wait(reminder, clock, 7 * MINUTE)
    reminder.dismiss()
    reminder.set(False, 5)
    assert reminder.idle_minutes == 0
    wait(reminder, clock, HOUR)
    assert reminder.idle_minutes == 0
    reminder.set(True, 5)
    wait(reminder, clock, 5 * MINUTE)
    assert reminder.idle_minutes == 4 and not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 5 and reminder.due


def test_other_minutes_do_not_change_the_minutes_without_drawing(reminder, clock):
    wait(reminder, clock, 7 * MINUTE)
    reminder.dismiss()
    reminder.set(True, 2)
    assert reminder.idle_minutes == 7 and not reminder.due
    # Still from when it was dismissed.
    wait(reminder, clock, 2 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.idle_minutes == 9 and reminder.due


@pytest.mark.parametrize("change", [MAX_DELAY_MS + 1, HOUR, -MAX_DELAY_MS - 1, -HOUR])
def test_long_time_between_two_ticks_starts_the_time_again(reminder, clock, change):
    wait(reminder, clock, 4 * MINUTE)
    # For example during sleep, or because the clock was changed.
    clock.wall += change
    reminder.tick(False)
    assert not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due
    # It also withdraws the reminder.
    clock.wall += change
    reminder.tick(False)
    assert not reminder.due
    wait(reminder, clock, 5 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_the_longest_time_between_two_ticks_that_counts(reminder, clock):
    wait(reminder, clock, 5 * MINUTE - MAX_DELAY_MS - SECOND)
    clock.run(MAX_DELAY_MS)
    reminder.tick(False)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_turning_it_off_withdraws_the_reminder(reminder, clock):
    wait(reminder, clock, 5 * MINUTE)
    reminder.set(False, 5)
    assert not reminder.due
    wait(reminder, clock, HOUR)
    assert not reminder.due


def test_time_from_before_it_was_turned_on_does_not_count(reminder, clock):
    wait(reminder, clock, 4 * MINUTE)
    reminder.set(False, 5)
    wait(reminder, clock, 10 * MINUTE)
    reminder.set(True, 5)
    assert not reminder.due
    # Nor the long time until the first tick.
    wait(reminder, clock, 5 * MINUTE)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_setting_the_same_again_changes_nothing(reminder, clock):
    wait(reminder, clock, 4 * MINUTE)
    reminder.set(True, 5)
    wait(reminder, clock, MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    reminder.set(True, 5)
    assert reminder.due


def test_fewer_minutes_are_used_from_the_next_tick(reminder, clock):
    wait(reminder, clock, 3 * MINUTE)
    reminder.set(True, 2)
    assert reminder.minutes == 2 and not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_more_minutes_are_used_from_the_next_tick(reminder, clock):
    wait(reminder, clock, 4 * MINUTE)
    reminder.set(True, 60)
    wait(reminder, clock, 56 * MINUTE - SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due


def test_more_minutes_withdraw_the_reminder_with_the_next_tick(reminder, clock):
    wait(reminder, clock, 5 * MINUTE)
    reminder.set(True, 60)
    assert reminder.due
    wait(reminder, clock, SECOND)
    assert not reminder.due
    # The time so far still counts.
    wait(reminder, clock, 55 * MINUTE - 2 * SECOND)
    assert not reminder.due
    wait(reminder, clock, SECOND)
    assert reminder.due
