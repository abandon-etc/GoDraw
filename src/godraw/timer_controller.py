"""Connects timing (F1 and F8) and its options (F7) to the window."""

import sqlite3
from collections.abc import Callable
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtWidgets import QAbstractButton

from godraw.clicks import ClickFilter
from godraw.file_lock import AlreadyLockedError
from godraw.floating_window import FloatingWindow
from godraw.icons import LookIcon
from godraw.options import Options
from godraw.record_actions import ask_to_delete, try_on_record
from godraw.record_popup import RecordPopup
from godraw.record_text import (
    day_text,
    format_time,
    source_text,
    times_text,
    title_text,
)
from godraw.records import NewerVersionError, Record, RecordStore
from godraw.session import SAVE_ERRORS, Session
from godraw.strings import STRINGS
from godraw.theme import accent
from godraw.texts import MAX_RUN, Rotation, Texts, breakable, load_texts
from godraw.timer import State

# How many of the latest records the panel shows.
RECENT = 3
# How many of the latest records are looked through for the one of the open
# editor, if its session was saved again with other numbers. Newer records
# can have come before it meanwhile. As many as the main window lists first.
SEARCHED = 100
OPEN_ERRORS = OSError, sqlite3.Error, AlreadyLockedError, NewerVersionError
# Of the button that starts, pauses and resumes the timer.
PLAY, PAUSE = LookIcon("PLAY"), LookIcon("PAUSE")
DATABASE_ERRORS = {
    sqlite3.SQLITE_BUSY: "error.busy",
    sqlite3.SQLITE_LOCKED: "error.busy",
    sqlite3.SQLITE_CORRUPT: "error.damaged",
    sqlite3.SQLITE_NOTADB: "error.damaged",
    sqlite3.SQLITE_FULL: "error.full",
    sqlite3.SQLITE_READONLY: "error.read_only",
}


def open_session(path: Path, is_drawing: Callable[[], bool]) -> Session:
    """Raise one of OPEN_ERRORS, and leave the file as it is, if this fails."""
    store = RecordStore(path)
    try:
        return Session(store, is_drawing=is_drawing)
    except BaseException:
        store.close()
        raise


def error_text(error: Exception) -> str:
    # The lower byte is the kind of error, and the others are details.
    key = DATABASE_ERRORS.get(getattr(error, "sqlite_errorcode", 0) & 0xFF)
    if key:
        return STRINGS[key]
    if isinstance(error, AlreadyLockedError):
        return STRINGS["error.already_open"]
    if isinstance(error, NewerVersionError):
        return STRINGS["error.newer"]
    if isinstance(error, OSError):
        return STRINGS["error.file"].format(error=error)
    return str(error)


