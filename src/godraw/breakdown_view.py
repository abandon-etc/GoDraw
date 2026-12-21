"""Shows the time of each category and step of some days (F5)."""

from itertools import pairwise
from math import ceil

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QEnterEvent, QFontMetricsF, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from godraw.breakdown import Part, Span, breakdown
from godraw.controls import BlockCard, Segments
from godraw.labels import BodyLabel, CaptionLabel, StrongBodyLabel
from godraw.strings import STRINGS
from godraw.icons import IconView, LookIcon
from godraw.theme import (
    HINT_TEXT,
    PROGRESS,
    is_dark,
    make_font,
    secondary_colors,
    set_font,
)
from godraw.views import ElidedLabel, format_minutes, remove_widgets

# ListViewItemMinHeight of WinUI is 40, and 32 where there is little room.
ROW_HEIGHT = 32
STEP_HEIGHT = 28
# Between the edge of a row and its texts, and between its parts.
PADDING, GAP = 8, 10
ARROW = 12
# A name is at most this wide, and shortened if it is longer.
MAX_NAME = 160
PERCENT_WIDTH = 36
# How high the bar of a category and of a step is.
BAR, STEP_BAR = 6, 4
# How much of the color the bar of a step has.
STEP_ALPHA = 150
# What is not filled, by darkness.
TRACK = {False: QColor(0, 0, 0, 20), True: QColor(255, 255, 255, 24)}
# SubtleFillColorSecondary and SubtleFillColorTertiary of WinUI, by darkness.
HOVERED = {False: QColor(0, 0, 0, 0x09), True: QColor(255, 255, 255, 0x0F)}
PRESSED = {False: QColor(0, 0, 0, 0x06), True: QColor(255, 255, 255, 0x0A)}


def percent_text(time: int, total: int) -> str:
    """Write how much of the total it is. What is there is never 0%."""
    percent = round(100 * time / total)
    if not percent:
        return STRINGS["statistics.little"]
    return STRINGS["statistics.percent"].format(percent=percent)


class ShareBar(QWidget):
    """A bar that is filled as far as the share, from 0 to 1."""

    def __init__(self, share: float, color: QColor, height: int):
        super().__init__()
        self.share, self.color = share, color
        self.setFixedHeight(height)
        self.setMinimumWidth(40)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = self.height() / 2
        painter.setBrush(TRACK[is_dark()])
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        painter.setBrush(self.color)
        # Never shorter than a dot, so that a little time can be seen.
        width = max(self.height(), self.width() * self.share)
        painter.drawRoundedRect(QRectF(0, 0, width, self.height()), radius, radius)


class Line(QWidget):
    """The name of a category or step, its share of the total as a bar, its
    time, and its share in percent.

    Before the name is room for an arrow, which it has if it is told whether
    it is opened. The widths are those of the name and of the time.
    """

    def __init__(
        self,
        name: str,
        time: int,
        total: int,
        widths: tuple[int, int],
        color: QColor,
        step: bool = False,
        opened: bool | None = None,
    ):
        super().__init__()
        self.full_name = name
        self.setFixedHeight(STEP_HEIGHT if step else ROW_HEIGHT)
        self.name = ElidedLabel(name)
        self.name.setFixedWidth(widths[0])
        # As it is, the layout would give it no room.
        self.name.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.bar = ShareBar(time / total, color, STEP_BAR if step else BAR)
        self.time = BodyLabel(format_minutes(time))
        self.percent = CaptionLabel(percent_text(time, total))
        self.percent.setTextColor(*HINT_TEXT)
        self.arrow: IconView | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(PADDING, 0, PADDING, 0)
        layout.setSpacing(GAP)
        if opened is None:
            # The spacing of the layout is not added to this.
            layout.addSpacing(ARROW + GAP)
        else:
            icon = "CHEVRON_DOWN_MED" if opened else "CHEVRON_RIGHT_MED"
            self.arrow = IconView(LookIcon(icon))
            self.arrow.setFixedSize(ARROW, ARROW)
            layout.addWidget(self.arrow)
        layout.addWidget(self.name)
        layout.addWidget(self.bar, 1)
        for label, width in ((self.time, widths[1]), (self.percent, PERCENT_WIDTH)):
            label.setFixedWidth(width)
            label.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            layout.addWidget(label)
        if step:
            for label in (self.name, self.time):
                set_font(label, 13)
                label.setTextColor(*secondary_colors())
        else:
            set_font(self.name, 14)

    def text(self) -> str:
        """Return all of it in words, for screen readers."""
        return STRINGS["statistics.line"].format(
            name=self.full_name,
            time=self.time.text(),
            percent=self.percent.text(),
        )


class Expander(QPushButton):
    """The line of a category with steps. A click shows or hides them."""

    # Of the corners of what is behind it under the pointer, in both
    # looks: ControlCornerRadius of WinUI.
    own_radius = 4

    def __init__(self, category: str, line: Line, opened: bool):
        super().__init__()
        self.category, self.line = category, line
        self.setFixedHeight(line.height())
        # Screen readers say whether it is opened.
        self.setCheckable(True)
        self.setChecked(opened)
        self.setAccessibleName(line.text())
        self._hovered = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(line)

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self._hovered = True
        self.update()

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._hovered = False
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = PRESSED if self.isDown() else HOVERED if self._hovered else None
        if colors:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colors[is_dark()])
            painter.drawRoundedRect(self.rect(), self.own_radius, self.own_radius)


