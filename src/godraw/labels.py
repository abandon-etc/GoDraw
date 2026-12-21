"""Labels: text in the kinds of the type ramp of Windows, in the colors of
the look that is used now."""

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QLabel, QWidget

from godraw.theme import USUAL_TEXT, is_dark, look_events, set_font, text_color


class BodyLabel(QLabel):
    """Text of the usual kind. Its color is given for a light and a dark
    background, like in the look of Windows: the own look has its own for
    the usual colors."""

    SIZE, WEIGHT = 14, QFont.Weight.Normal

    def __init__(self, text: str | QWidget = "", parent: QWidget | None = None):
        # Like any label, it can be given only where it is.
        if isinstance(text, QWidget):
            text, parent = "", text
        super().__init__(text, parent)
        set_font(self, self.SIZE, self.WEIGHT)
        self.lightColor, self.darkColor = USUAL_TEXT
        look_events.dark_changed.connect(self._show_color)
        look_events.style_changed.connect(self._show_color)
        self._show_color()

    def setTextColor(self, light: QColor, dark: QColor) -> None:
        """Write in these colors where the background is light and dark."""
        self.lightColor, self.darkColor = QColor(light), QColor(dark)
        self._show_color()

    def _show_color(self) -> None:
        color = text_color((self.lightColor, self.darkColor), is_dark())
        # Its own style sheet, and not its palette: what is around it can
        # have style sheets that give labels another color, but not one that
        # wins over that of a widget itself.
        sheet = f"color:{color.name(QColor.NameFormat.HexArgb)}"
        # Another one makes it look at its font again, and lays out what it
        # is in if that changes: not for nothing.
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)


class StrongBodyLabel(BodyLabel):
    """Text of the usual size that stands out, like a title in a block."""

    WEIGHT = QFont.Weight.DemiBold


class CaptionLabel(BodyLabel):
    """Small text, like a note below something."""

    SIZE = 12


class SubtitleLabel(BodyLabel):
    """Large text that stands out, like the title of a window."""

    SIZE, WEIGHT = 20, QFont.Weight.DemiBold
