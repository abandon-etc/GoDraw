"""Where the time, category and step of a saved record are changed, or those
of a new one are given, or the category and step of several records (F5, F16,
F17)."""

from itertools import pairwise

from PySide6.QtCore import QDate, QDateTime, QPoint, QRectF, Qt, QTime, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QDateEdit,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from godraw.buttons import AccentButton, Button
from godraw.clicks import ClickFilter
from godraw.fields import SpinField
from godraw.flow import FlowLayout
from godraw.days import day_of, day_start
from godraw.labels import CaptionLabel, StrongBodyLabel
from godraw.options import Options
from godraw.record_text import format_time, locale, source_text, times_text
from godraw.records import Record, days_of_time, local_ms
from godraw.scrolling import ScrollArea
from godraw.strings import STRINGS
from godraw.theme import (
    ERROR_TEXT,
    HINT_TEXT,
    OWN_POPUP_RADIUS,
    block,
    ink,
    is_dark,
    own,
)
from godraw.views import OptionButton, place_options, remove_widgets

# Like a flyout of WinUI: FlyoutContentPadding, OverlayCornerRadius and
# SurfaceStrokeColorFlyout. Its background is acrylic, and this one is plain.
PADDING = 16, 15, 16, 17
RADIUS = 8
BORDER = QColor(0, 0, 0, 0x0F), QColor(0, 0, 0, 0x33)
BACKGROUND = QColor("#f9f9f9"), QColor("#2c2c2c")
WIDTH = 330
# Between the title of a row of names and the names below it.
TITLE_GAP = 6
# Between the start and the duration, like between the buttons below.
FIELD_GAP = 8
# The days of times that can be saved, see days_of_time(), in any time zone.
FIRST_DAY = QDate(1970, 1, 2)
LAST_DAY = QDate(2999, 12, 30)
# The longest duration that its field can show.
LONGEST_MINUTES = 23 * 60 + 59
MIDNIGHT = QTime(0, 0)


class DateField(SpinField, QDateEdit):
    pass


class TimeField(SpinField, QTimeEdit):
    pass


