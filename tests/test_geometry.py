import math

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt

from godraw.geometry import capsule_edges_at, resized, snapped

# A non-zero origin catches code that assumes the screen starts at (0, 0).
AREA = QRect(100, 50, 1000, 800)
WINDOW = QSize(200, 100)
FAR_RIGHT = 100 + 1000 - 200
FAR_BOTTOM = 50 + 800 - 100


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        ((500, 400), (500, 400)),
        ((130, 400), (100, 400)),
        ((131, 400), (131, 400)),
        ((FAR_RIGHT - 30, 400), (FAR_RIGHT, 400)),
        ((FAR_RIGHT - 31, 400), (FAR_RIGHT - 31, 400)),
        ((500, 80), (500, 50)),
        ((500, 81), (500, 81)),
        ((500, FAR_BOTTOM - 30), (500, FAR_BOTTOM)),
        ((500, FAR_BOTTOM - 31), (500, FAR_BOTTOM - 31)),
        ((110, 60), (100, 50)),
        ((FAR_RIGHT - 5, FAR_BOTTOM - 5), (FAR_RIGHT, FAR_BOTTOM)),
    ],
)
def test_snaps_only_within_30_pixels(start, expected):
    result = snapped(QRect(QPoint(*start), WINDOW), AREA)
    assert result == QRect(QPoint(*expected), WINDOW)


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        ((-500, -500), (100, 50)),
        ((5000, 5000), (FAR_RIGHT, FAR_BOTTOM)),
    ],
)
def test_snap_brings_offscreen_window_back(start, expected):
    result = snapped(QRect(QPoint(*start), WINDOW), AREA)
    assert result == QRect(QPoint(*expected), WINDOW)


def test_resize_keeps_top_left_when_not_on_an_edge():
    result = resized(QRect(QPoint(300, 200), WINDOW), QSize(300, 400), AREA)
    assert result == QRect(300, 200, 300, 400)


def test_resize_stays_attached_to_right_and_bottom_edges():
    small = QRect(QPoint(FAR_RIGHT, FAR_BOTTOM), WINDOW)
    large = resized(small, QSize(300, 400), AREA)
    assert large.size() == QSize(300, 400)
    assert large.bottomRight() == AREA.bottomRight()
    assert resized(large, WINDOW, AREA) == small


def test_growing_near_an_edge_stays_on_screen():
    start = QRect(QPoint(FAR_RIGHT - 50, FAR_BOTTOM - 50), WINDOW)
    result = resized(start, QSize(300, 400), AREA)
    assert result.size() == QSize(300, 400)
    assert AREA.contains(result)


def test_shrinking_from_both_opposite_edges_stays_at_the_top_left():
    assert resized(AREA, WINDOW, AREA) == QRect(AREA.topLeft(), WINDOW)


@pytest.mark.parametrize(
    ("start", "area", "expected"),
    [
        # Larger than the screen, then attached to its right or bottom edge.
        (QRect(-204, 0, 1484, 512), QRect(0, 0, 1280, 720), QRect(0, 0, 200, 40)),
        (QRect(0, -292, 384, 1012), QRect(0, 0, 1280, 720), QRect(0, 0, 200, 40)),
        (QRect(80, 0, 1100, 300), AREA, QRect(100, 50, 200, 40)),
        (QRect(-50, -30, 100, 100), AREA, QRect(100, 50, 200, 40)),
        # Moved back from the right and bottom, or kept attached there.
        (QRect(1050, 840, 50, 10), AREA, QRect(900, 810, 200, 40)),
        (QRect(800, 650, 300, 200), AREA, QRect(900, 810, 200, 40)),
        (QRect(300, 200, 400, 300), AREA, QRect(300, 200, 200, 40)),
    ],
)
def test_resized_keeps_the_window_on_the_screen(start, area, expected):
    assert resized(start, QSize(200, 40), area) == expected


LEFT, RIGHT = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
TOP, BOTTOM = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
NONE = Qt.Edge(0)


