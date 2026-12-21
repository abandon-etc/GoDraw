"""The slider: in the look of Windows like a Slider of WinUI, and in both
looks as large, and answering the pointer and the keys, as it always has."""

import time

import pytest
from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    Qt,
)
from PySide6.QtGui import QColor, QCursor, QEnterEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from godraw.controls import LookSlider
from godraw.theme import block, use_dark
from test_own_buttons import looks, on_block  # noqa: F401
from test_own_look import near, over, seen

# The theme resources of WinUI for a Slider, as (light, dark), written here
# again so that a wrong number in the code is noticed: the track, and while
# it can not be used; the knob, and its line, which is darker at the bottom
# in the light theme and lighter at the top in the dark theme.
TRACK = QColor("#72000000"), QColor("#8BFFFFFF")
TRACK_DISABLED = QColor("#51000000"), QColor("#3FFFFFFF")
ACCENT_DISABLED = QColor("#37000000"), QColor("#28FFFFFF")
KNOB = QColor("#FFFFFFFF"), QColor("#FF454545")
LINE = QColor("#0F000000"), QColor("#12FFFFFF")
LINE_EDGE = QColor("#29000000"), QColor("#18FFFFFF")
ACCENT = QColor("#c04060")
# Where the knob begins at 30 of 100: the track is as long as the slider
# without the 22 of the knob.
LEFT = int(0.3 * 118)
MIDDLE = LEFT + 11


@pytest.fixture(autouse=True)
def pointer_stays():
    """Put the pointer of the platform back where it was."""
    where = QCursor.pos()
    yield
    QCursor.setPos(where)


@pytest.fixture
def shown(looks, on_block):
    """Show a slider at 30 of 100 on what a block has."""

    def show(look, dark=False):
        looks(look)
        use_dark(dark)
        slider = LookSlider()
        slider.setRange(0, 100)
        slider.setFixedWidth(140)
        slider.setValue(30)
        slider.setThemeColor(ACCENT, ACCENT)
        holder = on_block(slider, dark)
        window = holder.windowHandle()
        # Away from it: a move to where the pointer is does nothing.
        QTest.mouseMove(window, QPoint(298, 78))
        QTest.mouseMove(window, QPoint(299, 79))
        return slider, holder

    yield show
    use_dark(False)


def wait(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def at(slider, holder, x, y=11):
    return slider.mapTo(holder, QPoint(x, y))


def picture(slider, holder):
    wait(20)
    return seen(holder, slider)


def faint(color, part):
    color = QColor(color)
    color.setAlphaF(color.alphaF() * part)
    return color


def inner_width(image, fill, inner):
    """How wide the circle in the knob is, along the row through its middle."""
    channel = max(range(3), key=lambda i: abs(inner.getRgb()[i] - fill.getRgb()[i]))
    low, high = fill.getRgb()[channel], inner.getRgb()[channel]
    return sum(
        min(1, max(0, (image.pixelColor(x, 11).getRgb()[channel] - low) / (high - low)))
        for x in range(MIDDLE - 9, MIDDLE + 9)
    )


@pytest.mark.parametrize("state, part", [("usual", 1), ("over", 0.9), ("dragging", 0.8)])
def test_track_has_the_colors_of_winui(dark, shown, state, part):
    slider, holder = shown("windows", dark)
    window = holder.windowHandle()
    if state == "over":
        QTest.mouseMove(window, at(slider, holder, 120))
    if state == "dragging":
        QTest.mouseMove(window, at(slider, holder, 120))
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, 120))
        QTest.mouseMove(window, at(slider, holder, 47))
    try:
        image = picture(slider, holder)
        behind = block(dark, 0)
        # Less of the accent, under the pointer and while it is pressed, over
        # the track, which goes all the way under it.
        track = over(TRACK[dark], behind)
        left = slider.knobRect().x()
        assert near(image.pixelColor(left - 3, 11), over(faint(ACCENT, part), track), 1)
        assert near(image.pixelColor(left + 30, 11), track, 1)
        # 4 high, round at its ends.
        assert near(image.pixelColor(left + 30, 9), over(TRACK[dark], behind), 1)
        assert near(image.pixelColor(left + 30, 8), behind, 1)
        assert near(image.pixelColor(left + 30, 13), behind, 1)
    finally:
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(299, 79))


def test_knob_is_that_of_winui_with_a_line_darker_or_lighter_at_one_end(dark, shown):
    slider, holder = shown("windows", dark)
    image = picture(slider, holder)
    behind = block(dark, 0)
    knob = KNOB[dark]
    # Its color outside of the circle in it, which is in the accent.
    assert near(image.pixelColor(MIDDLE - 8, 11), knob, 1)
    assert near(image.pixelColor(MIDDLE, 11), ACCENT, 1)
    # Its line, 1 inside of its 22, over half of what fills it.
    half = over(faint(knob, 0.5), behind)
    top, bottom = image.pixelColor(MIDDLE, 0), image.pixelColor(MIDDLE, 21)
    edge, other = (top, bottom) if dark else (bottom, top)
    assert near(edge, over(LINE_EDGE[dark], half), 2)
    assert near(other, over(LINE[dark], half), 2)
    # Round, by 10.
    assert near(image.pixelColor(LEFT, 0), behind, 1)
    assert near(image.pixelColor(LEFT + 21, 21), behind, 1)
    assert near(image.pixelColor(LEFT + 2, 2), behind, 40)
    assert near(image.pixelColor(LEFT + 4, 4), knob, 1)


