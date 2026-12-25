import ctypes
import os
import sys
from pathlib import Path

from PySide6.QtCore import QLocale, QSize
from PySide6.QtWidgets import QApplication, QMessageBox

from godraw import strings
from godraw.activity import in_front, is_drawing
from godraw.autostart import Autostart, start_command
from godraw.backup import Backups
from godraw.days import day_start, use_day_start
from godraw.file_lock import AlreadyLockedError
from godraw.floating_window import FloatingWindow
from godraw.main_window import MainWindow
from godraw.options import Options
from godraw.reminder_window import ReminderWindow
from godraw.reopen import ReopenServer, reopen
from godraw.running import mark_running
from godraw.sections import Sections
from godraw.session import SAVE_ERRORS, Session
from godraw.settings import Settings
from godraw.stacking import watch_front
from godraw.strings import STRINGS
from godraw.theme import (
    apply_color_scheme,
    handwriting,
    own,
    style,
    use_fonts,
    use_handwriting,
    use_style,
)
from godraw.timer import State
from godraw.tray import Tray
from godraw.timer_controller import (
    OPEN_ERRORS,
    TimerController,
    error_text,
    open_session,
)
from godraw.uninstall import find_uninstaller, start_uninstaller
from godraw.updates import Updates, start_installer


def show_error(text: str) -> None:
    QMessageBox.critical(None, STRINGS["app.name"], text)


def system_languages() -> list[str]:
    """Return what Windows itself is shown in, before what else the user
    reads."""
    return QLocale.system().uiLanguages()


def names_used(session: Session) -> bool:
    """Return whether a record, or time that becomes one, may have a category
    or a step."""
    timer = session.timer
    try:
        # Time without them can still get those that are selected later.
        started = timer.state is not State.IDLE
        return started or any(timer.label) or bool(session.load_records(1))
    except SAVE_ERRORS:
        # Not known, so they may.
        return True


