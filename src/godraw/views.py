"""Layout of the floating window."""

import html
import math
from collections.abc import Callable, Iterable, Sequence
from itertools import pairwise

from PySide6.QtCore import (
    Property,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from godraw.buttons import (
    AccentButton,
    Button,
    IconButton,
    ToggleButton,
    ToggleIconButton,
)
from godraw.controls import BlockCard, Separator, finish_layout
from godraw.flow import FlowLayout
from godraw.icons import LookIcon
from godraw.labels import BodyLabel, CaptionLabel, StrongBodyLabel
from godraw.marquee import Marquee
from godraw.scrolling import ScrollArea
from godraw.section_grips import (
    DRAGGED_OPACITY,
    GRIP_ROOM,
    DropMark,
    ReleaseWatch,
    SectionGrip,
)
from godraw.sections import Sections
from godraw.strings import STRINGS
from godraw.theme import (
    BLOCK_RADIUS,
    PROGRESS,
    SECONDARY_TEXT,
    block,
    ink,
    is_dark,
    own,
    own_button_style,
    scaled_digits,
    secondary_colors,
    set_font,
    text_colors,
    used_families,
    written,
)
from godraw.totals import Totals

ZERO_TIME = "0:00:00"
DEFAULT_GOAL_MINUTES = 60
BUTTON_HEIGHT = 28
# In the own look of GoDraw: of the buttons of the manual timer, of those
# beside the status of the automatic one, and of those of the title bar.
OWN_BUTTON_HEIGHTS = 34, 32, 28
# So that the button of any option fits into the narrowest panel.
MAX_OPTION_WIDTH = 200
CENTER = Qt.AlignmentFlag.AlignCenter
# Near the upper or lower edge of what scrolls, dragging scrolls it.
SCROLL_EDGE, SCROLL_STEP, SCROLL_MS = 24, 8, 30
# What changes where a section is, or whether it is there.
PLACED = (
    QEvent.Type.Move,
    QEvent.Type.Resize,
    QEvent.Type.Show,
    QEvent.Type.Hide,
)
# The least space between the title of a timer and its time.
GAP = 8
# Space at the ends of the bar and between its texts, before it grows. The
# ends of the bar of the own look are round, and have more room: as much
# as leaves the bar of the default size room for the name of a step, and
# for some of a text of the user, in Chinese and Japanese.
BAR_MARGIN = 6
OWN_BAR_MARGIN = 10
BAR_SPACING = 8
# How many characters of a long text of the user the bar must have room for.
BAR_STATUS = 2
# "Refresh" in the Windows icon fonts (Windows 11, then Windows 10).
REFRESH_GLYPH = "\ue72c"
# Instead of that character in the own look, where icons are lines.
RESET_ICON = LookIcon("UPDATE")
ICON_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]
# How each kind of text of the panel is written: its size, its weight,
# whether it is a time, of which every digit must be as wide, and whether it
# is less important. First in the look of Windows, then in the own look.
_WEIGHT = QFont.Weight
TEXTS = {
    "title": ((13, _WEIGHT.Normal, False, False), (13, _WEIGHT.DemiBold, False, False)),
    "body": ((13, _WEIGHT.Normal, False, False), (13, _WEIGHT.Normal, False, False)),
    "caption": ((12, _WEIGHT.Normal, False, True), (11, _WEIGHT.Medium, False, True)),
    "status": ((13, _WEIGHT.Normal, False, True), (12, _WEIGHT.Normal, False, True)),
    # Not on a block.
    "notice": ((13, _WEIGHT.Normal, False, True), (12, _WEIGHT.Normal, False, False)),
    "when": ((12, _WEIGHT.Normal, False, True), (11, _WEIGHT.Normal, False, True)),
    "time": ((25, _WEIGHT.Bold, True, False), (38, _WEIGHT.DemiBold, True, False)),
    "total": ((14, _WEIGHT.Bold, True, False), (20, _WEIGHT.DemiBold, True, False)),
    "duration": ((13, _WEIGHT.Bold, True, False), (13, _WEIGHT.Normal, True, False)),
    # Of the bar: its time, the text of the user, and what is on the right.
    "bar_time": ((14, _WEIGHT.Bold, True, False), (14, _WEIGHT.DemiBold, True, False)),
    "bar_text": ((12, _WEIGHT.Normal, False, True), (11, _WEIGHT.Normal, False, False)),
    "bar_total": ((12, _WEIGHT.Normal, False, True), (11, _WEIGHT.Normal, False, True)),
}
MONO_FONTS = ["Cascadia Mono", "Consolas"]
# Of Windows 11, for large text. Windows has each weight as a family.
DISPLAY_FONTS = {
    _WEIGHT.Normal: "Segoe UI Variable Display",
    _WEIGHT.DemiBold: "Segoe UI Variable Display Semibold",
}
# The feature of a font that makes every digit as wide.
SAME_WIDTH = QFont.Tag("tnum")
# The property of a label that says which kind of text it is.
KIND = "text_kind"


def dress(label: BodyLabel | CaptionLabel, kind: str) -> None:
    """Write a text of the panel in the font and the color that its kind has
    in the look that is used now."""
    size, weight, time, secondary = TEXTS[kind][own()]
    if time:
        font = label.font()
        # The handwriting of the own look has no digits that are as wide:
        # the label gives them the same room. Its other font has them.
        cells = written()
        if cells:
            families = used_families()
        else:
            families = [DISPLAY_FONTS[weight], *used_families()] if own() else MONO_FONTS
        font.setFamilies(families)
        font.setPixelSize(scaled_digits(size))
        font.setWeight(weight)
        font.clearFeatures()
        if own() and not cells:
            font.setFeature(SAME_WIDTH, 1)
        label.setFont(font)
        label.set_cells(cells)
    else:
        set_font(label, size, weight)
    label.setTextColor(*(secondary_colors() if secondary else text_colors()))


def _kind[L: (BodyLabel, CaptionLabel)](label: L, kind: str) -> L:
    """Say which kind of text a label of the panel is. The panel then writes
    it as its look has it."""
    label.setProperty(KIND, kind)
    return label


