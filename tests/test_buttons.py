"""The buttons with a text of the app, which it draws itself in the look of
Windows and in its own look."""

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from godraw.buttons import (
    ICON_GAP,
    ICON_SIZE,
    PADDING,
    AccentButton,
    Button,
    IconButton,
    ToggleButton,
    ToggleIconButton,
)
from godraw.icons import LookIcon
from godraw.options_page import ExpandButton
from godraw.views import ICON_FONTS, REFRESH_GLYPH
from godraw.theme import (
    OWN_ACCENT,
    block,
    look_events,
    scaled,
    use_dark,
    use_style,
    used_families,
)
from helpers import send_mouse
from test_own_buttons import looks, on_block, point_at  # noqa: F401
from test_own_look import near, seen

ACCENT = QColor("#005fb8")
LOOKS = {
    "windows": ("windows",),
    "godraw": ("godraw",),
    "handwriting": ("godraw", "zh_CN", True),
}
STATES = ("normal", "hover", "pressed", "disabled")


GRAY = QColor("#808080")


@pytest.fixture
def on_gray(app):
    """Show a button on gray, which shows how much of the button lets
    through what is behind it, until the test ends."""
    holders = []

    def show(button):
        holder = QWidget()
        palette = holder.palette()
        palette.setColor(QPalette.ColorRole.Window, GRAY)
        holder.setPalette(palette)
        holder.setAutoFillBackground(True)
        holder.resize(200, 80)
        button.setParent(holder)
        button.move(10, 10)
        holder.show()
        QApplication.processEvents()
        holders.append(holder)
        return holder

    yield show
    for holder in holders:
        holder.close()
        holder.deleteLater()


KINDS = ("plain", "icon", "expand", "accent", "toggle", "tool", "pin")


def make(kind, look):
    if kind == "plain":
        return Button("Ab")
    if kind == "icon":
        return Button("Ab", icon=LookIcon("SAVE"))
    if kind == "expand":
        return ExpandButton("Ab")
    if kind == "tool":
        # As large as those of the panel.
        button = IconButton(LookIcon("MORE"))
        button.setFixedSize(34, 32)
        return button
    if kind == "accent":
        button = AccentButton("Ab", icon=LookIcon("PLAY"))
    else:
        # On, which they are in the accent.
        if kind == "toggle":
            button = ToggleButton("Ab")
        else:
            button = ToggleIconButton(LookIcon("PIN"))
            button.setFixedSize(28, 24)
        button.setChecked(True)
    # The app gives one its accent in the look of Windows, which is that of
    # the system there.
    button.set_accent(ACCENT if look == "windows" else None)
    return button


def put_in(button, state):
    if state == "hover":
        point_at(button, True)
    elif state == "pressed":
        # With the mouse, which is over it then.
        point_at(button, True)
        send_mouse(button, QEvent.Type.MouseButtonPress, button.mapToGlobal(QPoint(5, 5)))
        assert button.isDown()
    elif state == "disabled":
        button.setEnabled(False)
    button.update()
    QApplication.processEvents()


def ink(image: QImage, fill: QColor) -> int:
    """How much the inside of a picture of a button is not its fill: its
    text, its icon and its round ends."""
    total = 0
    for y in range(2, image.height() - 2):
        for x in range(2, image.width() - 2):
            color = image.pixelColor(x, y)
            total += sum(abs(a - b) for a, b in zip(color.getRgb()[:3], fill.getRgb()[:3]))
    return round(total / 255)


def corner(image: QImage) -> int:
    """How much of the corner at the top left of a picture is not gray,
    which tells how round the corners are."""
    total = 0
    for y in range(6):
        for x in range(6):
            color = image.pixelColor(x, y)
            total += sum(abs(a - b) for a, b in zip(color.getRgb()[:3], GRAY.getRgb()[:3]))
    return total


def centroid(image: QImage) -> complex:
    """Where what is drawn on gray is, on average, as x + y * 1j."""
    total, weight = 0j, 0
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            part = sum(abs(a - b) for a, b in zip(color.getRgb()[:3], GRAY.getRgb()[:3]))
            total += part * complex(x, y)
            weight += part
    return total / weight