def first_times(record: Record) -> tuple[QDate, QTime, QTime]:
    """Return the day, start and duration of a record, in whole minutes, as
    far as the fields can show them."""
    start = QDateTime.fromMSecsSinceEpoch(record.started_at)
    minutes = min(max(record.duration_ms // 60_000, 0), LONGEST_MINUTES)
    at = start.time()
    return start.date(), QTime(at.hour(), at.minute()), minutes_time(minutes)


def new_times(now: int) -> tuple[QDate, QTime, QTime]:
    """Return the day, start and duration of a new record: the hour until
    now, in whole minutes, but not before the day began."""
    end = QDateTime.fromMSecsSinceEpoch(now)
    end.setTime(QTime(end.time().hour(), end.time().minute()))
    start = end.addSecs(-3600)
    day = day_of(now)
    began = QDateTime(QDate(day.year, day.month, day.day), QTime(day_start(), 0))
    start = max(start, began)
    # Right when it began, the hour after it.
    minutes = start.secsTo(end) // 60 or 60
    return start.date(), start.time(), minutes_time(minutes)


def minutes_time(minutes: int) -> QTime:
    return QTime(minutes // 60, minutes % 60)


def _caption(text: str = "") -> CaptionLabel:
    label = CaptionLabel(text)
    label.setTextColor(*HINT_TEXT)
    return label


class RecordEditor(QWidget):
    """Offers the day, start and duration of the record, and the categories
    and steps like the floating window.

    The times of the record are shown in whole minutes. Each that the user
    does not change stays exactly as it was. The end is the start plus the
    duration, and is shown below them. While neither changed, it is the end
    of the record itself, which is later if it was paused. If the time would
    not end on the day that it starts, or has no duration, the editor says
    that instead, and it cannot be saved.

    The category and step of the record are selected at first. They are
    offered even if they are no options any more, so that they can be kept.
    Another category only shows its own steps, and deselects a step that it
    does not have.

    Without a record, it is for a new one. That is the hour until now, at
    first, but not before the day began, without a category and step.

    With selected records instead, it is for all of them at once. Then it
    only offers the categories of the options, without any selected, and
    each record keeps its own times. A row that the user did not click, or
    deselected again, is not changed: each record keeps its own category or
    step. Until a row changes something, it cannot be saved. Without a
    category, also when cleared, the steps are those that the categories of
    all records have, in the order of the first. Another category deselects
    a step that it does not have, which then is not changed either. A
    button for clearing deselects both rows and saves no category and no
    step for all, which a text below the rows says, until a button is
    clicked: then only its row changes.

    saved has the category and step when the user saves, empty for none or
    None if each record keeps its own, and the start and duration in
    milliseconds, each None if the record keeps its own. A new record has
    both, and several records neither. closed follows it. If the user
    cancels, also with the Escape key, there is only closed.

    If it is deletable and has a record, it also has a button for deleting
    the record. That only emits delete_requested, and the editor stays as it
    is. Whoever keeps it open afterwards can let it say why saving or
    deleting failed, see show_problem().

    It is as high as all of it needs, unless limit_height() allows less.
    Then all but the buttons at the bottom and the problem above them
    scrolls.
    """

    saved = Signal(object, object, object, object)
    closed = Signal()
    delete_requested = Signal()

    def __init__(
        self,
        record: Record | None,
        options: Options,
        accent: QColor,
        clicks: ClickFilter,
        parent: QWidget | None = None,
        deletable: bool = False,
        now: int | None = None,
        selected: list[Record] | None = None,
    ):
        super().__init__(parent)
        self.record = record
        self._selected = selected or []
        self.count = count = len(self._selected)
        self._options = options
        self._accent = accent
        self._clicks = clicks
        # Those of the record, which are always offered.
        self._own = (record.category, record.step) if record else ("", "")
        # The category and step that are selected, or for several records,
        # None for each that is not changed.
        self.choice = [None, None] if count else list(self._own)
        # How high it may be, if that is limited.
        self._limit: int | None = None
        self.setFixedWidth(WIDTH)
        if count:
            title = STRINGS["records.change_all_title"].format(count=count)
            details = ""
        elif record:
            title = STRINGS["records.edit"]
            details = STRINGS["records.edit_details"].format(
                times=times_text(record),
                source=source_text(record),
                duration=format_time(record.duration_ms),
            )
        else:
            title, details = STRINGS["records.new_title"], STRINGS["records.new_details"]
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(StrongBodyLabel(title))
        if details:
            column.addWidget(_caption(details))
        column.addSpacing(6)
        # Several records keep their own times, so there are no fields.
        self.date_field = self.start_field = self.duration_field = None
        self.end: CaptionLabel | None = None
        if not count:
            column.addLayout(self._time_fields(record, now))
        self.category_buttons: list[OptionButton] = []
        self.step_buttons: list[OptionButton] = []
        self._rows = []
        # Each title with its names, see place_options().
        self._boxes: list[QBoxLayout] = []
        for key, buttons in (
            ("picker.category", self.category_buttons),
            ("picker.step", self.step_buttons),
        ):
            caption = _caption(STRINGS[key])
            flow = FlowLayout()
            flow.setContentsMargins(0, 0, 0, 0)
            box = QBoxLayout(QBoxLayout.Direction.TopToBottom)
            # At the top: before its names in the own look, beside the first
            # line of them.
            box.addWidget(caption, 0, Qt.AlignmentFlag.AlignTop)
            box.addLayout(flow, 1)
            column.addLayout(box)
            self._boxes.append(box)
            self._rows.append((caption, flow, buttons))
        # For several records, only while both rows are cleared.
        self.cleared: CaptionLabel | None = None
        if count:
            self.cleared = _caption(STRINGS["records.change_all_cleared"])
            self.cleared.hide()
            column.addWidget(self.cleared)
        # The names that the buttons of each row are for, once they are made.
        self._shown: list[list[str] | None] = [None, None]
        self.scroll = ScrollArea(self)
        self.scroll.setWidget(content)
        self.save_button = AccentButton(STRINGS["options.save"])
        self.save_button.set_accent(accent)
        self.save_button.clicked.connect(self._save)
        self.cancel_button = Button(STRINGS["options.cancel"])
        self.cancel_button.clicked.connect(self.closed)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.delete_button: Button | None = None
        self.clear_button: Button | None = None
        if deletable and record:
            self.delete_button = Button(STRINGS["options.delete"])
            self.delete_button.clicked.connect(self.delete_requested)
        elif count:
            self.clear_button = Button(STRINGS["records.clear"])
            self.clear_button.clicked.connect(self._clear)
        for button in filter(None, [self.delete_button, self.clear_button]):
            button.installEventFilter(clicks)
            # At the start of the line, away from saving and cancelling.
            line.addWidget(button)
        line.addStretch(1)
        for button in (self.save_button, self.cancel_button):
            button.installEventFilter(clicks)
            line.addWidget(button)
        # Why the record was not saved or deleted, see show_problem().
        self.problem = _caption()
        self.problem.setTextColor(*ERROR_TEXT)
        self.problem.setWordWrap(True)
        self.problem.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PADDING)
        layout.setSpacing(6)
        layout.addWidget(self.scroll)
        layout.addWidget(self.problem)
        layout.addSpacing(10)
        layout.addLayout(line)
        # What it needs besides what scrolls, and besides the problem.
        self.scroll.setFixedHeight(0)
        self._rest = layout.totalSizeHint().height()
        self._check()
        for row in range(2):
            self._show(row)

    def _time_fields(self, record: Record | None, now: int | None) -> QGridLayout:
        """Make the fields for the day, start and duration, each below its
        title, and the text below them."""
        self.date_field = DateField()
        # Otherwise, the months would have the names that Windows uses.
        self.date_field.setLocale(locale())
        self.date_field.setDisplayFormat(STRINGS["records.date_format"])
        self.date_field.setDateRange(FIRST_DAY, LAST_DAY)
        self.start_field = TimeField()
        self.start_field.setDisplayFormat("HH:mm")
        self.duration_field = TimeField()
        self.duration_field.setDisplayFormat("H:mm")
        if now is None:
            now = QDateTime.currentMSecsSinceEpoch()
        day, start, duration = first_times(record) if record else new_times(now)
        self.date_field.setDate(day)
        self.start_field.setTime(start)
        self.duration_field.setTime(duration)
        # As the fields show them, which have limits.
        self._first = self._fields()
        self.end = _caption()
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FIELD_GAP)
        grid.setVerticalSpacing(6)
        for column in range(2):
            grid.setColumnStretch(column, 1)
        places = (0, 0, 1, 2), (2, 0, 1, 1), (2, 1, 1, 1)
        for field, key, (row, column, _, span) in zip(
            self._field_list(), ("date", "start", "duration"), places
        ):
            name = STRINGS[f"records.{key}"]
            field.setAccessibleName(name)
            # Qt would leave room for more than their texts, and on Windows,
            # two side by side would need more than the editor has. So the
            # columns share what it has.
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            grid.addWidget(_caption(name), row, column, 1, span)
            grid.addWidget(field, row + 1, column, 1, span)
            field.dateTimeChanged.connect(self._check)
        grid.addWidget(self.end, 4, 0, 1, 2)
        return grid

    def _field_list(self) -> list[QWidget]:
        """Return the fields for the time, if there are any."""
        fields = self.date_field, self.start_field, self.duration_field
        return [field for field in fields if field]

    def _fields(self) -> tuple[QDate, QTime, QTime]:
        """Return the day, start and duration that the fields show."""
        return (
            self.date_field.date(),
            self.start_field.time(),
            self.duration_field.time(),
        )

    def limit_height(self, limit: int) -> None:
        """Be at most this high, and scroll if it needs more."""
        self._limit = limit
        self._fit()

    def focus_start(self) -> None:
        """Give the keyboard to what is selected, or else to the first
        button, or for a new record to its first field, and show it."""
        widget = self.date_field
        if self.record or self.count:
            buttons = self.category_buttons + self.step_buttons
            selected = [button for button in buttons if button.isChecked()]
            widget = (selected or buttons or [self.clear_button or self.save_button])[0]
        # Its place is only known once it is laid out.
        for layout in (self.layout(), self.scroll.widget().layout()):
            layout.activate()
        widget.setFocus()
        self._reveal(widget)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Not for what it is in: a click beside its buttons does nothing.
        event.accept()

    def focusNextPrevChild(self, next: bool) -> bool:
        # Around, so that the keyboard does not leave it while it is open.
        order = [widget for widget in self._order() if widget.isEnabled()]
        focused = QApplication.focusWidget()
        index = order.index(focused) if focused in order else -next
        widget = order[(index + (1 if next else -1)) % len(order)]
        widget.setFocus(
            Qt.FocusReason.TabFocusReason if next else Qt.FocusReason.BacktabFocusReason
        )
        self._reveal(widget)
        return True

    def _reveal(self, widget: QWidget) -> None:
        """Scroll to the widget, if it is in what scrolls."""
        content = self.scroll.widget()
        if content.isAncestorOf(widget):
            self.scroll.ensureWidgetVisible(widget)
            # For a field, Qt only makes sure that its text can be seen. This
            # shows from a point minus a margin to just before it plus that.
            at = widget.mapTo(content, QPoint())
            width, height = widget.width(), widget.height()
            self.scroll.ensureVisible(
                at.x() + width // 2,
                at.y() + height // 2,
                (width + 1) // 2,
                (height + 1) // 2,
            )

    def _order(self) -> list[QWidget]:
        """Return the fields and buttons in the order of the Tab key."""
        return [
            *self._field_list(),
            *self.category_buttons,
            *self.step_buttons,
            *filter(None, [self.delete_button, self.clear_button]),
            self.save_button,
            self.cancel_button,
        ]

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = is_dark()
        # In the own look, a block with a faint line, which shows where it
        # ends over other blocks.
        painter.setPen(ink(dark, 12) if own() else BORDER[dark])
        painter.setBrush(block(dark, 0) if own() else BACKGROUND[dark])
        radius = OWN_POPUP_RADIUS if own() else RADIUS
        # In the middle of the pixels at the edge, so that the line is sharp.
        edge = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(edge, radius, radius)

    def _names(self, row: int) -> list[str]:
        (category, step), options = self._own, self._options
        # Its step only for its category. Another one never had it.
        with_step = self.choice[0] == category
        own = (category, step if with_step else "")[row]
        if row == 0:
            names = list(options.categories)
        elif self.count and not self.choice[0]:
            # Also when cleared: a click on a step does not keep that.
            names = self._shared_steps()
        else:
            names = options.steps_for(self.choice[0])
        return [*names, own] if own and own not in names else [*names]

    def _shared_steps(self) -> list[str]:
        """Return the steps that the categories of all selected records have,
        in the order of the first one."""
        categories = dict.fromkeys(record.category for record in self._selected)
        first, *others = map(self._options.steps_for, categories)
        return [step for step in first if all(step in steps for steps in others)]

    def _show(self, row: int) -> None:
        """Show the buttons of the first or second row, and what is selected."""
        caption, flow, buttons = self._rows[row]
        names = self._names(row)
        if self.choice[row] and self.choice[row] not in names:
            # For several records, each keeps its own then.
            self.choice[row] = None if self.count else ""
        if names != self._shown[row]:
            self._shown[row] = names
            remove_widgets(flow, buttons)
            content = self.scroll.widget()
            buttons[:] = [OptionButton(name, self._accent, content) for name in names]
            for name, button in zip(names, buttons):
                button.installEventFilter(self._clicks)
                button.clicked.connect(lambda _=False, name=name: self._select(row, name))
                flow.addWidget(button)
                # Otherwise, the layout would only show it, and make room for
                # it, after something may have been painted.
                button.show()
            caption.setVisible(bool(names))
            # The titles of both rows are as wide as the widest that is shown.
            place_options(self._rows, self._boxes, TITLE_GAP)
            for first, second in pairwise(self._order()):
                QWidget.setTabOrder(first, second)
            # The rows can need more or fewer lines now.
            self._fit()
        for name, button in zip(names, buttons):
            button.setChecked(name == self.choice[row])

    def _fit(self) -> None:
        """Be as high as all of it needs, or as high as it may be."""
        column = self.scroll.widget().layout()
        # Texts can have changed while it was hidden, which Qt only takes
        # into account once it lays it out again.
        column.activate()
        # Qt would work out the height for another width.
        width = WIDTH - PADDING[0] - PADDING[2]
        needed = column.totalHeightForWidth(width)
        rest = self._rest
        if not self.problem.isHidden():
            # With the space above it.
            rest += self.problem.heightForWidth(width) + self.layout().spacing()
        height = needed + rest
        if self._limit is not None:
            height = min(height, self._limit)
        self.scroll.setFixedHeight(max(height - rest, 0))
        self.setFixedHeight(height)

    def show_problem(self, title: str, hint: str) -> None:
        """Say why the record was not saved or deleted, above the buttons,
        where it can always be seen, or nothing if both are empty. Some
        problems have no title."""
        text = "\n".join(filter(None, (title, hint)))
        self.problem.setText(text)
        self.problem.setVisible(bool(text))
        self._fit()

    def _select(self, row: int, name: str) -> None:
        """Select only this one in its row, or none if it already was."""
        if self.count:
            # Clearing ends, and the other row then looks like one that was
            # not clicked, so it changes nothing either.
            self.choice = [None if text == "" else text for text in self.choice]
        if self.choice[row] != name:
            self.choice[row] = name
        else:
            self.choice[row] = None if self.count else ""
        # The steps can be those of another category now.
        for changed in range(row, 2):
            self._show(changed)
        self._check()

    def _clear(self) -> None:
        """Deselect both rows, so that the records get no category and step."""
        self.choice = ["", ""]
        for row in range(2):
            self._show(row)
        self._check()

    def _given(self) -> tuple[int | None, int | None]:
        """Return the start and duration of the fields in milliseconds, or
        None for each that still is what it was at first, so that the record
        keeps its own exactly. For a new record, there are always both.

        Raises ValueError if the day does not have the time, see local_ms().
        """
        if self.count:
            # Each record keeps its own.
            return None, None
        day, start, duration = fields = self._fields()
        new = self.record is None
        given = [None, None]
        if new or fields[:2] != self._first[:2]:
            given[0] = local_ms(day.toPython(), start.toPython())
        if new or duration != self._first[2]:
            given[1] = MIDNIGHT.msecsTo(duration)
        return given[0], given[1]

    def _end(self) -> tuple[str, str]:
        """Return when the time that would be saved ends and which of the
        texts says so, or else an empty text and why it cannot be saved."""
        record = self.record
        try:
            start, duration = self._given()
        except ValueError:
            return "", "end_invalid"
        if start is None and duration is None:
            # Not the start and the duration, which leave out pauses. It
            # stays one record.
            start, last, later = record.started_at, record.ended_at, False
        else:
            start = record.started_at if start is None else start
            duration = record.duration_ms if duration is None else duration
            if duration <= 0:
                return "", "end_zero"
            try:
                later = bool(days_of_time(start, duration)[1:])
            except ValueError:
                return "", "end_invalid"
            last = start + duration
        end = QDateTime.fromMSecsSinceEpoch(last).time()
        # Until midnight, it ends on the date that it began.
        next_date = (
            QDateTime.fromMSecsSinceEpoch(last - 1).date()
            > QDateTime.fromMSecsSinceEpoch(start).date()
        )
        text = "24:00" if end == MIDNIGHT else end.toString("HH:mm")
        if later:
            # Then each day gets a record of its own.
            return text, "end_next_day" if next_date else "end_split"
        return text, "end_next_date" if next_date else "end"

    def _check(self) -> None:
        """Show when the time ends, or why it cannot be saved, and let it be
        saved only if it can."""
        if self.count:
            # Without times, it can be saved once something would change.
            self.save_button.setEnabled(self.choice != [None, None])
            cleared = self.choice == ["", ""]
            if self.cleared.isHidden() == cleared:
                self.cleared.setVisible(cleared)
                self._fit()
            return
        end, key = self._end()
        self.end.setText(STRINGS[f"records.{key}"].format(time=end))
        self.end.setTextColor(*(HINT_TEXT if end else ERROR_TEXT))
        self.save_button.setEnabled(bool(end))

    def _save(self) -> None:
        # The time zone can have changed since the time was checked.
        self._check()
        if self.save_button.isEnabled():
            self.saved.emit(*self.choice, *self._given())
            self.closed.emit()