class TimeLabel(StrongBodyLabel):
    """A time or a duration. If it is told to, it gives every digit the room
    of the widest one, so that nothing moves while a time runs in a font
    whose digits differ in width. Otherwise, it is like any label."""

    cells = False

    def set_cells(self, cells: bool) -> None:
        self.cells = cells
        self.updateGeometry()
        self.update()

    def _rooms(self, text: str) -> list[float]:
        """How wide each character of a text is written."""
        metrics = QFontMetricsF(self.font(), self)
        digit = max(metrics.horizontalAdvance(digit) for digit in "0123456789")
        return [
            digit if character.isdigit() else metrics.horizontalAdvance(character)
            for character in text
        ]

    def width_of(self, text: str) -> int:
        """Return how wide it writes a text, with the same room for every
        digit."""
        return math.ceil(sum(self._rooms(text)))

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        if self.cells:
            margins = self.contentsMargins()
            width = self.width_of(self.text()) + margins.left() + margins.right()
            hint.setWidth(width)
        return hint

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint() if self.cells else super().minimumSizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.cells:
            super().paintEvent(event)
            return
        text, area = self.text(), QRectF(self.contentsRect())
        # From the left: no time is aligned otherwise.
        left = area.left()
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        upright = self.alignment() & Qt.AlignmentFlag.AlignVertical_Mask
        for character, room in zip(text, self._rooms(text)):
            place = QRectF(left, area.top(), room, area.height())
            painter.drawText(place, Qt.AlignmentFlag.AlignHCenter | upright, character)
            left += room


def _mono(text: str, size: int) -> TimeLabel:
    label = TimeLabel(text)
    font = label.font()
    font.setFamilies(MONO_FONTS)
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.Bold)
    label.setFont(font)
    return label


# In the own look of GoDraw, a dot this wide in the accent is before what a
# timer says while it counts, this far from the text. The bar begins with one
# too, before it grows.
STATUS_DOT = 6
STATUS_DOT_GAP = 6


class BalancedLabel(BodyLabel):
    """A label with something on its right, and its text in the middle of both.

    It leaves as much room on its left as that takes, if its text then still
    fits in a line. Otherwise, the text moves left as far as it has to.

    In the own look of GoDraw, it has a dot on its left while its timer counts.
    """

    balance = 0
    # Whether its timer counts, and the color of the dot.
    running = False
    accent = QColor()

    def setText(self, text: str) -> None:
        changed = text != self.text()
        super().setText(text)
        self.place()
        if changed:
            # Qt only draws the text again, not a dot beside its first
            # line, which can be somewhere else now.
            self.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.place()

    def place(self) -> None:
        """Put the text where it belongs now."""
        # As wide as the label lays out its longest line, which can be a little
        # more than its characters are wide.
        room = self.width() - self.fontMetrics().size(0, self.text()).width()
        dot = STATUS_DOT + STATUS_DOT_GAP if self._dotted() else 0
        self.setContentsMargins(max(0, min(self.balance, room)) + dot, 0, 0, 0)

    def _dotted(self) -> bool:
        return own() and self.running and bool(self.text())

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self._dotted():
            return
        # Beside the middle of the first line of the text.
        inside, metrics = self.contentsRect(), self.fontMetrics()
        flags = self.alignment() | Qt.TextFlag.TextWordWrap
        text = metrics.boundingRect(inside, flags, self.text())
        top = text.top() + (metrics.height() - STATUS_DOT) / 2
        left = inside.left() - STATUS_DOT_GAP - STATUS_DOT
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.accent)
        painter.drawEllipse(QRectF(left, top, STATUS_DOT, STATUS_DOT))


def _body[L: BodyLabel](text: str, kind: type[L] = BodyLabel) -> L:
    label = _kind(kind(text), "body")
    set_font(label, 13)
    return label


def _secondary[L: (BodyLabel, CaptionLabel)](label: L) -> L:
    label.setTextColor(*SECONDARY_TEXT)
    return label


def _caption(text: str) -> CaptionLabel:
    return _kind(_secondary(CaptionLabel(text)), "caption")


