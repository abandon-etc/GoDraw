import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QAbstractButton, QApplication

from godraw.controls import BlockCard
from godraw.floating_window import (
    BAR_MIN_SIZE,
    BAR_SIZE,
    PANEL_MIN_SIZE,
    PANEL_SIZE,
    FloatingWindow,
)
from godraw import strings
from godraw.geometry import edge_resized, edges_at
from godraw.strings import STRINGS
from helpers import send_mouse

NONE = Qt.Edge(0)
LEFT = Qt.Edge.LeftEdge
RIGHT = Qt.Edge.RightEdge
TOP = Qt.Edge.TopEdge
BOTTOM = Qt.Edge.BottomEdge
SIZE = QSize(400, 300)
AREA = QRect(100, 50, 1000, 800)
START = QRect(300, 200, 400, 300)
MINIMUM = QSize(280, 200)


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        ((200, 150), NONE),
        ((5, 150), LEFT),
        ((6, 150), NONE),
        ((394, 150), RIGHT),
        ((393, 150), NONE),
        ((200, 5), TOP),
        ((200, 294), BOTTOM),
        ((2, 2), LEFT | TOP),
        ((2, 15), LEFT | TOP),
        ((15, 2), LEFT | TOP),
        ((2, 16), LEFT),
        ((10, 10), NONE),
        ((398, 2), RIGHT | TOP),
        ((2, 298), LEFT | BOTTOM),
        ((398, 298), RIGHT | BOTTOM),
    ],
)
def test_edges_at(position, expected):
    assert edges_at(QPoint(*position), SIZE) == expected


