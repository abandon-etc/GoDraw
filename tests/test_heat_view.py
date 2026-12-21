"""The heat map: a square for each day of the last year (F5)."""

import sqlite3
from datetime import date, timedelta
from math import ceil, floor
from types import SimpleNamespace

import pytest
from helpers import contrast
from PySide6.QtCore import (
    QAbstractAnimation,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QHelpEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QRegion,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from godraw import day_card, floating_window, heat_view
from godraw.breakdown import Part
from godraw.day_card import (
    DISTANCE,
    MAX_WIDTH,
    MIN_WIDTH,
    PADDING,
    ROW_GAP,
    ROWS_GAP,
    SHOWN,
    DayCard,
    Row,
    rows_of,
)
from godraw.heat_view import (
    ALPHAS,
    EMPTY,
    FRAME,
    GAP,
    HOVER_SCALE,
    MONTHS_HEIGHT,
    NEAR,
    PITCH,
    REACH,
    SHADOW_ROOM,
    SQUARE,
    STIFFNESS,
    DAMPING,
    WAVE_EACH,
    WAVE_MS,
    WAVE_START,
    HeatView,
    bulge,
    layer_place,
)
from godraw.heatmap import LEVELS, WEEKS, heat
from godraw.heat_view import month_text
from godraw.strings import STRINGS
from godraw.menus import FILL
from godraw.record_text import day_text
from godraw.theme import HINT_TEXT, OWN_BLOCK, PROGRESS, make_font, use_dark
from test_own_buttons import looks  # noqa: F401

MINUTE = 60_000
# A Monday.
TODAY = date(2026, 12, 7)
TIMES = {
    "2026-12-07": 90 * MINUTE,
    "2026-12-06": 30 * MINUTE,
    "2026-12-01": 50 * MINUTE,
    "2026-11-30": 120 * MINUTE,
    "2026-11-01": 70 * MINUTE,
    "2026-01-05": MINUTE,
}
ACCENT = QColor("#c03a8e")
CARD = {False: "#fbfbfb", True: "#2b2b2b"}


def update():
    QApplication.processEvents()


@pytest.fixture
def view(app):
    widget = HeatView()
    widget.set_accent(ACCENT)
    widget.resize(532, 220)
    widget.show_weeks(heat(TIMES, TODAY))
    widget.show()
    update()
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def place(widget, ancestor):
    return QRect(widget.mapTo(ancestor, QPoint()), widget.size())


def day_of(view, text):
    (found,) = [
        day for week in view.squares.weeks for day in week if str(day.date) == text
    ]
    return found


def picture(widget, background):
    """Return what it paints itself, over this color."""
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(background))
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image


def blend(color, background):
    alpha = color.alphaF()
    return QColor(
        *(
            round(alpha * top + (1 - alpha) * bottom)
            for top, bottom in zip(color.getRgb()[:3], background.getRgb()[:3])
        )
    )


def shade(level, dark, color=ACCENT):
    """Return the color of a square of this level on a card."""
    empty = blend(EMPTY[dark], QColor(CARD[dark]))
    top = QColor(color)
    top.setAlpha(ALPHAS[level])
    return blend(top, empty)


def close(color, wanted):
    return all(abs(a - b) <= 1 for a, b in zip(color.getRgb()[:3], wanted.getRgb()[:3]))


def test_texts_are_the_ones_the_user_has_seen():
    assert STRINGS["heat.title"] == "每日时长"
    assert STRINGS["heat.weekdays"] == ["一", "", "三", "", "五", "", "日"]
    assert month_text(2026, 12) == "12月"
    assert STRINGS["heat.days"].format(days=197) == "近一年画了 197 天"
    assert (STRINGS["heat.less"], STRINGS["heat.more"]) == ("少", "多")


def test_title_is_above_the_card_with_the_squares_and_what_they_mean(view):
    assert view.title.text() == "每日时长"
    title, card = place(view.title, view), place(view.card, view)
    assert title.left() == card.left() == 0 and card.width() == view.width()
    assert title.bottom() < card.top()
    squares, summary, less, legend, more = (
        place(widget, view.card)
        for widget in (view.squares, view.summary, view.less, view.legend, view.more)
    )
    assert squares.left() == summary.left() == 16
    assert squares.right() == more.right() == view.card.width() - 16 - 1
    assert squares.bottom() < min(summary.top(), legend.top())
    assert summary.right() < less.left() < less.right() < legend.left()
    assert legend.right() < more.left()
    assert (view.less.text(), view.more.text()) == ("少", "多")
    # In one line.
    middles = {rect.center().y() for rect in (summary, less, legend, more)}
    assert max(middles) - min(middles) <= 1
    assert summary.bottom() < view.card.height() and legend.bottom() < view.card.height()
    for label in (view.summary, view.less, view.more):
        assert (label.lightColor, label.darkColor) == HINT_TEXT


def test_squares_are_columns_of_weeks_with_this_week_at_the_right_edge(view):
    squares = view.squares
    assert (SQUARE, GAP, PITCH) == (11, 3, 14)
    # Room for the names of the months, which are 11 high, and a gap.
    assert MONTHS_HEIGHT == 18
    shown = squares.shown()
    assert shown == squares.weeks[-len(shown) :] and len(shown) == 34
    for column, week in enumerate(reversed(shown)):
        for day in week:
            rect = squares.square(day)
            assert rect.size().toTuple() == (SQUARE, SQUARE)
            assert rect.right() == squares.width() - 1 - column * PITCH
            # Monday at the top, below the months.
            assert rect.top() == MONTHS_HEIGHT + day.date.weekday() * PITCH
            assert squares.rect().contains(rect)
    assert squares.height() == MONTHS_HEIGHT + 7 * PITCH - GAP
    # The last week ends today, which is its only day here.
    assert [str(day.date) for day in shown[-1]] == ["2026-12-07"]
    assert squares.square(shown[-1][0]).topRight() == QPoint(
        squares.width() - 1, MONTHS_HEIGHT
    )
    # The weekdays have their room on the left.
    assert squares.square(shown[0][0]).left() >= squares.left
    assert squares.square(shown[0][0]).left() < squares.left + PITCH