class BreakdownView(QWidget):
    """A title, a choice of the days, and a card with the total time and a
    line for each category, the longest first.

    A click on a category with steps shows them below it, and another one
    hides them again. This is kept when the days or the times change.
    """

    # Another choice of days was made, and other times are needed.
    span_changed = Signal()

    def __init__(self):
        super().__init__()
        self._accent = QColor()
        # The days and the times that are shown, once there are any.
        self._shown: tuple[Span, dict[tuple[str, str], int]] | None = None
        # The categories whose steps are shown.
        self._opened: set[str] = set()
        # What is in the card below the total: lines, or buttons with one.
        self._widgets: list[QWidget] = []
        self.lines: list[Line] = []
        self.expanders: list[Expander] = []
        self.title = StrongBodyLabel(STRINGS["statistics.title"])
        self.spans = Segments()
        for span in Span:
            self.spans.addItem(span, STRINGS[f"statistics.{span}"])
        self.spans.setCurrentItem(Span.WEEK)
        self.spans.currentItemChanged.connect(lambda: self.span_changed.emit())
        self.summary = CaptionLabel()
        self.summary.setTextColor(*HINT_TEXT)
        self.summary.setContentsMargins(PADDING, 0, PADDING, 4)
        self.card = BlockCard()
        self._rows = QVBoxLayout(self.card)
        self._rows.setContentsMargins(8, 12, 8, 10)
        self._rows.setSpacing(0)
        self._rows.addWidget(self.summary)
        head = QHBoxLayout()
        head.addWidget(self.title)
        head.addStretch(1)
        # As high as it needs, and no higher, also while other lines are
        # made after a choice and the view is higher than they need for a
        # moment.
        head.addWidget(self.spans, 0, Qt.AlignmentFlag.AlignVCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(head)
        layout.addWidget(self.card)

    @property
    def span(self) -> Span:
        """The days that are chosen."""
        return Span(self.spans.currentRouteKey())

    def set_accent(self, accent: QColor) -> None:
        """Use this color for the bars and for the choice."""
        self._accent = accent
        self.spans.setIndicatorColor(accent, accent)
        self._build()

    def show_sums(self, sums: dict[tuple[str, str], int] | None) -> None:
        """Show the time of each category and step of the chosen days, see
        RecordStore.load_sums(), or None if it cannot be read.

        Then what is shown stays if it is of these days, and else nothing is
        shown. Nothing is made again if all is the same as before.
        """
        shown = self._shown if sums is None else (self.span, dict(sums))
        if shown and shown[0] != self.span:
            shown = None
        if shown != self._shown:
            self._shown = shown
            self._build()

    def _toggle(self, category: str) -> None:
        self._opened ^= {category}
        self._build()

    def _build(self) -> None:
        span, sums = self._shown or (None, {})
        parts = breakdown(sums)
        total = sum(part.time for part in parts)
        key = f"statistics.{span}_total" if parts else f"statistics.{span}_empty"
        text = STRINGS[key].format(time=format_minutes(total)) if span else ""
        self.summary.setText(text)
        # Also while another window is used, which is when most times change.
        focused = self.window().focusWidget()
        focused = focused.category if focused in self.expanders else None
        remove_widgets(self._rows, self._widgets)
        self._widgets, self.lines, self.expanders = [], [], []
        color = self._accent if self._accent.isValid() else PROGRESS[is_dark()]
        step_color = QColor(color)
        step_color.setAlpha(STEP_ALPHA)
        # Only the time without a step is nothing to show below a category.
        steps = [
            part.steps if any(name for name, _ in part.steps) else () for part in parts
        ]
        names = [part_name(part) for part in parts]
        no_step = STRINGS["statistics.no_step"]
        names += [name or no_step for lines in steps for name, _ in lines]
        times = [part.time for part in parts]
        times += [time for lines in steps for _, time in lines]
        # Of all lines, also of those that are not shown, so that nothing
        # moves when they are. Categories have the largest font. On a scaled
        # screen, texts are a little wider than their width in whole pixels,
        # and a name that is would be shortened.
        metrics = QFontMetricsF(make_font(14))
        texts = [format_minutes(time) for time in times]
        widths = (
            min(MAX_NAME, max((_width(metrics, name) for name in names), default=0)),
            max((_width(metrics, text) for text in texts), default=0),
        )
        for part, lines in zip(parts, steps):
            opened = part.category in self._opened if lines else None
            line = Line(part_name(part), part.time, total, widths, color, opened=opened)
            self.lines.append(line)
            if not lines:
                self._add(line)
                continue
            button = Expander(part.category, line, opened)
            button.clicked.connect(lambda _, name=part.category: self._toggle(name))
            self.expanders.append(button)
            self._add(button)
            if part.category == focused:
                # It can only have the focus once it is shown.
                button.show()
                button.setFocus()
            for name, time in lines if opened else ():
                name = name or STRINGS["statistics.no_step"]
                line = Line(name, time, total, widths, step_color, step=True)
                self.lines.append(line)
                self._add(line)
        # Qt has new buttons after everything else of the window.
        for first, second in pairwise(self.tab_stops()):
            QWidget.setTabOrder(first, second)

    def _add(self, widget: QWidget) -> None:
        self._widgets.append(widget)
        self._rows.addWidget(widget)

    def tab_stops(self) -> list[QWidget]:
        """Return what the Tab key goes through, in this order."""
        return [*self.spans.items.values(), *self.expanders]


def _width(metrics: QFontMetricsF, text: str) -> int:
    return ceil(metrics.horizontalAdvance(text))


def part_name(part: Part) -> str:
    """Return the name of a category in the statistics."""
    if part.category is None:
        return STRINGS["records.nothing"]
    return part.category or STRINGS["statistics.no_category"]