@pytest.mark.parametrize(
    "state, width", [("usual", 12 * 0.86), ("knob", 12 * 1.167), ("pressed", 12 * 0.71)]
)
def test_circle_in_the_knob_is_as_large_as_in_winui(shown, state, width):
    slider, holder = shown("windows")
    window = holder.windowHandle()
    middle = at(slider, holder, MIDDLE)
    if state in ("knob", "pressed"):
        QTest.mouseMove(window, middle)
    if state == "pressed":
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=middle)
    try:
        wait(300)
        image = seen(holder, slider)
        part = 0.9 if state == "knob" else 0.8 if state == "pressed" else 1
        inner = over(faint(ACCENT, part), KNOB[0])
        assert inner_width(image, KNOB[0], inner) == pytest.approx(width, abs=0.6)
        assert slider.value() == 30
    finally:
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(299, 79))


def test_slider_that_can_not_be_used_has_the_colors_of_winui(dark, shown):
    slider, holder = shown("windows", dark)
    slider.setEnabled(False)
    window = holder.windowHandle()
    QTest.mouseMove(window, at(slider, holder, MIDDLE))
    wait(300)
    image = seen(holder, slider)
    behind = block(dark, 0)
    left = slider.knobRect().x()
    track = over(TRACK_DISABLED[dark], behind)
    assert near(image.pixelColor(left - 3, 11), over(ACCENT_DISABLED[dark], track), 1)
    assert near(image.pixelColor(left + 30, 11), track, 1)
    inner = over(ACCENT_DISABLED[dark], KNOB[dark])
    assert near(image.pixelColor(MIDDLE, 11), inner, 1)
    # Larger, like under the pointer, also when it is not.
    assert inner_width(image, KNOB[dark], inner) == pytest.approx(12 * 1.167, abs=0.6)


def test_knob_grows_quickly_when_the_slider_can_no_longer_be_used(shown):
    slider, holder = shown("windows")
    wait(300)
    assert slider.knobSize == pytest.approx(12 * 0.86)
    grow = slider.findChild(QPropertyAnimation)
    slider.setEnabled(False)
    # Like the state Disabled of WinUI: in ControlFastAnimationDuration.
    assert grow.state() == QAbstractAnimation.State.Running
    assert grow.duration() == 167
    assert grow.easingCurve().type() == QEasingCurve.Type.BezierSpline
    wait(250)
    assert slider.knobSize == pytest.approx(12 * 1.167)


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_knob_changes_like_in_the_look(shown, look):
    slider, holder = shown(look)
    grow = slider.findChild(QPropertyAnimation)
    QTest.mouseMove(holder.windowHandle(), at(slider, holder, MIDDLE))
    assert grow.state() == QAbstractAnimation.State.Running
    if look == "godraw":
        # As it always has: in 100 ms, at one speed, by whole pixels.
        assert (grow.duration(), grow.easingCurve().type()) == (100, QEasingCurve.Type.Linear)
        grow.setCurrentTime(50)
        assert slider.knobSize == pytest.approx(7.5)
        wait(150)
        assert slider.knobSize == 8
        middle = at(slider, holder, MIDDLE)
        window = holder.windowHandle()
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=middle)
        wait(150)
        assert slider.knobSize == 6
        # Let go over it, it is under the pointer again.
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=middle)
        wait(150)
        assert slider.knobSize == 8
    else:
        # ControlNormalAnimationDuration, and ControlFastOutSlowInKeySpline.
        assert grow.duration() == 250
        assert grow.easingCurve().type() == QEasingCurve.Type.BezierSpline
        wait(300)
        assert slider.knobSize == pytest.approx(12 * 1.167)
        # Back to usual in ControlFastAnimationDuration.
        QTest.mouseMove(holder.windowHandle(), QPoint(299, 79))
        assert grow.duration() == 167
        wait(250)
        assert slider.knobSize == pytest.approx(12 * 0.86)


def test_knob_of_the_own_look_changes_from_the_whole_pixels_it_is_at(shown):
    slider, holder = shown("godraw")
    grow = slider.findChild(QPropertyAnimation)
    window = holder.windowHandle()
    QTest.mouseMove(window, at(slider, holder, MIDDLE))
    wait(150)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, MIDDLE))
    try:
        grow.setCurrentTime(30)
        # From 8 to 6 for 30 of 100 ms: 7.4, which is 7 as it is drawn.
        assert int(slider.knobSize) == 7
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, MIDDLE))
        assert grow.startValue() == 7
    finally:
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(299, 79))


