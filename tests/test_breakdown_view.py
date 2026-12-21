"""The statistics above the records: the time of each category and step."""

import pytest
from helpers import click_at, contrast
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QImage,
    QRegion,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from godraw.breakdown import Span
from godraw.breakdown_view import (
    BAR,
    GAP,
    HOVERED,
    MAX_NAME,
    PRESSED,
    ROW_HEIGHT,
    STEP_ALPHA,
    STEP_BAR,
    STEP_HEIGHT,
    TRACK,
    BreakdownView,
    Expander,
    Line,
    ShareBar,
    percent_text,
)
from godraw.focus import framed
from godraw.icons import IconView, LookIcon
from godraw.strings import STRINGS
from godraw.theme import HINT_TEXT, PROGRESS, SECONDARY_TEXT, make_font

MINUTE = 60_000
LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton
NAMES = {Span.TODAY: "今日", Span.WEEK: "本周", Span.MONTH: "本月", Span.ALL: "全部"}
SUMS = {
    ("role", "line"): 150 * MINUTE,
    ("role", "color"): 95 * MINUTE,
    ("role", ""): 40 * MINUTE,
    ("scene", "color"): 120 * MINUTE,
    ("scene", "sketch"): 35 * MINUTE,
    ("practice", ""): 80 * MINUTE,
    ("", ""): 45 * MINUTE,
    ("", "sketch"): 35 * MINUTE,
}
TOTAL = sum(SUMS.values())
# From top to bottom while nothing is opened.
CLOSED = ["role", "scene", "practice", "练习", "未选分类"]
ACCENT = QColor("#c03a8e")


def update():
    QApplication.processEvents()


@pytest.fixture
def unhinted(monkeypatch):
    """Texts whose widths are not whole numbers, like on a scaled screen of
    Windows. The fonts of the tests have whole widths otherwise."""

    def without_hints(make):
        def font(*args, **kwargs):
            result = make(*args, **kwargs)
            result.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            return result

        return font

    # For what the app writes and measures, also through set_font.
    monkeypatch.setattr("godraw.theme.make_font", without_hints(make_font))
    monkeypatch.setattr("godraw.breakdown_view.make_font", without_hints(make_font))


@pytest.fixture
def view(app):
    widget = BreakdownView()
    widget.resize(520, 600)
    widget.show()
    widget.activateWindow()
    update()
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def names(view):
    return [line.full_name for line in view.lines]


def texts(line):
    return [line.name.text(), line.time.text(), line.percent.text()]


def place(widget, ancestor):
    return QRect(widget.mapTo(ancestor, QPoint()), widget.size())


def expander(view, category):
    (button,) = [b for b in view.expanders if b.category == category]
    return button


def click(view, category):
    # Shown first, like when the user clicks.
    update()
    QTest.mouseClick(expander(view, category), LEFT)
    update()


def picture(widget, background="#808080"):
    """Return what it paints itself, over this color."""
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(background))
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image


def shows(arrow, icon):
    """Return whether it looks like this icon."""
    other = IconView(icon)
    other.setFixedSize(arrow.size())
    return picture(arrow) == picture(other)


DOWN, RIGHT_ARROW = LookIcon("CHEVRON_DOWN_MED"), LookIcon("CHEVRON_RIGHT_MED")


def test_arrows_look_different(app):
    arrow = IconView(DOWN)
    arrow.setFixedSize(12, 12)
    assert shows(arrow, DOWN) and not shows(arrow, RIGHT_ARROW)


def hover(widget, inside=True):
    point = QPointF(widget.rect().center())
    event = QEnterEvent(point, point, point) if inside else QEvent(QEvent.Type.Leave)
    QApplication.sendEvent(widget, event)


def test_texts_are_the_ones_the_user_has_seen():
    assert STRINGS["statistics.title"] == "统计"
    assert [STRINGS[f"statistics.{span}"] for span in Span] == list(NAMES.values())
    assert STRINGS["statistics.week_total"] == "本周共 {time}"
    assert STRINGS["statistics.no_step"] == "未选进度"
    assert STRINGS["statistics.no_category"] == "未选分类"


