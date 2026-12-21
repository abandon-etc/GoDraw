"""The page for settings of the whole app."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtGui import QAction, QColor, QShowEvent

from godraw.autostart import Autostart
from godraw import strings
from godraw.backup import Backups
from godraw.buttons import Button
from godraw.clicks import ClickFilter
from godraw.controls import ErrorBar, ScrollPage, Switch, setting_card
from godraw.days import START_HOURS
from godraw.file_dialog import FileDialog
from godraw.labels import CaptionLabel
from godraw.menus import Menu, MenuButton
from godraw.question import ask
from godraw.settings import STYLES, Settings
from godraw.strings import STRINGS
from godraw.theme import HINT_TEXT


def _bar(name: str) -> ErrorBar:
    return ErrorBar(STRINGS[f"general.{name}"], STRINGS[f"general.{name}_hint"])


class GeneralPage(ScrollPage):
    """Lets the user choose the language of the texts, lets Windows start
    GoDraw when the user signs in, or not, lets the user choose the hour at
    which each day begins, and says where the copies of the records and the
    settings go.

    The button of the first card shows the language that was chosen, or that
    this is left to Windows. Its menu names each language in that language.
    A choice is saved at once.

    The switch shows what Windows has, which is read whenever the page is
    shown or its window is used again. A change is written at once.

    The switch cannot be used by a copy that cannot be started with Windows,
    or while the user has turned GoDraw off in the settings of Windows. A
    note below the card then says why.

    The user can choose another folder for the copies, and go back to the
    first one. The copy of today is then made there at once.

    The last card uninstalls GoDraw, if it was installed. It asks first, and
    then says whether the records and the settings go too.
    """

    def __init__(
        self,
        autostart: Autostart,
        backups: Backups,
        file_dialog: FileDialog,
        settings: Settings,
        uninstall: Callable[[bool], object] | None = None,
    ):
        super().__init__()
        self._settings = settings
        self._autostart = autostart
        self._backups = backups
        # The one of the page for timing, so that only one is open at a time.
        self.file_dialog = file_dialog
        self._clicks = ClickFilter(self)
        # What is chosen for each button text, with Windows first.
        system = STRINGS["general.language_system"]
        self._languages = {"": system, **strings.names()}
        menu = Menu(parent=self)
        for language, name in self._languages.items():
            action = QAction(name, menu)
            action.triggered.connect(lambda _=False, la=language: self._choose(la))
            menu.addAction(action)
        self.language = MenuButton("", menu)
        self.language.setAccessibleDescription(STRINGS["general.language"])
        self.language_card = setting_card(
            "general.language", "LANGUAGE", [self.language]
        )
        # It can also be changed in the file, like every setting.
        settings.changed.connect(self._show_language)
        self._show_language()
        # The looks, by their names, which are the same in every language.
        self._styles = {name: STRINGS[f"general.style_{name}"] for name in STYLES}
        menu = Menu(parent=self)
        for name, text in self._styles.items():
            action = QAction(text, menu)
            action.triggered.connect(lambda _=False, name=name: self._choose_look(name))
            menu.addAction(action)
        self.look = MenuButton("", menu)
        self.look.setAccessibleDescription(STRINGS["general.style"])
        self.look_card = setting_card("general.style", "PALETTE", [self.look])
        settings.changed.connect(self._show_look)
        self._show_look()
        # Whether the own look writes in its handwriting. Only that look
        # has any, so its switch is only there in it.
        self.handwriting = Switch(STRINGS["general.handwriting"])
        # The part of it that has the keys, by a name: they stay on it when
        # the pages are made again for the other fonts.
        self.handwriting_keys = self.handwriting.indicator
        self.handwriting.checkedChanged.connect(self._write_by_hand)
        self.handwriting_card = setting_card(
            "general.handwriting", "FONT", [self.handwriting]
        )
        # The hour at which each day begins, which is written the same way in
        # every language.
        menu = Menu(parent=self)
        for hour in START_HOURS:
            action = QAction(f"{hour}:00", menu)
            action.triggered.connect(lambda _=False, hour=hour: self._begin_day(hour))
            menu.addAction(action)
        self.day_start = MenuButton("", menu)
        self.day_start.setAccessibleDescription(STRINGS["general.day_start"])
        self.day_start_card = setting_card(
            "general.day_start", "HISTORY", [self.day_start]
        )
        settings.changed.connect(self._show_day_start)
        self._show_day_start()
        self.autostart = Switch(STRINGS["general.autostart"])
        self.autostart.checkedChanged.connect(self._change)
        icon = "POWER_BUTTON"
        self.card = setting_card("general.autostart", icon, [self.autostart])
        # Below the card, because its texts cannot have more than one line.
        self.note = CaptionLabel()
        self.note.setTextColor(*HINT_TEXT)
        self.note.setWordWrap(True)
        # What went wrong with reading, and with the last change.
        self.unknown = _bar("unknown")
        self.failed = _bar("failed")

        self.change_folder = Button(STRINGS["general.backup_change"])
        self.change_folder.clicked.connect(self._choose_folder)
        self.backup_card = setting_card(
            "general.backup", "SAVE_COPY", [self.change_folder]
        )
        # The folder, and the day of the last copy.
        self.backup_note = CaptionLabel()
        self.backup_note.setTextColor(*HINT_TEXT)
        self.backup_note.setWordWrap(True)
        # The name of a folder is not HTML.
        self.backup_note.setTextFormat(Qt.TextFormat.PlainText)
        # Below the card, which is too narrow for two buttons in a small
        # window. Only shown while the user's own folder is used.
        self.default_folder = Button(STRINGS["general.backup_default"])
        self.default_folder.clicked.connect(lambda: self._use(None))
        self.backup_failed = _bar("backup_failed")
        self.cannot_choose = _bar("cannot_choose")
        for part in (self.autostart, self.autostart.indicator):
            part.installEventFilter(self._clicks)
            self._clicks.switches.add(part)
        for button in (self.change_folder, self.default_folder):
            button.installEventFilter(self._clicks)

        layout = self.column
        layout.setSpacing(4)
        layout.addWidget(self.language_card)
        layout.addWidget(self.look_card)
        layout.addWidget(self.handwriting_card)
        layout.addSpacing(12)
        for widget in (self.card, self.note, self.unknown, self.failed):
            layout.addWidget(widget)
        # So that the notes and bars above are seen to belong to the first card.
        layout.addSpacing(12)
        layout.addWidget(self.day_start_card)
        layout.addSpacing(12)
        layout.addWidget(self.backup_card)
        layout.addWidget(self.backup_note)
        layout.addWidget(self.default_folder, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.backup_failed)
        layout.addWidget(self.cannot_choose)
        self._uninstall = uninstall
        if uninstall:
            self.uninstall = Button(STRINGS["general.uninstall_button"])
            self.uninstall.clicked.connect(self._ask_to_uninstall)
            self.uninstall.installEventFilter(self._clicks)
            layout.addSpacing(12)
            layout.addWidget(
                setting_card("general.uninstall", "DELETE", [self.uninstall])
            )
        layout.addStretch()
        # The others are shown or hidden when the page is shown.
        self.failed.hide()
        self.cannot_choose.hide()
        # Now that its card is on the page.
        settings.changed.connect(self._show_handwriting)
        self._show_handwriting()

    def set_accent(self, accent: QColor) -> None:
        self.autostart.setCheckedIndicatorColor(accent, accent)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # It can have been changed meanwhile, also by another copy.
        self._read()
        self._show_backups()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowActivate and self.isVisible():
            # The user may come back from the settings of Windows.
            self._read()
        return super().event(event)

    def _show_language(self) -> None:
        self.language.setText(self._languages[self._settings.language])

    def _choose(self, language: str) -> None:
        # Where it is again on the page in the new language, for the keyboard.
        self.language.setFocus()
        self._settings.language = language

    def _show_look(self) -> None:
        self.look.setText(self._styles[self._settings.style])

    def _show_handwriting(self) -> None:
        with QSignalBlocker(self.handwriting):
            self.handwriting.setChecked(self._settings.handwriting)
        self.handwriting_card.setVisible(self._settings.style == STYLES[1])

    def _write_by_hand(self, wanted: bool) -> None:
        # Where it is again on the new page, for the keyboard.
        self.handwriting_keys.setFocus()
        self._settings.handwriting = wanted

    def _choose_look(self, name: str) -> None:
        self.look.setFocus()
        self._settings.style = name

    def _show_day_start(self) -> None:
        self.day_start.setText(f"{self._settings.day_start}:00")

    def _begin_day(self, hour: int) -> None:
        self.day_start.setFocus()
        self._settings.day_start = hour

    def _read(self) -> None:
        """Show what Windows has now, or that this is not known."""
        autostart = self._autostart
        try:
            enabled, blocked = autostart.enabled(), autostart.blocked()
        except OSError:
            enabled = blocked = None
        self.unknown.setVisible(enabled is None)
        usable = bool(autostart.command) and enabled is not None and not blocked
        self.autostart.setEnabled(usable)
        note = "" if autostart.command else "unavailable"
        if autostart.command and blocked:
            note = "blocked"
        self.note.setText(STRINGS[f"general.autostart_{note}"] if note else "")
        self.note.setVisible(bool(note))
        shown = enabled and not blocked
        if enabled is not None and shown != self.autostart.isChecked():
            # Not a change by the user, which would be written.
            with QSignalBlocker(self.autostart):
                self.autostart.setChecked(shown)

    def _change(self, enabled: bool) -> None:
        try:
            self._autostart.set_enabled(enabled)
            failed = False
        except OSError:
            failed = True
        # Also if it worked, so that the switch never shows anything else.
        self._read()
        self.failed.setVisible(failed)

    def _show_backups(self) -> None:
        """Show where the copies go, and how the last one went. This reads
        no folder, which could take long."""
        backups = self._backups
        # A long name can then be broken into lines anywhere.
        folder = "\u200b".join(str(backups.folder))
        lines = [STRINGS["general.backup_folder"].format(folder=folder)]
        if backups.day:
            day = backups.day.isoformat()
            lines.append(STRINGS["general.backup_day"].format(day=day))
        self.backup_note.setText("\n".join(lines))
        self.default_folder.setVisible(backups.chosen)
        self.backup_failed.setVisible(backups.failed)

    def _choose_folder(self) -> None:
        try:
            folder = self.file_dialog.choose(
                int(self.window().winId()),
                STRINGS["general.backup_choose"],
                STRINGS["general.backup_select"],
                [],
            )
            self.cannot_choose.hide()
        except OSError:
            self.cannot_choose.show()
            return
        finally:
            # A quick second click on its button would reach the page.
            self._clicks.block()
        if folder is not None:
            self._use(Path(folder))

    def _use(self, folder: Path | None) -> None:
        self._backups.choose(folder)
        self._show_backups()

    def _ask_to_uninstall(self) -> None:
        ask(
            self.window(),
            self._clicks,
            STRINGS["general.uninstall_title"],
            STRINGS["general.uninstall_text"],
            STRINGS["general.uninstall_button"],
            self._uninstall,
            STRINGS["general.uninstall_discard"],
        )
