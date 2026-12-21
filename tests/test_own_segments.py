"""The control to choose one of a few things in the own look of GoDraw: a
capsule, in which what is chosen is a smaller capsule in the color of a
block."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from godraw.breakdown_view import BreakdownView
from godraw.controls import Segments, segments_rules
from godraw.strings import LANGUAGES
from godraw.theme import (
    background,
    block,
    ink,
    own_segments_style,
    secondary_colors,
    use_dark,
    use_style,
)
from test_own_buttons import assert_capsule, looks, point_at  # noqa: F401
from test_own_cards import on_page  # noqa: F401
from test_own_fields import count
from test_own_look import furthest, near, over, seen

ACCENT = QColor("#c04060")


def segments():
    widget = Segments()
    for name in "abcd":
        widget.addItem(name, f"Text {name}")
    widget.setCurrentItem("b")
    widget.setIndicatorColor(ACCENT, ACCENT)
    return widget


def shown(on_page, dark):
    """A control on a page, as large as it wants to be, once what is chosen
    is where it belongs."""
    widget = segments()
    holder = on_page(widget, dark)
    widget.resize(widget.sizeHint())
    settle()
    return widget, holder


def settle():
    QTest.qWait(450)
    for _ in range(3):
        QApplication.processEvents()


def assert_capsule_of(widget, holder, dark):
    """The control is a capsule without a line: its ends are half circles,
    of half its height."""
    behind, fill = fills(dark)
    image = seen(holder, widget)
    radius = widget.height() // 2
    assert_capsule(image, radius, fill, behind)
    # Half of the way along a round end, the shape has not reached the top:
    # with corners that are a little less round, it would have.
    for x in (radius // 2, image.width() - 1 - radius // 2):
        for y in (1, image.height() - 2):
            assert near(image.pixelColor(x, y), behind, 2), (x, y)
    return image


def fills(dark):
    behind = background(dark, 0)
    return behind, over(ink(dark, 6), behind)


def chosen_fill(dark):
    """The color of the capsule of what is chosen: that of a block. Where
    it is dark, that is nearly the color of the capsule that it is in, so
    it is lighter than that instead."""
    if dark:
        shade = over(ink(True, 14), fills(True)[1])
        assert sum(shade.getRgb()[:3]) - sum(fills(True)[1].getRgb()[:3]) > 60
        return shade
    return block(False, 0)


@pytest.mark.parametrize("handwriting", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_segments_are_in_a_capsule_in_every_font_of_the_own_look(
    looks, on_page, language, handwriting
):
    looks("godraw", language, handwriting)
    widget, holder = shown(on_page, False)
    assert_capsule_of(widget, holder, False)
    # As high as its text needs, which the handwriting writes larger.
    assert (widget.height() > 31) == handwriting


def test_chosen_segment_is_a_capsule_in_the_color_of_a_block(dark, looks, on_page):
    looks("godraw")
    widget, holder = shown(on_page, dark)
    behind, fill = fills(dark)
    image = assert_capsule_of(widget, holder, dark)
    high = widget.height()
    for name, item in widget.items.items():
        left, right, middle = item.x(), item.x() + item.width() - 1, item.geometry().center().x()
        if name != "b":
            # Nothing is behind the others.
            for x, y in ((middle, 4), (middle, high - 5), (left + 12, 4)):
                assert near(image.pixelColor(x, y), fill, 2), (name, x, y)
            continue
        chosen = chosen_fill(dark)
        # It ends 3 before the capsule that it is in, on every side.
        for x, y in ((middle, 2), (middle, high - 3), (left + 2, high // 2), (right - 2, high // 2)):
            assert near(image.pixelColor(x, y), fill, 2), (x, y)
        for x, y in ((middle, 4), (middle, high - 5), (left + 4, high // 2), (right - 4, high // 2)):
            assert near(image.pixelColor(x, y), chosen, 2), (x, y)
        # Its ends are half circles, which are smooth: some points have a
        # color between.
        for x in (left + 5, right - 5):
            for y in (5, high - 6):
                assert near(image.pixelColor(x, y), fill, 2), (x, y)
        mixed = [
            (x, y)
            for x in range(left + 3, left + 12)
            for y in range(3, 12)
            if not near(image.pixelColor(x, y), fill, 3)
            and not near(image.pixelColor(x, y), chosen, 3)
        ]
        assert mixed
    # Without the short line of the accent below what is chosen.
    assert count(image, ACCENT) == 0


def test_texts_of_segments_have_the_colors_of_the_own_look(dark, looks, on_page):
    looks("godraw")
    widget, holder = shown(on_page, dark)
    image = seen(holder, widget)
    fill = fills(dark)[1]
    for name, item in widget.items.items():
        part = image.copy(item.geometry().adjusted(10, 6, -10, -6))
        if name == "b":
            written = furthest(part, chosen_fill(dark))
            assert near(written, ink(dark, 100), 40)
        else:
            written = furthest(part, fill)
            assert near(written, secondary_colors()[dark], 40)
            assert not near(written, ink(dark, 100), 40)


def test_segments_of_the_own_look_answer_the_mouse(dark, looks, on_page):
    looks("godraw")
    widget, holder = shown(on_page, dark)
    fill = fills(dark)[1]
    item = widget.items["c"]
    high = widget.height()

    def colors():
        item.update()
        for _ in range(3):
            QApplication.processEvents()
        image = seen(holder, widget)
        middle = item.geometry().center().x()
        return (
            image.pixelColor(middle, 4),
            # Outside of the smaller capsule, which ends 3 before the large one.
            image.pixelColor(middle, 1),
            # In a corner of it: its ends are half circles too.
            image.pixelColor(item.x() + 5, 5),
        )

    assert all(near(color, fill, 2) for color in colors())
    point_at(item, True)
    inside, above, corner = colors()
    assert near(inside, over(ink(dark, 6), fill), 2)
    assert near(above, fill, 2) and near(corner, fill, 2)
    item.setDown(True)
    assert near(colors()[0], over(ink(dark, 10), fill), 2)
    item.setDown(False)
    point_at(item, False)
    assert all(near(color, fill, 2) for color in colors())
    # What is chosen stays as it is under the pointer.
    chosen = widget.items["b"]
    point_at(chosen, True)
    image = seen(holder, widget)
    assert near(image.pixelColor(chosen.geometry().center().x(), 4), chosen_fill(dark), 2)
    assert near(image.pixelColor(chosen.geometry().center().x(), high - 2), fill, 2)
    point_at(chosen, False)


def test_capsule_goes_to_the_segment_that_is_clicked(looks, on_page):
    looks("godraw")
    widget, holder = shown(on_page, False)
    fill = fills(False)[1]
    changes = []
    widget.currentItemChanged.connect(changes.append)
    item = widget.items["d"]
    QTest.mouseClick(item, Qt.MouseButton.LeftButton)
    settle()
    assert changes == ["d"]
    image = seen(holder, widget)
    assert near(image.pixelColor(item.geometry().center().x(), 4), block(False, 0), 2)
    before = widget.items["b"].geometry().center().x()
    assert near(image.pixelColor(before, 4), fill, 2)


def test_capsule_is_where_it_is_on_its_way(looks, on_page):
    looks("godraw")
    widget, holder = shown(on_page, False)
    fill = fills(False)[1]
    first, chosen = widget.items["a"], widget.items["b"]
    # From the second to the first, about half of the way.
    widget.setCurrentItem("a")
    widget.slideAni.pause()
    widget.slideAni.setCurrentTime(50)
    start = round(widget.slideAni.currentValue())
    assert first.width() // 3 < start < first.width() * 2 // 3
    widget.update()
    for _ in range(3):
        QApplication.processEvents()
    image = seen(holder, widget)
    # Above the texts.
    for x in (start + 14, first.width(), start + chosen.width() - 14):
        assert near(image.pixelColor(x, 4), block(False, 0), 2), x
    for x in (start - 2, start + chosen.width() + 2, chosen.geometry().right() - 3):
        assert near(image.pixelColor(x, 4), fill, 2), x


@pytest.mark.parametrize("language", LANGUAGES)
def test_segments_are_as_large_in_both_looks(looks, on_page, language):
    places = []
    for style in ("windows", "godraw"):
        # With the same font: the handwriting is larger.
        looks(style, language)
        widget, _ = shown(on_page, False)
        places.append([widget.size(), *(item.geometry() for item in widget.items.values())])
    assert places[0] == places[1]
    assert places[0][0].height() > 24


def test_segments_have_the_rules_of_the_look_and_the_theme(dark, looks, on_page):
    looks("windows")
    widget, holder = shown(on_page, dark)
    assert widget.styleSheet() == segments_rules(dark)
    picture = seen(holder, widget)
    assert count(picture, ACCENT) > 20
    # And again after the own look, and in the other theme.
    for _ in range(2):
        use_style("godraw")
        settle()
        assert widget.styleSheet() == own_segments_style(dark)
        assert own_segments_style(not dark) != own_segments_style(dark)
        assert seen(holder, widget) != picture
        use_dark(not dark)
        assert widget.styleSheet() == own_segments_style(not dark)
        use_dark(dark)
        use_style("windows")
        settle()
        assert widget.styleSheet() == segments_rules(dark)
        assert seen(holder, widget) == picture


def test_statistics_choose_their_days_with_segments_of_the_look(app):
    view = BreakdownView()
    assert type(view.spans) is Segments
    view.deleteLater()
