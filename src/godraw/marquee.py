"""One line of text, which moves to the left if it is longer than its room."""

import math
import time
from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QFontMetricsF, QHideEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import QLabel, QWidget

# How long the start of the text stays where it is before it moves.
PAUSE_MS = 1500
# In heights of the font: how far it moves in a second, and the room between
# its end and its start, which follows it.
SPEED = 2.5
GAP = 2
FRAME_MS = 33


class Marquee(QWidget):
    """Shows a text from its start, like a label that is left-aligned.

    A text that is too long moves until its start is back, waits, and moves
    again. Without animations, or while it is hidden, it does not move, and
    ends with an ellipsis.
    """

    def __init__(
        self,
        make: Callable[[], QLabel],
        animated: Callable[[], bool],
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__()
        self._text = ""
        # The text, and its start that follows its end.
        self.label, self.again = make(), make()
        for label in (self.label, self.again):
            label.setParent(self)
            # A text of the user is shown as it is.
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.again.hide()
        # Qt drops the rest of a press on a widget that is then hidden, like
        # these are when the text changes. So what is behind gets the mouse.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        super().setFont(self.label.font())
        self._animated, self._clock = animated, clock
        self._started = 0.0
        # The usual timers of Windows only fire about every 16 ms, which
        # would move the text unevenly.
        self._timer = QTimer(self, interval=FRAME_MS, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._place)

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self._restart()

    def setFont(self, font: QFont) -> None:
        super().setFont(font)
        for label in (self.label, self.again):
            label.setFont(font)
        self.updateGeometry()
        self._restart()

    def text_width(self) -> int:
        metrics = QFontMetricsF(self.font(), self)
        return math.ceil(metrics.horizontalAdvance(self._text))

    def moves(self) -> bool:
        return self._timer.isActive()

    def offset(self) -> float:
        """Return how far the text has moved to the left."""
        if not self.moves():
            return 0.0
        passed = (self._clock() - self._started) * 1000
        return max(0.0, passed % self._round_ms() - PAUSE_MS) * self._speed()

    def finished(self) -> bool:
        """Return whether all of the text was seen since it is shown."""
        passed = (self._clock() - self._started) * 1000
        return not self.moves() or passed >= self._round_ms()

    def _speed(self) -> float:
        # In a millisecond.
        return SPEED * self.font().pixelSize() / 1000

    def _round_ms(self) -> float:
        """Return how long it takes until the start of the text is back."""
        length = self.text_width() + GAP * self.font().pixelSize()
        return PAUSE_MS + length / self._speed()

    def sizeHint(self) -> QSize:
        return QSize(self.text_width(), self.label.sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.label.minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._restart()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._restart()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._restart()

    def _restart(self) -> None:
        """Show the text from its start again."""
        long = self.text_width() > self.width()
        moves = long and self.isVisible() and self._animated()
        shown = self._text
        if long and not moves:
            metrics = self.label.fontMetrics()
            shown = metrics.elidedText(shown, Qt.TextElideMode.ElideRight, self.width())
        self.label.setText(shown)
        self.again.setText(self._text)
        self.again.setVisible(moves)
        self._started = self._clock()
        if moves:
            self._timer.start()
        else:
            self._timer.stop()
        self._place()

    def _place(self) -> None:
        left = -round(self.offset())
        width = self.text_width() if self.moves() else self.width()
        self.label.setGeometry(left, 0, width, self.height())
        step = width + GAP * self.font().pixelSize()
        self.again.setGeometry(left + step, 0, width, self.height())
