"""A card that says what a day of the heat map had (F24)."""

from math import ceil
from typing import NamedTuple

from PySide6.QtCore import (
    QAbstractAnimation,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget

from godraw.breakdown import Part
from godraw.breakdown_view import part_name
from godraw.heatmap import Day
from godraw.menus import FILL, LINE, RADIUS, SHADOW_ALPHA
from godraw.record_text import day_text
from godraw.strings import STRINGS
from godraw.theme import (
    OWN_BLOCK,
    OWN_MENU_RADIUS,
    hint_color,
    ink,
    is_dark,
    make_font,
    own,
    text_colors,
)
from godraw.views import format_minutes

# At most this many categories are named, those with the most time.
SHOWN = 3
# Room inside, across and down, and how wide it can be.
PADDING = 11, 9
MIN_WIDTH, MAX_WIDTH = 168, 240
# Between the total and the first row, and between rows. A row has its
# text, and below it a bar of the share of the day, this high.
ROWS_GAP, ROW_GAP, BAR_GAP, BAR = 4, 4, 2, 3
# Between the category and step of a row and its time.
TIME_GAP = 10
# Room around the card for its shadow, which is a little below it, and how
# far it is from the square of its day.
ROOM, DOWN = 8, 3
DISTANCE = 12
# Milliseconds to appear or go, and to slide to another day. It rises this
# much as it appears.
APPEAR_MS, SLIDE_MS = 150, 120
RISE = 4


class Row(NamedTuple):
    """A category of the day, its step with the most time, that time in
    words, and its share of the day."""

    name: str
    step: str
    time: str
    share: float


def rows_of(parts: list[Part]) -> tuple[list[Row], str]:
    """Return the rows of the categories with the most time, and what says
    how many others there are, if there are."""
    total = sum(part.time for part in parts) or 1
    rows = []
    for part in parts[:SHOWN]:
        # Time without a category or a step has no step either.
        step = ""
        if part.category is not None:
            step = part.steps[0][0] or STRINGS["statistics.no_step"]
        rows.append(Row(part_name(part), step, format_minutes(part.time), part.time / total))
    rest = len(parts) - SHOWN
    return rows, STRINGS["heat.others"].format(count=rest) if rest > 0 else ""


def _write(painter: QPainter, rect: QRectF, text: str) -> None:
    """Write one line, shortened with "…" if it is too long. On a second
    line, the end would be cut off."""
    shown = QFontMetricsF(painter.font()).elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
    painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter, shown)