def test_knob_is_under_the_pointer_also_after_it_came_from_the_track(shown):
    slider, holder = shown("godraw")
    window = holder.windowHandle()
    QTest.mouseMove(window, at(slider, holder, 120))
    wait(150)
    assert slider.knobSize == 7
    QTest.mouseMove(window, at(slider, holder, MIDDLE))
    wait(150)
    assert slider.knobSize == 8
    QTest.mouseMove(window, at(slider, holder, 120))
    wait(150)
    assert slider.knobSize == 7


def test_knob_is_where_it_always_was_for_each_value(looks):
    looks("windows")
    slider = LookSlider()
    slider.setRange(0, 100)
    slider.setFixedWidth(140)
    # Measured in its pictures: never further than where the value is.
    for value, x in ((0, 0), (1, 1), (25, 29), (50, 59), (75, 88), (99, 116), (100, 118)):
        slider.setValue(value)
        assert slider.knobRect().x() == x, value


def test_slider_that_could_not_be_used_for_a_while_is_not_held(shown):
    slider, holder = shown("godraw")
    window = holder.windowHandle()
    middle = at(slider, holder, MIDDLE)
    QTest.mouseMove(window, middle)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=middle)
    slider.setEnabled(False)
    slider.setEnabled(True)
    try:
        wait(150)
        # Under the pointer, and not pressed.
        assert slider.knobSize == 8
        QTest.mouseMove(window, at(slider, holder, 120))
        assert slider.value() == 30
    finally:
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(299, 79))


def test_knob_that_comes_under_the_pointer_without_it_moving_is_under_it(shown):
    slider, _ = shown("godraw")
    # As when it is shown where the pointer is.
    middle = QPointF(MIDDLE, 11)
    QApplication.sendEvent(slider, QEnterEvent(middle, middle, QPointF(slider.mapToGlobal(middle))))
    wait(150)
    assert slider.knobSize == 8


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_knob_of_a_slider_that_can_not_be_used_does_not_answer_the_pointer(shown, look):
    slider, holder = shown(look)
    slider.setEnabled(False)
    wait(300)
    away = seen(holder, slider)
    QTest.mouseMove(holder.windowHandle(), at(slider, holder, MIDDLE))
    wait(300)
    assert seen(holder, slider) == away


@pytest.mark.parametrize("look", ["windows", "godraw"])
@pytest.mark.parametrize(
    "x, value",
    # Beside the knob, which is from 35 to 57.
    [(11, 0), (20, 7), (60, 41), (129, 100), (2, 0), (138, 100), (100, 75)],
)
def test_press_on_the_track_puts_the_value_where_it_is(shown, look, x, value):
    slider, holder = shown(look)
    window = holder.windowHandle()
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, x))
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, x))
    assert slider.value() == value


def test_value_follows_the_pointer_while_the_button_is_held(shown):
    slider, holder = shown("windows")
    window = holder.windowHandle()
    changes = []
    slider.valueChanged.connect(changes.append)
    # On the knob, a little beside its middle: it does not move yet.
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, MIDDLE + 6))
    assert slider.value() == 30 and not changes
    # Then where the pointer is, not as far as it went.
    QTest.mouseMove(window, at(slider, holder, MIDDLE + 7))
    assert slider.value() == int((MIDDLE + 7 - 11) / 118 * 100)
    QTest.mouseMove(window, at(slider, holder, 200))
    assert slider.value() == 100
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=at(slider, holder, 200))
    # After it was let go, a move does not change it.
    QTest.mouseMove(window, at(slider, holder, 40))
    assert slider.value() == 100


def test_only_the_left_button_changes_it(shown):
    slider, holder = shown("windows")
    window = holder.windowHandle()
    for button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
        QTest.mousePress(window, button, pos=at(slider, holder, 120))
        QTest.mouseMove(window, at(slider, holder, 125))
        QTest.mouseRelease(window, button, pos=at(slider, holder, 125))
        assert slider.value() == 30


def test_keys_and_the_wheel_change_it_by_steps(shown):
    slider, _ = shown("windows")
    slider.setFocus()
    assert slider.focusPolicy() == Qt.FocusPolicy.StrongFocus
    for key, value in (
        (Qt.Key.Key_Right, 31),
        (Qt.Key.Key_Left, 30),
        (Qt.Key.Key_PageUp, 40),
        (Qt.Key.Key_End, 100),
        (Qt.Key.Key_Home, 0),
    ):
        QTest.keyClick(slider, key)
        assert slider.value() == value, key
    wheel = QWheelEvent(
        QPointF(30, 11),
        QPointF(slider.mapToGlobal(QPoint(30, 11))),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(slider, wheel)
    assert slider.value() == 3


def test_slider_is_drawn_again_when_its_color_changes(shown):
    slider, holder = shown("windows")
    wait(20)
    paints = []

    class Paints(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                paints.append(watched)
            return False

    counter = Paints()
    slider.installEventFilter(counter)
    slider.setThemeColor("#40a060", "#40a060")
    wait(20)
    slider.removeEventFilter(counter)
    # Without being told by anything else.
    assert paints
    left = slider.knobRect().x()
    assert near(seen(holder, slider).pixelColor(left - 3, 11), QColor("#40a060"), 1)
