"""The fields for a text, a number, a day or a time in the own look of
GoDraw: boxes of one color with round corners, without a line around them
until they have the focus."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import QApplication

from godraw.options_page import NameField
from godraw.record_editor import DateField, TimeField
from godraw.strings import LANGUAGES
from godraw.theme import (
    ERROR_TEXT,
    OWN_ACCENT,
    OWN_ERROR,
    OWN_FIELD_RADIUS,
    accent,
    block,
    ink,
    on_accent,
    use_style,
)
from godraw.timing_page import MinutesBox
from test_own_buttons import between, looks, on_block  # noqa: F401
from test_own_look import furthest, near, over, seen


def text_field():
    field = NameField()
    field.setText("Text 123")
    return field


KINDS = {
    "text": text_field,
    "number": lambda: MinutesBox("Minutes", range(1, 100)),
    "day": DateField,
    "time": TimeField,
}


def point_at(widget, inside):
    """Tell a widget that the pointer is over it, or has left it, with no
    button held: that would select the text of a field. The pointer itself
    stays where it is."""
    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, inside)
    spot = QPoint(5, 5) if inside else QPoint(-5, -5)
    none = Qt.MouseButton.NoButton
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(spot),
        QPointF(widget.mapToGlobal(spot)),
        none,
        none,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def picture(holder, field, focus=False):
    """A field as it is drawn, with or without the focus."""
    if focus:
        holder.activateWindow()
        field.setFocus()
    else:
        field.clearFocus()
    field.update()
    for _ in range(3):
        QApplication.processEvents()
    assert field.hasFocus() == focus
    return seen(holder, field)


def corners(image):
    """Pairs of the outermost point of each corner, and the direction from
    it to the middle."""
    wide, high = image.width(), image.height()
    return (
        ((0, 0), (1, 1)),
        ((wide - 1, 0), (-1, 1)),
        ((0, high - 1), (1, -1)),
        ((wide - 1, high - 1), (-1, -1)),
    )


def assert_box(image, fill, behind, line=None):
    """The picture of a field is a shape of one color whose corners are
    round by 10, with a line of 2 around it or with none."""
    wide, high = image.width(), image.height()
    assert OWN_FIELD_RADIUS == 10 and high == 33
    for (x, y), (right, down) in corners(image):
        assert image.pixelColor(x, y) == behind
        # Corners of the library, of 5, would have reached this point.
        assert near(image.pixelColor(x + 2 * right, y + 2 * down), behind, 2)
        # Nor is there a line of the library along the bottom, which would
        # reach further into the corners than the one of the look.
        assert near(image.pixelColor(x + 3 * right, y), behind, 2), (x, y)
        # And corners like the ends of a button would not have reached this.
        # Where the corner turns, the shape or its line has begun.
        turn = image.pixelColor(x + 3 * right, y + 3 * down)
        assert near(turn, line or fill, 8), (x, y)
        inside = image.pixelColor(x + 5 * right, y + 3 * down)
        if line:
            # The inner side of the line goes through it.
            assert between(inside, fill, line), (x, y)
        else:
            assert near(inside, fill, 2), (x, y)
    edge = line or fill
    for x in (12, wide // 3, wide - 13):
        # No line at the bottom only, like the library has.
        for y in (0, high - 1):
            assert between(image.pixelColor(x, y), behind, edge), (x, y)
        for y in (1, high - 2):
            assert near(image.pixelColor(x, y), edge, 2), (x, y)
        for y in (3, high - 4):
            assert near(image.pixelColor(x, y), fill, 2), (x, y)
    for x in (0, wide - 1):
        assert between(image.pixelColor(x, high // 2), behind, edge), x
    for x in (1, wide - 2):
        assert near(image.pixelColor(x, high // 2), edge, 2), x
    assert near(image.pixelColor(3, high // 2), fill, 2)
    if line:
        # The line is smooth: at its outer side in a corner, some points
        # are a mix of it and of what is behind.
        mixed = [
            (x, y)
            for x in range(6)
            for y in range(6)
            if not any(near(image.pixelColor(x, y), color, 8) for color in (behind, fill, line))
        ]
        assert len(mixed) >= 3, mixed


def count(image, color):
    points = ((x, y) for x in range(image.width()) for y in range(image.height()))
    return sum(near(image.pixelColor(x, y), color, 2) for x, y in points)


def marked(image, color):
    """The part of a picture between its outermost points of a color."""
    points = [
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if near(image.pixelColor(x, y), color, 2)
    ]
    left, top = (min(point[axis] for point in points) for axis in (0, 1))
    right, bottom = (max(point[axis] for point in points) for axis in (0, 1))
    return image.copy(left, top, right - left + 1, bottom - top + 1)


@pytest.mark.parametrize("kind", KINDS)
def test_fields_are_boxes_without_a_line_in_the_own_look(dark, looks, on_block, kind):
    looks("godraw")
    field = KINDS[kind]()
    holder = on_block(field, dark)
    behind = block(dark, 0)
    fill = over(ink(dark, 6), behind)
    image = picture(holder, field)
    assert_box(image, fill, behind)
    assert count(image, accent()) == 0
    # What is in it has the color of text.
    written = furthest(image.copy(11, 6, 40, image.height() - 12), fill)
    assert near(written, ink(dark, 100), 40)


@pytest.mark.parametrize("handwriting", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_fields_are_boxes_in_every_font_of_the_own_look(
    looks, on_block, language, handwriting
):
    looks("godraw", language, handwriting)
    behind = block(False, 0)
    for kind in ("text", "number"):
        field = KINDS[kind]()
        holder = on_block(field, False)
        assert_box(picture(holder, field), over(ink(False, 6), behind), behind)


@pytest.mark.parametrize("kind", KINDS)
def test_fields_of_the_own_look_answer_the_mouse(dark, looks, on_block, kind):
    looks("godraw")
    field = KINDS[kind]()
    holder = on_block(field, dark)
    behind = block(dark, 0)

    def fill():
        return picture(holder, field).pixelColor(field.width() // 3, 3)

    assert near(fill(), over(ink(dark, 6), behind), 2)
    point_at(field, True)
    assert near(fill(), over(ink(dark, 10), behind), 2)
    assert_box(picture(holder, field), over(ink(dark, 10), behind), behind)
    point_at(field, False)
    assert near(fill(), over(ink(dark, 6), behind), 2)
    # One that cannot be used is fainter, and so is what is in it.
    field.setEnabled(False)
    faint = over(ink(dark, 4), behind)
    image = picture(holder, field)
    assert_box(image, faint, behind)
    written = furthest(image.copy(11, 6, 40, image.height() - 12), faint)
    assert near(written, over(ink(dark, 36), faint), 40)
    assert not near(written, ink(dark, 100), 40)


@pytest.mark.parametrize("kind", KINDS)
def test_field_with_the_focus_has_a_line_around_it_in_the_own_look(
    dark, looks, on_block, set_accent, kind
):
    set_accent("#c04060")
    looks("godraw")
    field = KINDS[kind]()
    holder = on_block(field, dark)
    behind = block(dark, 0)
    fill = over(ink(dark, 6), behind)
    line = QColor(OWN_ACCENT[dark])
    assert_box(picture(holder, field, focus=True), fill, behind, line)
    # Not in the accent of Windows.
    assert count(picture(holder, field, focus=True), QColor("#c04060")) == 0
    # With the pointer over it, it is still the line that shows the focus.
    point_at(field, True)
    assert_box(picture(holder, field, focus=True), over(ink(dark, 10), behind), behind, line)
    point_at(field, False)
    # What cannot be saved is shown in the color of the look for that,
    # not in the one of Windows.
    field.setError(True)
    wrong = QColor(OWN_ERROR[dark])
    assert not near(wrong, ERROR_TEXT[dark], 8)
    assert_box(picture(holder, field, focus=True), fill, behind, wrong)
    field.setError(False)
    assert_box(picture(holder, field), fill, behind)


@pytest.mark.parametrize("kind", KINDS)
def test_fields_keep_the_line_at_the_bottom_in_the_look_of_windows(
    dark, looks, on_block, set_accent, kind
):
    set_accent("#c04060")
    looks("windows")
    field = KINDS[kind]()
    holder = on_block(field, dark)
    image = picture(holder, field, focus=True)
    line = QColor("#c04060")
    wide, high = image.width(), image.height()
    assert near(image.pixelColor(wide // 3, high - 1), line, 2)
    assert near(image.pixelColor(wide // 3, high - 2), line, 2)
    for point in ((wide // 3, 0), (wide // 3, 1), (0, high // 2), (1, high // 2)):
        assert not near(image.pixelColor(*point), line, 60), point
    # Round corners.
    assert image.pixelColor(2, 2) != block(dark, 0)


@pytest.mark.parametrize("kind", KINDS)
def test_selected_text_of_a_field_has_the_accent_of_the_look(
    dark, looks, on_block, set_accent, kind
):
    set_accent("#c04060")
    own = QColor(OWN_ACCENT[dark])

    def selected():
        field = KINDS[kind]()
        holder = on_block(field, dark)
        picture(holder, field, focus=True)
        field.selectAll()
        image = picture(holder, field, focus=True)
        # Without the line around the field.
        return image.copy(4, 4, image.width() - 8, image.height() - 8)

    looks("godraw")
    image = selected()
    assert count(image, own) > 100
    assert count(image, QColor("#c04060")) == 0
    # What is selected is written in the color for text on the accent.
    assert near(furthest(marked(image, own), own), on_accent(dark), 60)
    looks("windows")
    image = selected()
    assert count(image, QColor("#c04060")) > 100
    assert count(image, own) == 0


@pytest.mark.parametrize("kind", ["number", "day", "time"])
def test_buttons_in_a_field_of_the_own_look_answer_the_mouse(
    dark, looks, on_block, kind
):
    looks("godraw")
    field = KINDS[kind]()
    holder = on_block(field, dark)
    fill = over(ink(dark, 6), block(dark, 0))
    for button in (field.upButton, field.downButton):
        place = button.geometry()

        def colors():
            image = picture(holder, field)
            return (
                image.pixelColor(place.center().x(), place.top() + 1),
                image.pixelColor(place.left() + 1, place.top() + 1),
            )

        assert near(colors()[0], fill, 2)
        point_at(button, True)
        middle, corner = colors()
        over_it = over(ink(dark, 10), fill)
        assert near(middle, over_it, 2)
        # Its corners are round by 6, so that they follow those of the
        # field: those of the library, of 4, would cover most of this point.
        assert near(corner, fill, 8) and not near(corner, over_it, 8)
        button.setDown(True)
        assert near(colors()[0], over(ink(dark, 14), fill), 2)
        button.setDown(False)
        point_at(button, False)
        assert near(colors()[0], fill, 2)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("kind", KINDS)
def test_fields_are_as_large_in_both_looks(looks, on_block, kind, language):
    places = []
    for style in ("windows", "godraw"):
        looks(style, language)
        field = KINDS[kind]()
        on_block(field, False)
        inside = field if kind == "text" else field.lineEdit()
        places.append((field.size(), inside.geometry(), inside.cursorRect()))
        if kind != "text":
            places[-1] += (field.upButton.geometry(), field.downButton.geometry())
    if kind == "text":
        # In the look of Windows with the room that WinUI leaves beside the
        # text: 2 less before it than in the own look, and 6 less after it.
        windows, godraw = places
        assert godraw[0].width() - windows[0].width() == 8
        assert godraw[0].height() == windows[0].height()
        assert godraw[2].x() - windows[2].x() == 2
        assert godraw[2].y() == windows[2].y()
    else:
        assert places[0] == places[1]
    assert places[0][0].height() == 33


@pytest.mark.parametrize("kind", KINDS)
def test_fields_follow_the_look_when_it_changes(looks, on_block, kind):
    looks("windows")
    field = KINDS[kind]()
    holder = on_block(field, False)
    pictures = [picture(holder, field, focus) for focus in (False, True)]
    for _ in range(2):
        use_style("godraw")
        QApplication.processEvents()
        for focus in (False, True):
            assert picture(holder, field, focus) != pictures[focus]
        use_style("windows")
        QApplication.processEvents()
        for focus in (False, True):
            assert picture(holder, field, focus) == pictures[focus]
