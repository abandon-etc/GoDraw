"""The page of the main window that lists the saved records (F5)."""

import sqlite3
import sys
from datetime import date, datetime
from itertools import pairwise
from random import Random
from types import SimpleNamespace

import pytest
from helpers import click_at, contrast, send_mouse
from PySide6.QtCore import (
    QDate,
    QEvent,
    QLocale,
    QMimeData,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QSize,
    Qt,
    QTime,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QCursor,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPalette,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton
from shiboken6 import isValid

from godraw.breakdown import Span
from godraw.breakdown_view import STEP_HEIGHT
from godraw.buttons import Button
from godraw.clicks import ClickFilter
from godraw.controls import ErrorBar, LookCheckBox, SuccessBar
from godraw.export import Kind
from godraw.heatmap import heat
from godraw.icons import IconView, Sign
from godraw.labels import StrongBodyLabel
from godraw.main_window import MainWindow
from godraw.menus import FIELD_TEXTS, FieldMenu, MenuButton
from godraw.options import Options
from godraw.record_editor import BACKGROUND as EDITOR_BACKGROUND
from godraw.record_editor import RecordEditor
from godraw.records import (
    Record,
    RecordChangedError,
    RecordConflictError,
    Source,
    days_of_time,
)
from godraw import records_page
from godraw.records_page import (
    STEP,
    EditButton,
    RecordRow,
    RecordsPage,
    day_text,
)
from godraw.session import UnsavedSessionError
from godraw.settings import Settings
from godraw.strings import LANGUAGES, STRINGS
from godraw.theme import (
    BACKGROUND,
    SUCCESS_BACKGROUND,
    is_dark,
    use_fonts,
    use_handwriting,
    use_style,
    used_families,
)
from godraw.views import TimeLabel

DAYS ="2026-12-03", "2026-12-02", "2026-11-30"
TITLES = (
    "2026年12月3日 星期四",
    "2026年12月2日 星期三",
    "2026年11月30日 星期一",
)
ERRORS = [sqlite3.OperationalError("database is locked"), PermissionError("denied")]


def at(day, clock):
    """Return this local time as it is saved."""
    return round(datetime.fromisoformat(f"{day} {clock}").timestamp() * 1000)


def record(
    number,
    day=DAYS[0],
    category="A",
    step="x",
    source=Source.MANUAL,
    times=("14:05", "14:47"),
):
    start, end = (at(day, clock) for clock in times)
    duration = 42 * 60_000 + 13_000
    session = f"s{number}"
    return Record(number, session, source, category, step, day, start, end, duration)


def many(count, days=DAYS):
    """Return records with the latest first, about a third on each day."""
    return [
        record(count - index, days[index * len(days) // count])
        for index in range(count)
    ]


class Loader:
    """Returns the latest of its records, or raises its error."""

    def __init__(self):
        self.records = []
        self.limits = []
        self.error = None

    def __call__(self, limit):
        self.limits.append(limit)
        if self.error:
            raise self.error
        return self.records[:limit]


@pytest.fixture
def load():
    return Loader()


def delete(widget):
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def page(app, load):
    widget = RecordsPage(load)
    widget.resize(580, 520)
    yield widget
    delete(widget)


@pytest.fixture
def window(app, load, tmp_path):
    widget = MainWindow(Settings(tmp_path / "settings.ini"), load)
    yield widget
    delete(widget)


def show(page):
    page.show()
    for _ in range(3):
        QApplication.processEvents()


def show_again(page):
    page.hide()
    show(page)


def texts(row):
    return [label.text() for label in (row.when, row.title, row.source, row.duration)]


def listed(page):
    """Return the days and the numbers of the records, from top to bottom."""
    # New rows are only shown now.
    QApplication.processEvents()
    assert page.list.isVisible()
    widgets = [w for w in page.list.children() if w.isWidgetType() and not w.isHidden()]
    assert set(widgets) == {*page.headers, *page.rows}
    assert len(widgets) == len(page.headers) + len(page.rows)
    widgets.sort(key=lambda widget: widget.y())
    tops = [widget.y() for widget in widgets]
    assert tops == sorted(set(tops))
    return [w.text() if w in page.headers else w.record.id for w in widgets]


def place(widget, ancestor):
    return QRect(widget.mapTo(ancestor, QPoint()), widget.size())


@pytest.mark.parametrize(
    "day, text",
    [
        *zip(DAYS, TITLES),
        ("2024-02-29", "2024年2月29日 星期四"),
        ("0001-01-01", "0001年1月1日 星期一"),
        # Anything else can only be in a damaged file, and is shown as it is.
        ("2026-02-30", "2026-02-30"),
        ("2026-1-3", "2026-1-3"),
        ("2026/12/03", "2026/12/03"),
        ("2026-12-03T10:00", "2026-12-03T10:00"),
        (" 2026-12-03", " 2026-12-03"),
        ("202�", "202�"),
        ("<b>day</b>", "<b>day</b>"),
        ("", STRINGS["records.unknown_day"]),
    ],
)
def test_day_is_written_with_its_weekday_if_it_is_one(app, day, text):
    assert day_text(day) == text
    assert STRINGS["records.unknown_day"]


@pytest.mark.parametrize(
    "language, country",
    [
        (QLocale.Language.English, QLocale.Country.UnitedStates),
        (QLocale.Language.Japanese, QLocale.Country.Japan),
    ],
)
def test_weekday_is_in_the_language_of_the_app_whatever_windows_uses(
    app, language, country
):
    before = QLocale()
    QLocale.setDefault(QLocale(language, country))
    try:
        # Otherwise, this test would check nothing.
        assert QLocale().toString(QDate(2026, 12, 3), "dddd") != "星期四"
        assert [day_text(day) for day in DAYS] == list(TITLES)
    finally:
        QLocale.setDefault(before)
    assert QLocale() == before


@pytest.mark.parametrize(
    "category, step, title",
    [
        ("A", "x", "A · x"),
        ("A", "", "A"),
        ("", "x", "x"),
        ("", "", STRINGS["records.nothing"]),
        ("<b>A</b>", "&amp;", "<b>A</b> · &amp;"),
        ("A\nB", "x\ty", "A B · x y"),
    ],
)
@pytest.mark.parametrize("source", list(Source))
def test_row_shows_when_what_how_and_how_long(app, category, step, title, source):
    row = RecordRow(record(7, DAYS[1], category, step, source))
    kind = STRINGS[f"records.{source.value}"]
    assert texts(row) == ["14:05 – 14:47", title, kind, "0:42:13"]
    assert row.record.id == 7
    assert STRINGS["records.manual"] != STRINGS["records.auto"]
    for label in row.findChildren(QLabel):
        assert label.textFormat() == Qt.TextFormat.PlainText
    delete(row)


@pytest.mark.parametrize(
    "start, end",
    [("00:00", "00:01"), ("09:02", "12:00"), ("12:59", "13:00"), ("23:58", "23:59")],
)
def test_row_shows_the_times_of_the_day_with_two_digits_each(app, start, end):
    row = RecordRow(record(1, times=(start, end)))
    assert row.when.text() == f"{start} – {end}"
    delete(row)


def test_texts_are_the_ones_the_user_has_seen():
    assert STRINGS["page.records"] == "记录"
    assert STRINGS["records.nothing"] == "练习"
    assert STRINGS["records.manual"] == "手动"
    assert STRINGS["records.auto"] == "自动"
    assert STRINGS["records.more"] == "显示更早的记录"


def test_row_shows_the_time_exactly_and_also_many_hours(app):
    short = record(1)._replace(duration_ms=999)
    long = record(2)._replace(duration_ms=100 * 3_600_000 + 61_999)
    rows = [RecordRow(short), RecordRow(long)]
    assert [row.duration.text() for row in rows] == ["0:00:00", "100:01:01"]
    for row in rows:
        # Like the timers: strong, and every digit as wide as the others.
        font = row.duration.font()
        assert font.families() == ["Cascadia Mono", "Consolas"]
        assert font.weight() >= 600
        assert row.title.font().weight() < 600
        delete(row)


@pytest.mark.parametrize("language", LANGUAGES)
def test_column_of_the_times_is_wide_enough_at_any_size(app, language):
    # Digits that are as wide once their widths are rounded can still make
    # times of other widths.
    use_style("godraw")
    use_fonts(language)
    try:
        for size in range(10, 31):
            font = QFont()
            font.setFamilies(used_families())
            font.setPixelSize(size)
            metrics = QFontMetrics(font)
            width = records_page.times_width(metrics)
            text = STRINGS["records.times"]
            every = [
                metrics.horizontalAdvance(text.format(start=time, end=time))
                for time in (f"{m // 60:02}:{m % 60:02}" for m in range(1440))
            ]
            assert max(every) <= width, size
            # Not wider than the widest time of two digits.
            pairs = (f"{a}{b}:{a}{b}" for a in "0123456789" for b in "0123456789")
            widest = max(metrics.horizontalAdvance(text.format(start=p, end=p)) for p in pairs)
            assert width <= widest, size
    finally:
        use_style("windows")
        use_fonts(LANGUAGES[0])


@pytest.mark.parametrize("language", LANGUAGES)
def test_durations_are_written_like_the_times_of_the_floating_window(app, load, language):
    load.records = many(4)
    pages = []

    def duration():
        # A new page each time, like the app makes one for other fonts.
        page = RecordsPage(load)
        pages.append(page)
        page.resize(580, 520)
        show(page)
        label = page.rows[0].duration
        assert isinstance(label, TimeLabel)
        font = label.font()
        return font.families(), font.pixelSize(), font.weight(), label.cells

    mono = (["Cascadia Mono", "Consolas"], 14, QFont.Weight.DemiBold, False)
    assert duration() == mono
    try:
        use_style("godraw")
        use_fonts(language)
        # In the handwriting, as large as in every other language, with the
        # same room for every digit.
        assert duration() == (used_families(), 16, QFont.Weight.DemiBold, True)
        rows = pages[-1].rows
        widths = {row.duration.width() for row in rows}
        assert len(rows) == 4 and widths == {rows[0].duration.width_of("0:42:13")}
        use_handwriting(False)
        use_fonts(language)
        assert duration() == mono
        use_handwriting(True)
        use_style("windows")
        use_fonts(LANGUAGES[0])
        assert duration() == mono
    finally:
        use_handwriting(True)
        use_style("windows")
        use_fonts(LANGUAGES[0])
        for page in pages:
            delete(page)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_times_of_a_record_fit_whatever_their_digits_are(page, load, look, language):
    use_style(look)
    use_fonts(language)
    try:
        load.records = many(3)
        show(page)
        when = page.rows[0].when
        metrics = when.fontMetrics()

        def needed(time):
            text = STRINGS["records.times"].format(start=time, end=time)
            return metrics.horizontalAdvance(text)

        every = {needed(f"{minute // 60:02}:{minute % 60:02}") for minute in range(1440)}
        assert max(every) <= when.width()
        # As wide as the widest digit makes it, and not more. The digits of
        # the handwriting of the own look differ in width, those of Windows
        # do not.
        assert when.width() == max(needed(digit * 2 + ":" + digit * 2) for digit in "0123456789")
        assert (len(every) > 1) == (look == "godraw")
        assert (when.width() > needed("00:00")) == (look == "godraw")
    finally:
        use_style("windows")
        use_fonts(LANGUAGES[0])


@pytest.mark.parametrize(
    "start, end",
    [(0, 1), (-5, 3), (9007199254740993, 2**63 - 1), (-(2**63), 2**63 - 1)],
)
@pytest.mark.parametrize("day", ["202�", ""])
def test_damaged_records_are_still_listed(page, load, start, end, day):
    damaged = Record(9, "�", Source.AUTO, "�", "", day, start, end, 2**63 - 1)
    load.records = [record(3), damaged]
    show(page)
    title = day or STRINGS["records.unknown_day"]
    assert listed(page) == [TITLES[0], 3, title, 9]
    row = page.rows[1]
    assert row.title.text() == "�"
    assert row.duration.text() == "2562047788015:12:55"
    # Whatever the times are, the others are still where they belong.
    assert row.title.x() == page.rows[0].title.x()
    assert row.when.width() == page.rows[0].when.width()
    assert not page.failed.isVisible()


def test_nothing_is_read_before_the_page_is_shown(page, load):
    load.records = many(3)
    QApplication.processEvents()
    assert load.limits == []
    assert not page.rows and not page.headers
    # It is not known yet whether there are any.
    assert page.more.isHidden() and page.failed.isHidden()


def test_records_are_listed_by_day_with_the_latest_first(page, load):
    load.records = [
        record(5, DAYS[0]),
        record(4, DAYS[0]),
        record(8, DAYS[1]),
        record(1, DAYS[2]),
        record(2, DAYS[2]),
    ]
    show(page)
    # One more, to know whether there are more.
    assert load.limits == [STEP + 1]
    assert listed(page) == [TITLES[0], 5, 4, TITLES[1], 8, TITLES[2], 1, 2]
    assert [row.record for row in page.rows] == load.records
    assert not page.more.isVisible()
    assert not page.failed.isVisible()


def said(page):
    """Return the texts that the page shows."""
    return [label.text() for label in page.findChildren(QLabel) if label.isVisible()]


def test_page_without_records_says_nothing(page, load):
    show(page)
    assert load.limits == [STEP + 1]
    assert page.rows == page.headers == []
    assert not page.more.isVisible()
    assert said(page) == []

    load.records = many(1)
    show_again(page)
    assert listed(page) == [TITLES[0], 1]

    load.records = []
    show_again(page)
    assert page.rows == page.headers == []
    assert said(page) == []


@pytest.mark.parametrize("count", [1, STEP - 1, STEP])
def test_all_records_are_shown_if_they_are_few(page, load, count):
    load.records = many(count)
    show(page)
    assert [row.record for row in page.rows] == load.records
    assert not page.more.isVisible()


def test_only_the_latest_records_are_shown_at_first(page, load):
    load.records = many(2 * STEP + 1)
    show(page)
    assert [row.record for row in page.rows] == load.records[:STEP]
    assert page.more.isVisible()
    assert page.more.text() == STRINGS["records.more"] != ""
    # Below everything else, at the left, and only as wide as its text.
    content = page.area.widget()
    button, last = place(page.more, content), place(page.rows[-1], content)
    assert button.top() - last.bottom() - 1 == 16
    assert button.left() == last.left()
    assert button.width() == page.more.sizeHint().width() < last.width() / 2
    assert content.height() - 1 - button.bottom() == 24
    first, headers = list(page.rows), list(page.headers)
    scroll = page.area.verticalScrollBar()
    scroll.setValue(scroll.maximum())
    position = scroll.value()
    assert position > 0

    QTest.mouseClick(page.more, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert load.limits == [STEP + 1, 2 * STEP + 1]
    assert [row.record for row in page.rows] == load.records[: 2 * STEP]
    # What was there is kept, and stays where it was.
    assert page.rows[:STEP] == first
    assert page.headers[: len(headers)] == headers
    assert scroll.value() == position
    assert len(listed(page)) == 2 * STEP + 3
    assert page.more.isVisible()

    # Not a quick click after the last, which would not count.
    wait()
    QTest.mouseClick(page.more, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert load.limits[2:] == [3 * STEP + 1]
    assert [row.record for row in page.rows] == load.records
    assert listed(page)[-1] == 1
    assert not page.more.isVisible()


def test_a_day_has_only_one_title_even_if_more_of_it_is_shown_later(page, load):
    load.records = many(STEP + 20, DAYS[:1]) + many(5, DAYS[1:2])
    show(page)
    assert listed(page)[0] == TITLES[0]
    assert len(page.headers) == 1
    page.more.click()
    QApplication.processEvents()
    assert [text for text in listed(page) if isinstance(text, str)] == list(TITLES[:2])
    assert listed(page).index(TITLES[1]) == STEP + 21


def test_showing_the_page_again_reads_again_but_keeps_what_did_not_change(page, load):
    load.records = many(STEP + 30)
    show(page)
    page.more.click()
    QApplication.processEvents()
    rows, headers = list(page.rows), list(page.headers)
    scroll = page.area.verticalScrollBar()
    scroll.setValue(300)

    show_again(page)
    # As many as before.
    assert load.limits == [STEP + 1, 2 * STEP + 1, 2 * STEP + 1]
    assert page.rows == rows and page.headers == headers
    assert scroll.value() == 300


@pytest.mark.parametrize(
    "change",
    [
        lambda found: [record(len(found) + 1), *found],
        lambda found: found[1:],
        lambda found: found[:-1],
        lambda found: [*found[:2], found[2]._replace(category="B"), *found[3:]],
        lambda found: [*found[:2], found[2]._replace(day=DAYS[0]), *found[3:]],
        lambda found: [*found[:2], found[2]._replace(id=99), *found[3:]],
        lambda found: [found[-1]],
        lambda found: [],
    ],
)
def test_showing_the_page_again_shows_what_changed(page, load, change):
    load.records = many(6)
    show(page)
    old = [*page.rows, *page.headers]
    load.records = change(load.records)
    show_again(page)
    assert [row.record for row in page.rows] == load.records
    days = list(dict.fromkeys(found.day for found in load.records))
    assert [header.text() for header in page.headers] == [day_text(day) for day in days]
    if load.records:
        assert len(listed(page)) == len(load.records) + len(days)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    # Nothing of the old list is left behind it.
    left = [w for w in page.list.children() if w.isWidgetType()]
    assert set(left) == {*page.rows, *page.headers}
    assert set(old).isdisjoint(left) or load.records


def lines(page):
    """Return what the list shows and where, from top to bottom."""
    QApplication.processEvents()
    found = []
    for widget in sorted([*page.headers, *page.rows], key=lambda widget: widget.y()):
        text = texts(widget) if widget in page.rows else widget.text()
        found.append((widget.geometry(), text))
    return found, page.more.isVisible()


def test_page_reads_again_when_told_but_only_while_it_is_shown(page, load):
    load.records = many(2, DAYS[:1])
    page.changed()
    assert load.limits == []
    assert page.rows == []
    show(page)
    load.records = [record(3), *load.records]
    page.changed()
    assert load.limits == [STEP + 1] * 2
    assert listed(page) == [TITLES[0], 3, 2, 1]
    # It reads again anyway when it is shown.
    page.hide()
    load.records = []
    page.changed()
    assert load.limits == [STEP + 1] * 2
    assert len(page.rows) == 3


def test_page_of_a_closed_window_does_not_read_when_told(window, load):
    load.records = many(2, DAYS[:1])
    window.open()
    QApplication.processEvents()
    page = window.records
    rows = list(page.rows)
    assert len(rows) == 2
    window.close()
    # Unlike a page that another one replaced, it is not hidden itself.
    assert not page.isHidden()
    assert not page.isVisible()
    load.records = [record(3), *load.records]
    page.changed()
    QApplication.processEvents()
    assert load.limits == [STEP + 1]
    assert page.rows == rows
    # Nor behind another page.
    window.open()
    QApplication.processEvents()
    assert load.limits == [STEP + 1] * 2
    assert len(page.rows) == 3
    window.pages.setCurrentWidget(window.options)
    load.records = []
    page.changed()
    assert load.limits == [STEP + 1] * 2
    assert len(page.rows) == 3
    # But as soon as it is the page that is shown.
    window.pages.setCurrentWidget(page)
    assert page.rows == []
    load.records = many(1)
    page.changed()
    assert len(page.rows) == 1


def other_day(found, index, day):
    return [*found[:index], found[index]._replace(day=day), *found[index + 1 :]]


CHANGES = {
    "new at the top": lambda found: [record(900), *found],
    "new day at the top": lambda found: [record(900, "2026-12-04"), *found],
    "two new": lambda found: [record(901), record(900), *found],
    "the first saved again": lambda found: [
        found[0]._replace(id=900, duration_ms=5),
        *found[1:],
    ],
    "the first removed": lambda found: found[1:],
    "the first day removed": lambda found: [x for x in found if x.day != DAYS[0]],
    "a day in the middle removed": lambda found: [
        x for x in found if x.day != DAYS[1]
    ],
    "the last removed": lambda found: found[:-1],
    "one in the middle changed": lambda found: [
        *found[:3],
        found[3]._replace(step="y"),
        *found[4:],
    ],
    "one in the middle removed": lambda found: [*found[:3], *found[4:]],
    "first of the second day is of the first": lambda found: other_day(
        found, [x.day for x in found].index(DAYS[1]), DAYS[0]
    ),
    "last of the first day is of the second": lambda found: other_day(
        found, [x.day for x in found].index(DAYS[1]) - 1, DAYS[1]
    ),
    "new at the top and in the middle": lambda found: [
        record(900),
        *found[:4],
        record(901, found[3].day),
        *found[4:],
    ],
    "nothing": lambda found: found,
}


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES)
@pytest.mark.parametrize("count", [7, STEP, STEP + 9])
def test_only_rows_that_changed_are_made_again(page, load, change, count):
    load.records = many(count)
    show(page)
    before = {row.record: row for row in page.rows}
    assert len(before) == min(count, STEP)
    load.records = change(load.records)
    page.changed()
    wanted = load.records[:STEP]
    assert [row.record for row in page.rows] == wanted
    # Only the rows of records that were not shown before are new.
    for row in page.rows:
        assert before.get(row.record, row) is row
    assert len(listed(page)) == len(wanted) + len({found.day for found in wanted})
    # Everything is where a new page has it.
    new = RecordsPage(load)
    new.resize(page.size())
    show(new)
    assert lines(page) == lines(new)
    delete(new)


@pytest.mark.parametrize("seed", range(6))
def test_any_changes_leave_the_page_like_a_new_one(page, load, seed):
    random = Random(seed)
    load.records = many(random.randrange(25))
    show(page)
    number = 1000
    for _ in range(10):
        found = list(load.records)
        for _ in range(random.randrange(1, 4)):
            number += 1
            kind = random.choice(["add", "remove", "name", "day"])
            if kind == "add" or not found:
                place = random.randrange(len(found) + 1)
                found.insert(place, record(number, random.choice(DAYS)))
                continue
            place = random.randrange(len(found))
            if kind == "remove":
                del found[place]
            elif kind == "name":
                found[place] = found[place]._replace(category=str(number))
            else:
                found[place] = found[place]._replace(day=random.choice(DAYS))
        # Days stay together, like in the file.
        found.sort(key=lambda found: found.day, reverse=True)
        load.records = found
        page.changed()
        assert [row.record for row in page.rows] == found
        new = RecordsPage(load)
        new.resize(page.size())
        show(new)
        assert lines(page) == lines(new)
        delete(new)
    left = [w for w in page.list.children() if w.isWidgetType()]
    assert set(left) == {*page.rows, *page.headers}


@pytest.mark.parametrize("error", ERRORS)
def test_page_says_so_if_the_records_cannot_be_read(page, load, error):
    load.error = error
    show(page)
    assert load.limits == [STEP + 1]
    assert page.failed.isVisible()
    labels = [label.text() for label in page.failed.findChildren(QLabel)]
    assert labels == [STRINGS["records.failed"], STRINGS["records.failed_hint"]]
    assert all(labels)
    # It is not known whether there are any.
    assert not page.more.isVisible()
    assert page.rows == []

    load.error = None
    load.records = many(4 * STEP)
    show_again(page)
    assert not page.failed.isVisible()
    assert len(page.rows) == STEP
    rows = list(page.rows)

    # What was read before stays, and more can be asked for again.
    load.error = error
    for _ in range(2):
        page.more.click()
        QApplication.processEvents()
        assert page.failed.isVisible()
        assert page.rows == rows
        assert page.more.isVisible()
        assert listed(page)[1] == 4 * STEP
    show_again(page)
    assert page.failed.isVisible()
    assert page.rows == rows
    load.error = None
    page.more.click()
    QApplication.processEvents()
    assert not page.failed.isVisible()
    # Only as many more as one click asks for.
    assert [row.record for row in page.rows] == load.records[: 2 * STEP]
    assert page.rows[:STEP] == rows
    assert load.limits[-5:] == [STEP + 1, *[2 * STEP + 1] * 2, STEP + 1, 2 * STEP + 1]
    assert page.more.isVisible()


def test_other_errors_are_not_hidden(page, load):
    load.error = ZeroDivisionError()
    with pytest.raises(ZeroDivisionError):
        page.refresh()


@pytest.mark.parametrize("width", [634, 720, 1300])
def test_rows_are_lines_of_a_list_with_everything_lined_up(window, load, width):
    load.records = [
        record(3, category="A" * 300),
        record(2, source=Source.AUTO)._replace(duration_ms=100 * 3_600_000),
        record(1, DAYS[1], "", ""),
    ]
    window.resize(width, 520)
    show(window)
    page = window.records
    column = min(page.width() - 2 * 24, 1000)
    for row in page.rows:
        # ListViewItemMinHeight and ControlCornerRadius of WinUI.
        assert row.height() == 40
        assert row.borderRadius == 4
        assert row.width() == column
        inside = row.rect().adjusted(16, 0, -16, 0)
        parts = [row.when, row.title, row.source, row.duration]
        places = [place(part, row) for part in parts]
        assert places[0].left() == inside.left()
        assert places[-1].right() == inside.right()
        for part, area in zip(parts, places):
            assert inside.contains(area)
            assert abs(area.center().y() - row.rect().center().y()) <= 1
            if part is not row.title:
                assert area.width() >= part.sizeHint().width()
                assert area.height() >= part.sizeHint().height()
        for before, after in zip(places, places[1:]):
            assert after.left() - before.right() - 1 == 12
    first, second, third = page.rows
    assert second.y() - first.y() - first.height() == 4
    assert first.title.x() == second.title.x() == third.title.x()
    # Also the kinds, unless a time has more digits.
    assert first.source.x() == third.source.x() > second.source.x()
    # Only as much as fits of a long name, with all of it as the tooltip.
    assert first.title.text().endswith("…")
    assert first.title.text().startswith("A" * 20)
    assert "A" * 300 in first.title.toolTip()
    assert first.title.width() >= 150
    assert second.title.text() == "A · x"


def test_days_are_titles_above_their_rows(window, load):
    load.records = [record(3), record(2, DAYS[1]), record(1, DAYS[1])]
    show(window)
    page = window.records
    first, second = page.headers
    for header in page.headers:
        assert header.font().pixelSize() == 14
        assert header.font().weight() >= 600
        assert header.textFormat() == Qt.TextFormat.PlainText
        assert header.width() >= header.sizeHint().width()
    content = page.area.widget()
    # Only the text, without the space that belongs to it.
    tops = [
        QRect(
            header.mapTo(content, header.contentsRect().topLeft()),
            header.contentsRect().size(),
        )
        for header in page.headers
    ]
    assert [area.height() for area in tops] == [
        header.fontMetrics().height() for header in page.headers
    ]
    rows = [place(row, content) for row in page.rows]
    # The margin of the page, and the left edge of the rows.
    assert tops[0].top() == 8
    assert tops[0].left() == tops[1].left() == rows[0].left()
    # More space above a day than between it and its rows.
    below = rows[0].top() - tops[0].bottom() - 1
    above = tops[1].top() - rows[0].bottom() - 1
    assert rows[1].top() - tops[1].bottom() - 1 == below
    assert below == 6
    assert above >= 24


def strength(label, on_page):
    """Return the highest contrast of the text of a label with what it is on:
    the page, or else a row."""
    window = label.window()
    image = window.grab(place(label, window)).toImage()
    colors = {
        image.pixelColor(x, y).rgb(): image.pixelColor(x, y)
        for x in range(image.width())
        for y in range(image.height())
    }
    # Above the text. The lowest line of a row is its border.
    background = image.pixelColor(0, 3)
    assert background == image.pixelColor(image.width() - 1, 3)
    assert (background == BACKGROUND[is_dark()]) == on_page
    return max(contrast(color, background) for color in colors.values())


@pytest.mark.parametrize("width", [634, 720, 1300])
def test_long_day_of_a_damaged_file_is_shortened(window, load, width):
    long = "day " * 60
    damaged = [record(number)._replace(day=long) for number in (3, 2)]
    load.records = [*damaged, record(1)]
    window.resize(width, 520)
    show(window)
    page = window.records
    header, usual = page.headers
    assert header.text().startswith("day day")
    assert header.text().endswith("…")
    assert long.strip() in header.toolTip()
    assert usual.text() == TITLES[0]
    assert header.font() == usual.font()
    # The second one has the space above it.
    assert usual.height() - 26 == header.height()
    # So the rows are as wide as always, and all of them can be seen.
    assert page.area.horizontalScrollBar().maximum() == 0
    column = min(page.width() - 2 * 24, 1000)
    for widget in (header, usual, *page.rows):
        assert widget.width() == column
        assert page.rect().contains(place(widget, page))


def test_times_and_kinds_are_less_strong_but_readable(window, load, dark):
    load.records = [record(1)]
    show(window)
    row = window.records.rows[0]
    for label in (row.when, row.source):
        strongest = strength(label, False)
        assert strongest >= 4.5
        # Less than the name beside it.
        assert strongest < strength(row.title, False)
    # Smaller text in this color would be too faint.
    for label in row.findChildren(QLabel):
        assert label.font().pixelSize() == 14
    assert len(row.findChildren(QLabel)) == 4


def test_everything_fits_in_the_smallest_window(window, load):
    load.records = many(STEP + 1)
    window.show()
    assert window.records.area.geometry() == window.records.rect()
    window.resize(1, 1)
    for _ in range(3):
        QApplication.processEvents()
    page = window.records
    assert page.isVisible()
    assert window.width() <= 640
    scroll = page.area.horizontalScrollBar()
    assert scroll.maximum() == 0
    for widget in (*page.headers[:2], *page.rows[:3], page.more):
        page.area.ensureWidgetVisible(widget, 0, 0)
        QApplication.processEvents()
        assert window.rect().contains(place(widget, window))
        assert widget.width() >= widget.minimumSizeHint().width()
    row = page.rows[0]
    assert row.title.text() == "A · x"

    load.error = ERRORS[0]
    page.more.click()
    QApplication.processEvents()
    (bar,) = page.failed.findChildren(ErrorBar)
    for label in bar.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width())
    # The message does not scroll away. It is below the list, at the
    # margins of the page.
    assert not page.area.isAncestorOf(page.failed)
    area, edge = place(bar, page), page.rect().adjusted(24, 0, -24, -24)
    assert (area.left(), area.right(), area.bottom()) == (
        edge.left(),
        edge.right(),
        edge.bottom(),
    )
    assert area.top() - place(page.area, page).bottom() - 1 == 4
    # Without it, the list has all of the page again.
    load.error = None
    page.more.click()
    QApplication.processEvents()
    assert not page.failed.isVisible()
    assert page.area.geometry() == page.rect()


def test_main_window_reads_the_records_when_it_is_opened(window, load):
    load.records = many(2, DAYS[:1])
    QApplication.processEvents()
    assert load.limits == []
    window.open()
    QApplication.processEvents()
    assert window.records.isVisible()
    assert load.limits == [STEP + 1]
    assert listed(window.records) == [TITLES[0], 2, 1]

    # Again whenever the page is shown again.
    load.records = many(3, DAYS[:1])
    window.pages.setCurrentWidget(window.options)
    QApplication.processEvents()
    assert load.limits == [STEP + 1]
    window.pages.setCurrentWidget(window.records)
    QApplication.processEvents()
    assert listed(window.records) == [TITLES[0], 3, 2, 1]
    window.close()
    load.records = many(4, DAYS[:2])
    QApplication.processEvents()
    assert len(window.records.rows) == 3
    window.open()
    QApplication.processEvents()
    assert listed(window.records) == [TITLES[0], 4, 3, TITLES[1], 2, 1]
    assert load.limits == [STEP + 1] * 3


@pytest.fixture
def errors(monkeypatch):
    """What was raised where Qt called the app, which pytest does not see."""
    found = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: found.append(args[1]))
    return found


# Changing records.

ACCENT = QColor("#c04060")
OPTIONS = Options({"A": None, "B": ["x", "own"], "C": None}, ["x", "y"])


class Changer:
    """Changes the records of a loader like a session would, or raises errors."""

    def __init__(self, load):
        self.load = load
        self.calls = []
        # What each of the next calls raises, or None to work.
        self.errors = []

    def __call__(self, record, category, step, start, duration):
        self.calls.append((record, category, step, start, duration))
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        if record not in self.load.records:
            raise RecordChangedError("not what was read")
        records = self.load.records
        index = records.index(record)
        records[index] = record._replace(category=category, step=step)
        if (start, duration) != (None, None):
            start = record.started_at if start is None else start
            duration = record.duration_ms if duration is None else duration
            day = days_of_time(start, duration)[0][0].isoformat()
            records[index] = records[index]._replace(
                day=day, started_at=start, ended_at=start + duration, duration_ms=duration
            )
            # Like the file lists them.
            records.sort(key=lambda r: (r.day, r.started_at, r.id), reverse=True)


@pytest.fixture
def settings(tmp_path):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = OPTIONS
    return settings


@pytest.fixture
def change(load):
    return Changer(load)


@pytest.fixture
def editable(app, load, settings, change):
    """A page that can change records, with three of them at first."""
    widget = RecordsPage(load, settings, change)
    widget.set_accent(ACCENT)
    widget.resize(580, 520)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    delete(widget)


def wait():
    """Let later clicks not be quick ones after the last."""
    QTest.qWait(QApplication.doubleClickInterval() + 50)


def click(widget, kinds=(QEvent.Type.MouseButtonPress,)):
    position = widget.mapToGlobal(widget.rect().center())
    for kind in kinds:
        send_mouse(widget, kind, position)
        send_mouse(widget, QEvent.Type.MouseButtonRelease, position)
    for _ in range(3):
        QApplication.processEvents()


def open_editor(page, index=0):
    click(page.rows[index].edit)
    wait()
    assert page.editor
    return page.editor


def hover(row, inside=True):
    point = QPointF(5, 5)
    event = QEnterEvent(point, point, QPointF(row.mapToGlobal(QPoint(5, 5))))
    QApplication.sendEvent(row, event if inside else QEvent(QEvent.Type.Leave))
    QApplication.processEvents()


def painted(button):
    """Return whether anything of the button can be seen in its row."""
    row = button.parentWidget()
    image = row.grab(button.geometry()).toImage()
    return len({image.pixel(x, y) for x in range(28) for y in range(28)}) > 1


def right_click(widget):
    point = QPoint(5, 5)
    reason = QContextMenuEvent.Reason.Mouse
    event = QContextMenuEvent(reason, point, widget.mapToGlobal(point))
    QApplication.sendEvent(widget, event)
    for _ in range(3):
        QApplication.processEvents()


def editors(page):
    return [e for e in page.findChildren(RecordEditor) if not e.isHidden()]


def chosen(editor, name, row=0):
    buttons = (editor.category_buttons, editor.step_buttons)[row]
    (button,) = [button for button in buttons if button.text() == name]
    click(button)
    wait()


def shown_problems(page):
    return [name for name, bar in page.problems.items() if bar.isVisible()]


def test_rows_cannot_be_changed_without_something_that_changes_them(page, load):
    load.records = many(3)
    show(page)
    assert [row.edit for row in page.rows] == [None] * 3
    assert page.findChildren(EditButton) == []
    right_click(page.rows[0])
    assert page.editor is None
    assert editors(page) == []
    assert shown_problems(page) == []


def test_row_that_can_be_changed_ends_with_a_button_for_it(editable):
    for row in editable.rows:
        button = row.edit
        assert button.size() == QSize(28, 28)
        assert button.toolTip() == button.accessibleName() == "修改"
        assert STRINGS["records.change"] == "修改"
        inside = row.rect().adjusted(16, 0, -6, 0)
        places = [w.geometry() for w in (row.when, row.title, row.source, row.duration)]
        places.append(button.geometry())
        for left, right in pairwise(places):
            assert inside.contains(left) and inside.contains(right)
            assert left.right() + 12 <= right.left()
        assert button.geometry().right() == inside.right()
        assert button.geometry().center().y() == row.rect().center().y()
    # The durations still line up.
    assert len({row.duration.geometry().right() for row in editable.rows}) == 1


def test_button_is_only_seen_on_the_row_with_the_mouse_or_the_focus(editable):
    first, second, _ = editable.rows
    assert not painted(first.edit) and not painted(second.edit)
    hover(first)
    assert painted(first.edit) and not painted(second.edit)
    hover(first, False)
    hover(second)
    assert not painted(first.edit) and painted(second.edit)
    hover(second, False)
    assert not painted(second.edit)
    # The keyboard gets to it without the mouse.
    first.edit.setFocus()
    QApplication.processEvents()
    assert painted(first.edit) and not painted(second.edit)
    second.edit.setFocus()
    QApplication.processEvents()
    assert not painted(first.edit) and painted(second.edit)


def test_button_stays_seen_while_its_editor_is_open(editable):
    first, second, _ = editable.rows
    hover(first)
    open_editor(editable)
    hover(first, False)
    assert painted(first.edit) and not painted(second.edit)
    editable.close_editor()
    # The focus is in the page, but not on it any more.
    second.edit.setFocus()
    QApplication.processEvents()
    assert not painted(first.edit)


def test_button_opens_the_editor_for_its_record(editable, settings, change):
    editor = open_editor(editable, 1)
    assert editors(editable) == [editor]
    assert editor.record == editable.rows[1].record
    assert editor.parentWidget() is editable
    assert editor.isVisible()
    assert [b.text() for b in editor.category_buttons] == ["A", "B", "C"]
    assert [b.text() for b in editor.step_buttons] == ["x", "y"]
    assert editor.choice == ["A", "x"]
    image = editor.save_button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == ACCENT.name()
    # Nothing was changed yet.
    assert change.calls == []
    editable.close_editor()
    assert editors(editable) == []
    assert editable.editor is None

    # The next one has the options and the color of that time.
    settings.options = Options({"A": ["only"]}, [])
    editable.set_accent(QColor("#40a060"))
    editor = open_editor(editable, 0)
    assert [b.text() for b in editor.category_buttons] == ["A"]
    assert [b.text() for b in editor.step_buttons] == ["only", "y"]
    image = editor.save_button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == "#40a060"


def test_editor_is_above_everything_else_of_the_page(editable, dark):
    editor = open_editor(editable)
    image = editable.grab().toImage()
    # Rows are below it, and nothing of them is seen through it.
    assert place(editable.rows[1], editable).intersects(editor.geometry())
    inside = image.pixelColor(editor.x() + 8, editor.y() + 60)
    assert inside == editor.grab().toImage().pixelColor(8, 60)
    assert inside.name() == EDITOR_BACKGROUND[dark].name()


def test_editor_is_below_its_row_and_ends_where_the_row_ends(editable):
    # With room below both rows, which are below the title of the list.
    editable.resize(580, 620)
    show(editable)
    for index in (0, 1):
        editor = open_editor(editable, index)
        row = place(editable.rows[index], editable)
        assert editor.geometry().top() == row.bottom() + 1 + 4
        assert editor.geometry().right() == row.right()
        assert editable.rect().contains(editor.geometry())
        editable.close_editor()


def test_editor_is_above_a_row_that_is_low_on_the_page(editable, load):
    load.records = many(40, DAYS[:1])
    editable.refresh()
    show(editable)
    visible = [r for r in editable.rows if place(r, editable).bottom() < 510]
    low = editable.rows.index(visible[-1])
    editor = open_editor(editable, low)
    row = place(editable.rows[low], editable)
    assert editor.geometry().bottom() == row.top() - 1 - 4
    assert editor.geometry().right() == row.right()
    assert editable.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())
    editable.close_editor()
    # In the middle, wherever there is room for all of it.
    editable.resize(580, 300)
    show(editable)
    middle = [r for r in editable.rows if 120 < place(r, editable).top() < 160][0]
    editor = open_editor(editable, editable.rows.index(middle))
    assert editable.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())


