"""How a saved record is written in both windows (F5)."""

from datetime import datetime

import pytest

from godraw.record_text import day_text, source_text, times_text, title_text
from godraw.records import Record, Source
from godraw.strings import STRINGS


def at(day, clock):
    """Return this local time as it is saved."""
    return round(datetime.fromisoformat(f"{day} {clock}").timestamp() * 1000)


def record(start="14:05", end="14:47", category="A", step="x", source=Source.AUTO):
    day = "2026-12-03"
    return Record(1, "s", source, category, step, day, at(day, start), at(day, end), 5)


@pytest.mark.parametrize(
    "day, long, short",
    [
        ("2026-12-03", "2026年12月3日 星期四", "12月3日"),
        ("2026-01-31", "2026年1月31日 星期六", "1月31日"),
        ("2024-02-29", "2024年2月29日 星期四", "2月29日"),
        # Anything else can only be in a damaged file, and is shown as it is.
        ("2026-02-30", "2026-02-30", "2026-02-30"),
        ("2026/12/03", "2026/12/03", "2026/12/03"),
        ("202\ufffd", "202\ufffd", "202\ufffd"),
        ("", STRINGS["records.unknown_day"], STRINGS["records.unknown_day"]),
    ],
)
def test_day_is_written_with_or_without_its_year_and_weekday(day, long, short):
    assert day_text(day) == long
    assert day_text(day, short=True) == short


@pytest.mark.parametrize(
    "start, end",
    [("00:00", "00:01"), ("09:02", "12:00"), ("12:59", "13:00"), ("23:58", "23:59")],
)
def test_times_of_the_day_have_two_digits_each(start, end):
    assert times_text(record(start, end)) == f"{start} – {end}"


@pytest.mark.parametrize(
    "start, end", [(0, 1), (-5, 3), (2**53 + 1, 2**63 - 1), (-(2**63), 2**63 - 1)]
)
def test_any_times_can_be_written(start, end):
    damaged = record()._replace(started_at=start, ended_at=end)
    assert " – " in times_text(damaged)


@pytest.mark.parametrize(
    "category, step, title",
    [
        ("A", "x", "A · x"),
        ("A", "", "A"),
        ("", "x", "x"),
        ("", "", "练习"),
        ("<b>A</b>", "&amp;", "<b>A</b> · &amp;"),
    ],
)
def test_title_has_what_was_chosen(category, step, title):
    assert title_text(record(category=category, step=step)) == title


def test_source_is_written_in_words():
    assert source_text(record(source=Source.MANUAL)) == "手动"
    assert source_text(record(source=Source.AUTO)) == "自动"