@pytest.mark.parametrize("height", [40, 60, 80])
def test_round_ends_of_a_capsule_are_its_corners(height):
    size = QSize(300, height)
    radius = height / 2
    for center, side, edge in ((radius, -1, LEFT), (300 - radius, 1, RIGHT)):
        for up, other in ((-1, TOP), (1, BOTTOM)):
            # Halfway around a quarter of a circle: 3 inside the outline, 3
            # outside of it, and further inside than the margin.
            for far, edges in ((radius - 3, edge | other), (radius + 3, NONE)):
                across = far * 0.7071
                point = QPoint(int(center + side * across), int(radius + up * across))
                assert capsule_edges_at(point, size) == edges, (point, far)
            across = (radius - 10) * 0.7071
            point = QPoint(int(center + side * across), int(radius + up * across))
            assert capsule_edges_at(point, size) == NONE
    # Where an end is furthest out, and where it meets a straight side.
    middle = height // 2
    assert capsule_edges_at(QPoint(2, middle), size) == LEFT
    assert capsule_edges_at(QPoint(297, middle), size) == RIGHT
    assert capsule_edges_at(QPoint(middle - 2, 2), size) == TOP
    assert capsule_edges_at(QPoint(300 - middle + 1, height - 3), size) == BOTTOM
    # The straight sides, as far in as the margin, and what is between them.
    assert capsule_edges_at(QPoint(150, 2), size) == TOP
    assert capsule_edges_at(QPoint(150, height - 3), size) == BOTTOM
    assert capsule_edges_at(QPoint(150, 0), size) == TOP
    assert capsule_edges_at(QPoint(150, 5), size) == TOP
    assert capsule_edges_at(QPoint(150, height - 6), size) == BOTTOM
    assert capsule_edges_at(QPoint(150, height - 1), size) == BOTTOM
    assert capsule_edges_at(QPoint(150, 6), size) == NONE
    assert capsule_edges_at(QPoint(150, height - 7), size) == NONE
    assert capsule_edges_at(QPoint(150, middle), size) == NONE
    # Where a window with corners has them, nothing is drawn.
    for x, y in ((0, 0), (2, 2), (297, 2), (2, height - 3), (299, height - 1)):
        assert capsule_edges_at(QPoint(x, y), size) == NONE


@pytest.mark.parametrize(
    ("degrees", "edges"),
    [(15, LEFT), (30, LEFT | TOP), (45, LEFT | TOP), (60, LEFT | TOP), (75, TOP)],
)
def test_middle_half_of_a_quarter_of_an_end_is_a_corner(degrees, edges):
    # From where the end is furthest out, around to its straight side, 3
    # inside the outline.
    angle = math.radians(degrees)
    point = QPoint(int(40 - 37 * math.cos(angle)), int(40 - 37 * math.sin(angle)))
    assert capsule_edges_at(point, QSize(300, 80)) == edges


def test_pixels_that_an_end_only_partly_covers_resize_too():
    size = QSize(300, 40)
    # Windows gives the mouse to the window there. Their middles are less
    # than a pixel outside of the half circle of 20.
    assert capsule_edges_at(QPoint(5, 5), size) == LEFT | TOP
    assert capsule_edges_at(QPoint(294, 34), size) == RIGHT | BOTTOM
    # Nothing of these is covered.
    assert capsule_edges_at(QPoint(4, 4), size) == NONE
    assert capsule_edges_at(QPoint(295, 35), size) == NONE


def test_capsule_that_is_higher_than_wide_has_its_ends_above_and_below():
    size = QSize(200, 400)
    across = 97 * 0.7071
    for side, edge in ((-1, LEFT), (1, RIGHT)):
        for center, up, other in ((100, -1, TOP), (300, 1, BOTTOM)):
            point = QPoint(int(100 + side * across), int(center + up * across))
            assert capsule_edges_at(point, size) == edge | other
    assert capsule_edges_at(QPoint(100, 2), size) == TOP
    assert capsule_edges_at(QPoint(100, 397), size) == BOTTOM
    assert capsule_edges_at(QPoint(2, 200), size) == LEFT
    assert capsule_edges_at(QPoint(197, 200), size) == RIGHT
    assert capsule_edges_at(QPoint(100, 200), size) == NONE
    assert capsule_edges_at(QPoint(2, 2), size) == NONE
