"""The buttons with a text in the own look of GoDraw: shapes without a line
around them, whose ends are half circles."""

import re

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton, QWidget

from godraw.buttons import AccentButton, Button, css, text_color
from godraw.menus import Menu, MenuButton
from godraw.icons import LookIcon
from godraw.options_page import ExpandButton
from godraw.settings import STYLES
from godraw.strings import LANGUAGES
from godraw.theme import (
    OWN_TEXT_DOWN,
    accent,
    block,
    ink,
    on_accent,
    own_button_radius,
    own_text_rules,
    use_fonts,
    use_handwriting,
    use_style,
)
from helpers import send_mouse
from test_own_look import furthest, near, over, seen

RADIUS = re.compile(r"border-radius:(\d+)px")


@pytest.fixture
def looks(app):
    """Change the look and its fonts, until the test ends."""

    def change(style, language=LANGUAGES[0], handwriting=False):
        use_style(style)
        use_handwriting(handwriting)
        use_fonts(language)

    yield change
    use_style(STYLES[0])
    use_handwriting(True)
    use_fonts(LANGUAGES[0])


@pytest.fixture
def on_block(app):
    """Show a widget on what has the color of a block, until the test ends."""
    holders = []

    def show(widget, dark):
        holder = QWidget()
        palette = holder.palette()
        palette.setColor(QPalette.ColorRole.Window, block(dark, 0))
        holder.setPalette(palette)
        holder.setAutoFillBackground(True)
        holder.resize(300, 80)
        widget.setParent(holder)
        widget.move(10, 10)
        holder.show()
        for _ in range(3):
            QApplication.processEvents()
        holders.append(holder)
        return holder

    yield show
    for holder in holders:
        holder.close()
        holder.deleteLater()


def point_at(button, inside):
    """Tell a button that the pointer is over it, or has left it. The
    pointer itself stays where it is."""
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, inside)
    spot = QPoint(5, 5) if inside else QPoint(-5, -5)
    send_mouse(button, QEvent.Type.MouseMove, button.mapToGlobal(spot))


def menu_button(text):
    # The button keeps its menu.
    return MenuButton(text, Menu())


KINDS = {
    "plain": Button,
    "with a menu": menu_button,
    "that expands": ExpandButton,
}


def radius_of(button):
    """How round the rules of the own look make the corners of a button
    with a text."""
    radius = own_button_radius()
    rules = "".join(own_text_rules(False, None, Button.SELECTOR))
    assert {int(found) for found in RADIUS.findall(rules)} == {radius}
    assert f"border-radius:{radius}px" in button.styleSheet()
    return radius


def between(color, first, second):
    """Whether a color is one of two, or a mix of them."""
    channels = zip(color.getRgb(), first.getRgb(), second.getRgb(), strict=True)
    return all(min(a, b) - 2 <= got <= max(a, b) + 2 for got, a, b in channels)


