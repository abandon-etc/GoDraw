"""The page of the main window that lists the saved records (F5)."""

import sqlite3
from collections.abc import Callable
from datetime import date
from difflib import SequenceMatcher

from itertools import pairwise
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QHideEvent,
    QKeyEvent,
    QMouseEvent,
    QPaintEvent,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget
from godraw.breakdown import Part, Span
from godraw.breakdown_view import BreakdownView
from godraw.buttons import Button, IconButton
from godraw.clicks import ClickFilter
from godraw.controls import (
    ROW_RADIUS,
    BlockCard,
    ErrorBar,
    LookCheckBox,
    ScrollPage,
    SuccessBar,
)
from godraw.icons import LookIcon
from godraw.export import Kind
from godraw.file_dialog import FileDialog
from godraw.heat_view import HeatView
from godraw.heatmap import Day
from godraw.labels import BodyLabel, StrongBodyLabel
from godraw.menus import Menu, MenuButton
from godraw.question import ask
from godraw.record_actions import ask_to_delete, try_on_record
from godraw.record_editor import RecordEditor
from godraw.record_text import day_text, source_text, times_text, title_text
from godraw.records import Record, RecordChangedError
from godraw.session import UnsavedSessionError
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.theme import HINT_TEXT, page_layout, scaled_digits, set_font, written
from godraw.timer_controller import format_time
from godraw.views import ElidedLabel, TimeLabel, remove_widgets

# How many records are shown at first, and how many more each time.
STEP = 100
# Between the editor and its row, and at least between it and the edges.
EDITOR_GAP = 4
EDITOR_MARGIN = 8
PRESSES = QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick
# What can keep a record from being changed, deleted with "delete_" before it,
# or added with "add_" before it, and the selected records from being changed
# with "change_all_" before it, or deleted with "delete_all_" before it. Each
# has a hint, and most have a title.
PROBLEMS = (
    "unsaved",
    "changed",
    "not_saved",
    "conflict",
    "invalid",
    "delete_unsaved",
    "delete_changed",
    "delete_not_saved",
    "add_not_saved",
    "change_all_changed",
    "change_all_unsaved",
    "change_all_not_saved",
    "delete_all_changed",
    "delete_all_unsaved",
    "delete_all_not_saved",
)
# What can be exported, in the order of the menu.
KINDS = Kind.TABLE, Kind.FILE
# Saves a record with these category, step, start and duration, see _save().
Edit = Callable[[Record, str, str, int | None, int | None], object]
# Saves this category and step for all of the records, each None for what each
# keeps, see _change_selected().
ChangeAll = Callable[[list[Record], str | None, str | None], object]


def times_width(metrics: QFontMetrics) -> int:
    """Return how wide the times of any record can be in a font: as wide as
    its widest digit makes them, which is not 0 in every font."""
    text = STRINGS["records.times"]
    # Whole times: the widths of single digits are rounded.
    times = (f"{digit}{digit}:{digit}{digit}" for digit in "0123456789")
    return max(
        metrics.horizontalAdvance(text.format(start=time, end=time)) for time in times
    )


def _secondary(text: str) -> BodyLabel:
    # Smaller text in this color would be too faint to read.
    label = BodyLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextColor(*HINT_TEXT)
    return label


class EditButton(IconButton):
    """Opens the editor for its row. It is only seen while the mouse is on the
    row, while it has the focus, and while the editor is open."""

    # Of the corners of what the library fills it with under the pointer,
    # also in the own look.
    own_radius = 5

    def __init__(self, parent: QWidget):
        super().__init__(LookIcon("EDIT"), parent)
        self.setFixedSize(28, 28)
        self.setToolTip(STRINGS["records.change"])
        self.setAccessibleName(STRINGS["records.change"])
        self.revealed = False

    def paintEvent(self, event: QPaintEvent) -> None:
        if self.revealed or self.hasFocus():
            super().paintEvent(event)