def test_editor_stays_on_the_page_when_it_gets_higher(editable, settings):
    steps = [f"step {number}" for number in range(14)]
    settings.options = Options({"A": None, "B": steps}, ["x", "y"])
    editable.resize(580, 700)
    show(editable)
    editor = open_editor(editable)
    before = editor.geometry()
    chosen(editor, "B")
    assert editor.height() > before.height() + 50
    assert editor.geometry().topRight() == before.topRight()
    assert editable.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())
    editable.close_editor()
    # A row further down: it moves up as far as it has to, not more.
    editable.resize(580, 520)
    show(editable)
    editor = open_editor(editable, 2)
    chosen(editor, "B")
    assert editor.geometry().bottom() == 520 - 8 - 1
    # Too high for the page: it is as high as the page allows, and scrolls.
    editable.close_editor()
    editable.resize(580, 200)
    show(editable)
    editor = open_editor(editable)
    chosen(editor, "B")
    assert editor.height() == 200 - 2 * 8
    assert editor.y() == 8
    assert editor.scroll.verticalScrollBar().maximum() > 0


@pytest.mark.parametrize("target", ["row", "title", "button"])
def test_right_click_and_menu_key_open_the_editor_too(editable, target):
    row = editable.rows[1]
    right_click({"row": row, "title": row.title, "button": row.edit}[target])
    assert editable.editor and editable.editor.record == row.record
    assert editors(editable) == [editable.editor]


def test_keyboard_goes_to_what_is_selected_in_the_editor(editable, load, settings):
    editor = open_editor(editable)
    assert QApplication.focusWidget() is editor.category_buttons[0]
    assert editor.category_buttons[0].isChecked()
    editable.close_editor()
    # Only a step is selected.
    load.records[1] = record(2, category="", step="y")
    editable.refresh()
    editor = open_editor(editable, 1)
    assert QApplication.focusWidget() is editor.step_buttons[1]
    editable.close_editor()
    # Nothing is: the first button. Without options, that is the one to save.
    load.records[1] = record(2, category="", step="")
    editable.refresh()
    editor = open_editor(editable, 1)
    assert QApplication.focusWidget() is editor.category_buttons[0]
    editable.close_editor()
    settings.options = Options({}, [])
    editor = open_editor(editable, 1)
    assert QApplication.focusWidget() is editor.save_button


def test_saving_changes_the_record_and_shows_it(editable, load, change):
    old = editable.rows[1]
    editor = open_editor(editable, 1)
    chosen(editor, "B")
    chosen(editor, "own", row=1)
    assert change.calls == []
    limits = len(load.limits)
    click(editor.save_button)
    assert change.calls == [(record(2), "B", "own", None, None)]
    assert editable.editor is None and editors(editable) == []
    assert shown_problems(editable) == []
    # Read again at once, and only that row is another one.
    assert len(load.limits) == limits + 1
    assert listed(editable) == [TITLES[0], 3, 2, TITLES[1], 1]
    first, second, third = editable.rows
    assert second is not old
    assert second.title.text() == "B · own"
    assert second.record == record(2, category="B", step="own")
    # The keyboard is where it was before, and nothing looks open any more.
    assert QApplication.focusWidget() is second.edit
    first.edit.setFocus()
    QApplication.processEvents()
    assert not painted(second.edit)
    wait()
    # It can be changed again.
    editor = open_editor(editable, 1)
    assert editor.choice == ["B", "own"]


def test_saving_without_any_change_still_closes_the_editor(editable, change):
    editor = open_editor(editable)
    click(editor.save_button)
    first = record(3, category="A", step="y")
    assert change.calls == [(first, "A", "y", None, None)]
    assert editable.editor is None
    assert shown_problems(editable) == []


@pytest.mark.parametrize("how", ["cancel", "escape"])
def test_cancelling_changes_nothing_and_closes_the_editor(editable, load, change, how):
    row = editable.rows[1]
    editor = open_editor(editable, 1)
    chosen(editor, "B")
    limits = len(load.limits)
    if how == "cancel":
        click(editor.cancel_button)
    else:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    for _ in range(3):
        QApplication.processEvents()
    assert change.calls == []
    assert editable.editor is None and editors(editable) == []
    assert len(load.limits) == limits
    assert editable.rows[1] is row
    assert QApplication.focusWidget() is row.edit
    assert shown_problems(editable) == []


@pytest.mark.parametrize("target", ["row", "other button", "own button", "more", "list"])
def test_click_outside_closes_the_editor_and_does_nothing_else(
    editable, load, change, target
):
    load.records = many(STEP + 5, DAYS[:1])
    editable.refresh()
    QApplication.processEvents()
    editor = open_editor(editable)
    chosen(editor, "B")
    limits = len(load.limits)
    widget = {
        "row": editable.rows[3],
        "other button": editable.rows[4].edit,
        "own button": editable.rows[0].edit,
        "more": editable.more,
        "list": editable.list,
    }[target]
    click(widget)
    assert editable.editor is None and editors(editable) == []
    assert change.calls == []
    # Not what the click would do otherwise.
    assert len(load.limits) == limits
    assert len(editable.rows) == STEP
    # The keyboard was in the editor.
    assert QApplication.focusWidget() is editable.rows[0].edit
    wait()
    # The next click is like any other.
    if target == "more":
        click(widget)
        assert len(editable.rows) == STEP + 5
    elif "button" in target:
        click(widget)
        assert editable.editor and editable.editor.record == widget.parentWidget().record


def test_release_of_the_click_outside_is_not_seen_by_what_is_there(editable, load):
    load.records = many(STEP + 5, DAYS[:1])
    editable.refresh()
    QApplication.processEvents()
    open_editor(editable)
    events = []

    class Watcher(QObject):
        def eventFilter(self, watched, event):
            if event.type() in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonRelease,
            ):
                events.append(event.type())
            return False

    watcher = Watcher()
    editable.more.installEventFilter(watcher)
    click(editable.more)
    assert events == []
    assert editable.editor is None
    wait()
    # Only that one click. The page does not look at later ones.
    click(editable.more)
    assert events == [QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease]
    assert not editable._outside
    editable.more.removeEventFilter(watcher)


def test_clicks_in_the_editor_do_not_close_it(editable, change):
    editor = open_editor(editable)
    click(editor)
    for label in editor.findChildren(QLabel):
        click(label)
    chosen(editor, "C")
    assert editable.editor is editor and editor.isVisible()
    assert change.calls == []


def test_quick_clicks_on_the_button_open_the_editor_once(editable):
    button = editable.rows[1].edit
    kinds = QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick
    click(button, kinds)
    # Not opened and closed again, and not opened twice.
    assert editable.editor and editable.editor.record == editable.rows[1].record
    assert editors(editable) == [editable.editor]
    click(button)
    assert editors(editable) == [editable.editor]
    wait()
    # A later click on it closes it, like any click outside.
    click(button)
    assert editable.editor is None


def test_quick_clicks_on_cancel_do_not_open_the_editor_of_the_row_below(
    editable, load, change
):
    load.records = many(14, DAYS[:1])
    editable.refresh()
    show(editable)
    editor = open_editor(editable)
    button = editor.cancel_button
    # The button of a row is right below it.
    both = [
        place(row.edit, editable) & place(button, editable) for row in editable.rows
    ]
    shared = max(both, key=lambda area: area.height())
    assert shared.width() > 6 and shared.height() > 6
    position = editable.mapToGlobal(shared.center())
    send_mouse(button, QEvent.Type.MouseButtonPress, position)
    send_mouse(button, QEvent.Type.MouseButtonRelease, position)
    QApplication.processEvents()
    assert editable.editor is None
    # The second click is on what is there now.
    below = editable.childAt(shared.center())
    assert isinstance(below, EditButton)
    send_mouse(below, QEvent.Type.MouseButtonDblClick, position)
    send_mouse(below, QEvent.Type.MouseButtonRelease, position)
    QApplication.processEvents()
    assert editable.editor is None and editors(editable) == []
    assert change.calls == []
    wait()
    # Later, it opens its editor.
    send_mouse(below, QEvent.Type.MouseButtonPress, position)
    send_mouse(below, QEvent.Type.MouseButtonRelease, position)
    assert editable.editor.record == below.parentWidget().record


@pytest.mark.parametrize("how", ["scroll", "hide", "resize", "other page"])
def test_editor_closes_when_it_would_not_be_at_its_row_any_more(
    editable, load, change, how
):
    load.records = many(40, DAYS[:1])
    editable.refresh()
    QApplication.processEvents()
    open_editor(editable)
    if how == "scroll":
        editable.area.verticalScrollBar().setValue(60)
    elif how == "hide":
        editable.hide()
    elif how == "resize":
        editable.resize(600, 500)
    else:
        editable.setVisible(False)
    QApplication.processEvents()
    assert editable.editor is None and editors(editable) == []
    assert change.calls == []
    # Without one, these do nothing.
    editable.close_editor()
    editable.area.verticalScrollBar().setValue(0)
    assert editable.editor is None


def test_opening_another_editor_closes_the_first(editable, change):
    first = open_editor(editable)
    # Not with the mouse, which would only close this one.
    editable.rows[2].edit.click()
    QApplication.processEvents()
    assert editable.editor is not first
    assert editors(editable) == [editable.editor]
    # The first one is not kept.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert editable.findChildren(RecordEditor) == [editable.editor]
    assert editable.editor.record == editable.rows[2].record
    assert change.calls == []
    assert not painted(editable.rows[0].edit) and painted(editable.rows[2].edit)


PROBLEM_TEXTS = {
    "unsaved": ("", "计时尚未保存，请稍后重试"),
    "changed": ("修改失败：记录有变化", "列表已更新，请重试"),
    "not_saved": ("修改失败", "记录文件可能被其他程序占用，请重试"),
}