def main() -> int:
    # Until the process ends, so that GoDraw is not replaced or removed while
    # it runs.
    mark_running()
    # Otherwise, the taskbar would show the icon of Python.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        STRINGS["app.name"]
    )
    app = QApplication(sys.argv)
    # It continues without windows, until it exits from a menu.
    app.setQuitOnLastWindowClosed(False)
    style_hints = app.styleHints()
    style_hints.colorSchemeChanged.connect(apply_color_scheme)
    apply_color_scheme(style_hints.colorScheme())

    folder = Path(os.environ["LOCALAPPDATA"]) / "GoDraw"
    path = folder / "records.db"
    settings = Settings(folder / "settings.ini")
    language = strings.choose(settings.language, system_languages())
    # The categories and steps that are not the user's own, with the names
    # that they last had. Those of this language, if that is not known.
    strings.use(settings.shown_language or language)
    names = settings.options
    # Before anything is written, also that the records cannot be opened.
    strings.use(language)
    use_style(settings.style)
    use_handwriting(settings.handwriting)
    use_fonts(language)
    # Before any time is recorded, which keeps the hour that it began with.
    use_day_start(settings.day_start)
    try:
        session = open_session(
            path, lambda: is_drawing(settings.programs, settings.idle_seconds)
        )
    except OPEN_ERRORS as error:
        if isinstance(error, AlreadyLockedError) and reopen(folder):
            return 0
        reason = error_text(error)
        show_error(STRINGS["error.cannot_open"].format(reason=reason, path=path))
        return 1

    def keep_names(names: Options) -> None:
        """Make them the user's own if they are in use, and another language
        would otherwise give them other names. Records keep theirs."""
        if settings.options != names and names_used(session):
            settings.options = names

    # Settings that could not be read are not the user's. Saving one now
    # would also save the others like that, once the file can be written.
    if settings.readable:
        keep_names(names)
        if settings.shown_language != language:
            settings.shown_language = language
    # Before the windows, so that it can already be asked while they are created.
    reopen_server = ReopenServer(folder)
    # A dialog after the event loop would otherwise still answer.
    app.aboutToQuit.connect(reopen_server.close)
    # Once a day, as the records are before this run saves anything. If it
    # fails, the app works as usual. The folder can be slow, so only now that
    # opening GoDraw again gets an answer, and not an error.
    backups = Backups(session, settings, folder)
    backups.back_up()

    window = FloatingWindow()
    window.set_sizes(settings.bar_size, settings.panel_size)
    window.set_position(settings.bar_position)

    def keep_bar_size(size: QSize) -> None:
        settings.bar_size = size

    def keep_panel_size(size: QSize) -> None:
        settings.panel_size = size

    def keep_position() -> None:
        settings.bar_position = window.bar_position()
        # Windows can shut down while the main window is open.
        main_window.keep_size()
        # Now, because Windows may end the process when it shuts down.
        settings.save()

    def keep_sections(sections: Sections) -> None:
        # The panel and the list of the main window are then given them.
        settings.sections = sections

    window.panel.sections_chosen.connect(keep_sections)
    window.bar_size_chosen.connect(keep_bar_size)
    window.panel_size_chosen.connect(keep_panel_size)
    controller = TimerController(session, window, settings.options)
    shutting_down = []
    # Windows wants to shut down or log off, which can still be cancelled.
    app.commitDataRequest.connect(lambda _: shutting_down.append(True))
    # Then it was cancelled, if the user still can exit the app.
    window.exit_requested.connect(lambda: shutting_down.clear())
    app.commitDataRequest.connect(lambda _: controller.save())
    # Also sent when Windows really shuts down, and may then end the process.
    app.aboutToQuit.connect(controller.close)
    # Where the bar is now, for the next start.
    app.aboutToQuit.connect(keep_position)
    # After the records, because it can wait for other programs.
    app.aboutToQuit.connect(settings.close)
    window.show()

    frozen = getattr(sys, "frozen", False)
    autostart = Autostart(start_command(sys.executable, sys.argv[0], frozen))
    try:
        # If GoDraw was moved or installed in another way since the user
        # turned this on, Windows would otherwise start what is gone.
        autostart.update()
    except OSError:
        # The page says what Windows has, or that this is not known.
        pass
    uninstaller = find_uninstaller(sys.executable, frozen)
    # Whether the records go too, once the user wants to uninstall GoDraw.
    uninstalls: list[bool] = []

    def uninstall(discards: bool) -> None:
        uninstalls.append(discards)
        window.exit_requested.emit()

    # Only a GoDraw that was installed can be updated here. Another one
    # looks for no newer release, and has nothing about one on its page.
    updates = Updates(settings) if uninstaller else None
    # The installer of a newer version, once it is there to be run.
    installers: list[Path] = []

    def update(version: str, installer: Path) -> None:
        installers.append(installer)
        window.exit_requested.emit()

    main_window = MainWindow(
        settings,
        session.load_records,
        controller.edit_record,
        autostart,
        session.load_sums,
        session.load_heat,
        backups,
        session.export,
        controller.delete_record,
        controller.ends_timing,
        session.add_record,
        controller.change_records,
        controller.delete_records,
        session.load_day_parts,
        uninstall if uninstaller else None,
        updates,
    )
    # The window for choosing a program has its own loop, which would keep
    # the app open. When Windows shuts down, it closes after the records
    # were saved.
    dialog = main_window.file_dialog
    window.exit_requested.connect(dialog.close)
    window.exit_requested.connect(app.quit)
    app.commitDataRequest.connect(lambda _: dialog.close())
    window.main_window_requested.connect(main_window.open)
    controller.records_changed.connect(main_window.records_changed)
    reopen_server.reopened.connect(window.show)
    reopen_server.reopened.connect(main_window.open)
    tray = Tray(window, main_window, settings)
    controller.refreshed.connect(tray.set_state)
    # Like the server, it could otherwise still be used during a dialog.
    app.aboutToQuit.connect(tray.hide)
    tray.show()
    if backups.warn():
        # The page that says it may never be opened.
        tray.showMessage(
            STRINGS["app.name"],
            STRINGS["tray.backup_failed"],
            Tray.MessageIcon.Warning,
        )
    if updates:
        updates.found.connect(tray.tell_update)
        updates.downloaded.connect(update)
        # A minute from now, and then again and again.
        updates.start()
    popup = ReminderWindow()
    popup.dismissed.connect(session.reminder.dismiss)

    def remind(*_) -> None:
        # How long it really was, also while it stays open.
        popup.set_minutes(session.reminder.idle_minutes)
        popup.setVisible(session.reminder.due)

    # After every check, and when the settings change.
    controller.refreshed.connect(remind)
    app.aboutToQuit.connect(popup.close)

    def apply_language() -> None:
        language = strings.choose(settings.language, system_languages())
        if language == strings.language():
            return
        # Like at the start: the texts are in another language than the
        # last one if the settings could not be read then.
        strings.use(settings.shown_language or strings.language())
        names = settings.options
        # Before anything is saved or hidden, which comes here again.
        strings.use(language)
        keep_names(names)
        settings.shown_language = language
        # Before the texts are written, which are fitted to their room.
        use_fonts(language)
        if own():
            # Its handwriting has another size in each language.
            window.restyle()
        for part in (window, controller, tray, popup, main_window):
            part.retranslate()

    def place_window() -> None:
        # Above all others, unless that is only wanted while a program to
        # draw with is in front. Nothing is read otherwise.
        window.stay_on_top(
            not settings.top_when_drawing or in_front(settings.programs)
        )

    # At once, and not only when the timing looks at what is in front.
    app.aboutToQuit.connect(watch_front(place_window))

    def keep_below_main_window(used: bool) -> None:
        # First with what is in front now, which changes with this. The
        # window would otherwise be above all others for a moment.
        place_window()
        window.stay_below(main_window if used else None)

    # The floating window is above all others, which would also cover the
    # main window while the user works in it.
    main_window.used_changed.connect(keep_below_main_window)

    def apply_style() -> None:
        wanted = settings.style, settings.handwriting
        if wanted != (style(), handwriting()):
            use_style(settings.style)
            use_handwriting(settings.handwriting)
            # Before the texts are written again, which are fitted to their
            # room.
            use_fonts(strings.language())
            for part in (window, controller, main_window, popup):
                part.restyle()

    def apply_settings() -> None:
        # First, so that nothing else can stop it from being turned off.
        controller.set_timing(
            settings.manual_timing, settings.automatic_timing, settings.break_minutes
        )
        # Without programs, nothing is drawing, and manual time would never run.
        session.set_following(settings.manual_follows and bool(settings.programs))
        # Before the texts that the rest writes.
        apply_language()
        apply_style()
        if settings.day_start != day_start():
            use_day_start(settings.day_start)
            # Today can be another day in the statistics and the heat map.
            main_window.records_changed()
        # Without programs, nothing is drawing, and it would always remind.
        session.set_reminder(
            settings.focus_mode and bool(settings.programs),
            settings.remind_minutes,
        )
        popup.set_title(settings.remind_title)
        popup.set_centered(settings.remind_centered)
        window.set_appearance(settings.transparency, settings.blur)
        window.set_hover_expand(settings.hover_expand)
        place_window()
        controller.set_options(settings.options)
        controller.set_texts(settings.texts)
        window.panel.set_sections(settings.sections)

    settings.changed.connect(apply_settings)
    apply_settings()
    code = app.exec()
    error = controller.close()
    # A dialog would block the shutdown.
    if shutting_down:
        return code
    if error:
        # Nothing is uninstalled or installed then, so that the user can
        # look at it.
        show_error(error)
    elif uninstalls:
        try:
            start_uninstaller(uninstaller, uninstalls[0])
        except OSError:
            show_error(STRINGS["error.cannot_uninstall"])
    elif installers:
        try:
            start_installer(installers[0])
        except OSError:
            show_error(STRINGS["error.cannot_update"])
    return code


if __name__ == "__main__":
    sys.exit(main())
