"""The icons of the app: glyphs of the icon font of Windows, or lines like
them, in the look of Windows, and lines drawn as by hand in the own look of
GoDraw."""

import json
from functools import cache
from importlib.resources import files

from PySide6.QtCore import QByteArray, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QRawFont,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from godraw.theme import ERROR_TEXT, OWN_INK, SUCCESS_FILL, is_dark, own

# Of the lines, in the box of 24 that they are drawn in. It goes with the
# handwriting.
LINE_WIDTH = 1.5
# What an icon shows of that box, from the left and the top of it: the
# lines leave the edges of the box empty, and are larger without them.
LEFT, TOP, SIDE = 1.25, 1.5, 21
# Qt draws a line much fainter that is as wide as a pixel of the screen,
# or less. So the lines of a small icon are a little wider than a pixel.
LEAST_PIXELS = 1.03

# The icon fonts of Windows: that of Windows 11, and the older one, which
# Windows 10 has instead.
FLUENT_ICONS, MDL2_ASSETS = "Segoe Fluent Icons", "Segoe MDL2 Assets"
# The glyph of each icon in the look of Windows, by its name. The icons of
# Windows draw these, and the app had them so far.
GLYPHS = {
    "ARROW_DOWN": 0xE972,
    "CAFE": 0xEC32,
    "CHAT": 0xE8F2,
    "CHEVRON_DOWN_MED": 0xE972,
    "CHEVRON_RIGHT_MED": 0xE974,
    "DELETE": 0xE74D,
    "EDIT": 0xE70F,
    "FIT_PAGE": 0xE9A6,
    "FULL_SCREEN": 0xE740,
    "HISTORY": 0xE81C,
    "LANGUAGE": 0xF2B7,
    "MORE": 0xE712,
    "PALETTE": 0xE790,
    "PAUSE": 0xE769,
    "PENCIL_INK": 0xEE56,
    "PIN": 0xE718,
    "PLAY": 0xE768,
    "POWER_BUTTON": 0xE7E8,
    "RETURN": 0xE0A6,
    "RINGER": 0xEA8F,
    "SAVE": 0xE74E,
    "SAVE_COPY": 0xEA35,
    "SETTING": 0xE713,
    "STOP_WATCH": 0xE916,
    "SYNC": 0xE895,
    "TAG": 0xE8EC,
}
# Icons that are only in the look of Windows: in the menu of a field, where
# the own look shows none, and on the buttons for more and less in a field
# and in a check box, where it draws its own arrows and mark.
WINDOWS_GLYPHS = {
    "COPY": 0xE8C8,
    "CUT": 0xE8C6,
    "PASTE": 0xE77F,
    "UNDO": 0xE7A7,
    "CHEVRON_UP": 0xE70E,
    "CHEVRON_DOWN": 0xE70D,
    "CHECK_MARK": 0xE73E,
}
# Those whose glyph is the one of the older font.
OLDER = {"SYNC"}
# A glyph fills the square of its icon as far as it can, in the middle of
# it. These are smaller, and here, in a square of 16: the left, the top,
# the right and the bottom.
PLACES = {
    "ARROW_DOWN": (1.39, 4.89, 14.2, 12.11),
    "FIT_PAGE": (0, 1.95, 16, 13.95),
    "MORE": (0, 6.25, 16, 9.45),
    "RETURN": (1.17, 1.95, 13.98, 13.95),
}
# The icons that the icon fonts have no glyph for, drawn like the others in
# a square of 16: lines with round ends, each about as wide as a sixteenth
# of it. FILL is the color of what is filled.
DRAWN = {
    "BACKGROUND_FILL": '<g stroke-width="1.01"><path d="M6.5 0.51V3.72"/>'
    '<path d="M6.5 2.22L11.79 7.5L5.5 13.79L0.23 8.5Z"/><path d="M0.23 8.5H10.79"/>'
    '<path d="M13.53 9.52L15.26 12.48A2.02 2.02 0 1 1 11.78 12.47Z"/></g>',
    "FONT": '<g stroke-width="1.02"><rect x="0.5" y="2.5" width="15" height="11" rx="2.5"/>'
    '<path d="M5.5 6.48V5.5H10.5V6.48M8 5.5V10.5M7.02 10.5H8.98"/></g>',
    "TRANSPARENT": '<path fill="FILL" stroke="FILL" stroke-width="0.6" d="M4.5 0.84'
    'Q5.67 4.33 9.16 5.5Q5.67 6.67 4.5 10.16Q3.33 6.67 -0.16 5.5Q3.33 4.33 4.5 0.84Z"/>'
    '<path stroke-width="1.1" d="M9.04 2.45H10.94M13.61 2.45A1.95 1.95 0 0 1 15.56 4.4'
    "M15.56 7.05V8.95M15.56 11.6A1.95 1.95 0 0 1 13.61 13.55M10.94 13.55H9.04"
    'M6.37 13.55A1.95 1.95 0 0 1 4.42 11.6"/>',
    "UPDATE": '<circle cx="8" cy="8" r="7.5" stroke-width="1.12"/><g stroke-width="1.1">'
    '<path d="M4.37 6.31A4 4 0 0 1 11.7 6.47"/><path d="M12.25 4.28V6.93H9.6"/>'
    '<path d="M11.63 9.69A4 4 0 0 1 4.3 9.53"/><path d="M3.75 11.72V9.07H6.4"/></g>',
}
# The signs at the start of the bars that say that something worked or
# failed, in the look of Windows: a circle in the color of the kind, with a
# mark in it, in a square of 16. Its lines, and how wide they are.
SIGNS = {
    "ERROR": (ERROR_TEXT, "M5.08 5.08L10.92 10.92M10.92 5.08L5.08 10.92", 1.33),
    "SUCCESS": (SUCCESS_FILL, "M4.82 8.02L6.93 10.13L11.22 5.85", 1.34),
}
# A size of the fonts at which the outlines of their glyphs are exact.
_OUTLINE_SIZE = 2048