@pytest.mark.parametrize(
    ("errors", "problem", "calls"),
    [
        ([UnsavedSessionError("not saved yet")], "unsaved", 1),
        ([sqlite3.OperationalError("database is locked")], "not_saved", 1),
        ([PermissionError("denied")], "not_saved", 1),
        # It is tried again with the record as it is now.
        ([RecordChangedError("gone"), RecordChangedError("gone")], "changed", 2),
        ([RecordChangedError("gone"), UnsavedSessionError("not yet")], "unsaved", 2),
        ([RecordChangedError("gone"), OSError("disk")], "not_saved", 2),
    ],
)
def test_page_says_why_a_record_was_not_changed(
    editable, load, change, errors, problem, calls
):
    change.errors = list(errors)
    editor = open_editor(editable, 1)
    chosen(editor, "B")
    limits = len(load.limits)
    click(editor.save_button)
    assert len(change.calls) == calls
    assert shown_problems(editable) == [problem]
    bar = editable.problems[problem]
    texts = PROBLEM_TEXTS[problem]
    assert tuple(label.text() for label in bar.findChildren(QLabel)) == texts
    assert (STRINGS.get(f"records.{problem}", ""), STRINGS[f"records.{problem}_hint"]) == texts
    # A problem without a title only has the other line.
    assert [label.isVisible() for label in bar.findChildren(QLabel)] == [bool(texts[0]), True]
    # The editor is closed, and the list shows what there is.
    assert editable.editor is None and editors(editable) == []
    assert len(load.limits) > limits
    assert editable.rows[1].title.text() == "A · x"
    # Below the list, where it can always be seen.
    assert editable.rect().contains(place(bar, editable))
    assert place(bar, editable).top() >= place(editable.area, editable).bottom()
    wait()

    # It goes away when the user tries again, and stays away if that works.
    editor = open_editor(editable, 1)
    assert shown_problems(editable) == []
    chosen(editor, "B")
    click(editor.save_button)
    assert shown_problems(editable) == []
    assert editable.rows[1].title.text() == "B · x"


def test_other_errors_of_changing_are_not_hidden(editable, change, errors):
    change.errors = [RuntimeError("broken")]
    editor = open_editor(editable)
    click(editor.save_button)
    assert [str(error) for error in errors] == ["broken"]


def test_record_with_another_number_is_found_again_and_changed(editable, load, change):
    editor = open_editor(editable, 1)
    chosen(editor, "B")
    # Its session was saved again, with more time and another number.
    again = record(2)._replace(id=9, duration_ms=50 * 60_000)
    load.records[1] = again
    click(editor.save_button)
    assert change.calls == [
        (record(2), "B", "x", None, None),
        # With the times that it has now.
        (again, "B", "x", None, None),
    ]
    assert shown_problems(editable) == []
    assert editable.rows[1].record == again._replace(category="B")
    assert editable.rows[1].title.text() == "B · x"


@pytest.mark.parametrize("left", ["none", "two", "other step", "other day"])
def test_record_that_is_not_found_again_is_not_changed(editable, load, change, left):
    editor = open_editor(editable, 1)
    chosen(editor, "B")
    again = record(2)._replace(id=9)
    load.records[1:2] = {
        "none": [],
        # This cannot be, and it is not known which one is meant.
        "two": [again, again._replace(id=10)],
        "other step": [again._replace(step="y")],
        "other day": [again._replace(day=DAYS[1])],
    }[left]
    click(editor.save_button)
    assert change.calls == [(record(2), "B", "x", None, None)]
    assert shown_problems(editable) == ["changed"]
    assert all(row.record.category != "B" for row in editable.rows)


def test_editor_stays_open_when_its_row_is_made_again(editable, load, change):
    old = editable.rows[0]
    editor = open_editor(editable)
    where = editor.geometry()
    chosen(editor, "B")
    # Like automatic timing, which saves more time for it again and again.
    longer = old.record._replace(duration_ms=50 * 60_000)
    load.records[0] = longer
    editable.changed()
    QApplication.processEvents()
    new = editable.rows[0]
    assert new is not old and new.record == longer
    assert editable.editor is editor and editor.isVisible()
    assert editor.geometry() == where
    assert editor.choice == ["B", ""]
    click(editor.save_button)
    # As it was read, and then as it is now.
    assert change.calls == [
        (old.record, "B", "", None, None),
        (longer, "B", "", None, None),
    ]
    assert shown_problems(editable) == []
    assert editable.rows[0].title.text() == "B"
    assert QApplication.focusWidget() is editable.rows[0].edit


def test_cancelling_after_the_row_was_made_again_leaves_no_button_seen(editable, load):
    old = editable.rows[0]
    editor = open_editor(editable)
    load.records[0] = old.record._replace(duration_ms=50 * 60_000)
    editable.changed()
    QApplication.processEvents()
    click(editor.cancel_button)
    new = editable.rows[0]
    assert editable.editor is None
    assert QApplication.focusWidget() is new.edit
    editable.rows[1].edit.setFocus()
    QApplication.processEvents()
    assert not painted(new.edit)


def test_tab_key_goes_down_the_buttons_and_then_to_more(editable, load):
    load.records = many(STEP + 5, DAYS[:2])
    editable.refresh()
    QApplication.processEvents()
    # A new one at the top is made last.
    load.records.insert(0, record(900))
    editable.changed()
    QApplication.processEvents()
    assert editable.rows[0].record.id == 900
    buttons = [row.edit for row in editable.rows]
    assert len(buttons) == STEP
    buttons[0].setFocus()
    for expected in (*buttons[1:], editable.more):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is expected


def test_enter_key_opens_the_editor_and_tab_stays_in_it(app, load, settings, change):
    load.records = [record(3), record(2), record(1, DAYS[1])]
    window = MainWindow(settings, load, change)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        handle = window.windowHandle()
        assert [row.edit is not None for row in page.rows] == [True] * 3
        for _ in range(12):
            QTest.keyClick(handle, Qt.Key.Key_Tab)
            QApplication.processEvents()
            if window.focusWidget() is page.rows[1].edit:
                break
        assert window.focusWidget() is page.rows[1].edit
        assert window.keyboard.frame.widget() is page.rows[1].edit
        assert painted(page.rows[1].edit)
        QTest.keyClick(handle, Qt.Key.Key_Return)
        QApplication.processEvents()
        editor = page.editor
        assert editor and editor.record == record(2)
        fields = [editor.date_field, editor.start_field, editor.duration_field]
        order = [
            *editor.category_buttons,
            *editor.step_buttons,
            editor.save_button,
            editor.cancel_button,
            *fields,
        ]
        assert window.focusWidget() is order[0]
        # Around, twice, and back. The fields show the focus themselves.
        for expected in (*order[1:], *order, order[0]):
            QTest.keyClick(handle, Qt.Key.Key_Tab)
            QApplication.processEvents()
            assert window.focusWidget() is expected
            framed = None if expected in fields else expected
            assert window.keyboard.frame.widget() is framed
        for expected in reversed(order):
            QTest.keyClick(handle, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
            QApplication.processEvents()
            assert window.focusWidget() is expected
        # Enter clicks the buttons of the editor like any others.
        order[1].setFocus()
        QTest.keyClick(handle, Qt.Key.Key_Return)
        QApplication.processEvents()
        assert editor.choice == ["B", "x"]
        QTest.keyClick(handle, Qt.Key.Key_Escape)
        QApplication.processEvents()
        assert page.editor is None
        assert change.calls == []
        assert window.focusWidget() is page.rows[1].edit
        assert window.keyboard.frame.widget() is page.rows[1].edit
    finally:
        delete(window)


def test_main_window_gives_the_page_the_accent_and_what_changes_records(
    app, load, settings, change
):
    load.records = [record(1)]
    window = MainWindow(settings, load, change)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        editor = open_editor(window.records)
        accent = QApplication.palette().color(QPalette.ColorRole.Accent)
        image = editor.save_button.grab().toImage()
        assert image.pixelColor(6, image.height() // 2).name() == accent.name()
        chosen(editor, "C")
        click(editor.save_button)
        assert change.calls == [(record(1), "C", "x", None, None)]
        # Another page closes the editor.
        open_editor(window.records)
        window.pages.setCurrentWidget(window.options)
        QApplication.processEvents()
        assert window.records.editor is None
    finally:
        delete(window)
    # Without it, as before.
    window = MainWindow(settings, load)
    try:
        window.open()
        QApplication.processEvents()
        assert [row.edit for row in window.records.rows] == [None]
    finally:
        delete(window)


def test_click_in_another_window_leaves_the_editor_open(editable, change):
    other = QLabel("another window")
    other.show()
    try:
        editor = open_editor(editable)
        click(other)
        assert editable.editor is editor and editor.isVisible()
        # And a click on the page still closes it.
        click(editable.rows[2])
        assert editable.editor is None
        assert change.calls == []
    finally:
        other.close()


def test_editor_is_below_a_row_even_if_there_is_room_above_it(editable, load):
    load.records = many(40, DAYS[:1])
    editable.resize(580, 1000)
    editable.refresh()
    show(editable)
    middle = [r for r in editable.rows if 420 < place(r, editable).top() < 460][0]
    editor = open_editor(editable, editable.rows.index(middle))
    row = place(middle, editable)
    assert row.top() - 4 - editor.height() >= 8
    assert editor.geometry().top() == row.bottom() + 1 + 4
    assert editable.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())


RIGHT = Qt.MouseButton.RightButton


def real_right_click(widget):
    """Like Windows: the request for a menu comes after the click has ended."""
    point = QPoint(5, 5)
    position = widget.mapToGlobal(point)
    send_mouse(widget, QEvent.Type.MouseButtonPress, position, RIGHT)
    send_mouse(widget, QEvent.Type.MouseButtonRelease, position, RIGHT)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, position)
    QApplication.sendEvent(widget, event)
    for _ in range(3):
        QApplication.processEvents()


@pytest.mark.parametrize("target", ["other row", "own row", "other button", "list"])
def test_right_click_outside_only_closes_the_editor(editable, change, target):
    editor = open_editor(editable)
    chosen(editor, "B")
    widget = {
        "other row": editable.rows[2],
        "own row": editable.rows[0],
        "other button": editable.rows[2].edit,
        "list": editable.list,
    }[target]
    real_right_click(widget)
    # Not another editor, which would also lose what was selected.
    assert editable.editor is None and editors(editable) == []
    assert change.calls == []
    assert not editable._outside and not editable._menu
    wait()
    # The next right click is like any other.
    real_right_click(editable.rows[2])
    assert editable.editor and editable.editor.record == editable.rows[2].record
    assert editors(editable) == [editable.editor]


def test_right_click_soon_after_opening_does_not_open_another_editor(editable):
    click(editable.rows[0].edit)
    editor = editable.editor
    real_right_click(editable.rows[2])
    assert editable.editor is editor
    assert editors(editable) == [editor]


def test_menu_key_still_works_after_a_right_click_outside(editable):
    open_editor(editable)
    # The request for the menu of this click never comes.
    position = editable.rows[2].mapToGlobal(QPoint(5, 5))
    send_mouse(editable.rows[2], QEvent.Type.MouseButtonPress, position, RIGHT)
    send_mouse(editable.rows[2], QEvent.Type.MouseButtonRelease, position, RIGHT)
    assert editable.editor is None
    assert editable._menu
    wait()
    # Not from the mouse.
    button = editable.rows[1].edit
    button.setFocus()
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Keyboard, QPoint(5, 5), button.mapToGlobal(QPoint(5, 5))
    )
    QApplication.sendEvent(button, event)
    QApplication.processEvents()
    assert editable.editor and editable.editor.record == editable.rows[1].record
    editable.close_editor()
    wait()
    # Nor is a later click of the mouse affected.
    click(editable.rows[2].edit)
    assert editable.editor and editable.editor.record == editable.rows[2].record
    assert not editable._menu


@pytest.mark.parametrize("meanwhile", ["nothing", "hidden"])
def test_click_outside_that_never_ends_does_not_cost_the_next_click(
    editable, load, meanwhile
):
    load.records = many(STEP + 5, DAYS[:1])
    editable.refresh()
    show(editable)
    open_editor(editable)
    row = editable.rows[3]
    position = row.mapToGlobal(QPoint(5, 5))
    send_mouse(row, QEvent.Type.MouseButtonPress, position)
    assert editable.editor is None
    # The window is hidden or loses the mouse before the button is released.
    if meanwhile == "hidden":
        editable.hide()
        assert not editable._outside
        show(editable)
        editable.activateWindow()
    wait()
    click(editable.rows[2].edit)
    assert editable.editor and editable.editor.record == editable.rows[2].record
    assert not editable._outside
    editable.close_editor()
    wait()
    click(editable.more)
    assert len(editable.rows) == STEP + 5


def in_one_session(load):
    """Two records of one session, like after another step was selected."""
    first = record(2, step="x")._replace(session_id="same")
    second = record(1, step="y", times=("13:00", "13:30"))._replace(session_id="same")
    load.records = [record(3), first, second]
    return first, second


@pytest.mark.parametrize("how", ["cancel", "save", "outside", "escape"])
def test_closing_finds_the_row_among_others_of_its_session(editable, load, change, how):
    in_one_session(load)
    editable.refresh()
    show(editable)
    _, first, second = editable.rows
    assert first.record.session_id == second.record.session_id
    editor = open_editor(editable, 2)
    assert painted(second.edit) and not painted(first.edit)
    if how == "cancel":
        click(editor.cancel_button)
    elif how == "save":
        chosen(editor, "B")
        click(editor.save_button)
    elif how == "outside":
        click(editable.rows[0])
    else:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    for _ in range(3):
        QApplication.processEvents()
    assert editable.editor is None
    _, first, second = editable.rows
    # The keyboard is back at its own row, not at the other one.
    assert QApplication.focusWidget() is second.edit
    editable.rows[0].edit.setFocus()
    QApplication.processEvents()
    # And neither button is kept visible.
    assert not painted(first.edit) and not painted(second.edit)
    assert len(change.calls) == (how == "save")


def test_only_a_right_click_outside_takes_the_menu_after_it(editable):
    open_editor(editable)
    click(editable.rows[2])
    assert editable.editor is None
    # Without a click before it, so it is not the rest of the one outside.
    right_click(editable.rows[1])
    assert editable.editor and editable.editor.record == editable.rows[1].record


class Clipboard:
    """Off screen there is none, and the menu of a field asks it for a text."""

    def mimeData(self):
        data = QMimeData()
        data.setText("xyz")
        return data


@pytest.fixture
def field_menu(monkeypatch):
    """Click a field with the right button like Windows, and return its
    menu. The menus are closed when the test ends."""
    monkeypatch.setattr(QApplication, "clipboard", staticmethod(Clipboard))
    shown = []

    def show(field):
        edit = field.lineEdit()
        edit.selectAll()
        real_right_click(edit)
        menus = edit.findChildren(FieldMenu)
        shown.extend(menus)
        return menus[-1] if menus else None

    yield show
    for menu in shown:
        # Not one that is gone with its editor.
        if isValid(menu):
            menu.close()


@pytest.mark.parametrize("name", ["date_field", "start_field", "duration_field"])
def test_right_click_in_a_field_of_the_editor_shows_its_menu(
    editable, change, field_menu, name
):
    editor = open_editor(editable)
    # The page watches the whole app while the editor is open, but it
    # only takes the request for a menu after a right click outside.
    menu = field_menu(getattr(editor, name))
    assert menu and menu.isVisible()
    assert [action.text() for action in menu.actions()] == [
        STRINGS[text] for text in FIELD_TEXTS
    ]
    assert editable.editor is editor and editors(editable) == [editor]
    assert change.calls == []
    assert not editable._outside and not editable._menu


def test_right_click_in_a_field_of_the_editor_of_a_new_record_shows_its_menu(
    addable, field_menu
):
    click(addable.add_button)
    wait()
    editor = addable.editor
    assert editor and editor.record is None
    menu = field_menu(editor.start_field)
    assert menu and menu.isVisible()
    assert addable.editor is editor


def test_right_click_outside_still_only_closes_the_editor_after_a_menu_of_a_field(
    editable, change, field_menu
):
    editor = open_editor(editable)
    menu = field_menu(editor.date_field)
    assert menu and menu.isVisible()
    menu.close()
    wait()
    real_right_click(editable.rows[2])
    # Not the editor of that row.
    assert editable.editor is None and editors(editable) == []
    assert change.calls == []
    assert not editable._outside and not editable._menu


def test_request_for_a_menu_without_a_click_outside_is_not_taken(editable):
    # For example in the editor, where a field shows its menu for it.
    editor = open_editor(editable)
    wait()
    taken = []
    editor.contextMenuEvent = lambda event: taken.append(event.reason())
    # What does nothing with it, so that it goes on to what it is in.
    right_click(editor.findChildren(QLabel)[0])
    assert taken == [QContextMenuEvent.Reason.Mouse]
    assert editable.editor is editor


def test_editor_opens_after_scrolling_down_below_a_problem(editable, load, change):
    load.records = many(40, DAYS[:1])
    editable.refresh()
    show(editable)
    editor = open_editor(editable)
    chosen(editor, "B")
    change.errors = [UnsavedSessionError("not saved yet")]
    click(editor.save_button)
    assert shown_problems(editable) == ["unsaved"]
    bar = editable.area.verticalScrollBar()
    bar.setValue(bar.maximum())
    QApplication.processEvents()
    furthest = bar.value()
    row = editable.rows[-1]
    click(row.edit)
    # Without the problem the list is higher, and cannot be this far down.
    assert shown_problems(editable) == []
    assert 0 < bar.value() < furthest
    editor = editable.editor
    assert editor and editor.record == row.record
    assert editors(editable) == [editor]
    # Next to where its row is now.
    spot, shown = place(row, editable), editor.geometry()
    assert shown.bottom() + 1 + 4 == spot.top()
    assert shown.right() == spot.right()
    assert painted(row.edit)
    wait()
    click(editor.cancel_button)
    assert editable.editor is None and editors(editable) == []
    assert QApplication.focusWidget() is row.edit
    editable.rows[0].edit.setFocus()
    QApplication.processEvents()
    assert not any(painted(other.edit) for other in editable.rows[1:])


@pytest.mark.parametrize("works", [True, False])
def test_keyboard_goes_back_to_a_row_that_got_another_number(
    editable, load, change, works
):
    editor = open_editor(editable, 1)
    chosen(editor, "B")
    again = record(2)._replace(id=9)
    load.records[1] = again
    if not works:
        change.errors = [None, UnsavedSessionError("not saved yet")]
    click(editor.save_button)
    assert [call[0] for call in change.calls] == [record(2), again]
    assert editable.editor is None
    row = editable.rows[1]
    assert row.record.id == 9
    assert (row.record.category == "B") == works
    assert QApplication.focusWidget() is row.edit
    editable.rows[0].edit.setFocus()
    QApplication.processEvents()
    assert not painted(row.edit)


# The statistics above the list.

MINUTE = 60_000


class Sums:
    """Returns its time of each category and step, or raises its error."""

    def __init__(self):
        self.times = {("A", "x"): 90 * MINUTE, ("A", "y"): 30 * MINUTE, ("B", ""): 60 * MINUTE}
        self.spans = []
        self.error = None

    def __call__(self, span):
        self.spans.append(span)
        if self.error:
            raise self.error
        return dict(self.times)


@pytest.fixture
def sums():
    return Sums()


@pytest.fixture
def counted(app, load, settings, change, sums):
    """A page with statistics that can change records, with three of them."""
    widget = RecordsPage(load, settings, change, sums)
    widget.set_accent(ACCENT)
    widget.resize(580, 620)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    delete(widget)


def shown(page):
    """Return the total and the names of the lines of the statistics."""
    statistics = page.statistics
    return [statistics.summary.text(), *(line.full_name for line in statistics.lines)]


def choose(page, span):
    QTest.mouseClick(page.statistics.spans.items[span], Qt.MouseButton.LeftButton)
    for _ in range(3):
        QApplication.processEvents()


def test_page_has_no_statistics_without_something_that_returns_the_times(
    page, editable
):
    for widget in (page, editable):
        assert widget.statistics is None
        show(widget)
        widget.refresh()
        widget.set_accent(ACCENT)
    # As before, the list is the first of the page. The title of the list is
    # only there for the button for selecting records, see their tests.
    assert page.area.column.itemAt(0).widget() is page.list
    assert STRINGS["records.list"] not in [
        label.text() for label in page.findChildren(QLabel)
    ]


def test_statistics_are_above_the_list_with_its_own_title(counted, sums):
    page, statistics = counted, counted.statistics
    assert STRINGS["records.list"] == "记录" == page.heading.text()
    assert sums.spans == [Span.WEEK]
    assert shown(page) == ["本周共 3h", "A", "B"]
    top, title, first = (
        place(widget, page) for widget in (statistics, page.heading, page.rows[0].header)
    )
    column = place(page.list, page)
    assert top.top() == 8
    assert (top.left(), top.width()) == (column.left(), column.width())
    assert title.left() == first.left() == top.left()
    assert title.top() - top.bottom() - 1 == 24
    assert first.top() - title.bottom() - 1 == 12
    assert first.top() == column.top()
    # They scroll with the list.
    assert page.area.widget().isAncestorOf(statistics)
    assert page.area.widget().isAncestorOf(page.heading)


def test_empty_page_still_has_statistics_and_the_title_of_the_list(counted, load, sums):
    load.records = []
    sums.times = {}
    counted.changed()
    QApplication.processEvents()
    assert shown(counted) == ["本周无记录"]
    # Only the statistics say that there are none.
    assert counted.rows == []
    below = [label for label in counted.findChildren(QLabel) if label.isVisible()]
    assert all(place(label, counted).bottom() <= place(counted.heading, counted).bottom() for label in below)


def test_choosing_other_days_reads_their_times(counted, load, sums):
    reads = len(load.limits)
    sums.times = {("C", "z"): 5 * MINUTE}
    choose(counted, Span.ALL)
    assert sums.spans == [Span.WEEK, Span.ALL]
    assert shown(counted) == ["共 5m", "C"]
    # The list is read again too, so that both are of the same time.
    assert len(load.limits) == reads + 1
    assert len(counted.rows) == 3
    choose(counted, Span.TODAY)
    choose(counted, Span.MONTH)
    assert sums.spans[2:] == [Span.TODAY, Span.MONTH]
    assert shown(counted) == ["本月共 5m", "C"]


def test_statistics_are_read_again_with_the_records(counted, load, sums):
    choose(counted, Span.MONTH)
    sums.times = {("B", ""): MINUTE}
    counted.changed()
    assert sums.spans[-1] is Span.MONTH and len(sums.spans) == 3
    assert shown(counted) == ["本月共 1m", "B"]
    # Not while the page is hidden, but when it is shown again.
    counted.hide()
    sums.times = {("A", "x"): 2 * MINUTE}
    counted.changed()
    assert len(sums.spans) == 3
    show(counted)
    assert sums.spans[3:] == [Span.MONTH]
    assert shown(counted) == ["本月共 2m", "A"]
    # And with more records.
    load.records = many(STEP + 5, DAYS[:2])
    counted.refresh()
    QApplication.processEvents()
    counted.more.click()
    assert sums.spans[4:] == [Span.MONTH] * 2


def test_statistics_are_read_again_after_a_record_was_changed(counted, change, sums):
    editor = open_editor(counted)
    chosen(editor, "C")
    sums.times = {("C", "y"): 42 * MINUTE}
    click(editor.save_button)
    assert len(change.calls) == 1
    assert shown(counted) == ["本周共 42m", "C"]


@pytest.mark.parametrize("error", ERRORS, ids=repr)
def test_statistics_that_cannot_be_read_stay_and_the_page_says_so(
    counted, load, sums, error
):
    lines = list(counted.statistics.lines)
    rows = list(counted.rows)
    sums.error = error
    load.records = [record(9), *load.records]
    counted.changed()
    QApplication.processEvents()
    assert counted.failed.isVisible()
    # Both as they were, so that they are of the same time.
    assert counted.statistics.lines == lines and counted.rows == rows
    assert shown(counted) == ["本周共 3h", "A", "B"]
    sums.error = None
    counted.changed()
    QApplication.processEvents()
    assert not counted.failed.isVisible()
    assert len(counted.rows) == 4
    # Records that cannot be read: the times are not even asked for.
    asked = len(sums.spans)
    load.error = error
    counted.changed()
    QApplication.processEvents()
    assert counted.failed.isVisible() and len(sums.spans) == asked
    assert shown(counted) == ["本周共 3h", "A", "B"]


@pytest.mark.parametrize("error", ERRORS, ids=repr)
@pytest.mark.parametrize("failing", ["records", "times"])
def test_times_of_other_days_are_not_shown_for_days_that_cannot_be_read(
    counted, load, sums, error, failing
):
    if failing == "records":
        load.error = error
    else:
        sums.error = error
    choose(counted, Span.TODAY)
    assert counted.failed.isVisible()
    assert shown(counted) == [""]
    assert len(counted.rows) == 3
    load.error = sums.error = None
    counted.changed()
    QApplication.processEvents()
    assert not counted.failed.isVisible()
    assert shown(counted) == ["今日共 3h", "A", "B"]


