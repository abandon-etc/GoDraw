"""The drawing time of each day of the last year, for the heat map (F5)."""

from datetime import date, timedelta

import pytest

from godraw.heatmap import LEVELS, WEEKS, Day, days_of_year, heat

MINUTE = 60_000
# A Thursday.
TODAY = date(2026, 12, 3)


def flat(weeks):
    return [day for week in weeks for day in week]


def test_year_has_these_weeks_and_levels():
    assert (WEEKS, LEVELS) == (53, 4)


@pytest.mark.parametrize(
    ("today", "days"),
    [
        # From the Monday 52 weeks before the one of this week, until today.
        (TODAY, ("2025-12-01", "2026-12-03")),
        # A Monday and a Sunday.
        (date(2026, 11, 30), ("2025-12-01", "2026-11-30")),
        (date(2026, 12, 6), ("2025-12-01", "2026-12-06")),
        (date(2026, 12, 7), ("2025-12-08", "2026-12-07")),
        # Across a leap day.
        (date(2024, 3, 1), ("2023-02-27", "2024-03-01")),
        # Written like in the file, so that they compare as text.
        (date(988, 1, 5), ("0987-01-01", "0988-01-05")),
    ],
)
def test_days_of_the_year_start_on_a_monday_and_end_today(today, days):
    assert days_of_year(today) == days
    assert date.fromisoformat(days[0]).weekday() == 0


@pytest.mark.parametrize("weekday", range(7))
def test_weeks_go_from_monday_to_sunday_and_the_last_one_ends_today(weekday):
    today = date(2026, 11, 30) + timedelta(days=weekday)
    assert today.weekday() == weekday
    weeks = heat({}, today)
    assert len(weeks) == WEEKS
    assert [len(week) for week in weeks] == [7] * (WEEKS - 1) + [weekday + 1]
    days = flat(weeks)
    first = date.fromisoformat(days_of_year(today)[0])
    assert [day.date for day in days] == [
        first + timedelta(days=number) for number in range(len(days))
    ]
    assert days[-1].date == today
    for week in weeks:
        assert [day.date.weekday() for day in week] == list(range(len(week)))
    assert all(day == Day(day.date, 0, 0) for day in days)


def test_each_day_has_its_time():
    times = {
        "2026-12-03": 5 * MINUTE,
        "2026-12-01": 90 * MINUTE,
        "2025-12-01": 7,
        "2026-02-28": MINUTE,
    }
    weeks = heat(times, TODAY)
    shown = {str(day.date): day.time for day in flat(weeks) if day.time}
    assert shown == times
    assert weeks[0][0] == Day(date(2025, 12, 1), 7, 1)
    assert weeks[-1][-1] == Day(TODAY, 5 * MINUTE, 1)
    assert weeks[-1][1] == Day(date(2026, 12, 1), 90 * MINUTE, 4)


@pytest.mark.parametrize(
    ("time", "level"),
    [
        (1, 1),
        (250, 1),
        (251, 2),
        (500, 2),
        (501, 3),
        (750, 3),
        (751, 4),
        (999, 4),
        (1000, 4),
        (0, 0),
        (-5, 0),
    ],
)
def test_level_is_the_quarter_of_the_longest_day_that_the_time_is_in(time, level):
    weeks = heat({"2026-12-01": 1000, "2026-12-02": time}, TODAY)
    assert weeks[-1][1].level == LEVELS
    assert weeks[-1][2] == Day(date(2026, 12, 2), max(0, time), level)


def test_only_day_with_time_has_the_highest_level():
    days = flat(heat({"2026-06-15": 1}, TODAY))
    assert [day.level for day in days if day.level] == [LEVELS]
    assert sum(day.time for day in days) == 1


def test_days_without_time_are_not_the_longest():
    # Nothing is divided by zero either.
    days = flat(heat({"2026-12-01": 0, "2026-12-02": -3}, TODAY))
    assert {day.level for day in days} == {0}


def test_other_days_do_not_count():
    times = {
        # Before the year, after today, and not a day at all.
        "2025-11-30": 10_000,
        "2026-12-04": 10_000,
        "2026-12-0x": 10_000,
        "": 10_000,
        "2026-12-02": 100,
    }
    days = flat(heat(times, TODAY))
    assert [(str(day.date), day.time, day.level) for day in days if day.time] == [
        ("2026-12-02", 100, LEVELS)
    ]