def _status[L: BodyLabel](text: str, kind: type[L] = BodyLabel) -> L:
    label = _kind(_secondary(_body(text, kind)), "status")
    label.setWordWrap(True)
    label.setAlignment(CENTER)
    # A text of the user, or what went wrong, is shown as it is.
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def format_minutes(ms: int | None) -> str:
    """Write it in minutes, or from an hour on in hours and minutes.

    Round down, so that no part can look longer than its total.
    """
    if ms is None:
        return STRINGS["stats.unknown"]
    hours, minutes = divmod(ms // 60_000, 60)
    if not hours:
        return STRINGS["stats.minutes"].format(minutes=minutes)
    if not minutes:
        return STRINGS["stats.hours"].format(hours=hours)
    return STRINGS["stats.hours_minutes"].format(hours=hours, minutes=minutes)


def widest_total() -> str:
    """Return a total with as many digits as that of any day, even one
    of 25 hours, as the texts write it now."""
    return format_minutes(24 * 60 * 60_000 - 1)


def _tooltip(text: str) -> str:
    # The text may come from user input, so never interpret it as HTML.
    # Without a tag, Qt may treat escaped text as plain and show "&amp;".
    return f"<qt>{html.escape(text)}</qt>"


class TimeRow(QHBoxLayout):
    """The title on the left, and the time in the middle if there is room.

    Otherwise, the time moves right, but never closer to the title than GAP.
    """

    def __init__(self, time: QWidget):
        super().__init__()
        self._title = _caption("")
        self.setSpacing(0)
        self.addWidget(self._title)
        self.addSpacing(GAP)
        self.addStretch()
        self.addWidget(time)
        self.addStretch()
        # As wide as the title and the gap, so the time is in the middle.
        # Unlike them, it can shrink.
        self._room = QSpacerItem(0, 0)
        self.addSpacerItem(self._room)

    def restyle(self) -> None:
        """In the own look of GoDraw, the time is below the title, and both
        are on the left."""
        direction = QBoxLayout.Direction
        self.setDirection(direction.TopToBottom if own() else direction.LeftToRight)
        # As wide as the title is written now.
        self.set_title(self._title.text())

    def set_title(self, title: str) -> None:
        self._title.setText(title)
        width = self._title.sizeHint().width() + GAP
        policy = QSizePolicy.Policy
        # The new title has already told the layout to place this again.
        self._room.changeSize(width, 0, policy.Preferred, policy.Minimum)


def _icon_button() -> IconButton:
    """A small button that only shows an icon, so it is given a name that
    explains it."""
    button = IconButton()
    button.setFixedSize(34, BUTTON_HEIGHT)
    return button


def _reset_button() -> IconButton:
    button = _icon_button()
    button.setText(REFRESH_GLYPH)
    font = QFont(ICON_FONTS)
    font.setPixelSize(15)
    button.setFont(font)
    return button


# ControlStrongStrokeColorDefault of WinUI, as (light, dark): the track of
# a progress bar, a line 1 high in its middle, round by half of it.
PROGRESS_TRACK = QColor("#72000000"), QColor("#8BFFFFFF")
# How long the bar takes to grow to a new value, evenly, as it always did.
GOAL_GROW_MS = 150


class GoalBar(QProgressBar):
    """How much of the goal of a day is done, drawn as far as it has grown
    to it. In the look of Windows, a bar with round ends on a thin track; in
    the own look of GoDraw, it is higher, in the accent, on a faint track
    with round ends. It is drawn again with its window when the theme
    changes."""

    def __init__(self):
        super().__init__()
        self._shown = 0.0
        # Of the light and the dark theme.
        self._colors = PROGRESS
        self.growing = QPropertyAnimation(self, b"shown", self)
        self.growing.setDuration(GOAL_GROW_MS)
        self.setValue(0)
        self.valueChanged.connect(self._grow)

    def _get_shown(self) -> float:
        return self._shown

    def _set_shown(self, shown: float) -> None:
        self._shown = shown
        self.update()

    # How much it shows now, while it grows to its value.
    shown = Property(float, _get_shown, _set_shown)

    def _grow(self, value: int) -> None:
        self.growing.stop()
        self.growing.setStartValue(self._shown)
        self.growing.setEndValue(float(value))
        self.growing.start()

    def restyle(self) -> None:
        """Be as high as in the style that is used now."""
        self.setFixedHeight(6 if own() else 4)

    def set_accent(self, accent: QColor) -> None:
        """Use this accent, if the style that is used now shows it."""
        self._colors = (accent, accent) if own() else PROGRESS
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        dark = is_dark()
        radius = self.height() / 2
        if own():
            painter.setBrush(ink(dark, 10))
            painter.drawRoundedRect(self.rect(), radius, radius)
        else:
            painter.setBrush(PROGRESS_TRACK[dark])
            track = QRectF(0, radius - 0.5, self.width(), 1)
            painter.drawRoundedRect(track, 0.5, 0.5)
        span = self.maximum() - self.minimum()
        done = (self._shown - self.minimum()) / span if span else 0
        painter.setBrush(self._colors[dark])
        painter.drawRoundedRect(
            0, 0, int(done * self.width()), self.height(), radius, radius
        )


# Inside the card of a section, with the room for its grip at the top.
CARD_MARGINS = (13, GRIP_ROOM, 13, 11)
# The same in the own look of GoDraw, with the spacing in it.
BLOCK_MARGINS = (16, 20, 16, 16)
BLOCK_SPACING = 8


class Block(BlockCard):
    """The card of a section. In the own look of GoDraw, it is a block of one
    color without a line around it."""

    def __init__(
        self,
        layout: type[QVBoxLayout] | type[QHBoxLayout],
        spacing: int,
        own_spacing: int = BLOCK_SPACING,
        own_margins: tuple[int, int, int, int] = BLOCK_MARGINS,
    ):
        super().__init__()
        # Of the window, from 0 to 100.
        self.transparency = 0
        self._own_margins = own_margins
        # Between its things, in the look of Windows and in the own one.
        self._spacings = spacing, own_spacing
        layout(self)

    def restyle(self) -> None:
        """Have the margins of the style that is used now."""
        margins = self._own_margins if own() else CARD_MARGINS
        self.layout().setContentsMargins(*margins)
        self.layout().setSpacing(self._spacings[own()])

    def paintEvent(self, event: QPaintEvent) -> None:
        if not own():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(block(is_dark(), self.transparency))
        painter.drawRoundedRect(self.rect(), BLOCK_RADIUS, BLOCK_RADIUS)


def _card(spacing: int) -> tuple[Block, QVBoxLayout]:
    card = Block(QVBoxLayout, spacing)
    return card, card.layout()


def remove_widgets(layout: QLayout, widgets: Iterable[QWidget]) -> None:
    """Remove and delete these widgets."""
    for widget in widgets:
        layout.removeWidget(widget)
        # It would otherwise be visible until it is deleted. Without a parent,
        # Qt could even show it as a window, if it was only just added.
        widget.hide()
        widget.deleteLater()


# In the own look of GoDraw, the names of the options of the panel are this
# far from each other, and the one that is chosen has a dot this wide, this
# far before its name. Every option has the room of the dot, so that
# choosing one moves nothing, and a little room after its name, for the
# strokes that reach past the width of a name.
OPTION_SPACING = 18
OPTION_DOT, OPTION_DOT_GAP = 5, 6
OPTION_DOT_ROOM = OPTION_DOT + OPTION_DOT_GAP
OPTION_PAD = 2
# Between the title of a row of them, which is before them in the own look,
# and the room of the dot of the first.
OPTION_TITLE_GAP = 14


class OptionButton(ToggleButton):
    """A button for a category or step. A long name is shortened.

    In the own look of GoDraw, it is only its name, with a dot in the
    accent before it while it is chosen."""

    # Less room around the name than around the text of other buttons.
    PADDING = OWN_PADDING = 10, 3, 10, 4

    def __init__(self, name: str, accent: QColor, parent: QWidget):
        super().__init__(parent=parent)
        self._name = name
        # How wide what is before the names of its row is, in the own look.
        self.before = 0
        self.setFixedHeight(BUTTON_HEIGHT)
        self.set_accent(accent)

    def set_accent(self, accent: QColor) -> None:
        """Use this accent, and look like the style that is used now."""
        self._accent = accent
        set_font(self, 13 if own() else 12)
        room = MAX_OPTION_WIDTH
        if own():
            room -= self.before + OPTION_DOT_ROOM + OPTION_PAD
        text = self.fontMetrics().elidedText(
            self._name, Qt.TextElideMode.ElideRight, room
        )
        # A single one would mark a shortcut.
        self.setText(text.replace("&", "&&"))
        self.setToolTip(_tooltip(self._name) if text != self._name else "")
        # In the own look, it draws itself.
        Button.set_accent(self, accent)

    def _shown(self) -> str:
        return self.text().replace("&&", "&")

    def sizeHint(self) -> QSize:
        if not own():
            return super().sizeHint()
        width = self.fontMetrics().horizontalAdvance(self._shown())
        return QSize(OPTION_DOT_ROOM + width + OPTION_PAD, BUTTON_HEIGHT)

    def paintEvent(self, event: QPaintEvent) -> None:
        if not own():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._accent)
            top = (self.height() - OPTION_DOT) / 2
            painter.drawEllipse(QRectF(0, top, OPTION_DOT, OPTION_DOT))
        # Like the text of the panel while it is chosen, or while the mouse
        # is over it.
        strong = self.isChecked() or self.underMouse()
        colors = text_colors() if strong else secondary_colors()
        painter.setPen(colors[is_dark()])
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        place = self.rect().adjusted(OPTION_DOT_ROOM, 0, 0, 0)
        painter.drawText(place, flags, self._shown())


type OptionRow = tuple[QLabel, FlowLayout, list[OptionButton]]


