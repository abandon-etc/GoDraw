import pytest
from PySide6.QtCore import (
    QElapsedTimer,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QSize,
    Qt,
)
from PySide6.QtGui import QContextMenuEvent, QEnterEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication

from godraw import floating_window
from godraw.floating_window import (
    BAR_SIZE,
    HOVER_DELAY_MS,
    LEAVE_DELAY_MS,
    PANEL_SIZE,
    wants_animations,
)
from godraw.geometry import RESIZE_MARGIN, resized
from godraw.sections import SECTIONS, Sections
from godraw.strings import STRINGS
from godraw.theme import use_style
from helpers import click_at, send_mouse

OUTSIDE = QPoint(-5000, -5000)
LEFT, RIGHT = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
TOP, BOTTOM = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
EDGES_AND_CORNERS = [LEFT, RIGHT, TOP, BOTTOM] + [
    LEFT | TOP,
    RIGHT | TOP,
    LEFT | BOTTOM,
    RIGHT | BOTTOM,
]
# From the upper left corner of the window: inside of the bar, and on the
# title of the panel that opens there.
ON_TITLE = QPoint(20, 20)
# On the empty part of the title bar, right of where the bar is.
BESIDE_BAR = QPoint(300, 20)
PRESS = QEvent.Type.MouseButtonPress
DOUBLE_CLICK = QEvent.Type.MouseButtonDblClick
MOVE = QEvent.Type.MouseMove
RELEASE = QEvent.Type.MouseButtonRelease


class Pointer:
    """A fake pointer, because tests must not move the real one."""

    def __init__(self, window):
        self.window = window
        self.position = OUTSIDE

    def enter(self, offset=ON_TITLE):
        self.position = self.window.geometry().topLeft() + offset
        self.send_enter()

    def enter_edge(self, depth=2, edges=RIGHT):
        """Enter on the given edges, this far inside of the window."""
        window = self.window.geometry()
        self.position = window.center()
        if edges & LEFT:
            self.position.setX(window.left() + depth)
        if edges & RIGHT:
            self.position.setX(window.right() - depth)
        if edges & TOP:
            self.position.setY(window.top() + depth)
        if edges & BOTTOM:
            self.position.setY(window.bottom() - depth)
        self.send_enter()

    def send_enter(self):
        local = QPointF(self.window.mapFromGlobal(self.position))
        event = QEnterEvent(local, local, QPointF(self.position))
        QApplication.sendEvent(self.window, event)

    def leave(self):
        self.position = OUTSIDE
        QApplication.sendEvent(self.window, QEvent(QEvent.Type.Leave))

    def hover(self):
        self.enter()
        QTest.qWait(HOVER_DELAY_MS + 150)

    def leave_and_wait(self):
        self.leave()
        wait_to_collapse()

    def target(self):
        """Return the widget that would really receive a click."""
        return (
            self.window.childAt(self.window.mapFromGlobal(self.position))
            or self.window
        )

    def click(self, press=PRESS):
        target = self.target()
        send_mouse(target, press, self.position)
        send_mouse(target, RELEASE, self.position)

    def double_click(self):
        """Click twice, as Qt reports it. The first click can change what is
        under the pointer for the second one."""
        self.click()
        self.click(DOUBLE_CLICK)

    def move_to(self, widget):
        self.position = widget.mapToGlobal(widget.rect().center())
        send_mouse(self.target(), MOVE, self.position, Qt.MouseButton.NoButton)

    def move_by(self, offset):
        self.position = self.position + offset
        send_mouse(self.target(), MOVE, self.position, Qt.MouseButton.NoButton)

    def is_over(self, widget):
        return widget.rect().contains(widget.mapFromGlobal(self.position))


def wait_to_collapse():
    QTest.qWait(2 * LEAVE_DELAY_MS + 150)


def wait_for_double_click():
    QTest.qWait(QApplication.doubleClickInterval() + 100)


def wait_until(done, timeout=3000):
    """Wait until done() is true, and return whether it became true."""
    timer = QElapsedTimer()
    timer.start()
    while not done():
        if timer.hasExpired(timeout):
            return False
        QTest.qWait(5)
    return True


def on_title_bar(window, position):
    header = window.panel.header.geometry()
    return header.contains(window.panel.mapFromGlobal(position))


@pytest.fixture
def pointer(window, monkeypatch):
    pointer = Pointer(window)
    monkeypatch.setattr(
        type(window), "cursor_position", lambda self: pointer.position
    )
    return pointer


@pytest.fixture
def bar(window, pointer):
    """Collapse the window and return the geometry of the bar."""
    window.toggle()
    assert window.size() == BAR_SIZE
    return window.geometry()


def test_hovering_the_bar_expands_it_until_the_pointer_leaves(window, pointer, bar):
    for _ in range(2):
        pointer.hover()
        assert window.panel.isVisible()
        assert window.size() == PANEL_SIZE
        wait_to_collapse()
        assert window.panel.isVisible()
        pointer.leave_and_wait()
        assert window.bar.isVisible()
        assert window.geometry() == bar


def test_the_bar_only_expands_after_hovering_for_its_delay(window, pointer, bar):
    assert HOVER_DELAY_MS == 400
    hovered = QElapsedTimer()
    hovered.start()
    pointer.enter()
    assert wait_until(window.panel.isVisible)
    # Not exactly: the timers of Qt can be up to 5 % early.
    assert hovered.elapsed() >= 0.9 * HOVER_DELAY_MS


def test_passing_over_the_bar_does_not_expand_it(window, pointer, bar):
    pointer.enter()
    QTest.qWait(HOVER_DELAY_MS // 3)
    pointer.leave()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar


def test_leaving_without_a_leave_event_does_not_expand_the_bar(window, pointer, bar):
    pointer.enter()
    pointer.position = OUTSIDE
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar


def test_clicking_the_bar_expands_it_at_once_and_keeps_it_expanded(
    window, pointer, bar
):
    pointer.enter()
    pointer.click()
    assert window.panel.isVisible()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    # Hovering did not open it, also not after the click.
    QTest.qWait(HOVER_DELAY_MS + 150)
    pointer.leave_and_wait()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)


@pytest.mark.parametrize("edges", EDGES_AND_CORNERS)
def test_clicking_an_edge_of_the_bar_expands_it_and_keeps_it_expanded(
    window, pointer, bar, edges
):
    pointer.enter_edge(edges=edges)
    pointer.click()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    pointer.leave_and_wait()
    assert window.panel.isVisible()


def test_clicking_the_bar_after_it_collapsed_by_itself_keeps_it_expanded(
    window, pointer, bar
):
    pointer.hover()
    pointer.leave_and_wait()
    assert window.geometry() == bar
    pointer.enter()
    pointer.click()
    assert window.panel.isVisible()
    pointer.leave_and_wait()
    assert window.panel.isVisible()


@pytest.mark.parametrize("offset", [ON_TITLE, BESIDE_BAR], ids=["title", "empty"])
def test_clicking_the_title_bar_keeps_a_temporary_panel_expanded(
    window, pointer, bar, offset
):
    pointer.hover()
    panel = window.geometry()
    pointer.position = panel.topLeft() + offset
    assert on_title_bar(window, pointer.position)
    pointer.click()
    assert window.geometry() == panel
    pointer.leave_and_wait()
    assert window.geometry() == panel
    # Now that it stays expanded, the next click there collapses it at once.
    pointer.enter(offset)
    pointer.click()
    assert window.geometry() == bar


# Places in the panel that are neither a button nor on the title bar.
BLANK = {
    "label": lambda window: window.panel.status.mapToGlobal(QPoint(5, 5)),
    "card": lambda window: window.panel.auto_card.mapToGlobal(QPoint(3, 3)),
    "under the title bar": lambda window: window.geometry().topLeft() + QPoint(20, 33),
    "bottom": lambda window: window.geometry().bottomRight() - QPoint(20, 20),
}


@pytest.mark.parametrize("temporary", [False, True])
def test_clicking_blank_space_of_the_panel_changes_nothing(
    window, pointer, bar, temporary
):
    pointer.enter()
    if temporary:
        QTest.qWait(HOVER_DELAY_MS + 150)
    else:
        pointer.click()
    panel = window.geometry()
    assert panel.size() == PANEL_SIZE
    for name, place in BLANK.items():
        pointer.position = place(window)
        assert not on_title_bar(window, pointer.position), name
        assert not isinstance(pointer.target(), QAbstractButton), name
        pointer.click()
        assert window.geometry() == panel, name
    # Also not later, like a click that waits for a second one.
    wait_for_double_click()
    assert window.geometry() == panel
    # It still collapses by itself, or stays expanded, as before the clicks.
    pointer.leave_and_wait()
    assert window.geometry() == (bar if temporary else panel)


def title_bar(window):
    """Return where the title bar of the panel is on the screen."""
    header = window.panel.header.geometry()
    return QRect(window.panel.mapToGlobal(header.topLeft()), header.size())


@pytest.mark.parametrize("corner", [QRect.topLeft, QRect.bottomLeft])
def test_the_title_bar_is_the_row_of_the_title_up_to_its_corners(
    window, pointer, corner
):
    panel = window.geometry()
    area = title_bar(window)
    assert area.height() < 40 and area.width() > PANEL_SIZE.width() - 20
    # Just outside of it, which is not an edge of the window either.
    step = QPoint(0, -1 if corner == QRect.topLeft else 1)
    pointer.position = corner(area) + step
    if corner == QRect.bottomLeft:
        pointer.click()
        assert window.geometry() == panel
    pointer.position = corner(area)
    assert pointer.target() is window.panel
    pointer.click()
    assert window.size() == BAR_SIZE