def test_title_and_the_choice_of_days_are_above_the_card(view):
    assert view.title.text() == STRINGS["statistics.title"]
    items = list(view.spans.items.values())
    assert [item.text() for item in items] == list(NAMES.values())
    assert list(view.spans.items) == list(Span)
    title, spans, card = (place(w, view) for w in (view.title, view.spans, view.card))
    assert title.left() == 0 and spans.right() == view.width() - 1
    assert title.right() < spans.left()
    assert max(title.bottom(), spans.bottom()) < card.top()
    assert card.left() == 0 and card.width() == view.width()
    for first, second in zip(items, items[1:]):
        assert place(first, view).right() < place(second, view).left()


def test_this_week_is_chosen_at_first(view):
    assert view.span is Span.WEEK
    assert view.spans.currentItem().text() == "本周"


@pytest.mark.parametrize("span", [Span.TODAY, Span.MONTH, Span.ALL])
def test_click_chooses_other_days_and_tells_it_once(view, span):
    told = []
    view.span_changed.connect(lambda: told.append(view.span))
    QTest.mouseClick(view.spans.items[span], LEFT)
    assert view.span is span
    assert told == [span]
    assert view.spans.currentItem() is view.spans.items[span]


def test_click_on_the_chosen_days_tells_nothing(view):
    told = []
    view.span_changed.connect(lambda: told.append(view.span))
    QTest.mouseClick(view.spans.items[Span.WEEK], LEFT)
    assert told == [] and view.span is Span.WEEK


def test_right_click_chooses_no_other_days(view):
    told = []
    view.span_changed.connect(lambda: told.append(view.span))
    QTest.mouseClick(view.spans.items[Span.ALL], RIGHT)
    assert told == [] and view.span is Span.WEEK


def test_nothing_is_listed_before_there_are_times(view):
    assert view.lines == [] and view.expanders == []
    assert view.summary.text() == ""
    # Also not when the color comes first, like in the app.
    view.set_accent(ACCENT)
    assert view.lines == [] and view.summary.text() == ""


@pytest.mark.parametrize(
    "time, total, text",
    [
        (1, 1, "100%"),
        (1, 2, "50%"),
        (1, 3, "33%"),
        (2, 3, "67%"),
        (995, 1000, "100%"),
        (5, 1000, "<1%"),
        (6, 1000, "1%"),
        (1, 10**9, "<1%"),
    ],
)
def test_percent_is_rounded_but_never_zero(time, total, text):
    assert percent_text(time, total) == text


def test_categories_are_listed_with_time_and_share_the_longest_first(view):
    view.show_sums(SUMS)
    update()
    assert names(view) == CLOSED
    assert [texts(line) for line in view.lines] == [
        ["role", "4h 45m", "48%"],
        ["scene", "2h 35m", "26%"],
        ["practice", "1h 20m", "13%"],
        ["练习", "45m", "8%"],
        ["未选分类", "35m", "6%"],
    ]
    shares = [285, 155, 80, 45, 35]
    assert [line.bar.share for line in view.lines] == [
        pytest.approx(minutes * MINUTE / TOTAL) for minutes in shares
    ]
    tops = [place(line, view.card).top() for line in view.lines]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    assert place(view.summary, view.card).bottom() < tops[0]


@pytest.mark.parametrize("span", list(Span))
def test_total_of_the_chosen_days_is_above_the_lines(view, span):
    view.spans.setCurrentItem(span)
    view.show_sums(SUMS)
    assert view.summary.text() == STRINGS[f"statistics.{span}_total"].format(
        time="10h"
    )
    assert "10h" in view.summary.text()
    start = "" if span is Span.ALL else NAMES[span]
    assert view.summary.text().startswith(start + "共")