@pytest.mark.parametrize(
    ("size", "corner"),
    [((200, 40), 10), ((170, 32), 8), ((60, 300), 15), ((64, 64), 16)],
)
def test_corners_of_small_windows_leave_room_for_the_edges(size, corner):
    width, height = size
    for x, y, expected in (
        (2, corner - 1, LEFT | TOP),
        (2, corner, LEFT),
        (corner - 1, 2, LEFT | TOP),
        (corner, 2, TOP),
        (width - 2, height - corner - 1, RIGHT),
        (width - 2, height - corner, RIGHT | BOTTOM),
        (width - corner - 1, height - 2, BOTTOM),
        (width // 2, height // 2, NONE),
    ):
        assert edges_at(QPoint(x, y), QSize(*size)) == expected, (x, y)


@pytest.mark.parametrize(
    ("edges", "offset", "expected"),
    [
        (RIGHT, (50, 70), QRect(300, 200, 450, 300)),
        (BOTTOM, (50, 70), QRect(300, 200, 400, 370)),
        (LEFT, (-50, 70), QRect(250, 200, 450, 300)),
        (TOP, (50, -70), QRect(300, 130, 400, 370)),
        (LEFT | TOP, (-10, -20), QRect(290, 180, 410, 320)),
        (RIGHT | BOTTOM, (-10, -20), QRect(300, 200, 390, 280)),
        # Stops at the minimum size without moving the opposite edges.
        (RIGHT | BOTTOM, (-999, -999), QRect(300, 200, 280, 200)),
        (LEFT | TOP, (999, 999), QRect(420, 300, 280, 200)),
        # Stops at the screen edges.
        (RIGHT | BOTTOM, (9999, 9999), QRect(300, 200, 800, 650)),
        (LEFT | TOP, (-9999, -9999), QRect(100, 50, 600, 450)),
    ],
)
def test_edge_resized(edges, offset, expected):
    assert edge_resized(START, edges, QPoint(*offset), MINIMUM, AREA) == expected


def grab(window, edges):
    """Return a global point on the given edges of the window."""
    rect = window.geometry()
    point = rect.center()
    if edges & LEFT:
        point.setX(rect.left() + 2)
    if edges & RIGHT:
        point.setX(rect.right() - 2)
    if edges & TOP:
        point.setY(rect.top() + 2)
    if edges & BOTTOM:
        point.setY(rect.bottom() - 2)
    return point


def drag_edges(window, edges, offset):
    start = grab(window, edges)
    # Send to whatever is really under the pointer, as the system would.
    target = window.childAt(window.mapFromGlobal(start)) or window
    send_mouse(target, QEvent.Type.MouseButtonPress, start)
    send_mouse(target, QEvent.Type.MouseMove, start + offset / 2)
    send_mouse(target, QEvent.Type.MouseMove, start + offset)
    send_mouse(target, QEvent.Type.MouseButtonRelease, start + offset)


@pytest.mark.parametrize("collapsed", [False, True])
@pytest.mark.parametrize(
    "edges",
    [LEFT, RIGHT, TOP, BOTTOM]
    + [LEFT | TOP, RIGHT | TOP, LEFT | BOTTOM, RIGHT | BOTTOM],
)
def test_every_edge_and_corner_resizes_the_window(window, edges, collapsed):
    if collapsed:
        window.toggle()
    before = window.geometry()
    offset = QPoint(-20 if edges & LEFT else 20, -20 if edges & TOP else 20)
    drag_edges(window, edges, offset)
    expected = before.adjusted(
        -20 if edges & LEFT else 0,
        -20 if edges & TOP else 0,
        20 if edges & RIGHT else 0,
        20 if edges & BOTTOM else 0,
    )
    assert window.geometry() == expected
    assert window.panel.isVisible() != collapsed
    assert window.bar.isVisible() == collapsed


def test_bar_size_is_limited_by_minimum_and_screen(window):
    window.toggle()
    drag_edges(window, RIGHT | BOTTOM, QPoint(-900, -900))
    assert window.geometry() == QRect(QPoint(200, 200), BAR_MIN_SIZE)
    drag_edges(window, RIGHT | BOTTOM, QPoint(5000, 5000))
    area = window.screen().availableGeometry()
    assert window.geometry().topLeft() == QPoint(200, 200)
    assert window.geometry().bottomRight() == area.bottomRight()


def test_panel_size_is_limited_by_minimum_and_screen(window):
    drag_edges(window, RIGHT | BOTTOM, QPoint(-900, -900))
    assert window.geometry() == QRect(QPoint(200, 200), PANEL_MIN_SIZE)
    drag_edges(window, RIGHT | BOTTOM, QPoint(5000, 5000))
    area = window.screen().availableGeometry()
    assert window.geometry().topLeft() == QPoint(200, 200)
    assert window.geometry().bottomRight() == area.bottomRight()


def test_panel_size_is_kept_after_collapsing(window):
    drag_edges(window, RIGHT | BOTTOM, QPoint(-40, -100))
    size = PANEL_SIZE - QSize(40, 100)
    assert window.size() == size
    window.toggle()
    assert window.size() == BAR_SIZE
    window.toggle()
    assert window.size() == size


def test_bar_size_is_kept_after_expanding(window):
    window.toggle()
    drag_edges(window, RIGHT | BOTTOM, QPoint(60, 20))
    bar = window.geometry()
    assert bar == QRect(QPoint(200, 200), BAR_SIZE + QSize(60, 20))
    for _ in range(2):
        window.toggle()
        assert window.geometry() == QRect(QPoint(200, 200), PANEL_SIZE)
        window.toggle()
        assert window.geometry() == bar

    # Resizing or moving the panel does not change the size of the bar.
    window.toggle()
    drag_edges(window, LEFT | TOP, QPoint(-30, -40))
    window.toggle()
    assert window.geometry() == bar
    window.toggle()
    drag_window(window, QPoint(50, 60))
    window.toggle()
    assert window.size() == bar.size()


def test_resized_panel_and_bar_both_keep_their_size_and_place(window):
    """Moving the panel also moves the bar, but resizing the panel does not."""
    window.toggle()
    drag_edges(window, RIGHT | BOTTOM, QPoint(60, 20))
    size = window.size()
    window.toggle()
    drag_window(window, QPoint(50, -60))
    place = window.pos()
    assert place == QPoint(250, 140)
    drag_edges(window, LEFT | TOP, QPoint(-30, -40))
    window.toggle()
    assert window.geometry() == QRect(place, size)


@pytest.mark.parametrize("edges", [LEFT, RIGHT, TOP, BOTTOM, LEFT | TOP])
@pytest.mark.parametrize("distance", [0, 1, -1])
def test_clicking_an_edge_of_the_bar_expands_it(window, edges, distance):
    window.toggle()
    # A hand or a pen can move a little.
    distance *= QApplication.startDragDistance() - 1
    drag_edges(window, edges, QPoint(distance, 0))
    # It resizes neither the bar nor the panel.
    assert window.geometry() == QRect(QPoint(200, 200), PANEL_SIZE)
    assert window.panel.isVisible()
    window.toggle()
    assert window.geometry() == QRect(QPoint(200, 200), BAR_SIZE)


def test_drags_start_at_the_distance_of_the_system(window):
    distance = QApplication.startDragDistance()
    window.toggle()
    drag_edges(window, RIGHT, QPoint(distance, 0))
    assert window.geometry() == QRect(QPoint(200, 200), BAR_SIZE + QSize(distance, 0))
    drag_window(window, QPoint(0, distance))
    assert window.pos() == QPoint(200, 200 + distance)
    assert window.bar.isVisible()


def test_resizing_the_panel_starts_at_once(window):
    drag_edges(window, RIGHT | BOTTOM, QPoint(2, 2))
    assert window.size() == PANEL_SIZE + QSize(2, 2)


def test_attached_panel_returns_to_an_attached_bar_of_another_size(window):
    area = window.screen().availableGeometry()
    window.toggle()
    drag_edges(window, BOTTOM, QPoint(0, -20))
    assert window.size() == BAR_MIN_SIZE != BAR_SIZE
    window.toggle()
    drag_window(window, area.bottomRight() - window.geometry().bottomRight())
    drag_edges(window, LEFT | TOP, QPoint(30, 30))
    window.toggle()
    bar = QRect(QPoint(), BAR_MIN_SIZE)
    bar.moveBottomRight(area.bottomRight())
    assert window.geometry() == bar


def test_dragging_an_edge_of_the_bar_back_is_not_a_click(window):
    window.toggle()
    start = grab(window, RIGHT)
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(40, 0))
    assert window.size() == BAR_SIZE + QSize(40, 0)
    # Once it started, small changes work too.
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(1, 0))
    assert window.size() == BAR_SIZE + QSize(1, 0)
    send_mouse(window, QEvent.Type.MouseMove, start)
    send_mouse(window, QEvent.Type.MouseButtonRelease, start)
    assert window.geometry() == QRect(QPoint(200, 200), BAR_SIZE)
    assert window.bar.isVisible()
    # The size that was shown last is kept, not one from the middle.
    window.toggle()
    window.toggle()
    assert window.geometry() == QRect(QPoint(200, 200), BAR_SIZE)


