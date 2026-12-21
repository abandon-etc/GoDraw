"""What is drawn around a control in the own look of GoDraw is as round as
the control: the frame of the keyboard, and the mark of where a section
that is dragged would go."""

import pytest
from PySide6.QtCore import QEvent, QRect
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from godraw.breakdown_view import Expander
from godraw.buttons import OWN_ICON_RADIUS
from godraw.controls import ROW_RADIUS, LookCheckBox
from godraw.focus import INNER, MARGIN, RADIUS, FocusFrame, frame_radius
from godraw.navigation import OPEN_RADIUS, PageButton
from godraw.records_page import EditButton
from godraw.sections_list import Grip, SectionsList
from godraw.theme import OWN_ACCENT, background
from godraw.views import RECORD_RADIUS, RecordCard
from test_own_buttons import looks  # noqa: F401
from test_own_checks import check_box
from test_own_look import near, over


class Round(QWidget):
    own_radius = 20


@pytest.fixture
def framed(app):
    """Show a frame around a widget of a size, on what has the color of a
    page, until the test ends."""
    holders = []

    def show(widget, size, dark=False):
        holder = QWidget()
        palette = holder.palette()
        palette.setColor(QPalette.ColorRole.Window, background(dark, 0))
        holder.setPalette(palette)
        holder.setAutoFillBackground(True)
        holder.resize(200, 120)
        widget.setParent(holder)
        widget.setGeometry(QRect(20, 20, *size))
        frame = FocusFrame(holder)
        holder.show()
        frame.setWidget(widget)
        for _ in range(3):
            QApplication.processEvents()
        holders.append(holder)
        place = widget.geometry().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        assert frame.geometry() == place
        # For what looks at the same frame again.
        show.again = lambda: holder.grab().toImage().copy(place)
        show.frame = frame
        return show.again()

    yield show
    for holder in holders:
        holder.close()
        holder.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def corners(image, x, y):
    right, bottom = image.width() - 1 - x, image.height() - 1 - y
    points = (x, y), (right, y), (x, bottom), (right, bottom)
    return [image.pixelColor(*point) for point in points]


def test_frame_of_the_look_of_windows_is_round_by_7_around_everything(looks):
    looks("windows")
    assert RADIUS == 7
    for control in (QPushButton(), LookCheckBox(), Round(), None):
        for height in (26, 38, 80):
            assert frame_radius(control, height) == 7


def test_frame_of_the_own_look_has_ends_that_are_half_circles(looks):
    looks("godraw")
    # Around buttons, switches and sliders, which are like that themselves.
    for height in (26, 38, 46):
        assert frame_radius(QPushButton(), height) == height / 2
        assert frame_radius(None, height) == height / 2


def test_frame_of_the_own_look_is_as_round_as_what_says_how_round_it_is(looks):
    looks("godraw")
    assert (RecordCard.own_radius, PageButton.own_radius) == (RECORD_RADIUS, OPEN_RADIUS)
    assert (RECORD_RADIUS, OPEN_RADIUS, LookCheckBox.own_radius) == (8, 10, 6)
    # 3 further out, like the frame is.
    assert MARGIN == 3
    assert frame_radius(LookCheckBox(), 26) == 9
    assert frame_radius(Round(), 80) == 23
    # But no rounder than half circles.
    assert frame_radius(Round(), 30) == 15


def test_frame_is_no_rounder_than_buttons_that_are_not_round_in_the_own_look(app, looks):
    looks("godraw")
    # These are filled under the pointer, with corners of 5.
    assert OWN_ICON_RADIUS == 5
    holder = QWidget()
    for button, height in ((EditButton(holder), 28), (Grip("a"), 24)):
        assert "border-radius:5px" in button.styleSheet()
        assert button.own_radius == 5 and button.height() == height
        assert frame_radius(button, height + 2 * MARGIN) == 8
    # And this one draws corners of 4 under the pointer.
    assert Expander.own_radius == 4
    assert frame_radius(Expander, 38) == 7
    looks("windows")
    assert frame_radius(Expander, 38) == RADIUS