@pytest.mark.parametrize("span", list(Span))
@pytest.mark.parametrize("sums", [{}, {("role", "line"): 0}])
def test_days_without_time_say_so_and_list_nothing(view, span, sums):
    view.show_sums(SUMS)
    view.spans.setCurrentItem(span)
    view.show_sums(sums)
    update()
    assert view.lines == [] and view.expanders == []
    start = "" if span is Span.ALL else NAMES[span]
    assert view.summary.text() == start + "无记录"
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert view.card.findChildren(Line) == []


def test_times_that_cannot_be_read_keep_what_is_shown_of_the_same_days(view):
    view.show_sums(SUMS)
    click(view, "role")
    lines = list(view.lines)
    view.show_sums(None)
    assert all(old is new for old, new in zip(lines, view.lines, strict=True))
    assert view.summary.text() == "本周共 10h"
    # And the next ones are shown as usual.
    view.show_sums({("role", "line"): MINUTE})
    assert names(view) == ["role", "line"]


def test_times_of_other_days_are_not_kept_if_these_cannot_be_read(view):
    view.show_sums(SUMS)
    click(view, "role")
    QTest.mouseClick(view.spans.items[Span.TODAY], LEFT)
    view.show_sums(None)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert view.lines == [] and view.expanders == []
    assert view.card.findChildren(Line) == []
    assert view.summary.text() == ""
    # Not shown again for the days they were of, which may be old by then.
    QTest.mouseClick(view.spans.items[Span.WEEK], LEFT)
    view.show_sums(None)
    assert view.lines == [] and view.summary.text() == ""
    view.show_sums(SUMS)
    assert names(view)[:2] == ["role", "line"]
    assert view.summary.text() == "本周共 10h"


def test_nothing_is_shown_if_the_first_times_cannot_be_read(view):
    view.show_sums(None)
    view.set_accent(ACCENT)
    assert view.lines == [] and view.summary.text() == ""


def test_total_changes_with_the_days_even_if_the_times_are_the_same(view):
    view.show_sums(SUMS)
    QTest.mouseClick(view.spans.items[Span.TODAY], LEFT)
    view.show_sums(SUMS)
    assert view.summary.text() == "今日共 10h"


def test_only_categories_with_steps_can_be_opened(view):
    view.show_sums(SUMS)
    assert [button.category for button in view.expanders] == ["role", "scene", ""]
    for line in view.lines:
        button = line.parentWidget()
        if line.full_name in ("practice", "练习"):
            # Only time without a step, or with nothing at all.
            assert button is view.card and line.arrow is None
        else:
            assert isinstance(button, Expander) and button.line is line
            assert shows(line.arrow, RIGHT_ARROW)
            assert line.arrow.size() == QSize(12, 12)
            assert not button.isChecked()
            assert place(line, button) == button.rect()
            assert button.parentWidget() is view.card


def test_click_shows_the_steps_below_the_category_the_longest_first(view):
    view.show_sums(SUMS)
    click(view, "role")
    assert names(view) == ["role", "line", "color", "未选进度", *CLOSED[1:]]
    assert [texts(line) for line in view.lines[:4]] == [
        ["role", "4h 45m", "48%"],
        ["line", "2h 30m", "25%"],
        ["color", "1h 35m", "16%"],
        ["未选进度", "40m", "7%"],
    ]
    assert [line.bar.share for line in view.lines[1:4]] == [
        pytest.approx(minutes * MINUTE / TOTAL) for minutes in (150, 95, 40)
    ]
    button = expander(view, "role")
    assert button.isChecked()
    assert shows(button.line.arrow, DOWN)
    assert shows(expander(view, "scene").line.arrow, RIGHT_ARROW)
    tops = [place(line, view.card).top() for line in view.lines]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    # Steps have no arrow and cannot be opened.
    for line in view.lines[1:4]:
        assert line.arrow is None and line.parentWidget() is view.card


def test_steps_without_a_category_are_listed_too(view):
    view.show_sums(SUMS)
    click(view, "")
    assert names(view) == [*CLOSED, "sketch"]
    assert texts(view.lines[-1]) == ["sketch", "35m", "6%"]


