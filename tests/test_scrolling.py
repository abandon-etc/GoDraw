"""The areas that scroll, and their scroll bars: how they look, and how they
answer the mouse and the wheel."""

import pytest
from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QCursor,
    QImage,
    QMouseEvent,
    QPainter,
    QRegion,
    QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QVBoxLayout, QWidget

from godraw.scrolling import (
    ARROW_ENDS,
    ARROW_HALF,
    ARROW_ROOM,
    ARROW_STEP,
    BAR_WIDTH,
    GROW_DELAY_MS,
    GROW_MS,
    MIN_HANDLE,
    OWN_TRACK,
    SCROLL_MS,
    STRONG_FILL,
    TRACK,
    WHEEL_MS,
    WHEEL_STEP,
    ScrollArea,
    ScrollBar,
    arrow,
)
from godraw.theme import use_dark, use_style

LEFT = Qt.MouseButton.LeftButton
# The area is 200 high, and what is in it 1226, so it scrolls 1026, a page
# of 200 at a time. Its bar is 198 high.
HIGH = 1226


def wait_for(condition, ms=2000):
    """Wait until the condition holds, for at most this long, and return
    if it does."""
    for _ in range(ms // 10):
        if condition():
            return True
        QTest.qWait(10)
    return condition()


def settle():
    for _ in range(3):
        QApplication.processEvents()


class Behind(QWidget):
    """What is behind an area: notes which events reach it."""

    def __init__(self):
        super().__init__()
        self.got = []

    def mousePressEvent(self, event):
        self.got.append(event.type())

    def mouseReleaseEvent(self, event):
        self.got.append(event.type())

    def contextMenuEvent(self, event):
        self.got.append(event.type())

    def wheelEvent(self, event):
        self.got.append(event.type())


@pytest.fixture
def make_area(app):
    shown = []

    def make(high=HIGH, size=QSize(300, 200)):
        behind = Behind()
        area = ScrollArea(behind)
        content = QWidget()
        content.setMinimumHeight(high)
        area.setWidget(content)
        area.setGeometry(0, 0, size.width(), size.height())
        behind.resize(size)
        behind.show()
        settle()
        shown.append(behind)
        return area

    yield make
    for behind in shown:
        behind.close()
        behind.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    use_style("windows")
    use_dark(False)


@pytest.fixture
def area(make_area):
    return make_area()


@pytest.fixture
def pointer(app):
    """Put the pointer back where it was when the test ends."""
    where = QCursor.pos()
    yield
    QCursor.setPos(where)


def render(widget, image):
    """Draw only what the widget and those in it draw themselves."""
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)


def scrolled(area):
    return area.verticalScrollBar()