def test_resizing_the_bar_near_a_screen_edge_does_not_move_it(window):
    area = window.screen().availableGeometry()
    window.toggle()
    window.move(area.topLeft() + QPoint(20, 20))
    drag_edges(window, RIGHT | BOTTOM, QPoint(60, 20))
    assert window.pos() == area.topLeft() + QPoint(20, 20)


def test_attached_bar_stays_attached_after_resizing(window):
    area = window.screen().availableGeometry()
    window.toggle()
    bar = window.geometry()
    bar.moveBottomRight(area.bottomRight())
    window.setGeometry(bar)
    drag_edges(window, LEFT | TOP, QPoint(-60, -20))
    bar.adjust(-60, -20, 0, 0)
    assert window.geometry() == bar
    window.toggle()
    assert window.geometry().bottomRight() == area.bottomRight()
    window.toggle()
    assert window.geometry() == bar


def test_panel_is_at_least_as_large_as_the_bar(window):
    """Otherwise, the pointer could be outside as soon as it opens."""
    window.toggle()
    area = window.screen().availableGeometry()
    for size in (
        QSize(PANEL_SIZE.width() + 50, 60),
        QSize(220, PANEL_SIZE.height() + 30),
        area.size(),
    ):
        window.setGeometry(QRect(area.topLeft(), BAR_SIZE))
        drag_edges(window, RIGHT | BOTTOM, QPoint(*(size - BAR_SIZE).toTuple()))
        assert window.size() == size
        bar = window.geometry()
        window.toggle()
        assert window.size() == PANEL_SIZE.expandedTo(size)
        assert window.geometry().contains(bar)
        window.toggle()
        assert window.geometry() == bar
    # The size of the panel itself does not change.
    drag_edges(window, RIGHT | BOTTOM, QPoint(-5000, -5000))
    window.toggle()
    assert window.size() == PANEL_SIZE


