"""The page of the main window for manual (F8) and automatic timing (F1),
and for the focus mode (F2)."""

from pathlib import PureWindowsPath

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor, QHideEvent, QResizeEvent, QValidator
from PySide6.QtWidgets import QHBoxLayout, QSpinBox, QVBoxLayout, QWidget

from godraw.clicks import ClickFilter
from godraw.controls import (
    ErrorBar,
    ScrollPage,
    Switch,
    setting_card,
)
from godraw.fields import SpinField
from godraw.file_dialog import FileDialog
from godraw.labels import BodyLabel, CaptionLabel
from godraw.options_page import NameField, OptionList, Row
from godraw.programs import MAX_PROGRAMS, program_name
from godraw.question import ask, tell
from godraw.settings import (
    BREAK_MINUTES,
    IDLE_SECONDS,
    MAX_TITLE,
    REMIND_MINUTES,
    Settings,
)
from godraw.strings import STRINGS
from godraw.theme import HINT_TEXT, page_layout


def shorten(name: str) -> str:
    """Return a name that fits into a question."""
    return name if len(name) <= 40 else f"{name[:20]}\u2026{name[-19:]}"


class ProgramRow(Row):
    """Can only be deleted."""

    def __init__(self, name: str):
        super().__init__(name)
        self.buttons.remove(self.rename_button)
        self.rename_button.hide()


class MinutesBox(SpinField, QSpinBox):
    """Like NumberBox of WinUI. A number counts once it is entered, not while it
    is typed. Empty or out of range, it goes back to the one before.
    """

    def __init__(self, name: str, minutes: range):
        super().__init__()
        self.setRange(minutes.start, minutes.stop - 1)
        self.setKeyboardTracking(False)
        self.setCorrectionMode(self.CorrectionMode.CorrectToPreviousValue)
        self.setAccessibleName(name)

    def validate(self, text: str, position: int) -> tuple[QValidator.State, str, int]:
        state, text, position = super().validate(text, position)
        # Qt would not even let it be typed.
        if state == QValidator.State.Invalid and text.isascii() and text.isdigit():
            state = QValidator.State.Intermediate
        return state, text, position


def with_unit(box: MinutesBox, unit: str = "timing.minutes") -> QWidget:
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(box)
    layout.addWidget(BodyLabel(STRINGS[unit]))
    return widget