def test_another_click_hides_the_steps_again(view):
    view.show_sums(SUMS)
    click(view, "role")
    click(view, "role")
    assert names(view) == CLOSED
    assert not expander(view, "role").isChecked()
    assert shows(expander(view, "role").line.arrow, RIGHT_ARROW)
    click(view, "role")
    assert names(view)[:4] == ["role", "line", "color", "未选进度"]


def test_each_category_is_opened_by_itself(view):
    view.show_sums(SUMS)
    click(view, "scene")
    assert names(view) == ["role", "scene", "color", "sketch", *CLOSED[2:]]
    click(view, "role")
    assert names(view) == [
        "role", "line", "color", "未选进度", "scene", "color", "sketch", *CLOSED[2:]
    ]  # fmt: skip
    click(view, "scene")
    assert names(view) == ["role", "line", "color", "未选进度", *CLOSED[1:]]


def test_click_on_any_part_of_the_line_opens_it(view):
    view.show_sums(SUMS)
    update()
    for index, part in enumerate(("arrow", "name", "bar", "time", "percent")):
        target = getattr(expander(view, "role").line, part)
        # Qt finds what is there, like for a real click.
        click_at(view, place(target, view).center())
        assert expander(view, "role").isChecked() == (index % 2 == 0), part


def test_right_click_opens_nothing(view):
    view.show_sums(SUMS)
    QTest.mouseClick(expander(view, "role"), RIGHT)
    update()
    assert names(view) == CLOSED


def test_opened_categories_stay_opened_with_other_times_and_days(view):
    view.show_sums(SUMS)
    click(view, "scene")
    view.show_sums({**SUMS, ("scene", "sketch"): 60 * MINUTE})
    assert names(view)[1:4] == ["scene", "color", "sketch"]
    assert texts(view.lines[3])[1] == "1h"
    QTest.mouseClick(view.spans.items[Span.ALL], LEFT)
    view.show_sums({("scene", "line"): MINUTE, ("role", "line"): 2 * MINUTE})
    assert names(view) == ["role", "scene", "line"]
    # Also if it is not there meanwhile.
    view.show_sums({("role", "line"): MINUTE})
    view.show_sums(SUMS)
    assert names(view)[1:4] == ["scene", "color", "sketch"]


def test_same_times_are_not_made_again(view):
    view.show_sums(SUMS)
    click(view, "role")
    lines, expanders = list(view.lines), list(view.expanders)
    view.show_sums(dict(SUMS))
    assert all(old is new for old, new in zip(lines, view.lines, strict=True))
    assert all(old is new for old, new in zip(expanders, view.expanders, strict=True))


def test_times_that_are_changed_later_by_the_caller_are_not_shown(view):
    sums = dict(SUMS)
    view.show_sums(sums)
    sums[("role", "line")] = 0
    view.show_sums(sums)
    assert texts(view.lines[1]) == ["role", "2h 15m", "30%"]


def test_old_lines_are_gone_at_once(view):
    view.show_sums(SUMS)
    click(view, "role")
    old = list(view.lines)
    view.show_sums({("role", "line"): MINUTE})
    assert len(view.lines) == 2
    assert [line for line in old if line.isVisible()] == []
    update()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert view.card.findChildren(Line) == view.lines
    assert view.card.findChildren(Expander) == view.expanders


def test_bars_times_and_percents_line_up(view):
    view.show_sums(SUMS)
    click(view, "role")
    click(view, "")
    update()
    for part in ("name", "bar", "time", "percent"):
        places = [place(getattr(line, part), view.card) for line in view.lines]
        assert len({(p.left(), p.right()) for p in places}) == 1, part
    for line in view.lines:
        name, bar, time, percent = (
            place(w, view.card) for w in (line.name, line.bar, line.time, line.percent)
        )
        assert bar.left() - name.right() == time.left() - bar.right() == GAP + 1
        assert percent.left() - time.right() == GAP + 1
        assert percent.right() < view.card.width()
        for label in (line.time, line.percent):
            assert label.alignment() & Qt.AlignmentFlag.AlignRight
            assert label.width() >= label.sizeHint().width()
        # In the middle of its line.
        middle = place(line, view.card).center().y()
        assert abs(bar.center().y() - middle) <= 1
    arrows = [place(b.line.arrow, view.card) for b in view.expanders]
    assert len({a.left() for a in arrows}) == 1
    assert arrows[0].right() < place(view.lines[0].name, view.card).left()
    # Where the text of the total starts.
    summary = place(view.summary, view.card).left()
    assert arrows[0].left() == summary + view.summary.contentsMargins().left()
    assert view.summary.contentsMargins().left() == 8


