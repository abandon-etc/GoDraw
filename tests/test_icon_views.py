"""What shows an icon or a picture: as large as it is, and the signs of
the bars in the look of Windows."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget

from godraw.icons import SIGNS, IconView, LookIcon, RoundedPicture, Sign
from godraw.main_window import LOGO
from godraw.theme import ERROR_TEXT, SUCCESS_FILL, use_dark


def shown(widget, ratio=1.0):
    """What a widget draws, on nothing."""
    image = QImage(widget.size() * ratio, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    image.setDevicePixelRatio(1.0)
    return image


def drawn(icon, size):
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    icon.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


@pytest.mark.parametrize("name", ["PLAY", "TRANSPARENT"])
def test_view_shows_its_icon_in_all_of_itself(dark, name):
    view = IconView(LookIcon(name))
    view.setFixedSize(24, 24)
    assert shown(view) == drawn(LookIcon(name), 24)
    parent = QWidget()
    child = IconView(LookIcon(name), parent)
    assert child.parent() is parent


def test_signs_are_those_of_windows(dark):
    assert SUCCESS_FILL == (QColor("#0f7b0f"), QColor("#6ccb5f"))
    assert set(SIGNS) == {"ERROR", "SUCCESS"}
    for kind, colors in (("ERROR", ERROR_TEXT), ("SUCCESS", SUCCESS_FILL)):
        image = drawn(Sign(kind), 64)
        # A circle in the color of the kind, as large as it fits.
        assert image.pixelColor(32, 4) == colors[dark]
        assert image.pixelColor(2, 32).alpha() == 255
        assert image.pixelColor(0, 0).alpha() == 0
        # With a mark like text on it.
        mark = QColor("black" if dark else "white")
        marked = [
            (x, y)
            for x in range(64)
            for y in range(64)
            if image.pixelColor(x, y) == mark
        ]
        assert len(marked) > 60, kind


def test_sign_follows_the_theme(app):
    view = IconView(Sign("SUCCESS"))
    view.setFixedSize(16, 16)
    try:
        use_dark(False)
        light = shown(view)
        use_dark(True)
        assert shown(view) != light
        assert shown(view).pixelColor(8, 1) == SUCCESS_FILL[1]
    finally:
        use_dark(False)


def test_picture_has_round_corners(app):
    picture = RoundedPicture(LOGO, 6)
    picture.setFixedSize(32, 32)
    image = shown(picture)
    # Nothing at the corners, all of it in the middle.
    for x, y in ((0, 0), (31, 0), (0, 31), (31, 31)):
        assert image.pixelColor(x, y).alpha() == 0
    assert image.pixelColor(1, 16).alpha() == 255
    # The corners are smooth: points on their curves are partly covered.
    for xs, ys in ((range(6), range(6)), (range(26, 32), range(26, 32))):
        partly = [(x, y) for x in xs for y in ys if 0 < image.pixelColor(x, y).alpha() < 255]
        assert len(partly) >= 3
    assert picture.image == QImage(LOGO)
    assert picture.focusPolicy() == Qt.FocusPolicy.NoFocus


# On a screen with more points for each pixel, what the picture shows.
SHARP = """
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
app = QApplication([])
from godraw.icons import RoundedPicture
from godraw.main_window import LOGO
picture = RoundedPicture(LOGO, 6)
picture.setFixedSize(32, 32)
image = picture.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
side = image.width()
sharp = QImage(LOGO).scaled(
    side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
edge = side * 6 // 32
inner = range(edge, side - edge)
print(side, all(image.pixelColor(x, y) == sharp.pixelColor(x, y) for x in inner for y in inner))
"""


@pytest.mark.parametrize("scale", ["1.5", "2"])
def test_picture_is_sharp_where_a_pixel_has_more_points(scale):
    environment = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        QT_SCALE_FACTOR=scale,
        PYTHONPATH=str(Path(__file__).parents[1] / "src"),
    )
    result = subprocess.run(
        [sys.executable, "-c", SHARP],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        env=environment,
    )
    assert result.returncode == 0, result.stderr
    # The picture made as large as the points that it covers: not one that
    # was made smaller and then larger again.
    # The last line: the library writes something before it.
    last = result.stdout.strip().splitlines()[-1]
    assert last.split() == [str(round(32 * float(scale))), "True"]
