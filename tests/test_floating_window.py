import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QContextMenuEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from godraw.floating_window import BAR_SIZE, PANEL_SIZE
from godraw.labels import BodyLabel
from godraw.theme import look_events
from helpers import send_mouse


def drag(widget, start, *points):
    send_mouse(widget, QEvent.Type.MouseButtonPress, start)
    for point in points:
        send_mouse(widget, QEvent.Type.MouseMove, point)
    send_mouse(widget, QEvent.Type.MouseButtonRelease, points[-1] if points else start)


def test_is_frameless_and_always_on_top(window):
    flags = window.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint


def test_click_on_the_title_bar_collapses_and_click_on_the_bar_expands(window):
    start = window.pos() + QPoint(10, 10)
    assert window.size() == PANEL_SIZE
    drag(window, start)
    assert window.size() == BAR_SIZE
    drag(window, start)
    assert window.size() == PANEL_SIZE
    # The second click of a double click does not count, so that it does not
    # undo the first one.
    send_mouse(window, QEvent.Type.MouseButtonDblClick, start)
    send_mouse(window, QEvent.Type.MouseButtonRelease, start)
    assert window.size() == PANEL_SIZE
    drag(window, start)
    assert window.size() == BAR_SIZE
    assert window.pos() == QPoint(200, 200)


def test_tiny_movement_still_counts_as_click(window):
    start = window.pos() + QPoint(10, 10)
    drag(window, start, start + QPoint(QApplication.startDragDistance() - 1, 0))
    assert window.size() == BAR_SIZE
    assert window.pos() == QPoint(200, 200)


def test_drag_moves_without_toggling(window):
    start = window.pos() + QPoint(10, 10)
    drag(window, start, start + QPoint(40, 0), start + QPoint(60, -50))
    assert window.pos() == QPoint(260, 150)
    assert window.size() == PANEL_SIZE


def test_dragging_back_to_start_is_not_a_click(window):
    # Far enough from the bottom of the screen, so it does not snap there.
    window.move(200, 100)
    start = window.pos() + QPoint(10, 10)
    drag(window, start, start + QPoint(80, 0), start)
    assert window.pos() == QPoint(200, 100)
    assert window.size() == PANEL_SIZE


def test_snaps_on_release_but_not_while_dragging(window):
    start = window.pos() + QPoint(10, 10)
    left = window.screen().availableGeometry().left()
    near_edge = start + QPoint(left + 20 - window.x(), 0)
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, near_edge)
    assert window.x() == left + 20
    send_mouse(window, QEvent.Type.MouseButtonRelease, near_edge)
    assert window.x() == left


def test_right_button_neither_toggles_nor_moves(window):
    start = window.pos() + QPoint(10, 10)
    right = Qt.MouseButton.RightButton
    send_mouse(window, QEvent.Type.MouseButtonPress, start, right)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(80, 0), right)
    send_mouse(window, QEvent.Type.MouseButtonRelease, start + QPoint(80, 0), right)
    assert window.size() == PANEL_SIZE
    assert window.pos() == QPoint(200, 200)


def test_right_drag_after_a_lost_left_release_does_not_move(window):
    start = window.pos() + QPoint(10, 10)
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    right = Qt.MouseButton.RightButton
    send_mouse(window, QEvent.Type.MouseButtonPress, start, right)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(90, 0), right)
    assert window.pos() == QPoint(200, 200)


def collapse_near_corner(window, gap):
    """Collapse the window and leave a gap to the right and bottom edges."""
    window.toggle()
    bar = window.geometry()
    bar.moveBottomRight(
        window.screen().availableGeometry().bottomRight() - QPoint(gap, gap)
    )
    window.move(bar.topLeft())
    return bar


def test_free_bar_returns_to_its_place_after_expanding(window):
    bar = collapse_near_corner(window, gap=50)
    for _ in range(2):
        window.toggle()
        assert window.size() == PANEL_SIZE
        assert window.pos() != bar.topLeft()
        assert window.screen().availableGeometry().contains(window.geometry())
        window.toggle()
        assert window.geometry() == bar


def test_bar_follows_a_panel_that_was_moved(window):
    collapse_near_corner(window, gap=50)
    window.toggle()
    target = window.screen().availableGeometry().topLeft() + QPoint(100, 120)
    start = window.pos() + QPoint(10, 10)
    drag(window, start, target + QPoint(10, 10))
    assert window.pos() == target
    window.toggle()
    assert window.size() == BAR_SIZE
    assert window.pos() == target


def test_attached_bar_stays_attached_after_expanding(window):
    bar = collapse_near_corner(window, gap=0)
    corner = window.screen().availableGeometry().bottomRight()
    window.toggle()
    assert window.size() == PANEL_SIZE
    assert window.geometry().bottomRight() == corner
    window.toggle()
    assert window.geometry() == bar


@pytest.mark.parametrize("on_label", [False, True])
def test_right_click_opens_menu_on_window_and_label(window, on_label):
    target = window.findChild(BodyLabel) if on_label else window
    position = target.rect().center()
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, position, target.mapToGlobal(position)
    )
    assert not window.menu.isVisible()
    QApplication.sendEvent(target, event)
    assert window.menu.isVisible()
    window.menu.close()


@pytest.fixture
def scroll_bar(window):
    """Make the panel low enough for its scroll bar to appear."""
    window.resize(QSize(300, 300))
    QApplication.processEvents()
    bar = window.panel.scroll.bar
    assert bar.isVisible()
    return bar


@pytest.mark.parametrize("drags", [False, True])
def test_using_the_scroll_bar_does_not_collapse_or_move_the_panel(
    window, scroll_bar, drags
):
    start = scroll_bar.mapToGlobal(scroll_bar.rect().center())
    end = start + QPoint(0, 40) if drags else start
    target = scroll_bar.childAt(scroll_bar.mapFromGlobal(start)) or scroll_bar
    send_mouse(target, QEvent.Type.MouseButtonPress, start)
    send_mouse(target, QEvent.Type.MouseMove, end)
    send_mouse(target, QEvent.Type.MouseButtonRelease, end)
    assert window.panel.isVisible()
    assert window.geometry().topLeft() == QPoint(200, 200)
    assert window.size() == QSize(300, 300)


def test_the_wheel_scrolls_over_the_scroll_bar(window, scroll_bar):
    point = scroll_bar.mapToGlobal(scroll_bar.rect().center())
    event = QWheelEvent(
        QPointF(scroll_bar.mapFromGlobal(point)),
        QPointF(point),
        QPoint(),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(scroll_bar, event)
    QTest.qWait(600)
    assert window.panel.scroll.verticalScrollBar().value() > 0


def test_right_click_on_the_scroll_bar_is_left_to_it(window, scroll_bar):
    """Like the scroll bars of Windows, it has no menu of the window."""
    point = scroll_bar.mapToGlobal(scroll_bar.rect().center())
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, scroll_bar.mapFromGlobal(point), point
    )
    QApplication.sendEvent(scroll_bar, event)
    assert not window.menu.isVisible()
    assert window.panel.isVisible()


def test_window_is_drawn_again_when_the_theme_changes(window):
    painted = []

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if watched is window and event.type() == QEvent.Type.Paint:
                painted.append(event.rect())
            return False

    QApplication.processEvents()
    event_filter = Filter()
    window.installEventFilter(event_filter)
    QApplication.processEvents()
    assert painted == []
    look_events.dark_changed.emit()
    QApplication.processEvents()
    # All of it: the window draws its own background.
    assert painted == [window.rect()]