def test_the_press_decides_whether_a_click_is_on_the_title_bar(window, pointer):
    panel = window.geometry()
    inside = title_bar(window).bottomLeft() + QPoint(40, 0)
    below = inside + QPoint(0, 2)
    assert 2 < QApplication.startDragDistance()
    send_mouse(window, PRESS, below)
    send_mouse(window, RELEASE, inside)
    assert window.geometry() == panel
    send_mouse(window, PRESS, inside)
    send_mouse(window, RELEASE, below)
    assert window.size() == BAR_SIZE


# The second click of a double click does not count, so that a double click
# does what one click does. Otherwise, it would undo the first one, which
# puts the title bar under the pointer, or the bar.


def test_a_double_click_on_the_bar_keeps_it_expanded(window, pointer, bar):
    pointer.enter()
    pointer.double_click()
    # The second click was on the title bar of the panel.
    assert on_title_bar(window, pointer.position)
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    pointer.leave_and_wait()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    # A later click counts again.
    pointer.enter()
    pointer.click()
    assert window.geometry() == bar
    # But not a third one right away: it is still one on the bar.
    pointer.double_click()
    pointer.click()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    wait_for_double_click()
    pointer.click()
    assert window.geometry() == bar


def test_a_double_click_under_the_title_bar_keeps_the_bar_expanded(
    window, pointer, bar
):
    """The lower edge of the bar is under the title bar of the panel."""
    pointer.enter_edge(edges=BOTTOM)
    pointer.click()
    assert not on_title_bar(window, pointer.position)
    pointer.click(DOUBLE_CLICK)
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    pointer.leave_and_wait()
    assert window.panel.isVisible()


def test_a_double_click_on_the_title_bar_collapses_the_panel(window, pointer):
    pointer.enter()
    pointer.double_click()
    # The second click was on the bar, where the panel collapsed to.
    assert window.size() == BAR_SIZE
    assert window.geometry().contains(pointer.position)
    # And the pointer has to leave before hovering expands it again.
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.size() == BAR_SIZE


def test_a_double_click_on_the_title_bar_keeps_a_temporary_panel_expanded(
    window, pointer, bar
):
    pointer.hover()
    panel = window.geometry()
    pointer.double_click()
    assert window.geometry() == panel
    pointer.leave_and_wait()
    assert window.geometry() == panel


def test_the_second_press_of_a_double_click_can_still_drag(window, pointer, bar):
    pointer.enter()
    pointer.click()
    panel = window.geometry()
    start = pointer.position
    end = start + QPoint(40, -30)
    target = pointer.target()
    send_mouse(target, DOUBLE_CLICK, start)
    send_mouse(target, MOVE, end)
    send_mouse(target, RELEASE, end)
    # Moving it is not a click on the title bar.
    assert window.geometry() == panel.translated(40, -30)
    assert window.panel.isVisible()


def test_panel_that_was_not_opened_by_hovering_stays_open(window, pointer):
    pointer.hover()
    pointer.leave_and_wait()
    assert window.panel.isVisible()


def test_collapsing_by_the_title_bar_blocks_hovering_until_the_pointer_has_left(
    window, pointer
):
    pointer.enter()
    pointer.click()
    assert window.size() == BAR_SIZE
    assert window.geometry().contains(pointer.position)
    # Qt may send another enter event because the content changed.
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.size() == BAR_SIZE

    pointer.leave()
    pointer.hover()
    assert window.panel.isVisible()


def test_collapsing_away_from_the_pointer_does_not_block_hovering(window, pointer):
    pointer.enter(BESIDE_BAR)
    pointer.click()
    assert window.size() == BAR_SIZE
    assert not window.geometry().contains(pointer.position)
    pointer.hover()
    assert window.panel.isVisible()


