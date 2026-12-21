"""The names of the pages of the main window, one below the other, with a
line beside the name of the open page in the look of Windows.

In that look they are drawn like the items of a NavigationView of WinUI; in
the own look of GoDraw, the name of the open page is on a block instead.
"""

from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QCursor,
    QEnterEvent,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import QAbstractButton, QVBoxLayout, QWidget

from godraw.icons import LookIcon
from godraw.theme import (
    block,
    ink,
    is_dark,
    look_events,
    own,
    secondary_colors,
    set_font,
    text_colors,
)

# Of a NavigationView of WinUI: how high a name is, how round, and how far
# its icon and its text are from its left. The names are as far from the
# sides, from the top and from each other as they always were.
ITEM_HEIGHT = 36
ITEM_RADIUS = 4
ICON_PLACE = QRectF(11.5, 10, 16, 16)
TEXT_LEFT = 44
TEXT_RIGHT = 13
ITEM_SIDE, ITEM_TOP, ITEM_GAP = 5, 6, 4
# SubtleFillColorSecondary and SubtleFillColorTertiary, as (light, dark).
# A name is on the first under the pointer, and on the second while it is
# pressed. The name of the open page is on the first, also while it is
# pressed, and on the second under the pointer.
SUBTLE_SECONDARY = QColor("#09000000"), QColor("#0FFFFFFF")
SUBTLE_TERTIARY = QColor("#06000000"), QColor("#0AFFFFFF")
# The line beside the name of the open page: how wide and high, at the left
# of the name, in the middle of its height, and how round. Its ends are a
# little higher than round, like in WinUI, which also draws its width as
# round as it can.
LINE_WIDTH, LINE_HEIGHT = 3, 16
LINE_RADIUS = 2
# How the line moves to another name: first its end on that side stretches
# to there, then its other end follows. Of WinUI.
SLIDE_MS = 600
STRETCH_PART = 1 / 3
STRETCH = QPointF(0.9, 0.1), QPointF(1.0, 0.2)
FOLLOW = QPointF(0.1, 0.9), QPointF(0.2, 1.0)
# In the own look, the name of the open page is written like this, on a
# block with this radius. The fonts of Windows that are used have no such
# weight, and are as wide as usual.
OPEN_WEIGHT = QFont.Weight.Medium
OPEN_RADIUS = 10


def _curve(points: tuple[QPointF, QPointF]) -> QEasingCurve:
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(*points, QPointF(1, 1))
    return curve


class PageButton(QAbstractButton):
    """Opens a page when clicked, like other buttons.

    Like in Windows, the Tab key goes to only one of its group: the one that
    had the focus or was clicked last. The arrow keys go to the others.
    """

    # Of the corners of the block of the own look.
    own_radius = OPEN_RADIUS

    def __init__(self, group: list["PageButton"], icon: LookIcon, text: str):
        super().__init__()
        self._icon = icon
        self.setText(text)
        self.setFixedHeight(ITEM_HEIGHT)
        self._follow_fonts()
        look_events.fonts_changed.connect(self._follow_fonts)
        # Whether its page is open, and whether the pointer is on it.
        self.isSelected = False
        self.isEnter = False
        # Whether the line beside it is drawn by the navigation, which moves
        # it here.
        self.line_moves = False
        self.line_color = QColor()
        self._group = group
        group.append(self)
        self.clicked.connect(self._stay_in_group)

    def _follow_fonts(self) -> None:
        set_font(self, 14)
        self.update()

    def stop_here(self) -> None:
        """Let the Tab key go to this one of the group."""
        # Not ClickFocus: a click does not take the focus from a page.
        policy = Qt.FocusPolicy
        for button in self._group:
            button.setFocusPolicy(policy.TabFocus if button is self else policy.NoFocus)

    def _stay_in_group(self) -> None:
        if self.window().focusWidget() in self._group:
            # Otherwise, the Tab key would go from the other one to this one.
            self.setFocus()
        self.stop_here()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.stop_here()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(event.key())
        if step is None:
            # Not like other buttons: the keys to the left and right do not
            # move the focus, and Space is clicked by the window.
            event.ignore()
            return
        index = self._group.index(self) + step
        # Not from the last one to the first one, or back.
        if 0 <= index < len(self._group):
            self._group[index].setFocus()

    def enterEvent(self, event: QEnterEvent) -> None:
        self.isEnter = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.isEnter = False
        self.update()
        super().leaveEvent(event)

    @property
    def isPressed(self) -> bool:
        return self.isDown()

    def name_font(self) -> QFont:
        """Return the font that its name is written in."""
        font = QFont(self.font())
        if own() and self.isSelected:
            font.setWeight(OPEN_WEIGHT)
        return font

    def _under(self) -> bool:
        # Only while the pointer is really on it. It is not told if the
        # pointer leaves while the window is hidden, or while a message is
        # in front of it.
        return self.isEnter and self.rect().contains(self.mapFromGlobal(QCursor.pos()))

    def paintEvent(self, event: QPaintEvent) -> None:
        dark, opened = is_dark(), self.isSelected
        painter = QPainter(self)
        hints = QPainter.RenderHint
        painter.setRenderHints(hints.Antialiasing | hints.TextAntialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if own():
            if self.isDown():
                painter.setOpacity(0.7)
            if opened or self._under():
                # Where it is dark, a block is hardly lighter than the
                # window. What is under the pointer is between them.
                mark = ink(dark, 3 if dark else 6)
                painter.setBrush(block(dark, 0) if opened else mark)
                painter.drawRoundedRect(self.rect(), OPEN_RADIUS, OPEN_RADIUS)
            color = (text_colors() if opened else secondary_colors())[dark]
        else:
            if opened:
                stronger = self._under() and not self.isDown()
                behind = (SUBTLE_TERTIARY if stronger else SUBTLE_SECONDARY)[dark]
            elif self.isDown():
                behind = SUBTLE_TERTIARY[dark]
            elif self._under():
                behind = SUBTLE_SECONDARY[dark]
            else:
                behind = None
            if behind is not None:
                painter.setBrush(behind)
                painter.drawRoundedRect(QRectF(self.rect()), ITEM_RADIUS, ITEM_RADIUS)
            if opened and not self.line_moves:
                painter.setBrush(self.line_color)
                top = (self.height() - LINE_HEIGHT) / 2
                place = QRectF(0, top, LINE_WIDTH, LINE_HEIGHT)
                painter.drawRoundedRect(place, LINE_RADIUS, LINE_RADIUS)
            color = (secondary_colors() if self.isDown() else text_colors())[dark]
        self._icon.render(painter, ICON_PLACE, fill=color.name())
        painter.setFont(self.name_font())
        painter.setPen(color)
        room = QRectF(TEXT_LEFT, 0, self.width() - TEXT_LEFT - TEXT_RIGHT, self.height())
        painter.drawText(room, Qt.AlignmentFlag.AlignVCenter, self.text())


class Line(QWidget):
    """The line beside a name, while it moves to another one."""

    def __init__(self, navigation: "Navigation"):
        super().__init__(navigation)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.color = QColor()
        # Where its ends are, from the top of the navigation.
        self.ends = 0.0, 0.0

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.color)
        top, bottom = self.ends
        place = QRectF(ITEM_SIDE, top, LINE_WIDTH, bottom - top)
        painter.drawRoundedRect(place, LINE_RADIUS, LINE_RADIUS)


