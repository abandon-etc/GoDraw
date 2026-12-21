"""The check box in the own look of GoDraw: a box with rounder corners,
which has a thin line around it, or is in the accent with a check mark
when it is checked."""

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from godraw.controls import LookCheckBox
from godraw.records import Record, Source
from godraw.records_page import RecordRow
from godraw.theme import OWN_ACCENT, OWN_SECONDARY, block, ink, on_accent
from test_own_buttons import looks, on_block  # noqa: F401
from test_own_look import furthest, near, over, seen

ACCENT = QColor("#c04060"), QColor("#40c060")
RECORD = Record(7, "s", Source.MANUAL, "A", "x", "2026-12-03", 0, 60_000, 60_000)
# What the pointer does to a box: whether it is over it, and pressing it.
STATES = {"usual": (False, False), "under the pointer": (True, False), "pressed": (True, True)}


def check_box(checked=False, colors=ACCENT):
    """A box like that of a row of the records."""
    box = LookCheckBox()
    box.setChecked(checked)
    if colors:
        box.setCheckedColor(*colors)
    return box


def picture(holder, box, state="usual"):
    over, pressed = STATES[state]
    box.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, over)
    box.setDown(pressed)
    box.update()
    for _ in range(3):
        QApplication.processEvents()
    return seen(holder, box)


def corners(image, x, y):
    """A point near the top left corner of a picture, and the same point
    near each of the others."""
    right, bottom = image.width() - 1 - x, image.height() - 1 - y
    points = (x, y), (right, y), (x, bottom), (right, bottom)
    return [image.pixelColor(*point) for point in points]


def edges(image, inset):
    """The points in the middle of each side of a picture, this far in."""
    last, middle = image.width() - 1 - inset, image.width() // 2
    points = (middle, inset), (middle, last), (inset, middle), (last, middle)
    return [image.pixelColor(*point) for point in points]


@pytest.mark.parametrize(
    "state, part", [("usual", 100), ("under the pointer", 90), ("pressed", 80)]
)
def test_checked_box_of_the_own_look_is_in_the_accent(dark, looks, on_block, state, part):
    looks("godraw")
    box = check_box(checked=True)
    image = picture(on_block(box, dark), box, state)
    behind = block(dark, 0)
    color = QColor(ACCENT[dark])
    color.setAlphaF(part / 100)
    fill = over(color, behind)
    # 18 wide and high in the middle of its room, without a line.
    assert all(color == behind for color in edges(image, 0))
    assert all(near(color, fill) for color in edges(image, 1))
    assert all(near(color, fill) for color in edges(image, 3))
    # Its corners are round by 6: nothing is where those of the library
    # would be.
    for x, y in ((1, 1), (2, 1), (1, 2)):
        assert all(color == behind for color in corners(image, x, y)), (x, y)
    for x, y in ((3, 1), (1, 3)):
        assert all(near(color, behind, 3) for color in corners(image, x, y)), (x, y)
    # And the box is where rounder ones would not be yet.
    for x, y in ((4, 1), (1, 4)):
        assert not any(near(color, behind, 30) for color in corners(image, x, y)), (x, y)
    assert all(near(color, fill) for color in corners(image, 3, 3))
    assert all(near(color, fill) for color in corners(image, 1, 7))


def test_check_mark_of_the_own_look_can_be_read_on_the_accent(dark, looks, on_block):
    looks("godraw")
    box = check_box(checked=True)
    image = picture(on_block(box, dark), box)
    fill, mark = QColor(ACCENT[dark]), on_accent(dark)
    # In the middle, 7 wide and 5 high, with a line that is nearly 2 wide.
    middle = QRect(5, 6, 10, 8)
    assert near(furthest(image.copy(middle), fill), mark, 60)
    drawn = [
        (x, y)
        for x in range(20)
        for y in range(20)
        if not near(image.pixelColor(x, y), fill, 12) and 3 <= x <= 16 and 3 <= y <= 16
    ]
    assert len(drawn) > 12
    assert all(middle.contains(x, y) for x, y in drawn), drawn
    # It goes down from the left, and further up to the right.
    left = min(drawn)
    lowest = max(drawn, key=lambda point: point[1])
    right = max(drawn)
    assert left[0] < lowest[0] < right[0]
    assert right[1] < left[1] < lowest[1]


@pytest.mark.parametrize("state, part", [("usual", 0), ("under the pointer", 6), ("pressed", 10)])
def test_box_of_the_own_look_that_is_not_checked_has_a_thin_line(
    dark, looks, on_block, state, part
):
    looks("godraw")
    box = check_box()
    image = picture(on_block(box, dark), box, state)
    behind = block(dark, 0)
    inside = over(ink(dark, part), behind)
    line = QColor(OWN_SECONDARY[dark])
    assert all(color == behind for color in edges(image, 0))
    # A line of a little more than 1, in the color of text that is less
    # important.
    assert all(near(color, line, 3) for color in edges(image, 1))
    assert all(near(color, inside) for color in edges(image, 3))
    assert near(image.pixelColor(10, 10), inside)
    # Its corners are as round as those of a box that is checked.
    for x, y in ((1, 1), (2, 1), (1, 2)):
        assert all(color == behind for color in corners(image, x, y)), (x, y)
    for x, y in ((4, 1), (1, 4)):
        assert not any(near(color, behind, 30) for color in corners(image, x, y)), (x, y)
    assert all(near(color, inside) for color in corners(image, 4, 4))


def test_box_of_the_own_look_has_the_color_that_it_was_given_or_the_accent(
    dark, looks, on_block
):
    looks("godraw")
    box = check_box(checked=True, colors=None)
    image = picture(on_block(box, dark), box)
    assert image.pixelColor(3, 10) == OWN_ACCENT[dark]
    box.setCheckedColor(*ACCENT)
    assert picture(box.parentWidget(), box).pixelColor(3, 10) == ACCENT[dark]


@pytest.mark.parametrize("checked", [False, True])
@pytest.mark.parametrize("state", STATES)
def test_check_box_of_the_own_look_is_not_that_of_the_look_of_windows(
    dark, looks, on_block, checked, state
):
    looks("windows")
    box = check_box(checked)
    holder = on_block(box, dark)
    windows = picture(holder, box, state)
    looks("godraw")
    assert picture(holder, box, state) != windows
    looks("windows")
    assert picture(holder, box, state) == windows


def test_check_box_is_as_large_in_both_looks(looks):
    for look in ("windows", "godraw"):
        looks(look)
        box = LookCheckBox()
        assert box.size() == box.minimumSize() == box.maximumSize() == QSize(20, 20)


def test_rows_of_the_records_have_the_check_box_of_the_look(app):
    row = RecordRow(RECORD)
    try:
        assert isinstance(row.check, LookCheckBox)
    finally:
        row.deleteLater()
