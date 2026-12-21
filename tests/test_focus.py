"""The frame around the control with the focus, and the keys that use it."""

import sys

import pytest
from helpers import click_at, contrast, wait_for_new_click
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QInputDevice, QKeyEvent, QPointingDevice, QTabletEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QWidget,
)
from shiboken6 import isValid

from godraw.focus import KeyboardFocus, framed, reveal
from godraw.main_window import MainWindow
from godraw.navigation import PageButton
from godraw.records import Record, Source
from godraw.records_page import STEP
from godraw.scrolling import ScrollBar
from godraw.sections import SECTIONS
from godraw.settings import Settings
from godraw.theme import OWN_ACCENT, use_dark, use_style

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton
NO_MODIFIER = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT_SHIFT = Qt.KeyboardModifier.AltModifier | SHIFT
# FocusStrokeColorOuter and FocusStrokeColorInner of WinUI.
OUTER = {False: QColor("#E4000000"), True: QColor("#FFFFFFFF")}
INNER = {False: QColor("#B3FFFFFF"), True: QColor("#B3000000")}


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


@pytest.fixture
def main_window(app, settings):
    window = MainWindow(settings, lambda limit: [])
    window.open()
    update()
    # Most of these tests need controls, and the first page has none.
    window.navigation.widget("options").click()
    update()
    yield window
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def errors(monkeypatch):
    found = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: found.append(args[1]))
    return found


def update():
    for _ in range(3):
        QApplication.processEvents()


def press(window, key, modifier=NO_MODIFIER):
    QTest.keyClick(window.windowHandle(), key, modifier)
    update()


def hold(window, key, repeats=3):
    """Hold the key down until it repeats, and release it, like Windows does."""
    handle = window.windowHandle()
    QApplication.sendEvent(handle, QKeyEvent(QEvent.Type.KeyPress, key, NO_MODIFIER))
    for _ in range(repeats):
        for kind in (QEvent.Type.KeyRelease, QEvent.Type.KeyPress):
            event = QKeyEvent(kind, key, NO_MODIFIER, "", True)
            QApplication.sendEvent(handle, event)
    QApplication.sendEvent(handle, QKeyEvent(QEvent.Type.KeyRelease, key, NO_MODIFIER))
    update()


def page_names(window):
    names = "records", "options", "timing", "floating", "texts"
    return [window.navigation.widget(name) for name in names]


def arrow_to(window, item):
    """Go to the names of the pages with Tab, and to this one with the arrow keys."""
    items = page_names(window)
    for _ in range(80):
        if window.focusWidget() in items:
            break
        press(window, Qt.Key.Key_Tab)
    for _ in items:
        press(window, Qt.Key.Key_Up)
    for _ in range(items.index(item)):
        press(window, Qt.Key.Key_Down)
    assert window.focusWidget() is item


def tab_to(window, widget):
    """Press Tab until the widget has the focus."""
    for _ in range(80):
        if window.focusWidget() is widget:
            return
        press(window, Qt.Key.Key_Tab)
    raise AssertionError(f"Tab never reached {widget}")


def frame_rect(window):
    """Return where the frame is in the window, or None if it is not shown."""
    frame = window.keyboard.frame
    if not frame.isVisible():
        return None
    return QRect(frame.mapTo(window, QPoint()), frame.size())


def around(widget, window):
    """Return where the frame should be: 3 pixels around the control."""
    return QRect(widget.mapTo(window, QPoint()), widget.size()).adjusted(-3, -3, 3, 3)


def empty_place(window):
    """Return a place in the window where there is no control."""
    page = window.pages.currentWidget()
    return page.mapTo(window, QPoint(page.width() - 30, page.height() - 5))


class Painted(QObject):
    """Knows what of a widget was drawn again."""

    def __init__(self, widget):
        super().__init__()
        self.area = QRect()
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.area |= event.region().boundingRect()
        return False


