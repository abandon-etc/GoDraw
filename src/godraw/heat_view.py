"""Shows the drawing time of each day of the last year as squares (F5)."""

import sqlite3
from collections.abc import Callable
from datetime import date
from math import ceil, floor, hypot, sqrt

from PySide6.QtCore import (
    QDate,
    QElapsedTimer,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFontMetricsF,
    QHideEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from godraw.breakdown import Part
from godraw.controls import BlockCard
from godraw.day_card import DayCard
from godraw.heatmap import LEVELS, Day
from godraw.labels import CaptionLabel, StrongBodyLabel
from godraw.record_text import day_text, locale
from godraw.strings import STRINGS
from godraw.theme import HINT_TEXT, PROGRESS, hint_color, is_dark, make_font
from godraw.views import format_minutes

# A square, what is between two of them, and how round their corners are.
SQUARE, GAP, RADIUS = 11, 3, 2
PITCH = SQUARE + GAP
# The line of the months, and what is at least between the weekdays and the
# squares. With it, the whole year fits into the window of the default size
# next to the widest navigation, that of Japanese.
MONTHS_HEIGHT, LABEL_GAP = 18, 5
# A day without time, by darkness.
EMPTY = {False: QColor(0, 0, 0, 20), True: QColor(255, 255, 255, 24)}
# How much of the color each level has, from no time on.
ALPHAS = 0, 70, 125, 190, 255
# The square under the mouse grows this much. Those up to this many squares
# away grow by this share of that, less the further they are. The user tried
# these out.
HOVER_SCALE, REACH, NEAR = 1.6, 4, 0.55
# How strongly the squares spring to their sizes, and how much that is held
# back: a little less than would stop them from going too far.
STIFFNESS = 380
DAMPING = 2 * sqrt(STIFFNESS) * 0.62
# Milliseconds between frames while they move.
FRAME = 16
# When the page is opened, the squares appear one week after another, this
# week first: all of them in this many milliseconds, each in this share of
# that, growing from this share of their size. The user tried these out.
WAVE_MS, WAVE_EACH, WAVE_START = 900, 0.45, 0.35
# How long the mouse stays on a square before its card shows, and how long
# the card waits before it goes once the mouse has left the squares.
CARD_DELAY, CARD_GRACE = 250, 120
# Under a square that grew, by darkness, at its largest. And the line around
# the square with time under the mouse, as a share of the color.
SHADOW = {False: 0.28, True: 0.55}
OUTLINE = {False: 0.75, True: 0.9}
# How far the shadow of a square goes out of it, at most.
SHADOW_ROOM = 5


def _paint_square(
    painter: QPainter,
    rect: QRectF,
    color: QColor,
    level: int,
    radius: float = RADIUS,
    replace: bool = False,
) -> None:
    """Paint a square of a level, also over what is there, or instead of it."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(EMPTY[is_dark()])
    if replace:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    painter.drawRoundedRect(rect, radius, radius)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    shade = QColor(color)
    shade.setAlpha(ALPHAS[level])
    painter.setBrush(shade)
    painter.drawRoundedRect(rect, radius, radius)


def _paint_shadow(painter: QPainter, rect: QRectF, lift: float) -> None:
    """Paint a soft shadow below a square that is lifted this much, from 0
    to 1."""
    painter.setPen(Qt.PenStyle.NoPen)
    # Darker in the middle, where the layers are on each other.
    color = QColor(0, 0, 0)
    color.setAlphaF(SHADOW[is_dark()] * lift / 3)
    painter.setBrush(color)
    below = rect.translated(0, 2 * lift)
    for grown in (1, 2, 3):
        layer = below.adjusted(-grown, -grown, grown, grown)
        painter.drawRoundedRect(layer, RADIUS + grown, RADIUS + grown)


def bulge(distance: float) -> float:
    """Return how large a square is whose middle is this far from the mouse,
    if the mouse is not on it, as a share of its size."""
    share = max(0.0, 1 - distance / ((REACH + 0.5) * PITCH))
    return 1 + (HOVER_SCALE - 1) * NEAR * share * share


def layer_place(offset: QPointF, area: QRect, ratio: float) -> tuple[QPointF, QSize]:
    """Return where a layer for an area of a widget is in the widget, and its
    size in pixels of the screen, for a widget this far into its window.

    It covers the area, and starts on a whole pixel of the screen, which the
    area does not at some scales, like 150%. Otherwise, what is painted on it
    would be put a part of a pixel away from where it was painted for.
    """
    # Products like 33 * 1.5 can come out a little below what they are.
    start = (offset + QPointF(area.topLeft())) * ratio
    end = (offset + QPointF(area.bottomRight() + QPoint(1, 1))) * ratio
    first = QPointF(floor(start.x() + 1e-6), floor(start.y() + 1e-6))
    width = ceil(end.x() - 1e-6) - round(first.x())
    height = ceil(end.y() - 1e-6) - round(first.y())
    return first / ratio - offset, QSize(width, height)


def _animated() -> bool:
    # Like this, tests can turn it off for the whole app.
    from godraw import floating_window

    return floating_window.wants_animations()


def month_text(year: int, month: int) -> str:
    """Name a month above the squares, in the language of the texts."""
    return locale().toString(QDate(year, month, 1), STRINGS["heat.month"])


class Squares(QWidget):
    """A column of squares for each week, from Monday down to Sunday, with
    the months above them and some weekdays on their left.

    This week is at the right edge. Only the latest weeks that fit are
    shown.

    The square under the mouse grows, and those near it a little, so that
    the days feel like something to hold. They spring to their sizes, unless
    animations are turned off in Windows. Those at the edges grow inward.
    When the mouse stays on a square of the active window, a card says its
    day, its time, and with details, what it had.
    """

    def __init__(self, details: Callable[[date], list[Part]] | None = None):
        super().__init__()
        self._details = details
        # What details gave, until the weeks are shown again. None if it
        # could not read them.
        self._parts: dict[date, list[Part] | None] = {}
        self.day_card = DayCard(self)
        self._card_day: Day | None = None
        self.card_timer = QTimer(self)
        self.card_timer.setSingleShot(True)
        self.card_timer.setInterval(CARD_DELAY)
        self.card_timer.timeout.connect(self._show_card)
        self.grace_timer = QTimer(self)
        self.grace_timer.setSingleShot(True)
        self.grace_timer.setInterval(CARD_GRACE)
        self.grace_timer.timeout.connect(lambda: self.day_card.vanish(_animated()))
        self.weeks: list[list[Day]] = []
        self.color = QColor()
        self._font = make_font(11)
        metrics = QFontMetricsF(self._font)
        widest = max(metrics.horizontalAdvance(day) for day in STRINGS["heat.weekdays"])
        # Where the squares can start.
        self.left = ceil(widest) + LABEL_GAP
        self.setFixedHeight(MONTHS_HEIGHT + 7 * PITCH - GAP)
        self.setMouseTracking(True)
        self._pointer: QPointF | None = None
        # The size of each square that is not as large as usual, as a share
        # of that, and how fast it changes.
        self._sizes: dict[date, tuple[float, float]] = {}
        # Seconds since the squares began to appear, until all have.
        self._wave: float | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(FRAME)
        self.timer.timeout.connect(self._frame)
        self._clock = QElapsedTimer()

    def shown(self) -> list[list[Day]]:
        """Return the weeks that fit, which are the latest."""
        count = (self.width() - self.left + GAP) // PITCH
        return self.weeks[-count:] if count > 0 else []

    def _x(self, column: int) -> int:
        return self.width() - (len(self.shown()) - column) * PITCH + GAP

    def _squares(self) -> list[tuple[Day, QRect]]:
        return [
            (day, QRect(self._x(column), MONTHS_HEIGHT + row * PITCH, SQUARE, SQUARE))
            for column, week in enumerate(self.shown())
            # A week starts on Monday, also the one that ends today.
            for row, day in enumerate(week)
        ]

    def square(self, day: Day) -> QRect | None:
        """Return where the square of a day is, or None if it is not shown."""
        return dict(self._squares()).get(day)

    def under(self, point: QPointF) -> Day | None:
        """Return the day whose square, with half of the gap around it, has
        this point. So the mouse is always on one between the squares."""
        half = GAP / 2
        for day, rect in self._squares():
            if QRectF(rect).adjusted(-half, -half, half, half).contains(point):
                return day
        return None

    def scale(self, day: Day) -> float:
        """Return how large the square of the day is now, as a share of its
        usual size."""
        return self.scale_of(day.date)

    def scale_of(self, when: date) -> float:
        return self._sizes.get(when, (1.0, 0.0))[0]

    def drawn(self, day: Day) -> QRectF:
        """Return where the square of a shown day is painted now: around its
        middle, but inside of the widget."""
        return self._placed(self.square(day), self.scale(day))

    def _placed(self, rect: QRect, scale: float) -> QRectF:
        size = SQUARE * scale
        drawn = QRectF(0, 0, size, size)
        drawn.moveCenter(QRectF(rect).center())
        drawn.moveRight(min(drawn.right(), self.width()))
        drawn.moveBottom(min(drawn.bottom(), self.height()))
        return drawn

    def _targets(self) -> dict[date, float]:
        """Return how large each square should be, if not as usual."""
        if self._pointer is None:
            return {}
        under = self.under(self._pointer)
        targets = {}
        for day, rect in self._squares():
            if day == under:
                size = HOVER_SCALE
            else:
                away = self._pointer - QRectF(rect).center()
                size = bulge(hypot(away.x(), away.y()))
            if size != 1:
                targets[day.date] = size
        return targets

    def moving(self, targets: dict[date, float] | None = None) -> bool:
        """Return whether a square is not yet as large as it should be."""
        if self._wave is not None:
            return True
        if targets is None:
            targets = self._targets()
        return any(
            self._sizes.get(when, (1.0, 0.0)) != (targets.get(when, 1.0), 0.0)
            for when in set(self._sizes) | set(targets)
        )

    def aim(self) -> None:
        """Let the squares change to the sizes they should have now, after
        the mouse, the weeks or the size of the widget changed."""
        before = dict(self._sizes)
        targets = self._targets()
        if not _animated() or not self.isVisible():
            self._sizes = {when: (size, 0.0) for when, size in targets.items()}
            self._wave = None
            self.timer.stop()
        elif self.moving(targets) and not self.timer.isActive():
            self._clock.start()
            self.timer.start()
        self._paint_again(before)

    def find_mouse(self) -> None:
        """Find the mouse again after the squares moved under it, like when
        the page scrolled, which does not say that the mouse moved."""
        if self._pointer is None:
            return
        point = self.mapFromGlobal(QCursor.pos()).toPointF()
        inside = QRectF(self.rect()).contains(point)
        self._pointer = point if inside else None
        self.aim()
        # The card goes with its square, or to the one under the mouse now.
        shown = self.day_card.isVisible() and not self.day_card.leaving
        if shown:
            self._card_day = None
        self._follow(show_at_once=shown)

    def _paint_again(self, before: dict[date, tuple[float, float]]) -> None:
        """Paint again where squares had other sizes, or have now: only
        around those near the mouse, which saves a lot of time."""
        rects = {day.date: rect for day, rect in self._squares()}
        area = QRectF()
        for when in set(before) | set(self._sizes):
            if when in rects:
                old, new = before.get(when, (1.0, 0.0))[0], self.scale_of(when)
                for scale in (old, new):
                    grown = self._placed(rects[when], max(scale, 1.0))
                    room = SHADOW_ROOM
                    area = area.united(grown.adjusted(-room, -room, room, room))
        if not area.isEmpty():
            self.update(area.toAlignedRect())

    def _frame(self) -> None:
        # Frames can come late, which would make them jump too far.
        seconds = min(self._clock.restart() / 1000, 0.05)
        self.advance(seconds)

    def appear(self) -> None:
        """Let the squares appear one week after another, this week first,
        unless animations are turned off in Windows, or they are not seen:
        Qt shows the page again as its window is minimized."""
        if not _animated() or not self.isVisible() or self.window().isMinimized():
            return
        self._wave = 0.0
        if not self.timer.isActive():
            self._clock.start()
            self.timer.start()
        self.update()

    def appeared(self, column: int) -> float:
        """Return how far the squares of a shown week have appeared, from 0
        to 1, as time goes on."""
        if self._wave is None:
            return 1.0
        count = len(self.shown())
        # This week first.
        order = (count - 1 - column) / count if count else 0
        each = WAVE_EACH * WAVE_MS / 1000
        start = order * (WAVE_MS / 1000 - each)
        return min(1.0, max(0.0, (self._wave - start) / each))

    def advance(self, seconds: float) -> None:
        """Move the sizes this much further, like springs."""
        waving = self._wave is not None
        if waving:
            self._wave += seconds
            if self._wave >= WAVE_MS / 1000:
                self._wave = None
        before = dict(self._sizes)
        targets = self._targets()
        sizes = {}
        for when in set(self._sizes) | set(targets):
            size, speed = self._sizes.get(when, (1.0, 0.0))
            target = targets.get(when, 1.0)
            speed += (STIFFNESS * (target - size) - DAMPING * speed) * seconds
            size += speed * seconds
            # Close enough not to be seen.
            if abs(size - target) < 0.002 and abs(speed) < 0.02:
                size, speed = target, 0.0
            if (size, speed) != (1.0, 0.0):
                sizes[when] = size, speed
        self._sizes = sizes
        if not self.moving(targets):
            self.timer.stop()
        if waving:
            # All of them change while they appear.
            self.update()
        else:
            self._paint_again(before)

    def parts(self, day: Day) -> list[Part] | None:
        """Return what the day had, the longest first, or None if that
        cannot be read now. Only read once until the weeks change."""
        if self._details is None or not day.time:
            return []
        if day.date not in self._parts:
            try:
                self._parts[day.date] = self._details(day.date)
            except (OSError, sqlite3.Error):
                self._parts[day.date] = None
        return self._parts[day.date]

    def forget(self) -> None:
        """Read what the days had again, and say it on the card."""
        self._parts.clear()
        if self.day_card.isVisible() and self._card_day:
            self._card_day = None
            self._follow(show_at_once=True)

    def _follow(self, show_at_once: bool = False) -> None:
        """Let the card follow the mouse, from square to square."""
        day = None
        if self._pointer is not None and self.isActiveWindow():
            day = self.under(self._pointer)
        if day == self._card_day:
            return
        self._card_day = day
        if day is None:
            self.card_timer.stop()
            if self.day_card.isVisible():
                self.grace_timer.start()
            return
        self.grace_timer.stop()
        if show_at_once or (self.day_card.isVisible() and not self.day_card.leaving):
            self._show_card()
        else:
            self.card_timer.start()

    def _show_card(self) -> None:
        day = self._card_day
        if day is None or self.square(day) is None:
            return
        # Where the square is once it has grown, so that the card does not
        # come nearer while it grows.
        square = self._placed(self.square(day), HOVER_SCALE)
        corner = QPointF(self.mapToGlobal(QPoint()))
        self.day_card.show_day(
            day, self.parts(day), square.translated(corner), self.color, _animated()
        )
        # What a screen reader says, as the tool tip did.
        self.day_card.setAccessibleName(self.tip(day))

    def _drop_card(self) -> None:
        """Let the card go at once."""
        self._card_day = None
        self.card_timer.stop()
        self.grace_timer.stop()
        self.day_card.vanish(False)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        super().mouseMoveEvent(event)
        self._pointer = event.position()
        self.aim()
        self._follow()

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._pointer = None
        self.aim()
        self._follow()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._pointer = None
        self.aim()
        self._drop_card()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.aim()

    def months(self) -> list[tuple[int, str]]:
        """Return where the name of a month starts, and the name, for each
        week that has the first day of a month, if there is room for it."""
        metrics = QFontMetricsF(self._font)
        names = []
        for column, week in enumerate(self.shown()):
            first = [day.date for day in week if day.date.day == 1]
            if first:
                name = month_text(first[0].year, first[0].month)
                if self._x(column) + metrics.horizontalAdvance(name) <= self.width():
                    names.append((self._x(column), name))
        return names

    def tip(self, day: Day) -> str:
        """Return the day and its time in words."""
        key = "heat.day" if day.time else "heat.nothing"
        return STRINGS[key].format(
            day=day_text(day.date.isoformat()), time=format_minutes(day.time)
        )

    def event(self, event: QEvent) -> bool:
        # Another window is used now, for which no tool tip would show.
        if event.type() == QEvent.Type.WindowDeactivate:
            self._drop_card()
        return super().event(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self._font)
        painter.setPen(hint_color(is_dark()))
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for row, name in enumerate(STRINGS["heat.weekdays"]):
            top = MONTHS_HEIGHT + row * PITCH
            # Higher than a square, so that no text is cut off.
            painter.drawText(
                QRectF(0, top - GAP, self.left - LABEL_GAP, PITCH + GAP), right, name
            )
        for x, name in self.months():
            painter.drawText(
                QRectF(x, 0, self.width() - x, MONTHS_HEIGHT - GAP),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                name,
            )
        if not self._sizes and self._wave is None:
            for day, rect in self._squares():
                _paint_square(painter, QRectF(rect), self.color, day.level)
            return
        # Squares that grew cover others and their shadows. They are see
        # through, so each replaces what it covers on a layer of their own,
        # which is then put on the card. Only where it is painted again.
        area = event.rect()
        ratio = self.devicePixelRatioF()
        offset = QPointF(self.mapTo(self.window(), QPoint()))
        origin, size = layer_place(offset, area, ratio)
        layer = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(ratio)
        layer.fill(Qt.GlobalColor.transparent)
        on_layer = QPainter(layer)
        on_layer.translate(-origin)
        self._paint_grown(on_layer, QRectF(area))
        painter.drawImage(origin, layer)

    def _paint_grown(self, painter: QPainter, area: QRectF) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        under = self.under(self._pointer) if self._pointer is not None else None
        room = SHADOW_ROOM
        columns = {
            day.date: column
            for column, week in enumerate(self.shown())
            for day in week
        }
        # The larger ones last, so that they are on top.
        for day, rect in sorted(self._squares(), key=lambda item: self.scale(item[0])):
            share = self.appeared(columns[day.date])
            # Fast at first, and slower at the end.
            grown = 1 - (1 - share) ** 3
            scale = self.scale(day) * (WAVE_START + (1 - WAVE_START) * grown)
            drawn = self._placed(rect, scale)
            if not drawn.adjusted(-room, -room, room, room).intersects(area):
                continue
            painter.setOpacity(min(1.0, share * 1.6))
            if scale > 1:
                _paint_shadow(painter, drawn, min(1.0, (scale - 1) / (HOVER_SCALE - 1)))
            radius = RADIUS * scale
            _paint_square(painter, drawn, self.color, day.level, radius, replace=True)
            if day == under and day.time:
                line = QColor(self.color)
                line.setAlphaF(OUTLINE[is_dark()])
                painter.setPen(QPen(line, 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                edge = drawn.adjusted(-0.5, -0.5, 0.5, 0.5)
                painter.drawRoundedRect(edge, radius + 0.5, radius + 0.5)
        painter.end()


class Legend(QWidget):
    """A square of each level, from no time to the longest."""

    def __init__(self):
        super().__init__()
        self.color = QColor()
        self.setFixedSize((LEVELS + 1) * PITCH - GAP, SQUARE)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for level in range(LEVELS + 1):
            rect = QRectF(level * PITCH, 0, SQUARE, SQUARE)
            _paint_square(painter, rect, self.color, level)


class HeatView(QWidget):
    """A title, and a card with the squares of the last year, on how many of
    its days there was drawing, and what the shades mean."""

    def __init__(self, details: Callable[[date], list[Part]] | None = None):
        super().__init__()
        self.title = StrongBodyLabel(STRINGS["heat.title"])
        self.squares = Squares(details)
        self.squares.setAccessibleName(STRINGS["heat.title"])
        self.legend = Legend()
        self.summary = CaptionLabel()
        self.less = CaptionLabel(STRINGS["heat.less"])
        self.more = CaptionLabel(STRINGS["heat.more"])
        for label in (self.summary, self.less, self.more):
            label.setTextColor(*HINT_TEXT)
        self.card = BlockCard()
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addWidget(self.summary)
        foot.addStretch(1)
        for widget in (self.less, self.legend, self.more):
            foot.addWidget(widget)
        inside = QVBoxLayout(self.card)
        inside.setContentsMargins(16, 12, 16, 12)
        inside.setSpacing(10)
        inside.addWidget(self.squares)
        inside.addLayout(foot)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.title)
        layout.addWidget(self.card)
        self.set_accent(QColor())

    def set_accent(self, accent: QColor) -> None:
        """Use the shades of this color for the squares."""
        color = accent if accent.isValid() else PROGRESS[is_dark()]
        for widget in (self.squares, self.legend):
            widget.color = color
            widget.update()

    def appear(self) -> None:
        """Let the squares appear, see Squares.appear()."""
        self.squares.appear()

    def show_weeks(self, weeks: list[list[Day]]) -> None:
        """Show the days of these weeks, see heat()."""
        self.squares.weeks = weeks
        # The mouse can be on another day now.
        self.squares.aim()
        self.squares.update()
        self.squares.forget()
        days = sum(1 for week in weeks for day in week if day.time)
        key = "heat.days" if days else "heat.none"
        self.summary.setText(STRINGS[key].format(days=days))
        # What a screen reader says for the squares.
        self.squares.setAccessibleDescription(self.summary.text())