def test_resizing_one_side_does_not_change_the_other(window):
    """The other side can be larger than usual, because of the bar."""
    window.toggle()
    drag_edges(window, RIGHT, QPoint(300, 0))
    window.toggle()
    width, height = PANEL_SIZE.toTuple()
    assert window.size() == QSize(500, height)
    drag_edges(window, TOP, QPoint(0, 50))
    assert window.size() == QSize(500, height - 50)
    window.toggle()
    drag_edges(window, RIGHT, QPoint(-300, 0))
    assert window.size() == BAR_SIZE
    window.toggle()
    assert window.size() == QSize(width, height - 50)


@pytest.mark.parametrize("edge", [RIGHT, BOTTOM])
@pytest.mark.parametrize("collapsed", [False, True])
def test_resizing_one_side_on_a_small_screen_does_not_change_the_other(
    window, monkeypatch, collapsed, edge
):
    area = window.screen().availableGeometry()
    window.move(area.topLeft())
    if collapsed:
        window.toggle()
    drag_edges(window, RIGHT | BOTTOM, QPoint(200, 250))
    size = window.size()
    small = QRect(area.topLeft(), QSize(350, 280))
    monkeypatch.setattr(type(window), "available_area", lambda self: small)
    window.toggle()
    window.toggle()
    assert window.geometry() == small
    drag_edges(window, edge, QPoint(-20, -20))
    if edge == RIGHT:
        assert window.size() == QSize(330, 280)
        size.setWidth(330)
    else:
        assert window.size() == QSize(350, 260)
        size.setHeight(260)
    monkeypatch.undo()
    window.toggle()
    window.toggle()
    assert window.size() == size


@pytest.mark.parametrize("collapsed", [False, True])
def test_window_stays_on_a_screen_that_is_smaller_than_its_minimum(
    window, monkeypatch, collapsed
):
    if collapsed:
        window.toggle()
    tiny = QRect(QPoint(100, 100), QSize(150, 30))
    monkeypatch.setattr(type(window), "available_area", lambda self: tiny)
    window.toggle()
    window.toggle()
    assert window.geometry() == tiny
    for offset in (QPoint(-40, -40), QPoint(40, 40)):
        drag_edges(window, RIGHT | BOTTOM, offset)
        assert window.geometry() == tiny


def test_sizes_are_only_changed_for_one_window(window):
    drag_edges(window, RIGHT | BOTTOM, QPoint(-30, -40))
    window.toggle()
    drag_edges(window, RIGHT | BOTTOM, QPoint(30, 40))
    assert (BAR_SIZE.toTuple(), PANEL_SIZE.toTuple()) == ((200, 40), (384, 640))
    other = FloatingWindow()
    assert other.size() == PANEL_SIZE
    other.toggle()
    assert other.size() == BAR_SIZE


def test_clicking_an_edge_does_not_collapse_the_panel(window):
    drag_edges(window, RIGHT, QPoint(0, 0))
    assert window.geometry() == QRect(QPoint(200, 200), PANEL_SIZE)
    assert window.panel.isVisible()


