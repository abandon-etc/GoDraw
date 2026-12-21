"""The slider in the own look of GoDraw: a faint track, whose part up to
the value is in the accent, like its knob, which has a ring in the color of
a block around it, as it has always been."""

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from godraw.controls import LookSlider
from godraw.main_window import MainWindow
from godraw.settings import Settings
from godraw.theme import OWN_ACCENT, block, ink
from test_own_buttons import looks, on_block  # noqa: F401
from test_main_window import delete
from test_own_look import near, over, seen

ACCENT = QColor("#c04060")
# Where the middle of the track is, from the top, and where the knob begins
# when the value is 75 of 100: the track is as long as the slider without
# the 22 of the knob.
MIDDLE = 11
KNOB = round(0.75 * (140 - 22))


def slider():
    widget = LookSlider()
    widget.setRange(0, 100)
    widget.setFixedWidth(140)
    widget.setValue(75)
    widget.setThemeColor(ACCENT, ACCENT)
    return widget


def picture(holder, widget):
    for _ in range(3):
        QApplication.processEvents()
    assert widget.knobRect().x() == KNOB
    return seen(holder, widget)


def from_middle(image, distance, y=MIDDLE):
    """The color this far to the left of the middle of the knob, and this far
    to the right of it. The middle is between two points."""
    middle = KNOB + 11
    return image.pixelColor(middle - 1 - distance, y), image.pixelColor(middle + distance, y)


def test_track_of_the_own_look_is_faint_and_in_the_accent_up_to_the_value(
    dark, looks, on_block
):
    looks("godraw")
    widget = slider()
    image = picture(on_block(widget, dark), widget)
    behind = block(dark, 0)
    faint = over(ink(dark, 12), behind)
    assert not near(faint, behind, 8)
    # 4 high, in the middle, from where the knob is at 0 to where it is at
    # 100.
    for x, color in ((14, ACCENT), (KNOB - 4, ACCENT), (KNOB + 26, faint), (125, faint)):
        for y in (MIDDLE - 2, MIDDLE - 1, MIDDLE, MIDDLE + 1):
            assert near(image.pixelColor(x, y), color), (x, y)
        for y in (MIDDLE - 3, MIDDLE + 2):
            assert image.pixelColor(x, y) == behind, (x, y)
    for x in (9, 130):
        assert image.pixelColor(x, MIDDLE) == behind, x


def test_knob_of_the_own_look_is_in_the_accent_with_a_ring_around_it(
    dark, looks, on_block
):
    looks("godraw")
    widget = slider()
    image = picture(on_block(widget, dark), widget)
    behind = block(dark, 0)
    # A circle of 14 in the accent. Its outermost points are a little
    # fainter.
    for distance in (0, 3, 5):
        assert from_middle(image, distance) == (ACCENT, ACCENT), distance
    assert all(near(color, ACCENT, 12) for color in from_middle(image, 6))
    for y in (MIDDLE - 7, MIDDLE + 6):
        assert near(image.pixelColor(KNOB + 11, y), ACCENT, 12), y
    # In a circle of 20 in the color of a block, which covers the track.
    for distance in (7, 8):
        assert from_middle(image, distance) == (behind, behind), distance
    assert all(near(color, behind, 12) for color in from_middle(image, 9))
    # Then the track again, on both sides of the knob.
    left, right = from_middle(image, 11)
    assert left == ACCENT and near(right, over(ink(dark, 12), behind))
    # Nothing is around the ring: on a block, it is not seen where there is
    # no track.
    for y in (0, 1, 2, 19, 20, 21):
        assert image.pixelColor(KNOB + 11, y) == behind, y


@pytest.mark.parametrize("radius, inside, outside", [(8, 7, 8), (7, 6, 7), (6, 5, 6)])
def test_knob_of_the_own_look_grows_under_the_pointer_and_shrinks_when_pressed(
    dark, looks, on_block, radius, inside, outside
):
    looks("godraw")
    widget = slider()
    holder = on_block(widget, dark)
    # What it is under the pointer, usually, and when pressed.
    widget.knobSize = radius
    image = picture(holder, widget)
    assert from_middle(image, inside - 1) == (ACCENT, ACCENT)
    assert all(near(color, ACCENT, 12) for color in from_middle(image, inside))
    behind = block(dark, 0)
    assert from_middle(image, outside) == (behind, behind)


