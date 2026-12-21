"""The window that reminds the user to draw again in the own look of
GoDraw: a block with a faint line around it and round corners."""

import pytest
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication

from godraw.floating_window import CORNER_RADIUS
from godraw.reminder_window import ReminderWindow
from godraw.theme import BACKGROUND, BORDER, OWN_POPUP_RADIUS, block, ink
from helpers import contrast
from test_own_buttons import looks  # noqa: F401
from test_own_editor import corners
from test_own_look import edge, near
from test_own_menus import mirrored
from test_reminder_window import extreme


@pytest.fixture
def popup(app, looks):
    widget = ReminderWindow()
    widget.set_minutes(5)
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def seen(popup):
    popup.show()
    for _ in range(3):
        QApplication.processEvents()
    return popup.grab().toImage()


def test_reminder_is_a_block_with_a_faint_line_in_the_own_look(dark, looks, popup):
    looks("godraw")
    image = seen(popup)
    fill = block(dark, 0)
    assert fill != BACKGROUND[dark]
    wide, high = image.width(), image.height()
    # The line is 1 wide, on the outermost points, and over half of the
    # block there. Nothing is behind it.
    line = edge(ink(dark, 12), fill)
    for x, y in ((0, high // 2), (wide - 1, high // 2), (wide // 2, 0), (wide // 2, high - 1)):
        assert near(image.pixelColor(x, y), line, 2), (x, y)
    for x, y in ((1, high // 2), (wide - 2, high // 2), (wide // 2, 1), (wide // 2, high - 2)):
        assert image.pixelColor(x, y) == fill, (x, y)
    # Its corners are round by 18: next to each other, a point that is
    # outside and one that is inside.
    assert OWN_POPUP_RADIUS == 18
    for point in corners(image, 0) + corners(image, 4):
        assert image.pixelColor(*point).alpha() == 0, point
    for point in corners(image, 7):
        assert image.pixelColor(*point) == fill, point
    # And its line is where they are over: rounder ones would not have
    # reached the edge there.
    for x, y in ((17, 0), (0, 17)):
        assert all(color.alpha() > 100 for color in mirrored(image, x, y)), (x, y)


def test_reminder_can_be_read_in_the_own_look(dark, looks, popup):
    looks("godraw")
    image = seen(popup)
    fill = block(dark, 0)
    for widget in (popup.title, popup.text):
        text = extreme(image, widget.geometry(), fill)
        assert contrast(text, fill) > 7
        # In the color of the ink, not in black or white.
        assert near(text, ink(dark, 100), 2)


def test_reminder_is_as_it_was_in_the_look_of_windows(dark, looks, popup):
    looks("windows")
    usual = seen(popup)
    assert CORNER_RADIUS == 8
    # Where the corners of the own look have not begun yet.
    for point in corners(usual, 4):
        assert usual.pixelColor(*point) == BACKGROUND[dark], point
    line = edge(BORDER[dark], BACKGROUND[dark])
    assert near(usual.pixelColor(0, usual.height() // 2), line, 2)
    looks("godraw")
    popup.restyle()
    assert seen(popup) != usual
    looks("windows")
    popup.restyle()
    assert seen(popup) == usual


def test_all_of_the_reminder_is_drawn_again_for_another_look(looks, popup):
    painted = []

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                painted.append(event.rect())
            return False

    looks("godraw", handwriting=False)
    seen(popup)
    watcher = Filter()
    popup.installEventFilter(watcher)
    try:
        popup.restyle()
        for _ in range(3):
            QApplication.processEvents()
        # Not only what is behind its texts, but its line and corners too.
        assert painted == [popup.rect()]
    finally:
        popup.removeEventFilter(watcher)
