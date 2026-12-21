"""Areas that scroll up and down, with a scroll bar over their right side.

The scroll bar is a thin line while the pointer is not over it. A moment
after the pointer comes, it grows into a track with an arrow at each end;
a moment after it leaves, it is a line again. The wheel scrolls smoothly.
"""

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPaintEvent,
    QPalette,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import QFrame, QScrollArea, QWidget

from godraw.theme import is_dark, own

# ControlStrongFillColorDefault of WinUI, as (light, dark): the handle and
# the arrows. The track of WinUI is AcrylicInAppFillColorDefault, whose
# color without the acrylic is FallbackColor; the own look has the one that
# it always had, measured in its pictures.
STRONG_FILL = QColor("#72000000"), QColor("#8BFFFFFF")
TRACK = QColor("#F9F9F9"), QColor("#2C2C2C")
OWN_TRACK = QColor(252, 252, 252, 217), QColor("#2B2B2B")
# As it has always been, measured in its pictures: the bar is 12 wide, 1
# from the right, top and bottom of the area. Its handle is 3 wide, 3 from
# the right of the bar, and 6 wide while it is a track. Its arrows leave 14
# at each end, where the handle does not go, which is at least 30 long.
BAR_WIDTH = 12
BAR_MARGIN = 1
THIN, WIDE = 3, 6
HANDLE_RIGHT = 3
ARROW_ROOM = 14
MIN_HANDLE = 30
TRACK_RADIUS = 6
# The arrows, triangles with round corners, as measured in its pictures:
# how far from its end of the bar the tip and the middle of the base of the
# one at the top are, and of the one at the bottom, which is upside down;
# how far the corners of the base are from the middle; and how round.
ARROW_ENDS = (6.04, 9.78), (5.98, 9.69)
ARROW_HALF = 3.25
ARROW_ROUND = 0.75
# How long the pointer is over it before it grows, or away from it before
# it shrinks, and how long that takes.
GROW_DELAY_MS = 200
GROW_MS = 150
# How far an arrow scrolls, and how long that takes, smoothly.
ARROW_STEP = 50
SCROLL_MS = 500
# How far one step of the wheel scrolls, and how long that takes.
WHEEL_STEP = 96
WHEEL_MS = 430


def arrow(tip: float, base: float) -> QPainterPath:
    """Return an arrow in the middle of the bar, with its tip and its base
    this far from the top of the bar."""
    middle = BAR_WIDTH / 2
    path = QPainterPath()
    path.addPolygon(
        QPolygonF([QPointF(middle, tip), QPointF(middle - ARROW_HALF, base), QPointF(middle + ARROW_HALF, base)])
    )
    path.closeSubpath()
    round_ = QPainterPathStroker()
    round_.setWidth(2 * ARROW_ROUND)
    round_.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return path.united(round_.createStroke(path)).simplified()