def test_lines_of_steps_are_lower_and_fainter(view, dark):
    view.show_sums(SUMS)
    click(view, "role")
    category, step = view.lines[0], view.lines[1]
    assert category.height() == ROW_HEIGHT == 32 and step.height() == STEP_HEIGHT == 28
    assert expander(view, "role").height() == ROW_HEIGHT
    assert category.bar.height() == BAR and step.bar.height() == STEP_BAR < BAR
    assert category.name.font().pixelSize() == 14
    assert step.name.font().pixelSize() == step.time.font().pixelSize() == 13
    for label in (step.name, step.time):
        assert (label.lightColor, label.darkColor) == SECONDARY_TEXT
    for line in (category, step):
        assert (line.percent.lightColor, line.percent.darkColor) == HINT_TEXT
        assert line.percent.font().pixelSize() == 12
    assert (view.summary.lightColor, view.summary.darkColor) == HINT_TEXT


def test_names_have_the_width_of_the_widest_also_of_hidden_steps(view):
    metrics = QFontMetrics(make_font(14))
    view.show_sums({("ab", "a much longer step"): MINUTE, ("c", ""): MINUTE})
    update()
    width = metrics.horizontalAdvance("a much longer step")
    assert 0 < width < MAX_NAME
    assert [line.name.width() for line in view.lines] == [width, width]
    click(view, "ab")
    assert [line.name.width() for line in view.lines] == [width] * 3
    assert view.lines[1].name.text() == "a much longer step"
    # The name for no step only counts where it is listed.
    view.show_sums({("ab", ""): MINUTE})
    assert view.lines[0].name.width() == metrics.horizontalAdvance("ab")
    view.show_sums({("ab", ""): MINUTE, ("ab", "c"): MINUTE})
    assert view.lines[0].name.width() == metrics.horizontalAdvance("未选进度")


@pytest.mark.parametrize(
    "names",
    [
        ["种类00", "种类01", "种类02"],
        ["草图 sketch"],
        ["练习 Day3", "角色设计", "背景"],
        ["Lineart", "a"],
    ],
)
def test_widest_name_is_whole_when_widths_are_not_whole_numbers(
    unhinted, view, names
):
    view.show_sums(
        {(name, "x"): (index + 1) * 61 * MINUTE for index, name in enumerate(names)}
    )
    click(view, names[-1])
    widths = []
    for line in view.lines:
        font = line.name.font()
        assert font.hintingPreference() == QFont.HintingPreference.PreferNoHinting
        widths.append(QFontMetricsF(font).horizontalAdvance(line.full_name))
        assert line.name.text() == line.full_name
        assert widths[-1] <= line.name.width()
    # Otherwise this would test nothing.
    assert max(widths) != round(max(widths))
    # No wider than it has to be.
    assert view.lines[0].name.width() - max(widths) < 1
    # The times too, which are not shortened, but would be cut off.
    for line in view.lines:
        real = QFontMetricsF(line.time.font()).horizontalAdvance(line.time.text())
        assert real <= line.time.width()


def test_times_have_the_width_of_the_widest_also_of_hidden_steps(view):
    metrics = QFontMetrics(make_font(14))
    # The step is shorter, but its text is longer.
    view.show_sums({("a", "x"): 119 * MINUTE, ("a", "y"): MINUTE, ("b", ""): 2 * MINUTE})
    update()
    assert [texts(line)[1] for line in view.lines] == ["2h", "2m"]
    width = metrics.horizontalAdvance("1h 59m")
    assert [line.time.width() for line in view.lines] == [width, width]
    bar = view.lines[0].bar.width()
    click(view, "a")
    assert [line.time.width() for line in view.lines] == [width] * 4
    assert view.lines[0].bar.width() == bar
    for line in view.lines:
        assert line.time.width() >= line.time.sizeHint().width()


