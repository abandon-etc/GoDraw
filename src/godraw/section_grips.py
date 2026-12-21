"""The grips at the top of the sections of the panel, and what shows where a
section that is dragged will go, in the panel and in the list (F14)."""

from PySide6.QtCore import QEvent, QObject, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QApplication, QWidget

from godraw.sections import TITLES
from godraw.strings import STRINGS
from godraw.theme import ink, is_dark, own

# The room that the card of every section leaves at its top, so that the
# grip is not beside anything of the section.
GRIP_ROOM = 18
# It fills that room. Wide and high enough for a pen.
GRIP_SIZE = QSize(48, GRIP_ROOM)
# The short bar in its middle.
GRIP_BAR = QSize(28, 4)
# Clear enough on a card (3 to 1), by darkness. Also when the window is as
# transparent as it can be, over something white or black.
GRIP_COLOR = {False: QColor(0, 0, 0, 0x80), True: QColor(255, 255, 255, 0xA8)}
# In the own look of GoDraw, it is shorter and fainter, and this far below
# the top of the block.
OWN_GRIP_BAR = QSize(18, 2)
OWN_GRIP_TOP = 7
OWN_GRIP_INK = 18
# How far the mark is around a section, and how wide its line is.
MARK_MARGIN, MARK_WIDTH = 3, 2
# What is dragged stays where it is until it is dropped, but fades.
DRAGGED_OPACITY = 0.4


class SectionGrip(QWidget):
    """Says where the mouse is while it holds the grip of a section."""

    # Where the mouse is, from the top of the screen.
    pressed = Signal(int)
    dragged = Signal(int)
    released = Signal()

    def __init__(self, name: str, parent: QWidget):
        super().__init__(parent)
        self.setFixedSize(GRIP_SIZE)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self._name = name
        self.write()

    def write(self) -> None:
        """Say what it is for, in the language that the texts are in now."""
        name = STRINGS[TITLES[self._name]]
        self.setAccessibleName(STRINGS["sections.move"].format(name=name))
        self.setToolTip(STRINGS["sections.drag_hint"])

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        dark = is_dark()
        size = OWN_GRIP_BAR if own() else GRIP_BAR
        painter.setBrush(ink(dark, OWN_GRIP_INK) if own() else GRIP_COLOR[dark])
        bar = QRectF(0, 0, size.width(), size.height())
        bar.moveCenter(QRectF(self.rect()).center())
        if own():
            bar.moveTop(OWN_GRIP_TOP)
        painter.drawRoundedRect(bar, bar.height() / 2, bar.height() / 2)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Accepted, or the press would move or collapse the floating window.
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit(event.globalPosition().toPoint().y())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self.dragged.emit(event.globalPosition().toPoint().y())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.released.emit()


class ReleaseWatch(QObject):
    """Says when a drag in this widget is over although its release never
    came, as when Windows takes the mouse away: the left button is pressed
    again, or the window is no longer the active one."""

    lost = Signal()

    def __init__(self, widget: QWidget):
        super().__init__(widget)
        self._widget = widget

    def start(self) -> None:
        QApplication.instance().installEventFilter(self)

    def stop(self) -> None:
        QApplication.instance().removeEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        again = (
            kind == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        )
        left = (
            kind == QEvent.Type.WindowDeactivate
            and watched is self._widget.window()
        )
        if again or left:
            self.lost.emit()
        # What is pressed still gets the press.
        return False


class DropMark(QWidget):
    """Around the section that will be below the one that is dragged, or a
    line where the last section ends."""

    def __init__(self, parent: QWidget, margin: int = MARK_MARGIN):
        super().__init__(parent)
        self.color = QColor()
        # Of the corners of what it is around.
        self.radius = 4
        self._margin = margin
        # It is over what it marks, which must still get the mouse.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def show_around(self, section: QRect) -> None:
        margin = self._margin
        self._show(section.adjusted(-margin, -margin, margin, margin))

    def show_below(self, section: QRect) -> None:
        top = section.bottom() + 1 + MARK_MARGIN
        self._show(QRect(section.left(), top, section.width(), MARK_WIDTH))

    def _show(self, place: QRect) -> None:
        self.setGeometry(place)
        self.show()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        if self.height() == MARK_WIDTH:
            painter.fillRect(self.rect(), self.color)
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.color, MARK_WIDTH))
        half = MARK_WIDTH / 2
        outline = QRectF(self.rect()).adjusted(half, half, -half, -half)
        # ControlCornerRadius, around a card of Windows.
        radius = self.radius + self._margin
        painter.drawRoundedRect(outline, radius, radius)