def counter(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls


@pytest.fixture
def opened(app, settings):
    """Open the window with these records, as the app does."""
    windows = []

    def open_window(records, edit=None):
        window = MainWindow(settings, lambda limit: records[:limit], edit)
        windows.append(window)
        window.open()
        update()
        return window

    yield open_window
    for window in windows:
        window.close()
        window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_window_opens_with_the_focus_on_the_first_page_and_no_frame(opened):
    window = opened([])
    name = window.navigation.widget("records")
    assert window.pages.currentWidget() is window.records
    assert window.focusWidget() is name
    assert frame_rect(window) is None
    # Without records, nothing else can have the focus. The frame still
    # shows where it is.
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is name
    assert frame_rect(window) == around(name, window)
    click_at(window, empty_place(window))
    assert frame_rect(window) is None
    name.setFocus()
    update()
    assert frame_rect(window) is None
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() is name
    assert frame_rect(window) == around(name, window)


def test_more_records_can_be_shown_with_the_keyboard(opened):
    records = [
        Record(n, str(n), Source.AUTO, "", "", "2026-12-03", n, n + 1, 1)
        for n in range(2 * STEP + 1, 0, -1)
    ]
    window = opened(records)
    page = window.records
    press(window, Qt.Key.Key_Tab)
    # The rows cannot have it.
    assert window.focusWidget() is page.more
    assert frame_rect(window) == around(page.more, window)
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is window.navigation.widget("records")
    press(window, Qt.Key.Key_Tab)
    hold(window, Qt.Key.Key_Return)
    assert len(page.rows) == 2 * STEP
    assert window.focusWidget() is page.more
    # It follows the button to where it is now.
    assert frame_rect(window) == around(page.more, window)
    hold(window, Qt.Key.Key_Enter)
    assert len(page.rows) == 2 * STEP + 1
    # The button is gone, and the frame is where the focus went.
    assert not page.more.isVisible()
    assert window.focusWidget() is window.navigation.widget("records")
    assert frame_rect(window) == around(window.focusWidget(), window)


def test_frame_is_shown_after_tab_until_the_mouse_is_used(main_window):
    window = main_window
    # Other keys do not move the focus.
    for key in (Qt.Key.Key_Shift, Qt.Key.Key_A, Qt.Key.Key_Left, Qt.Key.Key_Space):
        press(window, key)
        assert window.focusWidget() is window.navigation.widget("options")
        assert frame_rect(window) is None
    press(window, Qt.Key.Key_Tab)
    first = window.focusWidget()
    assert first is window.options.categories.add_button
    assert frame_rect(window) == around(first, window)
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is not first
    assert frame_rect(window) == around(window.focusWidget(), window)
    # Even where nothing is. Then, the page has the focus, like before.
    click_at(window, empty_place(window))
    assert window.focusWidget() is window.options
    assert frame_rect(window) is None
    # The arrow keys only count on the names of the pages.
    for key in (Qt.Key.Key_Shift, Qt.Key.Key_A, Qt.Key.Key_Down, Qt.Key.Key_Up):
        press(window, key)
        assert frame_rect(window) is None
    # Also Shift+Tab.
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() is window.navigation.widget("options")
    assert frame_rect(window) == around(window.focusWidget(), window)
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is window.options.categories.add_button
    assert frame_rect(window) == around(window.focusWidget(), window)


def test_a_pen_also_hides_the_frame(main_window):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) is not None
    pen = QPointingDevice(
        "pen",
        1,
        QInputDevice.DeviceType.Stylus,
        QPointingDevice.PointerType.Pen,
        QInputDevice.Capability.Position | QInputDevice.Capability.Pressure,
        1,
        2,
    )
    place = QPointF(empty_place(window))
    for kind in (QEvent.Type.TabletPress, QEvent.Type.TabletRelease):
        buttons = LEFT if kind == QEvent.Type.TabletPress else Qt.MouseButton.NoButton
        event = QTabletEvent(
            kind, pen, place, place, 0.5, 0, 0, 0, 0, 0, NO_MODIFIER, LEFT, buttons
        )
        QApplication.sendEvent(window.windowHandle(), event)
    update()
    assert frame_rect(window) is None


def test_a_touch_also_hides_the_frame(main_window):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) is not None
    screen = QTest.createTouchDevice()
    place = empty_place(window)
    QTest.touchEvent(window.windowHandle(), screen).press(0, place).commit()
    QTest.touchEvent(window.windowHandle(), screen).release(0, place).commit()
    update()
    assert frame_rect(window) is None