@cache
def _lines() -> dict[str, list[str]]:
    """The lines of each icon, by its name. They were drawn once and are
    kept in a file, so they never change."""
    data = files("godraw").joinpath("icons.json").read_text(encoding="ascii")
    return json.loads(data)


def _draw_svg(data: bytes, painter: QPainter, rect: QRect | QRectF) -> None:
    QSvgRenderer(QByteArray(data)).render(painter, QRectF(rect))


def _draw(
    name: str, color: QColor | str, painter: QPainter, rect: QRect | QRectF
) -> None:
    """Draw the lines of an icon in a color into a rectangle."""
    # How many pixels of the screen a unit of the box is there,
    # however the painter is turned.
    scale = abs(painter.worldTransform().determinant()) ** 0.5
    pixels = rect.width() / SIDE * scale * painter.device().devicePixelRatioF()
    if pixels <= 0:
        return
    width = max(LINE_WIDTH, LEAST_PIXELS / pixels)
    color = QColor(color)
    paths = "".join(f'<path d="{line}"/>' for line in _lines()[name])
    picture = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{LEFT} {TOP} {SIDE} {SIDE}" fill="none" '
        f'stroke="{color.name()}" stroke-opacity="{color.alphaF():.3f}" '
        f'stroke-width="{width:.3f}" stroke-linecap="round" '
        f'stroke-linejoin="round">{paths}</svg>'
    )
    _draw_svg(picture.encode(), painter, rect)


@cache
def _outline(name: str) -> QPainterPath:
    """The outline of the glyph of an icon, from the first of its fonts
    that Windows has."""
    families = [MDL2_ASSETS] if name in OLDER else [FLUENT_ICONS, MDL2_ASSETS]
    for family in families:
        font = QFont(family)
        font.setPixelSize(_OUTLINE_SIZE)
        raw = QRawFont.fromFont(font)
        # Qt gives another font for one that is not there.
        if raw.familyName() == family and raw.supportsCharacter(GLYPHS[name]):
            return raw.pathForGlyph(raw.glyphIndexesForString(chr(GLYPHS[name]))[0])
    return QPainterPath()


def _draw_glyph(
    name: str, color: QColor | str, painter: QPainter, rect: QRect | QRectF
) -> None:
    """Draw the glyph of an icon in a color into a rectangle."""
    outline = _outline(name)
    if outline.isEmpty() or rect.width() <= 0 or rect.height() <= 0:
        return
    rect, glyph = QRectF(rect), outline.boundingRect()
    if name in PLACES:
        left, top, right, bottom = PLACES[name]
        unit = rect.width() / 16
        place = QRectF(left * unit, top * unit, (right - left) * unit, (bottom - top) * unit)
    else:
        unit = min(rect.width() / glyph.width(), rect.height() / glyph.height())
        size = glyph.size() * unit
        place = QRectF(0, 0, size.width(), size.height())
        place.moveCenter(rect.center() - rect.topLeft())
    place.translate(rect.topLeft())
    turn = QTransform()
    turn.translate(place.x(), place.y())
    turn.scale(place.width() / glyph.width(), place.height() / glyph.height())
    turn.translate(-glyph.x(), -glyph.y())
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPath(turn.map(outline))
    painter.restore()