def place_options(rows: list[OptionRow], boxes: list[QBoxLayout], above: int) -> None:
    """Lay out rows of options, each in its box: a title, the layout of
    its names and their buttons.

    The titles are this far above their names, or before them in the own
    look, where a title above them was hard to tell from them. There, both
    titles are as wide, so that the names of both rows begin at the same
    place, also those on another line. The dot of the first name is then
    not at the side of what they are in. A row without names does not show
    its title, which then counts for nothing."""
    beside = own()
    direction = QBoxLayout.Direction
    # The rows of the names of the own look are high enough to be clicked
    # without room between them. Between the names is what their own room
    # leaves of the spacing.
    between = OPTION_SPACING - OPTION_DOT_ROOM - OPTION_PAD
    for title, flow, _ in rows:
        flow.setHorizontalSpacing(between if beside else 4)
        flow.setVerticalSpacing(0 if beside else 4)
        # Qt keeps how much room a label needs with what is around its
        # text, and with a least size: so nothing but this is set.
        title.setContentsMargins(0, 0, 0, 0)
    needed = [title.sizeHint() for title, _, _ in rows]
    shown = [size.width() for size, (_, _, buttons) in zip(needed, rows) if buttons]
    wide = max(shown, default=0)
    for box, size, (title, _, buttons) in zip(boxes, needed, rows):
        box.setDirection(direction.LeftToRight if beside else direction.TopToBottom)
        box.setSpacing(OPTION_TITLE_GAP if beside else above)
        if beside and buttons:
            # Beside the first line of names, in the middle of its height.
            over = (BUTTON_HEIGHT - size.height()) // 2
            below = BUTTON_HEIGHT - size.height() - over
            title.setContentsMargins(0, over, wide - size.width(), below)
        for button in buttons:
            # A long name is shortened to the room that is left.
            button.before = wide + OPTION_TITLE_GAP
            button.set_accent(button._accent)


class ElidedLabel(BodyLabel):
    """One line of plain text, shortened to fit, with the full text as tooltip."""

    def __init__(self, text: str):
        super().__init__()
        set_font(self, 13)
        self.setTextFormat(Qt.TextFormat.PlainText)
        # Long text must not widen the layout.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full_text = " ".join(text.split())
        self.setToolTip(_tooltip(self._full_text))
        self._shorten()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._shorten()

    def _shorten(self) -> None:
        self.setText(
            self.fontMetrics().elidedText(
                self._full_text, Qt.TextElideMode.ElideRight, self.width()
            )
        )


# In the own look of GoDraw, a record has no card. Only under the mouse, it
# is a little darker or lighter, this far around its texts, with corners
# this round.
RECORD_ROOM = 8
RECORD_RADIUS = 8