def test_focus_moved_by_the_app_shows_the_frame_only_after_tab(main_window):
    window = main_window
    timing, floating = (window.navigation.widget(n) for n in ("timing", "floating"))
    press(window, Qt.Key.Key_Tab)
    # For example after the control with the focus was deleted with the keyboard.
    floating.setFocus()
    update()
    assert frame_rect(window) == around(floating, window)
    click_at(window, empty_place(window))
    # Other keys do not count.
    press(window, Qt.Key.Key_A)
    timing.setFocus()
    update()
    assert frame_rect(window) is None


def lines(window, widget):
    """Return the colors outside the control, from the left and from the top."""
    image = window.grab().toImage()
    left = widget.mapTo(window, QPoint(0, widget.height() // 2))
    top = widget.mapTo(window, QPoint(widget.width() // 2, 0))
    return [
        [image.pixelColor(start + step * distance) for distance in range(-4, 0)]
        for start, step in ((left, QPoint(1, 0)), (top, QPoint(0, 1)))
    ]


def blended(color, background):
    alpha = color.alphaF()
    return [
        round(alpha * part + (1 - alpha) * behind)
        for part, behind in zip(color.getRgb()[:3], background.getRgb()[:3])
    ]


def near(color, expected):
    return all(abs(a - b) <= 1 for a, b in zip(color.getRgb()[:3], expected))


def test_frame_has_the_two_lines_of_windows(main_window, dark):
    window = main_window
    # A button on the page, then a navigation item.
    for key, modifier, kind in (
        (Qt.Key.Key_Tab, NO_MODIFIER, QAbstractButton),
        (Qt.Key.Key_Backtab, SHIFT, PageButton),
    ):
        press(window, key, modifier)
        widget = window.focusWidget()
        assert isinstance(widget, kind)
        for background, outer, outer_too, inner in lines(window, widget):
            # The outer line is 2 pixels wide, the inner 1.
            assert near(outer, blended(OUTER[dark], background))
            assert near(outer_too, blended(OUTER[dark], background))
            assert near(inner, blended(INNER[dark], background))
            # So it can be seen.
            assert contrast(outer, background) >= 3
            assert contrast(outer, inner) >= 3


def test_frame_has_the_accent_in_the_own_look(main_window, dark):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    widget = window.focusWidget()
    accent = OWN_ACCENT[dark].getRgb()[:3]
    frame = window.keyboard.frame
    painted = Painted(frame)
    update()
    painted.area = QRect()
    try:
        # While it is shown, like when the keyboard chooses the look.
        use_style("godraw")
        window.restyle()
        update()
        # Before the window is drawn for the test, which draws all of it.
        assert painted.area == frame.rect()
        # The pages are new ones. The button is not one that its page
        # knows by a name, so the name of the page has the focus now.
        assert window.focusWidget() is not widget
        widget = window.focusWidget()
        assert widget is window.navigation.widget("options")
        for background, outer, outer_too, inner in lines(window, widget):
            assert near(outer, accent)
            assert near(outer_too, accent)
            # The inner line stays, between it and a control of that color.
            assert near(inner, blended(INNER[dark], background))
            assert contrast(outer, background) >= 3
            assert contrast(outer, inner) >= 3
        painted.area = QRect()
        use_style("windows")
        window.restyle()
        update()
        assert painted.area == frame.rect()
        for background, outer, outer_too, inner in lines(window, widget):
            assert near(outer, blended(OUTER[dark], background))
            assert near(outer_too, blended(OUTER[dark], background))
            assert near(inner, blended(INNER[dark], background))
    finally:
        use_style("windows")


def test_frame_follows_the_theme(main_window):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    widget = window.focusWidget()
    try:
        for dark in (True, False):
            use_dark(dark)
            update()
            for background, outer, _, inner in lines(window, widget):
                assert near(outer, blended(OUTER[dark], background))
                assert near(inner, blended(INNER[dark], background))
    finally:
        use_dark(False)


def test_frame_is_not_cut_off_by_what_the_control_is_in(main_window):
    window = main_window
    # It is at the very top of its list.
    button = window.options.categories.add_button
    assert button.y() == 0
    tab_to(window, button)
    frame = window.keyboard.frame
    assert frame_rect(window) == around(button, window)
    assert frame.visibleRegion().boundingRect() == frame.rect()


def test_frame_moves_with_the_page_and_is_cut_off_by_its_edge(main_window):
    window = main_window
    page = window.options
    window.resize(window.width(), 320)
    update()
    button = window.options.steps.add_button
    tab_to(window, button)
    assert frame_rect(window) == around(button, window)
    # Then, the button is half out of view.
    bar = page.verticalScrollBar()
    viewport = page.viewport()
    bar.setValue(bar.value() + button.mapTo(viewport, QPoint()).y() + 10)
    update()
    assert button.mapTo(viewport, QPoint()).y() == -10
    frame = window.keyboard.frame
    assert frame_rect(window) == around(button, window)
    visible = frame.visibleRegion().boundingRect()
    assert visible.height() == frame.height() - 13
    assert viewport.rect().contains(QRect(frame.mapTo(viewport, visible.topLeft()), visible.size()))


@pytest.fixture
def scrolled(app):
    """A button in the middle of something that scrolls both ways."""
    area = QScrollArea()
    content = QWidget()
    content.setFixedSize(1000, 1000)
    button = QPushButton("Button", content)
    button.setGeometry(450, 480, 100, 30)
    area.setWidget(content)
    area.resize(240, 220)
    area.show()
    update()
    yield area, button
    area.close()
    area.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def in_view(area):
    return QRect(-area.widget().pos(), area.viewport().size())


@pytest.mark.parametrize("edge", ["top", "bottom", "left", "right"])
@pytest.mark.parametrize("cut", range(-6, 7))
def test_all_of_the_frame_is_scrolled_into_view(scrolled, edge, cut):
    area, button = scrolled
    place = button.geometry()
    view = area.viewport().size()
    # The edge of the view is this far inside the button, or outside of it.
    x = {"left": place.left() + cut, "right": place.right() + 1 - cut - view.width()}
    y = {"top": place.top() + cut, "bottom": place.bottom() + 1 - cut - view.height()}
    bars = area.horizontalScrollBar(), area.verticalScrollBar()
    bars[0].setValue(x.get(edge, place.center().x() - view.width() // 2))
    bars[1].setValue(y.get(edge, place.center().y() - view.height() // 2))
    update()
    before = in_view(area)
    assert before.contains(place) == (cut <= 0)
    assert before.contains(place.adjusted(-3, -3, 3, 3)) == (cut <= -3)
    reveal(button)
    assert in_view(area).contains(place.adjusted(-3, -3, 3, 3))
    if cut <= -3:
        # It was already there.
        assert in_view(area) == before
    elif cut <= 0:
        # Only as far as the frame needs.
        assert (in_view(area).topLeft() - before.topLeft()).manhattanLength() <= 4
    else:
        # As far as Qt goes when the focus moves within what scrolls.
        assert in_view(area).contains(place.adjusted(-50, -50, 50, 50))


def test_only_what_is_scrolled_is_revealed(scrolled):
    area, button = scrolled
    other = QPushButton("Other")
    bars = area.horizontalScrollBar(), area.verticalScrollBar()
    for value in (0, 400, 10000):
        for bar in bars:
            bar.setValue(value)
        update()
        before = in_view(area)
        for control in (*bars, area.viewport(), area, other):
            reveal(control)
            assert in_view(area) == before


def open_floating_page(window):
    item = window.navigation.widget("floating")
    item.click()
    update()
    assert window.pages.currentWidget() is window.floating
    return item, window.floating.sections.rows


def test_tab_key_goes_through_the_page_of_the_floating_window_from_the_top(main_window):
    window = main_window
    item, rows = open_floating_page(window)
    page = window.floating
    tab_to(window, item)
    frame = window.keyboard.frame
    stops = []
    for _ in range(40):
        press(window, Qt.Key.Key_Tab)
        focused = window.focusWidget()
        if focused is item:
            break
        stops.append(focused)
        assert frame_rect(window) == around(framed(focused), window)
        assert frame.visibleRegion().boundingRect() == frame.rect()
    expected = [page.transparency, page.blur.indicator, page.hover_expand.indicator]
    expected.append(page.top_when_drawing.indicator)
    for name in SECTIONS:
        expected.append(rows[name].grip)
        if rows[name].switch:
            expected.append(rows[name].switch.indicator)
    assert stops == expected


def test_frame_follows_a_row_of_the_sections_that_the_keys_move(main_window, settings):
    window = main_window
    item, rows = open_floating_page(window)
    grip = rows["manual"].grip
    tab_to(window, grip)
    before = around(grip, window)
    assert frame_rect(window) == before
    press(window, Qt.Key.Key_Down, ALT_SHIFT)
    assert settings.sections.order == ("auto", "picker", "manual", "totals", "records")
    assert window.focusWidget() is grip
    assert frame_rect(window) == around(grip, window) != before
    press(window, Qt.Key.Key_Up, ALT_SHIFT)
    assert settings.sections.order == SECTIONS
    assert frame_rect(window) == around(grip, window) == before


def test_keys_move_the_row_of_the_sections_that_the_mouse_pressed(main_window, settings):
    window = main_window
    item, rows = open_floating_page(window)
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) is not None
    grip = rows["totals"].grip
    click_at(window, grip.mapTo(window, grip.rect().center()))
    assert window.focusWidget() is grip
    # The mouse was used, so there is no frame.
    assert frame_rect(window) is None
    press(window, Qt.Key.Key_Up, ALT_SHIFT)
    assert settings.sections.order == ("auto", "manual", "totals", "picker", "records")
    assert window.focusWidget() is grip
    assert frame_rect(window) is None


class Scrolled(QWidget):
    """A window with one button, far down in something that scrolls."""

    def __init__(self):
        super().__init__()
        self.area = QScrollArea(self)
        # Only the button can have the focus.
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.area.setGeometry(0, 0, 240, 220)
        content = QWidget()
        content.setFixedSize(200, 1000)
        self.button = QPushButton("Button", content)
        self.button.setGeometry(40, 900, 100, 30)
        self.area.setWidget(content)
        self.resize(240, 220)
        self.keyboard = KeyboardFocus(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.keyboard.watch()


@pytest.fixture
def one_button(app):
    window = Scrolled()
    window.show()
    window.activateWindow()
    update()
    yield window
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_tab_key_scrolls_to_the_same_control_only_once(one_button):
    window = one_button
    button, bar = window.button, window.area.verticalScrollBar()
    assert bar.value() == 0
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is button
    assert frame_rect(window) == around(button, window)
    assert in_view(window.area).contains(button.geometry().adjusted(-3, -3, 3, 3))
    there = bar.value()
    assert there > 0
    # The user scrolls away from it. The focus cannot go anywhere else.
    bar.setValue(0)
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is button
    assert frame_rect(window) == around(button, window)
    assert bar.value() == 0
    # After the mouse was used, the keyboard starts again.
    click_at(window, QPoint(120, 100))
    assert frame_rect(window) is None
    assert bar.value() == 0
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) == around(button, window)
    assert bar.value() == there


def test_using_the_main_window_again_does_not_scroll_its_page(main_window):
    window = main_window
    window.resize(window.width(), 320)
    update()
    page = window.options
    bar = page.verticalScrollBar()
    assert bar.maximum() > 0
    item = window.navigation.widget("options")
    tab_to(window, item)
    press(window, Qt.Key.Key_Backtab, SHIFT)
    focused = window.focusWidget()
    assert page.isAncestorOf(focused) and bar.value() > 0
    other = QWidget()
    other.show()
    other.activateWindow()
    update()
    assert QApplication.activeWindow() is other
    bar.setValue(0)
    update()
    # It keeps the focus when it is clicked, and adds nothing to the page.
    aimed = page.categories.rows[0].steps_button
    assert page.viewport().rect().contains(aimed.mapTo(page.viewport(), aimed.rect().center()))
    clicks = counter(aimed.clicked)
    window.activateWindow()
    update()
    assert QApplication.focusWidget() is focused
    assert bar.value() == 0
    click_at(window, aimed.mapTo(window, aimed.rect().center()))
    assert len(clicks) == 1
    assert bar.value() == 0
    other.close()


@pytest.mark.parametrize("name", ["options", "timing", "texts"])
def test_shift_tab_from_the_name_of_a_page_shows_its_last_control(main_window, name):
    window = main_window
    window.resize(window.width(), 320)
    item = window.navigation.widget(name)
    item.click()
    update()
    page = window.pages.currentWidget()
    area = page if isinstance(page, QScrollArea) else page.findChild(QScrollArea)
    assert area.verticalScrollBar().maximum() > 0
    tab_to(window, item)
    press(window, Qt.Key.Key_Backtab, SHIFT)
    focused = window.focusWidget()
    assert page.isAncestorOf(focused)
    frame = window.keyboard.frame
    assert frame_rect(window) == around(framed(focused), window)
    # The page went there, so all of the frame can be seen.
    assert frame.visibleRegion().boundingRect() == frame.rect()


def test_frame_is_only_shown_while_the_window_is_used(main_window):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    focused = window.focusWidget()
    assert frame_rect(window) == around(framed(focused), window)
    other = QWidget()
    other.show()
    other.activateWindow()
    update()
    assert QApplication.activeWindow() is other
    assert window.focusWidget() is focused and focused.isVisible()
    assert frame_rect(window) is None
    # Without the mouse, it is there again.
    window.activateWindow()
    update()
    assert QApplication.focusWidget() is focused
    assert frame_rect(window) == around(framed(focused), window)
    other.close()


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
# Qt itself also clicks these with Enter, in dialogs.
@pytest.mark.parametrize("default", [False, True])
def test_enter_clicks_a_button_once_even_if_held(main_window, key, default):
    window = main_window
    # It keeps the focus when it is clicked.
    button = window.options.categories.rows[0].steps_button
    button.setAutoDefault(default)
    tab_to(window, button)
    clicks = counter(button.clicked)
    hold(window, key)
    assert len(clicks) == 1
    assert button.isChecked()
    assert window.focusWidget() is button


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_does_not_change_switches(main_window, settings, key):
    window = main_window
    window.pages.setCurrentWidget(window.floating)
    switch = window.floating.blur
    tab_to(window, switch.indicator)
    # Around all of it.
    assert frame_rect(window) == around(switch, window)
    for checked in (False, True):
        switch.setChecked(checked)
        hold(window, key)
        assert settings.blur is checked
        assert switch.isChecked() is checked
    # The Space key does.
    press(window, Qt.Key.Key_Space)
    assert settings.blur is False


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space])
def test_pages_can_be_opened_with_the_keyboard(main_window, key):
    window = main_window
    for name in ("timing", "floating", "options"):
        item = window.navigation.widget(name)
        arrow_to(window, item)
        clicks = counter(item.clicked)
        hold(window, key)
        assert len(clicks) == 1
        assert window.pages.currentWidget() is getattr(window, name)
        assert window.navigation.widget(window.navigation.current) is item
        # It keeps the focus.
        assert window.focusWidget() is item


def test_enter_is_left_to_sliders(main_window, settings, errors):
    window = main_window
    window.pages.setCurrentWidget(window.floating)
    slider = window.floating.transparency
    tab_to(window, slider)
    before = settings.transparency, settings.blur
    hold(window, Qt.Key.Key_Return)
    assert (settings.transparency, settings.blur) == before
    assert window.focusWidget() is slider
    assert errors == []


def test_frame_is_hidden_with_the_control(main_window):
    window = main_window
    button = window.options.categories.add_button
    tab_to(window, button)
    assert frame_rect(window) is not None
    # Then, Qt does not move the focus when the control is hidden.
    other = QWidget()
    other.show()
    other.activateWindow()
    update()
    button.hide()
    update()
    assert window.focusWidget() is button
    assert frame_rect(window) is None
    other.close()


def test_messages_get_their_own_keys(main_window):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    item = window.focusWidget()
    clicks = counter(item.clicked)
    box = QMessageBox(QMessageBox.Icon.Information, "", "", parent=window)
    box.addButton(QMessageBox.StandardButton.Ok)
    box.open()
    box.activateWindow()
    update()
    press(box, Qt.Key.Key_Return)
    assert not box.isVisible()
    assert clicks == []


def stops(window):
    """Return the controls that Tab goes to, beginning with a name of a page."""
    for _ in range(80):
        if window.focusWidget() in page_names(window):
            break
        press(window, Qt.Key.Key_Tab)
    first = window.focusWidget()
    assert first in page_names(window)
    found = [first]
    while True:
        press(window, Qt.Key.Key_Tab)
        if window.focusWidget() is first:
            return found
        found.append(window.focusWidget())
        assert len(found) < 80


@pytest.mark.parametrize("name", ["options", "timing", "floating"])
def test_tab_goes_to_one_page_name_and_then_only_to_controls(main_window, name):
    window = main_window
    # With the mouse, so the focus is not on a name.
    press(window, Qt.Key.Key_Tab)
    click_name(window, name)
    found = stops(window)
    # Only to the one of the page that is shown.
    assert found[0] is window.navigation.widget(name)
    assert len(found) > 1
    fields = (QLineEdit, QAbstractSpinBox)
    for widget in found[1:]:
        assert window.pages.currentWidget().isAncestorOf(widget)
        assert isinstance(widget, (QAbstractButton, QAbstractSlider, *fields))
        # Not scroll bars, or the arrows of number boxes.
        assert not isinstance(widget, ScrollBar)
        assert not isinstance(widget.parentWidget(), QAbstractSpinBox)
        assert not isinstance(widget, QAbstractScrollArea)
    # Everywhere, it can be seen where the focus is.
    for widget in found:
        tab_to(window, widget)
        if isinstance(widget, fields):
            # These show it in their own way.
            assert frame_rect(window) is None
        else:
            assert frame_rect(window) is not None
            assert frame_rect(window).contains(around(widget, window))


def click_name(window, name):
    """Click the name of a page with the mouse."""
    item = window.navigation.widget(name)
    place = item.mapTo(window, item.rect().center())
    QTest.mouseClick(window.windowHandle(), LEFT, NO_MODIFIER, place)
    update()


def test_a_click_on_a_page_name_does_not_take_the_focus_from_a_page(main_window):
    window = main_window
    press(window, Qt.Key.Key_Tab)
    first = window.focusWidget()
    assert window.options.isAncestorOf(first)
    # Not even the one that Tab goes to.
    click_name(window, "options")
    assert window.focusWidget() is first
    click_name(window, "timing")
    assert window.pages.currentWidget() is window.timing
    assert window.focusWidget() not in page_names(window)
    # But Tab goes to this name now.
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() is window.navigation.widget("timing")


def test_a_click_on_a_page_name_keeps_the_focus_among_them(main_window):
    window = main_window
    _, options, timing, floating, _ = page_names(window)
    assert window.focusWidget() is options
    click_name(window, "floating")
    assert window.pages.currentWidget() is window.floating
    assert window.focusWidget() is floating
    assert frame_rect(window) is None
    # So Tab leaves the names, also backwards.
    press(window, Qt.Key.Key_Tab)
    assert window.floating.isAncestorOf(window.focusWidget())
    press(window, Qt.Key.Key_Backtab, SHIFT)
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() not in page_names(window)


def test_arrow_keys_go_to_the_other_page_names(main_window):
    window = main_window
    records, options, timing, floating, texts = page_names(window)
    assert window.focusWidget() is options
    clicks = [counter(item.clicked) for item in page_names(window)]
    # Not from the last one to the first one, or back.
    for key, expected in (
        (Qt.Key.Key_Down, timing),
        (Qt.Key.Key_Down, floating),
        (Qt.Key.Key_Down, texts),
        (Qt.Key.Key_Down, texts),
        (Qt.Key.Key_Left, texts),
        (Qt.Key.Key_Right, texts),
        (Qt.Key.Key_Up, floating),
        (Qt.Key.Key_Up, timing),
        (Qt.Key.Key_Up, options),
        (Qt.Key.Key_Up, records),
        (Qt.Key.Key_Up, records),
        (Qt.Key.Key_Down, options),
    ):
        press(window, key)
        assert window.focusWidget() is expected
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            # Even if the mouse was used before. This button opens nothing.
            assert frame_rect(window) == around(expected, window)
            place = expected.mapTo(window, expected.rect().center())
            QTest.mouseClick(window.windowHandle(), RIGHT, NO_MODIFIER, place)
            update()
            assert window.focusWidget() is expected
            assert frame_rect(window) is None
    # They do not open the pages.
    assert clicks == [[], [], [], [], []]
    assert window.pages.currentWidget() is window.options
    assert window.navigation.widget(window.navigation.current) is options
    # A held key goes on.
    hold(window, Qt.Key.Key_Up)
    assert window.focusWidget() is records
    hold(window, Qt.Key.Key_Down)
    assert window.focusWidget() is texts


def test_arrow_keys_do_not_show_the_frame_elsewhere(main_window):
    window = main_window
    button = window.options.categories.add_button
    tab_to(window, button)
    place = button.mapTo(window, button.rect().center())
    QTest.mouseClick(window.windowHandle(), RIGHT, NO_MODIFIER, place)
    update()
    assert window.focusWidget() is button
    assert frame_rect(window) is None
    # Qt moves the focus from a button with them.
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
        press(window, key)
        assert window.focusWidget() not in page_names(window)
        assert frame_rect(window) is None


def test_tab_goes_to_the_page_name_that_had_the_focus_last(main_window):
    window = main_window
    _, options, timing, floating, _ = page_names(window)
    first = window.options.categories.add_button
    press(window, Qt.Key.Key_Down)
    assert window.focusWidget() is timing
    for _ in range(2):
        press(window, Qt.Key.Key_Tab)
        assert window.focusWidget() is first
        press(window, Qt.Key.Key_Backtab, SHIFT)
        assert window.focusWidget() is timing
    # Also if the app moved it.
    floating.setFocus()
    update()
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is first
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() is floating
    # Until a page is opened while the focus is elsewhere.
    press(window, Qt.Key.Key_Tab)
    click_name(window, "timing")
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() is timing


@pytest.mark.parametrize("maximized", [False, True])
def test_frame_is_shown_after_the_window_was_opened_again(main_window, maximized):
    window = main_window
    if maximized:
        window.showMaximized()
        update()
    press(window, Qt.Key.Key_Tab)
    window.close()
    update()
    window.open()
    update()
    click_at(window, empty_place(window))
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) == around(window.focusWidget(), window)
    item = window.navigation.widget("timing")
    arrow_to(window, item)
    hold(window, Qt.Key.Key_Return)
    assert window.pages.currentWidget() is window.timing


def test_window_can_be_deleted_while_the_frame_is_shown(app, settings, errors):
    window = MainWindow(settings, lambda limit: [])
    window.open()
    update()
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) is not None
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    update()
    assert errors == []


def click_on(window, widget):
    click_at(window, widget.mapTo(window, widget.rect().center()))


def test_frame_is_shown_again_after_the_editor_it_was_in_was_closed(opened, errors):
    record = Record(1, "1", Source.AUTO, "A", "", "2026-12-03", 1, 2, 1)
    window = opened([record], lambda *args: None)
    page = window.records
    click_on(window, page.rows[0].edit)
    wait_for_new_click()
    editor = page.editor
    # Qt puts the frame into what scrolls around the button, and leaves it
    # there when the mouse hides it.
    tab_to(window, editor.category_buttons[0])
    assert frame_rect(window) == around(editor.category_buttons[0], window)
    click_on(window, editor.cancel_button)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    update()
    assert page.editor is None
    assert frame_rect(window) is None
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) == around(window.focusWidget(), window)
    assert errors == []


def test_frame_made_while_the_window_is_hidden_is_not_shown_with_it(app, settings):
    window = MainWindow(settings, lambda limit: [])
    # Made when the focus changes anywhere, also in the floating window
    # before this one is opened.
    frame = window.keyboard.frame
    assert not frame.isVisible()
    window.open()
    update()
    assert frame_rect(window) is None
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    # Not left behind as a window of its own.
    assert not isValid(frame)