def test_very_long_times_are_not_cut_off(view):
    hour = 60 * MINUTE
    view.show_sums({("a", "x"): 123456 * hour + 59 * MINUTE, ("b", ""): MINUTE})
    update()
    line = view.lines[0]
    assert line.time.text() == "123456h 59m"
    assert line.time.width() >= line.time.sizeHint().width()
    assert line.time.width() == view.lines[1].time.width()
    assert place(line.percent, view).right() < view.width()


def test_long_name_is_shortened_and_whole_in_the_tooltip(view):
    long = "w" * 40
    view.show_sums({(long, "x"): MINUTE, ("", ""): MINUTE})
    update()
    line = view.lines[0]
    assert line.name.width() == MAX_NAME == 160
    assert line.name.text() != long and line.name.text().endswith("…")
    assert long in line.name.toolTip()
    assert line.full_name == long
    assert expander(view, long).accessibleName().startswith(long)
    assert line.text() == f"{long}，1m，50%"
    # The rest still fits.
    assert place(line.percent, view).right() < view.width()


def test_view_is_never_narrower_than_its_lines(view):
    view.show_sums({("w" * 40, "x"): 600 * MINUTE})
    view.resize(1, 1)
    update()
    line = view.lines[0]
    assert line.bar.width() >= 40
    assert place(line.percent, view.card).right() < view.card.width()
    assert view.card.width() == view.width()


def test_screen_readers_get_the_whole_line_and_whether_it_is_opened(view):
    view.show_sums(SUMS)
    button = expander(view, "role")
    assert button.accessibleName() == "role，4h 45m，48%"
    assert button.isCheckable() and not button.isChecked()
    assert expander(view, "").accessibleName() == "未选分类，35m，6%"
    assert view.lines[3].text() == "练习，45m，8%"


def test_keys_open_the_category_which_keeps_the_focus(view):
    view.show_sums(SUMS)
    update()
    expander(view, "scene").setFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
    update()
    assert names(view)[1:4] == ["scene", "color", "sketch"]
    assert QApplication.focusWidget() is expander(view, "scene")
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
    update()
    assert names(view) == CLOSED
    assert QApplication.focusWidget() is expander(view, "scene")


def test_focus_stays_on_the_category_when_the_times_change(view):
    view.show_sums(SUMS)
    update()
    expander(view, "scene").setFocus()
    view.show_sums({**SUMS, ("role", "line"): MINUTE})
    update()
    assert QApplication.focusWidget() is expander(view, "scene")
    # If it is gone, nothing in the view takes the focus instead.
    view.show_sums({("role", "line"): MINUTE})
    update()
    assert QApplication.focusWidget() not in view.expanders


def test_focus_is_kept_while_another_window_is_used(view):
    view.show_sums(SUMS)
    update()
    expander(view, "scene").setFocus()
    other = QWidget()
    other.show()
    other.activateWindow()
    update()
    assert not expander(view, "scene").hasFocus()
    view.show_sums({**SUMS, ("role", "line"): MINUTE})
    update()
    assert view.focusWidget() is expander(view, "scene")
    view.activateWindow()
    update()
    assert QApplication.focusWidget() is expander(view, "scene")
    other.close()
    other.deleteLater()


def test_focus_of_something_else_is_not_taken(view):
    view.show_sums(SUMS)
    update()
    item = view.spans.items[Span.ALL]
    item.setFocus()
    view.show_sums({**SUMS, ("role", "line"): MINUTE})
    click(view, "role")
    # The click gave it to the button, as for any button.
    assert QApplication.focusWidget() is expander(view, "role")
    item.setFocus()
    view.show_sums(SUMS)
    update()
    assert QApplication.focusWidget() is item