@pytest.mark.parametrize("edges", [LEFT, TOP, LEFT | TOP])
def test_bar_returns_to_its_place_after_resizing_a_shifted_panel(window, edges):
    window.toggle()
    bar = window.geometry()
    bar.moveBottomRight(
        window.screen().availableGeometry().bottomRight() - QPoint(50, 50)
    )
    window.move(bar.topLeft())
    window.toggle()
    assert window.pos() != bar.topLeft()
    drag_edges(window, edges, QPoint(20, 20))
    window.toggle()
    assert window.geometry() == bar


def test_moving_then_resizing_does_not_restore_the_old_bar_position(window):
    window.toggle()
    window.toggle()
    start = window.mapToGlobal(QPoint(10, 10))
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(40, -30))
    send_mouse(window, QEvent.Type.MouseButtonRelease, start + QPoint(40, -30))
    drag_edges(window, RIGHT, QPoint(20, 0))
    window.toggle()
    assert window.pos() == QPoint(240, 170)


@pytest.mark.parametrize("collapsed", [False, True])
def test_right_drag_on_an_edge_does_not_resize(window, collapsed):
    if collapsed:
        window.toggle()
    size = window.size()
    start = grab(window, RIGHT)
    right = Qt.MouseButton.RightButton
    send_mouse(window, QEvent.Type.MouseButtonPress, start, right)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(50, 0), right)
    assert window.size() == size
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(50, 0), right)
    assert window.size() == size


def hover(window, edges):
    event_type = QEvent.Type.MouseMove
    send_mouse(window, event_type, grab(window, edges), Qt.MouseButton.NoButton)


@pytest.mark.parametrize("collapsed", [False, True])
def test_cursor_shows_where_the_window_can_be_resized(window, collapsed):
    if collapsed:
        window.toggle()
    view = window.bar if collapsed else window.panel
    shapes = Qt.CursorShape
    assert window.hasMouseTracking()
    for edges, shape in (
        (LEFT, shapes.SizeHorCursor),
        (BOTTOM, shapes.SizeVerCursor),
        (LEFT | TOP, shapes.SizeFDiagCursor),
        (RIGHT | BOTTOM, shapes.SizeFDiagCursor),
        (RIGHT | TOP, shapes.SizeBDiagCursor),
        (LEFT | BOTTOM, shapes.SizeBDiagCursor),
    ):
        hover(window, edges)
        assert window.cursor().shape() == shape
        # Widgets inside must not inherit the resize cursor.
        assert view.time.cursor().shape() == shapes.ArrowCursor
    hover(window, NONE)
    assert window.cursor().shape() == shapes.ArrowCursor


@pytest.mark.parametrize("can_undo", [False, True])
def test_nothing_is_cut_off_at_the_minimum_size(window, can_undo):
    window.panel.finish_button.setVisible(not can_undo)
    window.panel.undo_button.setVisible(can_undo)
    drag_edges(window, RIGHT | BOTTOM, QPoint(-900, -900))
    window.panel.set_records([("A", "11-28 18:30", "0:04:58")])
    QApplication.processEvents()
    scroll = window.panel.scroll
    needed = scroll.widget().minimumSizeHint().width()
    assert needed <= scroll.viewport().width()
    assert scroll.widget().width() <= scroll.viewport().width()
    assert scroll.verticalScrollBar().maximum() > 0
    for card in scroll.widget().findChildren(BlockCard):
        for button in card.findChildren(QAbstractButton):
            if button.isHidden():
                continue
            rect = QRect(button.mapTo(card, QPoint()), button.size())
            assert card.rect().contains(rect), button.text()
            assert button.width() >= button.minimumSizeHint().width(), button.text()


