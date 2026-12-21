"""The hour at which each day begins (F22)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from godraw.days import START_HOURS, day_of, day_start, use_day_start

EAST8 = timezone(timedelta(hours=8))


def ms(*args, tz=EAST8):
    """Return a local time as milliseconds since the epoch."""
    return round(datetime(*args, tzinfo=tz).timestamp() * 1000)


def test_day_begins_at_midnight_by_default():
    assert day_start() == 0
    assert day_of(ms(2026, 12, 16), EAST8) == date(2026, 12, 16)
    assert day_of(ms(2026, 12, 16) - 1, EAST8) == date(2026, 12, 15)


def test_day_begins_at_the_chosen_hour():
    use_day_start(4)
    assert day_start() == 4
    four = ms(2026, 12, 16, 4)
    assert day_of(four - 1, EAST8) == date(2026, 12, 15)
    assert day_of(four, EAST8) == date(2026, 12, 16)
    # After midnight, it is still the day before.
    assert day_of(ms(2026, 12, 16, 1), EAST8) == date(2026, 12, 15)
    assert day_of(ms(2026, 12, 16, 23, 59), EAST8) == date(2026, 12, 16)


def test_only_whole_hours_until_noon_can_be_chosen():
    assert START_HOURS == range(13)
    for hour in (0, 12, 5):
        use_day_start(hour)
        assert day_start() == hour
    for hour in (-1, 13, 24):
        with pytest.raises(ValueError):
            use_day_start(hour)
        # The last hour that could be chosen stays.
        assert day_start() == 5


def test_day_can_begin_at_another_hour_than_the_chosen_one():
    use_day_start(4)
    one = ms(2026, 12, 16, 1)
    assert day_of(one, EAST8, 0) == date(2026, 12, 16)
    assert day_of(one, EAST8, 2) == date(2026, 12, 15)
    assert day_of(one, EAST8) == date(2026, 12, 15)
    assert day_start() == 4


def test_day_is_in_the_system_time_zone_by_default():
    use_day_start(3)
    moment = ms(2026, 12, 16, 2, 30, tz=None)
    assert day_of(moment) == (
        datetime.fromtimestamp(moment / 1000) - timedelta(hours=3)
    ).date()
    assert day_of(moment) == date(2026, 12, 15)