@pytest.mark.parametrize(
    ("width", "count"),
    [(532, 34), (533, 34), (534, 34), (535, 35), (786, 52), (787, 53), (1000, 53)],
)
def test_only_the_latest_weeks_that_fit_are_shown(view, width, count):
    view.resize(width, 220)
    update()
    squares = view.squares
    assert squares.width() == width - 32
    shown = squares.shown()
    assert len(shown) == count == min(WEEKS, (squares.width() - squares.left + GAP) // PITCH)
    assert shown == squares.weeks[-count:]
    hidden = [day for week in squares.weeks[:-count] for day in week]
    assert all(squares.square(day) is None for day in hidden)
    assert len(hidden) == 7 * (WEEKS - count)
    # Nothing on the weekdays, and nothing wider than the widget.
    first = squares.square(shown[0][0])
    assert first.left() >= squares.left and squares.rect().contains(first)


def test_view_is_never_narrower_than_what_is_below_the_squares(view):
    view.show_weeks(heat({str(TODAY - timedelta(days=n)): 5 for n in range(365)}, TODAY))
    assert view.summary.text() == "近一年画了 365 天"
    view.resize(1, 1)
    update()
    squares = view.squares
    assert view.card.width() == view.width() == squares.width() + 32
    # Some months can still be seen.
    assert len(squares.shown()) >= 12
    assert squares.square(squares.shown()[0][0]).left() >= squares.left
    # What they mean still fits below them.
    assert place(view.more, view.card).right() < view.card.width()
    assert place(view.summary, view.card).right() < place(view.less, view.card).left()


def test_square_has_the_shade_of_its_level(view, dark):
    view.set_accent(ACCENT)
    squares = view.squares
    image = picture(squares, CARD[dark])
    levels = {
        "2026-11-30": 4,
        "2026-12-07": 3,
        "2026-11-01": 3,
        "2026-12-01": 2,
        "2026-12-06": 1,
        "2026-12-05": 0,
    }
    for text, level in levels.items():
        day = day_of(view, text)
        assert day.level == level
        rect = squares.square(day)
        assert close(image.pixelColor(rect.center()), shade(level, dark)), text
        # All of it, but for its round corners.
        for point in (rect.center() - QPoint(4, 0), rect.center() + QPoint(0, 4)):
            assert close(image.pixelColor(point), shade(level, dark)), text
    # The corners are a little round, like those of other small things.
    rect = squares.square(day_of(view, "2026-11-30"))
    assert close(image.pixelColor(rect.topLeft() + QPoint(1, 1)), shade(4, dark))
    for corner in (rect.topLeft(), rect.bottomRight()):
        assert not close(image.pixelColor(corner), shade(4, dark))
    # Between the squares, and after today, there is nothing.
    last = squares.square(day_of(view, "2026-12-07"))
    for point in (last.center() + QPoint(0, PITCH), last.center() - QPoint(7, 0)):
        assert image.pixelColor(point) == QColor(CARD[dark])
    assert squares.under(QPointF(last.center() + QPoint(0, PITCH))) is None


def test_shades_can_be_told_apart_in_each_theme(app, dark):
    card = QColor(CARD[dark])
    for color in (PROGRESS[dark], ACCENT):
        shades = [shade(level, dark, color) for level in range(LEVELS + 1)]
        assert len(ALPHAS) == LEVELS + 1 and list(ALPHAS) == sorted(set(ALPHAS))
        assert ALPHAS[0] == 0 and ALPHAS[-1] == 255
        # A day without time can be seen on the card, and each level is
        # further from it than the one before.
        distances = [contrast(shades[0], one) for one in shades]
        assert contrast(card, shades[0]) > 1.15
        assert distances == sorted(distances)
        assert all(b / a > 1.1 for a, b in zip(distances, distances[1:]))


def test_legend_has_a_square_of_each_level(view, dark):
    view.set_accent(ACCENT)
    legend = view.legend
    assert legend.size().toTuple() == ((LEVELS + 1) * PITCH - GAP, SQUARE)
    image = picture(legend, CARD[dark])
    for level in range(LEVELS + 1):
        point = QPoint(level * PITCH + SQUARE // 2, SQUARE // 2)
        assert close(image.pixelColor(point), shade(level, dark)), level
    assert image.pixelColor(SQUARE + 1, SQUARE // 2) == QColor(CARD[dark])


def test_squares_have_the_accent_or_a_color_of_the_app_without_one(app, dark):
    widget = HeatView()
    try:
        widget.show_weeks(heat(TIMES, TODAY))
        assert widget.squares.color == widget.legend.color == PROGRESS[dark]
        widget.set_accent(ACCENT)
        assert widget.squares.color == widget.legend.color == ACCENT
        widget.resize(532, 220)
        image = picture(widget.squares, CARD[dark])
        rect = widget.squares.square(day_of(widget, "2026-11-30"))
        assert close(image.pixelColor(rect.center()), ACCENT)
    finally:
        widget.deleteLater()


def test_months_are_named_above_the_week_with_their_first_day(view):
    squares = view.squares
    months = squares.months()
    assert [name for _, name in months] == [f"{n}月" for n in (5, 6, 7, 8, 9, 10, 11, 12)]
    for x, name in months:
        month = int(name[:-1])
        first = day_of(view, f"2026-{month:02}-01")
        assert squares.square(first).left() == x
    # Not the month of the first week, which began before it.
    assert shown_month(squares.shown()[0]) == 4
    # They do not run into each other.
    places = [x for x, _ in months]
    assert all(b - a >= 4 * PITCH for a, b in zip(places, places[1:]))


def shown_month(week):
    return week[0].date.month


def test_month_without_room_for_its_name_has_none(view):
    # The first of December is in the last week but one, a Tuesday.
    squares = view.squares
    assert squares.months()[-1] == (squares.width() - 2 * PITCH + GAP, "12月")
    view.show_weeks(heat(TIMES, date(2026, 12, 1)))
    update()
    assert [str(day.date) for day in squares.shown()[-1]] == ["2026-11-30", "2026-12-01"]
    assert [name for _, name in squares.months()][-1] == "11月"


def test_months_and_weekdays_are_painted_in_the_color_of_hints(view, dark):
    squares = view.squares
    image = picture(squares, CARD[dark])
    text = blend(HINT_TEXT[dark], QColor(CARD[dark]))

    card = QColor(CARD[dark])
    strongest = contrast(text, card)

    def has_text(rect):
        rect &= image.rect()
        found = [
            contrast(image.pixelColor(x, y), card)
            for x in range(rect.left(), rect.right() + 1)
            for y in range(rect.top(), rect.bottom() + 1)
        ]
        # Small text is not as strong as its color, but never stronger.
        assert max(found) <= strongest * 1.02
        return max(found) > strongest / 3

    for x, _ in squares.months():
        width = min(2 * PITCH, squares.width() - x)
        assert has_text(QRect(x, 0, width, MONTHS_HEIGHT - GAP))
    # Nothing between two names, nor in the corner above the weekdays.
    first = squares.months()[0][0]
    assert not has_text(QRect(first + 2 * PITCH + 2, 0, PITCH, MONTHS_HEIGHT - GAP))
    assert not has_text(QRect(0, 0, squares.left, MONTHS_HEIGHT - GAP))
    for row, name in enumerate(STRINGS["heat.weekdays"]):
        rect = QRect(0, MONTHS_HEIGHT + row * PITCH - 1, squares.left - 4, SQUARE + 2)
        assert has_text(rect) == bool(name), row
    # No text on the squares.
    column = squares.square(squares.shown()[0][0])
    assert not has_text(QRect(column.left(), MONTHS_HEIGHT, SQUARE, 7 * PITCH - GAP))


def test_weekdays_have_room_on_the_left(view):
    squares = view.squares
    metrics = QFontMetrics(make_font(11))
    widest = max(metrics.horizontalAdvance(name) for name in STRINGS["heat.weekdays"])
    assert widest > 0 and squares.left == widest + 5


def test_square_says_its_day_and_time(view):
    squares = view.squares
    assert squares.tip(day_of(view, "2026-12-07")) == "2026年12月7日 星期一 · 1h 30m"
    assert squares.tip(day_of(view, "2026-12-06")) == "2026年12月6日 星期日 · 30m"
    assert squares.tip(day_of(view, "2026-12-05")) == "2026年12月5日 星期六 · 无记录"


def test_squares_have_no_tool_tip(view):
    squares = view.squares
    point = squares.square(day_of(view, "2026-11-30")).center()
    event = QHelpEvent(QEvent.Type.ToolTip, point, squares.mapToGlobal(point))
    # The card says it instead.
    QApplication.sendEvent(squares, event)
    update()
    assert not QToolTip.isVisible()


class Paints(QObject):
    """Counts how often a widget is asked to paint itself."""

    def __init__(self, widget):
        super().__init__(widget)
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def test_squares_are_painted_again_for_other_weeks_and_another_color(view):
    squares, legend = Paints(view.squares), Paints(view.legend)
    for _ in range(3):
        update()
    # Nothing is left to paint from showing it.
    before = squares.count, legend.count
    update()
    assert (squares.count, legend.count) == before
    view.show_weeks(heat({"2026-12-07": 5}, TODAY))
    update()
    assert squares.count == before[0] + 1
    view.set_accent(QColor("#40a060"))
    update()
    assert (squares.count, legend.count) == (before[0] + 2, before[1] + 1)


def test_summary_counts_the_days_with_time(view):
    assert view.summary.text() == "近一年画了 6 天"
    view.show_weeks(heat({"2026-12-07": 1}, TODAY))
    assert view.summary.text() == "近一年画了 1 天"
    assert view.squares.accessibleName() == "每日时长"
    assert view.squares.accessibleDescription() == view.summary.text()
    view.show_weeks(heat({}, TODAY))
    assert view.summary.text() == "近一年无记录"
    assert view.squares.accessibleDescription() == "近一年无记录"
    # The empty squares are still there.
    assert len(view.squares.shown()) == 34


def test_other_weeks_are_shown_at_once(view, dark):
    view.set_accent(ACCENT)
    squares = view.squares
    before = picture(squares, CARD[dark])
    view.show_weeks(heat({"2026-12-07": 5}, TODAY + timedelta(days=1)))
    assert [str(day.date) for day in squares.shown()[-1]] == ["2026-12-07", "2026-12-08"]
    after = picture(squares, CARD[dark])
    assert after != before
    rect = squares.square(day_of(view, "2026-12-07"))
    assert rect.topRight() == QPoint(squares.width() - 1, MONTHS_HEIGHT)
    assert close(after.pixelColor(rect.center()), shade(4, dark))
    below = squares.square(day_of(view, "2026-12-08"))
    assert below.top() == MONTHS_HEIGHT + PITCH
    assert close(after.pixelColor(below.center()), shade(0, dark))


def test_nothing_is_shown_before_there_are_weeks(app, dark):
    widget = HeatView()
    try:
        widget.resize(532, 220)
        assert widget.squares.shown() == [] and widget.summary.text() == ""
        assert widget.squares.months() == []
        assert widget.squares.under(QPointF(300, 40)) is None
        image = picture(widget.squares, CARD[dark])
        assert image.pixelColor(300, MONTHS_HEIGHT + 5) == QColor(CARD[dark])
    finally:
        widget.deleteLater()


def test_view_takes_no_focus(view):
    for widget in (view, view.squares, view.legend):
        assert widget.focusPolicy() == Qt.FocusPolicy.NoFocus


def hover(squares, point):
    """Say that the mouse moved here, like Windows does, without moving the
    mouse of the tests."""
    point = QPointF(point)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        point,
        squares.mapToGlobal(point),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(squares, event)


def leave(squares):
    QApplication.sendEvent(squares, QEvent(QEvent.Type.Leave))


def middle(squares, day):
    return QRectF(squares.square(day)).center()


def all_days(squares):
    return [day for week in squares.shown() for day in week]


@pytest.fixture
def animated(monkeypatch):
    monkeypatch.setattr(floating_window, "wants_animations", lambda: True)


def test_squares_bulge_less_further_from_the_mouse():
    # As the user chose them on a page to try them out.
    assert (HOVER_SCALE, REACH, NEAR) == (1.6, 4, 0.55)
    assert (STIFFNESS, DAMPING) == (380, pytest.approx(2 * 380**0.5 * 0.62))
    assert heat_view.SHADOW == {False: 0.28, True: 0.55}
    assert heat_view.OUTLINE == {False: 0.75, True: 0.9}
    assert bulge(0) == pytest.approx(1 + 0.6 * 0.55)
    assert bulge(PITCH) == pytest.approx(1 + 0.6 * 0.55 * (1 - 14 / 63) ** 2)
    assert 1 < bulge(2 * PITCH) < bulge(PITCH)
    assert bulge((REACH + 0.5) * PITCH) == 1
    assert bulge(10 * PITCH) == 1


def test_square_under_the_mouse_grows_and_those_near_it_a_little(view):
    squares = view.squares
    day = day_of(view, "2026-11-30")
    point = middle(squares, day)
    hover(squares, point)
    assert squares.scale(day) == HOVER_SCALE
    # The next week, and the next day.
    for text, distance in (("2026-12-07", PITCH), ("2026-12-01", PITCH)):
        assert squares.scale(day_of(view, text)) == pytest.approx(bulge(distance))
    assert squares.scale(day_of(view, "2026-11-23")) == pytest.approx(bulge(PITCH))
    # Five weeks before is too far.
    assert squares.scale(day_of(view, "2026-10-26")) == 1
    # Half of the gap around a square belongs to it.
    rect = QRectF(squares.square(day))
    assert squares.under(QPointF(rect.right() + 1, point.y())) == day
    assert squares.under(QPointF(rect.right() + 2, point.y())) == day_of(
        view, "2026-12-07"
    )
    assert squares.under(QPointF(2, 2)) is None
    # Without animations, it is at once, and nothing waits for frames.
    assert not squares.moving() and not squares.timer.isActive()


def test_squares_shrink_back_when_the_mouse_leaves_or_they_are_hidden(view):
    squares = view.squares
    point = middle(squares, day_of(view, "2026-11-30"))
    hover(squares, point)
    leave(squares)
    assert {squares.scale(day) for day in all_days(squares)} == {1}
    hover(squares, point)
    view.hide()
    assert {squares.scale(day) for day in all_days(squares)} == {1}


def test_squares_spring_to_their_sizes(view, animated):
    squares = view.squares
    day = day_of(view, "2026-11-30")
    hover(squares, middle(squares, day))
    # Not at once, but on the next frames.
    assert squares.scale(day) == 1
    assert squares.moving() and squares.timer.isActive()
    assert squares.timer.interval() == FRAME
    sizes = []
    for _ in range(200):
        squares.advance(FRAME / 1000)
        sizes.append(squares.scale(day))
    assert 1 < sizes[0] < sizes[1] < sizes[2]
    # It goes a little too far, and springs back.
    assert HOVER_SCALE + 0.02 < max(sizes) < HOVER_SCALE + 0.1
    assert sizes[-1] == HOVER_SCALE
    assert not squares.moving() and not squares.timer.isActive()
    # The timer brings them back, and then stops.
    leave(squares)
    assert squares.timer.isActive()
    QTest.qWait(1500)
    assert {squares.scale(day) for day in all_days(squares)} == {1}
    assert not squares.timer.isActive()


def test_hidden_squares_stop_at_once(view, animated):
    squares = view.squares
    day = day_of(view, "2026-11-30")
    hover(squares, middle(squares, day))
    squares.advance(FRAME / 1000)
    view.hide()
    assert squares.scale(day) == 1
    assert not squares.moving() and not squares.timer.isActive()


def test_larger_squares_are_painted_over_smaller_ones(view, dark):
    squares = view.squares
    day = day_of(view, "2026-11-30")
    rect = QRectF(squares.square(day))
    hover(squares, rect.center())
    drawn = squares.drawn(day)
    assert drawn.size().toTuple() == pytest.approx((SQUARE * 1.6, SQUARE * 1.6))
    assert drawn.center() == rect.center()
    image = picture(squares, CARD[dark])
    # In the gap to the next week, whose square grows less, and has less time.
    gap = QPoint(round(rect.right()) + 2, round(rect.center().y()))
    assert squares.drawn(day_of(view, "2026-12-07")).contains(QPointF(gap) + QPointF(0.5, 0.5))
    assert close(image.pixelColor(gap), shade(4, dark))


@pytest.mark.parametrize("text", ["2026-12-07", "2026-12-06"])
def test_squares_at_the_edges_grow_inward(view, text):
    # This week is at the right edge, and Sundays are at the bottom.
    squares = view.squares
    day = day_of(view, text)
    hover(squares, middle(squares, day))
    drawn = squares.drawn(day)
    assert drawn.width() == pytest.approx(SQUARE * HOVER_SCALE)
    assert QRectF(squares.rect()).contains(drawn)


def test_square_with_time_under_the_mouse_has_a_line_around_it(view, monkeypatch):
    squares = view.squares

    def edge(text, line):
        monkeypatch.setattr(heat_view, "OUTLINE", {False: line, True: line})
        day = day_of(view, text)
        hover(squares, middle(squares, day))
        drawn = squares.drawn(day)
        image = picture(squares, CARD[False])
        leave(squares)
        return image.pixelColor(round(drawn.left()) - 1, round(drawn.center().y()))

    assert edge("2026-12-06", 0.75) != edge("2026-12-06", 0)
    # A day without time has none.
    assert edge("2026-12-05", 0.75) == edge("2026-12-05", 0)


def test_squares_look_as_before_once_the_mouse_has_left(view, dark):
    squares = view.squares
    before = picture(squares, CARD[dark])
    hover(squares, middle(squares, day_of(view, "2026-11-30")))
    assert picture(squares, CARD[dark]) != before
    leave(squares)
    assert picture(squares, CARD[dark]) == before


def test_late_frames_do_not_make_the_squares_jump(view, monkeypatch):
    squares = view.squares
    steps = []
    monkeypatch.setattr(squares, "advance", steps.append)
    for waited in (16, 1000):
        monkeypatch.setattr(squares, "_clock", SimpleNamespace(restart=lambda: waited))
        squares.timer.timeout.emit()
    assert steps == [0.016, 0.05]


def test_square_that_grew_covers_what_is_below_it(view, dark):
    # Empty, with a day of the lowest level below it, which grows less and
    # stays inside at the bottom edge.
    squares = view.squares
    day, below = day_of(view, "2026-12-05"), day_of(view, "2026-12-06")
    hover(squares, middle(squares, day))
    drawn = squares.drawn(day)
    point = QPoint(round(drawn.center().x()), round(drawn.bottom()) - 2)
    inside = QPointF(point) + QPointF(0.5, 0.5)
    assert drawn.contains(inside) and squares.drawn(below).contains(inside)
    image = picture(squares, CARD[dark])
    # Not the color of the day below, nor the shadow, which it is above.
    assert close(image.pixelColor(point), shade(0, dark))


def test_mouse_that_rests_is_on_another_square_when_they_change_under_it(view):
    squares = view.squares
    day = day_of(view, "2026-10-26")
    point = middle(squares, day)
    hover(squares, point)
    # Five weeks fewer fit: each square is that much further left.
    view.resize(view.width() - 5 * PITCH, view.height())
    update()
    later = day_of(view, "2026-11-30")
    assert squares.under(point) == later
    assert squares.scale(later) == HOVER_SCALE and squares.scale(day) == 1
    # Five weeks more: the same.
    view.show_weeks(heat(TIMES, TODAY + timedelta(weeks=5)))
    weeks_later = day_of(view, "2027-01-04")
    assert squares.under(point) == weeks_later
    assert squares.scale(weeks_later) == HOVER_SCALE
    assert squares.scale(day_of(view, "2026-11-30")) == 1


class Painted(QObject):
    """Keeps where a widget is asked to paint itself."""

    def __init__(self, widget):
        super().__init__(widget)
        self.rects = []
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.rects.append(event.rect())
        return False


def test_only_where_squares_change_is_painted_again(view):
    squares = view.squares
    update()
    painted = Painted(squares)
    day = day_of(view, "2026-11-23")
    hover(squares, middle(squares, day))
    grown = [d for d in all_days(squares) if squares.scale(d) > 1]
    update()
    (rect,) = painted.rects
    assert rect.width() < squares.width() / 2
    room = SHADOW_ROOM
    for each in grown:
        around = squares.drawn(each).adjusted(-room, -room, room, room)
        assert QRectF(rect).contains(around.intersected(QRectF(squares.rect())))
    # And again where they were, once the mouse left.
    leave(squares)
    update()
    assert painted.rects[1] == rect


def test_each_frame_is_painted(view, animated):
    squares = view.squares
    hover(squares, middle(squares, day_of(view, "2026-11-30")))
    update()
    painted = Painted(squares)
    for frames in (1, 2, 3):
        squares.advance(FRAME / 1000)
        update()
        assert len(painted.rects) == frames


def test_shadow_is_below_a_square_that_is_lifted(app, dark):
    use_dark(dark)
    rect = QRectF(20, 20, 18, 18)

    def shadow(lift):
        image = QImage(60, 60, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("white"))
        painter = QPainter(image)
        heat_view._paint_shadow(painter, rect, lift)
        painter.end()
        return image

    lifted, low, flat = shadow(1), shadow(0.3), shadow(0)
    below, above = QPoint(29, 40), QPoint(29, 18)
    assert flat.pixelColor(below) == QColor("white")
    # More below than above, and the more it is lifted.
    assert lifted.pixelColor(below).lightness() < lifted.pixelColor(above).lightness()
    assert lifted.pixelColor(below).lightness() < low.pixelColor(below).lightness()
    darker = 255 - lifted.pixelColor(below).lightness()
    use_dark(not dark)
    other = 255 - shadow(1).pixelColor(below).lightness()
    use_dark(dark)
    assert (darker > other) is dark


def test_squares_that_grew_are_painted_with_their_sizes(view, monkeypatch):
    squares = view.squares
    calls = []
    paint_square, paint_shadow = heat_view._paint_square, heat_view._paint_shadow

    def square(painter, rect, color, level, radius=heat_view.RADIUS, replace=False):
        calls.append(("square", QRectF(rect), radius))
        paint_square(painter, rect, color, level, radius, replace)

    def shadow(painter, rect, lift):
        calls.append(("shadow", QRectF(rect), lift))
        paint_shadow(painter, rect, lift)

    monkeypatch.setattr(heat_view, "_paint_square", square)
    monkeypatch.setattr(heat_view, "_paint_shadow", shadow)
    day, near = day_of(view, "2026-11-23"), day_of(view, "2026-11-30")
    hover(squares, middle(squares, day))
    picture(squares, CARD[False])
    drawn = squares.drawn(day)
    assert ("shadow", drawn, 1) in calls
    assert ("square", drawn, pytest.approx(heat_view.RADIUS * HOVER_SCALE)) in calls
    lift = (bulge(PITCH) - 1) / (HOVER_SCALE - 1)
    assert ("shadow", squares.drawn(near), pytest.approx(lift)) in calls
    # Those that did not grow have no shadow.
    far = squares.drawn(squares.shown()[0][0])
    assert ("square", far, heat_view.RADIUS) in calls
    assert not [call for call in calls if call[0] == "shadow" and call[1] == far]


def test_squares_that_grew_are_as_sharp_as_the_screen(view, monkeypatch):
    squares = view.squares
    monkeypatch.setattr(squares, "devicePixelRatioF", lambda: 2.0)

    def sharp():
        image = QImage(squares.size() * 2, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(2)
        image.fill(QColor(CARD[False]))
        squares.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return image

    resting = sharp()
    hover(squares, middle(squares, day_of(view, "2026-11-30")))
    grown = sharp()
    # Far from the mouse, nothing changed, also not at the round corners.
    for day in squares.shown()[0]:
        rect = squares.square(day)
        for x in range(2 * rect.left() - 2, 2 * rect.right() + 4):
            for y in range(2 * rect.top() - 2, 2 * rect.bottom() + 4):
                point = QPoint(x, y)
                assert close(grown.pixelColor(point), resting.pixelColor(point)), (x, y)


def test_part_of_the_squares_is_painted_like_all_of_them(view, dark):
    squares = view.squares
    day = day_of(view, "2026-11-23")
    hover(squares, middle(squares, day))
    whole = picture(squares, CARD[dark])
    drawn = squares.drawn(day).toAlignedRect()
    # Around the square under the mouse, and only where its shadow is.
    for part in (drawn.adjusted(-6, -6, 6, 6), QRect(drawn.left(), drawn.bottom() + 1, drawn.width(), 4)):
        image = QImage(squares.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(CARD[dark]))
        flags = QWidget.RenderFlag.DrawChildren
        squares.render(image, part.topLeft(), QRegion(part), flags)
        for x in range(part.left(), part.right() + 1):
            for y in range(part.top(), part.bottom() + 1):
                point = QPoint(x, y)
                assert close(image.pixelColor(point), whole.pixelColor(point)), (x, y)


DETAILS = {
    date(2026, 11, 30): [
        Part("色彩", 70 * MINUTE, (("上色", 50 * MINUTE), ("", 20 * MINUTE))),
        Part("速写", 30 * MINUTE, (("", 30 * MINUTE),)),
        Part(None, 10 * MINUTE, ()),
        Part("", 6 * MINUTE, (("草稿", 6 * MINUTE),)),
        Part("人体", 4 * MINUTE, (("勾线", 4 * MINUTE),)),
    ],
    date(2026, 12, 7): [Part("形准", 90 * MINUTE, (("勾线", 90 * MINUTE),))],
}


@pytest.fixture
def asked():
    return []


@pytest.fixture
def carded(app, asked):
    """A heat map with what days had, in a window that is used."""

    def details(day):
        asked.append(day)
        if day not in DETAILS:
            raise sqlite3.OperationalError("locked")
        return DETAILS[day]

    widget = HeatView(details)
    widget.set_accent(ACCENT)
    # With room above it for the card.
    widget.setGeometry(200, 400, 532, 220)
    widget.show_weeks(heat(TIMES, TODAY))
    widget.show()
    widget.activateWindow()
    update()
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def stay(squares, text):
    """Let the mouse stay on the square of a day until its card shows."""
    hover(squares, middle(squares, day_of_squares(squares, text)))
    if squares.card_timer.isActive():
        squares.card_timer.timeout.emit()
        squares.card_timer.stop()
    update()
    return squares.day_card


def day_of_squares(squares, text):
    (found,) = [day for day in all_days(squares) if str(day.date) == text]
    return found


def test_card_shows_once_the_mouse_stays_on_a_square(carded):
    squares, card = carded.squares, carded.squares.day_card
    hover(squares, middle(squares, day_of(carded, "2026-11-30")))
    assert card.isHidden() and squares.card_timer.isActive()
    assert squares.card_timer.interval() == 250
    QTest.qWait(400)
    assert card.isVisible()
    assert card.title == "2026年11月30日 星期一" and card.total == "2h"
    assert card.rows == [
        Row("色彩", "上色", "1h 10m", 70 / 120),
        Row("速写", "未选进度", "30m", 30 / 120),
        # Time without a category or a step.
        Row("练习", "", "10m", 10 / 120),
    ]
    assert card.rest == "还有 2 项"
    assert card.accessibleName() == "2026年11月30日 星期一 · 2h"


def test_card_of_a_day_without_time_says_so(carded, asked):
    card = stay(carded.squares, "2026-12-05")
    assert card.isVisible() and card.total == "无记录"
    assert card.rows == [] and card.rest == ""
    assert asked == []


def test_card_says_less_where_what_the_day_had_cannot_be_read(carded, asked):
    card = stay(carded.squares, "2026-12-06")
    assert card.isVisible() and card.total == "30m"
    assert card.rows == [] and card.rest == ""
    assert asked == [date(2026, 12, 6)]


def test_what_a_day_had_is_read_once_until_the_weeks_change(carded, asked):
    squares = carded.squares
    for text in ("2026-11-30", "2026-12-07", "2026-11-30"):
        stay(squares, text)
    assert asked == [date(2026, 11, 30), date(2026, 12, 7)]
    # The card says again what the day has now.
    carded.show_weeks(heat(TIMES, TODAY))
    assert asked[2:] == [date(2026, 11, 30)]
    assert squares.day_card.isVisible() and squares.day_card.total == "2h"


def test_card_goes_to_the_next_square_without_waiting(carded):
    squares = carded.squares
    card = stay(squares, "2026-11-30")
    day = day_of(carded, "2026-12-07")
    hover(squares, middle(squares, day))
    assert not squares.card_timer.isActive()
    assert card.isVisible() and card.total == "1h 30m"
    square = squares.drawn(day).translated(QPointF(squares.mapToGlobal(QPoint())))
    assert card.pos() == card.place_for(square)


def test_card_waits_a_little_before_it_goes(carded):
    squares = carded.squares
    card = stay(squares, "2026-11-30")
    leave(squares)
    assert card.isVisible() and squares.grace_timer.isActive()
    assert squares.grace_timer.interval() == 120
    # The mouse comes back on another square meanwhile.
    hover(squares, middle(squares, day_of(carded, "2026-12-07")))
    assert not squares.grace_timer.isActive() and card.total == "1h 30m"
    leave(squares)
    QTest.qWait(300)
    assert card.isHidden()
    # Next to the squares, there is no day either.
    stay(squares, "2026-11-30")
    hover(squares, QPointF(2, 2))
    QTest.qWait(300)
    assert card.isHidden()


def test_card_goes_at_once_when_the_squares_are_hidden(carded):
    squares = carded.squares
    card = stay(squares, "2026-11-30")
    # Like when another page is opened: the window is still used.
    carded.card.hide()
    assert carded.isActiveWindow()
    assert card.isHidden()
    assert not squares.card_timer.isActive() and not squares.grace_timer.isActive()


def test_card_is_only_for_the_window_that_is_used(carded):
    squares = carded.squares
    card = stay(squares, "2026-11-30")
    other = QWidget()
    try:
        other.show()
        other.activateWindow()
        update()
        assert card.isHidden()
        # Nor does it come while another window is used.
        stay(squares, "2026-12-07")
        assert card.isHidden() and not squares.card_timer.isActive()
    finally:
        other.close()
        other.deleteLater()


def test_card_never_takes_what_the_window_has(carded):
    card = stay(carded.squares, "2026-11-30")
    flags = card.windowFlags()
    assert flags & Qt.WindowType.ToolTip == Qt.WindowType.ToolTip
    assert flags & Qt.WindowType.WindowTransparentForInput
    assert card.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert card.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert QApplication.activeWindow() is carded


def test_card_is_above_its_square_in_the_middle(carded):
    squares = carded.squares
    day = day_of(carded, "2026-11-30")
    card = stay(squares, "2026-11-30")
    square = squares.drawn(day).translated(QPointF(squares.mapToGlobal(QPoint())))
    face = card.face().translated(QPointF(card.pos()))
    assert DISTANCE == 12
    assert square.top() - face.bottom() == pytest.approx(12, abs=0.5)
    assert face.center().x() == pytest.approx(square.center().x(), abs=1)


def test_card_is_below_without_room_above_and_stays_on_the_screen(carded):
    card = stay(carded.squares, "2026-11-30")
    area = card.screen().availableGeometry()
    top_left = QRectF(area.left(), area.top() + 5, 17, 17)
    place = card.place_for(top_left)
    face = card.face().translated(QPointF(place))
    assert face.top() - top_left.bottom() == pytest.approx(12, abs=0.5)
    assert face.left() >= area.left()
    right = QRectF(area.right() - 10, area.center().y(), 17, 17)
    face = card.face().translated(QPointF(card.place_for(right)))
    assert face.right() <= area.right() + 1


def test_card_fades_in_and_slides_with_animations(carded, animated):
    squares = carded.squares
    card = stay(squares, "2026-11-30")
    fade, slide = card._fade, card._slide
    assert fade.state() == QAbstractAnimation.State.Running
    assert (fade.startValue(), fade.endValue(), fade.duration()) == (0.0, 1.0, 150)
    end = slide.endValue()
    assert slide.startValue() == end + QPoint(0, 4) and slide.duration() == 150
    QTest.qWait(300)
    assert card.pos() == end and card.windowOpacity() == 1
    # To the next square, it slides without fading again.
    day = day_of(carded, "2026-12-07")
    hover(squares, middle(squares, day))
    assert slide.state() == QAbstractAnimation.State.Running
    assert slide.startValue() == end and slide.duration() == 120
    # Where the square is once it has grown, which it has not yet.
    assert squares.scale(day) < HOVER_SCALE
    grown = squares._placed(squares.square(day), HOVER_SCALE)
    square = grown.translated(QPointF(squares.mapToGlobal(QPoint())))
    assert slide.endValue() == card.place_for(square)
    assert fade.state() == QAbstractAnimation.State.Stopped
    # And it fades out.
    leave(squares)
    QTest.qWait(160)
    assert card.leaving and fade.endValue() == 0.0
    QTest.qWait(300)
    assert card.isHidden() and not card.leaving


def test_card_is_painted_in_the_look(carded, looks, dark):  # noqa: F811
    for style in ("godraw", "windows"):
        looks(style)
        card = stay(carded.squares, "2026-11-30")
        image = picture(card, "#808080")
        face = card.face()
        fill = (OWN_BLOCK if style == "godraw" else FILL)[dark]
        inside = QPoint(round(face.center().x()), round(face.top()) + 4)
        assert close(image.pixelColor(inside), fill), style
        # The share of the first row, in the color of the squares.
        assert card.rows[0].share == pytest.approx(70 / 120)


@pytest.fixture
def spaced(monkeypatch):
    """Let the card write with its letters this much further apart. Its
    texts are then not a whole number of pixels wide, like at other scales."""

    def use(spacing):
        def font(*args):
            made = make_font(*args)
            made.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
            return made

        monkeypatch.setattr(day_card, "make_font", font)

    return use


def card_of(title, total="", rows=(), rest=""):
    card = DayCard()
    card.title, card.total, card.rows, card.rest = title, total, list(rows), rest
    card.color = QColor(ACCENT)
    card.resize(card.size_hint())
    return card


def cut(card, top, height, right):
    """Return where what the card writes from top to top + height, left of
    right, is not what a wider card writes there."""
    narrow = picture(card, "#808080")
    size = card.size()
    card.resize(size.width() + 40, size.height())
    wide = picture(card, "#808080")
    card.resize(size)
    left = round(card.face().left()) + PADDING[0]
    return [
        (x, y)
        for x in range(left, right)
        for y in range(ceil(top), floor(top + height))
        if not close(narrow.pixelColor(x, y), wide.pixelColor(x, y))
    ]


def fonts():
    return (
        QFontMetricsF(day_card.make_font(12)),
        QFontMetricsF(day_card.make_font(15, QFont.Weight.DemiBold)),
    )


def test_card_writes_all_of_the_day_that_makes_it_wide(app, spaced, looks):  # noqa: F811
    # Wider than the least the card is.
    looks("godraw", handwriting=True)
    title = day_text("2026-12-17")
    # A little more than a whole number of pixels.
    for spacing in [n / 40 for n in range(1, 40)]:
        spaced(spacing)
        width = fonts()[0].horizontalAdvance(title)
        if 0.05 < width % 1 < 0.45:
            break
    else:
        pytest.fail("always whole")
    card = card_of(title, STRINGS["records.empty"])
    face = card.face()
    # The day is what makes it this wide.
    assert face.width() > MIN_WIDTH
    top = face.top() + PADDING[1]
    assert cut(card, top, fonts()[0].height(), round(face.right()) - PADDING[0]) == []
    card.deleteLater()


@pytest.mark.parametrize("spacing", [0, 0.15])
def test_card_writes_all_of_a_row_that_makes_it_wide(app, spaced, spacing):
    spaced(spacing)
    row = Row("色彩练习", "上色和明暗", "1h 30m", 0.5)
    card = card_of("12月", "1h 30m", [row])
    face = card.face()
    # The row is what makes it this wide.
    assert MIN_WIDTH < face.width() < MAX_WIDTH
    small, large = fonts()
    top = face.top() + PADDING[1] + small.height() + large.height() + ROWS_GAP
    # Left of its time.
    right = face.right() - PADDING[0] - small.horizontalAdvance(row.time)
    assert cut(card, top, small.height(), floor(right)) == []
    card.deleteLater()


def test_card_says_how_many_more_categories_only_if_there_are(app):
    parts = [Part(f"种类{n}", (9 - n) * MINUTE, (("", (9 - n) * MINUTE),)) for n in range(SHOWN + 1)]
    assert SHOWN == 3
    rows, rest = rows_of(parts[:SHOWN])
    assert len(rows) == SHOWN and rest == ""
    three = card_of("12月", "1h", rows, rest)
    rows, rest = rows_of(parts)
    assert len(rows) == SHOWN and rest == "还有 1 项"
    four = card_of("12月", "1h", rows, rest)
    # Without its line.
    line = ROW_GAP + fonts()[0].height()
    assert four.height() - three.height() == pytest.approx(line, abs=1)
    three.deleteLater()
    four.deleteLater()


@pytest.mark.parametrize("field", ["title", "total", "rest"])
def test_card_shortens_what_is_too_wide_instead_of_cutting_it(app, field):
    metrics = fonts()[field == "total"]
    inside = MAX_WIDTH - 2 * PADDING[0]
    # With spaces, where it could go on below.
    words = " ".join(["w" * 12] * 4)
    assert metrics.horizontalAdvance(words) > inside
    texts = {"title": "12月", "total": "1h", "rest": "还有 2 项"}
    card = card_of(**{**texts, field: words})
    assert card.face().width() == MAX_WIDTH
    written = picture(card, "#808080")
    # On its line, as far as it fits.
    shortened = metrics.elidedText(words, Qt.TextElideMode.ElideRight, inside)
    assert shortened.endswith("…") and " w" in shortened
    setattr(card, field, shortened)
    assert picture(card, "#808080") == written
    card.deleteLater()


def test_squares_appear_one_week_after_another_this_week_first(view, animated):
    squares = view.squares
    last = len(squares.shown()) - 1
    assert (WAVE_MS, WAVE_EACH, WAVE_START) == (900, 0.45, 0.35)
    assert squares.appeared(last) == 1 and not squares.moving()
    squares.appear()
    assert squares.moving() and squares.timer.isActive()
    assert squares.appeared(last) == 0 and squares.appeared(0) == 0
    squares.advance(0.2)
    assert squares.appeared(last) == pytest.approx(0.2 / 0.405)
    assert squares.appeared(last) > squares.appeared(last - 1) > squares.appeared(0)
    assert squares.appeared(0) == 0
    for _ in range(45):
        squares.advance(0.016)
    assert {squares.appeared(column) for column in range(last + 1)} == {1}
    assert not squares.moving() and not squares.timer.isActive()


def test_squares_appear_at_once_without_animations(view):
    squares = view.squares
    squares.appear()
    assert squares.appeared(0) == 1
    assert not squares.moving() and not squares.timer.isActive()


def test_hidden_squares_do_not_appear_one_after_another(view, animated):
    squares = view.squares
    squares.appear()
    squares.advance(0.1)
    view.hide()
    assert squares.appeared(0) == 1 and not squares.timer.isActive()
    squares.appear()
    assert squares.appeared(0) == 1 and not squares.timer.isActive()


def test_squares_of_a_minimized_window_do_not_appear_one_after_another(view, animated):
    # Qt shows the page again as its window is minimized, where they would
    # not be seen.
    squares = view.squares
    view.setWindowState(Qt.WindowState.WindowMinimized)
    update()
    assert view.isMinimized() and squares.isVisible()
    squares.appear()
    assert squares.appeared(0) == 1 and not squares.moving()
    assert not squares.timer.isActive()


def test_squares_are_not_seen_before_they_appear(view, animated, dark):
    squares = view.squares
    before = picture(squares, CARD[dark])
    view.appear()
    image = picture(squares, CARD[dark])
    for text in ("2026-12-07", "2026-11-30"):
        center = squares.square(day_of(view, text)).center()
        assert image.pixelColor(center) == QColor(CARD[dark])
    # This week first, and see through at first.
    squares.advance(0.1)
    image = picture(squares, CARD[dark])
    rect = squares.square(day_of(view, "2026-12-07"))
    color = image.pixelColor(rect.center())
    assert color != QColor(CARD[dark]) and not close(color, shade(3, dark))
    # And smaller than it is then.
    edge = QPoint(rect.left(), rect.center().y())
    assert image.pixelColor(edge) == QColor(CARD[dark])
    # The oldest week shown comes last.
    oldest = squares.square(squares.shown()[0][0]).center()
    assert image.pixelColor(oldest) == QColor(CARD[dark])
    for _ in range(60):
        squares.advance(0.016)
    assert picture(squares, CARD[dark]) == before


def test_squares_appear_as_the_user_tried_out(view, animated, monkeypatch):
    squares = view.squares
    calls = []
    paint_square = heat_view._paint_square

    def square(painter, rect, color, level, radius=heat_view.RADIUS, replace=False):
        calls.append((QRectF(rect), painter.opacity()))
        paint_square(painter, rect, color, level, radius, replace)

    monkeypatch.setattr(heat_view, "_paint_square", square)
    view.appear()
    # This week, half way through its time.
    last = len(squares.shown()) - 1
    squares._wave = WAVE_EACH * WAVE_MS / 1000 / 2
    assert squares.appeared(last) == pytest.approx(0.5)
    picture(squares, CARD[False])
    center = QRectF(squares.square(squares.shown()[last][0])).center()
    ((rect, opacity),) = [
        (rect, opacity)
        for rect, opacity in calls
        if (rect.center() - center).manhattanLength() < 0.01
    ]
    # Fast at first and slower at the end, from 0.35 of its size, and seen
    # through less than that.
    assert rect.width() == pytest.approx(SQUARE * (0.35 + 0.65 * (1 - 0.5**3)))
    assert rect.width() == pytest.approx(SQUARE * 0.919, abs=0.01)
    assert opacity == pytest.approx(0.8)


def test_squares_are_painted_whole_while_they_appear(view, animated):
    squares = view.squares
    update()
    painted = Painted(squares)
    view.appear()
    update()
    for _ in range(3):
        squares.advance(FRAME / 1000)
        update()
    assert len(painted.rects) == 4
    assert all(rect == squares.rect() for rect in painted.rects)


@pytest.mark.parametrize("ratio", [1.25, 1.5, 1.75, 2.5])
@pytest.mark.parametrize("offset", [(17, 33), (5, 1), (16, 47)])
def test_layer_starts_on_a_whole_pixel_of_the_screen(ratio, offset):
    offset = QPointF(*offset)
    for area in (QRect(0, 0, 500, 113), QRect(343, 26, 135, 87), QRect(7, 9, 1, 1)):
        origin, size = layer_place(offset, area, ratio)
        start = (offset + origin) * ratio
        assert start.x() == pytest.approx(round(start.x()))
        assert start.y() == pytest.approx(round(start.y()))
        # It covers the area, and less than a pixel more on each side.
        corner = (offset + QPointF(area.topLeft())) * ratio
        wanted = QRectF(corner, QSizeF(area.size()) * ratio)
        covered = QRectF(start, QSizeF(size))
        assert covered.contains(wanted.adjusted(1e-6, 1e-6, -1e-6, -1e-6))
        assert wanted.left() - covered.left() < 1 and wanted.top() - covered.top() < 1
        assert covered.right() - wanted.right() < 1
        assert covered.bottom() - wanted.bottom() < 1


@pytest.mark.parametrize("ratio", [1, 2])
def test_layer_is_where_its_area_is_at_whole_scales(ratio):
    for offset in (QPointF(16, 46), QPointF(0, 0)):
        area = QRect(343, 26, 135, 87)
        origin, size = layer_place(offset, area, ratio)
        assert origin == QPointF(area.topLeft())
        assert size == area.size() * ratio


def test_layer_is_placed_for_where_the_squares_are_in_their_window(view, monkeypatch):
    squares = view.squares
    places = []

    def place(offset, area, ratio):
        places.append((offset, area, ratio))
        return layer_place(offset, area, ratio)

    monkeypatch.setattr(heat_view, "layer_place", place)
    hover(squares, middle(squares, day_of(view, "2026-11-30")))
    squares.repaint()
    ((offset, area, ratio),) = places
    assert offset == QPointF(squares.mapTo(view, QPoint())) != QPointF(0, 0)
    assert ratio == squares.devicePixelRatioF()


def test_layer_is_painted_where_it_is_placed(view, monkeypatch, dark):
    squares = view.squares
    hover(squares, middle(squares, day_of(view, "2026-11-30")))
    before = picture(squares, CARD[dark])

    def place(offset, area, ratio):
        # Further up and left, and larger, which changes nothing.
        origin, size = layer_place(offset, area, ratio)
        more = QPointF(5, 4)
        grown = QSize(size.width() + 5 * ratio, size.height() + 4 * ratio)
        return origin - more, grown

    monkeypatch.setattr(heat_view, "layer_place", place)
    after = picture(squares, CARD[dark])
    for x in range(0, squares.width(), 3):
        for y in range(0, squares.height(), 3):
            point = QPoint(x, y)
            assert close(after.pixelColor(point), before.pixelColor(point)), (x, y)


@pytest.mark.parametrize("corner", [(20, 20), (20.4, 19.7), (21.5, 20.5)])
def test_room_around_a_square_that_grew_has_all_of_its_shadow(app, dark, corner):
    use_dark(dark)
    rect = QRectF(QPointF(*corner), QSizeF(SQUARE * HOVER_SCALE, SQUARE * HOVER_SCALE))
    image = QImage(60, 60, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    heat_view._paint_shadow(painter, rect, 1)
    # And the line around it.
    painter.setPen(QPen(QColor("black"), 1))
    edge = rect.adjusted(-0.5, -0.5, 0.5, 0.5)
    painter.drawRoundedRect(edge, 3.7, 3.7)
    painter.end()
    room = SHADOW_ROOM
    inside = rect.adjusted(-room, -room, room, room).toAlignedRect()
    painted = [
        (x, y)
        for x in range(60)
        for y in range(60)
        if image.pixelColor(x, y).alpha() > 0
    ]
    assert painted and all(inside.contains(x, y) for x, y in painted)
