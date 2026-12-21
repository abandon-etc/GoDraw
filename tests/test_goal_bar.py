"""The bar of how much of the goal of a day is done."""

import pytest
from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QRegion
from PySide6.QtWidgets import QApplication, QProgressBar, QWidget

from godraw.theme import PROGRESS, ink, use_dark, use_style
from godraw.views import GOAL_GROW_MS, PROGRESS_TRACK, GoalBar

ACCENT = QColor("#c04060")


@pytest.fixture
def bar(app):
    widget = GoalBar()
    widget.setRange(0, 60)
    yield widget
    widget.deleteLater()
    use_style("windows")
    use_dark(False)


def drawn(widget):
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image


def at(bar, value):
    """Show this value at once."""
    bar.setValue(value)
    bar.growing.setCurrentTime(bar.growing.duration())


def same(found, expected, off=1):
    pairs = zip(found.getRgb(), expected.getRgb())
    assert all(abs(a - b) <= off for a, b in pairs), (found.name(QColor.NameFormat.HexArgb), expected.name(QColor.NameFormat.HexArgb))


def test_bar_is_not_that_of_the_library(bar):
    assert isinstance(bar, QProgressBar)
    for kind in type(bar).__mro__:
        assert not kind.__module__.startswith("qfluentwidgets"), kind


def test_bar_begins_at_nothing_done(bar):
    assert bar.value() == 0
    assert bar.shown == 0
    assert bar.growing.state() != QAbstractAnimation.State.Running


def test_bar_grows_evenly_to_its_value(bar):
    """As it always did, in 150 ms."""
    assert GOAL_GROW_MS == 150
    bar.setValue(30)
    assert bar.shown == 0
    animation = bar.growing
    assert animation.state() == QAbstractAnimation.State.Running
    assert (animation.startValue(), animation.endValue()) == (0, 30)
    assert animation.duration() == GOAL_GROW_MS
    assert animation.easingCurve().type() == QEasingCurve.Type.Linear
    animation.setCurrentTime(GOAL_GROW_MS // 2)
    assert bar.shown == 15
    animation.setCurrentTime(GOAL_GROW_MS)
    assert bar.shown == 30


def test_bar_goes_on_from_where_it_is_when_its_value_changes(bar):
    bar.setValue(60)
    bar.growing.setCurrentTime(GOAL_GROW_MS // 2)
    bar.setValue(10)
    assert (bar.growing.startValue(), bar.growing.endValue()) == (30, 10)
    assert bar.growing.currentTime() == 0


def test_values_beyond_the_goal_change_nothing(bar):
    """As in Qt, which the app leaves to: it gives the goal at most."""
    at(bar, 60)
    bar.setValue(90)
    assert bar.value() == 60
    assert bar.shown == 60


def test_track_of_winui_has_its_colors():
    assert [color.name(QColor.NameFormat.HexArgb) for color in PROGRESS_TRACK] == [
        "#72000000",
        "#8bffffff",
    ]


def test_bar_of_windows_is_round_on_a_thin_track(bar, dark):
    use_style("windows")
    bar.restyle()
    bar.set_accent(ACCENT)
    bar.resize(100, 4)
    assert bar.height() == 4
    at(bar, 30)
    image = drawn(bar)
    # Done, half of it, in the color of the progress of the app.
    for y in range(4):
        same(image.pixelColor(25, y), PROGRESS[dark])
    same(image.pixelColor(47, 1), PROGRESS[dark])
    # Round ends.
    for x, y in ((0, 0), (0, 3), (49, 0), (49, 3)):
        assert image.pixelColor(x, y).alpha() < 128, (x, y)
    # The rest: a line in the middle, 1 high, across 2 rows of pixels.
    half = QColor(PROGRESS_TRACK[dark])
    half.setAlphaF(PROGRESS_TRACK[dark].alphaF() / 2)
    for x in (51, 75, 98):
        for y in (1, 2):
            same(image.pixelColor(x, y), half, 2)
        for y in (0, 3):
            assert image.pixelColor(x, y).alpha() == 0, (x, y)


def test_bar_of_the_own_look_is_in_the_accent_on_a_faint_track(bar, dark):
    use_style("godraw")
    bar.restyle()
    bar.set_accent(ACCENT)
    bar.resize(100, 6)
    assert bar.height() == 6
    at(bar, 30)
    image = drawn(bar)
    for x, y in ((25, 0), (25, 3), (25, 5), (47, 3)):
        same(image.pixelColor(x, y), ACCENT)
    # Faint: its color is only roughly what is stored of it.
    for x, y in ((75, 0), (75, 3), (75, 5), (96, 3)):
        same(image.pixelColor(x, y), ink(dark, 10), 6)
    # Round ends.
    for x, y in ((0, 0), (0, 5), (99, 0), (99, 5)):
        assert image.pixelColor(x, y).alpha() < ink(dark, 10).alpha(), (x, y)


def test_bar_is_drawn_as_far_as_it_has_grown(bar):
    use_style("windows")
    bar.restyle()
    bar.resize(100, 4)
    bar.setValue(60)
    bar.growing.setCurrentTime(GOAL_GROW_MS // 4)
    image = drawn(bar)
    same(image.pixelColor(10, 2), PROGRESS[False])
    assert image.pixelColor(40, 0).alpha() == 0


def test_accent_shows_only_in_the_own_look(bar):
    use_style("windows")
    bar.restyle()
    bar.set_accent(ACCENT)
    bar.resize(100, 4)
    at(bar, 60)
    same(drawn(bar).pixelColor(50, 2), PROGRESS[False])
    use_style("godraw")
    bar.restyle()
    bar.set_accent(ACCENT)
    bar.resize(100, 6)
    same(drawn(bar).pixelColor(50, 3), ACCENT)


class Paints(QObject):
    """Counts how often a widget is drawn."""

    def __init__(self, widget):
        super().__init__()
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def test_bar_is_drawn_again_while_it_grows_and_when_its_accent_changes(bar):
    bar.resize(100, 4)
    bar.show()
    paints = Paints(bar)
    for change in (lambda: setattr(bar, "shown", 20), lambda: bar.set_accent(ACCENT)):
        QApplication.processEvents()
        count = paints.count
        change()
        QApplication.processEvents()
        assert paints.count > count
    bar.hide()


@pytest.mark.parametrize(("look", "high"), [("windows", 4), ("godraw", 6)])
def test_bar_is_cut_to_whole_pixels(bar, look, high):
    """As it always was: 1 of 60 on 153 is 2.55, which is drawn 2 wide."""
    use_style(look)
    bar.restyle()
    bar.set_accent(ACCENT)
    bar.resize(153, high)
    empty = drawn(bar)
    at(bar, 1)
    image = drawn(bar)
    column = lambda picture, x: [picture.pixelColor(x, y) for y in range(high)]
    assert column(image, 0) != column(empty, 0)
    for x in (2, 3, 76, 152):
        assert column(image, x) == column(empty, x), x