def test_a_brief_exit_does_not_collapse_the_panel(window, pointer, bar):
    pointer.hover()
    for _ in range(4):
        pointer.leave()
        QTest.qWait(LEAVE_DELAY_MS // 3)
        pointer.enter()
        QTest.qWait(LEAVE_DELAY_MS)
        assert window.panel.isVisible()


def test_panel_stays_open_while_the_menu_is_open(window, pointer, bar):
    pointer.hover()
    window.menu.exec(pointer.position)
    assert window.menu.isVisible()
    pointer.leave_and_wait()
    assert window.panel.isVisible()
    window.menu.close()
    wait_to_collapse()
    assert window.geometry() == bar


def test_panel_stays_expanded_while_kept(window, pointer, bar):
    """For example while the editor of a recent record is open beside it."""
    pointer.hover()
    window.keep_expanded(True)
    pointer.leave_and_wait()
    assert window.panel.isVisible()
    # Released with the pointer inside, it stays until the pointer leaves.
    pointer.enter()
    window.keep_expanded(False)
    wait_to_collapse()
    assert window.panel.isVisible()
    window.keep_expanded(True)
    pointer.leave_and_wait()
    assert window.panel.isVisible()
    window.keep_expanded(False)
    wait_to_collapse()
    assert window.geometry() == bar


def test_the_menu_button_does_not_keep_a_temporary_panel_expanded(
    window, pointer, bar
):
    """It is on the title bar, but a click on it is not one on the title bar."""
    pointer.hover()
    pointer.move_to(window.panel.menu_button)
    assert on_title_bar(window, pointer.position)
    pointer.click()
    assert window.menu.isVisible()
    window.menu.close()
    pointer.leave_and_wait()
    assert window.geometry() == bar


# The pin button of the title bar shows whether the panel stays expanded, and
# a click on it does what a click on the title bar does.


def pinned(window):
    """Return whether the pin button is on. It says what a click would do."""
    button = window.panel.pin_button
    assert button.isVisible()
    key = "panel.collapse" if button.isChecked() else "panel.pin"
    assert button.toolTip() == button.accessibleName() == STRINGS[key]
    return button.isChecked()


def test_the_pin_button_keeps_a_temporary_panel_expanded(window, pointer, bar):
    pointer.hover()
    panel = window.geometry()
    assert not pinned(window)
    pointer.move_to(window.panel.pin_button)
    assert on_title_bar(window, pointer.position)
    pointer.click()
    assert pinned(window)
    assert window.geometry() == panel
    pointer.leave_and_wait()
    assert window.geometry() == panel
    assert pinned(window)
    assert not window.pointer_timer.isActive()


def test_the_pin_button_collapses_a_panel_that_stays_expanded(window, pointer):
    assert pinned(window)
    panel = window.geometry()
    pointer.move_to(window.panel.pin_button)
    pointer.click()
    # At once, to where a click on the title bar collapses it.
    assert window.geometry() == QRect(panel.topLeft(), BAR_SIZE)
    assert window.bar.isVisible() and window.panel.isHidden()
    # The bar is not under the pointer, so it can be hovered at once.
    assert not window.geometry().contains(pointer.position)
    pointer.hover()
    assert not pinned(window)


def test_the_pin_button_shows_how_the_panel_was_expanded(window, pointer, bar):
    panel = QRect(bar.topLeft(), PANEL_SIZE)
    # By hovering, and then kept expanded by a click on the title bar.
    pointer.hover()
    assert not pinned(window)
    assert on_title_bar(window, pointer.position)
    pointer.click()
    assert pinned(window)
    # A click right after it would be its second one, which does not count.
    wait_for_double_click()
    pointer.click()
    assert window.geometry() == bar
    # By a click on the bar.
    pointer.click()
    assert window.geometry() == panel
    assert pinned(window)
    # Like the menu of the tray does.
    window.toggle()
    window.toggle()
    assert window.geometry() == panel
    assert pinned(window)
    window.toggle()
    # By hovering again, also after it collapsed by itself.
    pointer.leave()
    for _ in range(2):
        pointer.hover()
        assert not pinned(window)
        pointer.leave_and_wait()
        assert window.geometry() == bar
    pointer.enter()
    pointer.click()
    assert pinned(window)


def test_a_double_click_on_the_pin_button_keeps_a_temporary_panel_expanded(
    window, pointer, bar
):
    pointer.hover()
    panel = window.geometry()
    pointer.move_to(window.panel.pin_button)
    pointer.double_click()
    assert pinned(window)
    assert window.geometry() == panel
    # Also not a third click, or one that is not a double click for Qt.
    pointer.click()
    assert window.geometry() == panel
    pointer.leave_and_wait()
    assert window.geometry() == panel
    # A later click counts again.
    wait_for_double_click()
    pointer.move_to(window.panel.pin_button)
    pointer.click()
    assert window.geometry() == bar


@pytest.fixture
def under_the_pin_button(window, pointer, bar, monkeypatch):
    """Point at a bar at the right edge of the screen, where the pin button
    is once the panel opens."""
    area = QRect(0, 0, 1920, 1032)
    monkeypatch.setattr(type(window), "available_area", lambda self: area)
    window.move(area.right() + 1 - BAR_SIZE.width(), 200)
    bar = window.geometry()
    window.toggle()
    button = window.panel.pin_button
    pointer.position = button.mapToGlobal(button.rect().center())
    window.toggle()
    assert window.geometry() == bar
    assert bar.contains(pointer.position)
    pointer.send_enter()
    return bar


def test_a_double_click_on_the_bar_does_not_reach_the_pin_button(
    window, pointer, under_the_pin_button
):
    pointer.click()
    assert pointer.is_over(window.panel.pin_button)
    pointer.click(DOUBLE_CLICK)
    assert window.panel.isVisible()
    assert pinned(window)
    # Also not one that is not a double click for Qt.
    pointer.click()
    assert window.panel.isVisible()
    wait_for_double_click()
    pointer.click()
    assert window.geometry() == under_the_pin_button


def test_a_double_click_on_the_pin_button_collapses_the_panel(
    window, pointer, under_the_pin_button
):
    pointer.click()
    wait_for_double_click()
    assert pointer.target() is window.panel.pin_button
    pointer.double_click()
    # The second click was on the bar, where the panel collapsed to.
    assert window.geometry() == under_the_pin_button
    # And the pointer has to leave before hovering expands it again.
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == under_the_pin_button


def test_bar_does_not_expand_under_an_open_menu(window, pointer, bar):
    pointer.enter()
    window.menu.exec(pointer.position)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar
    window.menu.close()


# Expanding by hovering can be turned off, for example for a pen that passes
# over the bar while drawing. Then only a click expands the bar.


def test_hovering_does_not_expand_the_bar_while_that_is_turned_off(
    window, pointer, bar
):
    panel = QRect(bar.topLeft(), PANEL_SIZE)
    window.set_hover_expand(False)
    pointer.hover()
    assert window.geometry() == bar
    # A click on the bar, and one on the title bar, do what they did before.
    pointer.click()
    assert window.geometry() == panel
    assert pinned(window)
    pointer.leave_and_wait()
    assert window.geometry() == panel
    pointer.enter()
    pointer.click()
    assert window.geometry() == bar
    # Also not once the pointer has left and come back.
    pointer.leave()
    pointer.hover()
    assert window.geometry() == bar
    # The menu of the tray, the pin button and dragging are as before too.
    window.toggle()
    assert window.geometry() == panel
    pointer.move_to(window.panel.pin_button)
    pointer.click()
    assert window.geometry() == bar
    start = bar.center()
    drag(pointer, start, start + QPoint(40, -30))
    release(pointer)
    assert window.geometry() == bar.translated(40, -30)


def test_turning_hovering_off_stops_a_hover_that_has_started(window, pointer, bar):
    pointer.enter()
    QTest.qWait(HOVER_DELAY_MS // 3)
    window.set_hover_expand(False)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar


def test_hover_goes_on_when_hovering_is_set_to_on_again(window, pointer, bar):
    """The app sets it whenever any setting changes."""
    pointer.enter()
    QTest.qWait(HOVER_DELAY_MS // 4)
    window.set_hover_expand(True)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.panel.isVisible()


def test_hover_that_was_stopped_does_not_come_back_when_it_is_turned_on(
    window, pointer, bar
):
    pointer.enter()
    QTest.qWait(HOVER_DELAY_MS // 4)
    window.set_hover_expand(False)
    window.set_hover_expand(True)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar


def test_turning_hovering_off_leaves_a_temporary_panel_as_it_is(window, pointer, bar):
    pointer.hover()
    assert not pinned(window)
    window.set_hover_expand(False)
    wait_to_collapse()
    assert window.panel.isVisible()
    assert not pinned(window)
    # It still collapses when the pointer leaves, and then stays collapsed.
    pointer.leave_and_wait()
    assert window.geometry() == bar
    pointer.hover()
    assert window.geometry() == bar


def test_hovering_works_again_at_the_next_enter_after_it_is_turned_on(
    window, pointer, bar
):
    window.set_hover_expand(False)
    pointer.enter()
    window.set_hover_expand(True)
    # The pointer came while it was off, so nothing waits for it.
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar
    pointer.leave()
    pointer.hover()
    assert window.panel.isVisible()
    assert not pinned(window)
    pointer.leave_and_wait()
    assert window.geometry() == bar


# Dragging a temporary panel collapses it at once, and moves the bar instead.


def drag(pointer, start, *points, target=None):
    """Press at start and move through the points, without releasing."""
    send_mouse(target or pointer.window, PRESS, start)
    drag_on(pointer, *points, target=target)


def drag_on(pointer, *points, target=None):
    for point in points:
        pointer.position = point
        send_mouse(target or pointer.window, MOVE, point)


def release(pointer, target=None):
    send_mouse(target or pointer.window, RELEASE, pointer.position)


def test_dragging_a_temporary_panel_collapses_it_and_moves_the_bar(
    window, pointer, bar
):
    pointer.hover()
    panel = window.geometry()
    start = pointer.position
    assert on_title_bar(window, start)
    # Not before the pointer has moved far enough to drag.
    drag(pointer, start, start + QPoint(QApplication.startDragDistance() - 1, 0))
    assert window.geometry() == panel
    assert window.panel.isVisible()
    drag_on(pointer, start + QPoint(40, -30))
    # At once, and the bar is held where the panel was pressed.
    assert window.bar.isVisible() and window.panel.isHidden()
    assert window.geometry() == bar.translated(40, -30)
    assert window.bar_position() == bar.translated(40, -30).topLeft()
    drag_on(pointer, start + QPoint(-60, 90))
    assert window.geometry() == bar.translated(-60, 90)
    release(pointer)
    assert window.bar.isVisible() and window.panel.isHidden()
    assert window.geometry() == bar.translated(-60, 90)
    assert window.bar_position() == bar.translated(-60, 90).topLeft()
    # The hidden pin button is as after any other way of collapsing.
    assert window.panel.pin_button.isChecked()


def test_dragged_temporary_panel_that_stays_as_large_is_drawn_again(window, pointer):
    class Painted(QObject):
        area = QRect()

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                self.area |= event.region().boundingRect()
            return False

    # The bar and the panel look different in the own look.
    use_style("godraw")
    try:
        window.set_sizes(QSize(384, 640), QSize(384, 640))
        window.restyle()
        window.toggle()
        assert window.bar.isVisible()
        pointer.hover()
        assert window.panel.isVisible()
        painted = Painted()
        window.installEventFilter(painted)
        for _ in range(10):
            QApplication.processEvents()
        painted.area = QRect()
        size = window.size()
        start = pointer.position
        drag(pointer, start, start + QPoint(40, -30))
        QApplication.processEvents()
        assert window.bar.isVisible() and window.size() == size
        assert painted.area == window.rect()
        release(pointer)
        window.removeEventFilter(painted)
    finally:
        use_style("windows")


def test_pointer_is_an_arrow_while_a_temporary_panel_is_dragged_as_the_bar(
    window, pointer
):
    window.toggle()
    pointer.hover()
    assert window.panel.isVisible()
    # As after the pointer came in over an edge of the panel. The bar leaves
    # how the pointer looks to the window.
    window.setCursor(Qt.CursorShape.SizeHorCursor)
    start = pointer.position
    drag(pointer, start, start + QPoint(40, -30))
    assert window.bar.isVisible()
    assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
    release(pointer)


# Where a temporary panel is pressed, and where the bar is then held, both
# from their upper left corners.
HELD = {
    "title": (ON_TITLE, QPoint(20, 20)),
    "beside the bar": (BESIDE_BAR, QPoint(186, 20)),
    "under the title bar": (QPoint(20, 33), QPoint(20, 32)),
    "bottom": (QPoint(363, 619), QPoint(186, 32)),
}


@pytest.mark.parametrize("pressed, held", HELD.values(), ids=HELD.keys())
def test_bar_of_a_dragged_temporary_panel_is_under_the_pointer(
    window, pointer, bar, pressed, held
):
    pointer.hover()
    start = window.geometry().topLeft() + pressed
    end = start + QPoint(-70, -100)
    drag(pointer, start, end)
    assert window.geometry() == QRect(end - held, BAR_SIZE)
    # Not on an edge of the bar, which would resize it.
    assert inner(window.geometry()).contains(end)
    further = end + QPoint(25, 45)
    drag_on(pointer, further)
    assert window.geometry() == QRect(further - held, BAR_SIZE)
    release(pointer)
    assert window.geometry() == QRect(further - held, BAR_SIZE)
    assert window.bar.isVisible()


class Places(QObject):
    """Where a window is each time it is moved or resized."""

    def __init__(self, window):
        super().__init__()
        self.seen = []
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self.seen.append(watched.geometry())
        return False


def test_bar_of_a_dragged_temporary_panel_is_never_where_the_panel_was(
    window, pointer, bar
):
    pointer.hover()
    start = window.geometry().bottomRight() - QPoint(20, 20)
    end = start + QPoint(-70, -100)
    send_mouse(window, PRESS, start)
    places = Places(window)
    drag_on(pointer, end)
    # Not even for a moment, which would show as a jump.
    assert places.seen
    assert all(place == QRect(end - QPoint(186, 32), BAR_SIZE) for place in places.seen)


def test_larger_bar_of_a_dragged_temporary_panel_is_held_further_inside(
    window, pointer, bar
):
    edge = QPoint(bar.right() - 2, bar.center().y())
    drag(pointer, edge, edge + QPoint(50, 0))
    release(pointer)
    assert window.size().toTuple() == (250, 40)
    pointer.leave()
    pointer.hover()
    start = window.geometry().topLeft() + BESIDE_BAR
    end = start + QPoint(40, 60)
    drag(pointer, start, end)
    assert window.geometry() == QRect(end - QPoint(236, 20), QSize(250, 40))


def test_dragged_temporary_panel_snaps_as_a_bar_when_it_is_released(
    window, pointer, bar
):
    pointer.hover()
    start = pointer.position
    left = window.available_area().left()
    end = start + QPoint(left + 20 - bar.left(), 50)
    drag(pointer, start, end)
    assert window.geometry() == QRect(QPoint(left + 20, bar.top() + 50), BAR_SIZE)
    release(pointer)
    assert window.geometry() == QRect(QPoint(left, bar.top() + 50), BAR_SIZE)
    assert window.bar_position() == QPoint(left, bar.top() + 50)


def test_bar_of_a_dragged_temporary_panel_only_expands_after_the_pointer_left(
    window, pointer, bar
):
    pointer.hover()
    start = pointer.position
    drag(pointer, start, start + QPoint(40, -30))
    release(pointer)
    dropped = bar.translated(40, -30)
    panel = QRect(dropped.topLeft(), PANEL_SIZE)
    assert dropped.contains(pointer.position)
    # Qt may send another enter event because the content changed.
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == dropped
    # The panel is no longer temporary, so nothing waits for the pointer to
    # leave either.
    pointer.leave_and_wait()
    assert window.geometry() == dropped
    assert not window.pointer_timer.isActive()
    # From then on, the bar works as before, where it is now.
    pointer.hover()
    assert window.geometry() == panel
    assert not pinned(window)
    pointer.leave_and_wait()
    assert window.geometry() == dropped
    pointer.enter()
    pointer.click()
    assert window.geometry() == panel
    assert pinned(window)
    assert window.bar_position() == dropped.topLeft()
    pointer.leave_and_wait()
    assert window.geometry() == panel
    pointer.enter()
    pointer.click()
    assert window.geometry() == dropped


@pytest.mark.parametrize("temporary", [False, True])
def test_enter_event_during_a_short_drag_does_not_expand_the_bar_afterwards(
    window, pointer, bar, temporary
):
    """Qt can send one when the bar takes the place of the panel, or when
    the bar is moved under the pointer."""
    if temporary:
        pointer.hover()
    else:
        pointer.enter()
    start = pointer.position
    drag(pointer, start, start + QPoint(40, -30))
    assert window.geometry() == bar.translated(40, -30)
    pointer.send_enter()
    # Sooner than hovering takes.
    release(pointer)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar.translated(40, -30)
    # And it works again once the pointer has left.
    pointer.leave()
    pointer.hover()
    assert window.panel.isVisible()


def test_temporary_panel_that_opened_leftward_is_dragged_as_a_bar(
    window, pointer, bar, monkeypatch
):
    area = QRect(0, 0, 1920, 1032)
    monkeypatch.setattr(type(window), "available_area", lambda self: area)
    window.move(area.right() + 1 - BAR_SIZE.width(), 300)
    pointer.hover()
    panel = window.geometry()
    assert panel.right() == area.right() and panel.size() == PANEL_SIZE
    start = pointer.position
    assert (start - panel.topLeft()).x() > BAR_SIZE.width()
    end = start + QPoint(-400, 50)
    drag(pointer, start, end)
    release(pointer)
    # The pointer is too far from the left side of the panel, so it holds
    # the bar near its right end.
    dropped = QRect(end - QPoint(186, 20), BAR_SIZE)
    assert window.geometry() == dropped
    assert window.bar_position() == dropped.topLeft()
    # It is no longer at the edge of the screen, so it opens rightward.
    pointer.leave()
    pointer.hover()
    assert window.geometry() == QRect(dropped.topLeft(), PANEL_SIZE)
    pointer.leave_and_wait()
    assert window.geometry() == dropped


@pytest.mark.parametrize(
    "offset, stays", [(ON_TITLE, True), (QPoint(20, 33), False)], ids=["title", "blank"]
)
def test_moving_a_temporary_panel_too_little_to_drag_it_is_a_click(
    window, pointer, bar, offset, stays
):
    pointer.hover()
    panel = window.geometry()
    start = panel.topLeft() + offset
    assert on_title_bar(window, start) is stays
    drag(pointer, start, start + QPoint(QApplication.startDragDistance() - 1, 0))
    release(pointer)
    assert window.geometry() == panel
    assert pinned(window) is stays
    pointer.leave_and_wait()
    assert window.geometry() == (panel if stays else bar)


def test_panel_that_was_kept_expanded_is_still_moved_by_dragging_it(
    window, pointer, bar
):
    pointer.hover()
    pointer.click()
    assert pinned(window)
    panel = window.geometry()
    start = pointer.position
    drag(pointer, start, start + QPoint(40, -30))
    assert window.geometry() == panel.translated(40, -30)
    release(pointer)
    assert window.geometry() == panel.translated(40, -30)
    assert pinned(window)
    pointer.leave_and_wait()
    assert window.geometry() == panel.translated(40, -30)
    assert window.bar_position() == bar.translated(40, -30).topLeft()


def test_dragging_a_card_of_a_temporary_panel_collapses_it_too(window, pointer, bar):
    """The card does not take the mouse, so the window gets what it is sent."""
    pointer.hover()
    card = window.panel.auto_card
    start = card.mapToGlobal(QPoint(3, 3))
    pressed = start - window.geometry().topLeft()
    assert 0 < pressed.x() < 186 and pressed.y() > BAR_SIZE.height()
    end = start + QPoint(40, -30)
    drag(pointer, start, end, target=card)
    release(pointer, target=card)
    assert window.bar.isVisible() and window.panel.isHidden()
    assert window.geometry() == QRect(end - QPoint(pressed.x(), 32), BAR_SIZE)


def test_drag_goes_on_after_what_was_pressed_in_the_temporary_panel_is_hidden(
    window, pointer, bar
):
    """Sent as Qt really does: to the label under the pointer, which is
    hidden when the panel collapses, until the button is released."""
    pointer.hover()
    start = window.panel.status.mapToGlobal(QPoint(5, 5))
    pressed = start - window.geometry().topLeft()
    assert 0 < pressed.x() < 186 and pressed.y() > BAR_SIZE.height()
    held = QPoint(pressed.x(), 32)
    handle = window.windowHandle()
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    # The pointer has to get there first, or the window itself is pressed.
    pointer.position = start
    QTest.mouseMove(handle, window.mapFromGlobal(start))
    assert pointer.target() is window.panel.status
    QTest.mousePress(handle, left, none, window.mapFromGlobal(start))
    try:
        for step in (QPoint(40, -30), QPoint(-60, 90)):
            pointer.position = start + step
            QTest.mouseMove(handle, window.mapFromGlobal(pointer.position))
            QApplication.processEvents()
            assert window.bar.isVisible() and window.panel.isHidden()
            assert window.geometry() == QRect(pointer.position - held, BAR_SIZE)
    finally:
        # Also if it failed, or the button would stay down for other tests.
        place = window.mapFromGlobal(pointer.position)
        QTest.mouseRelease(handle, left, none, place)
    QApplication.processEvents()
    assert window.geometry() == QRect(pointer.position - held, BAR_SIZE)
    # Released on the bar, which is not a click on it.
    wait_for_double_click()
    assert window.bar.isVisible()


def expand_with_records(window, pointer, temporary):
    """Expand the bar, by hovering or by a click, with records at the top of
    the panel, and return what is clicked of them."""
    panel = window.panel
    panel.set_sections(Sections(("records", *SECTIONS[:-1])))
    panel.set_records([("A", "11-28 18:30", "0:04:58")] * 2)
    clicked = []
    panel.record_clicked.connect(clicked.append)
    pointer.enter()
    if temporary:
        QTest.qWait(HOVER_DELAY_MS + 150)
    else:
        pointer.click()
    assert window.size() == PANEL_SIZE
    # So that the click is not left to the bar.
    pointer.move_to(panel.record_cards[1])
    assert panel.record_cards[1].isAncestorOf(pointer.target())
    return clicked


@pytest.mark.parametrize("temporary", [False, True])
def test_a_click_on_a_recent_record_does_nothing_to_the_window(
    window, pointer, bar, temporary
):
    clicked = expand_with_records(window, pointer, temporary)
    panel = window.geometry()
    pointer.click()
    assert clicked == [1]
    assert window.geometry() == panel
    assert pinned(window) is not temporary
    # Also not later, like a click that waits for a second one.
    wait_for_double_click()
    assert window.geometry() == panel
    pointer.leave_and_wait()
    assert window.geometry() == (bar if temporary else panel)
    assert clicked == [1]


@pytest.mark.parametrize("temporary", [False, True])
def test_dragging_a_recent_record_moves_the_window_and_is_no_click(
    window, pointer, bar, temporary
):
    clicked = expand_with_records(window, pointer, temporary)
    panel = window.geometry()
    target = pointer.target()
    start = pointer.position
    pressed = start - panel.topLeft()
    drag(pointer, start, start + QPoint(40, -30), target=target)
    if temporary:
        assert window.bar.isVisible() and window.panel.isHidden()
        held = QPoint(min(pressed.x(), 186), min(pressed.y(), 32))
        assert window.geometry() == QRect(pointer.position - held, BAR_SIZE)
    else:
        assert window.geometry() == panel.translated(40, -30)
    # Back to where it was pressed, which is still no click.
    drag_on(pointer, start, target=target)
    release(pointer, target=target)
    assert clicked == []
    assert window.size() == (BAR_SIZE if temporary else PANEL_SIZE)
    if not temporary:
        assert pinned(window)


def test_panel_stays_open_while_it_is_resized(window, pointer, bar):
    pointer.hover()
    start = window.geometry().bottomRight() - QPoint(2, 2)
    end = start - QPoint(40, 60)
    send_mouse(window, PRESS, start)
    send_mouse(window, MOVE, end)
    pointer.leave_and_wait()
    size = window.size()
    assert size.toTuple() == (PANEL_SIZE.width() - 40, PANEL_SIZE.height() - 60)
    send_mouse(window, RELEASE, end)
    wait_to_collapse()
    assert window.geometry() == bar

    pointer.hover()
    assert window.size() == size


def test_panel_stays_open_while_a_widget_inside_is_held(
    window, pointer, bar, monkeypatch
):
    pointer.hover()
    buttons = [Qt.MouseButton.LeftButton]
    monkeypatch.setattr(QApplication, "mouseButtons", lambda: buttons[0])
    pointer.leave_and_wait()
    assert window.panel.isVisible()
    buttons[0] = Qt.MouseButton.NoButton
    wait_to_collapse()
    assert window.geometry() == bar


def test_a_lost_release_does_not_keep_the_panel_open(window, pointer, bar):
    pointer.hover()
    send_mouse(window, PRESS, pointer.position)
    send_mouse(window, MOVE, pointer.position, Qt.MouseButton.NoButton)
    pointer.leave_and_wait()
    assert window.geometry() == bar


def test_pressing_the_bar_cancels_hovering_so_it_can_be_dragged(window, pointer, bar):
    pointer.enter()
    start = pointer.position
    end = start + QPoint(50, 40)
    send_mouse(window, PRESS, start)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.size() == BAR_SIZE
    send_mouse(window, MOVE, end)
    pointer.position = end
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.size() == BAR_SIZE
    send_mouse(window, RELEASE, end)
    # Dropping the bar under the pointer does not expand it either.
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar.translated(50, 40)


@pytest.mark.parametrize("x", [0, 1, 300, 1719, 1720])
@pytest.mark.parametrize("y", [0, 1, 400, 991, 992])
def test_expanded_panel_always_covers_the_bar(x, y):
    # Otherwise the pointer would end up outside and the window would flicker.
    area = QRect(0, 0, 1920, 1032)
    bar = QRect(QPoint(x, y), BAR_SIZE)
    assert area.contains(bar)
    assert resized(bar, PANEL_SIZE, area).contains(bar)


def test_the_bar_only_expands_once_the_pointer_is_not_on_an_edge(
    window, pointer, bar
):
    pointer.enter_edge(0)
    for depth in range(RESIZE_MARGIN):
        pointer.position = QPoint(bar.right() - depth, bar.center().y())
        QTest.qWait(HOVER_DELAY_MS + 50)
        assert window.geometry() == bar
    # It stays inside, so there is no new enter event.
    pointer.position -= QPoint(1, 0)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.panel.isVisible()
    pointer.leave_and_wait()
    assert window.geometry() == bar


@pytest.mark.parametrize("edges", EDGES_AND_CORNERS)
def test_leaving_from_an_edge_does_not_expand_the_bar(window, pointer, bar, edges):
    pointer.enter_edge(edges=edges)
    QTest.qWait(HOVER_DELAY_MS + 50)
    assert window.geometry() == bar
    pointer.leave()
    QTest.qWait(HOVER_DELAY_MS + 50)
    # There is nothing left to check, until it comes back.
    pointer.position = bar.center()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar


@pytest.mark.parametrize("early", [False, True])
def test_the_bar_does_not_expand_while_or_after_it_is_resized(
    window, pointer, bar, early
):
    pointer.enter_edge()
    if not early:
        QTest.qWait(HOVER_DELAY_MS + 50)
    start = pointer.position
    target = pointer.target()
    assert target is window
    send_mouse(target, PRESS, start)
    QTest.qWait(HOVER_DELAY_MS + 150)
    pointer.position = start + QPoint(50, 0)
    send_mouse(target, MOVE, pointer.position)
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    expected = bar.adjusted(0, 0, 50, 0)
    assert window.geometry() == expected
    send_mouse(target, RELEASE, pointer.position)
    # Also not in the middle, until the pointer has left.
    for position in (pointer.position, window.geometry().center()):
        pointer.position = position
        pointer.send_enter()
        QTest.qWait(HOVER_DELAY_MS + 150)
        assert window.geometry() == expected
    pointer.leave()
    pointer.hover()
    assert window.panel.isVisible()
    pointer.leave_and_wait()
    assert window.geometry() == expected


def test_hidden_window_does_not_expand(window, pointer, bar):
    pointer.enter_edge()
    QTest.qWait(HOVER_DELAY_MS + 50)
    window.hide()
    pointer.position = bar.center()
    QTest.qWait(HOVER_DELAY_MS + 150)
    window.show()
    assert window.geometry() == bar
    assert window.bar.isVisible()


@pytest.mark.parametrize("where", ["topLeft", "topRight", "bottomRight", "center"])
def test_hovering_a_large_bar_keeps_it_expanded(
    window, pointer, bar, monkeypatch, where
):
    area = QRect(0, 0, 1920, 1032)
    monkeypatch.setattr(type(window), "available_area", lambda self: area)
    start = QPoint(bar.right() - 2, bar.bottom() - 2)
    send_mouse(window, PRESS, start)
    send_mouse(window, MOVE, start + QPoint(400, 600))
    send_mouse(window, RELEASE, start + QPoint(400, 600))
    large = window.geometry()
    assert large.size().toTuple() == (600, 640)
    inside = large.adjusted(10, 10, -10, -10)
    pointer.position = getattr(inside, where)()
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.panel.isVisible()
    wait_to_collapse()
    assert window.panel.isVisible()
    pointer.leave_and_wait()
    assert window.geometry() == large


@pytest.fixture
def open_over_reset(window, pointer, bar, monkeypatch):
    """Point at a bar that opens with Reset under the pointer."""
    area = QRect(0, 0, 1920, 1032)
    monkeypatch.setattr(type(window), "available_area", lambda self: area)
    window.move(1720, 600)

    def enter():
        # Inside the bar, and over Reset once the panel opens.
        pointer.position = QPoint(1870, 628)
        pointer.send_enter()

    return enter


# The panel opens under the pointer, and not always with the empty part of
# its title bar there. So the next click is still one on the bar, until the
# pointer has moved as far as it takes to drag: no button gets that click.

# As far as it takes to drag, which is counted like this, and not as far.
FAR = QPoint(6, 4)
NEAR = QPoint(6, 3)


@pytest.fixture(params=["opens upward", "taller bar"])
def covered(request, window, pointer, bar):
    """Enter a bar that opens with a button under the pointer, and return
    that button and the list of its clicks."""
    assert FAR.manhattanLength() == QApplication.startDragDistance()
    if request.param == "opens upward":
        button = window.panel.reset_button
        request.getfixturevalue("open_over_reset")()
    else:
        # The lower part of the bar is over the first card of the panel.
        button = window.panel.auto_reset_button
        corner = bar.bottomRight() - QPoint(2, 2)
        drag(pointer, corner, corner + QPoint(184, 120))
        release(pointer)
        assert window.size().toTuple() == (384, 160)
        pointer.leave()
        window.toggle()
        place = button.mapToGlobal(button.rect().center())
        window.toggle()
        assert inner(window.geometry()).contains(place)
        pointer.position = place
        pointer.send_enter()
    clicks = []
    button.clicked.connect(lambda: clicks.append(True))
    return button, clicks


def test_click_right_after_hovering_keeps_the_panel_expanded_and_presses_nothing(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    assert pointer.is_over(button)
    assert not pinned(window)
    # The content of the panel does not take the mouse.
    assert pointer.target() is window
    pointer.click()
    assert clicks == []
    assert pinned(window)
    # That was a click on the bar, so another one right away would be its
    # second one. But not once the pointer has moved: no time has to pass.
    assert pointer.target() is window
    pointer.move_by(FAR)
    assert pointer.target() is button
    pointer.click()
    assert clicks == [True]
    pointer.leave_and_wait()
    assert window.panel.isVisible()


def test_qt_sends_the_click_right_after_hovering_to_the_window(
    window, pointer, covered
):
    """Here, Qt finds what is clicked, and not the pointer of the tests."""
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    place = window.mapFromGlobal(pointer.position)
    click_at(window, place)
    assert clicks == []
    assert pinned(window)
    wait_for_double_click()
    click_at(window, place)
    assert clicks == [True]


def test_buttons_of_a_temporary_panel_work_as_soon_as_the_pointer_has_moved(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    # At once: no time has to pass.
    pointer.move_by(FAR)
    assert pointer.is_over(button)
    pointer.click()
    assert clicks == [True]
    # Using a button does not keep the panel expanded.
    assert not pinned(window)
    pointer.leave_and_wait()
    assert window.bar.isVisible()


def test_moving_less_than_it_takes_to_drag_leaves_the_click_to_the_bar(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    pointer.move_by(NEAR)
    # Also once the pointer was checked, which is not only done when it moves.
    QTest.qWait(LEAVE_DELAY_MS)
    assert pointer.is_over(button)
    pointer.click()
    assert clicks == []
    assert pinned(window)


@pytest.mark.parametrize("checked", [True, False])
def test_pointer_that_moved_without_a_mouse_event_is_noticed(
    window, pointer, covered, checked
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    pointer.position = pointer.position + FAR
    if checked:
        QTest.qWait(LEAVE_DELAY_MS)
        assert pointer.target() is button
    else:
        # The window still gets this click, but it is not one on the bar.
        pointer.click()
        assert clicks == []
    pointer.click()
    assert clicks == [True]
    assert not pinned(window)


@pytest.mark.parametrize("name", ["pin_button", "menu_button"])
def test_click_right_after_hovering_does_not_reach_a_button_of_the_title_bar(
    window, pointer, under_the_pin_button, name
):
    button = getattr(window.panel, name)
    # The pointer has to leave, because the bar collapsed under it.
    pointer.leave()
    window.toggle()
    place = button.mapToGlobal(button.rect().center())
    window.toggle()
    assert inner(under_the_pin_button).contains(place)
    pointer.position = place
    pointer.send_enter()
    assert wait_until(window.panel.isVisible)
    assert pointer.is_over(button)
    assert not pinned(window)
    pointer.click()
    assert pinned(window)
    assert window.panel.isVisible()
    assert not window.menu.isVisible()
    # The next click is on the button, once it is not a second one.
    wait_for_double_click()
    pointer.click()
    if name == "menu_button":
        assert window.menu.isVisible()
        window.menu.close()
    else:
        assert window.geometry() == under_the_pin_button


def test_a_double_click_right_after_hovering_does_not_reach_a_button_of_the_panel(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    pointer.click()
    assert pinned(window)
    # Like after a click that expanded the bar, the second click is still
    # one on the bar, which does not count.
    assert pointer.target() is window
    pointer.click(DOUBLE_CLICK)
    assert clicks == []
    assert pinned(window)
    # Also not one that is not a double click for Qt.
    pointer.click()
    assert clicks == []
    wait_for_double_click()
    pointer.click()
    assert clicks == [True]


def test_a_double_click_right_after_hovering_does_not_reach_the_pin_button(
    window, pointer, under_the_pin_button
):
    button = window.panel.pin_button
    pointer.leave()
    window.toggle()
    place = button.mapToGlobal(button.rect().center())
    window.toggle()
    pointer.position = place
    pointer.send_enter()
    assert wait_until(window.panel.isVisible)
    assert pointer.is_over(button)
    pointer.click()
    pointer.click(DOUBLE_CLICK)
    # It stays expanded, and is not collapsed again by the pin button.
    assert window.panel.isVisible()
    assert pinned(window)


def test_qt_sends_a_double_click_right_after_hovering_to_the_window(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    place = window.mapFromGlobal(pointer.position)
    click_at(window, place)
    click_at(window, place, QTest.mouseDClick)
    assert clicks == []
    assert pinned(window)


def test_a_double_click_on_the_bar_does_not_reach_a_button_of_the_panel(
    window, pointer, covered
):
    button, clicks = covered
    pointer.click()
    assert pointer.is_over(button)
    assert pointer.target() is window
    pointer.click(DOUBLE_CLICK)
    assert clicks == []
    assert pinned(window)
    # Also not a click that is not a double click for Qt, like a third one,
    # or one with a pen that moved a little.
    pointer.move_by(NEAR)
    pointer.click()
    assert clicks == []
    assert window.panel.isVisible()
    wait_for_double_click()
    pointer.click()
    assert clicks == [True]
    assert window.panel.isVisible()


def test_qt_sends_quick_clicks_after_the_one_on_the_bar_to_the_window(
    window, pointer, covered
):
    button, clicks = covered
    click_at(window, window.mapFromGlobal(pointer.position))
    assert pointer.is_over(button)
    # The window can have moved under the pointer. These are a click, and
    # one that is the second click of a double click for Qt.
    click_at(window, window.mapFromGlobal(pointer.position), QTest.mouseDClick)
    assert clicks == []
    assert pinned(window)


def test_clicks_are_left_to_the_bar_for_the_double_click_time_after_it_expanded(
    window, pointer, covered
):
    button, clicks = covered
    interval = QApplication.doubleClickInterval()
    pointer.click()
    QTest.qWait(interval // 2)
    pointer.click()
    assert clicks == []
    assert window.panel.isVisible()
    # Counted from when the bar expanded, and not from the last click.
    QTest.qWait(interval // 2 + 100)
    assert pointer.target() is button
    pointer.click()
    assert clicks == [True]
    assert window.panel.isVisible()


def test_buttons_work_as_soon_as_the_pointer_has_moved_after_a_click_on_the_bar(
    window, pointer, covered
):
    button, clicks = covered
    pointer.click()
    pointer.move_by(FAR)
    assert pointer.is_over(button)
    pointer.click()
    assert clicks == [True]
    assert pinned(window)


@pytest.fixture
def long_double_click():
    """Make a double click take longer than hovering, as Windows allows."""
    interval = QApplication.doubleClickInterval()
    QApplication.setDoubleClickInterval(HOVER_DELAY_MS + 1000)
    assert QApplication.doubleClickInterval() == HOVER_DELAY_MS + 1000
    yield
    QApplication.setDoubleClickInterval(interval)


def test_an_earlier_click_on_the_bar_does_not_end_what_hovering_left_to_it(
    window, pointer, bar, long_double_click
):
    pointer.enter()
    pointer.click()
    assert window.panel.isVisible()
    # The pointer moves, and collapses the panel by its title bar.
    pointer.move_by(FAR)
    pointer.click()
    assert window.geometry() == bar
    pointer.leave()
    pointer.hover()
    assert window.panel.isVisible()
    assert not pinned(window)
    # Also once that click could no longer be the first one of a double click.
    QTest.qWait(1000)
    assert pointer.target() is window


@pytest.mark.parametrize("hovered", [False, True])
def test_clicks_are_left_to_the_bar_for_as_long_as_a_double_click_can_take(
    window, pointer, covered, long_double_click, hovered
):
    button, clicks = covered
    if hovered:
        assert wait_until(window.panel.isVisible)
    # It expands the bar, or keeps what hovering expanded.
    pointer.click()
    assert window.panel.isVisible()
    assert pinned(window)
    # Longer than hovering takes, and than a double click takes by default.
    QTest.qWait(HOVER_DELAY_MS + 300)
    pointer.click()
    assert clicks == []
    assert window.panel.isVisible()
    QTest.qWait(1000 - 300 + 100)
    pointer.click()
    assert clicks == [True]


def test_buttons_work_at_once_when_the_bar_is_expanded_without_the_mouse(
    window, pointer, covered
):
    """Like the menu of the tray does."""
    button, clicks = covered
    window.toggle()
    assert pointer.is_over(button)
    pointer.click()
    assert clicks == [True]
    # Also if a click was left to the bar the last time that it expanded.
    window.toggle()
    pointer.click()
    assert pointer.target() is window
    window.toggle()
    window.toggle()
    assert pointer.is_over(button)
    pointer.click()
    assert clicks == [True, True]


def test_keeping_a_panel_expanded_by_its_title_bar_leaves_no_click_to_the_bar(
    window, pointer, bar
):
    pointer.hover()
    button = window.panel.pin_button
    # On the empty part of the title bar, just left of the button.
    pointer.move_to(button)
    pointer.move_by(QPoint(-button.width() // 2 - 3, 0))
    assert pointer.target() is window.panel
    pointer.click()
    assert pinned(window)
    pointer.move_by(QPoint(5, 0))
    assert pointer.target() is button
    pointer.click()
    assert window.geometry() == bar


def test_pin_button_used_with_the_keyboard_ends_what_hovering_started(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    # What the space bar does.
    window.panel.pin_button.click()
    assert pinned(window)
    pointer.click()
    assert clicks == [True]


@pytest.mark.parametrize("hovered", [True, False])
def test_new_panel_can_be_dragged_where_a_button_is(window, pointer, covered, hovered):
    button, clicks = covered
    if hovered:
        assert wait_until(window.panel.isVisible)
    else:
        pointer.click()
    panel = window.geometry()
    start = pointer.position
    target = pointer.target()
    assert target is window
    # Not to where it would be attached to an edge of the screen.
    drag(pointer, start, start + QPoint(-40, -40), target=target)
    release(pointer, target=target)
    assert clicks == []
    if hovered:
        # Like any temporary panel, it became the bar.
        assert window.bar.isVisible() and window.panel.isHidden()
        assert window.geometry().contains(pointer.position)
    else:
        assert window.geometry() == panel.translated(-40, -40)
        # The button moved with the pointer, which has moved far enough.
        pointer.click()
        assert clicks == [True]


def test_content_of_a_dragged_temporary_panel_takes_the_mouse_again(
    window, pointer, bar
):
    """Also if the panel is dragged to where the pointer was when it opened."""
    pointer.hover()
    opened = pointer.position
    pointer.move_by(NEAR)
    back = opened - QPoint(3, 2)
    assert (back - opened).manhattanLength() < QApplication.startDragDistance()
    drag(pointer, pointer.position, back)
    assert window.bar.isVisible() and window.panel.isHidden()
    transparent = Qt.WidgetAttribute.WA_TransparentForMouseEvents
    assert not window.panel.testAttribute(transparent)


def test_panel_can_be_resized_right_after_a_click_on_an_edge_of_the_bar(
    window, pointer, bar
):
    pointer.enter_edge(edges=LEFT)
    pointer.click()
    panel = window.geometry()
    assert panel == QRect(bar.topLeft(), PANEL_SIZE)
    start = pointer.position
    drag(pointer, start, start + QPoint(-30, 0), target=pointer.target())
    release(pointer, target=pointer.target())
    assert window.geometry() == panel.adjusted(-30, 0, 0, 0)


def test_temporary_panel_collapses_when_the_pointer_leaves_without_a_click(
    window, pointer, covered
):
    button, clicks = covered
    for _ in range(2):
        assert wait_until(window.panel.isVisible)
        assert pointer.target() is window
        inside = pointer.position
        pointer.leave_and_wait()
        assert window.bar.isVisible()
        pointer.position = inside
        pointer.send_enter()
    assert clicks == []


def test_the_pointer_is_not_watched_after_a_click_was_left_to_the_bar(
    window, pointer, covered
):
    button, clicks = covered
    assert wait_until(window.panel.isVisible)
    pointer.click()
    # Once another click could no longer be its second one.
    wait_for_double_click()
    QTest.qWait(LEAVE_DELAY_MS)
    assert not window.pointer_timer.isActive()
    # Nor once the pointer has moved after a click on the bar.
    window.toggle()
    pointer.click()
    assert window.pointer_timer.isActive()
    pointer.move_by(FAR)
    QTest.qWait(LEAVE_DELAY_MS)
    assert not window.pointer_timer.isActive()
    assert clicks == []


@pytest.mark.parametrize("corner", ["topLeft", "topRight", "bottomLeft", "bottomRight"])
def test_new_panel_can_be_resized(window, pointer, bar, corner):
    pointer.hover()
    panel = window.geometry()
    start = getattr(panel, corner)()
    inward = QPoint(
        1 if start.x() == panel.left() else -1, 1 if start.y() == panel.top() else -1
    )
    start += 2 * inward
    end = start + 30 * inward
    pointer.position = start
    target = pointer.target()
    send_mouse(target, PRESS, start)
    send_mouse(target, MOVE, end)
    send_mouse(target, RELEASE, end)
    assert window.size().toTuple() == (panel.width() - 30, panel.height() - 30)


@pytest.mark.parametrize("moved", [False, True])
def test_new_panel_has_a_context_menu(window, pointer, open_over_reset, moved):
    open_over_reset()
    QTest.qWait(HOVER_DELAY_MS + 150)
    if moved:
        pointer.move_by(FAR)
    # The window, while it leaves the next click to the bar.
    target = pointer.target()
    assert target is (window.panel.reset_button if moved else window)
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        target.mapFromGlobal(pointer.position),
        pointer.position,
    )
    QApplication.sendEvent(target, event)
    assert window.menu.isVisible()
    window.menu.close()


def send_wheel(pointer, delta):
    """Qt only passes real wheel events on to parents, so do that here."""
    widget = pointer.target()
    while widget:
        event = QWheelEvent(
            QPointF(widget.mapFromGlobal(pointer.position)),
            QPointF(pointer.position),
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        event.ignore()
        QApplication.sendEvent(widget, event)
        if event.isAccepted() or widget.isWindow():
            break
        widget = widget.parentWidget()


@pytest.mark.parametrize("moved", [False, True])
def test_new_panel_can_be_scrolled(window, pointer, bar, moved):
    window.panel.set_records([("A", "11-28 18:30", "0:04:58")] * 10)
    pointer.hover()
    if moved:
        pointer.move_to(window.panel.status)
    # The window, while it leaves the next click to the bar.
    assert (pointer.target() is window) is not moved
    scroll_bar = window.panel.scroll.verticalScrollBar()
    # Scrolling past the top does nothing, and passes the event to parents.
    send_wheel(pointer, 120)
    QTest.qWait(50)
    assert scroll_bar.value() == 0
    send_wheel(pointer, -120)
    QTest.qWait(600)
    assert scroll_bar.value() > 0


@pytest.mark.parametrize("where", ["bar", "edge of the panel"])
def test_wheel_does_not_scroll_the_panel_elsewhere(window, pointer, bar, where):
    """Only while the content of the panel leaves the mouse to the bar does
    the window pass the wheel on to it."""
    window.panel.set_records([("A", "11-28 18:30", "0:04:58")] * 10)
    scroll_bar = window.panel.scroll.verticalScrollBar()
    # Expanded without the mouse, so nothing is left to the bar.
    window.toggle()
    QApplication.processEvents()
    assert scroll_bar.maximum() > 0
    if where == "bar":
        window.toggle()
        pointer.enter()
        assert window.bar.isVisible()
    else:
        # Outside of the content of the panel, but in the window.
        geometry = window.geometry()
        pointer.position = QPoint(geometry.center().x(), geometry.bottom() - 2)
        assert pointer.target() is window
    send_wheel(pointer, -120)
    QTest.qWait(600)
    assert scroll_bar.value() == 0


@pytest.mark.parametrize("dragged", [False, True])
def test_hovering_works_again_even_if_the_leave_event_came_too_early(
    window, pointer, dragged
):
    if dragged:
        window.toggle()
        pointer.enter()
        start = pointer.position
        pointer.position = start + QPoint(50, 40)
        send_mouse(window, PRESS, start)
        send_mouse(window, MOVE, pointer.position)
        send_mouse(window, RELEASE, pointer.position)
    else:
        pointer.enter()
        pointer.click()
    assert window.size() == BAR_SIZE
    # Rounding or a popup can make the pointer look inside during the event.
    assert window.geometry().contains(pointer.position)
    QApplication.sendEvent(window, QEvent(QEvent.Type.Leave))
    # It stays for a while, and then leaves without another event.
    QTest.qWait(LEAVE_DELAY_MS)
    assert window.pointer_timer.isActive()
    pointer.position = OUTSIDE
    QTest.qWait(LEAVE_DELAY_MS)
    pointer.hover()
    assert window.panel.isVisible()


def test_leave_event_with_the_pointer_still_inside_does_not_unblock(window, pointer):
    pointer.enter()
    pointer.click()
    assert window.size() == BAR_SIZE
    QApplication.sendEvent(window, QEvent(QEvent.Type.Leave))
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.size() == BAR_SIZE


def test_quickly_dragging_the_bar_does_not_expand_it_afterwards(window, pointer, bar):
    pointer.enter()
    start = pointer.position
    pointer.position = start + QPoint(50, 40)
    send_mouse(window, PRESS, start)
    send_mouse(window, MOVE, pointer.position)
    send_mouse(window, RELEASE, pointer.position)
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar.translated(50, 40)


def test_the_pointer_is_only_watched_when_needed(window, pointer, bar):
    pointer.hover()
    assert window.pointer_timer.isActive()
    pointer.leave_and_wait()
    QTest.qWait(LEAVE_DELAY_MS)
    assert not window.pointer_timer.isActive()

    # Not while the panel stays expanded, however it got there. But after a
    # click on the bar, until another click would no longer be one on it.
    pointer.enter()
    pointer.click()
    # Also once the pointer was checked.
    QTest.qWait(LEAVE_DELAY_MS // 2 + 30)
    assert window.pointer_timer.isActive()
    wait_for_double_click()
    QTest.qWait(LEAVE_DELAY_MS)
    assert not window.pointer_timer.isActive()
    # Until the pointer has left the bar that the panel collapsed to.
    pointer.click()
    assert window.geometry() == bar
    assert window.pointer_timer.isActive()
    pointer.leave()
    QTest.qWait(LEAVE_DELAY_MS)
    assert not window.pointer_timer.isActive()

    pointer.hover()
    assert window.pointer_timer.isActive()
    pointer.click()
    # Like after a click on the bar.
    QTest.qWait(LEAVE_DELAY_MS // 2 + 30)
    assert window.pointer_timer.isActive()
    wait_for_double_click()
    QTest.qWait(LEAVE_DELAY_MS)
    assert window.panel.isVisible()
    assert not window.pointer_timer.isActive()


@pytest.fixture
def animated(window, monkeypatch):
    """Animate from now on, as the app does unless Windows turned that off."""
    monkeypatch.setattr(floating_window, "wants_animations", lambda: True)


@pytest.fixture
def slow(monkeypatch):
    """Make animations long enough to do things while they run."""
    monkeypatch.setattr(floating_window, "EXPAND_MS", 1500)
    monkeypatch.setattr(floating_window, "COLLAPSE_MS", 1500)


def record_until(window, view, done, timeout=3000):
    """Where the window and the given content are, until done() is true."""
    seen = []
    timer = QElapsedTimer()
    timer.start()
    while not done():
        assert not timer.hasExpired(timeout)
        seen.append((window.geometry(), view.mapToGlobal(QPoint())))
        QTest.qWait(5)
    return seen


def settled(window, end):
    """The animation is over, and not only at its last position."""
    return window.geometry() == end and window.layout().isEnabled()


def inner(rect):
    return rect.adjusted(RESIZE_MARGIN, RESIZE_MARGIN, -RESIZE_MARGIN, -RESIZE_MARGIN)


def assert_laid_out(window):
    """The layout places the content again, also after the window changes."""
    view = window.panel if window.bar.isHidden() else window.bar
    QApplication.processEvents()
    assert view.geometry() == inner(window.rect())
    window.resize(window.size() + QSize(30, 20))
    QApplication.processEvents()
    assert view.geometry() == inner(window.rect())


def test_the_test_platform_does_not_ask_for_fewer_animations(app):
    assert wants_animations()


def test_expanding_grows_the_bar_into_the_panel(window, pointer, bar, animated):
    target = QRect(bar.topLeft(), PANEL_SIZE)
    window.toggle()
    assert window.geometry() == bar
    assert window.panel.isVisible()
    assert window.bar.isHidden()
    # The content is already where it ends, and is not squeezed.
    start = window.panel.mapToGlobal(QPoint())
    assert start == inner(target).topLeft()
    assert window.panel.size() == inner(target).size()
    seen = record_until(window, window.panel, lambda: settled(window, target))
    assert len({rect.size().toTuple() for rect, _ in seen}) > 2
    for side in (QRect.width, QRect.height):
        sizes = [side(rect) for rect, _ in seen]
        assert sizes == sorted(sizes)
    assert all(target.contains(rect) for rect, _ in seen)
    assert all(content == start for _, content in seen)
    assert_laid_out(window)


@pytest.mark.parametrize("attached", [False, True])
def test_collapsing_shrinks_the_panel_into_the_bar(window, pointer, animated, attached):
    area = window.available_area()
    if attached:
        panel = window.geometry()
        panel.moveBottomRight(area.bottomRight())
        window.setGeometry(panel)
    panel = window.geometry()
    target = QRect(panel.topLeft(), BAR_SIZE)
    if attached:
        target.moveBottomRight(area.bottomRight())
    window.toggle()
    assert window.geometry() == panel
    assert window.bar.isVisible()
    assert window.panel.isHidden()
    start = window.bar.mapToGlobal(QPoint())
    assert start == inner(target).topLeft()
    seen = record_until(window, window.bar, lambda: settled(window, target))
    assert len({rect.size().toTuple() for rect, _ in seen}) > 2
    for side in (QRect.width, QRect.height):
        sizes = [side(rect) for rect, _ in seen]
        assert sizes == sorted(sizes, reverse=True)
    assert all(rect.contains(target) for rect, _ in seen)
    assert all(content == start for _, content in seen)
    assert_laid_out(window)


def test_no_animation_when_windows_turned_them_off(window):
    window.toggle()
    assert window.size() == BAR_SIZE
    window.toggle()
    assert window.size() == PANEL_SIZE


def test_leaving_during_an_animation_uses_where_it_ends(
    window, pointer, bar, animated, slow
):
    pointer.hover()
    assert window.panel.isVisible()
    assert window.geometry() != QRect(bar.topLeft(), PANEL_SIZE)
    # Inside of the panel, but not yet inside of the window.
    pointer.position = QRect(bar.topLeft(), PANEL_SIZE).bottomRight() - QPoint(30, 30)
    assert not window.geometry().contains(pointer.position)
    wait_to_collapse()
    assert window.panel.isVisible()
    assert window.geometry() != QRect(bar.topLeft(), PANEL_SIZE)


def test_the_cursor_shows_the_edges_of_where_it_ends(
    window, pointer, animated, slow
):
    window.toggle()
    bar = QRect(QPoint(200, 200), BAR_SIZE)
    assert window.geometry() != bar
    point = QPoint(bar.right() - 2, bar.center().y())
    send_mouse(window, MOVE, point, Qt.MouseButton.NoButton)
    assert window.cursor().shape() == Qt.CursorShape.SizeHorCursor


def test_pressing_during_an_animation_ends_it_first(
    window, pointer, bar, animated, slow
):
    target = QRect(bar.topLeft(), PANEL_SIZE)
    window.toggle()
    QTest.qWait(100)
    assert window.geometry() != target
    start = bar.center()
    send_mouse(window, PRESS, start)
    assert window.geometry() == target
    send_mouse(window, MOVE, start + QPoint(40, -30))
    send_mouse(window, RELEASE, start + QPoint(40, -30))
    assert window.geometry() == target.translated(40, -30)
    assert_laid_out(window)


@pytest.mark.parametrize("expanded", [False, True])
def test_dragging_a_temporary_panel_collapses_it_without_an_animation(
    window, pointer, bar, animated, slow, expanded
):
    panel = QRect(bar.topLeft(), PANEL_SIZE)
    pointer.hover()
    assert window.panel.isVisible()
    if expanded:
        assert wait_until(lambda: settled(window, panel))
    else:
        # It still grows. The press ends that first, as for other drags.
        assert window.geometry() != panel
    start = pointer.position
    drag(pointer, start, start + QPoint(40, -30))
    assert window.bar.isVisible() and window.panel.isHidden()
    # The whole bar is there at once, so that it follows the pointer.
    for _ in range(10):
        assert settled(window, bar.translated(40, -30))
        QTest.qWait(20)
    release(pointer)
    assert window.geometry() == bar.translated(40, -30)
    assert_laid_out(window)


@pytest.mark.parametrize("expanding", [True, False])
def test_turning_back_during_an_animation_starts_where_the_window_is(
    window, pointer, bar, animated, slow, expanding
):
    if not expanding:
        window.toggle()
        assert wait_until(lambda: settled(window, QRect(bar.topLeft(), PANEL_SIZE)))
    window.toggle()
    assert wait_until(
        lambda: abs(window.width() - (bar.width() + PANEL_SIZE.width()) // 2) < 40
    )
    shown = window.geometry()
    window.toggle()
    # It does not jump to where the first animation would have ended.
    assert window.geometry() == shown
    end = bar if expanding else QRect(bar.topLeft(), PANEL_SIZE)
    assert wait_until(lambda: settled(window, end))
    QApplication.processEvents()
    view = window.bar if expanding else window.panel
    assert view.isVisible()
    assert_laid_out(window)


def test_hiding_during_an_animation_ends_it(window, pointer, bar, animated, slow):
    window.toggle()
    QTest.qWait(100)
    window.hide()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    window.show()
    assert_laid_out(window)


def test_clicks_expand_and_collapse_with_an_animation(window, pointer, bar, animated):
    panel = QRect(bar.topLeft(), PANEL_SIZE)
    pointer.enter()
    pointer.click()
    assert window.geometry() == bar
    assert wait_until(lambda: settled(window, panel))
    # A click right after the one on the bar would do nothing.
    wait_for_double_click()
    pointer.click()
    assert window.geometry() == panel
    assert wait_until(lambda: settled(window, bar))
    # The pointer is still on the bar, so it has to leave first.
    pointer.send_enter()
    QTest.qWait(HOVER_DELAY_MS + 150)
    assert window.geometry() == bar


def test_a_click_during_an_animation_is_on_the_panel_as_it_ends(
    window, pointer, bar, animated, slow
):
    pointer.enter()
    pointer.click()
    assert window.geometry() == bar
    # A click right after the one on the bar would do nothing.
    wait_for_double_click()
    # The title bar is already under the pointer, in a window that is still
    # smaller than the panel.
    assert window.geometry() != QRect(bar.topLeft(), PANEL_SIZE)
    pointer.click()
    assert window.bar.isVisible()
    assert wait_until(lambda: settled(window, bar))


def test_a_double_click_on_the_bar_does_not_turn_the_animation_back(
    window, pointer, bar, animated, slow
):
    pointer.enter()
    pointer.double_click()
    assert window.panel.isVisible()
    assert wait_until(lambda: settled(window, QRect(bar.topLeft(), PANEL_SIZE)))


@pytest.mark.parametrize("hovered", [True, False])
def test_click_is_left_to_the_bar_from_when_it_starts_to_expand(
    window, pointer, covered, animated, slow, hovered
):
    button, clicks = covered
    if hovered:
        assert wait_until(window.panel.isVisible)
    else:
        pointer.click()
    # It has only started to grow.
    assert not window.layout().isEnabled()
    assert pointer.is_over(button)
    assert pointer.target() is window
    pointer.click(PRESS if hovered else DOUBLE_CLICK)
    assert clicks == []
    assert pinned(window)


def test_hidden_windows_are_not_animated(window, pointer, bar, animated):
    window.hide()
    window.toggle()
    assert window.geometry() == QRect(bar.topLeft(), PANEL_SIZE)
    window.show()
    assert_laid_out(window)


def test_a_new_animation_does_not_first_jump_to_its_end(
    window, pointer, bar, animated, monkeypatch
):
    panel = QRect(bar.topLeft(), PANEL_SIZE)
    window.toggle()
    assert wait_until(lambda: settled(window, panel))
    calls = []
    real = window.setGeometry
    monkeypatch.setattr(
        window, "setGeometry", lambda rect: calls.append(QRect(rect)) or real(rect)
    )
    window.toggle()
    assert calls
    assert all(rect == panel for rect in calls)


def test_turning_back_at_the_screen_edge_keeps_the_place_of_the_bar(
    window, pointer, animated, slow
):
    area = window.available_area()
    panel = window.geometry()
    panel.moveBottomRight(area.bottomRight())
    window.setGeometry(panel)
    bar = QRect(QPoint(), BAR_SIZE)
    bar.moveBottomRight(area.bottomRight())
    window.toggle()
    assert wait_until(lambda: window.width() < panel.width() - 60)
    assert window.geometry().topLeft() not in (panel.topLeft(), bar.topLeft())
    window.toggle()
    assert wait_until(lambda: window.geometry() == panel)
    window.toggle()
    assert wait_until(lambda: window.geometry() == bar)