class RecordRow(BlockCard):
    """One line with the times, category, step, source and duration of a record.

    If it can be changed, it ends with a button for that, which a right click
    and the menu key click too.

    While records are selected, it starts with a check box instead, which a
    click anywhere on the row clicks too.
    """

    own_radius = ROW_RADIUS

    def __init__(self, record: Record, editable: bool = False):
        super().__init__()
        self.record = record
        self.edit = EditButton(self) if editable else None
        self.selecting = False
        self.check = LookCheckBox(self)
        self.check.setAccessibleName(
            STRINGS["records.check"].format(
                day=day_text(record.day),
                times=times_text(record),
                title=title_text(record),
            )
        )
        self.check.hide()
        self._hovered = self._editing = False
        # The title of its day, if it is the first one of it.
        self.header: ElidedLabel | None = None
        # ControlCornerRadius and ListViewItemMinHeight of WinUI.
        self.setBorderRadius(4)
        self.setFixedHeight(40)
        self.when = _secondary(times_text(record))
        # The same for all times, so that what follows lines up.
        self.when.setFixedWidth(times_width(self.when.fontMetrics()))
        self.title = ElidedLabel(title_text(record))
        set_font(self.title, 14)
        self.source = _secondary(source_text(record))
        self.duration = TimeLabel(format_time(record.duration_ms))
        self.duration.setTextFormat(Qt.TextFormat.PlainText)
        font = self.duration.font()
        # Like the times of the floating window: in the handwriting of the
        # own look, with the same room for every digit, and as large in
        # every language. Otherwise, in a font whose digits are as wide.
        if written():
            font.setPixelSize(scaled_digits(14))
        else:
            font.setFamilies(["Cascadia Mono", "Consolas"])
        self.duration.setFont(font)
        self.duration.set_cells(written())
        line = QHBoxLayout(self)
        line.setContentsMargins(16, 0, 16, 0)
        line.setSpacing(12)
        line.addWidget(self.check)
        line.addWidget(self.when)
        line.addWidget(self.title, 1)
        line.addWidget(self.source)
        line.addWidget(self.duration)
        if self.edit:
            line.setContentsMargins(16, 0, 6, 0)
            line.addWidget(self.edit)
            # Also while it is hidden, so that the duration stays in place.
            policy = self.edit.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            self.edit.setSizePolicy(policy)

    def set_editing(self, editing: bool) -> None:
        """Keep the button visible while the editor of the row is open."""
        self._editing = editing
        self._reveal()

    def set_selecting(self, selecting: bool) -> None:
        """Show the check box instead of the button, or the other way round."""
        self.selecting = selecting
        self.check.setVisible(selecting)
        if self.edit:
            self.edit.setVisible(not selecting)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        left = event.button() == Qt.MouseButton.LeftButton
        if self.selecting and left and self.rect().contains(event.position().toPoint()):
            self.check.click()

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self._hovered = True
        self._reveal()

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._hovered = False
        self._reveal()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if self.edit:
            self.edit.click()
        else:
            super().contextMenuEvent(event)

    def _reveal(self) -> None:
        if self.edit:
            self.edit.revealed = self._hovered or self._editing
            self.edit.update()