class DayCard(QWidget):
    """Says the day of a square, its time, and its categories with the most
    time, each with its step with the most, above the square or below it.

    Like a tool tip, it is never active, the mouse goes through it, and it
    is above all windows. It fades in, slides to the square of another day,
    and fades out, unless animations are turned off in Windows.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.day: Day | None = None
        self.title = self.total = self.rest = ""
        self.rows: list[Row] = []
        self.color = QColor()
        self.leaving = False
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.finished.connect(self._faded)
        self._slide = QPropertyAnimation(self, b"pos", self)

    def show_day(
        self,
        day: Day,
        parts: list[Part] | None,
        square: QRectF,
        color: QColor,
        animated: bool,
    ) -> None:
        """Say what the day had, next to its square, which is where it is on
        the screen. Without parts, only the day and its time are said."""
        self.day = day
        self.color = QColor(color)
        self.title = day_text(day.date.isoformat())
        self.total = format_minutes(day.time) if day.time else STRINGS["records.empty"]
        self.rows, self.rest = rows_of(parts) if parts and day.time else ([], "")
        self.resize(self.size_hint())
        target = self.place_for(square)
        self.leaving = False
        self._fade.stop()
        self._slide.stop()
        if not animated:
            self.setWindowOpacity(1)
            self.move(target)
        elif self.isVisible():
            # Also while it fades out: it comes back from where it is.
            self._animate(self._slide, self.pos(), target, SLIDE_MS)
            if self.windowOpacity() < 1:
                self._animate(self._fade, self.windowOpacity(), 1.0, APPEAR_MS)
        else:
            self._animate(self._slide, target + QPoint(0, RISE), target, APPEAR_MS)
            self._animate(self._fade, 0.0, 1.0, APPEAR_MS)
        self.show()
        self.update()

    def vanish(self, animated: bool) -> None:
        """Go, at once or fading out."""
        self._slide.stop()
        if not animated or not self.isVisible():
            self._fade.stop()
            self.leaving = False
            self.hide()
            return
        if not self.leaving:
            self.leaving = True
            self._animate(self._fade, self.windowOpacity(), 0.0, APPEAR_MS)

    def _faded(self) -> None:
        if self.leaving:
            self.leaving = False
            self.hide()

    def _animate(
        self, animation: QPropertyAnimation, start: object, end: object, ms: int
    ) -> None:
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setDuration(ms)
        animation.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _fonts(self) -> tuple[QFont, QFont]:
        return make_font(12), make_font(15, QFont.Weight.DemiBold)

    def face(self) -> QRectF:
        """Return where the card itself is, inside of the room for its
        shadow."""
        return QRectF(self.rect()).adjusted(ROOM, ROOM - DOWN, -ROOM, -ROOM - DOWN)

    def size_hint(self) -> QSize:
        small, large = self._fonts()
        small_metrics, large_metrics = QFontMetricsF(small), QFontMetricsF(large)
        widths = [
            small_metrics.horizontalAdvance(self.title),
            large_metrics.horizontalAdvance(self.total),
            small_metrics.horizontalAdvance(self.rest),
        ]
        for row in self.rows:
            # As it is written.
            width = small_metrics.horizontalAdvance(row.name) + TIME_GAP
            width += small_metrics.horizontalAdvance(row.time)
            if row.step:
                width += small_metrics.horizontalAdvance(f" · {row.step}")
            widths.append(width)
        # Not less than the text, which would not fit.
        inside = min(MAX_WIDTH, max(MIN_WIDTH, ceil(max(widths)) + 2 * PADDING[0]))
        height = 2 * PADDING[1] + small_metrics.height() + large_metrics.height()
        if self.rows:
            height += ROWS_GAP + len(self.rows) * (small_metrics.height() + BAR_GAP + BAR)
            height += (len(self.rows) - 1) * ROW_GAP
        if self.rest:
            height += ROW_GAP + small_metrics.height()
        return QSize(inside + 2 * ROOM, round(height) + 2 * ROOM)

    def place_for(self, square: QRectF) -> QPoint:
        """Return where it is above the square, in the middle, or below it
        if there is no room above it on its screen."""
        center = square.center().toPoint()
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        face = self.face()
        x = round(square.center().x() - self.width() / 2)
        x = max(area.left() - ROOM, min(x, area.right() + 1 + ROOM - self.width()))
        y = round(square.top() - DISTANCE - face.bottom())
        if y + face.top() < area.top():
            y = round(square.bottom() + DISTANCE - face.top())
        return QPoint(x, y)

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        face = self.face()
        radius = OWN_MENU_RADIUS if own() else RADIUS
        # A soft shadow, a little below it.
        shade = QColor(0, 0, 0)
        shade.setAlphaF(SHADOW_ALPHA[dark] / 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shade)
        for grown in (1, 3, 5, 7):
            layer = face.translated(0, DOWN).adjusted(-grown, -grown, grown, grown)
            painter.drawRoundedRect(layer, radius + grown, radius + grown)
        painter.setPen(QPen(ink(dark, 12) if own() else LINE[dark], 1))
        painter.setBrush(OWN_BLOCK[dark] if own() else FILL[dark])
        edge = face.adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(edge, radius - 0.5, radius - 0.5)
        small, large = self._fonts()
        small_height = QFontMetricsF(small).height()
        left = face.left() + PADDING[0]
        width = face.width() - 2 * PADDING[0]
        top = face.top() + PADDING[1]
        hint, text = hint_color(dark), text_colors()[dark]
        painter.setFont(small)
        painter.setPen(hint)
        _write(painter, QRectF(left, top, width, small_height), self.title)
        top += small_height
        painter.setFont(large)
        painter.setPen(text)
        large_height = QFontMetricsF(large).height()
        _write(painter, QRectF(left, top, width, large_height), self.total)
        top += large_height + ROWS_GAP
        painter.setFont(small)
        metrics = QFontMetricsF(small)
        for row in self.rows:
            line = QRectF(left, top, width, small_height)
            painter.setPen(text)
            right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(line, right, row.time)
            room = width - metrics.horizontalAdvance(row.time) - TIME_GAP
            name = metrics.elidedText(row.name, Qt.TextElideMode.ElideRight, room)
            painter.drawText(line, Qt.AlignmentFlag.AlignVCenter, name)
            if row.step:
                after = left + metrics.horizontalAdvance(name)
                rest = room - metrics.horizontalAdvance(name)
                step = metrics.elidedText(f" · {row.step}", Qt.TextElideMode.ElideRight, rest)
                painter.setPen(hint)
                painter.drawText(QRectF(after, top, rest, small_height), Qt.AlignmentFlag.AlignVCenter, step)
            top += small_height + BAR_GAP
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink(dark, 10) if own() else LINE[dark])
            track = QRectF(left, top, width, BAR)
            painter.drawRoundedRect(track, BAR / 2, BAR / 2)
            painter.setBrush(self.color)
            painter.drawRoundedRect(QRectF(left, top, width * row.share, BAR), BAR / 2, BAR / 2)
            top += BAR + ROW_GAP
        if self.rest:
            painter.setPen(hint)
            _write(painter, QRectF(left, top, width, small_height), self.rest)