def assert_capsule(image, radius, fill, behind):
    """The picture of a button is a shape of one color, without a line
    around it, whose ends are half circles."""
    wide, high = image.width(), image.height()
    assert high in (2 * radius, 2 * radius + 1)
    for corner in ((0, 0), (wide - 1, 0), (0, high - 1), (wide - 1, high - 1)):
        assert image.pixelColor(*corner) == behind
    # A quarter of the way along the round end, the shape has not reached
    # the top: corners of the library, of 5, would have.
    for x in (radius // 4, wide - 1 - radius // 4):
        for y in (1, high - 2):
            assert image.pixelColor(x, y) == behind, (x, y)
    # Where the ends are over, it is as high as the button, and there is
    # no line at its top or bottom: the outermost points are only fainter.
    for x in (radius + 1, wide // 2, wide - 2 - radius):
        for y in (1, high - 2):
            assert near(image.pixelColor(x, y), fill, 2), (x, y)
        for y in (0, high - 1):
            assert between(image.pixelColor(x, y), behind, fill), (x, y)
    # Nor at its sides.
    for x in (1, wide - 2):
        assert near(image.pixelColor(x, high // 2), fill, 2), x
    for x in (0, wide - 1):
        assert between(image.pixelColor(x, high // 2), behind, fill), x


@pytest.mark.parametrize("kind", KINDS)
def test_buttons_are_capsules_without_a_line_in_the_own_look(
    dark, looks, on_block, kind
):
    looks("godraw")
    button = KINDS[kind]("Text")
    holder = on_block(button, dark)
    behind = block(dark, 0)
    fill = over(ink(dark, 6), behind)
    image = seen(holder, button)
    assert_capsule(image, radius_of(button), fill, behind)
    # The text has the color of text.
    written = furthest(image.copy(12, 6, image.width() - 44, image.height() - 12), fill)
    assert near(written, ink(dark, 100), 40)


@pytest.mark.parametrize("handwriting", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_buttons_are_capsules_in_every_font_of_the_own_look(
    looks, on_block, language, handwriting
):
    looks("godraw", language, handwriting)
    button = Button("Text")
    holder = on_block(button, False)
    behind = block(False, 0)
    radius = radius_of(button)
    assert_capsule(seen(holder, button), radius, over(ink(False, 6), behind), behind)
    # As high as its text needs, which the handwriting writes larger.
    assert radius == button.height() // 2
    assert (radius, button.font().pixelSize() > 14) == (
        (20 if language == "zh_CN" else 17, True) if handwriting else (16, False)
    )


def test_buttons_of_the_own_look_answer_the_mouse(dark, looks, on_block):
    looks("godraw")
    button = Button("Text")
    holder = on_block(button, dark)
    behind = block(dark, 0)

    def fill():
        button.update()
        QApplication.processEvents()
        return seen(holder, button).pixelColor(button.width() // 2, 1)

    assert near(fill(), over(ink(dark, 6), behind), 2)
    point_at(button, True)
    assert near(fill(), over(ink(dark, 10), behind), 2)
    button.setDown(True)
    assert near(fill(), over(ink(dark, 14), behind), 2)
    button.setDown(False)
    point_at(button, False)
    assert near(fill(), over(ink(dark, 6), behind), 2)
    # One that cannot be used is fainter, and so is its text.
    button.setEnabled(False)
    assert near(fill(), over(ink(dark, 4), behind), 2)
    image = seen(holder, button)
    faint = over(ink(dark, 36), over(ink(dark, 4), behind))
    written = furthest(image.copy(12, 6, image.width() - 24, image.height() - 12), fill())
    assert near(written, faint, 40)
    assert not near(written, ink(dark, 100), 40)


def faded(color, part, behind):
    color = QColor(color)
    color.setAlphaF(part)
    return over(color, behind)


def test_important_buttons_of_the_own_look_are_in_the_accent(dark, looks, on_block):
    looks("godraw")
    button = AccentButton("Text")
    radius = radius_of(button)
    holder = on_block(button, dark)
    behind = block(dark, 0)
    assert_capsule(seen(holder, button), radius, accent(), behind)

    def fill():
        button.update()
        QApplication.processEvents()
        return seen(holder, button).pixelColor(button.width() // 2, 1)

    point_at(button, True)
    assert near(fill(), faded(accent(), 0.9, behind), 2)
    button.setDown(True)
    assert near(fill(), faded(accent(), 0.8, behind), 2)
    button.setDown(False)
    point_at(button, False)
    image = seen(holder, button)
    written = furthest(image.copy(12, 6, image.width() - 24, image.height() - 12), accent())
    assert near(written, on_accent(dark), 40)
    button.setEnabled(False)
    assert near(fill(), over(ink(dark, 10), behind), 2)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("kind", [*KINDS, "primary"])
def test_buttons_are_as_high_in_both_looks(looks, on_block, kind, language):
    make = AccentButton if kind == "primary" else KINDS[kind]
    sizes = []
    for style in ("windows", "godraw"):
        looks(style, language)
        button = make("Text of a button")
        on_block(button, False)
        sizes.append(button.size())
    assert sizes[0].height() == sizes[1].height() > 30
    # The own look has as much room beside the text as it always had, one
    # more on each side than ButtonPadding of WinUI. The arrow of a button
    # with a menu has one more in the look of Windows, like in WinUI.
    wider = 1 if kind == "with a menu" else 2
    assert sizes[1].width() - sizes[0].width() == wider


def placed(button):
    """Where the room for the text of a button is: above and below it."""
    option = QStyleOptionButton()
    button.initStyleOption(option)
    room = button.style().subElementRect(
        QStyle.SubElement.SE_PushButtonContents, option, button
    )
    return room.top(), button.height() - 1 - room.bottom()


@pytest.mark.parametrize("kind", [*KINDS, "primary", "icon"])
def test_text_of_a_button_is_lower_in_the_handwriting(looks, on_block, kind):
    def make():
        if kind == "icon":
            return Button("Text", icon=LookIcon("SAVE"))
        return (AccentButton if kind == "primary" else KINDS[kind])("Text")

    assert OWN_TEXT_DOWN == {"zh_CN": 2, "en": 1}
    for look in (("windows", "zh_CN", True), ("godraw", "zh_CN", False)):
        looks(*look)
        button = make()
        on_block(button, False)
        # 5 and 6 of the library, and the line of 1.
        assert placed(button) == (6, 7), look
    looks("godraw", "zh_CN", True)
    follows = make()
    on_block(follows, False)
    for language, down in (("zh_CN", 2), ("en", 1), ("ja", 0)):
        looks("godraw", language, True)
        button = make()
        on_block(button, False)
        # Together as much as before, so that the button is as high.
        assert placed(button) == (6 + down, 7 - down), language
        # Also one that was there before the language changed.
        assert placed(follows) == placed(button)


def test_buttons_follow_the_look_when_it_changes(looks, on_block):
    looks("windows")
    button = Button("Text")
    holder = on_block(button, False)
    usual, picture = button.styleSheet(), seen(holder, button)
    own = "".join(own_text_rules(False, None, Button.SELECTOR))
    assert own not in usual and "border-radius:16px" not in usual
    for _ in range(2):
        use_style("godraw")
        QApplication.processEvents()
        assert own in button.styleSheet()
        assert seen(holder, button) != picture
        use_style("windows")
        QApplication.processEvents()
        assert button.styleSheet().strip() == usual.strip()
        assert seen(holder, button) == picture


def test_rules_of_the_own_look_are_between_those_of_windows_and_of_a_button(
    dark, looks, on_block
):
    looks("godraw")
    button = AccentButton("Text")
    holder = on_block(button, dark)
    # What the window for a record gives its button for saving.
    button.set_accent(QColor("#c04060"))
    sheet = button.styleSheet()
    own = "".join(own_text_rules(dark, QColor("#c04060"), Button.SELECTOR))
    # Those of the look of Windows name the colors of its text.
    windows = css(text_color(dark, True, "disabled"))
    assert sheet.index(windows) < sheet.index(own)
    assert sheet.rindex("192,64,96") > sheet.index(own) + len(own)
    QApplication.processEvents()
    fill = seen(holder, button).pixelColor(button.width() // 2, button.height() - 3)
    assert near(fill, QColor("#c04060"), 2)
    # Still with the round ends of the look.
    assert seen(holder, button).pixelColor(1, 1) == block(dark, 0)
    plain = Button("Text")
    on_block(plain, dark)
    plain.set_rules("QPushButton{border-radius:3px}")
    own = "".join(own_text_rules(dark, None, Button.SELECTOR))
    assert plain.styleSheet().rindex("border-radius:3px") > plain.styleSheet().index(own)