def fingerprint(image: QImage) -> tuple:
    """How large a picture of a button is, the colors of its fill and of its
    line at the top and at the bottom, how much is drawn inside, and how much
    of a corner is drawn."""
    wide, high = image.width(), image.height()
    fill = image.pixelColor(6, high // 2)
    top, bottom = image.pixelColor(wide // 2, 0), image.pixelColor(wide // 2, high - 1)
    names = (color.name()[1:] for color in (fill, top, bottom))
    return wide, high, *names, ink(image, fill), corner(image)


# On gray, in the fonts of Windows 11 and of the own look, by look,
# darkness, kind and state. In the own look, they are like the buttons that
# the app showed before it drew them itself, except their icons, which now
# have the color of their text: an icon is no longer fainter while its
# button is pressed, and one on a button in the accent that cannot be used
# is faint like its text.
PRINTS = {
    ('windows', False, 'plain', 'normal'): (41, 32, 'd9d9d9', 'a3a3a3', '919191', 117, 6990),
    ('windows', False, 'plain', 'hover'): (41, 32, 'bdbdbd', '969696', '858585', 102, 4719),
    ('windows', False, 'plain', 'pressed'): (41, 32, 'a4a4a4', '898989', '898989', 61, 2667),
    ('windows', False, 'plain', 'disabled'): (41, 32, 'a4a4a4', '898989', '898989', 36, 2667),
    ('windows', False, 'icon', 'normal'): (65, 32, 'd9d9d9', 'a3a3a3', '919191', 352, 6990),
    ('windows', False, 'icon', 'hover'): (65, 32, 'bdbdbd', '969696', '858585', 307, 4719),
    ('windows', False, 'icon', 'pressed'): (65, 32, 'a4a4a4', '898989', '898989', 184, 2667),
    ('windows', False, 'icon', 'disabled'): (65, 32, 'a4a4a4', '898989', '898989', 107, 2667),
    ('windows', False, 'expand', 'normal'): (60, 32, 'd9d9d9', 'a3a3a3', '919191', 156, 6990),
    ('windows', False, 'expand', 'hover'): (60, 32, 'bdbdbd', '969696', '858585', 136, 4719),
    ('windows', False, 'expand', 'pressed'): (60, 32, 'a4a4a4', '898989', '898989', 91, 2667),
    ('windows', False, 'expand', 'disabled'): (60, 32, 'a4a4a4', '898989', '898989', 66, 2667),
    ('windows', False, 'accent', 'normal'): (65, 32, '005fb8', '005fb8', '005fb8', 196, 6890),
    ('windows', False, 'accent', 'hover'): (65, 32, '0d62b2', '0761b5', '0761b5', 192, 6297),
    ('windows', False, 'accent', 'pressed'): (65, 32, '1a66ad', '0f63b1', '0f63b1', 131, 5696),
    ('windows', False, 'accent', 'disabled'): (65, 32, '646464', '727272', '727272', 188, 2298),
    ('windows', False, 'toggle', 'normal'): (41, 32, '005fb8', '005fb8', '005fb8', 97, 6890),
    ('windows', False, 'toggle', 'hover'): (41, 32, '0d62b2', '0761b5', '0761b5', 95, 6297),
    ('windows', False, 'toggle', 'pressed'): (41, 32, '1a66ad', '0f63b1', '0f63b1', 65, 5696),
    ('windows', False, 'toggle', 'disabled'): (41, 32, '646464', '727272', '727272', 93, 2298),
    ('windows', False, 'tool', 'normal'): (34, 32, '808080', '808080', '808080', 32, 0),
    ('windows', False, 'tool', 'hover'): (34, 32, '7b7b7b', '7b7b7b', '7b7b7b', 31, 480),
    ('windows', False, 'tool', 'pressed'): (34, 32, '7d7d7d', '7d7d7d', '7d7d7d', 22, 297),
    ('windows', False, 'tool', 'disabled'): (34, 32, '808080', '808080', '808080', 13, 0),
    ('windows', False, 'pin', 'normal'): (28, 24, '005fb8', '005fb8', '005fb8', 92, 6890),
    ('windows', False, 'pin', 'hover'): (28, 24, '0d62b2', '0761b5', '0761b5', 91, 6297),
    ('windows', False, 'pin', 'pressed'): (28, 24, '1a66ad', '0f63b1', '0f63b1', 62, 5696),
    ('windows', False, 'pin', 'disabled'): (28, 24, '646464', '727272', '727272', 89, 2298),
    ('windows', True, 'plain', 'normal'): (41, 32, '878787', '909090', '8d8d8d', 72, 915),
    ('windows', True, 'plain', 'hover'): (41, 32, '8a8a8a', '909090', '8e8e8e', 70, 1143),
    ('windows', True, 'plain', 'pressed'): (41, 32, '848484', '8b8b8b', '8b8b8b', 57, 603),
    ('windows', True, 'plain', 'disabled'): (41, 32, '858585', '8c8c8c', '8c8c8c', 27, 696),
    ('windows', True, 'icon', 'normal'): (65, 32, '878787', '909090', '8d8d8d', 219, 915),
    ('windows', True, 'icon', 'hover'): (65, 32, '8a8a8a', '909090', '8e8e8e', 213, 1143),
    ('windows', True, 'icon', 'pressed'): (65, 32, '848484', '8b8b8b', '8b8b8b', 173, 603),
    ('windows', True, 'icon', 'disabled'): (65, 32, '858585', '8c8c8c', '8c8c8c', 81, 696),
    ('windows', True, 'expand', 'normal'): (60, 32, '878787', '909090', '8d8d8d', 94, 915),
    ('windows', True, 'expand', 'hover'): (60, 32, '8a8a8a', '909090', '8e8e8e', 92, 1143),
    ('windows', True, 'expand', 'pressed'): (60, 32, '848484', '8b8b8b', '8b8b8b', 80, 603),
    ('windows', True, 'expand', 'disabled'): (60, 32, '858585', '8c8c8c', '8c8c8c', 49, 696),
    ('windows', True, 'accent', 'normal'): (65, 32, '005fb8', '005fb8', '005fb8', 113, 6890),
    ('windows', True, 'accent', 'hover'): (65, 32, '0d62b2', '0761b5', '0761b5', 117, 6297),
    ('windows', True, 'accent', 'pressed'): (65, 32, '1a66ad', '0f63b1', '0f63b1', 61, 5696),
    ('windows', True, 'accent', 'disabled'): (65, 32, '949494', '8a8a8a', '8a8a8a', 68, 1635),
    ('windows', True, 'toggle', 'normal'): (41, 32, '005fb8', '005fb8', '005fb8', 56, 6890),
    ('windows', True, 'toggle', 'hover'): (41, 32, '0d62b2', '0761b5', '0761b5', 58, 6297),
    ('windows', True, 'toggle', 'pressed'): (41, 32, '1a66ad', '0f63b1', '0f63b1', 30, 5696),
    ('windows', True, 'toggle', 'disabled'): (41, 32, '949494', '8a8a8a', '8a8a8a', 34, 1635),
    ('windows', True, 'tool', 'normal'): (34, 32, '808080', '808080', '808080', 36, 0),
    ('windows', True, 'tool', 'hover'): (34, 32, '878787', '878787', '878787', 34, 687),
    ('windows', True, 'tool', 'pressed'): (34, 32, '858585', '858585', '858585', 27, 474),
    ('windows', True, 'tool', 'disabled'): (34, 32, '808080', '808080', '808080', 13, 0),
    ('windows', True, 'pin', 'normal'): (28, 24, '005fb8', '005fb8', '005fb8', 53, 6890),
    ('windows', True, 'pin', 'hover'): (28, 24, '0d62b2', '0761b5', '0761b5', 55, 6297),
    ('windows', True, 'pin', 'pressed'): (28, 24, '1a66ad', '0f63b1', '0f63b1', 29, 5696),
    ('windows', True, 'pin', 'disabled'): (28, 24, '949494', '8a8a8a', '8a8a8a', 32, 1635),
    ('godraw', False, 'plain', 'normal'): (43, 32, '7b7a7a', '7e7d7d', '7e7d7d', 58, 29),
    ('godraw', False, 'plain', 'hover'): (43, 32, '777676', '7b7b7b', '7b7b7b', 60, 53),
    ('godraw', False, 'plain', 'pressed'): (43, 32, '747372', '7a7a79', '7a7a79', 61, 65),
    ('godraw', False, 'plain', 'disabled'): (43, 32, '7d7c7c', '7e7e7e', '7e7e7e', 23, 21),
    ('godraw', False, 'icon', 'normal'): (67, 32, '7b7a7a', '7e7d7d', '7e7d7d', 141, 29),
    ('godraw', False, 'icon', 'hover'): (67, 32, '777676', '7b7b7b', '7b7b7b', 138, 53),
    ('godraw', False, 'icon', 'pressed'): (67, 32, '747372', '7a7a79', '7a7a79', 137, 65),
    ('godraw', False, 'icon', 'disabled'): (67, 32, '7d7c7c', '7e7e7e', '7e7e7e', 55, 21),
    ('godraw', False, 'expand', 'normal'): (62, 32, '7b7a7a', '7e7d7d', '7e7d7d', 70, 29),
    ('godraw', False, 'expand', 'hover'): (62, 32, '777676', '7b7b7b', '7b7b7b', 71, 53),
    ('godraw', False, 'expand', 'pressed'): (62, 32, '747372', '7a7a79', '7a7a79', 72, 65),
    ('godraw', False, 'expand', 'disabled'): (62, 32, '7d7c7c', '7e7e7e', '7e7e7e', 35, 21),
    ('godraw', False, 'accent', 'normal'): (67, 32, '557a60', '6b7d70', '6b7d70', 186, 137),
    ('godraw', False, 'accent', 'hover'): (67, 32, '597b63', '6c7d71', '6c7d71', 180, 121),
    ('godraw', False, 'accent', 'pressed'): (67, 32, '5e7c67', '6f7e74', '6f7e74', 174, 109),
    ('godraw', False, 'accent', 'disabled'): (67, 32, '777676', '7b7b7b', '7b7b7b', 40, 53),
    ('godraw', False, 'toggle', 'normal'): (43, 32, '557a60', '6b7d70', '6b7d70', 120, 137),
    ('godraw', False, 'toggle', 'hover'): (43, 32, '597b63', '6c7d71', '6c7d71', 115, 121),
    ('godraw', False, 'toggle', 'pressed'): (43, 32, '5e7c67', '6f7e74', '6f7e74', 83, 109),
    ('godraw', False, 'toggle', 'disabled'): (43, 32, '646464', '727272', '727272', 121, 144),
    ('godraw', False, 'tool', 'normal'): (34, 32, '808080', '808080', '808080', 19, 0),
    ('godraw', False, 'tool', 'hover'): (34, 32, '7b7b7b', '7b7b7b', '7b7b7b', 18, 444),
    ('godraw', False, 'tool', 'pressed'): (34, 32, '7d7d7d', '7d7d7d', '7d7d7d', 18, 276),
    ('godraw', False, 'tool', 'disabled'): (34, 32, '808080', '808080', '808080', 7, 0),
    ('godraw', False, 'pin', 'normal'): (28, 24, '557a60', '6b7d70', '6b7d70', 73, 2068),
    ('godraw', False, 'pin', 'hover'): (28, 24, '597b63', '6c7d71', '6c7d71', 72, 1868),
    ('godraw', False, 'pin', 'pressed'): (28, 24, '5e7c67', '6f7e74', '6f7e74', 71, 1613),
    ('godraw', False, 'pin', 'disabled'): (28, 24, '646464', '727272', '727272', 11, 2142),
    ('godraw', True, 'plain', 'normal'): (43, 32, '868685', '838383', '838383', 64, 27),
    ('godraw', True, 'plain', 'hover'): (43, 32, '8c8b89', '868584', '868584', 66, 52),
    ('godraw', True, 'plain', 'pressed'): (43, 32, '908f8d', '888887', '888887', 67, 76),
    ('godraw', True, 'plain', 'disabled'): (43, 32, '848484', '828282', '828282', 25, 18),
    ('godraw', True, 'icon', 'normal'): (67, 32, '868685', '838383', '838383', 154, 27),
    ('godraw', True, 'icon', 'hover'): (67, 32, '8c8b89', '868584', '868584', 152, 52),
    ('godraw', True, 'icon', 'pressed'): (67, 32, '908f8d', '888887', '888887', 149, 76),
    ('godraw', True, 'icon', 'disabled'): (67, 32, '848484', '828282', '828282', 60, 18),
    ('godraw', True, 'expand', 'normal'): (62, 32, '868685', '838383', '838383', 76, 27),
    ('godraw', True, 'expand', 'hover'): (62, 32, '8c8b89', '868584', '868584', 78, 52),
    ('godraw', True, 'expand', 'pressed'): (62, 32, '908f8d', '888887', '888887', 79, 76),
    ('godraw', True, 'expand', 'disabled'): (62, 32, '848484', '828282', '828282', 38, 18),
    ('godraw', True, 'accent', 'normal'): (67, 32, 'a5b09a', '93988d', '93988d', 171, 185),
    ('godraw', True, 'accent', 'hover'): (67, 32, 'a1ab97', '90958b', '90958b', 163, 167),
    ('godraw', True, 'accent', 'pressed'): (67, 32, '9ea795', '8f948b', '8f948b', 157, 150),
    ('godraw', True, 'accent', 'disabled'): (67, 32, '8c8b89', '868584', '868584', 45, 52),
    ('godraw', True, 'toggle', 'normal'): (43, 32, 'a5b09a', '93988d', '93988d', 136, 185),
    ('godraw', True, 'toggle', 'hover'): (43, 32, 'a1ab97', '90958b', '90958b', 130, 167),
    ('godraw', True, 'toggle', 'pressed'): (43, 32, '9ea795', '8f948b', '8f948b', 78, 150),
    ('godraw', True, 'toggle', 'disabled'): (43, 32, '949494', '8a8a8a', '8a8a8a', 54, 102),
    ('godraw', True, 'tool', 'normal'): (34, 32, '808080', '808080', '808080', 20, 0),
    ('godraw', True, 'tool', 'hover'): (34, 32, '878787', '878787', '878787', 19, 639),
    ('godraw', True, 'tool', 'pressed'): (34, 32, '858585', '858585', '858585', 19, 444),
    ('godraw', True, 'tool', 'disabled'): (34, 32, '808080', '808080', '808080', 7, 0),
    ('godraw', True, 'pin', 'normal'): (28, 24, 'a5b09a', '93988d', '93988d', 62, 2836),
    ('godraw', True, 'pin', 'hover'): (28, 24, 'a1ab97', '90958b', '90958b', 60, 2522),
    ('godraw', True, 'pin', 'pressed'): (28, 24, '9ea795', '8f948b', '8f948b', 59, 2290),
    ('godraw', True, 'pin', 'disabled'): (28, 24, '949494', '8a8a8a', '8a8a8a', 14, 1527),
    ('handwriting', False, 'plain', 'normal'): (47, 40, '7b7a7a', '7e7d7d', '7e7d7d', 113, 0),
    ('handwriting', False, 'plain', 'hover'): (47, 40, '777676', '7b7b7b', '7b7b7b', 116, 0),
    ('handwriting', False, 'plain', 'pressed'): (47, 40, '747372', '7a7a79', '7a7a79', 119, 0),
    ('handwriting', False, 'plain', 'disabled'): (47, 40, '7d7c7c', '7e7e7e', '7e7e7e', 44, 0),
    ('handwriting', False, 'icon', 'normal'): (71, 40, '7b7a7a', '7e7d7d', '7e7d7d', 196, 0),
    ('handwriting', False, 'icon', 'hover'): (71, 40, '777676', '7b7b7b', '7b7b7b', 195, 0),
    ('handwriting', False, 'icon', 'pressed'): (71, 40, '747372', '7a7a79', '7a7a79', 194, 0),
    ('handwriting', False, 'icon', 'disabled'): (71, 40, '7d7c7c', '7e7e7e', '7e7e7e', 76, 0),
    ('handwriting', False, 'expand', 'normal'): (66, 40, '7b7a7a', '7e7d7d', '7e7d7d', 125, 0),
    ('handwriting', False, 'expand', 'hover'): (66, 40, '777676', '7b7b7b', '7b7b7b', 127, 0),
    ('handwriting', False, 'expand', 'pressed'): (66, 40, '747372', '7a7a79', '7a7a79', 130, 0),
    ('handwriting', False, 'expand', 'disabled'): (66, 40, '7d7c7c', '7e7e7e', '7e7e7e', 56, 0),
    ('handwriting', False, 'accent', 'normal'): (71, 40, '557a60', '6b7d70', '6b7d70', 298, 0),
    ('handwriting', False, 'accent', 'hover'): (71, 40, '597b63', '6c7d71', '6c7d71', 289, 0),
    ('handwriting', False, 'accent', 'pressed'): (71, 40, '5e7c67', '6f7e74', '6f7e74', 277, 0),
    ('handwriting', False, 'accent', 'disabled'): (71, 40, '777676', '7b7b7b', '7b7b7b', 67, 0),
    ('handwriting', False, 'toggle', 'normal'): (47, 40, '557a60', '6b7d70', '6b7d70', 232, 0),
    ('handwriting', False, 'toggle', 'hover'): (47, 40, '597b63', '6c7d71', '6c7d71', 224, 0),
    ('handwriting', False, 'toggle', 'pressed'): (47, 40, '5e7c67', '6f7e74', '6f7e74', 162, 0),
    ('handwriting', False, 'toggle', 'disabled'): (47, 40, '646464', '727272', '727272', 235, 0),
    ('handwriting', False, 'tool', 'normal'): (34, 32, '808080', '808080', '808080', 19, 0),
    ('handwriting', False, 'tool', 'hover'): (34, 32, '7b7b7b', '7b7b7b', '7b7b7b', 18, 444),
    ('handwriting', False, 'tool', 'pressed'): (34, 32, '7d7d7d', '7d7d7d', '7d7d7d', 18, 276),
    ('handwriting', False, 'tool', 'disabled'): (34, 32, '808080', '808080', '808080', 7, 0),
    ('handwriting', False, 'pin', 'normal'): (28, 24, '557a60', '6b7d70', '6b7d70', 73, 2068),
    ('handwriting', False, 'pin', 'hover'): (28, 24, '597b63', '6c7d71', '6c7d71', 72, 1868),
    ('handwriting', False, 'pin', 'pressed'): (28, 24, '5e7c67', '6f7e74', '6f7e74', 71, 1613),
    ('handwriting', False, 'pin', 'disabled'): (28, 24, '646464', '727272', '727272', 11, 2142),
    ('handwriting', True, 'plain', 'normal'): (47, 40, '868685', '838383', '838383', 123, 0),
    ('handwriting', True, 'plain', 'hover'): (47, 40, '8c8b89', '868584', '868584', 128, 0),
    ('handwriting', True, 'plain', 'pressed'): (47, 40, '908f8d', '888887', '888887', 131, 0),
    ('handwriting', True, 'plain', 'disabled'): (47, 40, '848484', '828282', '828282', 49, 0),
    ('handwriting', True, 'icon', 'normal'): (71, 40, '868685', '838383', '838383', 214, 0),
    ('handwriting', True, 'icon', 'hover'): (71, 40, '8c8b89', '868584', '868584', 213, 0),
    ('handwriting', True, 'icon', 'pressed'): (71, 40, '908f8d', '888887', '888887', 213, 0),
    ('handwriting', True, 'icon', 'disabled'): (71, 40, '848484', '828282', '828282', 83, 0),
    ('handwriting', True, 'expand', 'normal'): (66, 40, '868685', '838383', '838383', 136, 0),
    ('handwriting', True, 'expand', 'hover'): (66, 40, '8c8b89', '868584', '868584', 140, 0),
    ('handwriting', True, 'expand', 'pressed'): (66, 40, '908f8d', '888887', '888887', 142, 0),
    ('handwriting', True, 'expand', 'disabled'): (66, 40, '848484', '828282', '828282', 62, 0),
    ('handwriting', True, 'accent', 'normal'): (71, 40, 'a5b09a', '93988d', '93988d', 280, 0),
    ('handwriting', True, 'accent', 'hover'): (71, 40, 'a1ab97', '90958b', '90958b', 266, 0),
    ('handwriting', True, 'accent', 'pressed'): (71, 40, '9ea795', '8f948b', '8f948b', 255, 0),
    ('handwriting', True, 'accent', 'disabled'): (71, 40, '8c8b89', '868584', '868584', 73, 0),
    ('handwriting', True, 'toggle', 'normal'): (47, 40, 'a5b09a', '93988d', '93988d', 264, 0),
    ('handwriting', True, 'toggle', 'hover'): (47, 40, 'a1ab97', '90958b', '90958b', 252, 0),
    ('handwriting', True, 'toggle', 'pressed'): (47, 40, '9ea795', '8f948b', '8f948b', 151, 0),
    ('handwriting', True, 'toggle', 'disabled'): (47, 40, '949494', '8a8a8a', '8a8a8a', 105, 0),
    ('handwriting', True, 'tool', 'normal'): (34, 32, '808080', '808080', '808080', 20, 0),
    ('handwriting', True, 'tool', 'hover'): (34, 32, '878787', '878787', '878787', 19, 639),
    ('handwriting', True, 'tool', 'pressed'): (34, 32, '858585', '858585', '858585', 19, 444),
    ('handwriting', True, 'tool', 'disabled'): (34, 32, '808080', '808080', '808080', 7, 0),
    ('handwriting', True, 'pin', 'normal'): (28, 24, 'a5b09a', '93988d', '93988d', 62, 2836),
    ('handwriting', True, 'pin', 'hover'): (28, 24, 'a1ab97', '90958b', '90958b', 60, 2522),
    ('handwriting', True, 'pin', 'pressed'): (28, 24, '9ea795', '8f948b', '8f948b', 59, 2290),
    ('handwriting', True, 'pin', 'disabled'): (28, 24, '949494', '8a8a8a', '8a8a8a', 14, 1527),
}


@pytest.mark.parametrize("look", LOOKS)
def test_buttons_look_like_before(looks, on_gray, look):
    looks(*LOOKS[look])
    wrong = []
    for dark in (False, True):
        use_dark(dark)
        for kind in KINDS:
            for state in STATES:
                button = make(kind, look)
                holder = on_gray(button)
                put_in(button, state)
                got = fingerprint(seen(holder, button))
                want = PRINTS[look, dark, kind, state]
                colors = zip(got[2:5], want[2:5], strict=True)
                if (
                    got[:2] != want[:2]
                    or not all(near(QColor(f"#{a}"), QColor(f"#{b}"), 1) for a, b in colors)
                    or abs(got[5] - want[5]) > max(3, want[5] // 30)
                    or abs(got[6] - want[6]) > 6
                ):
                    wrong.append((dark, kind, state, got, want))
    use_dark(False)
    assert not wrong


def test_icon_is_before_the_text_in_the_middle(looks, on_block):
    looks("windows")
    button = Button("", icon=LookIcon("SAVE"))
    button.setFixedSize(200, 32)
    holder = on_block(button, False)
    image = seen(holder, button)
    fill = image.pixelColor(6, 16)
    drawn = [
        x
        for x in range(image.width())
        for y in range(4, 28)
        if not near(image.pixelColor(x, y), fill, 40)
    ]
    # The glyph fills its square of 16 from side to side.
    left = PADDING[0] + (200 - button.minimumSizeHint().width()) // 2
    assert (min(drawn), max(drawn)) == (left, left + 15)


@pytest.mark.parametrize("kind", ["icon", "accent"])
def test_icon_is_fainter_while_the_button_is_pressed_by_the_keyboard_too(
    looks, on_block, kind
):
    looks("windows")
    button = make(kind, "windows")
    holder = on_block(button, False)
    button.setFocus()

    def icon():
        button.update()
        QApplication.processEvents()
        image = seen(holder, button).copy(PADDING[0], 8, 16, 16)
        return ink(image, image.pixelColor(0, 0))

    usual = icon()
    QTest.keyPress(button, Qt.Key.Key_Space)
    assert button.isDown()
    assert icon() < 0.85 * usual
    QTest.keyRelease(button, Qt.Key.Key_Space)
    assert icon() == usual


def test_icon_of_a_button_with_only_an_icon_is_in_the_middle(looks, on_gray):
    looks("windows")
    button = IconButton(LookIcon("SAVE"))
    button.setFixedSize(34, 32)
    holder = on_gray(button)
    image = seen(holder, button)
    drawn = [
        (x, y)
        for x in range(34)
        for y in range(32)
        if not near(image.pixelColor(x, y), GRAY, 40)
    ]
    # The glyph fills its square of 16.
    xs, ys = [x for x, _ in drawn], [y for _, y in drawn]
    assert (min(xs), max(xs)) == (9, 24)
    assert min(ys) >= 8 and max(ys) <= 23


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_sign_of_a_button_with_only_an_icon_is_in_the_middle(looks, on_gray, look):
    looks(look)
    # Like the button that starts a timer again in the look of Windows.
    button = IconButton()
    button.setText(REFRESH_GLYPH)
    font = QFont(ICON_FONTS)
    font.setPixelSize(15)
    button.setFont(font)
    button.setFixedSize(34, 32)
    holder = on_gray(button)

    def drawn():
        button.update()
        QApplication.processEvents()
        image = seen(holder, button)
        points = [
            (x, y)
            for x in range(34)
            for y in range(32)
            if not near(image.pixelColor(x, y), GRAY, 40)
        ]
        # Not the fill of the button, which is there while it is pressed.
        return points, ink(image, image.pixelColor(2, 16))

    points, usual = drawn()
    # Where the sign is when it is written in the middle of the button.
    middle = QImage(34, 32, QImage.Format.Format_ARGB32)
    middle.fill(GRAY)
    painter = QPainter(middle)
    painter.setFont(font)
    painter.setPen(button.ink())
    painter.drawText(middle.rect(), Qt.AlignmentFlag.AlignCenter, REFRESH_GLYPH)
    painter.end()
    image = seen(holder, button)
    assert abs(centroid(image) - centroid(middle)) < 0.2
    # Fainter while it is pressed, and more while it cannot be used.
    button.setDown(True)
    pressed = drawn()[1]
    assert pressed < 0.9 * usual
    button.setDown(False)
    assert drawn()[1] == usual
    button.setEnabled(False)
    assert drawn()[1] < min(0.6 * usual, pressed)


@pytest.mark.parametrize("kind", ["toggle", "pin"])
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_buttons_that_are_on_or_off_are_in_the_accent_while_on(
    looks, on_gray, set_accent, kind, look
):
    looks(look)
    set_accent("#c04060")
    button = ToggleButton("Ab") if kind == "toggle" else ToggleIconButton(LookIcon("PIN"))
    button.setFixedSize(40, 32)
    holder = on_gray(button)

    def fill():
        button.update()
        QApplication.processEvents()
        return seen(holder, button).pixelColor(3, 16)

    off = fill()
    assert not near(off, QColor("#c04060"), 40)
    button.click()
    assert button.isChecked()
    usual = QColor("#c04060") if look == "windows" else OWN_ACCENT[False]
    assert near(fill(), usual, 1)
    button.set_accent(QColor("#40c060"))
    assert near(fill(), QColor("#40c060"), 1)
    button.click()
    assert near(fill(), off, 1)


def test_icon_gets_room_before_the_text(looks, on_block):
    looks("windows")
    button = Button("Ab", icon=LookIcon("SAVE"))
    plain = Button("Ab")
    assert button.sizeHint().width() - plain.sizeHint().width() == ICON_SIZE + ICON_GAP
    on_block(button, False)
    picture = button.grab().toImage()
    button.set_icon(None)
    assert button.sizeHint() == plain.sizeHint()
    assert button.look_icon() is None
    button.set_icon(LookIcon("PAUSE"))
    assert button.sizeHint().width() - plain.sizeHint().width() == ICON_SIZE + ICON_GAP
    button.resize(button.sizeHint())
    QApplication.processEvents()
    assert button.grab().toImage() != picture


class Paints(QObject):
    """Counts how often a widget is drawn."""

    def __init__(self, widget):
        super().__init__(widget)
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        self.count += event.type() == QEvent.Type.Paint
        return False


def test_another_icon_is_shown_at_once(looks, on_block):
    looks("windows")
    button = Button("Ab", icon=LookIcon("PLAY"))
    on_block(button, False)
    paints = Paints(button)
    QApplication.processEvents()
    before = paints.count
    # As large as the one before.
    button.set_icon(LookIcon("PAUSE"))
    QApplication.processEvents()
    assert button.look_icon().name == "PAUSE"
    assert paints.count > before


def test_button_that_expands_has_room_for_its_arrow(looks):
    looks("windows")
    assert ExpandButton("Ab").sizeHint().width() - Button("Ab").sizeHint().width() == 19
    assert ExpandButton("Ab").isCheckable()


def test_buttons_follow_the_theme_the_look_and_the_fonts(looks, on_block):
    looks("windows")
    button = Button("Ab")
    holder = on_block(button, False)
    sheets = [button.styleSheet()]
    pictures = [seen(holder, button)]

    def changed():
        QApplication.processEvents()
        sheets.append(button.styleSheet())
        pictures.append(seen(holder, button))
        assert sheets[-1] != sheets[-2]
        assert pictures[-1] != pictures[-2]

    use_dark(True)
    changed()
    use_dark(False)
    changed()
    assert sheets[-1] == sheets[0]
    looks("godraw")
    changed()
    # Larger text in the handwriting needs rounder ends.
    looks("godraw", "zh_CN", True)
    changed()
    looks("windows")
    changed()
    assert sheets[-1] == sheets[0]


def test_buttons_write_in_the_fonts_of_the_look(looks):
    looks("windows")
    button = Button("Ab")
    usual = used_families()
    assert button.font().families() == usual
    assert button.font().pixelSize() == 14
    # Also one that is there already.
    looks("godraw", "zh_CN", True)
    assert button.font().families() == used_families() != usual
    assert button.font().pixelSize() == scaled(14) > 14
    assert Button("Ab").font() == button.font()


def test_a_button_is_not_styled_again_for_nothing(looks, on_block, monkeypatch):
    looks("windows")
    button = Button("Ab")
    on_block(button, False)
    calls = []
    monkeypatch.setattr(button, "setStyleSheet", calls.append)
    for signal in (look_events.dark_changed, look_events.style_changed, look_events.fonts_changed):
        signal.emit()
    assert calls == []


def test_a_deleted_button_does_not_hear_of_changes(looks):
    looks("windows")
    button = Button("Ab")
    button.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    use_dark(True)
    use_style("godraw")
    use_dark(False)


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_rules_of_its_own_count_more_and_follow_the_theme(looks, on_block, look):
    looks(look)
    button = Button("Ab")
    button.set_rules("QPushButton{background:#ff0000}", "QPushButton{background:#00ff00}")
    holder = on_block(button, False)
    middle = button.height() // 2
    assert seen(holder, button).pixelColor(button.width() // 2, 2) == QColor("#ff0000")
    use_dark(True)
    QApplication.processEvents()
    assert seen(holder, button).pixelColor(button.width() // 2, middle - 10) == QColor("#00ff00")
    use_dark(False)
    # The same for both.
    button.set_rules("QPushButton{background:#0000ff}")
    QApplication.processEvents()
    assert seen(holder, button).pixelColor(button.width() // 2, 2) == QColor("#0000ff")


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_button_in_the_accent_takes_one_or_that_of_the_look(
    looks, on_block, set_accent, look, dark
):
    looks(look)
    set_accent("#c04060")
    button = AccentButton("Ab")
    holder = on_block(button, dark)

    def fill():
        button.update()
        QApplication.processEvents()
        return seen(holder, button).pixelColor(button.width() // 2, button.height() - 3)

    # That of the system in the look of Windows.
    assert near(fill(), QColor("#c04060") if look == "windows" else OWN_ACCENT[dark], 1)
    button.set_accent(QColor("#40c060"))
    assert near(fill(), QColor("#40c060"), 1)
    assert button.accent() == QColor("#40c060")
    button.set_accent(None)
    assert near(fill(), QColor("#c04060") if look == "windows" else OWN_ACCENT[dark], 1)
    assert fill() != block(dark, 0)