class TimingPage(QWidget):
    """Turns each kind of timing and the focus mode on or off, sets their
    times, lets manual timing follow the drawing, and lists the programs for
    drawing.

    Changes are applied at once.
    """

    def __init__(self, settings: Settings, file_dialog: FileDialog | None = None):
        super().__init__()
        self._settings = settings
        # Closing a question uncovers what is below it.
        self._clicks = ClickFilter(self)
        self.manual = Switch(STRINGS["timing.manual"])
        self.automatic = Switch(STRINGS["timing.automatic"])
        # They can also be changed while automatic timing is off.
        self.idle_box = MinutesBox(STRINGS["timing.idle"], IDLE_SECONDS)
        self.break_box = MinutesBox(STRINGS["timing.break"], BREAK_MINUTES)
        self.follow = Switch(STRINGS["timing.follow"])
        self.focus = Switch(STRINGS["timing.focus"])
        self.remind_box = MinutesBox(STRINGS["timing.remind"], REMIND_MINUTES)
        # What the reminder says first, and where it is.
        self.title_field = NameField()
        self.title_field.setPlaceholderText(STRINGS["reminder.title"])
        self.title_field.setMaxLength(MAX_TITLE)
        self.title_field.setAccessibleName(STRINGS["timing.remind_title"])
        # Its card still has space for its texts in the smallest window.
        self.title_field.setFixedWidth(200)
        self.centered = Switch(STRINGS["timing.remind_centered"])
        # Only one at a time: the one of the window, if the page is in one.
        self.file_dialog = file_dialog or FileDialog()
        self.programs = OptionList(
            STRINGS["programs.title"],
            self._ask_to_delete,
            self._clicks,
            ProgramRow,
            add=self._choose_program,
        )
        self.programs.empty.label.setText(STRINGS["programs.empty"])
        self.programs.empty.label.setWordWrap(True)
        hint = CaptionLabel(STRINGS["programs.hint"])
        hint.setTextColor(*HINT_TEXT)
        hint.setWordWrap(True)
        hint.setContentsMargins(0, 0, 0, 4)
        self.programs.layout().insertWidget(1, hint)
        self.unsaved = ErrorBar(
            STRINGS["timing.unsaved"], STRINGS["timing.unsaved_hint"]
        )

        self.area = ScrollPage()
        column = self.area.column
        column.setSpacing(4)
        boxes = self.idle_box, self.break_box, self.remind_box
        # The same width, so that they line up.
        width = max(box.sizeHint().width() for box in boxes)
        statuses = []
        for name, icon, control in (
            ("timing.manual", "PLAY", self.manual),
            ("timing.automatic", "SYNC", self.automatic),
            ("timing.idle", "PENCIL_INK", self.idle_box),
            ("timing.break", "CAFE", self.break_box),
            ("timing.follow", "PAUSE", self.follow),
            ("timing.focus", "RINGER", self.focus),
            ("timing.remind", "HISTORY", self.remind_box),
            ("timing.remind_title", "EDIT", self.title_field),
            ("timing.remind_centered", "FIT_PAGE", self.centered),
        ):
            if control in boxes:
                control.setFixedWidth(width)
                seconds = control is self.idle_box
                unit = "texts.seconds" if seconds else "timing.minutes"
                control = with_unit(control, unit)
            if not isinstance(control, Switch):
                column.addWidget(setting_card(name, icon, [control]))
                continue
            card = setting_card(name, icon, [control])
            column.addWidget(card)
            statuses.append(card.contentLabel)
            for part in (control, control.indicator):
                part.installEventFilter(self._clicks)
                self._clicks.switches.add(part)
        # Their units are as wide too, or the boxes would not line up.
        units = [box.parentWidget().findChild(BodyLabel) for box in boxes]
        width = max(unit.sizeHint().width() for unit in units)
        for unit in units:
            unit.setFixedWidth(width)
        # Say what it does, or why it does nothing now.
        _, _, self.follow_status, self.focus_status, _ = statuses
        column.addSpacing(30)
        column.addWidget(self.programs)
        column.addStretch(1)
        # Below what scrolls, so that it can always be seen, and nothing moves
        # when it appears.
        self._message = QWidget()
        page_layout(self._message).addWidget(self.unsaved)
        self._message.layout().setContentsMargins(24, 4, 24, 24)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.area, 1)
        layout.addWidget(self._message)

        self.manual.checkedChanged.connect(
            lambda checked: setattr(settings, "manual_timing", checked)
        )
        self.automatic.checkedChanged.connect(
            lambda checked: setattr(settings, "automatic_timing", checked)
        )
        self.idle_box.valueChanged.connect(
            lambda value: setattr(settings, "idle_seconds", value)
        )
        self.break_box.valueChanged.connect(
            lambda value: setattr(settings, "break_minutes", value)
        )
        self.follow.checkedChanged.connect(
            lambda checked: setattr(settings, "manual_follows", checked)
        )
        self.focus.checkedChanged.connect(
            lambda checked: setattr(settings, "focus_mode", checked)
        )
        self.remind_box.valueChanged.connect(
            lambda value: setattr(settings, "remind_minutes", value)
        )
        # After Enter, or when the focus leaves it.
        self.title_field.editingFinished.connect(self._save_title)
        self.centered.checkedChanged.connect(
            lambda checked: setattr(settings, "remind_centered", checked)
        )
        self.programs.arranged.connect(self._settle)
        settings.changed.connect(self._update)
        self._update()

    def set_accent(self, accent: QColor) -> None:
        switches = self.manual, self.automatic, self.follow, self.focus, self.centered
        for switch in switches:
            switch.setCheckedIndicatorColor(accent, accent)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.area.widget().setMinimumHeight(0)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.area.widget().setMinimumHeight(0)

    def _update(self) -> None:
        """Show the settings, which can also change without the page."""
        for switch, checked in (
            (self.manual, self._settings.manual_timing),
            (self.automatic, self._settings.automatic_timing),
            (self.follow, self._settings.manual_follows),
            (self.focus, self._settings.focus_mode),
            (self.centered, self._settings.remind_centered),
        ):
            # Only the user changes the settings here.
            with QSignalBlocker(switch):
                switch.setChecked(checked)
        for box, minutes in (
            (self.idle_box, self._settings.idle_seconds),
            (self.break_box, self._settings.break_minutes),
            (self.remind_box, self._settings.remind_minutes),
        ):
            # Otherwise, what is being typed would be lost.
            if box.value() != minutes:
                with QSignalBlocker(box):
                    box.setValue(minutes)
        title = self._settings.remind_title
        # Otherwise, what is being typed would be lost.
        if not self.title_field.isModified() and self.title_field.text() != title:
            self.title_field.setText(title)
        # Without programs, nothing is drawing, and the time would never run.
        follow_status = "timing.follow_hint"
        if not self._settings.programs:
            follow_status = "timing.follow_no_programs"
        self.follow_status.setText(STRINGS[follow_status])
        # It needs what automatic timing checks.
        focus_status = "timing.focus_hint"
        if not self._settings.automatic_timing:
            focus_status = "timing.focus_off"
        elif not self._settings.programs:
            focus_status = "timing.focus_no_programs"
        self.focus_status.setText(STRINGS[focus_status])
        self.programs.set_names(list(self._settings.programs))
        unsaved = self._settings.unsaved
        if self._message.isVisible() and not unsaved:
            # Otherwise, everything could move when there is more space again,
            # and a click could change a switch instead.
            top = self.area.verticalScrollBar().value()
            self.area.widget().setMinimumHeight(top + self.height())
        self._message.setVisible(unsaved)
        if unsaved:
            # This is not needed any more, as soon as the message has its
            # space.
            self.layout().activate()
            self.area.widget().setMinimumHeight(0)

    def _save_title(self) -> None:
        # Qt also reports this when nothing was typed.
        if self.title_field.isModified():
            # From now on, it shows what the settings made of it.
            self.title_field.setModified(False)
            self._settings.remind_title = self.title_field.text()

    def _choose_program(self) -> None:
        try:
            path = self.file_dialog.choose(
                int(self.window().winId()),
                STRINGS["programs.choose"],
                STRINGS["options.add"],
                [(STRINGS["programs.types"], "*.exe;*.lnk")],
            )
        except OSError:
            self._tell("programs.cannot_choose")
            return
        finally:
            # A quick second click on its button would reach the page.
            self._clicks.block()
        if path is not None:
            self._add(path)

    def _add(self, path: str) -> None:
        name = program_name(path)
        # Others could have changed while the window was open.
        programs = self._settings.known_programs()
        if name is None:
            self._tell("programs.unknown", name=PureWindowsPath(path).name)
        elif programs is None:
            self._tell("programs.unreadable")
        elif name.lower() in {program.lower() for program in programs}:
            self._tell("programs.listed", name=name)
        elif len(programs) >= MAX_PROGRAMS:
            self._tell("programs.full", count=MAX_PROGRAMS)
        else:
            self._settings.programs = (*programs, name)
            (row,) = [row for row in self.programs.rows if row.name == name]
            self._settle(row)

    def _tell(self, key: str, **values: object) -> None:
        if "name" in values:
            values["name"] = shorten(str(values["name"]))
        title = STRINGS[f"{key}_title"].format(**values)
        # Some titles say it all.
        text = STRINGS.get(f"{key}_text", "").format(**values)
        tell(self.window(), self._clicks, title, text)

    def _ask_to_delete(self, name: str, _: str) -> None:
        ask(
            self.window(),
            self._clicks,
            STRINGS["programs.delete_title"].format(name=shorten(name)),
            STRINGS["programs.delete_text"],
            STRINGS["options.delete"],
            lambda: self._delete(name),
        )

    def _delete(self, name: str) -> None:
        # Others could have changed while the question was open.
        programs = tuple(x for x in self._settings.programs if x != name)
        self._settings.programs = programs

    def _settle(self, shown: QWidget | None) -> None:
        self.area.widget().setMinimumHeight(0)
        controls = [self.manual.indicator, self.automatic.indicator]
        controls += [self.idle_box, self.break_box, self.follow.indicator]
        controls += [self.focus.indicator, self.remind_box]
        controls += [self.title_field, self.centered.indicator]
        self.area.settle(shown, controls + self.programs.focus_widgets())