@pytest.mark.parametrize("language", strings.LANGUAGES)
@pytest.mark.parametrize("start", ["timer.start", "timer.pause", "timer.resume"])
@pytest.mark.parametrize("can_undo", [False, True])
def test_buttons_of_every_language_fit_at_the_minimum_size(
    window, use_language, language, start, can_undo
):
    use_language(language)
    window.retranslate()
    panel = window.panel
    # What the first button says before, during and after a pause.
    panel.start_button.setText(STRINGS[start])
    panel.finish_button.setVisible(not can_undo)
    panel.undo_button.setVisible(can_undo)
    drag_edges(window, RIGHT | BOTTOM, QPoint(-900, -900))
    panel.set_records([("A", "11-28 18:30", "0:04:58")])
    QApplication.processEvents()
    assert window.size() == PANEL_MIN_SIZE
    scroll = panel.scroll
    needed = scroll.widget().minimumSizeHint().width()
    assert needed <= scroll.viewport().width() == 268
    assert scroll.widget().width() <= scroll.viewport().width()
    for card in scroll.widget().findChildren(BlockCard):
        for button in card.findChildren(QAbstractButton):
            if button.isHidden():
                continue
            rect = QRect(button.mapTo(card, QPoint()), button.size())
            assert card.rect().contains(rect), button.text()
            assert button.width() >= button.minimumSizeHint().width(), button.text()


def drag_window(window, offset):
    start = window.mapToGlobal(QPoint(10, 10))
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, start + offset)
    send_mouse(window, QEvent.Type.MouseButtonRelease, start + offset)


@pytest.mark.parametrize("edges", [RIGHT, BOTTOM, RIGHT | BOTTOM])
def test_stretching_a_new_panel_to_the_screen_edge_is_not_a_snap(window, edges):
    drag_edges(window, edges, QPoint(5000, 5000))
    area = window.screen().availableGeometry()
    assert not edges & RIGHT or window.geometry().right() == area.right()
    assert not edges & BOTTOM or window.geometry().bottom() == area.bottom()
    window.toggle()
    assert window.geometry() == QRect(QPoint(200, 200), BAR_SIZE)


@pytest.mark.parametrize("on_right", [False, True])
def test_stretching_a_top_corner_panel_to_full_height_keeps_the_corner(
    window, on_right
):
    area = window.screen().availableGeometry()
    panel = window.geometry()
    panel.moveTopLeft(area.topLeft())
    if on_right:
        panel.moveRight(area.right())
    window.setGeometry(panel)
    drag_edges(window, BOTTOM, QPoint(0, 5000))
    assert window.height() == area.height()
    window.toggle()
    bar = QRect(area.topLeft(), BAR_SIZE)
    if on_right:
        bar.moveRight(area.right())
    assert window.geometry() == bar


def test_moving_a_full_height_panel_sideways_keeps_the_bar_at_the_top(window):
    area = window.screen().availableGeometry()
    window.move(200, area.top())
    drag_edges(window, BOTTOM, QPoint(0, 5000))
    assert window.height() == area.height()
    drag_window(window, QPoint(60, 0))
    window.toggle()
    assert window.geometry() == QRect(QPoint(260, area.top()), BAR_SIZE)


def test_collapsing_after_the_screen_area_shrinks_stays_on_screen(
    window, monkeypatch
):
    area = window.screen().availableGeometry()
    window.toggle()
    bar = window.geometry()
    bar.moveBottomRight(area.bottomRight() - QPoint(50, 50))
    window.move(bar.topLeft())
    window.toggle()
    smaller = QRect(area.topLeft(), QSize(640, 480))
    assert not smaller.contains(bar)
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    window.toggle()
    assert window.size() == BAR_SIZE
    assert smaller.contains(window.geometry())


