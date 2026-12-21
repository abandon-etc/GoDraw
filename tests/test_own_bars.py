"""The bars that say that something failed or worked, in the own look of
GoDraw: shapes of one color without a line around them, which start with a
dot in place of an icon."""

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from godraw.controls import ErrorBar, SuccessBar
from godraw.icons import IconView
from godraw.theme import (
    CARD_BORDER,
    ERROR_BACKGROUND,
    OWN_ACCENT,
    OWN_ERROR,
    OWN_ERROR_BACKGROUND,
    OWN_INK,
    OWN_SECONDARY,
    OWN_SUCCESS_BACKGROUND,
    SUCCESS_BACKGROUND,
    background,
)
from helpers import contrast
from test_labels import shown
from test_own_buttons import between, looks  # noqa: F401
from test_own_cards import on_page  # noqa: F401
from test_own_look import near, over, seen

# Each kind, the color that it has in the own look, and that of its dot.
KINDS = {
    "failed": (ErrorBar, OWN_ERROR_BACKGROUND, OWN_ERROR),
    "worked": (SuccessBar, OWN_SUCCESS_BACKGROUND, OWN_ACCENT),
}
USUAL = {"failed": ERROR_BACKGROUND, "worked": SUCCESS_BACKGROUND}
# The sign that each has in the look of Windows.
SIGNS = {"failed": "ERROR", "worked": "SUCCESS"}


def picture(on_page, bar, dark):
    holder = on_page(bar, dark)
    for _ in range(3):
        QApplication.processEvents()
    return seen(holder, bar)


def points_of(image, color):
    return [
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if near(image.pixelColor(x, y), color, 2)
    ]


def test_colors_of_the_bars_of_the_own_look_are_those_of_the_design():
    # Where it is dark, from the design. Where it is light, a little of the
    # color of the dot in that of a block.
    assert [color.name() for color in OWN_ERROR] == ["#b5412f", "#e59483"]
    assert [color.name() for color in OWN_ERROR_BACKGROUND] == ["#f3e4df", "#3a2420"]
    assert [color.name() for color in OWN_SUCCESS_BACKGROUND] == ["#e4e8e2", "#2a3229"]


@pytest.mark.parametrize("kind", KINDS)
def test_bars_are_shapes_without_a_line_in_the_own_look(dark, looks, on_page, kind):
    looks("godraw")
    make, fills, _ = KINDS[kind]
    bar = make("Title", "Text")
    image = picture(on_page, bar, dark)
    behind, fill = background(dark, 0), fills[dark]
    assert not near(fill, behind, 6)
    right, bottom = image.width() - 1, image.height() - 1
    for x, y in ((0, bottom // 2), (right, bottom // 2), (200, 0), (200, bottom)):
        assert image.pixelColor(x, y) == fill, (x, y)
    # Corners of 12: next to each other, a point outside and one inside.
    for x, y in ((0, 0), (2, 2), (right - 2, 2), (2, bottom - 2), (right - 2, bottom - 2)):
        assert near(image.pixelColor(x, y), behind, 2), (x, y)
    for x in (4, right - 4):
        for y in (4, bottom - 4):
            assert near(image.pixelColor(x, y), fill, 2), (x, y)
    mixed = [
        (x, y)
        for x in range(12)
        for y in range(12)
        if not near(image.pixelColor(x, y), behind, 3)
        and not near(image.pixelColor(x, y), fill, 3)
    ]
    assert mixed


@pytest.mark.parametrize("kind", KINDS)
def test_bars_of_the_own_look_start_with_a_dot(dark, looks, on_page, kind):
    looks("godraw")
    make, fills, dots = KINDS[kind]
    bar = make("Title", "Text")
    image = picture(on_page, bar, dark)
    assert bar.findChild(IconView) is None
    points = points_of(image, dots[dark])
    # A circle of 8, in the middle of where the icon of Windows is.
    assert 30 <= len(points) <= 52
    xs, ys = [x for x, _ in points], [y for _, y in points]
    assert (min(xs), max(xs)) in ((20, 27), (21, 27), (20, 26), (21, 26))
    assert (min(ys), max(ys)) in ((20, 27), (21, 27), (20, 26), (21, 26))
    assert (20, 20) not in points and (27, 27) not in points
    # Its edge is smooth: some points around it have a color between.
    mixed = [
        (x, y)
        for x in range(19, 29)
        for y in range(19, 29)
        if (x, y) not in points and not near(image.pixelColor(x, y), fills[dark], 2)
    ]
    assert len(mixed) >= 8
    # Nothing but the dot is where the icon of Windows is: no line around
    # it, which would be darker than both colors, or of another color.
    for x in range(16, 32):
        for y in range(16, 32):
            assert between(image.pixelColor(x, y), fills[dark], dots[dark]), (x, y)


@pytest.mark.parametrize("kind", KINDS)
def test_bars_are_those_of_windows_in_its_look(dark, looks, on_page, kind):
    looks("windows")
    bar = KINDS[kind][0]("Title", "Text")
    image = picture(on_page, bar, dark)
    behind, fill = background(dark, 0), USUAL[kind][dark]
    assert bar.findChild(IconView).icon.kind == SIGNS[kind]
    middle = image.height() // 2
    assert near(image.pixelColor(3, middle), fill, 2)
    # With a line around it, which is fainter on the outermost points, and
    # with corners of 4.
    line = over(CARD_BORDER[dark], fill)
    assert not near(image.pixelColor(0, middle), fill, 2)
    assert near(image.pixelColor(1, middle), line, 12)
    assert near(image.pixelColor(3, 3), fill, 2)
    for dots in (OWN_ERROR, OWN_ACCENT):
        assert not points_of(image, dots[dark])
    assert (bar.text.lightColor, bar.text.darkColor) == (QColor("black"), QColor("white"))


@pytest.mark.parametrize("kind", KINDS)
def test_bars_are_as_large_in_both_looks(looks, on_page, kind):
    places = []
    for style in ("windows", "godraw"):
        looks(style)
        for title in ("Title", ""):
            bar = KINDS[kind][0](title, "Text that is long enough for two lines. " * 3)
            picture(on_page, bar, False)
            places.append((bar.minimumHeight(), bar.title.geometry(), bar.text.geometry()))
    assert places[:2] == places[2:]
    assert places[0][0] > 48


@pytest.mark.parametrize("kind", KINDS)
def test_texts_of_the_bars_can_be_read_well_in_the_own_look(dark, looks, on_page, kind):
    looks("godraw")
    make, fills, _ = KINDS[kind]
    for title in ("Title", ""):
        bar = make(title, "Text")
        picture(on_page, bar, dark)
        # Both in the color of text. The one of what is less important,
        # which the design has for the text below a title, is too faint on
        # these colors: it says where a file is, or what to do.
        for label in (bar.title, bar.text):
            assert shown(label) == OWN_INK[dark]
    assert contrast(OWN_INK[dark], fills[dark]) > 10
    assert contrast(OWN_SECONDARY[dark], fills[dark]) < 4.6