class RecordCard(BlockCard):
    """Reports a click, also with the keyboard, but not after a drag, which
    moves the window instead: the card leaves the mouse to it. In the own
    look, it is a little darker under the pointer, and more while a button
    is pressed on it."""

    clicked = Signal()

    # Of the corners of what is behind it in the own look.
    own_radius = RECORD_RADIUS

    def __init__(self, title: str, when: str, duration: str):
        super().__init__()
        self.isHover = self.isPressed = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(", ".join((title, when, duration)))
        # Where a button was pressed, until the mouse moves as far as it
        # takes to drag. Only the left one clicks.
        self._pressed_at: QPoint | None = None
        self.title = ElidedLabel(title)
        text = QVBoxLayout()
        self._lines = text
        # Like the title, it can have any text of a damaged file. But it
        # looks like the other small texts.
        self.when = _secondary(ElidedLabel(when))
        set_font(self.when, 12)
        self.duration = _mono(duration, 13)
        self.duration.setTextFormat(Qt.TextFormat.PlainText)
        text.addWidget(self.title)
        text.addWidget(self.when)
        row = QHBoxLayout(self)
        row.addLayout(text, 1)
        row.addWidget(self.duration)
        self.restyle()

    def restyle(self) -> None:
        """Write its texts as the look that is used now has them, as far
        from each other and from its sides."""
        margins = (RECORD_ROOM, 4, RECORD_ROOM, 4) if own() else (12, 9, 12, 9)
        self.layout().setContentsMargins(*margins)
        self._lines.setSpacing(2 if own() else 0)
        # A text that is shortened is shortened again when its size changes.
        dress(self.title, "body")
        dress(self.when, "when")
        dress(self.duration, "duration")

    def paintEvent(self, event: QPaintEvent) -> None:
        if not own():
            super().paintEvent(event)
            return
        share = 10 if self.isPressed else 6 if self.isHover else 0
        if share:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink(is_dark(), share))
            painter.drawRoundedRect(self.rect(), RECORD_RADIUS, RECORD_RADIUS)

    def click(self) -> None:
        self.clicked.emit()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._show(hover=True)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._show(hover=False)
        super().leaveEvent(event)

    def _show(self, **states: bool) -> None:
        """Be drawn again with the pointer over it or not, and pressed or
        not."""
        for name, state in states.items():
            setattr(self, f"is{name.capitalize()}", state)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Any button. Then the pointer is over it, also if it did not come.
        self._show(hover=True, pressed=True)
        # Leave the press to the window, which it drags.
        super().mousePressEvent(event)
        self._pressed_at = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        super().mouseMoveEvent(event)
        self._forget_press_if_dragged(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._forget_press_if_dragged(event)
        pressed, self._pressed_at = self._pressed_at, None
        self._show(pressed=False)
        super().mouseReleaseEvent(event)
        left = event.button() == Qt.MouseButton.LeftButton
        # A card that was replaced meanwhile showed another record.
        if pressed is not None and left and self.isVisible():
            self.click()

    def _forget_press_if_dragged(self, event: QMouseEvent) -> None:
        # Like the window, which then moves. Also if the mouse comes back.
        if self._pressed_at is not None:
            offset = event.globalPosition().toPoint() - self._pressed_at
            if offset.manhattanLength() >= QApplication.startDragDistance():
                self._pressed_at = None


class BarView(QWidget):
    """Shows a time, and the longest of the texts beside it that fits.

    A text of the user is between them, if the bar has room for some of it.
    It moves if it is longer, unless the function says that nothing should.
    Everything grows in proportion when it is larger than its first size in
    both directions, but never shrinks below it.

    In the own look of GoDraw, it begins with a dot, which has the accent
    while the time counts.
    """

    # Whether the time that it shows counts, and the color of the dot then.
    running = False
    accent = QColor()

    def __init__(self, size: QSize, animated: Callable[[], bool]):
        super().__init__()
        self.time = _mono(ZERO_TIME, 14)
        self.today = _caption(STRINGS["bar.today"].format(time=format_minutes(0)))
        self.today.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.status = Marquee(lambda: _caption(""), animated)
        self.status.hide()
        self._texts = [STRINGS["bar.today"]]
        self._total = format_minutes(0)
        self._status = ""
        self._first_size = QSize(size)
        self._scale = 1.0
        self._labels = self.time, self.status, self.today
        # Names are shown as they are, like the text of the user.
        self.today.setTextFormat(Qt.TextFormat.PlainText)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(BAR_MARGIN, 0, BAR_MARGIN, 0)
        layout.setSpacing(BAR_SPACING)
        layout.addWidget(self.time)
        layout.addWidget(self.status, 1)
        # All the room is for the text, which is right-aligned, unless the
        # text of the user is shown.
        layout.addWidget(self.today, 1)
        self.resize(size)
        self.restyle()

    def restyle(self) -> None:
        """Write its texts as the look that is used now has them, with or
        without the room for its dot. The window draws everything again."""
        dress(self.time, "bar_time")
        for label in (self.status.label, self.status.again):
            dress(label, "bar_text")
        dress(self.today, "bar_total")
        self.status.setFont(self.status.label.font())
        # Before it grows.
        self._pixels = [label.font().pixelSize() for label in self._labels]
        self._scale = 0.0
        self._scale_to(self.size())
        self._fit()

    def set_running(self, running: bool) -> None:
        """Show whether the time that it shows counts."""
        if running != self.running:
            self.running = running
            self.update()

    def set_accent(self, accent: QColor) -> None:
        self.accent = accent
        self.update()

    def set_size(self, size: QSize, first: QSize | None = None) -> None:
        """Resize it, and use the size at once, even while it is hidden.

        Its layout ignores it while it is hidden, and Qt only sends the resize
        event later, but its text depends on its size. Everything grows from
        another first size on, if one is given.
        """
        if first is not None:
            self._first_size = QSize(first)
        self.resize(size)
        self._scale_to(size)
        self._fit()

    def set_time(self, text: str) -> None:
        self.time.setText(text)
        self._fit()

    def set_today(self, texts: Sequence[str], total: str, status: str = "") -> None:
        """Show the first text that fits, or else the last one.

        The total of today replaces {time} in them. A text must also fit the
        longest total, so that it does not change while the total grows.
        A text of the user is shown in the room that this leaves.
        """
        self._texts, self._total, self._status = list(texts), total, status
        self._fit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._scale_to(event.size())
        self._fit()

    def _scale_to(self, size: QSize) -> None:
        scale = max(
            1.0,
            min(
                size.width() / self._first_size.width(),
                size.height() / self._first_size.height(),
            ),
        )
        if scale == self._scale:
            return
        self._scale = scale
        # Rounded down, so that nothing grows more than the bar.
        for label, pixels in zip(self._labels, self._pixels):
            font = label.font()
            font.setPixelSize(int(pixels * scale))
            label.setFont(font)
        margin = int((OWN_BAR_MARGIN if own() else BAR_MARGIN) * scale)
        spacing = int(BAR_SPACING * scale)
        # The dot of the own look is before the time, as far from it as the
        # texts are from each other.
        dot = int(STATUS_DOT * scale) + spacing if own() else 0
        self.layout().setContentsMargins(margin + dot, 0, margin, 0)
        self.layout().setSpacing(spacing)

    def paintEvent(self, event: QPaintEvent) -> None:
        if not own():
            return
        size, left = int(STATUS_DOT * self._scale), int(OWN_BAR_MARGIN * self._scale)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.accent if self.running else ink(is_dark(), 30))
        painter.drawEllipse(QRectF(left, (self.height() - size) // 2, size, size))

    def _fit(self) -> None:
        layout = self.layout()
        margins = layout.contentsMargins()
        time = _text_width(self.time, self.time.text())
        self.time.setMinimumWidth(time)
        room = (
            self.width()
            - margins.left()
            - margins.right()
            - layout.spacing()
            - max(time, self.time.sizeHint().width())
        )

        def width(text: str) -> int:
            totals = self._total, widest_total()
            return max(_text_width(self.today, text.format(time=t)) for t in totals)

        fitting = (text for text in self._texts if width(text) <= room)
        text = next(fitting, self._texts[-1])
        self.today.setText(text.format(time=self._total))
        # The text of the user has the rest of the room, which must be
        # enough for some of it.
        status = self._status
        some = BAR_STATUS * self.status.font().pixelSize()
        enough = min(_text_width(self.status, status), some)
        if room - width(text) - layout.spacing() < enough:
            status = ""
        self.status.setText(status)
        self.status.setVisible(bool(status))
        layout.setStretchFactor(self.today, 0 if status else 1)
        # At some scales of the screen, it is wider than QLabel expects.
        shown = _text_width(self.today, self.today.text())
        self.today.setMinimumWidth(shown if status else 0)


def _text_width(label: QLabel, text: str) -> int:
    """At some scales of the screen, text is wider than QLabel expects."""
    if isinstance(label, TimeLabel) and label.cells:
        return label.width_of(text)
    return math.ceil(QFontMetricsF(label.font(), label).horizontalAdvance(text))


class PanelView(QWidget):
    # The sections as the user dragged them, which the panel is then given.
    sections_chosen = Signal(Sections)
    # The place of the card of a recent record that was clicked, from the top.
    record_clicked = Signal(int)

    def __init__(self):
        super().__init__()
        # Each writes a text that only changes with the language.
        self._writes: list[Callable[[], None]] = []
        content = QWidget()
        layout = QVBoxLayout(content)
        # The side margins leave room for the overlay scroll bar.
        # Instead of both cards, if both kinds of timing are off. It is not
        # one of the sections, so it stays at the top.
        self.timing_off = _kind(_status(STRINGS["timing.off"]), "notice")
        self.timing_off.hide()
        layout.addWidget(self.timing_off)
        self._sections = {
            "auto": self._auto_card(),
            "manual": self._manual_card(),
            "picker": self._picker_card(),
            "totals": self._totals(),
            "records": self._records(),
        }
        for section in self._sections.values():
            layout.addWidget(section)
        # It gets all the room that is left. Without a factor, the totals
        # would get a part of it, because their cards can grow.
        layout.addStretch(1)
        self._column = layout
        self._shown = Sections()
        # At the top of each section, in the middle, in the room that its
        # card leaves there. They are not in the layout.
        self.grips = {name: SectionGrip(name, content) for name in self._sections}
        for name, grip in self.grips.items():
            self._sections[name].installEventFilter(self)
            grip.pressed.connect(lambda y, name=name: self._start_drag(name, y))
            grip.dragged.connect(self._drag_to)
            grip.released.connect(self._drop)
        self.drop_mark = DropMark(content)
        self._watch = ReleaseWatch(self)
        self._watch.lost.connect(self._end_drag)
        # The section that is dragged, and the one that will be below it.
        self._dragged: str | None = None
        self._below: str | None = None
        # Where the mouse was pressed, and where it is now, on the screen.
        self._pressed_y = self._drag_y = 0
        self._scroll_timer = QTimer(self, interval=SCROLL_MS)
        self._scroll_timer.timeout.connect(self._scroll_while_dragging)

        self.scroll = ScrollArea()
        self.scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # The title bar. Its geometry is where it is in the panel.
        self.header = self._header()
        outer.addLayout(self.header)
        self._line = Separator(Qt.Orientation.Horizontal)
        outer.addWidget(self._line)
        outer.addWidget(self.scroll)
        self.restyle()
        self.scroll.verticalScrollBar().valueChanged.connect(self._mark_again)

    def settle(self) -> None:
        """Make room now for a text that got another line."""
        finish_layout(self.scroll)

    def restyle(self) -> None:
        """Have the margins and lines of the style that is used now. The
        window draws everything again."""
        # The side margins leave room for the overlay scroll bar. Those of
        # the own look are smaller by what its blocks have more inside, so
        # that as much fits in the narrowest panel. Above the first block
        # is room for the mark of a drop.
        margins, spacing = ((7, 3, 7, 10), 8) if own() else ((10, 10, 10, 6), 10)
        self._column.setContentsMargins(*margins)
        self._column.setSpacing(spacing)
        self.header.setContentsMargins(*((20, 10, 10, 3) if own() else (10, 0, 4, 2)))
        # The blocks are enough to tell things apart.
        for line in (self._line, self._between):
            line.setVisible(not own())
        for card in self._sections.values():
            card.restyle()
        self.drop_mark.radius = BLOCK_RADIUS if own() else 4
        for label in self.findChildren(QLabel):
            if kind := label.property(KIND):
                dress(label, kind)
        for row in self._time_rows:
            row.restyle()
        for card in self.record_cards:
            card.restyle()
        # The buttons: those that say what they do, those with an icon
        # beside them or beside a status, and those of the title bar.
        high, low, small = OWN_BUTTON_HEIGHTS if own() else (BUTTON_HEIGHT,) * 2 + (24,)
        for button in self._text_buttons:
            if own():
                set_font(button, 13, QFont.Weight.Medium)
            else:
                set_font(button, 12)
            button.setFixedHeight(high)
        self.reset_button.setFixedSize(34, high)
        for button in (self.reset_button, self.auto_reset_button):
            button.setText("" if own() else REFRESH_GLYPH)
            button.set_icon(RESET_ICON if own() else None)
        for button in self._auto_buttons:
            button.setFixedSize(low if own() else 34, low)
        for button in (self.pin_button, self.menu_button):
            button.setFixedSize(28, small)
        self.goal_progress.restyle()
        # In the own look, what the timers say is on the left.
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        for label in (self.auto_status, self.status):
            label.setAlignment(left if own() else CENTER)
        # Otherwise in the middle of its card. Two of the buttons beside it
        # are shown, each after the spacing of the row.
        width = self.auto_reset_button.width() + self._auto_row.spacing()
        self.auto_status.balance = 0 if own() else 2 * width
        # Also with or without their dots.
        for label in (self.auto_status, self.status):
            label.place()
        for half in self._halves:
            half.setSpacing(4 if own() else 2)
        # The title of the records begins where their texts do.
        room = RECORD_ROOM if own() else 0
        self._records_title.setContentsMargins(room, 0, room, 0)
        self._place_option_titles()
        finish_layout(self.scroll)

    def _place_option_titles(self) -> None:
        place_options(self._option_rows, self._option_boxes, 4)

    def set_transparency(self, transparency: int) -> None:
        """Say how transparent the window is, from 0 to 100. The window
        draws everything again."""
        for card in self._sections.values():
            card.transparency = transparency

    def set_running(self, automatic: bool, manual: bool) -> None:
        """Show which of the timers count now."""
        statuses = (self.auto_status, automatic), (self.status, manual)
        for label, running in statuses:
            if running != label.running:
                label.running = running
                # With or without the room for its dot, which draws it again.
                label.place()

    def set_accent(self, accent: QColor) -> None:
        self._accent = accent
        self.drop_mark.color = accent
        for label in (self.auto_status, self.status):
            label.accent = accent
            label.update()
        self.goal_progress.set_accent(accent)
        if own():
            high, low, small = OWN_BUTTON_HEIGHTS
            # Each with its kind, and how high it is in this look.
            buttons = [
                (self.start_button, "accent", high),
                (self.pin_button, "clear", small),
                (self.menu_button, "clear", small),
            ]
            for button in (*self._text_buttons[1:], self.reset_button):
                buttons.append((button, "plain", high))
            for button in self._auto_buttons:
                buttons.append((button, "plain", low))
            for button, kind, height in buttons:
                # A half circle at each end.
                sheets = [
                    own_button_style(dark, accent, height // 2, kind)
                    for dark in (False, True)
                ]
                button.set_rules(*sheets)
        else:
            for button in (
                *self._text_buttons,
                self.pin_button,
                self.menu_button,
                self.reset_button,
                *self._auto_buttons,
            ):
                button.set_rules("")
        for button in self.category_buttons + self.step_buttons:
            button.set_accent(accent)

    def set_options(self, row: int, names: list[str]) -> list[OptionButton]:
        """Replace the buttons of the first or second row, and return them."""
        title, flow, buttons = self._option_rows[row]
        remove_widgets(flow, buttons)
        card = self._options_card
        buttons[:] = [OptionButton(name, self._accent, card) for name in names]
        for button in buttons:
            flow.addWidget(button)
            # Otherwise, the layout would only show it, and make room for it,
            # after something may have been painted.
            button.show()
        title.setVisible(bool(names))
        self._place_option_titles()
        self._show_sections()
        # Qt only does this later, or not at all while it is hidden.
        self._options_card.layout().activate()
        return buttons

    def set_sections(self, sections: Sections) -> None:
        """Put the sections in this order from the top, and hide some.

        The cards of the timing are shown or hidden with the timing itself.
        """
        self._end_drag()
        self._shown = sections
        # After the text that says that the timing is off. Qt takes a widget
        # out of the place it had before.
        for index, name in enumerate(sections.order, start=1):
            self._column.insertWidget(index, self._sections[name])
        self._show_sections()

    def _show_sections(self) -> None:
        hidden = self._shown.hidden
        options = self.category_buttons + self.step_buttons
        # Without options, the card would be empty.
        self._options_card.setVisible(bool(options) and "picker" not in hidden)
        self.totals.setVisible("totals" not in hidden)
        self.records.setVisible("records" not in hidden)
        # The Tab key goes through the sections from the top. New categories
        # would otherwise also come after old steps.
        stops = {
            "auto": [
                self.auto_finish_button,
                self.auto_undo_button,
                self.auto_reset_button,
            ],
            "manual": [
                self.start_button,
                self.finish_button,
                self.undo_button,
                self.reset_button,
            ],
            "picker": options,
            "records": self.record_cards,
        }
        order = [stop for name in self._shown.order for stop in stops.get(name, [])]
        for first, second in pairwise(order):
            QWidget.setTabOrder(first, second)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in PLACED:
            for name, section in self._sections.items():
                if section is watched:
                    self._place_grip(name)
            if event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
                # The others move, and the mouse may never be released on a
                # grip that is gone, also with the panel itself.
                self._end_drag()
            else:
                self._mark_again()
        return super().eventFilter(watched, event)

    def _place_grip(self, name: str) -> None:
        section, grip = self._sections[name], self.grips[name]
        grip.setVisible(not section.isHidden())
        left = section.x() + (section.width() - grip.width()) // 2
        grip.move(left, section.y())

    def _others(self) -> list[str]:
        """The sections that can be seen, from the top, without the dragged one."""
        return [
            name
            for name in self._shown.order
            if name != self._dragged and not self._sections[name].isHidden()
        ]

    def _start_drag(self, name: str, y: int) -> None:
        self._end_drag()
        self._dragged = name
        self._pressed_y = self._drag_y = y
        self._watch.start()
        effect = QGraphicsOpacityEffect(self._sections[name])
        effect.setOpacity(DRAGGED_OPACITY)
        self._sections[name].setGraphicsEffect(effect)

    def _drag_to(self, y: int) -> None:
        """Mark where the section would go: before the first of the others
        whose middle is below the mouse."""
        if self._dragged is None:
            return
        # Like in Windows, not before the mouse has moved this far: a hand
        # with a pen never holds still.
        far = abs(y - self._pressed_y) >= QApplication.startDragDistance()
        if not (far or self.drop_mark.isVisible()):
            return
        self._drag_y = y
        if not self._scroll_timer.isActive():
            self._scroll_timer.start()
        others = self._others()
        above = sum(
            self._sections[name].mapToGlobal(self._sections[name].rect().center()).y() < y
            for name in others
        )
        self._below = others[above] if above < len(others) else None
        if self._below:
            self.drop_mark.show_around(self._sections[self._below].geometry())
        else:
            # After the last one, which can be the dragged one itself.
            last = max(
                (self._sections[name].geometry() for name in [*others, self._dragged]),
                key=QRect.bottom,
            )
            self.drop_mark.show_below(last)

    def _scroll_while_dragging(self) -> None:
        view = self.scroll.viewport()
        y = view.mapFromGlobal(QPoint(0, self._drag_y)).y()
        bar = self.scroll.verticalScrollBar()
        # Only the way the mouse went. A grip can already be near an edge
        # when it is pressed.
        if y < SCROLL_EDGE and self._drag_y < self._pressed_y:
            bar.setValue(bar.value() - SCROLL_STEP)
        elif y >= view.height() - SCROLL_EDGE and self._drag_y > self._pressed_y:
            bar.setValue(bar.value() + SCROLL_STEP)

    def _mark_again(self) -> None:
        """Mark what is under the mouse now, after the sections were moved or
        scrolled, also by the wheel."""
        self._drag_to(self._drag_y)

    def _drop(self) -> None:
        dragged, below, marked = self._dragged, self._below, self.drop_mark.isVisible()
        self._end_drag()
        # Only after the mouse has moved.
        if dragged is None or not marked:
            return
        order = list(self._shown.order)
        after = [name for name in self._others() if order.index(name) > order.index(dragged)]
        # Not if it is already there, which could still move it past
        # sections that cannot be seen.
        if below == (after[0] if after else None):
            return
        order.remove(dragged)
        # Sections that cannot be seen stay where they are among the others.
        order.insert(order.index(below) if below else len(order), dragged)
        self.sections_chosen.emit(Sections(tuple(order), self._shown.hidden))

    def _end_drag(self) -> None:
        if self._dragged is not None:
            self._sections[self._dragged].setGraphicsEffect(None)
        self._dragged = self._below = None
        self._scroll_timer.stop()
        self.drop_mark.hide()
        self._watch.stop()

    def set_totals(self, totals: Totals | None) -> None:
        """Show the totals, or that they are unknown, which is not zero."""
        today, week, count = totals or (None, None, None)
        self.today.setText(format_minutes(today))
        self.week.setText(format_minutes(week))
        key = "stats.week_count" if totals else "stats.count_unknown"
        self.week_count.setText(STRINGS[key].format(count=count))
        if totals:
            # It would ignore more than its maximum.
            minutes = min(totals.today // 60_000, DEFAULT_GOAL_MINUTES)
            self.goal_progress.setValue(minutes)
        self.goal_progress.setVisible(bool(totals))

    def set_records(self, records: list[tuple[str, str, str]]) -> None:
        """Show records given as (title, when and how, duration)."""
        # The keyboard stays at the place of its card. Qt would give it to
        # the next control, which Enter would click, so the panel has it
        # meanwhile, or if there are no cards now.
        old = self.record_cards
        focused = self.window().focusWidget()
        place = old.index(focused) if focused in old else None
        if place is not None:
            self.setFocus()
        remove_widgets(self._records_layout, old)
        self.record_cards = [RecordCard(*record) for record in records]
        for index, card in enumerate(self.record_cards):
            self._records_layout.addWidget(card)
            card.clicked.connect(lambda index=index: self.record_clicked.emit(index))
        self.empty_state.setVisible(not records)
        # The Tab key reaches the new cards in the place of their section.
        self._show_sections()
        if place is not None and self.record_cards:
            card = self.record_cards[min(place, len(self.record_cards) - 1)]
            # Qt would only show it later, and give it the keyboard then.
            card.show()
            card.setFocus()

    def _write(self, write: Callable[[str], object], key: str) -> None:
        """Write a text now, and again whenever the language changes."""
        self._writes.append(lambda: write(STRINGS[key]))
        write(STRINGS[key])

    def _name(self, button: QWidget, key: str) -> None:
        """Say what a button that only shows an icon is for."""
        self._write(button.setToolTip, key)
        self._write(button.setAccessibleName, key)

    def retranslate(self) -> None:
        """Write the texts of the panel itself again, in the language that
        the texts are in now. The others are written by what gives them."""
        for write in self._writes:
            write()
        for grip in self.grips.values():
            grip.write()
        # Its titles are as wide as they are written now.
        self._place_option_titles()
        self.set_pinned(self.pin_button.isChecked())

    def set_pinned(self, pinned: bool) -> None:
        """Show whether the panel stays expanded when the pointer leaves it."""
        self.pin_button.setChecked(pinned)
        # What a click on it does.
        text = STRINGS["panel.collapse" if pinned else "panel.pin"]
        self.pin_button.setToolTip(text)
        self.pin_button.setAccessibleName(text)

    def _header(self) -> QHBoxLayout:
        self.pin_button = ToggleIconButton(LookIcon("PIN"))
        self.menu_button = IconButton(LookIcon("MORE"))
        # Like the window, which is expanded at first.
        self.set_pinned(True)
        row = QHBoxLayout()
        self.title = _kind(_body(STRINGS["app.name"]), "title")
        row.addWidget(self.title)
        row.addStretch()
        row.addWidget(self.pin_button)
        row.addWidget(self.menu_button)
        return row

    def _auto_card(self) -> QWidget:
        self.auto_card, layout = _card(spacing=6)
        self.auto_time = _kind(_mono(ZERO_TIME, 25), "time")
        self.auto_status = _status(STRINGS["auto.inactive"], BalancedLabel)
        row = TimeRow(self.auto_time)
        self._time_rows = [row]
        self._write(row.set_title, "timing.automatic")
        layout.addLayout(row)
        self.auto_finish_button = _icon_button()
        self.auto_finish_button.set_icon(LookIcon("SAVE"))
        # Undo is not under Reset, so a double click cannot undo.
        self.auto_undo_button = _icon_button()
        self.auto_undo_button.set_icon(LookIcon("RETURN"))
        self.auto_undo_button.hide()
        self.auto_reset_button = _reset_button()
        self._name(self.auto_finish_button, "timer.finish")
        self._name(self.auto_undo_button, "timer.undo")
        self._name(self.auto_reset_button, "timer.reset")
        # They are rarely needed, so they share the row of the status.
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.auto_status, 1)
        for button in (
            self.auto_finish_button,
            self.auto_undo_button,
            self.auto_reset_button,
        ):
            row.addWidget(button)
        layout.addLayout(row)
        self._auto_row = row
        self._auto_buttons = (
            self.auto_finish_button,
            self.auto_undo_button,
            self.auto_reset_button,
        )
        return self.auto_card

    def _manual_card(self) -> QWidget:
        self.manual_card, layout = _card(spacing=6)
        self.time = _kind(_mono(ZERO_TIME, 25), "time")
        # Nothing is said before it starts. Without ever having had a text, it
        # would not be as high as a line, and the first text would move what
        # is below it.
        self.status = _status(" ", BalancedLabel)
        self.status.setText("")
        row = TimeRow(self.time)
        self._time_rows.append(row)
        self._write(row.set_title, "timing.manual")
        layout.addLayout(row)
        layout.addWidget(self.status)

        # What it says depends on the time, like the statuses.
        play = LookIcon("PLAY")
        self.start_button = AccentButton(STRINGS["timer.start"], icon=play)
        self.finish_button = Button(icon=LookIcon("SAVE"))
        self.undo_button = Button(icon=LookIcon("RETURN"))
        self.reset_button = _reset_button()
        self._write(self.finish_button.setText, "timer.finish")
        self._write(self.undo_button.setText, "timer.undo")
        self._name(self.reset_button, "timer.reset")
        row = QHBoxLayout()
        row.setSpacing(6)
        self._text_buttons = (self.start_button, self.finish_button, self.undo_button)
        for button in self._text_buttons:
            row.addWidget(button, 1)
        self.undo_button.hide()
        row.addWidget(self.reset_button)
        layout.addLayout(row)
        return self.manual_card

    def _picker_card(self) -> QWidget:
        self._options_card = Block(QVBoxLayout, 4)
        layout = self._options_card.layout()
        self.category_buttons: list[OptionButton] = []
        self.step_buttons: list[OptionButton] = []
        self._option_rows = []
        # Each title with its names, see _place_option_titles().
        self._option_boxes: list[QBoxLayout] = []
        for key, buttons in (
            ("picker.category", self.category_buttons),
            ("picker.step", self.step_buttons),
        ):
            title = _caption("")
            self._write(title.setText, key)
            flow = FlowLayout()
            flow.setContentsMargins(0, 0, 0, 0)
            box = QBoxLayout(QBoxLayout.Direction.TopToBottom)
            # At the top: before its names, beside the first line of them.
            box.addWidget(title, 0, Qt.AlignmentFlag.AlignTop)
            box.addLayout(flow, 1)
            layout.addLayout(box)
            self._option_boxes.append(box)
            self._option_rows.append((title, flow, buttons))
        return self._options_card

    def _totals(self) -> QWidget:
        def add_half(key: str, **values: str) -> tuple[StrongBodyLabel, QVBoxLayout]:
            half = QWidget()
            layout = QVBoxLayout(half)
            layout.setContentsMargins(0, 0, 0, 0)
            self._halves.append(layout)
            value = _kind(_mono(format_minutes(0), 14), "total")
            title = _caption("")
            self._write(lambda text: title.setText(text.format(**values)), key)
            layout.addWidget(title)
            layout.addWidget(value)
            row.addWidget(half, 1)
            return value, layout

        # One card, like the other sections, with a line between its halves.
        # Without the line, the halves are further apart.
        self.totals = Block(QHBoxLayout, 12, 20)
        row = self.totals.layout()
        # Each with its title, its total, and something about it.
        self._halves: list[QVBoxLayout] = []
        goal = format_minutes(DEFAULT_GOAL_MINUTES * 60_000)
        self.today, today_layout = add_half("stats.today", goal=goal)
        self.goal_progress = GoalBar()
        self.goal_progress.setRange(0, DEFAULT_GOAL_MINUTES)
        today_layout.addWidget(self.goal_progress)
        today_layout.addStretch()
        self._between = Separator(Qt.Orientation.Vertical)
        row.addWidget(self._between)

        self.week, week_layout = add_half("stats.week")
        self.week_count = _caption(STRINGS["stats.week_count"].format(count=0))
        week_layout.addWidget(self.week_count)
        week_layout.addStretch()
        return self.totals

    def _records(self) -> QWidget:
        self.record_cards: list[RecordCard] = []
        self.empty_state = QWidget()
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(0, 2, 0, 2)
        empty_layout.setSpacing(2)
        empty = _body("")
        self._write(empty.setText, "records.empty")
        empty_layout.addWidget(empty, alignment=CENTER)

        # The cards of the records are in it. In the own look, they have
        # room at their sides, which is then not that of the block.
        left, top, right, bottom = BLOCK_MARGINS
        margins = (left - RECORD_ROOM, top, right - RECORD_ROOM, bottom)
        self.records = Block(QVBoxLayout, 4, BLOCK_SPACING, margins)
        self._records_layout = self.records.layout()
        title = self._records_title = _caption("")
        self._write(title.setText, "records.title")
        self._records_layout.addWidget(title)
        self._records_layout.addWidget(self.empty_state)
        return self.records
