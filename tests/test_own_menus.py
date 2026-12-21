"""The menus in the own look of GoDraw: a block with a line around it and
rounder corners, whose texts have the color of its ink."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from godraw.buttons import TEXT_PRIMARY
from godraw.menus import FILL, Menu
from godraw.theme import OWN_MENU_RADIUS, block, ink, use_dark
from helpers import send_mouse
from test_own_buttons import looks  # noqa: F401
from test_own_fields import count
from test_own_look import edge, furthest, near, over

TEXTS = "First", "Second", "Third"
# What the library has for its menus.
LIBRARY_FILL = QColor(249, 249, 249), QColor(43, 43, 43)
LIBRARY_TEXT = QColor("black"), QColor("white")



@pytest.fixture
def opened(app):
    """Show menus, each as wide as its texts, until the test ends. They
    are without their shadow, which would be behind their outermost points."""
    menus = []

    def show(menu=None, disabled=()):
        if menu is None:
            menu = Menu()
            for text in TEXTS:
                menu.add_action(text).setEnabled(text not in disabled)
        menus.append(menu)
        menu.view.setGraphicsEffect(None)
        menu.exec(QPoint(100, 100), animate=False)
        settle()
        assert menu.isVisible()
        return menu

    yield show
    for menu in menus:
        menu.close()
        menu.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def settle():
    for _ in range(5):
        QApplication.processEvents()


def seen(menu):
    """The list of a menu as it is drawn, without the room that the menu
    has around it for its shadow."""
    settle()
    return menu.grab().toImage().copy(menu.view.geometry())


def row(menu, number):
    """Where an item of a menu is in the picture of its list."""
    return menu.view.item_rect(number)


def shape(menu, number):
    """Where the shape behind an item is, when it has one: the library
    leaves 6 at both sides of it."""
    return row(menu, number).adjusted(6, 0, -6, 0)


def point_at(menu, number):
    """Tell a menu that the pointer is over one of its items. The pointer
    itself stays where it is."""
    view = menu.view
    spot = view.item_rect(number).center()
    send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(spot), Qt.MouseButton.NoButton)
    settle()


def assert_text(image, place, fill, text):
    """What is written in a part of a picture has a color: no point there
    is further from what is behind it, and some have it."""
    part = image.copy(place.adjusted(8, 2, -8, -2))
    assert near(furthest(part, fill), text, 2)
    assert count(part, text) > 3


def mirrored(image, x, y):
    """A point near the top left corner of a picture, and the same point
    near each of the others."""
    wide, high = image.width() - 1, image.height() - 1
    return [
        image.pixelColor(*point)
        for point in ((x, y), (wide - x, y), (x, high - y), (wide - x, high - y))
    ]


def test_menu_of_the_own_look_is_a_block_with_a_line_around_it(dark, looks, opened):
    looks("godraw")
    menu = opened()
    image = seen(menu)
    wide, high = image.width(), image.height()
    fill, line = block(dark, 0), ink(dark, 12)
    assert fill not in LIBRARY_FILL
    # In the color of a block, behind the items and between them and the line.
    for number in range(3):
        place = row(menu, number)
        for x in (place.left() + 2, place.right() - 2):
            assert image.pixelColor(x, place.center().y()) == fill, (number, x)
    for point in ((wide // 2, 1), (wide // 2, high - 2), (1, high // 2), (wide - 2, high // 2)):
        assert image.pixelColor(*point) == fill, point
    # The line is one point wide, and is over half of the block at the
    # outermost points.
    for point in ((wide // 2, 0), (wide // 2, high - 1), (0, high // 2), (wide - 1, high // 2)):
        assert near(image.pixelColor(*point), edge(line, fill), 2), point


def test_corners_of_a_menu_of_the_own_look_are_rounder(dark, looks, opened):
    looks("windows")
    usual = seen(opened())
    for x, y in ((8, 0), (0, 8), (3, 3)):
        assert all(color.alpha() > 100 for color in mirrored(usual, x, y)), (x, y)
    looks("godraw")
    assert OWN_MENU_RADIUS == 12
    image = seen(opened())
    # Nothing is where corners of 9, or of 11, would be.
    for x, y in ((8, 0), (0, 8), (3, 3)):
        assert all(color.alpha() < 40 for color in mirrored(image, x, y)), (x, y)
    # And the line is where the corners are over: rounder ones would not
    # have reached the edge there.
    for x, y in ((11, 0), (0, 11)):
        assert all(color.alpha() > 120 for color in mirrored(image, x, y)), (x, y)
    for color in mirrored(image, 5, 5):
        assert color == block(dark, 0)


def test_texts_of_a_menu_of_the_own_look_have_the_color_of_its_ink(dark, looks, opened):
    looks("godraw")
    menu = opened(disabled=TEXTS[2:])
    image = seen(menu)
    fill, text = block(dark, 0), ink(dark, 100)
    assert text not in LIBRARY_TEXT
    for number in (0, 1):
        assert_text(image, row(menu, number), fill, text)
    # What can not be chosen is fainter.
    faint = over(ink(dark, 36), fill)
    assert_text(image, row(menu, 2), fill, faint)
    assert count(image.copy(row(menu, 2)), text) == 0


def test_item_under_the_pointer_has_a_rounder_shape_behind_it(dark, looks, opened):
    looks("godraw")
    menu = opened()
    fill = block(dark, 0)
    shade = over(ink(dark, 6), fill)
    assert shade != fill
    point_at(menu, 1)
    image = seen(menu)
    place = shape(menu, 1)
    part = image.copy(place)
    wide, high = part.width() - 1, part.height() - 1
    for point in ((1, high // 2), (wide - 1, high // 2), (wide // 2, 1), (wide // 2, high - 1)):
        assert part.pixelColor(*point) == shade, point
    # Corners of 8: nothing is where those of the library, of 5, would be.
    for x, y in ((0, 0), (1, 1), (0, 3), (3, 0)):
        assert all(color == fill for color in mirrored(part, x, y)), (x, y)
    # And the shape where they are over.
    for x, y in ((8, 0), (0, 8), (3, 3)):
        assert all(near(color, shade, 2) for color in mirrored(part, x, y)), (x, y)
    # Most of it where rounder ones would not be yet.
    assert not any(near(color, fill, 4) for color in mirrored(part, 2, 2))
    # Its text stays as it is, and the other items have nothing behind them.
    assert_text(image, place, shade, ink(dark, 100))
    for number in (0, 2):
        other = shape(menu, number)
        for x in (other.left() + 2, other.right() - 2):
            assert image.pixelColor(x, other.center().y()) == fill, (number, x)


@pytest.mark.parametrize("pressed", [False, True])
def test_item_that_is_chosen_has_a_shape_behind_it(dark, looks, opened, pressed):
    looks("godraw")
    menu = opened()
    # By the keys, or by the mouse while it is pressed there.
    if pressed:
        spot = menu.view.mapToGlobal(row(menu, 2).center())
        send_mouse(menu.view, QEvent.Type.MouseButtonPress, spot)
    else:
        menu.set_current(2)
    image = seen(menu)
    fill = block(dark, 0)
    # A little darker then, like a button that is pressed.
    shade = over(ink(dark, 10 if pressed else 6), fill)
    place = shape(menu, 2)
    middle = place.center().y()
    for x in (place.left() + 1, place.right() - 1):
        assert near(image.pixelColor(x, middle), shade)
    assert not near(over(ink(dark, 6), fill), over(ink(dark, 10), fill), 3)
    assert_text(image, place, shade, ink(dark, 100))


def test_menu_of_the_own_look_is_as_large_as_it_has_always_been(looks, opened):
    # Measured in pictures of the menus of the library, with these rules.
    looks("godraw")
    menu = opened()
    widest = max(menu.view.fontMetrics().horizontalAdvance(text) for text in TEXTS)
    assert menu.view.width() == widest + 42
    assert [row(menu, number) for number in range(3)] == [
        QRect(1, 7 + 28 * number, menu.view.width() - 2, 28) for number in range(3)
    ]
    assert menu.view.height() == 7 + 3 * 28 + 7


def test_menu_that_is_there_follows_the_look_and_the_theme(looks, opened):
    looks("windows")
    menu = opened()
    try:
        usual = seen(menu)
        assert usual.pixelColor(20, 2) == FILL[0]
        assert_text(usual, row(menu, 0), FILL[0], over(TEXT_PRIMARY[0], FILL[0]))
        looks("godraw")
        assert seen(menu).pixelColor(20, 2) == block(False, 0)
        use_dark(True)
        image = seen(menu)
        assert image.pixelColor(20, 2) == block(True, 0)
        assert_text(image, row(menu, 0), block(True, 0), ink(True, 100))
        use_dark(False)
        # And is as it was in the look of Windows again.
        looks("windows")
        assert seen(menu) == usual
    finally:
        use_dark(False)
