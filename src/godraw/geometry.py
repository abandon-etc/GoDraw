import math

from PySide6.QtCore import QPoint, QRect, QSize, Qt

SNAP_DISTANCE = 30
RESIZE_MARGIN = 6
RESIZE_CORNER = 16


def edges_at(position: QPoint, size: QSize) -> Qt.Edge:
    """Return the edges to resize when the window is grabbed at position."""

    def within(distance: int) -> Qt.Edge:
        edges = Qt.Edge(0)
        if position.x() < distance:
            edges |= Qt.Edge.LeftEdge
        elif position.x() >= size.width() - distance:
            edges |= Qt.Edge.RightEdge
        if position.y() < distance:
            edges |= Qt.Edge.TopEdge
        elif position.y() >= size.height() - distance:
            edges |= Qt.Edge.BottomEdge
        return edges

    # Corners reach further along the border so they are easier to grab. But
    # if the window is small, leave at least half of each side.
    corner = min(RESIZE_CORNER, size.width() // 4, size.height() // 4)
    return within(corner) if within(RESIZE_MARGIN) else Qt.Edge(0)


def capsule_edges_at(position: QPoint, size: QSize) -> Qt.Edge:
    """Like edges_at(), for a window whose shorter sides are half circles.

    Nothing is drawn where its corners would be, so the middle of each half
    of an end resizes both ways instead.
    """
    radius = min(size.width(), size.height()) / 2
    # From the middle of the pixel to the nearest point between the middles
    # of the two half circles.
    x, y = position.x() + 0.5, position.y() + 0.5
    across = x - min(max(x, radius), size.width() - radius)
    down = y - min(max(y, radius), size.height() - radius)
    # Windows also gives the window the mouse on the outermost pixels of an
    # end, of which the half circle covers only a part.
    if not radius - RESIZE_MARGIN <= math.hypot(across, down) <= radius + 1:
        return Qt.Edge(0)
    near, far = sorted((abs(across), abs(down)))
    # Between 22 and 68 degrees around a quarter of a circle.
    both = 5 * near >= 2 * far
    edges = Qt.Edge(0)
    if both or abs(across) > abs(down):
        edges |= Qt.Edge.LeftEdge if across < 0 else Qt.Edge.RightEdge
    if both or abs(down) > abs(across):
        edges |= Qt.Edge.TopEdge if down < 0 else Qt.Edge.BottomEdge
    return edges


def edge_resized(
    start: QRect, edges: Qt.Edge, offset: QPoint, minimum: QSize, area: QRect
) -> QRect:
    """Move the given edges by offset, within the minimum size and area."""
    result = QRect(start)
    if edges & Qt.Edge.LeftEdge:
        left = max(start.left() + offset.x(), area.left())
        result.setLeft(min(left, start.right() - minimum.width() + 1))
    elif edges & Qt.Edge.RightEdge:
        right = min(start.right() + offset.x(), area.right())
        result.setRight(max(right, start.left() + minimum.width() - 1))
    if edges & Qt.Edge.TopEdge:
        top = max(start.top() + offset.y(), area.top())
        result.setTop(min(top, start.bottom() - minimum.height() + 1))
    elif edges & Qt.Edge.BottomEdge:
        bottom = min(start.bottom() + offset.y(), area.bottom())
        result.setBottom(max(bottom, start.top() + minimum.height() - 1))
    return result


def snapped(window: QRect, area: QRect) -> QRect:
    """Attach the window to nearby edges of area; off-screen counts as nearby."""
    result = QRect(window)
    if result.left() - area.left() <= SNAP_DISTANCE:
        result.moveLeft(area.left())
    elif area.right() - result.right() <= SNAP_DISTANCE:
        result.moveRight(area.right())
    if result.top() - area.top() <= SNAP_DISTANCE:
        result.moveTop(area.top())
    elif area.bottom() - result.bottom() <= SNAP_DISTANCE:
        result.moveBottom(area.bottom())
    return result


def resized(window: QRect, size: QSize, area: QRect) -> QRect:
    """Resize the window, keeping it on screen and attached to its edges.

    If it touches two opposite edges, it stays at the left or top one.
    """
    result = QRect(window.topLeft(), size)
    on_right = window.right() == area.right() and window.left() > area.left()
    on_bottom = window.bottom() == area.bottom() and window.top() > area.top()
    if on_right or result.right() > area.right():
        result.moveRight(area.right())
    if on_bottom or result.bottom() > area.bottom():
        result.moveBottom(area.bottom())
    # Last, so that a window larger than the screen stays at its left or top.
    result.moveLeft(max(result.left(), area.left()))
    result.moveTop(max(result.top(), area.top()))
    return result