class Navigation(QWidget):
    """The names of the pages, from the top. Clicking one opens its page."""

    def __init__(self):
        super().__init__()
        self.items: dict[str, PageButton] = {}
        self.current: str | None = None
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(ITEM_SIDE, ITEM_TOP, ITEM_SIDE, 0)
        self._column.setSpacing(ITEM_GAP)
        self._column.addStretch()
        self.indicator = Line(self)
        self.indicator.hide()
        self._slide = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=SLIDE_MS)
        self._slide.valueChanged.connect(self._move_line)
        self._slide.finished.connect(self._end_slide)
        self._from: PageButton | None = None
        self._stretch, self._follow = _curve(STRETCH), _curve(FOLLOW)
        self._animated = True

    @property
    def animated(self) -> bool:
        """Whether the line moves to the name of a page that is opened, or
        is there at once."""
        return self._animated

    @animated.setter
    def animated(self, animated: bool) -> None:
        self._animated = animated
        if not animated:
            self._slide.stop()
            self._end_slide()

    def widget(self, name: str) -> PageButton:
        return self.items[name]

    def add(self, name: str, button: PageButton, opened: Callable[[], object]) -> None:
        """Add the name of a page at the bottom. Clicking it opens that page,
        by calling this."""
        self.items[name] = button
        self._column.insertWidget(self._column.count() - 1, button)

        def click() -> None:
            self.set_current(name)
            opened()

        button.clicked.connect(click)

    def set_accent(self, color: QColor) -> None:
        """Draw the line in this color."""
        self.indicator.color = color
        for button in self.items.values():
            button.line_color = color
            button.update()
        self.indicator.update()

    def set_current(self, name: str) -> None:
        """Show the name of this page as that of the open page."""
        before = self.items.get(self.current) if self.current else None
        self.current = name
        after = self.items[name]
        for button in self.items.values():
            button.isSelected = button is after
            button.update()
        self._slide.stop()
        self._end_slide()
        if self.animated and before and before is not after and self.isVisible():
            self._from = before
            after.line_moves = True
            self.indicator.setGeometry(self.rect())
            self._move_line(0.0)
            self.indicator.show()
            self.indicator.raise_()
            self._slide.start()

    def _line_place(self, button: PageButton) -> tuple[float, float]:
        top = button.y() + (button.height() - LINE_HEIGHT) / 2
        return top, top + LINE_HEIGHT

    def _move_line(self, part: float) -> None:
        start, end = self._line_place(self._from), self._line_place(self.items[self.current])
        down = end[0] > start[0]
        if part < STRETCH_PART:
            progress = self._stretch.valueForProgress(part / STRETCH_PART)
            if down:
                ends = start[0], start[1] + (end[1] - start[1]) * progress
            else:
                ends = start[0] + (end[0] - start[0]) * progress, start[1]
        else:
            progress = self._follow.valueForProgress((part - STRETCH_PART) / (1 - STRETCH_PART))
            if down:
                ends = start[0] + (end[0] - start[0]) * progress, end[1]
            else:
                ends = end[0], start[1] + (end[1] - start[1]) * progress
        self.indicator.ends = ends
        self.indicator.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.indicator.setGeometry(self.rect())

    def _end_slide(self) -> None:
        self.indicator.hide()
        for button in self.items.values():
            if button.line_moves:
                button.line_moves = False
                button.update()