def mouse(widget, kind, y, button=LEFT, x=6):
    point = QPointF(x, y)
    buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
    if kind == QEvent.Type.MouseMove:
        button = Qt.MouseButton.NoButton
    event = QMouseEvent(
        kind,
        point,
        QPointF(widget.mapToGlobal(point.toPoint())),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    return event


def press(widget, y, button=LEFT):
    return mouse(widget, QEvent.Type.MouseButtonPress, y, button)


def wheel_event(widget, y, x=0):
    point = QPointF(50, 50)
    return QWheelEvent(
        point,
        QPointF(widget.mapToGlobal(point.toPoint())),
        QPoint(),
        QPoint(x, y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def wheel(widget, y, x=0):
    """Send a wheel event to this widget, and return if it took it."""
    event = wheel_event(widget, y, x)
    QApplication.sendEvent(widget, event)
    return event.isAccepted()


def finish(bar):
    """Let the bar scroll where it is going, at once."""
    bar.scrolling.setCurrentTime(bar.scrolling.duration())


def going(bar):
    """Return where the bar scrolls to, how long that takes, and how."""
    animation = bar.scrolling
    assert animation.state() == QAbstractAnimation.State.Running
    return animation.endValue(), animation.duration(), animation.easingCurve().type()


def is_still(bar):
    return bar.scrolling.state() != QAbstractAnimation.State.Running


# Where it is, and when it shows.


def test_area_has_its_own_scroll_bar_and_none_of_qt(area):
    assert isinstance(area.bar, ScrollBar)
    assert area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert area.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert not area.verticalScrollBar().isVisible()
    assert area.frameShape() == QFrame.Shape.NoFrame
    assert scrolled(area).maximum() == HIGH - 200
    assert scrolled(area).pageStep() == 200


def test_scroll_bar_is_over_the_right_side(area):
    assert area.bar.isVisible()
    assert area.bar.geometry().getRect() == (300 - BAR_WIDTH - 1, 1, BAR_WIDTH, 198)
    area.resize(250, 150)
    settle()
    assert area.bar.geometry().getRect() == (250 - BAR_WIDTH - 1, 1, BAR_WIDTH, 148)
    # Also when only its width changes, which changes nothing to scroll.
    area.resize(280, 150)
    settle()
    assert area.bar.geometry().getRect() == (280 - BAR_WIDTH - 1, 1, BAR_WIDTH, 148)
    # Above what is in the area.
    assert area.childAt(QPoint(280 - 7, 100)) is area.bar


def test_scroll_bar_shows_only_with_something_to_scroll(make_area):
    area = make_area(high=150)
    assert not area.bar.isVisible()
    area.widget().setMinimumHeight(400)
    settle()
    assert area.bar.isVisible()
    area.resize(300, 500)
    settle()
    assert not area.bar.isVisible()


def test_nothing_is_drawn_behind_what_is_in_the_area(area):
    image = QImage(area.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    render(area, image)
    assert not area.widget().autoFillBackground()
    assert not area.viewport().autoFillBackground()
    assert image.pixelColor(50, 50).alpha() == 0
    assert image.pixelColor(150, 190).alpha() == 0


def test_what_is_in_it_is_as_wide_as_the_area(area):
    assert area.widgetResizable()
    assert area.widget().width() == area.viewport().width()


def test_picture_of_a_part_of_what_is_in_it_has_no_background(make_area):
    area = make_area()
    part = QWidget(area.widget())
    part.setGeometry(10, 10, 50, 50)
    image = part.grab().toImage()
    assert image.pixelColor(25, 25).alpha() == 0


def test_what_is_added_counts_at_once(app):
    """Without the events, which would also give it its size."""
    area = ScrollArea()
    content = QWidget()
    outer = QVBoxLayout(content)
    column = QWidget()
    outer.addWidget(column)
    inner = QVBoxLayout(column)
    area.setWidget(content)
    for _ in range(5):
        part = QWidget()
        part.setMinimumSize(300, 40)
        inner.addWidget(part)
    assert content.minimumSizeHint().width() >= 300
    assert content.minimumSizeHint().height() >= 5 * 40
    area.deleteLater()


def test_scroll_bar_never_has_the_focus(area):
    assert area.bar.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_areas_of_the_app_are_these(window):
    from godraw import controls, record_editor, views

    assert controls.ScrollArea is ScrollArea
    assert record_editor.ScrollArea is ScrollArea
    assert views.ScrollArea is ScrollArea
    assert isinstance(window.panel.scroll, ScrollArea)
    for kind in ScrollArea.__mro__ + ScrollBar.__mro__:
        assert not kind.__module__.startswith("qfluentwidgets"), kind


def test_colors_are_those_of_winui_and_as_they_always_were():
    # ControlStrongFillColorDefault, and FallbackColor of
    # AcrylicInAppFillColorDefault.
    assert [color.name(QColor.NameFormat.HexArgb) for color in STRONG_FILL + TRACK] == [
        "#72000000",
        "#8bffffff",
        "#fff9f9f9",
        "#ff2c2c2c",
    ]
    # Measured in the pictures of the app.
    assert [color.getRgb() for color in OWN_TRACK] == [(252, 252, 252, 217), (43, 43, 43, 255)]


def test_times_and_steps_are_as_they_always_were():
    """As measured in the app before it had these areas of its own."""
    assert (GROW_DELAY_MS, GROW_MS) == (200, 150)
    assert (ARROW_STEP, SCROLL_MS) == (50, 500)
    assert (WHEEL_STEP, WHEEL_MS) == (96, 430)


class Paints(QObject):
    """Counts how often a widget is drawn."""

    def __init__(self, widget):
        super().__init__()
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def test_bar_is_drawn_again_when_it_changes(area):
    bar = area.bar
    paints = Paints(bar)
    for change in (
        lambda: scrolled(area).setValue(300),
        lambda: area.widget().setMinimumHeight(2000),
        # Without anything else that would draw it again.
        lambda: scrolled(area).setRange(0, 3000),
        lambda: setattr(bar, "grown", 0.5),
    ):
        settle()
        count = paints.count
        change()
        settle()
        assert paints.count > count


# The handle.


def test_handle_is_a_thin_line_at_the_top_and_bottom_of_its_track(area):
    bar = area.bar
    handle = bar.handle_rect()
    assert (handle.left(), handle.width()) == (6, 3)
    assert (handle.top(), handle.height()) == (ARROW_ROOM, MIN_HANDLE)
    scrolled(area).setValue(scrolled(area).maximum())
    handle = bar.handle_rect()
    assert handle.bottom() == bar.height() - ARROW_ROOM
    # Where it is, as it always was.
    for value in (500, 510):
        scrolled(area).setValue(value)
        assert bar.handle_rect().top() == 14 + int(value / 1026 * (198 - 28 - 30))


@pytest.mark.parametrize("high, long", [(300, 113), (900, 37)])
def test_handle_is_as_long_as_the_part_that_is_seen(make_area, high, long):
    area = make_area(high=high)
    # The track is 170, of which 200 are seen: of 300, 113.3; of 900, 37.8,
    # which is cut to 37, as it always was.
    assert area.bar.handle_rect().height() == long


def test_handle_has_round_ends(area, dark):
    use_style("windows")
    bar = area.bar
    for grown, left, right in ((0.0, 6, 8), (1.0, 3, 8)):
        bar.grown = grown
        image = drawn(bar)
        top = int(bar.handle_rect().top())
        # How much of the handle, against what is around it, from 0 to 1.
        around = image.pixelColor(1, 100)
        full = image.pixelColor(left + 1, top + 10)

        def handle(x, y):
            found = image.pixelColor(x, y)
            if not grown:
                return found.alpha() / full.alpha()
            return (found.red() - around.red()) / (full.red() - around.red())

        assert grown or full.alpha() >= STRONG_FILL[dark].alpha() - 2
        for x, y in ((left, top), (right, top), (left, top + MIN_HANDLE - 1)):
            assert handle(x, y) < 0.8, (grown, x, y)
        assert handle(left + 1, top + 1) > 0.9


def test_handle_is_wider_on_the_track(area):
    bar = area.bar
    bar.grown = 1.0
    handle = bar.handle_rect()
    assert (handle.left(), handle.width()) == (3, 6)
    bar.grown = 0.5
    assert bar.handle_rect().width() == 4.5


# How it looks.


@pytest.fixture(params=["windows", "godraw"])
def look(request):
    use_style(request.param)
    yield request.param
    use_style("windows")


def drawn(bar):
    image = QImage(bar.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    render(bar, image)
    return image


def over(*colors):
    """Return the color of these, painted one over the other."""
    image = QImage(1, 1, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    for color in colors:
        painter.fillRect(0, 0, 1, 1, color)
    painter.end()
    return image.pixelColor(0, 0)


def same(found, expected, off=2):
    pairs = zip(found.getRgb(), expected.getRgb())
    assert all(abs(a - b) <= off for a, b in pairs), (found.name(QColor.NameFormat.HexArgb), expected.name(QColor.NameFormat.HexArgb))


def test_thin_bar_is_only_its_handle(area, dark, look):
    image = drawn(area.bar)
    same(image.pixelColor(7, 20), STRONG_FILL[dark])
    assert image.pixelColor(1, 100).alpha() == 0
    assert image.pixelColor(7, 100).alpha() == 0
    # No arrows.
    assert image.pixelColor(6, 8).alpha() == 0


def test_track_has_arrows_at_its_ends(area, dark, look):
    area.bar.grown = 1.0
    image = drawn(area.bar)
    track = (OWN_TRACK if look == "godraw" else TRACK)[dark]
    strong = over(track, STRONG_FILL[dark])
    same(image.pixelColor(1, 100), track)
    same(image.pixelColor(4, 20), strong)
    # Its corners are round.
    assert image.pixelColor(0, 0).alpha() < track.alpha() // 2
    assert image.pixelColor(11, 197).alpha() < track.alpha() // 2
    # The arrows.
    for x, y in ((5, 8), (6, 8), (6, 189)):
        same(image.pixelColor(x, y), strong)
    for x, y in ((6, 3), (6, 12), (6, 186), (6, 194), (1, 8), (10, 189)):
        same(image.pixelColor(x, y), track)


def test_track_fades_in(area, dark):
    use_style("windows")
    area.bar.grown = 0.5
    image = drawn(area.bar)
    color = image.pixelColor(1, 100)
    assert abs(color.alpha() - TRACK[dark].alpha() / 2) <= 2
    # Not the handle.
    faded = QColor(TRACK[dark])
    faded.setAlphaF(0.5)
    same(image.pixelColor(7, 20), over(faded, STRONG_FILL[dark]))


def test_arrows_are_triangles_with_round_corners():
    tip, base = ARROW_ENDS[0]
    shape = arrow(tip, base)
    middle = BAR_WIDTH / 2
    assert shape.contains(QPointF(middle, tip - 0.7))
    assert not shape.contains(QPointF(middle, tip - 0.8))
    assert shape.contains(QPointF(middle, base + 0.7))
    assert not shape.contains(QPointF(middle, base + 0.8))
    # Round, and not pointed, below the corners of the base.
    corner = QPointF(middle - ARROW_HALF, base)
    assert shape.contains(corner + QPointF(0, 0.7))
    assert not shape.contains(corner + QPointF(-0.6, 0.6))
    assert shape.contains(QPointF(middle + ARROW_HALF + 0.7, base))
    assert not shape.contains(QPointF(middle + ARROW_HALF + 0.8, base))


# How much of each pixel the arrows cover, as measured in the pictures of
# the app before it had these areas of its own: at the top, from the row 5
# down, and at the bottom, from the row 5 from the bottom up; from the
# column 2 to the right. The arrow at the bottom is a little lower.
ARROW_COVERS = (
    (
        (0, 0, 0, 0.42, 0.38, 0, 0, 0),
        (0, 0, 0.42, 1, 1, 0.41, 0, 0),
        (0, 0.29, 0.99, 1, 1, 0.99, 0.28, 0),
        (0.19, 0.96, 1, 1, 1, 1, 0.95, 0.18),
        (0.86, 1, 1, 1, 1, 1, 1, 0.86),
        (0.40, 0.52, 0.52, 0.52, 0.52, 0.52, 0.52, 0.40),
    ),
    (
        (0, 0, 0, 0.48, 0.48, 0, 0, 0),
        (0, 0, 0.47, 1, 1, 0.47, 0, 0),
        (0, 0.33, 1, 1, 1, 1, 0.33, 0),
        (0.22, 0.97, 1, 1, 1, 1, 0.96, 0.22),
        (0.88, 1, 1, 1, 1, 1, 1, 0.88),
        (0.33, 0.44, 0.44, 0.44, 0.44, 0.44, 0.44, 0.33),
    ),
)


def test_arrows_look_as_they_always_did(area):
    use_style("windows")
    area.bar.grown = 1.0
    image = drawn(area.bar)
    track = TRACK[False].red()
    full = over(TRACK[False], STRONG_FILL[False]).red()
    high = area.bar.height()
    for low, rows in enumerate(ARROW_COVERS):
        for number, row in enumerate(rows):
            y = high - 1 - (5 + number) if low else 5 + number
            for x, covered in enumerate(row, 2):
                found = (track - image.pixelColor(x, y).red()) / (track - full)
                assert abs(found - covered) <= 0.07, (low, x, y, found, covered)
            # Nothing beside it.
            for x in (0, 1, 10, 11):
                assert image.pixelColor(x, y).red() == track


def test_arrow_at_the_bottom_is_upside_down(area):
    area.bar.grown = 1.0
    image = drawn(area.bar)
    high = area.bar.height()
    low_tip, low_base = ARROW_ENDS[1]
    # Wide near its base, which is above its tip.
    row = int(high - low_base)
    wide = sum(image.pixelColor(x, row).alpha() for x in range(BAR_WIDTH))
    narrow = sum(image.pixelColor(x, int(high - low_tip)).alpha() for x in range(BAR_WIDTH))
    assert wide > narrow


# Growing into a track.


def test_bar_grows_a_moment_after_the_pointer_comes(area, pointer):
    bar = area.bar
    window = area.window().windowHandle()
    QTest.mouseMove(window, QPoint(100, 100))
    settle()
    QTest.mouseMove(window, QPoint(293, 100))
    settle()
    assert bar.underMouse()
    assert bar.delay.isActive() and bar.delay.interval() == GROW_DELAY_MS
    assert bar.growing.state() != QAbstractAnimation.State.Running
    assert bar.grown == 0
    assert wait_for(lambda: bar.growing.endValue() == 1.0, 2000)
    assert bar.growing.duration() == GROW_MS
    assert wait_for(lambda: bar.grown == 1.0, 2000)
    # And shrinks a moment after it leaves.
    QTest.mouseMove(window, QPoint(100, 100))
    settle()
    assert bar.delay.isActive()
    assert bar.grown == 1.0
    assert wait_for(lambda: bar.growing.endValue() == 0.0, 2000)
    assert bar.growing.startValue() == 1.0
    assert wait_for(lambda: bar.grown == 0.0, 2000)


def test_bar_goes_on_from_how_far_it_has_grown(area, pointer):
    bar = area.bar
    window = area.window().windowHandle()
    QTest.mouseMove(window, QPoint(100, 100))
    settle()
    # As if it were half grown when the pointer comes back.
    bar.grown = 0.5
    QTest.mouseMove(window, QPoint(293, 100))
    assert wait_for(lambda: bar.growing.endValue() == 1.0, 2000)
    assert bar.growing.startValue() == 0.5
    bar.growing.stop()
    # And half shrunk when it leaves again.
    bar.grown = 0.5
    QTest.mouseMove(window, QPoint(100, 100))
    assert wait_for(lambda: bar.growing.endValue() == 0.0, 2000)
    assert bar.growing.startValue() == 0.5


def test_bar_does_not_grow_if_the_pointer_only_passes(area, pointer):
    bar = area.bar
    window = area.window().windowHandle()
    QTest.mouseMove(window, QPoint(100, 100))
    settle()
    QTest.mouseMove(window, QPoint(293, 100))
    settle()
    QTest.mouseMove(window, QPoint(100, 100))
    settle()
    QTest.qWait(GROW_DELAY_MS + GROW_MS + 100)
    assert bar.grown == 0.0


def test_bar_stays_a_track_while_its_handle_is_held(area, pointer):
    bar = area.bar
    window = area.window().windowHandle()
    QTest.mouseMove(window, QPoint(100, 100))
    settle()
    QTest.mouseMove(window, QPoint(293, 20))
    assert wait_for(lambda: bar.grown == 1.0, 2000)
    QTest.mousePress(window, LEFT, Qt.KeyboardModifier.NoModifier, QPoint(293, 20))
    QTest.mouseMove(window, QPoint(100, 40))
    QTest.qWait(GROW_DELAY_MS + GROW_MS + 100)
    assert bar.grown == 1.0
    QTest.mouseRelease(window, LEFT, Qt.KeyboardModifier.NoModifier, QPoint(100, 40))
    assert wait_for(lambda: bar.grown == 0.0, 2000)


# The mouse.


def test_arrows_scroll_a_little_smoothly(area):
    bar = area.bar
    scrolled(area).setValue(500)
    press(bar, bar.height() - ARROW_ROOM)
    assert going(bar) == (500 + ARROW_STEP, SCROLL_MS, QEasingCurve.Type.OutCubic)
    assert scrolled(area).value() == 500
    bar.scrolling.setCurrentTime(SCROLL_MS // 4)
    step = QEasingCurve(QEasingCurve.Type.OutCubic).valueForProgress(0.25)
    assert scrolled(area).value() == round(500 + ARROW_STEP * step)
    finish(bar)
    assert scrolled(area).value() == 550
    for y in (ARROW_ROOM - 1, 0):
        value = scrolled(area).value()
        press(bar, y)
        assert going(bar) == (value - ARROW_STEP, SCROLL_MS, QEasingCurve.Type.OutCubic)
        finish(bar)
        assert scrolled(area).value() == value - ARROW_STEP


def test_arrows_go_no_further_than_the_ends(area):
    bar = area.bar
    scrolled(area).setValue(20)
    press(bar, 2)
    assert going(bar)[0] == 0
    scrolled(area).setValue(1000)
    press(bar, bar.height() - 2)
    assert going(bar)[0] == 1026


@pytest.mark.parametrize(
    "start, y, end",
    [
        # As it always did: the handle goes until its near end is where the
        # track was pressed.
        (0, 99, 403),
        (0, 149, 769),
        (0, 59, 109),
        (500, 29, 109),
        (500, 59, 329),
        (500, 14, 0),
        (0, 183, 1018),
    ],
)
def test_track_scrolls_until_the_handle_is_where_it_was_pressed(area, start, y, end):
    bar = area.bar
    scrolled(area).setValue(start)
    press(bar, y)
    assert going(bar) == (end, SCROLL_MS, QEasingCurve.Type.OutCubic)


def test_track_does_nothing_if_the_handle_fills_it(make_area):
    area = make_area(high=230, size=QSize(300, 60))
    bar = area.bar
    assert bar.isVisible()
    assert bar.height() - 2 * ARROW_ROOM <= bar.handle_rect().height()
    press(bar, ARROW_ROOM + 1)
    mouse(bar, QEvent.Type.MouseMove, ARROW_ROOM + 20)
    assert is_still(bar)
    assert scrolled(area).value() == 0


@pytest.mark.parametrize(
    "start, y, moves",
    [
        (0, 29, [(40, 293), (80, 586), (300, 1026)]),
        (500, 97, [(-20, 354), (-60, 61), (-200, 0)]),
        (0, 15, [(1, 7), (2, 14), (3, 21)]),
        # Its top row is the handle too.
        (0, 14, [(2, 14)]),
        (500, 82, [(2, 514)]),
    ],
)
def test_handle_follows_the_pointer(area, start, y, moves):
    bar = area.bar
    scrolled(area).setValue(start)
    press(bar, y)
    assert is_still(bar)
    for move, value in moves:
        mouse(bar, QEvent.Type.MouseMove, y + move)
        assert scrolled(area).value() == value
    mouse(bar, QEvent.Type.MouseButtonRelease, y + moves[-1][0])
    # Then no longer.
    mouse(bar, QEvent.Type.MouseMove, y)
    assert scrolled(area).value() == moves[-1][1]


def test_holding_the_handle_stops_scrolling(area):
    bar = area.bar
    assert wheel(area.viewport(), -120)
    bar.scrolling.setCurrentTime(WHEEL_MS // 2)
    value = scrolled(area).value()
    press(bar, bar.handle_rect().top() + 1)
    assert is_still(bar)
    QTest.qWait(WHEEL_MS)
    assert scrolled(area).value() == value


def test_pointer_moving_over_the_bar_does_not_scroll(area):
    bar = area.bar
    mouse(bar, QEvent.Type.MouseMove, 100)
    assert scrolled(area).value() == 0


@pytest.mark.parametrize("button", [Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton])
def test_other_buttons_do_nothing(area, button):
    bar = area.bar
    behind = area.parentWidget()
    for y in (5, 100, 190):
        press(bar, y, button)
        mouse(bar, QEvent.Type.MouseButtonRelease, y, button)
        assert is_still(bar)
        assert scrolled(area).value() == 0
    # And do not reach what is behind.
    assert behind.got == []


def test_presses_do_not_reach_what_is_behind(area):
    bar = area.bar
    behind = area.parentWidget()
    for y in (5, 20, 100, 190):
        press(bar, y)
        mouse(bar, QEvent.Type.MouseButtonRelease, y)
    assert behind.got == []


def test_scroll_bar_has_no_menu(area):
    bar = area.bar
    point = QPoint(6, 100)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, bar.mapToGlobal(point))
    QApplication.sendEvent(bar, event)
    assert event.isAccepted()
    assert area.parentWidget().got == []


# The wheel.


def test_wheel_scrolls_smoothly(area):
    bar = area.bar
    assert wheel(area.viewport(), -120)
    assert going(bar) == (WHEEL_STEP, WHEEL_MS, QEasingCurve.Type.InOutQuad)
    assert scrolled(area).value() == 0
    bar.scrolling.setCurrentTime(WHEEL_MS // 2)
    assert scrolled(area).value() == WHEEL_STEP // 2
    finish(bar)
    assert scrolled(area).value() == WHEEL_STEP
    assert wheel(area.viewport(), 120)
    assert going(bar)[0] == 0


def test_wheel_scrolls_as_far_as_its_steps(area):
    assert wheel(area.viewport(), -360)
    assert going(area.bar)[0] == 3 * WHEEL_STEP


def test_wheel_goes_on_from_where_it_was_going(area):
    bar = area.bar
    wheel(area.viewport(), -120)
    bar.scrolling.setCurrentTime(100)
    now = scrolled(area).value()
    wheel(area.viewport(), -120)
    assert going(bar)[0] == 2 * WHEEL_STEP
    assert bar.scrolling.startValue() == now
    assert bar.scrolling.currentTime() < 50


def test_small_steps_of_a_touchpad_scroll_at_once(area):
    for delta, value in ((-40, 20), (-60, 50), (40, 30), (-180, 120)):
        assert wheel(area.viewport(), delta)
        assert is_still(area.bar)
        assert scrolled(area).value() == value


def test_wheel_does_nothing_at_an_end(area):
    assert not wheel(area.viewport(), 120)
    assert is_still(area.bar)
    scrolled(area).setValue(1026)
    assert not wheel(area.viewport(), -120)
    assert is_still(area.bar)
    assert wheel(area.viewport(), 120)


def test_wheel_does_not_scroll_sideways(area):
    scrolled(area).setValue(500)
    assert not wheel(area.viewport(), 0, -120)
    assert not wheel(area.viewport(), 40, -120)
    assert not wheel(area.viewport(), 120, -240)
    assert is_still(area.bar)
    assert scrolled(area).value() == 500


def test_wheel_scrolls_over_the_scroll_bar(area):
    assert wheel(area.bar, -120)
    assert going(area.bar)[0] == WHEEL_STEP
    assert area.parentWidget().got == []


def deliver(window, point, y):
    """Send a wheel event like Qt sends one from the system: to the widget
    at this point of the window, then to the ones it is on, until one takes
    it. Qt only does that for events from the system."""
    widget = window.childAt(point) or window
    at = QPointF(widget.mapFrom(window, point))
    while widget:
        event = wheel_event(widget, y)
        event = QWheelEvent(
            at,
            event.globalPosition(),
            QPoint(),
            QPoint(0, y),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        event.setAccepted(True)
        if QApplication.sendEvent(widget, event) and event.isAccepted():
            return widget
        if widget.isWindow():
            return None
        at += QPointF(widget.pos())
        widget = widget.parentWidget()


def test_area_behind_scrolls_when_this_one_is_at_an_end(make_area):
    outer = make_area()
    inner = ScrollArea()
    content = QWidget()
    content.setMinimumHeight(500)
    inner.setWidget(content)
    inner.setFixedHeight(100)
    column = QVBoxLayout(outer.widget())
    column.addWidget(inner)
    column.addStretch()
    settle()
    window = outer.window()
    point = inner.mapTo(window, QPoint(50, 50))
    deliver(window, point, -120)
    assert going(inner.bar)[0] == WHEEL_STEP
    assert is_still(outer.bar)
    scrolled(inner).setValue(scrolled(inner).maximum())
    deliver(window, point, -120)
    assert going(outer.bar)[0] == WHEEL_STEP
    finish(outer.bar)
    assert scrolled(outer).value() == WHEEL_STEP
    # Not while it still scrolls to its end.
    scrolled(outer).setValue(0)
    scrolled(inner).setValue(scrolled(inner).maximum() - 30)
    deliver(window, point, -120)
    inner.bar.scrolling.setCurrentTime(50)
    assert scrolled(inner).value() < scrolled(inner).maximum()
    deliver(window, point, -120)
    assert is_still(outer.bar)
    assert scrolled(outer).value() == 0