class ScrollBar(QWidget):
    """The scroll bar of an area that scrolls up and down. It shows the
    scroll bar of Qt of the area, which is hidden, and changes it."""

    def __init__(self, area: "ScrollArea"):
        super().__init__(area)
        self._bar = area.verticalScrollBar()
        # How far it is a track, from 0 to 1. It grows into one a moment
        # after the pointer comes, and back a moment after it leaves.
        self._grown = 0.0
        self.growing = QPropertyAnimation(self, b"grown", self)
        self.growing.setDuration(GROW_MS)
        self.delay = QTimer(self, singleShot=True, interval=GROW_DELAY_MS)
        self.delay.timeout.connect(self._change_size)
        # Where the pointer pressed the handle, and where it was scrolled to
        # then, while it drags the handle.
        self._held: tuple[float, int] | None = None
        self.scrolling = QVariantAnimation(self)
        self.scrolling.valueChanged.connect(lambda value: self._bar.setValue(round(value)))
        # Scrolling the area draws it again, as it is over the area.
        self._bar.rangeChanged.connect(self._fit)
        area.installEventFilter(self)
        self._fit()

    def _get_grown(self) -> float:
        return self._grown

    def _set_grown(self, grown: float) -> None:
        self._grown = grown
        self.update()

    grown = Property(float, _get_grown, _set_grown)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._fit()
        return False

    def _fit(self) -> None:
        """Be at the right of the area, and only if there is something to
        scroll."""
        area = self.parentWidget()
        self.setGeometry(
            area.width() - BAR_WIDTH - BAR_MARGIN,
            BAR_MARGIN,
            BAR_WIDTH,
            max(0, area.height() - 2 * BAR_MARGIN),
        )
        self.setVisible(self._bar.maximum() > self._bar.minimum())
        # The handle can be longer or shorter now.
        self.update()

    def handle_rect(self) -> QRectF:
        """Return where the handle is, as wide as it is now."""
        bar = self._bar
        track = self.height() - 2 * ARROW_ROOM
        span = bar.maximum() - bar.minimum()
        length = max(MIN_HANDLE, int(track * bar.pageStep() / (span + bar.pageStep())))
        top = ARROW_ROOM + int((bar.value() - bar.minimum()) / span * (track - length)) if span else ARROW_ROOM
        width = THIN + (WIDE - THIN) * self._grown
        return QRectF(BAR_WIDTH - HANDLE_RIGHT - width, top, width, length)

    def enterEvent(self, event: QEvent) -> None:
        self.delay.start()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.delay.start()
        super().leaveEvent(event)

    def _change_size(self) -> None:
        """Grow into a track while the pointer is over it, and shrink when it
        is not. While the handle is held, the pointer stays over it for Qt,
        until it lets go."""
        self.growing.setStartValue(self._grown)
        self.growing.setEndValue(1.0 if self.underMouse() else 0.0)
        self.growing.start()

    def _scroll_to(
        self,
        value: int,
        ms: int = SCROLL_MS,
        curve: QEasingCurve.Type = QEasingCurve.Type.OutCubic,
    ) -> None:
        """Scroll smoothly to this value, from where it is now."""
        self.scrolling.stop()
        self.scrolling.setDuration(ms)
        self.scrolling.setEasingCurve(curve)
        self.scrolling.setStartValue(float(self._bar.value()))
        self.scrolling.setEndValue(float(max(self._bar.minimum(), min(self._bar.maximum(), value))))
        self.scrolling.start()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Other buttons do nothing, and do not reach what is behind it either.
        if event.button() != Qt.MouseButton.LeftButton:
            return
        y = event.position().y()
        handle = self.handle_rect()
        bar = self._bar
        if y < ARROW_ROOM:
            self._scroll_to(bar.value() - ARROW_STEP)
        elif y >= self.height() - ARROW_ROOM:
            self._scroll_to(bar.value() + ARROW_STEP)
        elif handle.top() <= y <= handle.bottom():
            self.scrolling.stop()
            self._held = y, bar.value()
        else:
            # As it always did, the handle goes until its near end is where
            # the track was pressed. There is track only if the handle does
            # not fill it.
            top = y if y < handle.top() else y - handle.height()
            span = bar.maximum() - bar.minimum()
            self._scroll_to(bar.minimum() + int((top - ARROW_ROOM) / self._room() * span))

    def _room(self) -> float:
        """Return how far the handle can go."""
        return self.height() - 2 * ARROW_ROOM - self.handle_rect().height()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._held is None or (room := self._room()) <= 0:
            return
        pressed, scrolled = self._held
        span = self._bar.maximum() - self._bar.minimum()
        self._bar.setValue(scrolled + int((event.position().y() - pressed) / room * span))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._held = None

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        # Like the scroll bars of Windows, it has no menu of the window.
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Not to the area behind the one that it is the scroll bar of.
        self.parentWidget().wheelEvent(event)

    def scroll_by(self, distance: int) -> None:
        """Scroll smoothly this far, like the wheel, from where it is going
        if it already scrolls."""
        running = self.scrolling.state() == QVariantAnimation.State.Running
        going = self.scrolling.endValue() if running else self._bar.value()
        self._scroll_to(round(going) + distance, WHEEL_MS, QEasingCurve.Type.InOutQuad)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        dark = is_dark()
        strong = STRONG_FILL[dark]
        if self._grown > 0:
            painter.setOpacity(self._grown)
            painter.setBrush((OWN_TRACK if own() else TRACK)[dark])
            painter.drawRoundedRect(QRectF(self.rect()), TRACK_RADIUS, TRACK_RADIUS)
            painter.setBrush(strong)
            (tip, base), (low_tip, low_base) = ARROW_ENDS
            painter.drawPath(arrow(tip, base))
            painter.drawPath(arrow(self.height() - low_tip, self.height() - low_base))
            painter.setOpacity(1)
        handle = self.handle_rect()
        painter.setBrush(strong)
        radius = handle.width() / 2
        painter.drawRoundedRect(handle, radius, radius)


class ScrollArea(QScrollArea):
    """Scrolls up and down, with its own scroll bar over its right side, and
    nothing around it or behind what is in it."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.setWidgetResizable(True)
        self.bar = ScrollBar(self)

    def setWidget(self, widget: QWidget) -> None:
        """Show this, as wide as the area."""
        super().setWidget(widget)
        # Nothing in it draws a background, also not in a picture of a part
        # of it, which Qt has it do: the window shows through.
        widget.setAutoFillBackground(False)
        palette = widget.palette()
        palette.setBrush(QPalette.ColorRole.Window, Qt.GlobalColor.transparent)
        widget.setPalette(palette)
        # Qt asked it for its sizes, and keeps them; also when something is
        # added to a part of it, until the events. It forgets them now, so
        # that what is added to it now counts at once.
        for part in [widget, *widget.findChildren(QWidget)]:
            part.updateGeometry()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Scroll smoothly by whole steps of a wheel. Smaller steps, which a
        touchpad sends, scroll at once, as Qt does. At an end, the area
        behind scrolls instead."""
        y = event.angleDelta().y()
        if not y or y % 120 or abs(event.angleDelta().x()) > abs(y):
            super().wheelEvent(event)
            return
        bar = self.verticalScrollBar()
        if bar.value() == (bar.maximum() if y < 0 else bar.minimum()):
            event.ignore()
            return
        self.bar.scroll_by(-y // 120 * WHEEL_STEP)