def test_other_errors_of_the_statistics_are_not_hidden(counted, sums):
    sums.error = ZeroDivisionError()
    with pytest.raises(ZeroDivisionError):
        counted.refresh()


def test_statistics_get_the_accent_of_the_page(counted):
    assert counted.statistics.lines[0].bar.color == ACCENT
    assert counted.statistics.spans.lightIndicatorColor == ACCENT
    other = QColor("#40a060")
    counted.set_accent(other)
    assert counted.statistics.lines[0].bar.color == other
    assert counted.statistics.spans.darkIndicatorColor == other


def test_opening_a_category_moves_the_list_down(counted):
    page = counted
    before = place(page.heading, page).top(), place(page.rows[0], page).top()
    QTest.mouseClick(page.statistics.expanders[0], Qt.MouseButton.LeftButton)
    for _ in range(3):
        QApplication.processEvents()
    assert shown(page) == ["本周共 3h", "A", "x", "y", "B"]
    after = place(page.heading, page).top(), place(page.rows[0], page).top()
    assert [new - old for old, new in zip(before, after)] == [2 * STEP_HEIGHT] * 2
    assert place(page.statistics, page).bottom() + 1 + 24 == after[0]


def test_click_on_the_statistics_only_closes_an_open_editor(counted, change):
    open_editor(counted)
    button = counted.statistics.expanders[0]
    click(button)
    assert counted.editor is None and change.calls == []
    # Like anywhere else on the page, that click does nothing else.
    assert shown(counted) == ["本周共 3h", "A", "B"]
    wait()
    QTest.mouseClick(counted.statistics.expanders[0], Qt.MouseButton.LeftButton)
    assert shown(counted) == ["本周共 3h", "A", "x", "y", "B"]