def test_frame_around_a_button_of_the_own_look_is_drawn_with_round_ends(dark, looks, framed):
    looks("windows")
    usual = framed(QWidget(), (90, 32), dark)
    # The corners of 7 of the look of Windows have a line here.
    assert not any(near(color, background(dark, 0), 30) for color in corners(usual, 3, 1))
    # And nothing of them is drawn over the control itself, like Qt has it.
    assert all(color == background(dark, 0) for color in corners(usual, 3, 3))
    looks("godraw")
    # Around something that draws nothing, and has ends like a button.
    image = framed(QWidget(), (90, 32), dark)
    behind, accent = background(dark, 0), QColor(OWN_ACCENT[dark])
    # 38 high: nothing is where less round corners would be.
    for x, y in ((3, 1), (1, 3), (2, 2), (1, 8), (8, 1)):
        assert all(color == behind for color in corners(image, x, y)), (x, y)
    # The line is 2 wide at the ends, where its outermost points are a
    # little fainter, and in the middle of the sides.
    middle = image.height() // 2
    for x in (0, 1, image.width() - 2, image.width() - 1):
        assert near(image.pixelColor(x, middle), accent, 10), x
    for y in (0, 1, image.height() - 2, image.height() - 1):
        assert near(image.pixelColor(45, y), accent, 3), y
    # The inner line is 1 wide, next to that, and has such ends too:
    # nothing is where it has its corners in the look of Windows.
    inner = over(INNER[dark], behind)
    assert not near(inner, behind, 8)
    for x in (2, image.width() - 3):
        assert near(image.pixelColor(x, middle), inner, 10), x
    for y in (2, image.height() - 3):
        assert near(image.pixelColor(45, y), inner, 3), y
    for x, y in ((3, 3), (4, 4), (3, 5), (5, 3)):
        assert all(color == behind for color in corners(image, x, y)), (x, y)
    assert all(color == behind for color in corners(image, 5, middle))
    # All of the round ends is drawn, also where they are over the
    # corners of the control, which Qt would leave out.
    assert all(near(color, accent, 40) for color in corners(image, 6, 6))
    for x, y in ((4, 9), (9, 4)):
        assert all(near(color, accent, 60) for color in corners(image, x, y)), (x, y)
    assert all(near(color, inner, 60) for color in corners(image, 7, 7))


def test_frame_around_a_check_box_of_the_own_look_is_round_by_9(dark, looks, framed):
    looks("godraw")
    image = framed(check_box(), (20, 20), dark)
    behind = background(dark, 0)
    assert image.size().toTuple() == (26, 26)
    # Rounder than the 7 of the look of Windows, where this is the line.
    assert all(color == behind for color in corners(image, 2, 1))
    # And less round than half circles of 13, which would not be here yet.
    assert not any(near(color, behind, 30) for color in corners(image, 9, 0))
    # The line goes on around the corners of the box.
    accent = QColor(OWN_ACCENT[dark])
    assert all(near(color, accent, 40) for color in corners(image, 3, 3))


def test_frame_that_is_shown_follows_the_look(dark, looks, framed):
    looks("windows")
    usual = framed(QWidget(), (90, 32), dark)
    looks("godraw")
    framed.frame.update()
    QApplication.processEvents()
    accent = QColor(OWN_ACCENT[dark])
    # With all of its round ends, at once.
    assert all(near(color, accent, 40) for color in corners(framed.again(), 6, 6))
    looks("windows")
    framed.frame.update()
    QApplication.processEvents()
    assert framed.again() == usual


def test_mark_of_the_list_of_sections_is_as_round_as_its_rows(app, looks):
    marks = {}
    for look in ("windows", "godraw"):
        looks(look)
        view = SectionsList()
        marks[look] = view.drop_mark.radius
        view.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert marks == {"windows": 4, "godraw": ROW_RADIUS}
    assert ROW_RADIUS == 10