def test_bar_that_does_not_fit_on_the_screen_any_more_is_smaller(
    window, monkeypatch
):
    area = window.screen().availableGeometry()
    window.toggle()
    window.setGeometry(QRect(area.topLeft(), BAR_SIZE))
    drag_edges(window, RIGHT, QPoint(5000, 0))
    assert window.width() == area.width()
    window.toggle()
    smaller = QRect(area.topLeft(), QSize(300, 250))
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    for _ in range(2):
        window.toggle()
        assert window.geometry() == QRect(area.topLeft(), QSize(300, 40))
        window.toggle()
        assert window.geometry() == smaller
    # It is as before if there is enough space again.
    monkeypatch.undo()
    window.toggle()
    assert window.size() == QSize(area.width(), 40)


def test_bar_that_becomes_larger_again_stays_on_the_screen(window, monkeypatch):
    area = window.screen().availableGeometry()
    window.toggle()
    window.setGeometry(QRect(area.topLeft(), BAR_SIZE))
    drag_edges(window, RIGHT | BOTTOM, QPoint(500, 300))
    size = window.size()
    window.toggle()
    smaller = QRect(area.topLeft(), QSize(300, 250))
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    window.toggle()
    assert window.geometry() == smaller
    monkeypatch.undo()
    # It is still small, until it expands and collapses again.
    drag_window(window, area.bottomRight() - window.geometry().bottomRight())
    assert window.geometry().bottomRight() == area.bottomRight()
    assert window.size() == smaller.size()
    window.toggle()
    window.toggle()
    assert window.size() == size
    assert area.contains(window.geometry())


@pytest.mark.parametrize("resizes", [False, True])
def test_bar_does_not_return_to_another_screen(window, monkeypatch, resizes):
    window.toggle()
    window.toggle()
    assert window.geometry() == QRect(QPoint(200, 200), PANEL_SIZE)
    # For example, Windows does this if the old screen was removed.
    other = QRect(1000, 900, 1200, 1000)
    monkeypatch.setattr(type(window), "available_area", lambda self: other)
    window.move(1100, 1000)
    if resizes:
        drag_edges(window, LEFT | TOP, QPoint(-50, -60))
        assert window.pos() == QPoint(1050, 940)
    window.toggle()
    assert window.geometry() == QRect(QPoint(1100, 1000), BAR_SIZE)


def use_area(monkeypatch, window, area):
    """Make the window act as if it was on a screen with this area."""
    monkeypatch.setattr(type(window), "available_area", lambda self: area)


BIG = QRect(0, 0, 1920, 1032)
SMALL = QRect(0, 0, 1280, 720)


@pytest.mark.parametrize("moves", [False, True])
def test_bar_of_a_narrowed_panel_stays_on_a_smaller_screen(
    window, monkeypatch, moves
):
    use_area(monkeypatch, window, BIG)
    window.toggle()
    window.setGeometry(QRect(BIG.topLeft(), BAR_SIZE))
    drag_edges(window, RIGHT, QPoint(1300, 0))
    assert window.size() == QSize(1500, 40)
    use_area(monkeypatch, window, SMALL)
    window.toggle()
    assert window.geometry() == QRect(0, 0, 1280, 640)
    if moves:
        drag_window(window, QPoint(0, 40))
        assert window.geometry() == QRect(0, 40, 1280, 640)
    drag_edges(window, RIGHT, QPoint(-700, 0))
    window.toggle()
    assert window.geometry() == QRect(0, 40 if moves else 0, 1280, 40)


def test_bar_of_a_shortened_panel_stays_on_a_smaller_screen(window, monkeypatch):
    use_area(monkeypatch, window, BIG)
    window.toggle()
    window.setGeometry(QRect(BIG.topLeft(), BAR_SIZE))
    drag_edges(window, BOTTOM, QPoint(0, 900))
    assert window.size() == QSize(200, 940)
    use_area(monkeypatch, window, SMALL)
    window.toggle()
    drag_window(window, QPoint(40, 0))
    assert window.geometry() == QRect(40, 0, 384, 720)
    drag_edges(window, BOTTOM, QPoint(0, -300))
    window.toggle()
    assert window.geometry() == QRect(40, 0, 200, 720)