def test_tab_goes_through_the_statistics_and_then_down_the_list(counted, load):
    page = counted
    QTest.mouseClick(page.statistics.expanders[0], Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    # A new record at the top is made last, and so is what was opened.
    load.records.insert(0, record(900, category="B"))
    page.changed()
    QApplication.processEvents()
    choose(page, Span.ALL)
    # Without reading again.
    for _ in range(3):
        QTest.mouseClick(page.statistics.expanders[0], Qt.MouseButton.LeftButton)
        QApplication.processEvents()
    stops = [
        *page.statistics.tab_stops(),
        page.select_button,
        *(row.edit for row in page.rows),
    ]
    assert len(stops) == 4 + 1 + 1 + 4
    stops[0].setFocus()
    for following in stops[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    for previous in reversed(stops[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
        assert QApplication.focusWidget() is previous


def test_tab_goes_from_the_statistics_to_more_records(counted, load):
    load.records = many(STEP + 5, DAYS[:2])
    counted.refresh()
    QApplication.processEvents()
    counted.rows[-1].edit.setFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is counted.more
    counted.statistics.tab_stops()[-1].setFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is counted.select_button
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is counted.rows[0].edit


@pytest.mark.parametrize("width", [634, 720, 1300])
def test_statistics_fit_in_the_main_window_and_use_its_keys(
    app, load, settings, change, sums, width
):
    sums.times[("W" * 20, "w" * 20)] = 123456 * 60 * MINUTE
    load.records = [record(1)]
    window = MainWindow(settings, load, change, None, sums)
    try:
        window.resize(width, 520)
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        statistics = page.statistics
        assert sums.spans == [Span.WEEK]
        accent = QApplication.palette().color(QPalette.ColorRole.Accent)
        assert statistics.lines[0].bar.color == accent
        column = min(page.width() - 2 * 24, 1000)
        assert statistics.width() == column == page.rows[0].width()
        for line in statistics.lines:
            assert place(line.percent, statistics).right() < statistics.width()
            assert line.bar.width() >= 40
        assert window.width() == width
        # The frame of the keyboard, and the Enter key.
        handle = window.windowHandle()
        button = statistics.expanders[0]
        statistics.spans.items[Span.ALL].setFocus()
        QTest.keyClick(handle, Qt.Key.Key_Tab)
        QApplication.processEvents()
        assert window.focusWidget() is button
        assert window.keyboard.frame.widget() is button
        QTest.keyClick(handle, Qt.Key.Key_Return)
        QApplication.processEvents()
        button = statistics.expanders[0]
        assert button.isChecked() and len(statistics.lines) == 4
        assert window.focusWidget() is button
        assert window.keyboard.frame.widget() is button
        QTest.keyClick(handle, Qt.Key.Key_Backtab)
        QTest.keyClick(handle, Qt.Key.Key_Return)
        QApplication.processEvents()
        assert statistics.span is Span.ALL and sums.spans == [Span.WEEK, Span.ALL]
        # Another page and back reads again.
        window.pages.setCurrentWidget(window.options)
        window.pages.setCurrentWidget(page)
        QApplication.processEvents()
        assert sums.spans == [Span.WEEK, Span.ALL, Span.ALL]
    finally:
        delete(window)


# The heat map between the statistics and the list.

HEAT_DAY = date(2026, 12, 7)


class Heat:
    """Returns the weeks of its times, or raises its error."""

    def __init__(self):
        self.times = {"2026-12-07": 90 * MINUTE, "2026-12-01": 30 * MINUTE}
        self.calls = 0
        self.error = None

    def __call__(self):
        self.calls += 1
        if self.error:
            raise self.error
        return heat(self.times, HEAT_DAY)


@pytest.fixture
def weeks():
    return Heat()


@pytest.fixture
def mapped(app, load, settings, change, sums, weeks):
    """A page with the statistics and the heat map, and three records."""
    widget = RecordsPage(load, settings, change, sums, weeks)
    widget.set_accent(ACCENT)
    widget.resize(580, 820)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    delete(widget)


def test_page_has_no_heat_map_without_something_that_returns_the_weeks(
    page, editable, counted
):
    for widget in (page, editable, counted):
        assert widget.heat is None
        widget.set_accent(ACCENT)
        widget.refresh()
    # The statistics alone are as before.
    gap = place(counted.heading, counted).top() - place(counted.statistics, counted).bottom()
    assert gap - 1 == 24


def test_heat_map_is_between_the_statistics_and_the_list(mapped, weeks):
    page = mapped
    assert weeks.calls == 1
    assert page.heat.summary.text() == "近一年画了 2 天"
    assert page.heat.squares.weeks == heat(weeks.times, HEAT_DAY)
    top, middle, title, first = (
        place(widget, page)
        for widget in (page.statistics, page.heat, page.heading, page.rows[0].header)
    )
    column = place(page.list, page)
    assert top.top() == 8
    assert middle.top() - top.bottom() - 1 == 24
    assert title.top() - middle.bottom() - 1 == 24
    assert first.top() - title.bottom() - 1 == 12
    for rect in (top, middle):
        assert (rect.left(), rect.width()) == (column.left(), column.width())
    assert page.heading.text() == "记录"
    # It scrolls with the list.
    assert page.area.widget().isAncestorOf(page.heat)


def test_heat_map_alone_is_above_the_list_with_its_title(app, load, weeks):
    load.records = [record(1)]
    page = RecordsPage(load, None, None, None, weeks)
    try:
        page.resize(580, 620)
        show(page)
        assert page.statistics is None and weeks.calls == 1
        heat_map, title, first = (
            place(widget, page) for widget in (page.heat, page.heading, page.rows[0].header)
        )
        assert heat_map.top() == 8
        assert title.top() - heat_map.bottom() - 1 == 24
        assert first.top() - title.bottom() - 1 == 12
    finally:
        delete(page)


def test_heat_map_is_read_again_with_the_records(mapped, load, weeks):
    weeks.times = {"2026-12-07": MINUTE}
    mapped.changed()
    assert weeks.calls == 2
    assert mapped.heat.summary.text() == "近一年画了 1 天"
    # Not while the page is hidden, but when it is shown again.
    mapped.hide()
    weeks.times = {}
    mapped.changed()
    assert weeks.calls == 2
    show(mapped)
    assert weeks.calls == 3
    assert mapped.heat.summary.text() == "近一年无记录"
    # Other days of the statistics read everything again.
    weeks.times = {"2026-12-07": MINUTE, "2026-12-06": MINUTE, "2026-12-05": MINUTE}
    choose(mapped, Span.ALL)
    assert weeks.calls == 4
    assert mapped.heat.summary.text() == "近一年画了 3 天"


def test_squares_under_the_mouse_change_when_the_page_scrolls(mapped):
    from godraw.heat_view import HOVER_SCALE, PITCH, bulge

    page, squares = mapped, mapped.heat.squares
    page.resize(580, 360)
    QApplication.processEvents()
    bar = page.area.verticalScrollBar()
    assert bar.maximum() > 3 * PITCH
    (day, *_), lower = squares.shown()[-3], squares.shown()[-3][3]
    point = QPointF(squares.square(day).center())
    # Where the page does not scroll it, and the mouse stays.
    before = QCursor.pos()
    try:
        QCursor.setPos(squares.mapToGlobal(point.toPoint()))
        # What that sends, before the page scrolls.
        QApplication.processEvents()
        send_move(squares, point)
        assert squares.scale(day) == HOVER_SCALE
        bar.setValue(bar.value() + 3 * PITCH)
        QApplication.processEvents()
        assert squares.scale(lower) == HOVER_SCALE
        # Three days away from it now.
        assert bulge(4 * PITCH) < squares.scale(day) < bulge(2 * PITCH)
        # Until the squares are no longer under it, even when they are near.
        sunday = squares.shown()[-3][6]
        QCursor.setPos(squares.mapToGlobal(squares.square(sunday).center()))
        QApplication.processEvents()
        send_move(squares, QPointF(squares.square(sunday).center()))
        assert squares.scale(sunday) == HOVER_SCALE
        bar.setValue(bar.value() + 12)
        QApplication.processEvents()
        assert squares.mapFromGlobal(QCursor.pos()).y() > squares.height()
        assert {squares.scale(each) for week in squares.shown() for each in week} == {1}
    finally:
        QCursor.setPos(before)
        QApplication.processEvents()
    assert QCursor.pos() == before


def test_squares_do_not_follow_a_mouse_that_was_not_on_them(mapped):
    page, squares = mapped, mapped.heat.squares
    page.resize(580, 360)
    QApplication.processEvents()
    bar = page.area.verticalScrollBar()
    point = squares.square(squares.shown()[-3][0]).center()
    # Like over another window above the page, which the page does not see.
    before = QCursor.pos()
    try:
        QCursor.setPos(squares.mapToGlobal(point))
        QApplication.processEvents()
        leave_event = QEvent(QEvent.Type.Leave)
        QApplication.sendEvent(squares, leave_event)
        bar.setValue(bar.value() + 14)
        QApplication.processEvents()
        squares.find_mouse()
        assert squares._pointer is None
        assert {squares.scale(each) for week in squares.shown() for each in week} == {1}
    finally:
        QCursor.setPos(before)
        QApplication.processEvents()
    assert QCursor.pos() == before


def test_card_of_a_day_goes_with_the_squares_when_the_page_scrolls(mapped):
    from godraw.heat_view import HOVER_SCALE, PITCH

    page, squares = mapped, mapped.heat.squares
    page.resize(580, 360)
    QApplication.processEvents()
    bar = page.area.verticalScrollBar()
    day, lower = squares.shown()[-3][0], squares.shown()[-3][2]
    point = QPointF(squares.square(day).center())
    before = QCursor.pos()
    try:
        QCursor.setPos(squares.mapToGlobal(point.toPoint()))
        QApplication.processEvents()
        send_move(squares, point)
        squares.card_timer.timeout.emit()
        card = squares.day_card
        assert card.isVisible() and card.day == day
        bar.setValue(bar.value() + 2 * PITCH)
        QApplication.processEvents()
        assert card.isVisible() and card.day == lower
        grown = squares._placed(squares.square(lower), HOVER_SCALE)
        assert card.pos() == card.place_for(grown.translated(QPointF(squares.mapToGlobal(QPoint()))))
    finally:
        QCursor.setPos(before)
        QApplication.processEvents()
    assert QCursor.pos() == before


def send_move(widget, point):
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        point,
        widget.mapToGlobal(point),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def test_heat_map_appears_each_time_the_page_is_opened(mapped, weeks, monkeypatch):
    appeared = []
    monkeypatch.setattr(mapped.heat, "appear", lambda: appeared.append(weeks.calls))
    # Not when it is read again while it is shown.
    weeks.times = {"2026-12-07": MINUTE}
    mapped.changed()
    choose(mapped, Span.ALL)
    assert appeared == []
    # With what is read then.
    show_again(mapped)
    assert appeared == [weeks.calls]
    show_again(mapped)
    assert len(appeared) == 2


def test_heat_map_is_read_again_after_a_record_was_changed(mapped, change, weeks):
    editor = open_editor(mapped)
    chosen(editor, "C")
    weeks.times = {}
    click(editor.save_button)
    assert len(change.calls) == 1
    assert mapped.heat.summary.text() == "近一年无记录"


@pytest.mark.parametrize("error", ERRORS, ids=repr)
def test_heat_map_that_cannot_be_read_stays_and_the_page_says_so(
    mapped, load, sums, weeks, error
):
    shown_weeks = mapped.heat.squares.weeks
    rows = list(mapped.rows)
    lines = list(mapped.statistics.lines)
    weeks.error = error
    weeks.times = {}
    sums.times = {("Z", ""): MINUTE}
    load.records = [record(9), *load.records]
    mapped.changed()
    QApplication.processEvents()
    assert mapped.failed.isVisible()
    # All three as they were, so that they are of the same time.
    assert mapped.heat.squares.weeks is shown_weeks
    assert mapped.heat.summary.text() == "近一年画了 2 天"
    assert mapped.rows == rows and mapped.statistics.lines == lines
    weeks.error = None
    mapped.changed()
    QApplication.processEvents()
    assert not mapped.failed.isVisible()
    assert mapped.heat.summary.text() == "近一年无记录"
    assert len(mapped.rows) == 4 and shown(mapped) == ["本周共 1m", "Z"]
    # Without the records or the statistics, it is not even asked for.
    for failing in (load, sums):
        calls = weeks.calls
        failing.error = error
        mapped.changed()
        assert mapped.failed.isVisible() and weeks.calls == calls
        failing.error = None


def test_other_errors_of_the_heat_map_are_not_hidden(mapped, weeks):
    weeks.error = ZeroDivisionError()
    with pytest.raises(ZeroDivisionError):
        mapped.refresh()


def test_heat_map_gets_the_accent_of_the_page(mapped):
    assert mapped.heat.squares.color == mapped.heat.legend.color == ACCENT
    other = QColor("#40a060")
    mapped.set_accent(other)
    assert mapped.heat.squares.color == mapped.heat.legend.color == other
    assert mapped.statistics.lines[0].bar.color == other


def test_click_on_the_heat_map_only_closes_an_open_editor(mapped, change):
    open_editor(mapped)
    click(mapped.heat.squares)
    assert mapped.editor is None and change.calls == []


def test_tab_goes_past_the_heat_map_to_the_list(mapped):
    stops = [
        *mapped.statistics.tab_stops(),
        mapped.select_button,
        *(row.edit for row in mapped.rows),
    ]
    assert len(stops) == 4 + 1 + 1 + 3
    stops[0].setFocus()
    for following in stops[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    for previous in reversed(stops[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
        assert QApplication.focusWidget() is previous


@pytest.mark.parametrize(("width", "count"), [(634, 28), (720, 34), (1300, 53)])
def test_heat_map_fits_in_the_main_window(
    app, load, settings, change, sums, weeks, width, count
):
    load.records = [record(1)]
    window = MainWindow(settings, load, change, None, sums, weeks)
    try:
        window.resize(width, 720)
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        assert weeks.calls == 1 and window.width() == width
        accent = QApplication.palette().color(QPalette.ColorRole.Accent)
        assert page.heat.squares.color == accent
        column = min(page.width() - 2 * 24, 1000)
        assert page.heat.width() == column == page.statistics.width()
        squares = page.heat.squares
        assert len(squares.shown()) == count
        first = squares.square(squares.shown()[0][0])
        assert first.left() >= squares.left and squares.rect().contains(first)
        card = page.heat.card
        assert place(page.heat.more, card).right() < card.width()
        assert place(page.heat.summary, card).right() < place(page.heat.less, card).left()
    finally:
        delete(window)


def test_the_whole_year_fits_in_the_main_window_at_first(
    app, load, settings, change, sums, weeks, monkeypatch
):
    area = QRect(0, 0, 1920, 1032)
    monkeypatch.setattr(MainWindow, "available_area", lambda self: area)
    load.records = [record(1)]
    window = MainWindow(settings, load, change, None, sums, weeks)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        squares = window.records.heat.squares
        assert len(squares.weeks) == 53 == len(squares.shown())
        # No more room than a few weeks would need, so it is not much wider.
        assert squares.width() - squares.square(squares.shown()[-1][0]).right() < 4 * 14
    finally:
        delete(window)


# Exporting all records (F15).

# In the order of the menu.
KINDS = [Kind.TABLE, Kind.FILE]
EXPORT_BARS = "exported", "export_failed", "cannot_choose"
EXPORT_PROBLEMS = {
    "export_failed": (
        "导出失败",
        "文件夹可能无法写入，或记录文件被其他程序占用，请更换文件夹重试",
    ),
    "cannot_choose": ("无法打开选择文件夹的窗口", "请重试"),
}
FILE_NAME = "GoDraw 记录 2026-12-09"


class FakeDialog:
    """Answers like the window of Windows would, after the user chose."""

    def __init__(self):
        self.answer = None
        self.calls = []
        # Called while it is "open", like slots.
        self.while_open = lambda: None

    def choose(self, owner, title, ok_label, types):
        self.calls.append((owner, title, ok_label, types))
        self.while_open()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Exporter:
    """Returns the file that a session would have written, or raises its error."""

    def __init__(self):
        self.calls = []
        self.error = None

    def __call__(self, folder, kind):
        self.calls.append((folder, kind))
        if self.error:
            raise self.error
        return folder / f"{FILE_NAME}.{kind}"


@pytest.fixture
def exporter():
    return Exporter()


@pytest.fixture
def exporting(app, load, settings, change, sums, weeks, exporter):
    """A page with all that the main window gives it, and three records."""
    widget = RecordsPage(load, settings, change, sums, weeks, exporter, FakeDialog())
    widget.set_accent(ACCENT)
    widget.resize(580, 820)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    widget.export_menu.close()
    delete(widget)


def export_said(page):
    """Return which messages about exporting are shown."""
    return [name for name in EXPORT_BARS if getattr(page, name).isVisible()]


def bar_texts(bar):
    """Return the texts of a message, as the user reads them."""
    return tuple(
        label.text().replace("\u200b", "") for label in bar.findChildren(QLabel)
    )


def export_as(page, kind, answer):
    """Choose this kind in the menu, and give this answer in the window of
    Windows."""
    page.file_dialog.answer = answer
    page.export_menu.actions()[KINDS.index(kind)].trigger()
    for _ in range(3):
        QApplication.processEvents()


def test_page_cannot_export_without_something_that_exports(page, editable, mapped):
    for widget in (page, editable, mapped):
        assert widget.export_button is None and widget.export_menu is None
        assert not widget.findChildren(MenuButton)
        assert export_said(widget) == []
    # The title of the list stays as it was, see the tests of the heat map.
    assert not hasattr(page, "heading")


def test_page_cannot_export_without_the_window_for_choosing_a_folder(app, load, exporter):
    widget = RecordsPage(load, export=exporter)
    try:
        assert widget.export_button is None and widget.export_menu is None
        assert not widget.findChildren(MenuButton)
        # Nor the title of the list, which would only be there for the button.
        assert not hasattr(widget, "heading")
    finally:
        delete(widget)


def test_button_for_exporting_is_at_the_end_of_the_title_of_the_list(exporting):
    page, button = exporting, exporting.export_button
    assert isinstance(button, MenuButton)
    assert button.text() == STRINGS["records.export"] == "导出"
    assert button.menu() is page.export_menu
    texts = [action.text() for action in page.export_menu.actions()]
    assert texts == [STRINGS["records.export_csv"], STRINGS["records.export_db"]]
    assert texts == ["表格（CSV）", "数据库副本（.db）"]
    assert page.heading.text() == "记录"
    heat_map, title, area, first = (
        place(widget, page)
        for widget in (page.heat, page.heading, button, page.rows[0].header)
    )
    column = place(page.list, page)
    assert area.right() == column.right()
    assert title.left() == first.left() == column.left()
    # Only as wide as it needs to be, and so is its menu.
    assert area.width() == button.sizeHint().width()
    assert area.top() - heat_map.bottom() - 1 == 24
    assert first.top() - area.bottom() - 1 == 12
    # The text of the title is in the middle of the line, like the button.
    assert abs(title.center().y() - area.center().y()) <= 1
    assert page.heading.alignment() & Qt.AlignmentFlag.AlignVCenter
    # It scrolls with the list.
    assert page.area.widget().isAncestorOf(button)


def test_page_that_only_exports_has_the_title_and_the_button_at_the_top(
    app, load, exporter
):
    load.records = [record(1)]
    page = RecordsPage(load, export=exporter, file_dialog=FakeDialog())
    try:
        page.resize(580, 520)
        show(page)
        assert page.statistics is None and page.heat is None
        title, area, first = (
            place(widget, page)
            for widget in (page.heading, page.export_button, page.rows[0].header)
        )
        assert area.top() == 8
        assert title.left() == first.left()
        assert area.right() == place(page.list, page).right()
        assert first.top() - area.bottom() - 1 == 12
    finally:
        delete(page)


@pytest.mark.parametrize("index", [0, 1])
def test_kind_chosen_in_the_menu_is_exported_into_the_chosen_folder(
    exporting, exporter, errors, tmp_path, index
):
    page, menu = exporting, exporting.export_menu
    page.file_dialog.answer = str(tmp_path / "mine")
    QTest.mouseClick(page.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert menu.isVisible()
    # Nothing is asked before a kind is chosen.
    assert page.file_dialog.calls == [] and exporter.calls == []
    view = menu.view
    point = view.item_rect(index).center()
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=point)
    for _ in range(3):
        QApplication.processEvents()
    assert not menu.isVisible()
    owner = int(page.window().winId())
    assert page.file_dialog.calls == [(owner, "选择导出文件夹", "选择文件夹", [])]
    assert STRINGS["records.export_choose"] == "选择导出文件夹"
    assert STRINGS["records.export_select"] == "选择文件夹"
    kind = KINDS[index]
    assert exporter.calls == [(tmp_path / "mine", kind)]
    assert export_said(page) == ["exported"]
    path = tmp_path / "mine" / f"{FILE_NAME}.{kind}"
    assert bar_texts(page.exported) == ("全部记录已导出", "保存在：" + str(path))
    assert STRINGS["records.exported"] == "全部记录已导出"
    assert STRINGS["records.exported_hint"] == "保存在：{path}"
    assert errors == []


def test_choosing_no_folder_exports_nothing_and_says_nothing(
    exporting, exporter, errors
):
    for kind in KINDS:
        export_as(exporting, kind, None)
    assert len(exporting.file_dialog.calls) == 2
    assert exporter.calls == []
    assert export_said(exporting) == []
    assert errors == []


@pytest.mark.parametrize("error", ERRORS, ids=repr)
def test_export_that_fails_is_said_until_one_works(
    exporting, exporter, errors, tmp_path, error
):
    page = exporting
    exporter.error = error
    export_as(page, Kind.FILE, str(tmp_path))
    assert exporter.calls == [(tmp_path, Kind.FILE)]
    assert export_said(page) == ["export_failed"]
    (bar,) = page.export_failed.findChildren(ErrorBar)
    assert not isinstance(bar, SuccessBar)
    texts = bar_texts(bar)
    assert texts == EXPORT_PROBLEMS["export_failed"]
    assert texts == (STRINGS["records.export_failed"], STRINGS["records.export_failed_hint"])
    assert errors == []
    # Choosing no folder changes nothing.
    export_as(page, Kind.FILE, None)
    assert export_said(page) == ["export_failed"]
    exporter.error = None
    export_as(page, Kind.TABLE, str(tmp_path))
    assert export_said(page) == ["exported"]
    exporter.error = error
    export_as(page, Kind.TABLE, str(tmp_path))
    assert export_said(page) == ["export_failed"]
    assert len(exporter.calls) == 3
    assert errors == []


def test_window_that_cannot_be_shown_is_said_until_it_can(
    exporting, exporter, errors, tmp_path
):
    page = exporting
    export_as(page, Kind.TABLE, OSError("no window"))
    assert export_said(page) == ["cannot_choose"]
    texts = bar_texts(page.cannot_choose)
    assert texts == EXPORT_PROBLEMS["cannot_choose"]
    assert texts == (STRINGS["records.cannot_choose"], STRINGS["records.cannot_choose_hint"])
    assert exporter.calls == [] and errors == []
    # It could be shown, even if nothing was chosen.
    export_as(page, Kind.TABLE, None)
    assert export_said(page) == []
    export_as(page, Kind.TABLE, str(tmp_path))
    export_as(page, Kind.FILE, OSError("no window"))
    assert export_said(page) == ["cannot_choose"]
    export_as(page, Kind.FILE, str(tmp_path))
    assert export_said(page) == ["exported"]
    assert exporter.calls == [(tmp_path, Kind.TABLE), (tmp_path, Kind.FILE)]


def test_other_errors_of_exporting_are_not_hidden(exporting, exporter, tmp_path):
    exporting.file_dialog.answer = ValueError("a mistake in the code")
    with pytest.raises(ValueError):
        exporting._export_to(Kind.TABLE)
    assert exporter.calls == []
    exporting.file_dialog.answer = str(tmp_path)
    exporter.error = ZeroDivisionError()
    with pytest.raises(ZeroDivisionError):
        exporting._export_to(Kind.TABLE)
    assert export_said(exporting) == []


def test_messages_about_exporting_go_when_the_page_is_hidden(
    exporting, exporter, tmp_path
):
    for error, answer, message in (
        (None, str(tmp_path), "exported"),
        (ERRORS[0], str(tmp_path), "export_failed"),
        (None, OSError("no window"), "cannot_choose"),
    ):
        exporter.error = error
        export_as(exporting, Kind.TABLE, answer)
        assert export_said(exporting) == [message]
        show_again(exporting)
        assert export_said(exporting) == []


def test_long_path_of_the_file_can_be_broken_into_lines_anywhere(exporting, tmp_path):
    long = tmp_path / ("a" * 300)
    export_as(exporting, Kind.TABLE, str(long))
    (bar,) = exporting.exported.findChildren(SuccessBar)
    path = long / f"{FILE_NAME}.csv"
    assert bar.text.text() == "保存在：" + "\u200b".join(str(path))
    assert bar.text.textFormat() == Qt.TextFormat.PlainText
    assert bar.text.wordWrap()
    for label in bar.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width())


def test_message_that_it_worked_looks_like_the_one_of_windows(
    exporting, tmp_path, dark
):
    export_as(exporting, Kind.TABLE, str(tmp_path))
    (bar,) = exporting.exported.findChildren(SuccessBar)
    (icon,) = bar.findChildren(IconView)
    assert isinstance(icon.icon, Sign) and icon.icon.kind == "SUCCESS"
    # SystemFillColorSuccessBackground of WinUI.
    assert SUCCESS_BACKGROUND == (QColor("#dff6dd"), QColor("#393d1b"))
    image = bar.grab().toImage()
    assert image.pixelColor(8, image.height() // 2) == SUCCESS_BACKGROUND[dark]
    # Like the messages of problems, below what scrolls.
    assert not exporting.area.isAncestorOf(exporting.exported)


@pytest.mark.parametrize("slow", [False, True])
def test_quick_click_after_the_window_closed_does_not_open_the_menu(
    exporting, tmp_path, slow
):
    """The first one was on the button of the window of Windows."""
    page = exporting
    if slow:
        # Choosing usually takes longer than a double click.
        page.file_dialog.while_open = wait
    export_as(page, Kind.TABLE, str(tmp_path))
    QTest.mouseClick(page.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not page.export_menu.isVisible()
    # Later, it works again.
    wait()
    QTest.mouseClick(page.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert page.export_menu.isVisible()


def test_menu_of_the_button_leaves_room_after_the_longest_text(exporting):
    page, menu = exporting, exporting.export_menu
    QTest.mouseClick(page.export_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    try:
        view = menu.view
        widths = [
            view.fontMetrics().horizontalAdvance(action.text())
            for action in menu.actions()
        ]
        # After the longest text, at least as much room as before it.
        assert view.width() - view.text_left() - max(widths) >= view.text_left()
        # Only the width changes.
        assert {view.item_rect(row).height() for row in range(2)} == {view.item_height()}
    finally:
        menu.close()


def test_only_a_left_click_on_the_button_shows_the_menu(exporting):
    button = exporting.export_button
    QTest.mouseClick(button, Qt.MouseButton.RightButton)
    QApplication.processEvents()
    assert not exporting.export_menu.isVisible()
    # Pressed on it, and released elsewhere.
    wait()
    inside = button.mapToGlobal(button.rect().center())
    send_mouse(button, QEvent.Type.MouseButtonPress, inside)
    outside = button.mapToGlobal(QPoint(-20, -20))
    send_mouse(button, QEvent.Type.MouseButtonRelease, outside)
    QApplication.processEvents()
    assert not exporting.export_menu.isVisible()


def test_tab_goes_from_the_statistics_to_the_button_and_then_down_the_list(exporting):
    page = exporting
    # The statistics are made again, like when a category is opened.
    QTest.mouseClick(page.statistics.expanders[0], Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    stops = [
        *page.statistics.tab_stops(),
        page.select_button,
        page.export_button,
        *(row.edit for row in page.rows),
    ]
    assert len(stops) == 4 + 1 + 1 + 1 + 3
    stops[0].setFocus()
    for following in stops[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    for previous in reversed(stops[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
        assert QApplication.focusWidget() is previous


def test_tab_goes_from_the_button_to_more_records_without_rows_to_change(
    app, load, exporter
):
    load.records = many(STEP + 5, DAYS[:2])
    page = RecordsPage(load, export=exporter, file_dialog=FakeDialog())
    try:
        page.resize(580, 520)
        show(page)
        page.export_button.setFocus()
        QTest.keyClick(page.export_button, Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is page.more
    finally:
        delete(page)


def open_exporting(settings, load, change, sums, weeks, exporter):
    window = MainWindow(settings, load, change, None, sums, weeks, None, exporter)
    window.open()
    for _ in range(3):
        QApplication.processEvents()
    return window


def test_export_can_be_used_with_the_keyboard(
    app, load, settings, change, sums, weeks, exporter, tmp_path
):
    load.records = [record(1)]
    window = open_exporting(settings, load, change, sums, weeks, exporter)
    try:
        page = window.records
        page.file_dialog = FakeDialog()
        page.file_dialog.answer = str(tmp_path)
        button, menu = page.export_button, page.export_menu
        handle = window.windowHandle()

        def press(key):
            # Like the keyboard, which the window gets first.
            QTest.keyClick(handle, key)
            QApplication.processEvents()

        page.statistics.tab_stops()[-1].setFocus()
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is page.select_button
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is button
        assert window.keyboard.frame.widget() is button
        press(Qt.Key.Key_Return)
        assert menu.isVisible()
        assert page.file_dialog.calls == []
        # The arrow keys show which kind they go to.
        for index in (0, 1):
            press(Qt.Key.Key_Down)
            assert menu.current == index
        press(Qt.Key.Key_Return)
        assert not menu.isVisible()
        assert exporter.calls == [(tmp_path, Kind.FILE)]
        assert export_said(page) == ["exported"]
        # The keyboard is back where it was.
        assert window.focusWidget() is button
        # Space opens the menu too, and Escape closes it without exporting.
        press(Qt.Key.Key_Space)
        assert menu.isVisible()
        press(Qt.Key.Key_Down)
        press(Qt.Key.Key_Escape)
        assert not menu.isVisible()
        assert len(exporter.calls) == 1
        assert window.focusWidget() is button
        # Then Tab goes on down the list.
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is page.rows[0].edit
    finally:
        page.export_menu.close()
        delete(window)


def test_keys_choose_what_they_show_also_after_the_mouse_chose_in_the_menu(
    app, load, settings, change, sums, weeks, exporter, tmp_path
):
    load.records = [record(1)]
    window = open_exporting(settings, load, change, sums, weeks, exporter)
    try:
        page = window.records
        page.file_dialog = FakeDialog()
        page.file_dialog.answer = str(tmp_path)
        button, menu = page.export_button, page.export_menu
        view = menu.view
        handle = window.windowHandle()

        def press(key):
            QTest.keyClick(handle, key)
            QApplication.processEvents()

        # The mouse chooses the table first.
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        point = view.item_rect(0).center()
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=point)
        for _ in range(3):
            QApplication.processEvents()
        assert exporter.calls == [(tmp_path, Kind.TABLE)]
        # Not a quick second click on the window of Windows.
        QTest.qWait(QApplication.doubleClickInterval() + 100)
        button.setFocus()
        QApplication.processEvents()
        for downs, kind in ((2, Kind.FILE), (1, Kind.TABLE)):
            press(Qt.Key.Key_Return)
            assert menu.isVisible()
            for _ in range(downs):
                press(Qt.Key.Key_Down)
            assert menu.current == downs - 1
            # Once is enough, and it is what they show.
            press(Qt.Key.Key_Return)
            assert not menu.isVisible()
            assert exporter.calls[-1] == (tmp_path, kind)
        assert len(exporter.calls) == 3
    finally:
        page.export_menu.close()
        delete(window)


def test_main_window_gives_the_page_what_exports_and_its_window_of_windows(
    app, load, settings, exporter, tmp_path
):
    load.records = [record(1)]
    window = open_exporting(settings, load, None, None, None, exporter)
    try:
        page = window.records
        # One window of Windows for all pages, which the app closes when it exits.
        assert page.file_dialog is window.timing.file_dialog
        calls = []

        def choose(owner, *args):
            calls.append(owner)
            return str(tmp_path)

        page.file_dialog = SimpleNamespace(choose=choose)
        page.export_menu.actions()[1].trigger()
        assert calls == [int(window.winId())]
        assert exporter.calls == [(tmp_path, Kind.FILE)]
        assert export_said(page) == ["exported"]
    finally:
        delete(window)
    # Without it, as before.
    window = MainWindow(settings, load)
    try:
        assert window.records.export_button is None
    finally:
        delete(window)


@pytest.mark.parametrize("error", [None, ERRORS[1]])
def test_export_fits_in_the_smallest_window(
    app, load, settings, change, sums, weeks, exporter, tmp_path, error
):
    load.records = [record(1)]
    window = open_exporting(settings, load, change, sums, weeks, exporter)
    try:
        window.resize(1, 1)
        for _ in range(3):
            QApplication.processEvents()
        assert window.width() <= 640
        page = window.records
        page.file_dialog = FakeDialog()
        exporter.error = error
        export_as(page, Kind.TABLE, str(tmp_path / ("a" * 200)))
        name = "export_failed" if error else "exported"
        assert export_said(page) == [name]
        assert page.area.horizontalScrollBar().maximum() == 0
        for widget in (page.heading, page.export_button):
            page.area.ensureWidgetVisible(widget, 0, 0)
            QApplication.processEvents()
            assert window.rect().contains(place(widget, window))
            assert widget.width() >= widget.sizeHint().width()
            assert widget.height() >= widget.sizeHint().height()
        (bar,) = getattr(page, name).findChildren(ErrorBar)
        for label in bar.findChildren(QLabel):
            assert label.height() >= label.heightForWidth(label.width())
        # Below the list, at the margins of the page, like the others.
        area, edge = place(bar, page), page.rect().adjusted(24, 0, -24, -24)
        assert (area.left(), area.right(), area.bottom()) == (
            edge.left(),
            edge.right(),
            edge.bottom(),
        )
        assert area.top() - place(page.area, page).bottom() - 1 == 4
    finally:
        delete(window)


# Deleting records.


class Deleter:
    """Deletes the records of a loader like a session would, or raises errors."""

    def __init__(self, load):
        self.load = load
        self.calls = []
        # What each of the next calls raises, or None to work.
        self.errors = []

    def __call__(self, record):
        self.calls.append(record)
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        if record not in self.load.records:
            raise RecordChangedError("not what was read")
        self.load.records.remove(record)


class Timing:
    """Says whether a record is of the automatic timing that is going on."""

    def __init__(self):
        # The sessions of the records that are.
        self.sessions = set()
        self.asked = []

    def __call__(self, record):
        self.asked.append(record)
        return record.session_id in self.sessions


@pytest.fixture
def deleter(load):
    return Deleter(load)


@pytest.fixture
def timing():
    return Timing()


@pytest.fixture
def deletable(app, load, settings, change, deleter, timing):
    """A page that can change and delete records, with three of them at first."""
    widget = RecordsPage(load, settings, change, delete=deleter, ends_timing=timing)
    widget.set_accent(ACCENT)
    widget.resize(580, 520)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    delete(widget)


def question(page):
    """Return the question that is open, and its buttons from left to right."""
    QApplication.processEvents()
    (box,) = page.window().findChildren(QMessageBox)
    assert box.isVisible()
    # Like the other questions, so that the floating window can still be used.
    assert box.windowModality() == Qt.WindowModality.WindowModal
    return box, sorted(box.buttons(), key=lambda b: b.mapTo(box, QPoint()).x())


def no_question(page):
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return page.window().findChildren(QMessageBox) == []


def ask_to_delete(page, index=0):
    """Open the editor of a row, and click its button for deleting."""
    editor = open_editor(page, index)
    click_to_delete(editor)
    return editor


def click_to_delete(editor):
    # A real click also gives it the keyboard.
    editor.delete_button.setFocus()
    click(editor.delete_button)


def answer(page, how):
    box, (confirm, cancel) = question(page)
    if how == "delete":
        confirm.click()
    elif how == "cancel":
        cancel.click()
    elif how == "escape":
        QTest.keyClick(box, Qt.Key.Key_Escape)
    else:
        # Otherwise, the app could not exit.
        assert box.close()
    for _ in range(3):
        QApplication.processEvents()
    assert no_question(page)
    activate_again(page)


def activate_again(page):
    """Like Windows, which activates the window again after its question."""
    page.window().activateWindow()
    QApplication.processEvents()


QUESTION = "删除这条记录？"
# Of the second record, which is manual.
DETAILS = "2026年12月3日 星期四 14:05 – 14:47\nA · x · {source} · 0:42:13\n\n"
FOREVER = "删除后无法撤销。"
ENDS = "该记录为进行中的自动计时，计时将被截断。"


def test_editor_offers_deleting_only_with_something_that_deletes(editable, deletable):
    assert open_editor(editable).delete_button is None
    button = open_editor(deletable).delete_button
    assert button.isVisible()
    assert button.text() == "删除"


def test_deleting_asks_first_and_names_the_record(deletable, deleter, timing, change):
    row = deletable.rows[1]
    editor = ask_to_delete(deletable, 1)
    box, buttons = question(deletable)
    assert box.text() == STRINGS["records.delete_title"] == QUESTION
    assert box.informativeText() == DETAILS.format(source="手动") + FOREVER
    # Names are not read as HTML.
    assert box.textFormat() == Qt.TextFormat.PlainText
    (label,) = [x for x in box.findChildren(QLabel) if x.text() == box.informativeText()]
    assert label.textFormat() == Qt.TextFormat.PlainText
    # The safe one is last, and is used by default.
    assert [button.text() for button in buttons] == ["删除", "取消"]
    assert box.defaultButton() is box.escapeButton() is buttons[1]
    assert timing.asked == [row.record]
    assert deleter.calls == change.calls == []
    # The editor stays open next to its row meanwhile.
    assert deletable.editor is editor and editor.isVisible()
    assert deletable.rows[1] is row
    answer(deletable, "cancel")


@pytest.mark.parametrize("index", [0, 1, 2])
def test_confirming_deletes_only_that_record_and_shows_the_others(
    deletable, load, deleter, change, index
):
    before = list(load.records)
    ask_to_delete(deletable, index)
    limits = len(load.limits)
    answer(deletable, "delete")
    assert deleter.calls == [before[index]]
    assert change.calls == []
    assert deletable.editor is None and editors(deletable) == []
    assert shown_problems(deletable) == []
    # Read again at once.
    assert len(load.limits) == limits + 1
    assert [row.record for row in deletable.rows] == before[:index] + before[index + 1 :]
    assert listed(deletable) == [
        [TITLES[0], 2, TITLES[1], 1],
        [TITLES[0], 3, TITLES[1], 1],
        [TITLES[0], 3, 2],
    ][index]
    # The keyboard is at the row that took its place, or at the last one.
    rows = deletable.rows
    assert deletable.window().focusWidget() is rows[min(index, 1)].edit
    # And nothing else looks open.
    other = rows[1 - min(index, 1)]
    other.edit.setFocus()
    QApplication.processEvents()
    assert [painted(row.edit) for row in rows] == [row is other for row in rows]
    wait()
    # The next one can be deleted too.
    ask_to_delete(deletable)
    answer(deletable, "delete")
    assert len(deletable.rows) == 1
    assert len(deleter.calls) == 2


@pytest.mark.parametrize("how", ["cancel", "escape", "close"])
def test_question_that_is_not_confirmed_deletes_nothing(
    deletable, load, deleter, change, how
):
    row = deletable.rows[1]
    editor = open_editor(deletable, 1)
    chosen(editor, "B")
    click_to_delete(editor)
    limits = len(load.limits)
    answer(deletable, how)
    assert deleter.calls == change.calls == []
    assert len(load.limits) == limits
    assert deletable.rows[1] is row
    assert shown_problems(deletable) == []
    # Back in the editor, as it was.
    assert deletable.editor is editor and editors(deletable) == [editor]
    assert editor.choice == ["B", "x"]
    assert deletable.window().focusWidget() is editor.delete_button
    assert not deletable._outside and not deletable._menu
    # Which still works as before.
    QTest.keyClick(editor.delete_button, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert deletable.editor is None
    assert QApplication.focusWidget() is row.edit
    wait()
    ask_to_delete(deletable, 1)
    answer(deletable, "delete")
    assert deleter.calls == [row.record]


def test_deleting_the_only_record_leaves_the_page_empty(deletable, load, deleter):
    load.records = [record(1)]
    deletable.refresh()
    ask_to_delete(deletable)
    answer(deletable, "delete")
    assert deleter.calls == [record(1)]
    assert deletable.rows == []
    assert deletable.editor is None
    assert shown_problems(deletable) == []


DELETE_PROBLEM_TEXTS = {
    "delete_unsaved": ("", "计时尚未保存，请稍后重试"),
    "delete_changed": ("删除失败：记录有变化", "列表已更新，请重试"),
    "delete_not_saved": ("删除失败", "记录文件可能被其他程序占用，请重试"),
}


@pytest.mark.parametrize(
    ("errors", "problem", "calls"),
    [
        ([UnsavedSessionError("not saved yet")], "delete_unsaved", 1),
        ([sqlite3.OperationalError("database is locked")], "delete_not_saved", 1),
        ([PermissionError("denied")], "delete_not_saved", 1),
        # It is tried again with the record as it is now.
        ([RecordChangedError("gone"), RecordChangedError("gone")], "delete_changed", 2),
        ([RecordChangedError("gone"), UnsavedSessionError("not yet")], "delete_unsaved", 2),
        ([RecordChangedError("gone"), OSError("disk")], "delete_not_saved", 2),
    ],
)
def test_page_says_why_a_record_was_not_deleted(
    deletable, load, deleter, errors, problem, calls
):
    deleter.errors = list(errors)
    ask_to_delete(deletable, 1)
    limits = len(load.limits)
    answer(deletable, "delete")
    assert len(deleter.calls) == calls
    assert shown_problems(deletable) == [problem]
    bar = deletable.problems[problem]
    texts = DELETE_PROBLEM_TEXTS[problem]
    assert tuple(label.text() for label in bar.findChildren(QLabel)) == texts
    assert (STRINGS.get(f"records.{problem}", ""), STRINGS[f"records.{problem}_hint"]) == texts
    # A problem without a title only has the other line.
    assert [label.isVisible() for label in bar.findChildren(QLabel)] == [bool(texts[0]), True]
    # The editor is closed, and the list shows that the record is still there.
    assert deletable.editor is None and editors(deletable) == []
    assert len(load.limits) > limits
    assert deletable.rows[1].record == record(2)
    assert deletable.window().focusWidget() is deletable.rows[1].edit
    # Below the list, where it can always be seen.
    assert deletable.rect().contains(place(bar, deletable))
    assert place(bar, deletable).top() >= place(deletable.area, deletable).bottom()
    wait()

    # It goes away when the user tries again, and stays away if that works.
    editor = open_editor(deletable, 1)
    assert shown_problems(deletable) == []
    click_to_delete(editor)
    answer(deletable, "delete")
    assert shown_problems(deletable) == []
    assert [row.record.id for row in deletable.rows] == [3, 1]


def test_problems_of_changing_and_deleting_are_not_shown_together(
    deletable, change, deleter
):
    change.errors = [UnsavedSessionError("not saved yet")]
    click(open_editor(deletable).save_button)
    assert shown_problems(deletable) == ["unsaved"]
    wait()
    deleter.errors = [UnsavedSessionError("not saved yet")]
    ask_to_delete(deletable)
    answer(deletable, "delete")
    assert shown_problems(deletable) == ["delete_unsaved"]
    wait()
    click(open_editor(deletable).save_button)
    assert shown_problems(deletable) == []


def test_other_errors_of_deleting_are_not_hidden(deletable, deleter, errors):
    deleter.errors = [RuntimeError("broken")]
    ask_to_delete(deletable)
    answer(deletable, "delete")
    assert [str(error) for error in errors] == ["broken"]


def test_record_with_another_number_is_found_again_and_deleted(deletable, load, deleter):
    ask_to_delete(deletable, 1)
    # Its session was saved again, with more time and another number.
    again = record(2)._replace(id=9, duration_ms=50 * 60_000)
    load.records[1] = again
    answer(deletable, "delete")
    assert deleter.calls == [record(2), again]
    assert shown_problems(deletable) == []
    assert [row.record.id for row in deletable.rows] == [3, 1]
    assert deletable.window().focusWidget() is deletable.rows[1].edit


@pytest.mark.parametrize("left", ["none", "two", "other step", "other day"])
def test_record_that_is_not_found_again_is_not_deleted(deletable, load, deleter, left):
    ask_to_delete(deletable, 1)
    again = record(2)._replace(id=9)
    load.records[1:2] = {
        "none": [],
        # This cannot be, and it is not known which one is meant.
        "two": [again, again._replace(id=10)],
        "other step": [again._replace(step="y")],
        "other day": [again._replace(day=DAYS[1])],
    }[left]
    expected = list(load.records)
    answer(deletable, "delete")
    assert deleter.calls == [record(2)]
    assert shown_problems(deletable) == ["delete_changed"]
    assert [row.record for row in deletable.rows] == expected


def test_question_says_that_automatic_timing_that_is_going_on_ends(
    deletable, load, timing
):
    load.records[1] = record(2, source=Source.AUTO)
    deletable.refresh()
    timing.sessions = {"s2"}
    ask_to_delete(deletable, 1)
    box, _ = question(deletable)
    assert box.informativeText() == DETAILS.format(source="自动") + ENDS + FOREVER
    answer(deletable, "cancel")
    # Not for the others.
    deletable.close_editor()
    wait()
    ask_to_delete(deletable, 2)
    box, _ = question(deletable)
    text = box.informativeText()
    assert text.startswith(TITLES[1] + " 14:05 – 14:47\n")
    assert text.endswith("\n\n" + FOREVER)
    assert ENDS not in text
    answer(deletable, "cancel")


def test_question_still_deletes_its_record_after_the_editor_closed(
    deletable, deleter, errors
):
    ask_to_delete(deletable, 1)
    # For example, the list scrolled because it got shorter.
    deletable.close_editor()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert deletable.findChildren(RecordEditor) == []
    answer(deletable, "delete")
    assert deleter.calls == [record(2)]
    assert errors == []
    assert deletable.editor is None
    assert [row.record.id for row in deletable.rows] == [3, 1]


def test_statistics_and_heat_map_are_read_again_after_deleting(
    app, load, settings, change, sums, weeks, deleter
):
    page = RecordsPage(load, settings, change, sums, weeks, delete=deleter)
    try:
        page.resize(580, 820)
        load.records = [record(2), record(1, DAYS[1])]
        show(page)
        page.activateWindow()
        ask_to_delete(page)
        sums.times = {("C", "y"): 42 * MINUTE}
        weeks.times = {}
        answer(page, "delete")
        assert deleter.calls == [record(2)]
        assert shown(page) == ["本周共 42m", "C"]
        assert page.heat.summary.text() == "近一年无记录"
    finally:
        delete(page)


def test_keyboard_deletes_a_record_and_answers_the_question(
    app, load, settings, change, deleter
):
    load.records = [record(3), record(2), record(1, DAYS[1])]
    window = MainWindow(settings, load, change, delete=deleter)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records

        def press(key, target=window, modifier=Qt.KeyboardModifier.NoModifier):
            # Like the keyboard, which the window gets first.
            QTest.keyClick(target.windowHandle(), key, modifier)
            for _ in range(3):
                QApplication.processEvents()

        page.rows[1].edit.setFocus()
        press(Qt.Key.Key_Return)
        editor = page.editor
        assert editor and editor.record == record(2)
        for _ in range(20):
            if window.focusWidget() is editor.delete_button:
                break
            press(Qt.Key.Key_Tab)
        assert window.focusWidget() is editor.delete_button
        assert window.keyboard.frame.widget() is editor.delete_button
        press(Qt.Key.Key_Return)
        box, (confirm, cancel) = question(page)
        box.activateWindow()
        QApplication.processEvents()
        # The safe answer has the keyboard at first.
        assert box.focusWidget() is cancel
        press(Qt.Key.Key_Return, box)
        assert no_question(page)
        activate_again(page)
        assert deleter.calls == []
        assert window.focusWidget() is editor.delete_button
        # Again, and then the other answer.
        press(Qt.Key.Key_Return)
        box, (confirm, cancel) = question(page)
        box.activateWindow()
        QApplication.processEvents()
        for _ in range(5):
            if box.focusWidget() is confirm:
                break
            press(Qt.Key.Key_Tab, box)
        assert box.focusWidget() is confirm
        press(Qt.Key.Key_Return, box)
        assert no_question(page)
        activate_again(page)
        assert deleter.calls == [record(2)]
        assert page.editor is None
        assert page.rows[1].record == record(1, DAYS[1])
        assert window.focusWidget() is page.rows[1].edit
        # The keyboard goes on from there.
        assert window.keyboard.frame.widget() is page.rows[1].edit
        press(Qt.Key.Key_Tab, modifier=Qt.KeyboardModifier.NoModifier)
        assert window.focusWidget() is not page.rows[1].edit
    finally:
        delete(window)


def test_main_window_gives_the_page_what_deletes_records(
    app, load, settings, change, deleter, timing
):
    load.records = [record(2)]
    window = MainWindow(settings, load, change, delete=deleter, ends_timing=timing)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        ask_to_delete(page)
        box, _ = question(page)
        # A question of the window itself.
        assert box.parentWidget() is window
        answer(page, "delete")
        assert deleter.calls == timing.asked == [record(2)]
        assert page.rows == []
    finally:
        delete(window)
    # Without it, as before.
    load.records = [record(2)]
    window = MainWindow(settings, load, change)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        assert open_editor(window.records).delete_button is None
    finally:
        delete(window)


@pytest.mark.parametrize(
    ("errors", "problem"),
    [
        ([RecordChangedError("gone"), RecordChangedError("gone")], "delete_changed"),
        ([UnsavedSessionError("not saved yet")], "delete_unsaved"),
        ([ERRORS[1]], "delete_not_saved"),
    ],
)
def test_deleting_fits_in_the_smallest_window(
    app, load, settings, change, deleter, errors, problem
):
    load.records = many(STEP + 1)
    window = MainWindow(settings, load, change, delete=deleter)
    try:
        window.open()
        window.resize(1, 1)
        for _ in range(3):
            QApplication.processEvents()
        assert window.width() <= 640
        page = window.records
        editor = open_editor(page)
        button = editor.delete_button
        for widget in (editor, button, editor.save_button, editor.cancel_button):
            assert window.rect().contains(place(widget, window))
        assert button.width() >= button.sizeHint().width()
        deleter.errors = list(errors)
        click_to_delete(editor)
        answer(page, "delete")
        assert shown_problems(page) == [problem]
        (bar,) = page.problems[problem].findChildren(ErrorBar)
        for label in bar.findChildren(QLabel):
            assert label.height() >= label.heightForWidth(label.width())
        # Below the list, at the margins of the page, like the others.
        area, edge = place(bar, page), page.rect().adjusted(24, 0, -24, -24)
        assert (area.left(), area.right(), area.bottom()) == (
            edge.left(),
            edge.right(),
            edge.bottom(),
        )
    finally:
        delete(window)


# Changing the time of a record, and adding records (F16).

HOUR = 60 * MINUTE
TIME_PROBLEMS = {
    "conflict": (
        "修改失败：已存在相同分类和进度的记录",
        "请更换分类或进度，或先处理那条记录",
    ),
    "invalid": ("保存失败：时间无效", "请检查日期、开始时间和时长"),
    "add_not_saved": (
        "新建失败",
        "记录文件可能被其他程序占用，请重试",
    ),
}


def fields_of(editor):
    return tuple(
        field.text()
        for field in (editor.date_field, editor.start_field, editor.duration_field)
    )


def test_editor_shows_the_time_of_the_record_and_saves_another(
    editable, load, change
):
    editor = open_editor(editable, 1)
    assert fields_of(editor) == ("2026年12月3日", "14:05", "0:42")
    editor.start_field.setTime(QTime(15, 0))
    click(editor.save_button)
    # The duration is that of the record when it is saved.
    assert change.calls == [(record(2), "A", "x", at(DAYS[0], "15:00"), None)]
    assert editable.editor is None and editors(editable) == []
    assert shown_problems(editable) == []
    # Later than the other one of its day now.
    assert listed(editable) == [TITLES[0], 2, 3, TITLES[1], 1]
    row = editable.rows[0]
    assert row.when.text() == "15:00 – 15:42"
    assert QApplication.focusWidget() is row.edit


def test_record_with_another_day_is_listed_on_that_day(editable, load, change):
    editor = open_editor(editable, 0)
    editor.date_field.setDate(QDate(2026, 12, 2))
    editor.duration_field.setTime(QTime(1, 0))
    click(editor.save_button)
    first = record(3, category="A", step="y")
    assert change.calls == [(first, "A", "y", at(DAYS[1], "14:05"), HOUR)]
    assert listed(editable) == [TITLES[0], 2, TITLES[1], 3, 1]
    moved = editable.rows[1]
    assert moved.record.day == DAYS[1]
    assert moved.when.text() == "14:05 – 15:05"
    # The keyboard goes with it.
    assert QApplication.focusWidget() is moved.edit


def test_record_found_again_keeps_its_own_times_unless_others_were_given(
    editable, load, change
):
    editor = open_editor(editable, 1)
    editor.duration_field.setTime(QTime(1, 0))
    # Its session was saved again, with more time and another number.
    again = record(2)._replace(id=9, duration_ms=50 * MINUTE)
    load.records[1] = again
    click(editor.save_button)
    assert change.calls == [
        (record(2), "A", "x", None, HOUR),
        (again, "A", "x", None, HOUR),
    ]
    assert shown_problems(editable) == []
    (row,) = [row for row in editable.rows if row.record.id == 9]
    assert row.record.duration_ms == HOUR


@pytest.mark.parametrize(
    ("raised", "problem", "calls"),
    [
        ([RecordConflictError("same texts that day")], "conflict", 1),
        ([ValueError("not valid")], "invalid", 1),
        ([RecordChangedError("gone"), ValueError("not valid")], "invalid", 2),
    ],
)
def test_page_says_why_a_time_was_not_saved(
    editable, load, change, errors, raised, problem, calls
):
    change.errors = list(raised)
    editor = open_editor(editable, 1)
    editor.start_field.setTime(QTime(15, 0))
    limits = len(load.limits)
    click(editor.save_button)
    # Nothing is raised where Qt called the page.
    assert errors == []
    assert len(change.calls) == calls
    assert shown_problems(editable) == [problem]
    bar = editable.problems[problem]
    texts = tuple(label.text() for label in bar.findChildren(QLabel))
    assert texts == TIME_PROBLEMS[problem]
    assert (STRINGS.get(f"records.{problem}", ""), STRINGS[f"records.{problem}_hint"]) == texts
    # A problem without a title only has the other line.
    assert [label.isVisible() for label in bar.findChildren(QLabel)] == [bool(texts[0]), True]
    assert editable.editor is None
    assert len(load.limits) > limits
    assert editable.rows[1].record == record(2)
    wait()
    # It goes away when the user tries again.
    open_editor(editable, 1)
    assert shown_problems(editable) == []


def test_editor_is_never_higher_than_the_page(editable, load, settings):
    steps = [f"step {number}" for number in range(14)]
    settings.options = Options({"A": None, "B": steps}, ["x", "y"])
    editable.resize(580, 280)
    show(editable)
    editor = open_editor(editable)
    chosen(editor, "B")
    assert editor.height() == 280 - 2 * 8
    assert editable.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())
    for button in (editor.save_button, editor.cancel_button):
        assert editable.rect().contains(place(button, editable))
    # With room, it is as high as it needs, and does not scroll.
    editable.close_editor()
    editable.resize(580, 900)
    show(editable)
    editor = open_editor(editable)
    chosen(editor, "B")
    assert editor.height() < 900 - 2 * 8
    assert editor.scroll.verticalScrollBar().maximum() == 0


class Adder:
    """Adds records to a loader like a session would, or raises errors."""

    def __init__(self, load):
        self.load = load
        self.calls = []
        # What each of the next calls raises, or None to work.
        self.errors = []

    def __call__(self, category, step, start, duration):
        self.calls.append((category, step, start, duration))
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        day = days_of_time(start, duration)[0][0].isoformat()
        records = self.load.records
        number = max((r.id for r in records), default=0) + 1
        new = Record(
            number, f"new{number}", Source.MANUAL, category, step, day,
            start, start + duration, duration,
        )
        records.append(new)
        records.sort(key=lambda r: (r.day, r.started_at, r.id), reverse=True)
        return new


@pytest.fixture
def adder(load):
    return Adder(load)


@pytest.fixture
def addable(app, load, settings, change, deleter, adder):
    """A page that can change, delete and add records, with three at first."""
    widget = RecordsPage(load, settings, change, delete=deleter, add=adder)
    widget.set_accent(ACCENT)
    widget.resize(580, 620)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    delete(widget)


def open_new(page):
    click(page.add_button)
    wait()
    assert page.editor
    return page.editor


def test_quick_click_on_the_button_for_adding_after_a_window_closed_does_nothing(
    addable,
):
    """The first one was on a button of the window, like the question about
    deleting a record."""
    page = addable
    page._clicks.block()
    QTest.mouseClick(page.add_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert page.editor is None
    # Later, it works again.
    wait()
    QTest.mouseClick(page.add_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert page.editor


def test_page_cannot_add_without_something_that_adds(page, editable, deletable):
    for widget in (page, editable, deletable):
        assert widget.add_button is None
        texts = [button.text() for button in widget.findChildren(QPushButton)]
        assert STRINGS["records.new"] not in texts
    # The title of the list stays as it was.
    assert not hasattr(page, "heading")


def test_button_for_adding_is_at_the_end_of_the_title_of_the_list(addable):
    page, button = addable, addable.add_button
    assert button.text() == STRINGS["records.new"] == "新建"
    assert page.heading.text() == "记录"
    title, area, first = (
        place(widget, page) for widget in (page.heading, button, page.rows[0].header)
    )
    column = place(page.list, page)
    assert area.top() == 8
    assert area.right() == column.right()
    assert title.left() == first.left() == column.left()
    assert area.width() == button.sizeHint().width()
    assert first.top() - area.bottom() - 1 == 12
    assert abs(title.center().y() - area.center().y()) <= 1
    # It scrolls with the list.
    assert page.area.widget().isAncestorOf(button)


def test_button_for_adding_is_before_the_one_for_exporting(
    app, load, settings, change, sums, weeks, exporter, adder
):
    page = RecordsPage(
        load, settings, change, sums, weeks, exporter, FakeDialog(), add=adder
    )
    try:
        page.resize(580, 820)
        load.records = [record(1)]
        show(page)
        new, export = place(page.add_button, page), place(page.export_button, page)
        assert export.right() == place(page.list, page).right()
        assert export.left() - new.right() - 1 == 8
        assert new.center().y() == export.center().y()
        assert new.height() == export.height()
    finally:
        page.export_menu.close()
        delete(page)


def test_button_opens_an_editor_for_a_new_record_below_it(addable, adder, change):
    editor = open_new(addable)
    assert editors(addable) == [editor]
    assert editor.record is None
    assert editor.findChildren(StrongBodyLabel)[0].text() == "新建记录"
    # The page can delete records, but this one is not saved yet.
    assert editor.delete_button is None
    assert editor.choice == ["", ""]
    assert [b.text() for b in editor.category_buttons] == ["A", "B", "C"]
    button = place(addable.add_button, addable)
    assert editor.geometry().top() == button.bottom() + 1 + 4
    assert editor.geometry().right() == button.right()
    assert addable.rect().contains(editor.geometry())
    # The keyboard is at its first field.
    assert QApplication.focusWidget() is editor.date_field
    assert adder.calls == change.calls == []
    image = editor.save_button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == ACCENT.name()


def test_saving_a_new_record_adds_it_and_shows_it(addable, load, adder, change):
    editor = open_new(addable)
    chosen(editor, "B")
    chosen(editor, "own", row=1)
    editor.date_field.setDate(QDate(2026, 12, 3))
    editor.start_field.setTime(QTime(16, 0))
    editor.duration_field.setTime(QTime(0, 30))
    limits = len(load.limits)
    click(editor.save_button)
    assert adder.calls == [("B", "own", at(DAYS[0], "16:00"), 30 * MINUTE)]
    assert change.calls == []
    assert addable.editor is None and editors(addable) == []
    assert shown_problems(addable) == []
    assert len(load.limits) == limits + 1
    assert listed(addable) == [TITLES[0], 4, 3, 2, TITLES[1], 1]
    new = addable.rows[0]
    assert new.title.text() == "B · own"
    assert new.source.text() == "手动"
    assert new.when.text() == "16:00 – 16:30"
    # The keyboard is back where it was.
    assert QApplication.focusWidget() is addable.add_button
    wait()
    # Another one starts again.
    editor = open_new(addable)
    assert editor.choice == ["", ""]


@pytest.mark.parametrize("how", ["cancel", "escape", "outside"])
def test_cancelling_a_new_record_adds_nothing(addable, load, adder, how):
    editor = open_new(addable)
    chosen(editor, "B")
    rows = list(addable.rows)
    if how == "cancel":
        click(editor.cancel_button)
    elif how == "escape":
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    else:
        click(addable.rows[2])
    for _ in range(3):
        QApplication.processEvents()
    assert adder.calls == []
    assert addable.editor is None and editors(addable) == []
    assert addable.rows == rows
    if how != "outside":
        assert QApplication.focusWidget() is addable.add_button


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (OSError("disk"), "add_not_saved"),
        (sqlite3.OperationalError("database is locked"), "add_not_saved"),
        (ValueError("not valid"), "invalid"),
    ],
)
def test_page_says_why_a_new_record_was_not_added(
    addable, load, adder, errors, error, problem
):
    adder.errors = [error]
    editor = open_new(addable)
    limits = len(load.limits)
    click(editor.save_button)
    assert errors == []
    assert len(adder.calls) == 1
    assert shown_problems(addable) == [problem]
    bar = addable.problems[problem]
    texts = tuple(label.text() for label in bar.findChildren(QLabel))
    assert texts == TIME_PROBLEMS[problem]
    assert addable.editor is None
    assert len(load.limits) > limits
    assert len(addable.rows) == 3
    # Below the list, where it can always be seen.
    assert place(bar, addable).top() >= place(addable.area, addable).bottom()
    wait()
    open_new(addable)
    assert shown_problems(addable) == []


def test_other_errors_of_adding_are_not_hidden(addable, adder, errors):
    adder.errors = [RuntimeError("broken")]
    editor = open_new(addable)
    click(editor.save_button)
    assert [str(error) for error in errors] == ["broken"]


def test_only_one_editor_is_open_for_rows_and_new_records(addable, adder):
    editor = open_editor(addable, 1)
    # Not with the mouse, which would only close this one.
    addable.add_button.click()
    QApplication.processEvents()
    assert addable.editor is not editor
    assert addable.editor.record is None
    assert editors(addable) == [addable.editor]
    addable.rows[1].edit.click()
    QApplication.processEvents()
    assert addable.editor.record == addable.rows[1].record
    assert editors(addable) == [addable.editor]
    # A click on the button while its editor is open only closes it.
    addable.close_editor()
    wait()
    open_new(addable)
    click(addable.add_button)
    assert addable.editor is None


def test_statistics_and_heat_map_are_read_again_after_adding(
    app, load, settings, change, sums, weeks, adder
):
    page = RecordsPage(load, settings, change, sums, weeks, add=adder)
    try:
        page.resize(580, 820)
        load.records = [record(2), record(1, DAYS[1])]
        show(page)
        page.activateWindow()
        editor = open_new(page)
        sums.times = {("C", "y"): 42 * MINUTE}
        weeks.times = {}
        click(editor.save_button)
        assert len(adder.calls) == 1
        assert shown(page) == ["本周共 42m", "C"]
        assert page.heat.summary.text() == "近一年无记录"
    finally:
        delete(page)


def test_tab_goes_from_the_statistics_to_adding_and_exporting_and_down_the_list(
    app, load, settings, change, sums, weeks, exporter, adder
):
    page = RecordsPage(
        load, settings, change, sums, weeks, exporter, FakeDialog(), add=adder
    )
    try:
        page.resize(580, 820)
        load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
        show(page)
        page.activateWindow()
        stops = [
            *page.statistics.tab_stops(),
            page.select_button,
            page.add_button,
            page.export_button,
            *(row.edit for row in page.rows),
        ]
        stops[0].setFocus()
        for following in stops[1:]:
            QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
            assert QApplication.focusWidget() is following
        for previous in reversed(stops[:-1]):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
            assert QApplication.focusWidget() is previous
    finally:
        page.export_menu.close()
        delete(page)


def test_new_record_can_be_added_with_the_keyboard(app, load, settings, change, adder):
    load.records = [record(1)]
    window = MainWindow(settings, load, change, add=adder)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        handle = window.windowHandle()

        def press(key, modifier=Qt.KeyboardModifier.NoModifier):
            # Like the keyboard, which the window gets first.
            QTest.keyClick(handle, key, modifier)
            QApplication.processEvents()

        for _ in range(12):
            press(Qt.Key.Key_Tab)
            if window.focusWidget() is page.add_button:
                break
        assert window.focusWidget() is page.add_button
        assert window.keyboard.frame.widget() is page.add_button
        press(Qt.Key.Key_Return)
        editor = page.editor
        assert editor and editor.record is None
        assert window.focusWidget() is editor.date_field
        # Typed into the fields, which Tab goes through one by one.
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is editor.start_field
        QTest.keyClicks(editor.start_field, "0930")
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is editor.duration_field
        # Its minutes depend on the time of day.
        editor.duration_field.setTime(QTime(1, 0))
        QTest.keyClicks(editor.duration_field, "2")
        assert fields_of(editor)[1:] == ("09:30", "2:00")
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is editor.category_buttons[0]
        press(Qt.Key.Key_Return)
        assert editor.choice == ["A", ""]
        editor.save_button.setFocus()
        press(Qt.Key.Key_Return)
        (call,) = adder.calls
        assert call[:2] == ("A", "")
        assert call[3] == 2 * HOUR
        assert page.editor is None
        assert window.focusWidget() is page.add_button
        # Escape closes it without adding.
        press(Qt.Key.Key_Return)
        assert page.editor
        press(Qt.Key.Key_Escape)
        assert page.editor is None
        assert len(adder.calls) == 1
        assert window.focusWidget() is page.add_button
        assert window.keyboard.frame.widget() is page.add_button
    finally:
        delete(window)


def test_main_window_gives_the_page_what_adds_records(app, load, settings, change, adder):
    load.records = [record(1)]
    window = MainWindow(settings, load, change, add=adder)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        editor = open_new(page)
        click(editor.save_button)
        assert len(adder.calls) == 1
        assert len(page.rows) == 2
    finally:
        delete(window)
    # Without it, as before.
    window = MainWindow(settings, load, change)
    try:
        assert window.records.add_button is None
    finally:
        delete(window)


@pytest.mark.parametrize("error", [None, OSError("disk")])
def test_adding_fits_in_the_smallest_window(
    app, load, settings, change, deleter, adder, error
):
    load.records = many(STEP + 1)
    window = MainWindow(settings, load, change, delete=deleter, add=adder)
    try:
        window.open()
        window.resize(1, 1)
        for _ in range(3):
            QApplication.processEvents()
        assert window.width() <= 640
        page = window.records
        page.area.ensureWidgetVisible(page.add_button, 0, 0)
        QApplication.processEvents()
        assert window.rect().contains(place(page.add_button, window))
        for opened in (open_new, open_editor):
            editor = opened(page)
            assert window.rect().contains(place(editor, window))
            assert page.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())
            for button in (editor.save_button, editor.cancel_button):
                assert window.rect().contains(place(button, window))
                assert button.width() >= button.sizeHint().width()
            # What does not fit scrolls, and the keyboard goes there.
            assert editor.scroll.verticalScrollBar().maximum() > 0
            editor.category_buttons[-1].setFocus()
            editor.focusNextPrevChild(True)
            area = editor.scroll.viewport()
            seen = QRect(area.mapTo(editor, QPoint()), area.size())
            focused = QApplication.focusWidget()
            assert seen.contains(QRect(focused.mapTo(editor, QPoint()), focused.size()))
            page.close_editor()
            wait()
        adder.errors = [error]
        click(open_new(page).save_button)
        problem = "add_not_saved" if error else None
        assert shown_problems(page) == ([problem] if problem else [])
        if problem:
            (bar,) = page.problems[problem].findChildren(ErrorBar)
            for label in bar.findChildren(QLabel):
                assert label.height() >= label.heightForWidth(label.width())
            area, edge = place(bar, page), page.rect().adjusted(24, 0, -24, -24)
            assert (area.left(), area.right(), area.bottom()) == (
                edge.left(),
                edge.right(),
                edge.bottom(),
            )
    finally:
        delete(window)


# Selecting records.


class AllChanger:
    """Changes several records of a loader at once like a session would, or
    raises errors."""

    def __init__(self, load):
        self.load = load
        self.calls = []
        # What each of the next calls raises, or None to work.
        self.errors = []

    def __call__(self, records, category, step):
        self.calls.append((list(records), category, step))
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        found = self.load.records
        if any(record not in found for record in records):
            raise RecordChangedError("not what was read")
        for record in records:
            # None keeps what each record has.
            found[found.index(record)] = record._replace(
                category=record.category if category is None else category,
                step=record.step if step is None else step,
            )


@pytest.fixture
def change_all(load):
    return AllChanger(load)


class AllDeleter:
    """Deletes several records of a loader at once like a session would, or
    raises errors."""

    def __init__(self, load):
        self.load = load
        self.calls = []
        # What each of the next calls raises, or None to work.
        self.errors = []

    def __call__(self, records):
        self.calls.append(list(records))
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        found = self.load.records
        if any(record not in found for record in records):
            raise RecordChangedError("not what was read")
        for record in records:
            found.remove(record)


@pytest.fixture
def delete_all(load):
    return AllDeleter(load)


@pytest.fixture
def selectable(
    app, load, settings, change, deleter, timing, adder, exporter, change_all,
    delete_all,
):
    """A page that can do all there is with records, with three of them."""
    widget = RecordsPage(
        load,
        settings,
        change,
        export=exporter,
        file_dialog=FakeDialog(),
        delete=deleter,
        ends_timing=timing,
        add=adder,
        change_all=change_all,
        delete_all=delete_all,
    )
    widget.set_accent(ACCENT)
    widget.resize(580, 620)
    load.records = [record(3, category="A", step="y"), record(2), record(1, DAYS[1])]
    show(widget)
    widget.activateWindow()
    yield widget
    widget.export_menu.close()
    delete(widget)


def start_selecting(page):
    click(page.select_button)
    wait()
    assert page.selecting


def checked(page):
    return [row.check.isChecked() for row in page.rows]


def heading_shows(page):
    """Return what can be seen at the end of the title of the list."""
    widgets = (
        page.select_button,
        page.add_button,
        page.export_button,
        page.selection_label,
        page.change_selected_button,
        page.delete_selected_button,
        page.done_button,
    )
    return [widget for widget in widgets if widget and widget.isVisible()]


def buttons_of_the_list(page):
    return [page.select_button, page.add_button, page.export_button]


def selection_bar(page):
    return [
        page.selection_label,
        page.change_selected_button,
        page.delete_selected_button,
        page.done_button,
    ]


def test_selecting_shows_check_boxes_instead_of_edit_buttons(selectable):
    page = selectable
    button = page.select_button
    assert isinstance(button, Button)
    assert button.text() == STRINGS["records.select"] == "选择"
    assert not page.selecting
    assert heading_shows(page) == buttons_of_the_list(page)
    # Before the button for adding, like it.
    select, new = place(button, page), place(page.add_button, page)
    assert new.left() - select.right() - 1 == 8
    assert select.center().y() == new.center().y()
    assert select.width() == button.sizeHint().width()
    for row in page.rows:
        assert row.check.isHidden() and not row.edit.isHidden()
    durations = [row.duration.geometry() for row in page.rows]

    start_selecting(page)
    assert heading_shows(page) == selection_bar(page)
    assert page.selection_label.text() == "已选 0 条"
    texts = [button.text() for button in selection_bar(page)[1:]]
    assert texts == ["修改", "删除", "完成"]
    assert texts == [
        STRINGS["records.change_selected"],
        STRINGS["records.delete_selected"],
        STRINGS["records.done"],
    ]
    # In one line at the end of the title, where the buttons were.
    places = [place(widget, page) for widget in selection_bar(page)]
    assert places[-1].right() == place(page.list, page).right()
    assert places[0].left() > place(page.heading, page).right()
    for left, right in pairwise(places):
        assert right.left() - left.right() - 1 == 8
        assert abs(left.center().y() - right.center().y()) <= 1
    for widget in selection_bar(page)[1:]:
        assert isinstance(widget, Button)
        assert widget.width() >= widget.sizeHint().width()
    for row in page.rows:
        check = row.check
        assert isinstance(check, LookCheckBox)
        assert check.isVisible() and not check.isChecked()
        assert check.text() == ""
        assert row.edit.isHidden()
        # At the start of the row, before the times.
        assert check.size() == QSize(20, 20)
        assert check.x() == 16
        assert row.when.x() - check.geometry().right() - 1 == 12
        assert abs(check.geometry().center().y() - row.rect().center().y()) <= 1
    # What follows stays where it was.
    assert [row.duration.geometry() for row in page.rows] == durations
    # Screen readers say which record it is.
    names = [row.check.accessibleName() for row in page.rows]
    assert names == [
        "2026年12月3日 星期四 14:05 – 14:47 A · y",
        "2026年12月3日 星期四 14:05 – 14:47 A · x",
        "2026年12月2日 星期三 14:05 – 14:47 A · x",
    ]


def test_clicking_a_row_checks_it_and_the_page_counts(selectable):
    page = selectable
    start_selecting(page)
    first, second, third = page.rows
    # Anywhere on it, also on its texts, which is easy with a pen.
    click(third)
    click(first.title)
    assert checked(page) == [True, False, True]
    assert page.selected == [first.record, third.record]
    assert page.selection_label.text() == "已选 2 条"
    assert STRINGS["records.selected"] == "已选 {count} 条"
    # Again, to uncheck it.
    click(first.duration)
    assert checked(page) == [False, False, True]
    assert page.selected == [third.record]
    assert page.selection_label.text() == "已选 1 条"
    # On the check box itself too, once.
    click(second.check)
    click(first.when)
    assert checked(page) == [True, True, True]
    assert page.selected == [first.record, second.record, third.record]
    assert page.selection_label.text() == "已选 3 条"
    # Also where Qt finds the row itself.
    QTest.mouseClick(third.source, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert checked(page) == [True, True, False]
    assert page.selection_label.text() == "已选 2 条"


def click_again(page, widget):
    """Click quickly where the widget was, like the second click of a double
    click, on what is there now."""
    position = widget.mapToGlobal(widget.rect().center())
    target = page.childAt(page.mapFromGlobal(position)) or page
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        send_mouse(target, kind, position)
    for _ in range(3):
        QApplication.processEvents()


def test_quick_second_click_does_not_reach_the_button_that_took_the_place(selectable):
    page = selectable
    wait()
    click(page.select_button)
    assert page.selecting
    click_again(page, page.select_button)
    assert page.selecting
    assert page.selected == []
    wait()
    click(page.done_button)
    assert not page.selecting
    click_again(page, page.done_button)
    assert not page.export_menu.isVisible()
    assert not page.selecting


def test_dragging_out_of_a_row_does_not_check_it(selectable):
    page = selectable
    start_selecting(page)
    row = page.rows[0]
    inside = row.rect().center()
    QTest.mousePress(row, Qt.MouseButton.LeftButton, pos=inside)
    QTest.mouseRelease(
        row, Qt.MouseButton.LeftButton, pos=QPoint(row.width() + 20, inside.y())
    )
    QApplication.processEvents()
    assert not row.check.isChecked()
    assert page.selected == []
    click(row)
    assert row.check.isChecked()


def test_actions_need_a_selected_record(selectable):
    page = selectable
    start_selecting(page)
    actions = page.change_selected_button, page.delete_selected_button
    assert [button.isEnabled() for button in actions] == [False, False]
    assert page.done_button.isEnabled()
    click(page.rows[1])
    assert [button.isEnabled() for button in actions] == [True, True]
    click(page.rows[2])
    assert [button.isEnabled() for button in actions] == [True, True]
    click(page.rows[1])
    assert [button.isEnabled() for button in actions] == [True, True]
    click(page.rows[2])
    assert [button.isEnabled() for button in actions] == [False, False]
    assert page.done_button.isEnabled()


@pytest.mark.parametrize("how", ["done", "escape", "escape on done", "hidden"])
def test_escape_done_and_hiding_the_page_stop_selecting(selectable, how):
    page = selectable
    start_selecting(page)
    click(page.rows[0])
    click(page.rows[2])
    if how == "done":
        # A real click also gives it the keyboard.
        page.done_button.setFocus()
        click(page.done_button)
    elif how == "escape":
        page.rows[1].check.setFocus()
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    elif how == "escape on done":
        page.done_button.setFocus()
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    else:
        show_again(page)
    QApplication.processEvents()
    assert not page.selecting
    assert page.selected == []
    assert checked(page) == [False] * 3
    assert heading_shows(page) == buttons_of_the_list(page)
    assert page.selection_label.text() == "已选 0 条"
    for row in page.rows:
        assert row.check.isHidden() and not row.edit.isHidden()
    # The keyboard stays at the same place, on what is there now.
    if how == "escape":
        assert QApplication.focusWidget() is page.rows[1].edit
    elif how != "hidden":
        assert QApplication.focusWidget() is page.select_button
    # Next time, nothing is checked at first.
    wait()
    start_selecting(page)
    assert checked(page) == [False] * 3
    assert page.selected == []
    assert page.selection_label.text() == "已选 0 条"


def test_keyboard_stays_where_it_was_without_scrolling(selectable, load):
    page = selectable
    load.records = many(40, DAYS[:1])
    page.refresh()
    QApplication.processEvents()
    start_selecting(page)
    scroll = page.area.verticalScrollBar()
    scroll.setValue(scroll.maximum() // 2)
    QApplication.processEvents()
    row = [r for r in page.rows if 200 < place(r, page).top() < 300][0]
    row.check.setFocus()
    position = scroll.value()
    assert position > 0
    QTest.keyClick(row.check, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not page.selecting
    assert QApplication.focusWidget() is row.edit
    assert scroll.value() == position
    # And back.
    page.start_selecting()
    QApplication.processEvents()
    assert QApplication.focusWidget() is row.check
    assert scroll.value() == position


def test_escape_does_nothing_else_while_not_selecting(selectable, load):
    page = selectable
    rows = list(page.rows)
    limits = len(load.limits)
    page.select_button.setFocus()
    QTest.keyClick(page.select_button, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not page.selecting
    assert page.rows == rows
    assert len(load.limits) == limits
    assert heading_shows(page) == buttons_of_the_list(page)
    # It is left to the window.
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
    )
    QApplication.sendEvent(page, event)
    assert not event.isAccepted()


def test_check_boxes_follow_the_system_accent(selectable, load):
    page = selectable
    start_selecting(page)
    click(page.rows[0])

    def colors():
        return {
            (row.check.lightCheckedColor.name(), row.check.darkCheckedColor.name())
            for row in page.rows
        }

    # Those of rows that were made after it was given.
    assert colors() == {(ACCENT.name(), ACCENT.name())}
    # Those of rows that are there already, and of the next ones.
    page.set_accent(QColor("#40a060"))
    assert colors() == {("#40a060", "#40a060")}
    # Beside the check mark.
    assert page.rows[0].check.grab().toImage().pixelColor(4, 16).name() == "#40a060"
    load.records = [r._replace(id=r.id + 10) for r in load.records]
    page.refresh()
    assert colors() == {("#40a060", "#40a060")}


def test_clicking_rows_checks_nothing_while_not_selecting(selectable):
    page = selectable
    click(page.rows[0])
    click(page.rows[1])
    assert page.selected == []
    start_selecting(page)
    assert page.selected == []
    assert checked(page) == [False] * len(page.rows)
    assert page.selection_label.text() == "已选 0 条"


def test_selection_stays_when_the_records_are_read_again(selectable, load):
    page = selectable
    start_selecting(page)
    click(page.rows[0])
    click(page.rows[2])
    # Saved again, with other numbers.
    load.records = [r._replace(id=r.id + 10) for r in load.records]
    old = list(page.rows)
    page.refresh()
    # New rows are only shown now.
    QApplication.processEvents()
    assert all(row not in old for row in page.rows)
    assert page.selected == [load.records[0], load.records[2]]
    assert checked(page) == [True, False, True]
    for row in page.rows:
        assert row.check.isVisible() and row.edit.isHidden()
    assert page.selection_label.text() == "已选 2 条"
    # One of them is gone.
    gone = load.records.pop(0)
    page.refresh()
    assert page.selected == [load.records[1]]
    assert checked(page) == [False, True]
    assert page.selection_label.text() == "已选 1 条"
    # And is not checked if it comes back.
    load.records.insert(0, gone)
    page.refresh()
    assert page.selected == [load.records[2]]
    assert checked(page) == [False, False, True]
    assert page.selection_label.text() == "已选 1 条"
    # Without any that are checked, nothing can be done with them.
    del load.records[2]
    page.refresh()
    assert page.selected == []
    assert page.selection_label.text() == "已选 0 条"
    assert not page.change_selected_button.isEnabled()
    assert not page.delete_selected_button.isEnabled()
    assert page.selecting


def test_more_records_can_be_listed_while_selecting(selectable, load):
    page = selectable
    load.records = many(STEP + 5)
    page.refresh()
    start_selecting(page)
    click(page.rows[0])
    click(page.rows[STEP - 1])
    first = list(page.rows)
    click(page.more)
    assert len(page.rows) == STEP + 5
    assert page.rows[:STEP] == first
    assert page.selected == [load.records[0], load.records[STEP - 1]]
    assert page.selection_label.text() == "已选 2 条"
    for row in page.rows[STEP:]:
        assert row.check.isVisible() and not row.check.isChecked()
        assert row.edit.isHidden()
    click(page.rows[STEP + 2])
    chosen = [load.records[i] for i in (0, STEP - 1, STEP + 2)]
    assert page.selected == chosen
    assert page.selection_label.text() == "已选 3 条"


def test_open_editor_closes_when_selecting_starts(selectable, change, adder):
    page = selectable
    open_editor(page, 1)
    # A click outside of the editor only closes it, as always.
    click(page.select_button)
    assert page.editor is None
    assert not page.selecting
    wait()
    open_editor(page, 1)
    # Not with the mouse, which would only close it.
    page.select_button.click()
    QApplication.processEvents()
    assert page.editor is None and editors(page) == []
    assert page.selecting
    assert page.rows[1].edit.isHidden()
    page.stop_selecting()
    wait()
    # Also the one for a new record.
    open_new(page)
    page.start_selecting()
    QApplication.processEvents()
    assert page.editor is None and editors(page) == []
    assert page.selecting
    assert change.calls == adder.calls == []


def test_editor_does_not_open_while_selecting(selectable, change):
    page = selectable
    start_selecting(page)
    assert all(row.edit.isHidden() for row in page.rows)
    row = page.rows[1]
    for target in (row, row.title, row.check):
        right_click(target)
        real_right_click(target)
        wait()
    # Nor with the menu key, on the check box that has the keyboard.
    row.check.setFocus()
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Keyboard,
        QPoint(5, 5),
        row.check.mapToGlobal(QPoint(5, 5)),
    )
    QApplication.sendEvent(row.check, event)
    QApplication.processEvents()
    # Nor in any other way.
    row.edit.click()
    page.add_button.click()
    QApplication.processEvents()
    assert page.editor is None and editors(page) == []
    # The right clicks did not check it either.
    assert page.selected == []
    assert change.calls == []
    assert QApplication.focusWidget() is row.check


def test_space_checks_the_row_that_has_the_keyboard(selectable):
    page = selectable
    page.select_button.setFocus()
    QTest.keyClick(page.select_button, Qt.Key.Key_Space)
    QApplication.processEvents()
    assert page.selecting
    # The keyboard stays at the same place in the title.
    assert QApplication.focusWidget() is page.done_button
    checks = [row.check for row in page.rows]
    # The buttons that need a checked record are skipped.
    for following in checks:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    QTest.keyClick(checks[1], Qt.Key.Key_Space)
    assert checked(page) == [False, True, False]
    assert page.selected == [page.rows[1].record]
    assert page.selection_label.text() == "已选 1 条"
    # Then they are reached too, in the order that they are seen, and back.
    stops = [*selection_bar(page)[1:], *checks]
    stops[0].setFocus()
    for following in stops[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    for previous in reversed(stops[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
        assert QApplication.focusWidget() is previous
    QTest.keyClick(checks[1], Qt.Key.Key_Space)
    assert page.selected == []
    assert page.selection_label.text() == "已选 0 条"


def test_records_can_be_selected_with_the_keyboard(
    app, load, settings, change, deleter
):
    load.records = [record(3), record(2), record(1, DAYS[1])]
    window = MainWindow(settings, load, change, delete=deleter)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        handle = window.windowHandle()

        def press(key):
            # Like the keyboard, which the window gets first.
            QTest.keyClick(handle, key)
            QApplication.processEvents()

        for _ in range(12):
            press(Qt.Key.Key_Tab)
            if window.focusWidget() is page.select_button:
                break
        assert window.focusWidget() is page.select_button
        press(Qt.Key.Key_Return)
        assert page.selecting
        assert window.focusWidget() is page.done_button
        assert window.keyboard.frame.widget() is page.done_button
        press(Qt.Key.Key_Tab)
        press(Qt.Key.Key_Tab)
        check = page.rows[1].check
        assert window.focusWidget() is check
        assert window.keyboard.frame.widget() is check
        press(Qt.Key.Key_Space)
        assert page.selected == [page.rows[1].record]
        press(Qt.Key.Key_Escape)
        assert not page.selecting
        assert page.selected == []
        assert window.focusWidget() is page.rows[1].edit
        assert window.keyboard.frame.widget() is page.rows[1].edit
        assert change.calls == deleter.calls == []
    finally:
        delete(window)


def test_no_select_button_without_edit_or_delete(
    app, page, load, settings, change, deleter, exporter
):
    exports = RecordsPage(load, export=exporter, file_dialog=FakeDialog())
    changes = RecordsPage(load, settings, change)
    deletes = RecordsPage(load, settings, delete=deleter)
    try:
        for widget in (page, exports):
            assert widget.select_button is None
            texts = [button.text() for button in widget.findChildren(QPushButton)]
            assert STRINGS["records.select"] not in texts
            widget.start_selecting()
            assert not widget.selecting
        # Nor the title of the list, which would only be there for it.
        assert not hasattr(page, "heading")
        for widget in (changes, deletes):
            assert widget.select_button.text() == "选择"
            assert widget.heading.text() == "记录"
        # Rows that cannot be changed have no button to go back to.
        load.records = many(3)
        deletes.resize(580, 520)
        show(deletes)
        deletes.activateWindow()
        start_selecting(deletes)
        assert [row.edit for row in deletes.rows] == [None] * 3
        deletes.rows[1].check.setFocus()
        QTest.keyClick(deletes.rows[1].check, Qt.Key.Key_Escape)
        QApplication.processEvents()
        assert not deletes.selecting
        assert QApplication.focusWidget() is deletes.select_button
    finally:
        for widget in (exports, changes, deletes):
            delete(widget)


def test_selecting_fits_in_the_smallest_window(
    app, load, settings, change, deleter, adder, exporter, change_all, delete_all
):
    load.records = many(STEP + 1)
    window = MainWindow(
        settings,
        load,
        change,
        export=exporter,
        delete=deleter,
        add=adder,
        change_all=change_all,
        delete_all=delete_all,
    )
    try:
        window.open()
        window.resize(1, 1)
        for _ in range(3):
            QApplication.processEvents()
        assert window.width() <= 640
        page = window.records
        page.select_button.click()
        QApplication.processEvents()
        # The longest that the count can be.
        for row in page.rows:
            row.check.click()
        assert page.selection_label.text() == "已选 100 条"
        QApplication.processEvents()
        assert page.area.horizontalScrollBar().maximum() == 0
        for widget in (*selection_bar(page), page.rows[0].check):
            page.area.ensureWidgetVisible(widget, 0, 0)
            QApplication.processEvents()
            assert window.rect().contains(place(widget, window))
        for widget in selection_bar(page):
            assert widget.width() >= widget.sizeHint().width()
    finally:
        delete(window)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_selecting_fits_in_the_smallest_window_in_every_language(
    app,
    load,
    settings,
    change,
    deleter,
    adder,
    exporter,
    change_all,
    delete_all,
    use_language,
    look,
    language,
):
    use_language(language)
    use_style(look)
    use_fonts(language)
    load.records = many(3)
    window = MainWindow(
        settings,
        load,
        change,
        export=exporter,
        delete=deleter,
        add=adder,
        change_all=change_all,
        delete_all=delete_all,
    )
    try:
        window.open()
        window.resize(1, 1)
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        page.select_button.click()
        QApplication.processEvents()
        # A count of three digits, each as wide as a digit can be.
        label = page.selection_label
        label.setText(STRINGS["records.selected"].format(count=999))
        for _ in range(3):
            QApplication.processEvents()
        assert label.text() == STRINGS["records.selected"].format(count=999)
        assert page.area.horizontalScrollBar().maximum() == 0
        bar = selection_bar(page)
        for widget in bar:
            assert widget.width() >= widget.sizeHint().width()
        places = [place(widget, page) for widget in bar]
        assert places[-1].right() == place(page.list, page).right()
        for left, right in pairwise(places):
            assert right.left() - left.right() - 1 == 8
        # Windows draws the texts wider than the platform of the tests, and
        # wider at some scales of the screen than at others: far more than
        # that is left between the title and the line.
        spare = places[0].left() - place(page.heading, page).right() - 1 - 8
        assert spare >= 40, spare
    finally:
        delete(window)
        use_style("windows")
        use_fonts(LANGUAGES[0])


# Changing the category and step of the selected records together (F17).

CHANGE_ALL_PROBLEMS = {
    "change_all_changed": (
        "修改失败：部分记录有变化",
        "均未修改，列表已更新，请重试",
    ),
    "change_all_unsaved": ("", "部分记录的计时尚未保存，均未更改，请稍后重试"),
    "change_all_not_saved": (
        "修改失败：均未修改",
        "记录文件可能被其他程序占用，请重试",
    ),
}


def change_selected(page):
    click(page.change_selected_button)
    wait()
    assert page.editor
    return page.editor


def select_first_and_last(page):
    """Select the first and the last of the three records."""
    start_selecting(page)
    click(page.rows[0])
    click(page.rows[2])
    assert checked(page) == [True, False, True]


def test_button_opens_an_editor_for_the_selected_records(
    selectable, change, change_all
):
    page = selectable
    select_first_and_last(page)
    editor = change_selected(page)
    assert editors(page) == [editor]
    assert editor.record is None
    assert editor.count == 2
    assert editor.findChildren(StrongBodyLabel)[0].text() == "修改 2 条记录"
    # Without times, and nothing to delete, although the page can.
    assert editor.date_field is None
    assert editor.delete_button is None
    assert editor.clear_button.isVisible()
    # Nothing is selected, so that nothing would change. The steps are those
    # of A, which both have.
    assert editor.choice == [None, None]
    assert not editor.save_button.isEnabled()
    assert [b.text() for b in editor.category_buttons] == ["A", "B", "C"]
    assert [b.text() for b in editor.step_buttons] == ["x", "y"]
    # Below its button, and ending where it ends.
    button = place(page.change_selected_button, page)
    assert editor.geometry().top() == button.bottom() + 1 + 4
    assert editor.geometry().right() == button.right()
    assert page.rect().contains(editor.geometry())
    # The keyboard is at the first category.
    assert QApplication.focusWidget() is editor.category_buttons[0]
    # Saving has the accent once something would change.
    chosen(editor, "B")
    assert editor.save_button.isEnabled()
    image = editor.save_button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == ACCENT.name()
    # The records stay selected meanwhile.
    assert page.selecting
    assert checked(page) == [True, False, True]
    assert heading_shows(page) == selection_bar(page)
    assert change.calls == change_all.calls == []


def test_changing_selected_records_saves_them_all(selectable, load, change, change_all):
    page = selectable
    start_selecting(page)
    first, _, third = load.records
    # The order of the list, not that of the clicks.
    click(page.rows[2])
    click(page.rows[0])
    editor = change_selected(page)
    chosen(editor, "B")
    chosen(editor, "x", row=1)
    limits = len(load.limits)
    click(editor.save_button)
    assert change_all.calls == [([first, third], "B", "x")]
    assert change.calls == []
    assert page.editor is None and editors(page) == []
    assert shown_problems(page) == []
    assert len(load.limits) == limits + 1
    assert [row.title.text() for row in page.rows] == ["B · x", "A · x", "B · x"]
    # That is done, so they are not selected any more.
    assert not page.selecting
    assert page.selected == []
    assert checked(page) == [False] * 3
    assert heading_shows(page) == buttons_of_the_list(page)
    for row in page.rows:
        assert row.check.isHidden() and not row.edit.isHidden()
    # The keyboard is where the buttons were.
    assert QApplication.focusWidget() is page.select_button


@pytest.mark.parametrize("how", ["cancel", "escape", "outside"])
def test_cancelling_the_batch_editor_keeps_the_selection(
    selectable, load, change_all, how
):
    page = selectable
    select_first_and_last(page)
    selected = page.selected
    editor = change_selected(page)
    chosen(editor, "B")
    rows = list(page.rows)
    if how == "cancel":
        click(editor.cancel_button)
    elif how == "escape":
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    else:
        # It only closes the editor, and checks nothing.
        click(page.rows[1])
    for _ in range(3):
        QApplication.processEvents()
    assert change_all.calls == []
    assert page.editor is None and editors(page) == []
    assert page.rows == rows
    assert page.selecting
    assert page.selected == selected
    assert checked(page) == [True, False, True]
    assert heading_shows(page) == selection_bar(page)
    assert QApplication.focusWidget() is page.change_selected_button
    # It can be opened again.
    wait()
    assert change_selected(page).choice == [None, None]


def test_selected_records_are_found_again_if_they_were_saved_again(
    selectable, load, change_all
):
    page = selectable
    select_first_and_last(page)
    first, third = page.selected
    editor = change_selected(page)
    chosen(editor, "C")
    # Their sessions were saved again, with more time and other numbers.
    again = [r._replace(id=r.id + 10, duration_ms=50 * MINUTE) for r in load.records]
    load.records = list(again)
    click(editor.save_button)
    # Each keeps its own step.
    assert change_all.calls == [
        ([first, third], "C", None),
        # With the times that they have now.
        ([again[0], again[2]], "C", None),
    ]
    assert shown_problems(page) == []
    assert not page.selecting
    assert [row.record for row in page.rows] == [
        again[0]._replace(category="C"),
        again[1],
        again[2]._replace(category="C"),
    ]


@pytest.mark.parametrize("left", ["none", "two", "other step"])
def test_selected_records_that_are_not_all_found_again_are_not_changed(
    selectable, load, change_all, left
):
    page = selectable
    select_first_and_last(page)
    editor = change_selected(page)
    chosen(editor, "C")
    load.records[0] = load.records[0]._replace(id=8)
    again = load.records[2]._replace(id=9)
    load.records[2:] = {
        "none": [],
        # It is not known which one is meant.
        "two": [again, again._replace(id=10)],
        "other step": [again._replace(step="y")],
    }[left]
    click(editor.save_button)
    assert len(change_all.calls) == 1
    assert shown_problems(page) == ["change_all_changed"]
    assert all(row.record.category != "C" for row in page.rows)
    # The first one is still selected.
    assert page.selecting
    assert page.selected[0] == load.records[0]


def test_records_that_are_not_listed_any_more_are_not_changed(
    selectable, load, change_all
):
    """The editor was opened for more records than are selected now."""
    page = selectable
    select_first_and_last(page)
    editor = change_selected(page)
    chosen(editor, "C")
    # Like when the page is told that the records changed.
    del load.records[2]
    page.refresh()
    assert page.editor is editor
    assert len(page.selected) == 1
    click(editor.save_button)
    assert change_all.calls == []
    assert shown_problems(page) == ["change_all_changed"]
    assert page.editor is None
    assert page.selecting
    assert page.selected == [load.records[0]]


@pytest.mark.parametrize(
    ("raised", "problem", "calls"),
    [
        ([UnsavedSessionError("not saved yet")], "change_all_unsaved", 1),
        ([sqlite3.OperationalError("database is locked")], "change_all_not_saved", 1),
        ([PermissionError("denied")], "change_all_not_saved", 1),
        # They are tried again as they are now.
        ([RecordChangedError("a"), RecordChangedError("b")], "change_all_changed", 2),
        ([RecordChangedError("a"), UnsavedSessionError("b")], "change_all_unsaved", 2),
        ([RecordChangedError("a"), OSError("disk")], "change_all_not_saved", 2),
    ],
)
def test_page_says_why_selected_records_were_not_changed(
    selectable, load, change_all, errors, raised, problem, calls
):
    change_all.errors = list(raised)
    page = selectable
    select_first_and_last(page)
    selected = page.selected
    editor = change_selected(page)
    chosen(editor, "B")
    before = list(load.records)
    limits = len(load.limits)
    click(editor.save_button)
    # Nothing is raised where Qt called the page.
    assert errors == []
    assert len(change_all.calls) == calls
    assert shown_problems(page) == [problem]
    bar = page.problems[problem]
    texts = tuple(label.text() for label in bar.findChildren(QLabel))
    assert texts == CHANGE_ALL_PROBLEMS[problem]
    assert (STRINGS.get(f"records.{problem}", ""), STRINGS[f"records.{problem}_hint"]) == texts
    # A problem without a title only has the other line.
    assert [label.isVisible() for label in bar.findChildren(QLabel)] == [bool(texts[0]), True]
    # The editor is closed, and the list shows what there is.
    assert page.editor is None and editors(page) == []
    assert len(load.limits) > limits
    assert [row.record for row in page.rows] == before
    # Below the list, where it can always be seen.
    assert page.rect().contains(place(bar, page))
    assert place(bar, page).top() >= place(page.area, page).bottom()
    # The same records are still selected, so that they can be tried again.
    assert page.selecting
    assert page.selected == selected
    assert checked(page) == [True, False, True]
    assert heading_shows(page) == selection_bar(page)
    assert QApplication.focusWidget() is page.change_selected_button
    wait()

    # It goes away when the user tries again, and stays away if that works.
    editor = change_selected(page)
    assert shown_problems(page) == []
    chosen(editor, "B")
    click(editor.save_button)
    assert shown_problems(page) == []
    assert not page.selecting
    assert [row.title.text() for row in page.rows] == ["B · y", "A · x", "B · x"]


def test_selected_records_keep_what_was_not_chosen(selectable, load, change_all):
    page = selectable
    select_first_and_last(page)
    first, _, third = load.records
    editor = change_selected(page)
    # Saving does nothing while nothing would change.
    click(editor.save_button)
    wait()
    assert page.editor is editor
    assert change_all.calls == []
    chosen(editor, "y", row=1)
    click(editor.save_button)
    assert change_all.calls == [([first, third], None, "y")]
    assert page.editor is None
    assert shown_problems(page) == []
    assert not page.selecting
    assert [row.title.text() for row in page.rows] == ["A · y", "A · x", "A · y"]


def test_editor_for_selected_records_offers_the_steps_that_all_of_them_have(
    selectable, load
):
    page = selectable
    # "B" has its own steps, and "A" the common ones.
    load.records[2] = record(1, DAYS[1], category="B")
    page.refresh()
    select_first_and_last(page)
    editor = change_selected(page)
    assert [button.text() for button in editor.step_buttons] == ["x"]


def test_clearing_makes_the_selected_records_slack_off(selectable, load, change_all):
    page = selectable
    select_first_and_last(page)
    first, _, third = load.records
    editor = change_selected(page)
    chosen(editor, "B")
    click(editor.clear_button)
    wait()
    assert editor.choice == ["", ""]
    click(editor.save_button)
    assert change_all.calls == [([first, third], "", "")]
    assert shown_problems(page) == []
    assert not page.selecting
    nothing = STRINGS["records.nothing"]
    assert [row.title.text() for row in page.rows] == [nothing, "A · x", nothing]


def test_selected_records_can_be_cleared_with_the_keyboard(
    app, load, settings, change, change_all
):
    load.records = [record(3, category="A", step="y"), record(2)]
    selected = list(load.records)
    window = MainWindow(settings, load, change, change_all=change_all)
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        handle = window.windowHandle()

        def press(key):
            # Like the keyboard, which the window gets first.
            QTest.keyClick(handle, key)
            QApplication.processEvents()

        page.start_selecting()
        for row in page.rows:
            row.check.click()
        page.change_selected_button.setFocus()
        press(Qt.Key.Key_Return)
        editor = page.editor
        assert editor and editor.count == 2
        for _ in range(12):
            if window.focusWidget() is editor.clear_button:
                break
            press(Qt.Key.Key_Tab)
        assert window.focusWidget() is editor.clear_button
        assert window.keyboard.frame.widget() is editor.clear_button
        press(Qt.Key.Key_Return)
        assert editor.choice == ["", ""]
        assert change_all.calls == []
        # Then saving can be reached, which it could not before.
        press(Qt.Key.Key_Tab)
        assert window.focusWidget() is editor.save_button
        press(Qt.Key.Key_Return)
        assert change_all.calls == [(selected, "", "")]
        assert page.editor is None
    finally:
        delete(window)


def test_other_errors_of_changing_selected_records_are_not_hidden(
    selectable, change_all, errors
):
    change_all.errors = [RuntimeError("broken")]
    page = selectable
    select_first_and_last(page)
    editor = change_selected(page)
    chosen(editor, "B")
    click(editor.save_button)
    assert [str(error) for error in errors] == ["broken"]


def test_change_button_is_hidden_without_something_that_changes_all(
    app, load, settings, change, deleter, delete_all
):
    page = RecordsPage(load, settings, change, delete=deleter, delete_all=delete_all)
    try:
        page.resize(580, 620)
        load.records = [record(2), record(1, DAYS[1])]
        show(page)
        page.activateWindow()
        start_selecting(page)
        click(page.rows[0])
        assert page.selected == [load.records[0]]
        assert page.change_selected_button is None
        bar = [page.selection_label, page.delete_selected_button, page.done_button]
        assert heading_shows(page) == bar
        texts = [button.text() for button in page.findChildren(QPushButton)]
        assert STRINGS["records.change_selected"] not in texts
        # The others are where they always are.
        places = [place(widget, page) for widget in bar]
        assert places[-1].right() == place(page.list, page).right()
        for left, right in pairwise(places):
            assert right.left() - left.right() - 1 == 8
        page.stop_selecting()
        assert heading_shows(page) == [page.select_button]
    finally:
        delete(page)
    # Nor in the main window without it.
    window = MainWindow(settings, load, change, delete=deleter)
    try:
        assert window.records.change_selected_button is None
        assert window.records.select_button
    finally:
        delete(window)


@pytest.mark.parametrize("error", [None, OSError("disk")])
def test_batch_editor_fits_in_the_smallest_window(
    app, load, settings, change, deleter, adder, change_all, error
):
    # More options than fit.
    names = [f"category {number}" for number in range(16)]
    settings.options = Options(dict.fromkeys(names), ["x", "y"])
    load.records = many(STEP + 1)
    window = MainWindow(
        settings, load, change, delete=deleter, add=adder, change_all=change_all
    )
    try:
        window.open()
        window.resize(1, 1)
        for _ in range(3):
            QApplication.processEvents()
        assert window.width() <= 640
        page = window.records
        page.select_button.click()
        for row in page.rows:
            row.check.click()
        page.area.ensureWidgetVisible(page.change_selected_button, 0, 0)
        QApplication.processEvents()
        assert window.rect().contains(place(page.change_selected_button, window))
        editor = change_selected(page)
        assert editor.count == STEP
        assert window.rect().contains(place(editor, window))
        assert page.rect().adjusted(8, 8, -8, -8).contains(editor.geometry())
        for button in (editor.clear_button, editor.save_button, editor.cancel_button):
            assert window.rect().contains(place(button, window))
            assert button.width() >= button.sizeHint().width()
        # What does not fit scrolls, and the keyboard goes there.
        assert editor.scroll.verticalScrollBar().maximum() > 0
        editor.category_buttons[-1].setFocus()
        editor.focusNextPrevChild(True)
        area = editor.scroll.viewport()
        seen = QRect(area.mapTo(editor, QPoint()), area.size())
        focused = QApplication.focusWidget()
        assert focused is editor.step_buttons[0]
        assert seen.contains(QRect(focused.mapTo(editor, QPoint()), focused.size()))
        change_all.errors = [error]
        editor.category_buttons[0].click()
        editor.save_button.click()
        QApplication.processEvents()
        (call,) = change_all.calls
        # Each keeps its own step.
        assert (len(call[0]), call[1:]) == (STEP, ("category 0", None))
        assert page.selecting == bool(error)
        problem = "change_all_not_saved" if error else None
        assert shown_problems(page) == ([problem] if problem else [])
        if problem:
            (bar,) = page.problems[problem].findChildren(ErrorBar)
            for label in bar.findChildren(QLabel):
                assert label.height() >= label.heightForWidth(label.width())
            area, edge = place(bar, page), page.rect().adjusted(24, 0, -24, -24)
            assert (area.left(), area.right(), area.bottom()) == (
                edge.left(),
                edge.right(),
                edge.bottom(),
            )
    finally:
        delete(window)


# Deleting the selected records together (F17).

DELETE_ALL_PROBLEMS = {
    "delete_all_changed": (
        "删除失败：部分记录有变化",
        "均未删除，列表已更新，请重试",
    ),
    "delete_all_unsaved": ("", "部分记录的计时尚未保存，均未更改，请稍后重试"),
    "delete_all_not_saved": (
        "删除失败：均未删除",
        "记录文件可能被其他程序占用，请重试",
    ),
}
# Of two of the records, which are 0:42:13 each.
ALL_DETAILS = "共 1:24:26\n\n"
ALL_ENDS = "存在进行中的自动计时的记录，计时将被截断。"


def delete_selected(page):
    """Click the button for deleting the selected records, and return the
    question and its buttons."""
    # A real click also gives it the keyboard.
    page.delete_selected_button.setFocus()
    click(page.delete_selected_button)
    return question(page)


@pytest.mark.parametrize("how", ["cancel", "escape", "close"])
def test_deleting_selected_records_asks_first(
    selectable, load, change, deleter, timing, change_all, delete_all, how
):
    page = selectable
    select_first_and_last(page)
    selected = page.selected
    limits = len(load.limits)
    box, buttons = delete_selected(page)
    assert box.text() == "删除这 2 条记录？"
    assert STRINGS["records.delete_all_title"] == "删除这 {count} 条记录？"
    # How long they are together.
    assert box.informativeText() == ALL_DETAILS + FOREVER
    assert STRINGS["records.delete_all_text"] == "共 {duration}\n\n" + FOREVER
    assert box.textFormat() == Qt.TextFormat.PlainText
    # Like for one record, the safe one is last, and is used by default.
    assert [button.text() for button in buttons] == ["删除", "取消"]
    assert box.defaultButton() is box.escapeButton() is buttons[1]
    assert box.parentWidget() is page.window()
    assert timing.asked == selected
    # They stay selected meanwhile.
    assert page.selecting
    assert checked(page) == [True, False, True]
    answer(page, how)
    assert delete_all.calls == change.calls == deleter.calls == change_all.calls == []
    assert len(load.limits) == limits
    assert len(page.rows) == 3
    assert shown_problems(page) == []
    assert page.selecting
    assert page.selected == selected
    assert checked(page) == [True, False, True]
    assert heading_shows(page) == selection_bar(page)
    assert page.window().focusWidget() is page.delete_selected_button
    # It can be asked again.
    wait()
    delete_selected(page)
    answer(page, "delete")
    assert delete_all.calls == [selected]


def test_deleting_selected_records_deletes_them_all(
    selectable, load, change, deleter, change_all, delete_all
):
    page = selectable
    first, second, third = load.records
    start_selecting(page)
    # The order of the list, not that of the clicks.
    click(page.rows[2])
    click(page.rows[0])
    delete_selected(page)
    limits = len(load.limits)
    answer(page, "delete")
    assert delete_all.calls == [[first, third]]
    assert change.calls == deleter.calls == change_all.calls == []
    assert shown_problems(page) == []
    # Read again at once.
    assert len(load.limits) == limits + 1
    assert listed(page) == [TITLES[0], 2]
    assert [row.record for row in page.rows] == [second]
    # That is done, so nothing is selected any more.
    assert not page.selecting
    assert page.selected == []
    assert heading_shows(page) == buttons_of_the_list(page)
    for row in page.rows:
        assert row.check.isHidden() and not row.edit.isHidden()
    # The keyboard is where the buttons were.
    assert page.window().focusWidget() is page.select_button
    # Next time, nothing is checked at first.
    wait()
    start_selecting(page)
    assert checked(page) == [False]
    assert page.selection_label.text() == "已选 0 条"


def test_deleting_all_records_leaves_the_page_empty(selectable, load, delete_all):
    page = selectable
    records = list(load.records)
    start_selecting(page)
    for row in page.rows:
        click(row)
    box, _ = delete_selected(page)
    assert box.text() == "删除这 3 条记录？"
    assert box.informativeText() == "共 2:06:39\n\n" + FOREVER
    answer(page, "delete")
    assert delete_all.calls == [records]
    assert page.rows == []
    assert not page.selecting
    assert shown_problems(page) == []
    assert page.window().focusWidget() is page.select_button


def test_deleting_selected_records_of_automatic_time_says_it_ends_first(
    selectable, load, timing, delete_all
):
    page = selectable
    load.records[2] = record(1, DAYS[1], source=Source.AUTO)
    page.refresh()
    timing.sessions = {"s1"}
    select_first_and_last(page)
    box, _ = delete_selected(page)
    assert box.informativeText() == ALL_DETAILS + ALL_ENDS + FOREVER
    text = STRINGS["records.delete_all_text_auto"]
    assert text == "共 {duration}\n\n" + ALL_ENDS + FOREVER
    answer(page, "cancel")
    assert delete_all.calls == []
    # Not if none of them is.
    wait()
    click(page.rows[2])
    click(page.rows[1])
    manual = load.records[:2]
    assert page.selected == manual
    box, _ = delete_selected(page)
    assert box.informativeText() == ALL_DETAILS + FOREVER
    answer(page, "delete")
    assert delete_all.calls == [manual]


def test_selected_records_are_found_again_before_they_are_deleted(
    selectable, load, delete_all
):
    page = selectable
    select_first_and_last(page)
    first, third = page.selected
    delete_selected(page)
    # Their sessions were saved again meanwhile, with more time and other
    # numbers.
    again = [r._replace(id=r.id + 10, duration_ms=50 * MINUTE) for r in load.records]
    load.records = list(again)
    answer(page, "delete")
    assert delete_all.calls == [[first, third], [again[0], again[2]]]
    assert shown_problems(page) == []
    assert not page.selecting
    assert [row.record for row in page.rows] == [again[1]]


@pytest.mark.parametrize(
    ("raised", "problem", "calls"),
    [
        ([UnsavedSessionError("not saved yet")], "delete_all_unsaved", 1),
        ([sqlite3.OperationalError("database is locked")], "delete_all_not_saved", 1),
        ([PermissionError("denied")], "delete_all_not_saved", 1),
        # They are tried again as they are now.
        ([RecordChangedError("a"), RecordChangedError("b")], "delete_all_changed", 2),
        ([RecordChangedError("a"), UnsavedSessionError("b")], "delete_all_unsaved", 2),
        ([RecordChangedError("a"), OSError("disk")], "delete_all_not_saved", 2),
    ],
)
def test_page_says_why_selected_records_were_not_deleted(
    selectable, load, delete_all, errors, raised, problem, calls
):
    delete_all.errors = list(raised)
    page = selectable
    select_first_and_last(page)
    selected = page.selected
    before = list(load.records)
    delete_selected(page)
    limits = len(load.limits)
    answer(page, "delete")
    # Nothing is raised where Qt called the page.
    assert errors == []
    assert len(delete_all.calls) == calls
    assert shown_problems(page) == [problem]
    bar = page.problems[problem]
    texts = tuple(label.text() for label in bar.findChildren(QLabel))
    assert texts == DELETE_ALL_PROBLEMS[problem]
    assert (STRINGS.get(f"records.{problem}", ""), STRINGS[f"records.{problem}_hint"]) == texts
    # A problem without a title only has the other line.
    assert [label.isVisible() for label in bar.findChildren(QLabel)] == [bool(texts[0]), True]
    # The list shows that all of them are still there.
    assert len(load.limits) > limits
    assert [row.record for row in page.rows] == before
    # Below the list, where it can always be seen.
    assert page.rect().contains(place(bar, page))
    assert place(bar, page).top() >= place(page.area, page).bottom()
    # The same records are still selected, so that they can be tried again.
    assert page.selecting
    assert page.selected == selected
    assert checked(page) == [True, False, True]
    assert heading_shows(page) == selection_bar(page)
    assert page.window().focusWidget() is page.delete_selected_button
    wait()

    # It goes away when the user tries again, and stays away if that works.
    delete_selected(page)
    assert shown_problems(page) == []
    answer(page, "delete")
    assert shown_problems(page) == []
    assert not page.selecting
    assert [row.record for row in page.rows] == [before[1]]


def test_other_errors_of_deleting_selected_records_are_not_hidden(
    selectable, delete_all, errors
):
    delete_all.errors = [RuntimeError("broken")]
    page = selectable
    select_first_and_last(page)
    delete_selected(page)
    answer(page, "delete")
    assert [str(error) for error in errors] == ["broken"]


def test_delete_button_is_hidden_without_something_that_deletes_all(
    app, load, settings, change, deleter, change_all
):
    page = RecordsPage(load, settings, change, delete=deleter, change_all=change_all)
    try:
        page.resize(580, 620)
        load.records = [record(2), record(1, DAYS[1])]
        show(page)
        page.activateWindow()
        start_selecting(page)
        click(page.rows[0])
        assert page.selected == [load.records[0]]
        assert page.delete_selected_button is None
        bar = [page.selection_label, page.change_selected_button, page.done_button]
        assert heading_shows(page) == bar
        texts = [button.text() for button in page.findChildren(QPushButton)]
        assert STRINGS["records.delete_selected"] not in texts
        # The others are where they always are.
        places = [place(widget, page) for widget in bar]
        assert places[-1].right() == place(page.list, page).right()
        for left, right in pairwise(places):
            assert right.left() - left.right() - 1 == 8
        assert no_question(page)
        assert deleter.calls == []
    finally:
        delete(page)
    # Nor in the main window without it.
    window = MainWindow(settings, load, change, delete=deleter, change_all=change_all)
    try:
        assert window.records.delete_selected_button is None
        assert window.records.change_selected_button
    finally:
        delete(window)


def test_main_window_gives_the_page_what_deletes_selected_records(
    app, load, settings, change, deleter, timing, delete_all
):
    records = [record(2), record(1, DAYS[1])]
    load.records = list(records)
    window = MainWindow(
        settings,
        load,
        change,
        delete=deleter,
        ends_timing=timing,
        delete_all=delete_all,
    )
    try:
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        page = window.records
        page.select_button.click()
        for row in page.rows:
            row.check.click()
        box, _ = delete_selected(page)
        # A question of the window itself.
        assert box.parentWidget() is window
        answer(page, "delete")
        assert delete_all.calls == [records]
        assert timing.asked == records
        assert deleter.calls == []
        assert page.rows == []
        assert not page.selecting
    finally:
        delete(window)


def move_question(page, text, position):
    """Move the question, like a user, until this button is there."""
    box, buttons = question(page)
    (button,) = [b for b in buttons if b.text() == text]
    box.move(box.pos() + position - button.mapToGlobal(button.rect().center()))
    QApplication.processEvents()
    assert button.mapToGlobal(button.rect().center()) == position
    return box


@pytest.mark.parametrize("below", ["row", "check"])
@pytest.mark.parametrize("answered", ["options.cancel", "options.delete"])
def test_quick_click_after_the_question_does_not_check_a_row(
    selectable, delete_all, below, answered
):
    """The first click was on a button of the question, like the first one of
    a double click. The second one must not reach the row that is there."""
    page = selectable
    # The question must fit on the screen above the row.
    page.move(200, 200)
    QApplication.processEvents()
    # So that the records stay selected after the question.
    delete_all.errors = [UnsavedSessionError("not saved yet")]
    start_selecting(page)
    click(page.rows[0])
    row = page.rows[1]
    target = row.check if below == "check" else row.title
    position = target.mapToGlobal(target.rect().center())
    delete_selected(page)
    box = move_question(page, STRINGS[answered], position)
    wait()
    click_at(box, box.mapFromGlobal(position))
    assert no_question(page)
    deleted = answered == "options.delete"
    assert delete_all.calls == ([[page.rows[0].record]] if deleted else [])
    for _ in range(2):
        click_at(page, page.mapFromGlobal(position))
        assert page.selecting
        assert checked(page) == [True, False, False]
    # Later, the row can be clicked again, and each quick click counts.
    wait()
    click_at(page, page.mapFromGlobal(position))
    assert checked(page) == [True, True, False]
    click_at(page, page.mapFromGlobal(position))
    assert checked(page) == [True, False, False]


def test_deleting_selected_records_closes_the_editor_for_them_first(
    selectable, delete_all
):
    page = selectable
    select_first_and_last(page)
    selected = page.selected
    change_selected(page)
    # With the keyboard, which does not close it like a click elsewhere.
    page.delete_selected_button.setFocus()
    page.delete_selected_button.click()
    question(page)
    assert page.editor is None and editors(page) == []
    answer(page, "delete")
    assert delete_all.calls == [selected]


def test_records_of_the_question_are_deleted_even_if_the_list_changed_meanwhile(
    selectable, load, delete_all
):
    page = selectable
    first, second, third = load.records
    select_first_and_last(page)
    delete_selected(page)
    # One was deleted elsewhere while the question was open, and the list
    # was read again.
    load.records = [first, second]
    page.refresh()
    answer(page, "delete")
    # The question was about both, so the other one is not deleted alone.
    assert delete_all.calls == [[first, third]]
    assert load.records == [first, second]
    assert shown_problems(page) == ["delete_all_changed"]
    assert page.selecting
    assert page.selected == [first]


def test_clicks_forget_the_rows_that_are_gone(selectable, load):
    page = selectable
    (clicks,) = page.findChildren(ClickFilter)

    def parts():
        return {part for row in page.rows for part in (row, row.check)}

    assert clicks.switches == parts()
    # Otherwise, they would pile up while the app saves records.
    load.records = [record(4), *load.records[1:]]
    page.refresh()
    assert len(clicks.switches) == 6
    assert clicks.switches == parts()


def test_quick_clicks_on_more_do_not_check_the_row_that_comes_there(selectable, load):
    page = selectable
    load.records = many(STEP + 5)
    page.refresh()
    start_selecting(page)
    page.area.ensureWidgetVisible(page.more)
    QApplication.processEvents()
    position = page.more.mapTo(page, page.more.rect().center())
    wait()
    # Like a double click. The list grows where it is, so the second one is
    # where a new row is then.
    for _ in range(2):
        click_at(page, position)
    assert len(page.rows) == STEP + 5
    assert page.selected == []
    # Later, that row can be checked.
    (row,) = [
        row
        for row in page.rows
        if QRect(row.mapTo(page, QPoint()), row.size()).contains(position)
    ]
    wait()
    click_at(page, position)
    assert page.selected == [row.record]


def test_minimizing_keeps_the_selection_but_closes_the_editor(selectable):
    page = selectable
    select_first_and_last(page)
    selected = page.selected
    change_selected(page)
    page.showMinimized()
    QApplication.processEvents()
    assert page.editor is None and editors(page) == []
    page.showNormal()
    page.activateWindow()
    QApplication.processEvents()
    # Only Escape, "完成", another page or closing the window end it.
    assert page.selecting
    assert page.selected == selected
    assert checked(page) == [True, False, True]
    assert heading_shows(page) == selection_bar(page)


def test_minimizing_the_main_window_keeps_the_selection_and_closing_ends_it(
    app, load, settings, change, deleter, change_all
):
    load.records = [record(2), record(1, DAYS[1])]
    window = MainWindow(settings, load, change, delete=deleter, change_all=change_all)
    try:
        window.open()
        QApplication.processEvents()
        page = window.records
        page.select_button.click()
        page.rows[0].check.click()
        window.showMinimized()
        QApplication.processEvents()
        window.showNormal()
        QApplication.processEvents()
        assert page.selecting
        assert page.selected == [load.records[0]]
        window.close()
        QApplication.processEvents()
        assert not page.selecting
        assert page.selected == []
    finally:
        delete(window)