class RecordsPage(QWidget):
    """Lists the saved records by day, with the latest first.

    They are read whenever the page is shown, and when it is told that they
    changed. Only the latest are shown at first.

    With something that returns the time of each category and step of some
    days, the statistics are above the list, see BreakdownView. They are
    read together with the records, and when other days are chosen.

    With something that returns the days of the last year in weeks, the heat
    map is between the statistics and the list, see HeatView. It is read
    together with the records too.

    With something that changes the category, step, start and duration of a
    record, each row has a button that opens an editor next to it, with the
    options of the settings. Saving there changes the record, see
    RecordEditor. Anything else closes the editor without that: its other
    button, the Escape key, a click outside of it, which then does nothing
    else, scrolling, and hiding or resizing the page. The editor is never
    higher than the page.

    With something that also deletes a record, the editor has a button for
    that, which asks first. The editor stays open meanwhile. Once the user
    confirms, the record is deleted, also if the editor was closed since.
    Something that says whether this ends the automatic timing that is going
    on lets the question say so.

    With something that adds a record, the title of the list has a button
    that opens the same editor for a new record below it. Saving there adds
    the record.

    With something that exports all records, and the window for choosing a
    folder, the title of the list ends with a button for that. Its menu has
    the kinds of files. Then the user chooses the folder, and a message says
    where the file is, or why there is none, until the page is hidden.

    With something that changes or deletes records, the title of the list
    also has a button for selecting records, like the selection mode of
    lists in Windows. Then each row has a check box, and the title shows how
    many are checked, with buttons for them, instead of its other buttons.
    The editor does not open meanwhile. Its button, the Escape key and hiding
    the page end that, and uncheck all rows, but not minimizing the window.
    Records stay checked when they are read again, as long as they are
    listed.

    With something that changes the category and step of several records at
    once, one of those buttons opens an editor for the checked records below
    it, which only offers categories and steps. Saving there changes all of
    them, or none, and then ends selecting. Each keeps its own category or
    step if that row was not chosen there, see RecordEditor. If none
    changed, the page says why, and they stay checked.

    With something that deletes several records at once, another one of
    those buttons asks before the checked records are deleted. Once the user
    confirms, all of them are deleted, or none, like above.
    """

    def __init__(
        self,
        load: Callable[[int], list[Record]],
        settings: Settings | None = None,
        edit: Edit | None = None,
        sums: Callable[[Span], dict[tuple[str, str], int]] | None = None,
        heat: Callable[[], list[list[Day]]] | None = None,
        export: Callable[[Path, Kind], Path] | None = None,
        file_dialog: FileDialog | None = None,
        delete: Callable[[Record], object] | None = None,
        ends_timing: Callable[[Record], bool] | None = None,
        add: Callable[[str, str, int, int], object] | None = None,
        change_all: ChangeAll | None = None,
        delete_all: Callable[[list[Record]], object] | None = None,
        day_parts: Callable[[date], list[Part]] | None = None,
    ):
        super().__init__()
        self._load = load
        self._settings = settings
        self._edit = edit
        self._sums = sums
        self._heat = heat
        self._export = export
        self._delete = delete
        self._ends_timing = ends_timing
        self._add = add
        self._change_all = change_all
        self._delete_all = delete_all
        # The one of the page for timing, so that only one is open at a time.
        self.file_dialog = file_dialog
        self.statistics = BreakdownView() if sums else None
        self.heat = HeatView(day_parts) if heat else None
        self._accent = QColor()
        self._clicks = ClickFilter(self)
        self.selecting = False
        # What is checked, see selected.
        self._chosen: set[tuple] = set()
        self.select_button = None
        if edit or delete:
            self.select_button = self._button("select")
            self.select_button.clicked.connect(self.start_selecting)
        self.add_button = None
        if add:
            self.add_button = Button(STRINGS["records.new"])
            self.add_button.installEventFilter(self._clicks)
            self.add_button.clicked.connect(self._open_new)
        self.export_menu = self.export_button = None
        if export and file_dialog:
            menu = self.export_menu = Menu(parent=self)
            for kind in KINDS:
                action = QAction(STRINGS[f"records.export_{kind}"], menu)
                action.triggered.connect(lambda _=False, k=kind: self._export_to(k))
                menu.addAction(action)
            self.export_button = MenuButton(STRINGS["records.export"], menu)
            self.export_button.installEventFilter(self._clicks)
        # Instead of those buttons while selecting.
        self.selection_label = self.change_selected_button = None
        self.delete_selected_button = self.done_button = None
        self._selection_bar: list[QWidget] = []
        if self.select_button:
            self.selection_label = BodyLabel()
            if change_all:
                self.change_selected_button = self._button("change_selected")
                self.change_selected_button.clicked.connect(self._open_all)
            if delete_all:
                self.delete_selected_button = self._button("delete_selected")
                self.delete_selected_button.clicked.connect(self._ask_to_delete_all)
            self.done_button = self._button("done")
            self.done_button.clicked.connect(self.stop_selecting)
            bar = (
                self.selection_label,
                self.change_selected_button,
                self.delete_selected_button,
                self.done_button,
            )
            self._selection_bar = [widget for widget in bar if widget]
        self.editor: RecordEditor | None = None
        # Where the row or the button was that the editor was opened for.
        self._anchor = QRect()
        self._opened = QElapsedTimer()
        # Whether a click outside of the editor has not ended yet, and whether
        # it was a right click, which asks for a menu afterwards.
        self._outside = self._menu = False
        self._limit = STEP
        self.rows: list[RecordRow] = []
        self._count()
        self.list = QWidget()
        self._lines = QVBoxLayout(self.list)
        self._lines.setContentsMargins(0, 0, 0, 0)
        self._lines.setSpacing(4)
        self.more = Button(STRINGS["records.more"])
        self.more.clicked.connect(lambda: self.refresh(STEP))
        # Rows come where it was, which count quick clicks.
        self.more.installEventFilter(self._clicks)
        # Below what scrolls, so that they can always be seen.
        self.failed = self._bar("failed")
        self.problems = {name: self._bar(name) for name in PROBLEMS}
        # What the last export did.
        self.exported = self._bar("exported", SuccessBar)
        self.export_failed = self._bar("export_failed")
        self.cannot_choose = self._bar("cannot_choose")
        self._exports = self.exported, self.export_failed, self.cannot_choose
        # It gets the name of the file, which is not HTML.
        self._file = self.exported.findChild(SuccessBar).text
        self._file.setTextFormat(Qt.TextFormat.PlainText)
        bars = (*self.problems.values(), self.failed, *self._exports)
        # Until it is known what there is, or until records are selected.
        for widget in (self.more, *bars, *self._selection_bar):
            widget.hide()

        self.area = ScrollPage()
        column = self.area.column
        column.setSpacing(0)
        if self.statistics:
            self.statistics.span_changed.connect(self.refresh)
        above = [view for view in (self.statistics, self.heat) if view]
        for view in above:
            column.addWidget(view)
            column.addSpacing(24)
        buttons = self._list_buttons()
        if above or buttons:
            # The list is no longer all of the page, or the buttons need a line.
            self.heading = StrongBodyLabel(STRINGS["records.list"])
            head = QHBoxLayout()
            head.setSpacing(8)
            head.addWidget(self.heading)
            if buttons:
                # Only as wide as they need to be, at the end of the line.
                head.addStretch()
            for button in (*buttons, *self._selection_bar):
                head.addWidget(button)
            column.addLayout(head)
            column.addSpacing(12)
        column.addWidget(self.list)
        column.addSpacing(16)
        column.addWidget(self.more, alignment=Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.area, 1)
        for bar in bars:
            layout.addWidget(bar)
        # The editor would not be next to its row any more.
        self.area.verticalScrollBar().valueChanged.connect(self.close_editor)
        if self.heat:
            # Nor the mouse on the same square of the heat map.
            scrolled = self.area.verticalScrollBar().valueChanged
            scrolled.connect(self.heat.squares.find_mouse)

    @staticmethod
    def _bar(name: str, kind: type[ErrorBar] = ErrorBar) -> QWidget:
        bar = QWidget()
        page_layout(bar).addWidget(
            kind(STRINGS.get(f"records.{name}", ""), STRINGS[f"records.{name}_hint"])
        )
        bar.layout().setContentsMargins(24, 4, 24, 24)
        return bar

    def _button(self, name: str) -> Button:
        button = Button(STRINGS[f"records.{name}"])
        # They take the places of each other.
        button.installEventFilter(self._clicks)
        return button

    def _list_buttons(self) -> list[Button]:
        """Return the buttons at the end of the title while not selecting."""
        buttons = self.select_button, self.add_button, self.export_button
        return [button for button in buttons if button]

    @property
    def headers(self) -> list[ElidedLabel]:
        return [row.header for row in self.rows if row.header]

    @property
    def selected(self) -> list[Record]:
        """Return the checked records that are listed, from top to bottom."""
        return [row.record for row in self.rows if row.record[1:6] in self._chosen]

    def start_selecting(self) -> None:
        """Show check boxes on the rows, after closing the editor."""
        if self.select_button and not self.selecting:
            self.close_editor()
            self._set_selecting(True)

    def stop_selecting(self) -> None:
        """Uncheck all rows, and show their buttons again."""
        if self.selecting:
            self._chosen.clear()
            self._show_checks()
            self._set_selecting(False)

    def _set_selecting(self, selecting: bool) -> None:
        """Show the check boxes or the buttons, and keep the keyboard at the
        same place."""
        focused = QApplication.focusWidget()
        row = None
        if focused:
            row = next((r for r in self.rows if focused in (r.check, r.edit)), None)
        shown, hidden = self._selection_bar, self._list_buttons()
        if not selecting:
            shown, hidden = hidden, shown
        target = None
        if row:
            target = row.check if selecting else row.edit or self.select_button
        elif focused in hidden:
            target = self.done_button if selecting else self.select_button
        if target:
            # Otherwise, Qt would move it to the next one when it is hidden,
            # and scroll there.
            focused.clearFocus()
        self.selecting = selecting
        for widget in shown:
            widget.show()
        for widget in hidden:
            widget.hide()
        for each in self.rows:
            each.set_selecting(selecting)
        if target:
            target.setFocus()

    def _check(self, row: RecordRow, checked: bool) -> None:
        """Remember that the record of the row is checked, or not."""
        if checked:
            self._chosen.add(row.record[1:6])
        else:
            self._chosen.discard(row.record[1:6])
        self._show_checks()

    def _show_checks(self) -> None:
        """Check the rows of the checked records, and show how many there are.

        Others of the same session, source, category, step and day are the
        same record for this, like for saving.
        """
        for row in self.rows:
            row.check.setChecked(row.record[1:6] in self._chosen)
        self._count()

    def _count(self) -> None:
        """Show how many records are checked, and allow what needs some."""
        if not self.select_button:
            return
        count = len(self.selected)
        self.selection_label.setText(STRINGS["records.selected"].format(count=count))
        for button in (self.change_selected_button, self.delete_selected_button):
            if button:
                button.setEnabled(bool(count))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.selecting and event.key() == Qt.Key.Key_Escape:
            self.stop_selecting()
        else:
            super().keyPressEvent(event)

    def changed(self) -> None:
        """Read the records again now, unless the page is hidden."""
        if self.isVisible():
            self.refresh()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()
        # Not when it is read again while it is shown.
        if self.heat:
            self.heat.appear()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.close_editor()
        # Not when the window is minimized, which Windows tells. Only when
        # another page is shown, or the window is closed.
        if not event.spontaneous():
            self.stop_selecting()
        # The rest of a click outside may never come now.
        self._outside = self._menu = False
        self._watch()
        self._say(None)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.close_editor()

    def set_accent(self, accent: QColor) -> None:
        """Use this color for the statistics, the heat map, the check boxes,
        and the next editor."""
        self._accent = accent
        for view in (self.statistics, self.heat):
            if view:
                view.set_accent(accent)
        for row in self.rows:
            row.check.setCheckedColor(accent, accent)

    def close_editor(self) -> None:
        """Close the editor, if it is open, without changing its record."""
        editor, self.editor = self.editor, None
        if not editor:
            return
        self._watch()
        focused = editor.isAncestorOf(QApplication.focusWidget())
        editor.hide()
        editor.deleteLater()
        if not editor.record:
            if focused:
                # Back to where the keyboard was before.
                button = self.change_selected_button if editor.count else None
                (button or self.add_button).setFocus()
            return
        # Its row can have been made again meanwhile, for example with more
        # time, or be gone.
        number = editor.record.id
        row = next((r for r in self.rows if r.record.id == number), None)
        if row:
            row.set_editing(False)
            if focused:
                row.edit.setFocus()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if watched is self.editor:
            if kind == QEvent.Type.Resize:
                self._place()
            return False
        if not isinstance(watched, QWidget) or watched.window() is not self.window():
            return False
        if self._outside and kind == QEvent.Type.MouseButtonRelease:
            # Some controls would react to it alone.
            self._outside = False
            self._menu = event.button() == Qt.MouseButton.RightButton
            self._watch()
            return True
        mouse = QContextMenuEvent.Reason.Mouse
        if self._menu and kind == QEvent.Type.ContextMenu and event.reason() == mouse:
            # Windows asks for the menu when a right click has ended. After
            # one outside of the editor, a row would open its editor then.
            # Not after another one: a field of the editor has a menu.
            self._menu = False
            self._watch()
            return True
        if kind in PRESSES and (self._outside or self._menu):
            # The rest of the last click outside never came.
            self._outside = self._menu = False
            self._watch()
        editor = self.editor
        if editor and kind in PRESSES and not editor.isAncestorOf(watched):
            # A quick click after the one that opened it is not meant to
            # close it again.
            if self._opened.hasExpired(QApplication.doubleClickInterval()):
                self.close_editor()
            self._outside = True
            self._watch()
            return True
        return False

    def _watch(self) -> None:
        """Get the events of the whole app, but only while they are needed."""
        app = QApplication.instance()
        app.removeEventFilter(self)
        if self.editor or self._outside or self._menu:
            app.installEventFilter(self)

    def _open_row(self, row: RecordRow) -> None:
        """Open the editor for the record of a row, unless records are being
        selected."""
        if not self.selecting:
            self._open(row.record, row)
            row.set_editing(True)

    def _open_new(self) -> None:
        """Open the editor for a new record, unless records are being
        selected."""
        if not self.selecting:
            self._open(None, self.add_button)

    def _open_all(self) -> None:
        """Open the editor for the selected records."""
        if self.selected:
            self._open(None, self.change_selected_button, self.selected)

    def _open(
        self,
        record: Record | None,
        anchor: QWidget,
        selected: list[Record] | None = None,
    ) -> None:
        """Open the editor for a record, for a new one, or for these selected
        ones, next to what it is for."""
        self.close_editor()
        for bar in self.problems.values():
            bar.hide()
        # Now, because the list gets their room and may scroll back. Later
        # that would close the editor, and its row would be somewhere else.
        self.layout().activate()
        editor = RecordEditor(
            record,
            self._settings.options,
            self._accent,
            self._clicks,
            self,
            bool(self._delete),
            selected=selected,
        )
        editor.saved.connect(
            lambda category, step, start, duration: self._save(
                editor, category, step, start, duration
            )
        )
        editor.closed.connect(self.close_editor)
        editor.delete_requested.connect(lambda: self._ask_to_delete(editor))
        self.editor = editor
        self._anchor = QRect(anchor.mapTo(self, QPoint()), anchor.size())
        editor.limit_height(self.height() - 2 * EDITOR_MARGIN)
        self._place()
        editor.show()
        editor.focus_start()
        self._opened.start()
        # For clicks outside of it, and for when it gets higher.
        self._watch()

    def _place(self) -> None:
        """Put the editor below what it is for, or above it if only that has
        room.

        Without room for either, it is as little higher as it has to be.
        """
        editor, row = self.editor, self._anchor
        lowest = self.height() - EDITOR_MARGIN - editor.height()
        top = row.bottom() + 1 + EDITOR_GAP
        above = row.top() - EDITOR_GAP - editor.height()
        if top > lowest and above >= EDITOR_MARGIN:
            top = above
        left = row.right() + 1 - editor.width()
        furthest = self.width() - EDITOR_MARGIN - editor.width()
        editor.move(
            max(EDITOR_MARGIN, min(left, furthest)),
            max(EDITOR_MARGIN, min(top, lowest)),
        )

    def _save(
        self,
        editor: RecordEditor,
        category: str | None,
        step: str | None,
        start: int | None,
        duration: int | None,
    ) -> None:
        """Change the record of the editor, add a new one, or change the
        selected records, show the list as it is then, and say what is wrong.

        A start or duration that is None is that of the record, as it is in
        the file when it is saved. It can have more time by then. A category
        or step that is None is that of each selected record.
        """
        if editor.count:
            self._change_selected(editor, category, step)
            return
        if editor.record:

            def edit(record: Record) -> None:
                self._edit(record, category, step, start, duration)

            # Also for closing, which looks for the row with this number.
            editor.record, problem = self._try(editor.record, edit)
        else:
            problem = self._try_to_add(category, step, start, duration)
        self._show_problem(problem)
        self.refresh()

    def _try_to_add(self, category: str, step: str, start: int, duration: int) -> str:
        """Add a record, and return one of PROBLEMS if that failed, or else
        an empty text."""
        try:
            self._add(category, step, start, duration)
        except ValueError:
            return "invalid"
        except (OSError, sqlite3.Error):
            return "add_not_saved"
        return ""

    def _change_selected(
        self, editor: RecordEditor, category: str | None, step: str | None
    ) -> None:
        """Change the selected records all together, close the editor, and
        show the list as it is then. Afterwards, stop selecting, or say what
        is wrong and keep them selected, so that the user can try again."""
        records = self.selected
        if len(records) == editor.count:

            def change(found: list[Record]) -> None:
                self._change_all(found, category, step)

            _, problem = self._try_all(records, change, "change_all_")
        else:
            # Some of them are not listed any more.
            problem = "change_all_changed"
        if self.editor is editor:
            self.close_editor()
        if not problem:
            self.stop_selecting()
        self._show_problem(problem)
        self.refresh()

    def _try_all(
        self,
        records: list[Record],
        action: Callable[[list[Record]], object],
        prefix: str,
    ) -> tuple[list[Record], str]:
        """Do this with all of the records at once, or with the same ones as
        they are now, like _try() does with one.

        Return those records, and one of PROBLEMS with this before it if that
        failed, or else an empty text.
        """
        try:
            try:
                action(records)
            except RecordChangedError:
                # Their sessions can have been saved again, with other
                # numbers for their records.
                listed = self._load(self._limit)
                found = []
                for record in records:
                    same = [r for r in listed if r[1:6] == record[1:6]]
                    if len(same) != 1:
                        raise
                    found += same
                records = found
                action(records)
        except RecordChangedError:
            return records, f"{prefix}changed"
        except UnsavedSessionError:
            return records, f"{prefix}unsaved"
        except (OSError, sqlite3.Error):
            return records, f"{prefix}not_saved"
        return records, ""

    def _ask_to_delete_all(self) -> None:
        """Ask before the selected records are deleted together."""
        # The button is only enabled while some are.
        records = self.selected
        # Like opening another editor, this is trying again.
        self.close_editor()
        self._show_problem("")
        ends = self._ends_timing and any(map(self._ends_timing, records))
        text = "records.delete_all_text_auto" if ends else "records.delete_all_text"
        duration = format_time(sum(record.duration_ms for record in records))
        ask(
            self.window(),
            self._clicks,
            STRINGS["records.delete_all_title"].format(count=len(records)),
            STRINGS[text].format(duration=duration),
            STRINGS["options.delete"],
            lambda: self._delete_selected(records),
        )

    def _delete_selected(self, records: list[Record]) -> None:
        """Delete these records all together, and show the list as it is then.
        Afterwards, stop selecting, or say what is wrong and keep them
        selected, so that the user can try again."""
        _, problem = self._try_all(records, self._delete_all, "delete_all_")
        if not problem:
            self.stop_selecting()
            # Where the buttons were, like after the others. The question
            # had the keyboard, so the page does not see it leave them.
            self.select_button.setFocus()
        self._show_problem(problem)
        self.refresh()

    def _ask_to_delete(self, editor: RecordEditor) -> None:
        """Ask before the record of the editor is deleted."""
        record = editor.record
        ends = bool(self._ends_timing and self._ends_timing(record))
        ask_to_delete(
            self.window(),
            self._clicks,
            record,
            ends,
            lambda: self._delete_record(editor, record),
        )

    def _delete_record(self, editor: RecordEditor, record: Record) -> None:
        """Delete the record, close its editor if it is still open, show the
        list as it is then, and say what is wrong."""
        # Where the keyboard goes afterwards: its row, or the one that takes
        # its place.
        index = next(
            (i for i, row in enumerate(self.rows) if row.record[1:6] == record[1:6]),
            len(self.rows),
        )
        record, problem = self._try(record, self._delete)
        if self.editor is editor:
            self.close_editor()
        self._show_problem(problem and f"delete_{problem}")
        self.refresh()
        rows = self.rows
        kept = [row for row in rows if row.record[1:6] == record[1:6]]
        if kept:
            kept[0].edit.setFocus()
        elif rows:
            rows[min(index, len(rows) - 1)].edit.setFocus()

    def _try(
        self, record: Record, action: Callable[[Record], object]
    ) -> tuple[Record, str]:
        """Do this with the record, or with the same one as it is now among
        those that are listed, see try_on_record().

        Return that record, and one of PROBLEMS if that failed, or else an
        empty text.
        """
        return try_on_record(self._load, self._limit, record, action)

    def _show_problem(self, problem: str) -> None:
        """Show the bar of this problem, and hide the others."""
        for name, bar in self.problems.items():
            bar.setVisible(name == problem)

    def _export_to(self, kind: Kind) -> None:
        """Ask for a folder, write all records into a new file of this kind
        there, and say how that went."""
        try:
            folder = self.file_dialog.choose(
                int(self.window().winId()),
                STRINGS["records.export_choose"],
                STRINGS["records.export_select"],
                [],
            )
        except OSError:
            self._say(self.cannot_choose)
            return
        finally:
            # A quick second click on the button of the window would reach
            # the page.
            self._clicks.block()
        self.cannot_choose.hide()
        if folder is None:
            return
        try:
            path = self._export(Path(folder), kind)
        except (OSError, sqlite3.Error):
            self._say(self.export_failed)
            return
        # A long path can then be broken into lines anywhere.
        path = "\u200b".join(str(path))
        self._file.setText(STRINGS["records.exported_hint"].format(path=path))
        self._say(self.exported)

    def _say(self, message: QWidget | None) -> None:
        """Show this message about exporting, and hide the others."""
        for bar in self._exports:
            bar.setVisible(bar is message)

    def refresh(self, more: int = 0) -> None:
        """Read the records again, or this many more, and change only what
        is different now."""
        limit = self._limit + more
        statistics = self.statistics
        try:
            # One more, to know whether there are more.
            records = self._load(limit + 1)
            sums = self._sums(statistics.span) if statistics else None
            weeks = self._heat() if self.heat else None
        except (OSError, sqlite3.Error):
            self.failed.show()
            if statistics:
                statistics.show_sums(None)
            return
        self.failed.hide()
        if statistics:
            statistics.show_sums(sums)
        if self.heat:
            self.heat.show_weeks(weeks)
        # Only now, so that it does not grow each time this fails.
        self._limit = limit
        wanted = records[:limit]
        shown = [row.record for row in self.rows]
        # Making rows takes long, so only those that are different are
        # replaced. From the end, so that the places before them stay.
        parts = SequenceMatcher(None, shown, wanted, autojunk=False).get_opcodes()
        for kind, start, end, new_start, new_end in reversed(parts):
            if kind == "equal":
                continue
            for row in self.rows[start:end]:
                remove_widgets(self._lines, filter(None, [row.header, row]))
                self._clicks.switches -= {row, row.check}
            new = [self._row(record) for record in wanted[new_start:new_end]]
            self.rows[start:end] = new
            place = self._lines.count()
            if start + len(new) < len(self.rows):
                following = self.rows[start + len(new)]
                place = self._lines.indexOf(following.header or following)
            for row in reversed(new):
                self._lines.insertWidget(place, row)
        previous = None
        for row in self.rows:
            first = not previous or previous.record.day != row.record.day
            if first and not row.header:
                # Shortened if it is the long text of a damaged file.
                row.header = ElidedLabel(day_text(row.record.day))
                set_font(row.header, 14, QFont.Weight.DemiBold)
                self._lines.insertWidget(self._lines.indexOf(row), row.header)
            elif not first and row.header:
                remove_widgets(self._lines, [row.header])
                row.header = None
            if row.header:
                # More space above a day than between it and its rows.
                row.header.setContentsMargins(0, 26 if previous else 0, 0, 2)
            previous = row
        self.more.setVisible(len(records) > limit)
        # Those that are not listed any more are forgotten.
        self._chosen &= {row.record[1:6] for row in self.rows}
        self._show_checks()
        # Rows are made in any order, but the Tab key goes down the list.
        buttons = [b for row in self.rows for b in (row.check, row.edit) if b]
        for first, second in pairwise([*buttons, self.more]):
            QWidget.setTabOrder(first, second)

    def _row(self, record: Record) -> RecordRow:
        row = RecordRow(record, bool(self._edit))
        if row.edit:
            row.edit.installEventFilter(self._clicks)
            row.edit.clicked.connect(lambda: self._open_row(row))
        row.check.clicked.connect(lambda checked: self._check(row, checked))
        # Quick clicks on rows all count, but not right after one on a button
        # of a question that was where the row is.
        for part in (row, row.check):
            part.installEventFilter(self._clicks)
            self._clicks.switches.add(part)
        row.check.setCheckedColor(self._accent, self._accent)
        row.set_selecting(self.selecting)
        return row