def test_tab_goes_through_the_days_and_then_down_the_categories(view):
    view.show_sums(SUMS)
    click(view, "scene")
    update()
    stops = view.tab_stops()
    assert stops == [*view.spans.items.values(), *view.expanders]
    assert len(stops) == 7
    stops[0].setFocus()
    for following in stops[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    for previous in reversed(stops[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
        assert QApplication.focusWidget() is previous


def test_tab_leaves_the_view_after_the_last_category_also_after_clicks(app):
    holder = QWidget()
    before = QPushButton("before", holder)
    view = BreakdownView()
    view.setParent(holder)
    after = QPushButton("after", holder)
    before.move(0, 440)
    view.setGeometry(0, 0, 520, 400)
    after.move(0, 420)
    holder.resize(520, 460)
    holder.show()
    holder.activateWindow()
    view.show_sums(SUMS)
    click(view, "scene")
    click(view, "role")
    stops = [before, *view.tab_stops(), after]
    assert len(stops) == 9
    stops[0].setFocus()
    for following in stops[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is following
    for previous in reversed(stops[:-1]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
        assert QApplication.focusWidget() is previous
    holder.close()
    holder.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_controls_get_the_frame_of_the_keyboard_and_the_enter_key(view):
    view.show_sums(SUMS)
    for control in view.tab_stops():
        assert framed(control) is control
        # What the Enter key clicks in the main window.
        assert isinstance(control, QPushButton)


def test_bars_have_the_accent_and_those_of_steps_less_of_it(view, dark):
    view.show_sums(SUMS)
    click(view, "role")
    step = QColor(PROGRESS[dark])
    step.setAlpha(STEP_ALPHA)
    assert view.lines[0].bar.color == PROGRESS[dark]
    assert view.lines[1].bar.color == step
    view.set_accent(ACCENT)
    step = QColor(ACCENT)
    step.setAlpha(STEP_ALPHA)
    assert names(view)[:2] == ["role", "line"]
    assert [line.bar.color for line in view.lines[:5]] == [ACCENT, step, step, step, ACCENT]
    assert 0 < STEP_ALPHA < 255
    assert view.spans.lightIndicatorColor == view.spans.darkIndicatorColor == ACCENT
    # Also of what is made later.
    view.show_sums({("x", ""): MINUTE})
    assert view.lines[0].bar.color == ACCENT


def colors_of(widget, background):
    """Return the color of each pixel of its middle row, over this color."""
    holder = QWidget()
    holder.setStyleSheet(f"background: {background.name()}")
    widget.setParent(holder)
    widget.move(0, 0)
    holder.resize(widget.size())
    image = holder.grab().toImage()
    row = [image.pixelColor(x, widget.height() // 2) for x in range(widget.width())]
    widget.setParent(None)
    holder.deleteLater()
    return row


def blend(color, background):
    alpha = color.alphaF()
    return [
        round(alpha * top + (1 - alpha) * bottom)
        for top, bottom in zip(color.getRgb()[:3], background.getRgb()[:3])
    ]


def close(color, wanted):
    return all(abs(a - b) <= 1 for a, b in zip(color.getRgb()[:3], wanted))


@pytest.mark.parametrize("share, filled", [(0.25, 50), (0.5, 100), (1, 200)])
def test_bar_is_filled_as_far_as_the_share(app, dark, share, filled):
    background = QColor("#2b2b2b" if dark else "#fbfbfb")
    bar = ShareBar(share, ACCENT, BAR)
    bar.resize(200, BAR)
    row = colors_of(bar, background)
    track = blend(TRACK[dark], background)
    # Not the round ends.
    for x in range(BAR, 200 - BAR):
        if x < filled - BAR:
            assert close(row[x], ACCENT.getRgb()[:3]), x
        elif x > filled + 1:
            assert close(row[x], track), x
    assert contrast(ACCENT, QColor(*track)) > contrast(background, QColor(*track))
    # What is not filled can still be seen.
    assert contrast(background, QColor(*track)) > 1.15


def test_bar_of_very_little_time_is_still_a_dot(app, dark):
    background = QColor("#2b2b2b" if dark else "#fbfbfb")
    bar = ShareBar(0.0001, ACCENT, BAR)
    bar.resize(200, BAR)
    row = colors_of(bar, background)
    assert close(row[BAR // 2], ACCENT.getRgb()[:3])
    assert close(row[BAR + 2], blend(TRACK[dark], background))


def test_category_that_can_be_opened_shows_the_mouse_on_it(view, dark):
    view.show_sums(SUMS)
    update()
    button = expander(view, "role")

    def pixel():
        image = picture(button, "#2b2b2b" if dark else "#fbfbfb")
        # Above the texts, and not in a round corner.
        return image.pixelColor(button.width() // 2, 2)

    plain = pixel()
    hover(button)
    assert close(pixel(), blend(HOVERED[dark], plain))
    # With corners as round as it says, for what is drawn around it.
    image = picture(button, "#2b2b2b" if dark else "#fbfbfb")
    assert Expander.own_radius == 4
    assert image.pixelColor(0, 0) == plain
    assert image.pixelColor(1, 1) != plain
    # It can be seen, in each theme.
    assert contrast(pixel(), plain) > 1.07
    hover(button, False)
    assert pixel() == plain
    hover(button)
    QTest.mousePress(button, LEFT)
    assert close(pixel(), blend(PRESSED[dark], plain))
    assert pixel() not in (plain, QColor(*blend(HOVERED[dark], plain)))
    # Released somewhere else, it is not clicked.
    QTest.mouseRelease(button, LEFT, pos=QPoint(-5, -5))
    assert names(view) == CLOSED


class Sizes(QObject):
    """Keeps each size that a widget is given."""

    def __init__(self, widget):
        super().__init__(widget)
        self.seen = []
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.seen.append(event.size().toTuple())
        return False


@pytest.fixture
def in_page(app):
    """A view that is as high as its lines need, above other things, like
    in the page of records."""
    page = QWidget()
    widget = BreakdownView()
    layout = QVBoxLayout(page)
    layout.addWidget(widget)
    layout.addStretch(1)
    page.resize(520, 600)
    page.show()
    update()
    yield widget
    page.close()
    page.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


FEW = {("role", "line"): 150 * MINUTE}


@pytest.mark.parametrize("first, then", [(SUMS, FEW), (FEW, SUMS), (SUMS, {}), ({}, SUMS)])
def test_choice_of_days_keeps_its_size_while_the_lines_change(in_page, first, then):
    view = in_page
    view.show_sums(first)
    update()
    spans = view.spans
    size, height = spans.size().toTuple(), view.height()
    assert size == spans.sizeHint().toTuple()
    sizes = Sizes(spans)
    slides = []
    spans.slideAni.valueChanged.connect(slides.append)
    QTest.mouseClick(spans.items[Span.TODAY], LEFT)
    view.show_sums(then)
    update()
    QTest.qWait(250)
    assert view.height() != height
    # The view is not as high as it will be for a moment, and the choice
    # does not grow with it.
    assert sizes.seen == [] and spans.size().toTuple() == size
    end = spans.items[Span.TODAY].x()
    assert slides[-1] == end == 0
    # It was on its way, and not there at once.
    assert len(slides) > 2 and all(0 <= value <= slides[0] for value in slides)


def test_choice_of_days_is_not_higher_in_a_view_that_is(view):
    view.show_sums(FEW)
    update()
    # The view of these tests is higher than its lines need.
    assert view.height() > view.sizeHint().height()
    assert view.spans.height() == view.spans.sizeHint().height()


def test_other_lines_do_not_react_to_the_mouse(view):
    view.show_sums(SUMS)
    update()
    line = view.lines[2]
    assert line.full_name == "practice"
    before = picture(line)
    hover(line)
    QTest.mouseClick(line, LEFT)
    update()
    assert names(view) == CLOSED
    assert view.lines[2] is line and picture(line) == before
