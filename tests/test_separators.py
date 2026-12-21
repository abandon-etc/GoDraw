"""The lines between things."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QRegion
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from godraw.controls import DIVIDER, SEPARATOR, Separator
from godraw.theme import use_dark

ACROSS, DOWN = Qt.Orientation.Horizontal, Qt.Orientation.Vertical


def drawn(widget):
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image


def test_separators_are_not_those_of_the_library(app):
    for kind in Separator.__mro__:
        assert not kind.__module__.startswith("qfluentwidgets"), kind


def test_line_has_the_color_of_dividers_of_winui():
    assert [color.name(QColor.NameFormat.HexArgb) for color in DIVIDER] == ["#0f000000", "#15ffffff"]


@pytest.mark.parametrize("orientation", [ACROSS, DOWN])
def test_separator_is_as_thick_as_it_always_was(app, orientation):
    line = Separator(orientation)
    holder = QWidget()
    layout = (QVBoxLayout if orientation == ACROSS else QHBoxLayout)(holder)
    layout.addWidget(line)
    holder.resize(200, 200)
    holder.show()
    QApplication.processEvents()
    long = line.width() if orientation == ACROSS else line.height()
    thick = line.height() if orientation == ACROSS else line.width()
    assert thick == SEPARATOR == 3
    assert long > 100
    holder.close()
    holder.deleteLater()


@pytest.mark.parametrize("orientation", [ACROSS, DOWN])
def test_separator_is_a_line_in_its_middle(app, dark, orientation):
    line = Separator(orientation)
    line.resize(40, 3) if orientation == ACROSS else line.resize(3, 40)
    image = drawn(line)
    for along in (0, 20, 39):
        for across in range(3):
            x, y = (along, across) if orientation == ACROSS else (across, along)
            color = image.pixelColor(x, y)
            if across == 1:
                assert color.getRgb() == DIVIDER[dark].getRgb(), (x, y)
            else:
                assert color.alpha() == 0, (x, y)
    line.deleteLater()


def test_separator_follows_the_theme(app):
    line = Separator(ACROSS)
    line.resize(40, 3)
    use_dark(False)
    light = drawn(line).pixelColor(20, 1)
    use_dark(True)
    dark = drawn(line).pixelColor(20, 1)
    use_dark(False)
    assert light.getRgb() == DIVIDER[False].getRgb()
    assert dark.getRgb() == DIVIDER[True].getRgb()
    line.deleteLater()