def _draw_drawn(
    name: str, color: QColor | str, painter: QPainter, rect: QRect | QRectF
) -> None:
    """Draw one of the icons without a glyph in a color into a rectangle."""
    color = QColor(color)
    name_of_color = color.name()
    # A color that lets through what is below it does so for all of the
    # icon as one, also where its lines meet.
    picture = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" '
        f'stroke="{name_of_color}" stroke-linecap="round" '
        f'stroke-linejoin="round"><g opacity="{color.alphaF():.3f}">'
        f'{DRAWN[name].replace("FILL", name_of_color)}</g></svg>'
    )
    _draw_svg(picture.encode(), painter, rect)


def _draw_windows(
    name: str, color: QColor | str, painter: QPainter, rect: QRect | QRectF
) -> None:
    """Draw an icon in the look of Windows in a color into a rectangle."""
    draw = _draw_drawn if name in DRAWN else _draw_glyph
    draw(name, color, painter, rect)


def draw_windows_icon(
    name: str, color: QColor | str, painter: QPainter, rect: QRect | QRectF
) -> None:
    """Draw an icon of the look of Windows, also one that only it has. Those
    are drawn like WinUI draws an icon of its font in a box: the font is as
    large as the box, and its glyph in the middle of it."""
    if name not in WINDOWS_GLYPHS:
        _draw_windows(name, color, painter, rect)
        return
    font = QFont()
    font.setFamilies([FLUENT_ICONS, MDL2_ASSETS])
    font.setPixelSize(round(QRectF(rect).height()))
    painter.save()
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(QRectF(rect), Qt.AlignmentFlag.AlignCenter, chr(WINDOWS_GLYPHS[name]))
    painter.restore()


def ink() -> QColor:
    """Return the color of an icon in the theme of now, like text."""
    dark = is_dark()
    if own():
        return QColor(OWN_INK[dark])
    # In the look of Windows, black or white.
    return QColor("white" if dark else "black")


class LookIcon:
    """An icon by its name, that follows the look: in the look of Windows,
    the glyph of the icon font of Windows, or lines like it where the font
    has none, in black or white like text. In the own look of GoDraw, lines
    in the color of text."""

    def __init__(self, name: str):
        # Every icon has lines for the own look.
        if name not in _lines():
            raise KeyError(name)
        self.name = name

    def render(
        self, painter: QPainter, rect: QRect | QRectF, fill: QColor | str | None = None
    ) -> None:
        """Draw it into a rectangle, in a color, or in that of text."""
        draw = _draw if own() else _draw_windows
        draw(self.name, fill or ink(), painter, rect)


class Sign:
    """The sign of a kind of bar, in the colors of the theme of now."""

    def __init__(self, kind: str):
        self.kind = kind

    def render(self, painter: QPainter, rect: QRect | QRectF) -> None:
        circle, line, width = SIGNS[self.kind]
        dark = is_dark()
        # Black or white, like text on such a color.
        mark = "#000000" if dark else "#ffffff"
        picture = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
            f'<circle cx="8" cy="8" r="8" fill="{circle[dark].name()}"/>'
            f'<path d="{line}" fill="none" stroke="{mark}" stroke-width="{width}" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>'
        )
        _draw_svg(picture.encode(), painter, rect)


class IconView(QWidget):
    """Shows an icon as large as it is: anything that can draw itself into
    a rectangle."""

    def __init__(self, icon: LookIcon | Sign, parent: QWidget | None = None):
        super().__init__(parent)
        self.icon = icon

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        # The icon makes its own edges smooth.
        self.icon.render(painter, QRectF(self.rect()))


class RoundedPicture(QWidget):
    """Shows a picture as large as it is, with round corners."""

    def __init__(self, path: str, radius: float, parent: QWidget | None = None):
        super().__init__(parent)
        self.image, self.radius = QImage(path), radius

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        corners = QPainterPath()
        corners.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        painter.setClipPath(corners)
        # Made as large as the points of the screen that it covers, so
        # that it is sharp there.
        ratio = painter.device().devicePixelRatioF()
        image = self.image.scaled(
            self.size() * ratio,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawImage(self.rect(), image)
