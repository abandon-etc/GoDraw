"""The time of each category and step, for the statistics (F5)."""

from datetime import date

import pytest

from godraw.breakdown import Part, Span, breakdown, days_of


@pytest.mark.parametrize(
    ("today", "span", "days"),
    [
        (date(2026, 12, 3), Span.TODAY, ("2026-12-03", "2026-12-03")),
        # A Thursday. Weeks start on Monday, like in the floating window.
        (date(2026, 12, 3), Span.WEEK, ("2026-11-30", "2026-12-06")),
        (date(2026, 12, 3), Span.MONTH, ("2026-12-01", "2026-12-31")),
        (date(2026, 12, 3), Span.ALL, None),
        # A Monday and a Sunday are in the week that they begin and end.
        (date(2026, 11, 30), Span.WEEK, ("2026-11-30", "2026-12-06")),
        (date(2026, 12, 6), Span.WEEK, ("2026-11-30", "2026-12-06")),
        (date(2026, 12, 7), Span.WEEK, ("2026-12-07", "2026-12-13")),
        # Across months and years.
        (date(2027, 1, 1), Span.WEEK, ("2026-12-28", "2027-01-03")),
        (date(2026, 11, 30), Span.MONTH, ("2026-11-01", "2026-11-30")),
        (date(2024, 2, 29), Span.MONTH, ("2024-02-01", "2024-02-29")),
        (date(2026, 2, 1), Span.MONTH, ("2026-02-01", "2026-02-28")),
        (date(2026, 12, 31), Span.MONTH, ("2026-12-01", "2026-12-31")),
        # Days are written like in the file, so that they compare as text.
        (date(987, 1, 5), Span.TODAY, ("0987-01-05", "0987-01-05")),
    ],
)
def test_days_of_a_span_are_its_first_and_last(today, span, days):
    assert days_of(span, today) == days


def test_spans_are_these_four_in_this_order():
    assert [span.value for span in Span] == ["today", "week", "month", "all"]


def test_categories_and_their_steps_are_listed_with_the_longest_first():
    sums = {
        ("A", "x"): 7,
        ("A", "y"): 1,
        ("A", ""): 3,
        ("B", ""): 12,
        ("C", "z"): 2,
        ("C", "y"): 5,
    }
    assert breakdown(sums) == [
        Part("B", 12, (("", 12),)),
        Part("A", 11, (("x", 7), ("", 3), ("y", 1))),
        Part("C", 7, (("y", 5), ("z", 2))),
    ]


def test_time_without_a_category_and_step_is_a_part_of_its_own():
    sums = {("", ""): 6, ("A", "x"): 9, ("", "x"): 2, ("", "y"): 3, ("A", ""): 1}
    # None is for nothing at all. A step without a category is not nothing.
    assert breakdown(sums) == [
        Part("A", 10, (("x", 9), ("", 1))),
        Part(None, 6, ()),
        Part("", 5, (("y", 3), ("x", 2))),
    ]
    assert breakdown({("", ""): 1}) == [Part(None, 1, ())]


def test_same_times_are_listed_by_name_and_nothing_last():
    sums = {
        ("b", "y"): 2,
        ("b", "x"): 2,
        ("B", ""): 4,
        ("a", "z"): 4,
        ("", ""): 4,
        ("", "s"): 4,
    }
    assert breakdown(sums) == [
        Part("", 4, (("s", 4),)),
        Part("B", 4, (("", 4),)),
        Part("a", 4, (("z", 4),)),
        Part("b", 4, (("x", 2), ("y", 2))),
        Part(None, 4, ()),
    ]


def test_what_has_no_time_is_left_out():
    sums = {("A", "x"): 0, ("A", "y"): 3, ("B", "x"): 0, ("", ""): 0, ("", "x"): 0}
    assert breakdown(sums) == [Part("A", 3, (("y", 3),))]
    assert breakdown({}) == []
    assert breakdown({("A", "x"): 0}) == []


def test_breakdown_does_not_change_what_it_is_given():
    sums = {("A", "x"): 7, ("", ""): 1}
    before = dict(sums)
    breakdown(sums)
    assert sums == before