def test_knob_of_the_own_look_is_drawn_by_whole_pixels(dark, looks, on_block):
    looks("godraw")
    widget = slider()
    holder = on_block(widget, dark)
    widget.knobSize = 7
    whole = picture(holder, widget)
    # While it grows to 8.
    widget.knobSize = 7.6
    assert picture(holder, widget) == whole


def test_slider_of_the_own_look_is_not_that_of_the_look_of_windows(dark, looks, on_block):
    looks("windows")
    widget = slider()
    holder = on_block(widget, dark)
    windows = picture(holder, widget)
    looks("godraw")
    widget.update()
    assert picture(holder, widget) != windows
    looks("windows")
    widget.update()
    assert picture(holder, widget) == windows


def test_slider_is_as_large_in_both_looks(looks, on_block):
    sizes = []
    for look in ("windows", "godraw"):
        looks(look)
        widget = slider()
        on_block(widget, False)
        sizes.append((widget.size(), widget.sizeHint(), widget.knobRect().size()))
    assert sizes[0] == sizes[1]
    assert sizes[0][0].height() == 22 and sizes[0][2] == QSize(22, 22)


def test_slider_that_is_dragged_is_drawn_where_its_value_is(dark, looks, on_block):
    looks("godraw")
    widget = slider()
    holder = on_block(widget, dark)
    widget.setValue(0)
    for _ in range(3):
        QApplication.processEvents()
    image = seen(holder, widget)
    behind = block(dark, 0)
    # Nothing of the track is in the accent, and the knob is at its start.
    assert image.pixelColor(11, MIDDLE) == ACCENT and image.pixelColor(2, MIDDLE) == behind
    assert near(image.pixelColor(24, MIDDLE), over(ink(dark, 12), behind))


def test_slider_at_its_end_is_in_the_accent_up_to_the_knob(dark, looks, on_block):
    looks("godraw")
    widget = slider()
    holder = on_block(widget, dark)
    widget.setValue(100)
    for _ in range(3):
        QApplication.processEvents()
    image = seen(holder, widget)
    assert widget.knobRect().x() == 118
    # Next to the ring, which is 10 around the middle of the knob.
    assert image.pixelColor(118, MIDDLE) == ACCENT
    assert image.pixelColor(120, MIDDLE) == block(dark, 0)


def test_part_in_the_accent_is_as_long_as_the_value_is_far_in_its_range(
    dark, looks, on_block
):
    looks("godraw")
    usual = slider()
    wanted = picture(on_block(usual, dark), usual)
    widget = slider()
    widget.setRange(50, 250)
    widget.setValue(200)
    assert picture(on_block(widget, dark), widget) == wanted


def test_slider_has_the_color_that_it_was_given_for_the_theme(dark, looks, on_block):
    looks("godraw")
    widget = slider()
    given = QColor("#c04060"), QColor("#40c060")
    widget.setThemeColor(*given)
    image = picture(on_block(widget, dark), widget)
    assert from_middle(image, 0) == (given[dark], given[dark])
    assert image.pixelColor(14, MIDDLE) == given[dark]


def test_slider_that_was_given_no_color_is_in_the_accent_of_the_look(dark, looks, on_block):
    looks("godraw")
    widget = LookSlider()
    widget.setFixedWidth(140)
    widget.setRange(0, 100)
    widget.setValue(75)
    image = picture(on_block(widget, dark), widget)
    own = QColor(OWN_ACCENT[dark])
    assert from_middle(image, 0) == (own, own)
    assert image.pixelColor(14, MIDDLE) == own


def test_slider_without_a_range_has_only_its_faint_track(dark, looks, on_block):
    looks("godraw")
    widget = slider()
    widget.setRange(5, 5)
    holder = on_block(widget, dark)
    for _ in range(3):
        QApplication.processEvents()
    image = seen(holder, widget)
    faint = over(ink(dark, 12), block(dark, 0))
    for x in (30, 70, 125):
        assert near(image.pixelColor(x, MIDDLE), faint), x


def test_slider_of_the_page_of_the_floating_window_follows_the_look(app, looks, tmp_path):
    looks("godraw")
    window = MainWindow(Settings(tmp_path / "settings.ini"), lambda limit: [])
    try:
        page = window.floating
        assert isinstance(page.transparency, LookSlider)
        page.set_accent(ACCENT)
        slider = page.transparency
        assert (slider.lightGrooveColor, slider.darkGrooveColor) == (ACCENT, ACCENT)
    finally:
        delete(window)