class TimerController(QObject):
    """Changes the timer only through the session, so that it is always saved.

    Saving happens without running an event loop, so no button can be pressed
    meanwhile. Errors are shown in the window afterwards, without a dialog.

    Each kind of timing has its own card, which is hidden while it is off. The
    errors of a hidden card are shown in the other one, or instead of both.

    A click on the card of a recent record opens its editor beside the window,
    see RecordPopup, instead of one that is open, unless that one is for the
    same record: then it stays as it is, also after a double click. The panel
    stays expanded meanwhile. The editor also closes when the panel collapses
    or is hidden, and when the records are closed.

    Saving there changes the record, and deleting asks above the editor
    first, like the page of records. Either works with the record as it is
    now, also if its session was saved again with other numbers. Then the
    editor closes, and the cards and the others are told at once. Otherwise,
    it stays open and says why, so that the user can try again.
    """

    # Whether automatic timing is running, and whether something is not saved.
    refreshed = Signal(bool, bool)
    # Something was written to the file, so the records could have changed.
    records_changed = Signal()

    def __init__(
        self, session: Session, window: FloatingWindow, options: Options
    ):
        super().__init__(window)
        self._session = session
        self._window = window
        self._panel = window.panel
        self._bar = window.bar
        # The editor of a recent record, while it is open.
        self.popup: RecordPopup | None = None
        self._panel.record_clicked.connect(self._open_record)
        # For when the panel is hidden.
        self._panel.installEventFilter(self)
        # The result of the last action.
        self._message = ""
        # Instead of that, until something is done: the time that was not
        # finished could not be read.
        self._damaged = session.damaged
        # The same for the automatic card, until automatic timing starts.
        self._auto_message = ""
        self._automatic = False
        # What was selected before automatic time was reset.
        self._reset_label = ("", "")
        # Whether automatic timing ran last. Manual time can be left from before
        # a restart.
        self._bar_auto = False
        self._closed = False
        # What the file said when the latest records were read from it.
        self._changes: int | None = None
        # What the panel shows of them, and the records themselves.
        self._recent: list[tuple[str, str, str]] = []
        self._recent_records: list[Record] = []
        self._clicks = ClickFilter(self)
        # What the buttons are for, in the order of the label.
        self._names: list[list[str] | None] = [None, None]
        # What the user wrote for the states, which is nothing at first.
        self._texts = load_texts(None)
        self.rotation = Rotation()
        for button, action in (
            (self._panel.start_button, self._start_or_pause),
            (self._panel.finish_button, self._finish),
            (self._panel.reset_button, self._reset),
            (self._panel.undo_button, self._undo),
        ):
            self._connect(button, action)
        for button, action in (
            (self._panel.auto_finish_button, self._auto_finish),
            (self._panel.auto_reset_button, self._auto_reset),
            (self._panel.auto_undo_button, self._auto_undo),
        ):
            self._connect(button, action, auto=True)
        self.tick_timer = QTimer(
            self, interval=1000, timerType=Qt.TimerType.PreciseTimer
        )
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start()
        self.set_options(options)

    def set_options(self, options: Options) -> None:
        self._options = options
        self._update_options()
        self._refresh()

    def set_texts(self, texts: Texts) -> None:
        self._texts = texts
        self._refresh()

    def set_timing(self, manual: bool, automatic: bool, break_minutes: int) -> None:
        session = self._session
        if manual != session.manual:
            self._remove_message()
        if automatic != session.automatic:
            self._auto_message = ""
        session.set_timing(manual, automatic, break_minutes)
        self._refresh()

    def tick(self) -> None:
        session = self._session
        state, time = session.timer.state, session.auto.elapsed_ms()
        try:
            session.tick()
        finally:
            # Otherwise, Qt would make up for delays with a shorter interval.
            # But this checks what the user is doing, and that must not happen
            # more often than once a second.
            self.tick_timer.start()
            if session.timer.state != state:
                # Manual time stopped or continued by itself, see Session.
                # What was said about it is over, like after a click.
                self._remove_message()
                self._say_saved(time)
            # Manual timing is still shown if automatic timing fails.
            self._update_options()
            self._refresh()

    def save(self) -> None:
        if not self._closed:
            self._session.save()
            self._session.auto.save(try_all=True)

    def close(self) -> str:
        """Save and close the records. Return what went wrong, if anything."""
        # Its record could not be changed any more.
        self._close_popup()
        if not self._closed:
            self._closed = True
            self.tick_timer.stop()
            self._session.close()
        return "\n".join(self._save_errors("error.last_save", "error.last_auto_save"))

    def edit_record(
        self,
        record: Record,
        category: str,
        step: str,
        start: int | None,
        duration: int | None,
    ) -> None:
        """Change a saved record like Session.edit_record, which says what
        this raises. The window shows the rest with the next tick."""
        edit = partial(
            self._session.edit_record, record, category, step, start, duration
        )
        self._finish_first(edit)

    def delete_record(self, record: Record) -> None:
        """Remove a saved record like Session.delete_record, which says what
        this raises. The window shows the rest with the next tick."""
        self._finish_first(partial(self._session.delete_record, record), deletes=True)

    def change_records(
        self, records: list[Record], category: str | None, step: str | None
    ) -> None:
        """Change saved records like Session.change_records, which says what
        this raises. None keeps each record's own. The window shows the rest
        with the next tick."""
        change = partial(self._session.change_records, records, category, step)
        self._finish_first(change)

    def delete_records(self, records: list[Record]) -> None:
        """Remove saved records like Session.delete_records, which says what
        this raises. The window shows the rest with the next tick."""
        delete = partial(self._session.delete_records, records)
        self._finish_first(delete, deletes=True)

    def recent_record(self, index: int) -> Record | None:
        """Return the record that the card at this place of the panel shows
        now, from the top, or None if there is no such card."""
        records = self._recent_records
        return records[index] if 0 <= index < len(records) else None

    def ends_timing(self, record: Record) -> bool:
        """Return whether changing or deleting the record would first finish
        the automatic timing that is going on."""
        return self._session.auto.is_going_on(record.session_id)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # The card of the open editor is gone once the panel collapses, also
        # when the whole window is hidden.
        if event.type() == QEvent.Type.Hide:
            self._close_popup()
        return False

    def _open_record(self, index: int) -> None:
        """Open the editor for the record of the card at this place, beside
        the window, after closing one that is open for another record."""
        record = self.recent_record(index)
        popup = self.popup
        # The same record, also if it has more time or another number now.
        if popup and record is not None and popup.record[1:6] == record[1:6]:
            popup.show_again()
            return
        self._close_popup()
        if record is None:
            return
        popup = RecordPopup(record, self._options, accent(), self._clicks)
        popup.saved.connect(partial(self._save_in_popup, popup))
        popup.delete_requested.connect(partial(self._ask_to_delete, popup))
        popup.closed.connect(lambda: self._forget_popup(popup, index))
        self.popup = popup
        self._window.keep_expanded(True)
        card = self._panel.record_cards[index]
        popup.show_beside(
            self._window.geometry(), QRect(card.mapToGlobal(QPoint()), card.size())
        )

    def _close_popup(self, *_: object) -> None:
        if self.popup:
            self.popup.close()

    def _save_in_popup(
        self,
        popup: RecordPopup,
        record: Record,
        category: str,
        step: str,
        start: int | None,
        duration: int | None,
    ) -> None:
        def edit(found: Record) -> None:
            self.edit_record(found, category, step, start, duration)

        self._try_in_popup(popup, record, edit)

    def _ask_to_delete(self, popup: RecordPopup, record: Record) -> None:
        """Ask above the popup before its record is deleted."""
        ask_to_delete(
            popup,
            self._clicks,
            record,
            self.ends_timing(record),
            lambda: self._try_in_popup(popup, record, self.delete_record, "delete_"),
        )

    def _try_in_popup(
        self,
        popup: RecordPopup,
        record: Record,
        action: Callable[[Record], object],
        prefix: str = "",
    ) -> None:
        """Do this with the record of the popup, or with the same one as it is
        now, and show what that changed. Then close the popup, or let it say
        why that failed, with this before the name of the problem."""
        found, problem = try_on_record(
            self._session.load_records, SEARCHED, record, action
        )
        # So that trying again uses it.
        popup.record = popup.editor.record = found
        if problem:
            key = f"records.{prefix}{problem}"
            popup.show_problem(STRINGS.get(key, ""), STRINGS[f"{key}_hint"])
        else:
            popup.close()
        # Also if it failed: the automatic session can have been finished
        # first. Only now, so that the cards keep the keyboard that the popup
        # gave back.
        self._refresh()

    def _forget_popup(self, popup: RecordPopup, index: int) -> None:
        """Let the panel collapse again. If the popup or its question had the
        keyboard, give it back to the card, like the main window gives it back
        to the row."""
        if popup is not self.popup:
            return
        self.popup = None
        popup.deleteLater()
        self._window.keep_expanded(False)
        cards = self._panel.record_cards
        if popup.has_keyboard() and self._panel.isVisible() and index < len(cards):
            self._window.activateWindow()
            cards[index].setFocus()

    def _finish_first(self, action: Callable[[], object], deletes: bool = False) -> None:
        """Do something that can finish the automatic session that is going
        on first. Then say so, like the button does, unless what it deletes
        is gone: then some of that time can be gone too."""
        auto = self._session.auto
        time = auto.elapsed_ms()
        deleted = False
        try:
            action()
            deleted = deletes
        finally:
            # Its automatic session was finished first, like with the button.
            if time and not auto.elapsed_ms() and not auto.save_error and not deleted:
                saved = STRINGS["auto.saved"].format(time=format_time(time))
                self._auto_message = saved

    def _show_records(self) -> bool:
        """Show the latest records in the panel, if they can be read."""
        try:
            records = self._session.load_records(RECENT)
        except (OSError, sqlite3.Error):
            return False
        recent = [
            (
                title_text(record),
                STRINGS["records.recent"].format(
                    day=day_text(record.day, short=True),
                    times=times_text(record),
                    source=source_text(record),
                ),
                format_time(record.duration_ms),
            )
            for record in records
        ]
        # Even if they look the same, they can be other records.
        self._recent_records = records
        # The cards are only made again if they would be different.
        if recent != self._recent:
            self._recent = recent
            self._panel.set_records(recent)
        return True

    def _save_errors(self, *keys: str) -> list[str]:
        """Describe the errors with the texts for manual and automatic time."""
        return list(filter(None, self._describe_errors(*keys)))

    def _describe_errors(self, manual_key: str, auto_key: str) -> tuple[str, str]:
        """Describe each error, or return an empty text if there is none."""
        errors = self._session.save_error, self._session.auto.save_error
        return tuple(
            STRINGS[key].format(reason=error_text(error)) if error else ""
            for key, error in zip((manual_key, auto_key), errors)
        )

    def _connect(
        self,
        button: QAbstractButton,
        action: Callable[[], str | None],
        auto: bool = False,
    ) -> None:
        button.clicked.connect(lambda: self._run(action, auto))
        button.installEventFilter(self._clicks)

    def _run(self, action: Callable[[], str | None], auto: bool = False) -> None:
        """Run the action and show its result in the card it belongs to."""
        try:
            message = action() or ""
            self._update_options()
        except SAVE_ERRORS as error:
            message = STRINGS["timer.failed"].format(reason=error_text(error))
        if auto:
            self._auto_message = message
        else:
            self._message = message
            self._damaged = False
        self._refresh()

    def _start_or_pause(self) -> None:
        if self._session.timer.state == State.RUNNING:
            self._session.pause()
            return
        time = self._session.auto.elapsed_ms()
        self._session.start()
        self._say_saved(time)

    def _say_saved(self, time: int) -> None:
        """Say that the automatic time was saved, if this much was replaced
        by manual time that started."""
        auto = self._session.auto
        # If saving failed, the error says so instead. And without its card,
        # it would end up in the manual one.
        saved = time and not auto.elapsed_ms() and not auto.save_error
        if saved and self._session.automatic:
            self._auto_message = STRINGS["auto.saved"].format(time=format_time(time))

    def _auto_finish(self) -> str:
        auto = self._session.auto
        time = auto.elapsed_ms()
        if auto.finish():
            # Like manual timing.
            self._session.set_label("", "")
            if auto.save_error:
                return ""
            return STRINGS["auto.saved"].format(time=format_time(time))
        # If too many sessions wait to be saved, the error says so.
        return "" if time else STRINGS["timer.nothing"]

    def _auto_reset(self) -> None:
        label = self._session.timer.label
        if self._session.auto.reset():
            self._reset_label = label
            self._session.set_label("", "")

    def _auto_undo(self) -> str | None:
        if not self._session.auto.undo_reset():
            return STRINGS["timer.undo_expired"]
        # Only if the reset removed any, so that undoing a reset of manual time
        # in between keeps what it restored. Options that do not exist any
        # more are deselected afterwards.
        if any(self._reset_label):
            self._session.set_label(*self._reset_label)
        return None

    def _finish(self) -> str:
        time = format_time(self._session.timer.elapsed_ms())
        if self._session.finish():
            return STRINGS["timer.saved"].format(time=time)
        return STRINGS["timer.nothing"]

    def _reset(self) -> None:
        self._session.reset()

    def _undo(self) -> str | None:
        return None if self._session.undo_reset() else STRINGS["timer.undo_expired"]

    def _select(self, row: int, option: str) -> None:
        """Select only this option in its row, or none if it already was."""
        label = list(self._session.timer.label)
        label[row] = "" if label[row] == option else option
        # Also deselect a step that the new category does not have, so no time
        # is saved with both.
        self._session.choose_label(*self._options.existing(*label))

    def _update_options(self) -> None:
        """Deselect options that do not exist any more, and update the buttons.

        If that fails, the buttons do not change, so they still show what new
        time is saved as. The next tick tries again.
        """
        old_label = self._session.timer.label
        label = self._options.existing(*old_label)
        if label != old_label:
            self._session.set_label(*label)
        # Options are equal even if their categories have another order, but
        # lists are not.
        for row, names in enumerate(
            (list(self._options.categories), self._options.steps_for(label[0]))
        ):
            if names != self._names[row]:
                self._names[row] = names
                buttons = self._panel.set_options(row, names)
                for name, button in zip(names, buttons):
                    self._connect(button, partial(self._select, row, name))

    def _breakable(self, text: str) -> str:
        """Return the text so that all of it fits into a card, also what has
        no spaces, like the path of a file in an error."""
        metrics = self._panel.status.fontMetrics()
        # As many of the widest letter fit into the narrowest status, so
        # anything as wide does too.
        widest = metrics.horizontalAdvance("W" * MAX_RUN)
        return breakable(text, lambda run: metrics.horizontalAdvance(run) <= widest)

    def _remove_message(self) -> None:
        """Do this before other time is shown, because it would not fit."""
        self._message = ""

    def restyle(self) -> None:
        """Close what was opened in the look of before: its buttons were
        given their rules when it opened."""
        self._close_popup()

    def retranslate(self) -> None:
        """Write again what this writes into the window, in the language
        that the texts are in now."""
        # They say what happened last in the language of before.
        self._message = self._auto_message = ""
        # Its texts were written when it opened.
        self._close_popup()
        # Read again by the refresh, and by later ones until it can be.
        self._changes = None
        self._refresh()

    def _refresh(self) -> None:
        session = self._session
        timer = session.timer
        panel = self._panel
        automatic = session.auto.running
        if automatic and not self._automatic:
            self._auto_message = ""
        self._automatic = automatic
        manual_error, auto_error = self._describe_errors(
            "timer.save_failed", "auto.save_failed"
        )
        self.refreshed.emit(automatic, bool(manual_error or auto_error))
        # The file cannot be asked once it is closed.
        changes = self._changes if self._closed else session.changes
        if changes != self._changes:
            # Otherwise, they are read again with the next refresh.
            if self._show_records():
                self._changes = changes
            self.records_changed.emit()
        panel.manual_card.setVisible(session.manual)
        panel.auto_card.setVisible(session.automatic)
        panel.timing_off.setVisible(not session.manual and not session.automatic)
        # Qt changes a clicked button even if its action fails. Like the above,
        # correct it first, because reading the time below can fail too.
        rows = panel.category_buttons, panel.step_buttons
        for selected, names, buttons in zip(timer.label, self._names, rows):
            for name, button in zip(names, buttons):
                button.setChecked(name == selected)
        can_undo = timer.can_undo_reset()
        auto_ms = session.auto.elapsed_ms()
        auto_time = format_time(auto_ms)
        panel.auto_time.setText(auto_time)
        panel.time.setText(format_time(timer.elapsed_ms()))
        # The bar shows the running time, otherwise the one that ran last,
        # unless only the other kind of timing is on.
        manual_running = timer.state == State.RUNNING
        if automatic or manual_running:
            self._bar_auto = automatic
        bar_auto = self._bar_auto
        if session.manual != session.automatic:
            bar_auto = session.automatic
        self._bar.set_time(auto_time if bar_auto else panel.time.text())
        self._bar.set_running(automatic if bar_auto else manual_running)

        button, icon, state = {
            State.RUNNING: ("timer.pause", PAUSE, "running"),
            State.PAUSED: ("timer.resume", PLAY, "paused"),
        }.get(timer.state, ("timer.start", PLAY, "idle"))
        panel.start_button.setText(STRINGS[button])
        panel.start_button.set_icon(icon)
        # Undo is not under the reset button, so a double click cannot undo.
        panel.start_button.setVisible(session.manual)
        panel.finish_button.setVisible(session.manual and not can_undo)
        panel.undo_button.setVisible(session.manual and can_undo)
        panel.reset_button.setVisible(session.manual)
        # The texts of the user are only for the states. What just happened,
        # or went wrong, is said instead of them.
        texts, rotation = self._texts, self.rotation
        # A text that moves in the bar stays until all of it was seen.
        moving = self._bar.status
        held = None if moving.finished() else moving.text()
        written = rotation.text(texts, state, held)
        # GoDraw says nothing itself before it starts.
        status = written or STRINGS.get(f"timer.{state}", "")
        # What the bar says about the time that it shows, if the user wrote
        # that, and that kind of timing is on. The automatic one is below.
        bar_status = written if session.manual else None
        if can_undo:
            status = STRINGS["timer.reset_done"]

        message = STRINGS["timer.damaged"] if self._damaged else self._message
        manual_lines = [line for line in (message, manual_error) if line]
        auto_lines = [line for line in (self._auto_message, auto_error) if line]
        if not session.automatic:
            manual_lines += auto_lines
        elif not session.manual:
            auto_lines = manual_lines + auto_lines
        # The text for no timing only changes with the manual status.
        statuses = panel.status, panel.auto_status
        shown = [label.text() for label in statuses]
        panel.set_running(automatic, manual_running)
        panel.status.setText(self._breakable("\n".join(manual_lines) or status))
        state = "active" if automatic else "inactive"
        written = None
        if not automatic and not auto_ms:
            # Only if the user wrote something for a time of zero.
            written = rotation.text(texts, "waiting", held)
        if written is None:
            written = rotation.text(texts, state, held)
        auto_status = written or STRINGS[f"auto.{state}"]
        if session.automatic and bar_auto:
            bar_status = written
        auto_undo = session.auto.can_undo_reset()
        if auto_undo:
            auto_status = STRINGS["timer.reset_done"]
        panel.auto_finish_button.setVisible(not auto_undo)
        panel.auto_undo_button.setVisible(auto_undo)
        panel.auto_status.setText(self._breakable("\n".join(auto_lines) or auto_status))
        off = "\n".join([STRINGS["timing.off"], *manual_lines])
        panel.timing_off.setText(self._breakable(off))
        if shown != [label.text() for label in statuses]:
            # It can have another line, which would be cut off at first.
            panel.settle()
        # This can also fail, so it is last. But do not keep the old numbers.
        totals = None
        try:
            totals = session.totals()
        finally:
            panel.set_totals(totals)
            # The bar shows the longest that fits.
            keys = ["bar.today"]
            if automatic or manual_running:
                kind = "auto" if automatic else "manual"
                keys = [f"bar.{kind}_full", f"bar.{kind}", "bar.today"]
            # What is selected matters more than which timing is running:
            # both names if they fit, or else the step, or else the category.
            # A name can have braces, and the bar fills in the time later.
            category, step = (
                name.replace("{", "{{").replace("}", "}}") for name in timer.label
            )
            both = STRINGS["bar.both"].format(category=category, step=step)
            choices = [both, step, category] if category and step else [step, category]
            if bar_status:
                # It is instead of the name of the timing, even if the bar
                # has no room to show it.
                keys = ["bar.today"]
            texts = []
            for choice in [*filter(None, choices), ""]:
                # With or without a name.
                end = "_selected" if choice else ""
                given = {"selected": choice, "time": "{time}"}
                texts += [STRINGS[f"{key}{end}"].format(**given) for key in keys]
            if manual_error or auto_error:
                texts, bar_status = [STRINGS["bar.save_failed"]], None
            self._bar.set_today(texts, panel.today.text(), bar_status or "")