@pytest.mark.parametrize("edge", [RIGHT, BOTTOM])
def test_bar_of_a_panel_larger_than_the_screen_stays_visible(
    window, monkeypatch, edge
):
    use_area(monkeypatch, window, BIG)
    window.move(BIG.topLeft())
    drag_edges(window, edge, QPoint(1100, 1012 - PANEL_SIZE.height()))
    use_area(monkeypatch, window, SMALL)
    # Larger than the screen, so it attaches to the right or bottom edge.
    drag_window(window, QPoint(200, 0) if edge == RIGHT else QPoint(0, 200))
    if edge == RIGHT:
        assert window.geometry() == QRect(-204, 0, 1484, 640)
    else:
        assert window.geometry() == QRect(0, -292, 384, 1012)
    window.toggle()
    assert window.geometry() == QRect(SMALL.topLeft(), BAR_SIZE)


@pytest.mark.parametrize("edge", [RIGHT, BOTTOM])
def test_touching_an_edge_of_a_larger_panel_does_not_keep_its_size(
    window, monkeypatch, edge
):
    use_area(monkeypatch, window, BIG)
    window.move(BIG.topLeft())
    window.toggle()
    grow, along = (QPoint(300, 0), QPoint(0, 1))
    if edge == BOTTOM:
        grow, along = (QPoint(0, 700), QPoint(1, 0))
    drag_edges(window, edge, grow)
    window.toggle()
    larger = PANEL_SIZE.expandedTo(BAR_SIZE + QSize(grow.x(), grow.y()))
    assert larger != PANEL_SIZE
    assert window.size() == larger
    # Only resizing panels start at once, so this can still change the size.
    drag_edges(window, edge, along)
    assert window.size() == larger
    window.toggle()
    drag_edges(window, edge, -grow)
    assert window.size() == BAR_SIZE
    window.toggle()
    assert window.size() == PANEL_SIZE


@pytest.mark.parametrize("edge", [RIGHT, BOTTOM])
@pytest.mark.parametrize("collapsed", [False, True])
def test_touching_an_edge_on_a_smaller_screen_does_not_keep_its_size(
    window, monkeypatch, collapsed, edge
):
    use_area(monkeypatch, window, BIG)
    window.move(BIG.topLeft())
    if collapsed:
        window.toggle()
    panel = QPoint(1100, 1012 - PANEL_SIZE.height())
    drag_edges(window, edge, QPoint(1300, 900) if collapsed else panel)
    size = window.size()
    if edge == RIGHT:
        assert size.width() == (1500 if collapsed else 1484)
    else:
        assert size.height() == (940 if collapsed else 1012)
    use_area(monkeypatch, window, SMALL)
    window.toggle()
    window.toggle()
    limited = window.size()
    assert limited == size.boundedTo(SMALL.size())
    # Bars only start to resize after the drag distance of the system.
    distance = 12 if collapsed else 1
    drag_edges(
        window, edge, QPoint(0, distance) if edge == RIGHT else QPoint(distance, 0)
    )
    assert window.size() == limited
    use_area(monkeypatch, window, BIG)
    window.toggle()
    window.toggle()
    assert window.size() == size


def test_shortened_bar_keeps_its_place_on_the_bottom_edge(window):
    area = window.screen().availableGeometry()
    window.toggle()
    bar = QRect(QPoint(), BAR_SIZE)
    bar.moveBottomLeft(area.bottomLeft() + QPoint(200, 0))
    window.setGeometry(bar)
    start = grab(window, BOTTOM)
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    # Beyond the drag distance of the system first, so it is not a click.
    for offset in (QPoint(0, -20), QPoint(0, -8)):
        send_mouse(window, QEvent.Type.MouseMove, start + offset)
    send_mouse(window, QEvent.Type.MouseButtonRelease, start + QPoint(0, -8))
    bar.setBottom(area.bottom() - 8)
    assert window.geometry() == bar
    window.toggle()
    window.toggle()
    assert window.geometry() == bar

