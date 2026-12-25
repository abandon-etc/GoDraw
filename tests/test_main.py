import csv
import hashlib
import os
import runpy
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import godraw
import pytest
from fake_github import Answer, Raw, release
from guard import GUARD
from helpers import REOPEN
from PySide6.QtCore import QLocale, QSettings
from sessions import disk, total
from settings_files import programs_after_restart, programs_content

from godraw import file_dialog, running, strings, uninstall
from godraw.options import Options, dump_options, load_options
from godraw.programs import DEFAULT_PROGRAMS
from godraw.records import RecordStore, Source
from godraw.records_page import day_text
from godraw.strings import STRINGS
from godraw.timer_controller import format_time
from godraw.updates import LATEST, installer_url
from godraw.views import format_minutes

# Scripts that start the app must begin with this. So they never read what
# the user is doing, and nothing is drawn until they replace it again. And
# what Windows starts is read from a registry in memory, which is empty.
APP = GUARD + """
import functools
import os
import godraw.__main__ as entry
import godraw.running
from registry import FakeRegistry

# Not the name that the installer of a real GoDraw looks for: while the
# tests run, it would refuse to install or to update the GoDraw of the user.
godraw.running.MUTEX = "GoDraw-running-in-tests"
entry.is_drawing = lambda programs, idle_seconds: False
entry.in_front = lambda programs: True
entry.watch_front = lambda changed: lambda: None
# Not those of this computer, which the texts would then depend on.
entry.system_languages = lambda: os.environ["GODRAW_TESTS_WINDOWS"].split(",")
entry.registry = FakeRegistry()
entry.Autostart = functools.partial(entry.Autostart, registry=entry.registry)


def remember(self, *arguments, create=entry.TimerController.__init__):
    # So that the tests can ask whether automatic timing is running.
    create(self, *arguments)
    entry.controller = self


entry.TimerController.__init__ = remember
"""
# main() creates its own QApplication, so it needs a separate process. It
# starts the timer, waits, and then runs the action. Nothing is shown.
SCRIPT = APP + """
import ctypes, os, sqlite3, sys, time
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication
from godraw.records import RecordStore

def send(window, *message):
    # Like Windows does, but only to this window.
    handle = ctypes.c_void_p(int(window.winId()))
    return ctypes.windll.user32.SendMessageW(handle, *message)

def on_hidden_desktop():
    # The desktop of this thread is one that hidden_desktop.py made. The one
    # that the user sees is called "Default".
    user32 = ctypes.windll.user32
    user32.GetThreadDesktop.restype = ctypes.c_void_p
    desktop = user32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
    name = ctypes.create_unicode_buffer(256)
    user32.GetUserObjectInformationW(
        ctypes.c_void_p(desktop), 2, name, ctypes.sizeof(name), None
    )
    return name.value.startswith("godraw-tests-")

def keep_off_the_screen(window):
    # Only if needed, because Qt ignores windows like this when it quits.
    if QApplication.platformName() == "windows" and not on_hidden_desktop():
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        # Could take the focus, even without being shown.
        window.activateWindow = lambda: None

class Window(entry.FloatingWindow):
    def __init__(self):
        super().__init__()
        keep_off_the_screen(self)
        QTimer.singleShot(0, self.begin)

    shown_at = None

    def begin(self):
        # Only now, so that a slow start does not make the recorded time shorter.
        self.panel.start_button.click()
        QTimer.singleShot(300, self.act)

    blurred = None
    at_first = None

    def showEvent(self, event):
        super().showEvent(event)
        buttons = self.panel.category_buttons
        self.at_first = self.at_first or [b.text() for b in buttons]
        if self.shown_at is None:
            self.shown_at = self.pos()

    def set_appearance(self, transparency, blur):
        super().set_appearance(transparency, blur)
        self.blurred = blur

    def act(self):
        {action}

class MainWindow(entry.MainWindow):
    def __init__(self, *args):
        super().__init__(*args)
        keep_off_the_screen(self)
        entry.settings = args[0]

class Tray(entry.Tray):
    def __init__(self, *args):
        super().__init__(*args)
        entry.tray = self

    def show(self):
        # Otherwise, it would appear in the real taskbar.
        if QApplication.platformName() != "windows":
            super().show()

    def showMessage(self, title, text, icon):
        # Never as a real notification of Windows.
        print("told", ascii(title), ascii(text), icon, flush=True)

class ReminderWindow(entry.ReminderWindow):
    def __init__(self):
        super().__init__()
        keep_off_the_screen(self)
        entry.popup = self

entry.show_error = lambda text: print("ERROR", text)
entry.FloatingWindow = Window
entry.MainWindow = MainWindow
entry.Tray = Tray
entry.ReminderWindow = ReminderWindow
code = entry.main()
print("main returned")
sys.exit(code)
"""
FIND_MAIN_WINDOW = (
    "main = next(w for w in QApplication.topLevelWidgets() "
    "if isinstance(w, entry.MainWindow)); "
)
# Alt+F4 sends this: WM_SYSCOMMAND with SC_CLOSE.
ALT_F4 = "send(self, 0x112, 0xF060, 0)"
TRAY_EXIT = "entry.tray.contextMenu().actions()[-1].trigger()"
# Only offscreen, because this would show a dialog.
ASK_TO_DELETE = FIND_MAIN_WINDOW + (
    "main.open(); entry.settings.options = entry.settings.options._replace("
    "categories=dict(A=['x'])); "
    "main.options.categories.rows[0].delete_button.click(); "
    "QApplication.processEvents(); "
    "assert QApplication.activeModalWidget(); "
)
ASK_TO_DELETE_PROGRAM = FIND_MAIN_WINDOW + (
    "main.open(); main.pages.setCurrentWidget(main.timing); "
    "main.timing.programs.rows[0].delete_button.click(); "
    "QApplication.processEvents(); "
    "assert QApplication.activeModalWidget(); "
)
UNSAVED_NAME = FIND_MAIN_WINDOW + (
    "main.open(); names = main.options.steps; names.add_button.click(); "
    "names.new_row.editor.edit.setText('new'); "
)
SHOW_OWN_STEPS = FIND_MAIN_WINDOW + (
    "main.open(); entry.settings.options = entry.settings.options._replace("
    "categories=dict(A=['x'])); row = main.options.categories.rows[0]; "
    "row.steps_button.click(); section = row.section; "
)
# Also only offscreen.
ASK_FOR_COMMON = SHOW_OWN_STEPS + (
    "section.own_switch.indicator.click(); QApplication.processEvents(); "
    "assert QApplication.activeModalWidget(); "
)
UNSAVED_STEP = SHOW_OWN_STEPS + (
    "section.own.add_button.click(); "
    "section.own.new_row.editor.edit.setText('new'); "
)
# What the menu of a text field calls copying, in the language of now.
MENU_COPY = (
    "from PySide6.QtCore import QPoint; "
    "from godraw.fields import TextField; from godraw.menus import FieldMenu; "
    "field = TextField(); field.setText('a'); field.selectAll(); "
    "menu = FieldMenu(field); menu.exec(QPoint(0, 0), False); "
    "print('copy:', ascii([action.text() for action in menu.actions()][1])); "
    "menu.close(); "
)


THEME_SCRIPT = APP + """
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication
from godraw.theme import is_dark

def check():
    seen = []
    for scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light, Qt.ColorScheme.Dark):
        QApplication.styleHints().colorSchemeChanged.emit(scheme)
        seen.append(is_dark())
    QApplication.exit(0 if seen == [True, False, True] else 1)

class Window(entry.FloatingWindow):
    def __init__(self):
        super().__init__()
        QTimer.singleShot(0, check)

entry.FloatingWindow = Window
sys.exit(entry.main())
"""


DARK_START_SCRIPT = APP + """
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QStyleHints
from PySide6.QtWidgets import QApplication
from godraw.theme import is_dark

QStyleHints.colorScheme = lambda self: Qt.ColorScheme.Dark

class Window(entry.FloatingWindow):
    def __init__(self):
        super().__init__()
        QTimer.singleShot(0, lambda: QApplication.exit(0 if is_dark() else 1))

entry.FloatingWindow = Window
sys.exit(entry.main())
"""


# What the tests tell the app that Windows is shown in.
WINDOWS = "zh-Hans-CN,zh-CN,zh-Hans,zh,en-US"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "GoDraw" / "records.db"


@pytest.fixture
def run_script(tmp_path):
    def run(script, platform="offscreen", code=0, hidden=False, windows=WINDOWS):
        """With hidden, the windows are really shown, on a desktop of Windows
        that is never shown itself. The app is told that Windows is shown in
        these languages, the first one before the others."""
        assert script.startswith(APP)
        command = [sys.executable, "-c", script]
        if hidden:
            assert platform == "windows"
            helper = Path(__file__).with_name("hidden_desktop.py")
            command = [sys.executable, str(helper), *command]
        # Never use the real records, nor the temporary files of the user,
        # where a GoDraw of the user may have an installer.
        temporary = tmp_path / "Temp"
        temporary.mkdir(exist_ok=True)
        environment = dict(
            os.environ,
            LOCALAPPDATA=str(tmp_path),
            TEMP=str(temporary),
            TMP=str(temporary),
            QT_QPA_PLATFORM=platform,
            PYTHONIOENCODING="utf-8",
            GODRAW_TESTS_WINDOWS=windows,
        )
        result = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8",
            # hidden_desktop.py stops what takes longer than 40 seconds.
            timeout=45 if hidden else 15,
            env=environment,
        )
        run.errors = result.stderr
        assert result.returncode == code, result.stderr
        # Errors in slots do not end the app, but are printed.
        assert "Traceback" not in result.stderr, result.stderr
        return result.stdout

    return run


def test_every_script_that_starts_the_app_replaces_detection():
    scripts = [x for x in globals().values() if isinstance(x, str) and "main()" in x]
    assert len(scripts) == 6
    assert all(script.startswith(APP) for script in scripts)
    # Other tests do not start it.
    for file in Path(__file__).parent.glob("*.py"):
        text = file.read_text(encoding="utf-8")
        assert file == Path(__file__) or "__main__" not in text, file.name


def test_app_fails_if_detection_is_not_replaced(run_script):
    # The guard stops the first check before it reads anything.
    action = (
        "from godraw import activity; entry.is_drawing = activity.is_drawing; "
        "self.panel.start_button.click(); "
        "QTimer.singleShot(2200, self.exit_requested.emit)"
    )
    with pytest.raises(AssertionError, match="GetLastInputInfo would read"):
        run_script(SCRIPT.format(action=action))


def assert_saved(path):
    assert 100 <= total(disk(path)[1]) <= 10_000
    RecordStore(path).close()  # Fails if it is still locked.


@pytest.mark.parametrize(
    "action",
    [
        "self.menu.actions()[-1].trigger()",
        "self.menu.actions()[-1].trigger(); self.menu.actions()[-1].trigger()",
        FIND_MAIN_WINDOW + "main.open(); self.menu.actions()[-1].trigger()",
        TRAY_EXIT,
        FIND_MAIN_WINDOW + "main.open(); " + TRAY_EXIT,
        FIND_MAIN_WINDOW + "main.open(); self.hide(); " + TRAY_EXIT,
        "self.hide(); " + TRAY_EXIT,
        ASK_TO_DELETE + TRAY_EXIT,
        ASK_TO_DELETE + "self.menu.actions()[-1].trigger()",
        ASK_TO_DELETE_PROGRAM + TRAY_EXIT,
        ASK_TO_DELETE_PROGRAM + "self.menu.actions()[-1].trigger()",
        UNSAVED_NAME + TRAY_EXIT,
        ASK_FOR_COMMON + TRAY_EXIT,
        ASK_FOR_COMMON + "self.menu.actions()[-1].trigger()",
        UNSAVED_STEP + TRAY_EXIT,
    ],
)
def test_every_way_to_exit_saves_the_running_time(run_script, path, action):
    output = run_script(SCRIPT.format(action=action))
    assert "main returned" in output
    assert "ERROR" not in output
    assert_saved(path)


# What was read while the window was closed is printed before it is opened.
CLOSED = (
    "main.close(); {}; QApplication.processEvents(); "
    "print('while closed', page.isVisible(), page.isHidden(), len(page.rows)); "
    "main.open(); "
)


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
@pytest.mark.parametrize("reopen", [CLOSED, "{}; "])
def test_main_window_shows_the_records_that_are_saved(
    run_script, path, platform, reopen
):
    show = (
        "page = main.records; QApplication.processEvents(); "
        "print('first page', main.pages.currentWidget() is page, page.isVisible()); "
        "print('days', ascii([header.text() for header in page.headers])); "
        "print('rows', ascii([(row.record.id, row.record.source.value, "
        "row.title.text(), row.record.duration_ms) for row in page.rows])); "
        "print('cards', ascii([(card.title.text(), card.duration.text()) "
        "for card in self.panel.record_cards])); "
    )
    # Nothing at first. Then, what was finished while it was closed, or
    # while it shows the page.
    finish = reopen.format("self.panel.finish_button.click()")
    action = FIND_MAIN_WINDOW + (
        "main.open(); " + show + "print('empty', not page.rows); "
    ) + finish + show + TRAY_EXIT
    lines = run_script(SCRIPT.format(action=action), platform).splitlines()
    # After what the library prints.
    lines = lines[lines.index("first page True True") :]
    store = RecordStore(path)
    (saved,) = store.load_records()
    store.close()
    assert saved.source == Source.MANUAL
    assert 100 <= saved.duration_ms <= 10_000
    nothing = STRINGS["records.nothing"]
    row = (saved.id, "manual", nothing, saved.duration_ms)
    # The page of a closed window is not hidden itself, but it reads nothing.
    closed = ["while closed False False 0"] if reopen == CLOSED else []
    assert lines == [
        "first page True True",
        "days []",
        "rows []",
        "cards []",
        "empty True",
        *closed,
        "first page True True",
        f"days {ascii([day_text(saved.day)])}",
        f"rows {ascii([row])}",
        f"cards {ascii([(nothing, format_time(saved.duration_ms))])}",
        "main returned",
    ]


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
def test_main_window_changes_a_record_that_is_saved(run_script, path, platform):
    rows = (
        "QApplication.processEvents(); "
        "print('rows', ascii([row.title.text() for row in page.rows])); "
    )
    show = rows + (
        "print('cards', ascii([card.title.text() "
        "for card in self.panel.record_cards])); "
    )
    action = FIND_MAIN_WINDOW + (
        "from PySide6.QtTest import QTest; "
        "main.open(); page = main.records; "
        "self.panel.finish_button.click(); " + show + "row = page.rows[0]; "
        "statistics = 'print(\\'statistics\\', ascii([line.full_name for line "
        "in page.statistics.lines]), type(page._sums.__self__).__name__, "
        "ascii(page.heat.summary.text()), type(page._heat.__self__).__name__, "
        "page.heat.squares._details.__name__); '; "
        "exec(statistics); "
        "row.edit.click(); editor = page.editor; "
        "print('editor', editor.isVisible(), editor.record == row.record); "
        "editor.category_buttons[1].click(); editor.step_buttons[0].click(); "
        "editor.save_button.click(); "
        "print('closed', page.editor, [n for n, bar in page.problems.items() "
        "if bar.isVisible()]); "
        # So that the other window says what this did to the timing.
        "print('through', type(page._edit.__self__).__name__); "
        # The page shows it at once, and the other window after its next tick.
        # That tick may be due already, so the cards are only looked at then.
        + rows + "exec(statistics); QTest.qWait(1200); " + show
    ) + TRAY_EXIT
    lines = run_script(SCRIPT.format(action=action), platform).splitlines()
    nothing = STRINGS["records.nothing"]
    lines = lines[lines.index(f"rows {ascii([nothing])}") :]
    store = RecordStore(path)
    (saved,) = store.load_records()
    store.close()
    label = STRINGS["picker.categories"][1], STRINGS["picker.steps"][0]
    assert (saved.category, saved.step) == label
    assert saved.source == Source.MANUAL
    changed = " · ".join(label)
    days = STRINGS["heat.days"].format(days=1)
    assert lines == [
        f"rows {ascii([nothing])}",
        f"cards {ascii([nothing])}",
        f"statistics {ascii([nothing])} Session {ascii(days)} Session load_day_parts",
        "editor True True",
        "closed None []",
        "through TimerController",
        f"rows {ascii([changed])}",
        f"statistics {ascii([label[0]])} Session {ascii(days)} Session load_day_parts",
        f"rows {ascii([changed])}",
        f"cards {ascii([changed])}",
        "main returned",
    ]


# Only offscreen, because the other platform would draw what scrolls.
def test_main_window_changes_the_time_of_a_record_and_adds_one(run_script, path):
    problems = "[n for n, bar in page.problems.items() if bar.isVisible()]"
    action = FIND_MAIN_WINDOW + (
        "from PySide6.QtCore import QTime; "
        "main.open(); page = main.records; "
        "self.panel.finish_button.click(); QApplication.processEvents(); "
        "page.rows[0].edit.click(); editor = page.editor; "
        "editor.start_field.setTime(QTime(1, 0)); "
        "editor.duration_field.setTime(QTime(0, 30)); "
        f"editor.save_button.click(); print('changed', page.editor, {problems}); "
        "page.add_button.click(); editor = page.editor; "
        "print('new', editor.record, editor.delete_button); "
        "editor.category_buttons[0].click(); "
        "editor.start_field.setTime(QTime(3, 0)); "
        "editor.duration_field.setTime(QTime(1, 15)); "
        f"editor.save_button.click(); print('added', page.editor, {problems}); "
        "QApplication.processEvents(); "
        "print('rows', ascii([(row.title.text(), row.when.text(), "
        "row.source.text()) for row in page.rows])); "
        # The time of the manual card, and how a new record is saved.
        "print('through', type(page._edit.__self__).__name__, "
        "type(page._add.__self__).__name__); "
    ) + TRAY_EXIT
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    lines = lines[next(i for i, line in enumerate(lines) if line.startswith("changed")) :]
    category = STRINGS["picker.categories"][0]
    manual, nothing = STRINGS["records.manual"], STRINGS["records.nothing"]
    rows = [
        (category, "03:00 \u2013 04:15", manual),
        (nothing, "01:00 \u2013 01:30", manual),
    ]
    assert lines == [
        "changed None []",
        "new None None",
        "added None []",
        f"rows {ascii(rows)}",
        "through TimerController Session",
        "main returned",
    ]
    store = RecordStore(path)
    added, changed = store.load_records()
    store.close()
    for record, label, clock, minutes in (
        (added, (category, ""), "03:00:00", 75),
        (changed, ("", ""), "01:00:00", 30),
    ):
        assert record.source == Source.MANUAL
        assert (record.category, record.step) == label
        start = datetime.fromtimestamp(record.started_at / 1000)
        assert start.strftime("%H:%M:%S") == clock
        assert record.day == start.date().isoformat()
        assert record.duration_ms == record.ended_at - record.started_at
        assert record.duration_ms == minutes * 60_000
    assert added.session_id != changed.session_id


# Only offscreen, like changing the time of a record.
def test_main_window_changes_selected_records_together(run_script, path):
    problems = "[n for n, bar in page.problems.items() if bar.isVisible()]"
    action = FIND_MAIN_WINDOW + (
        "from PySide6.QtCore import QTime; "
        "main.open(); page = main.records; "
        "self.panel.finish_button.click(); QApplication.processEvents(); "
        "page.add_button.click(); editor = page.editor; "
        "editor.start_field.setTime(QTime(3, 0)); "
        "editor.duration_field.setTime(QTime(1, 15)); "
        "editor.save_button.click(); QApplication.processEvents(); "
        "page.select_button.click(); "
        "[row.check.click() for row in page.rows]; "
        "page.change_selected_button.click(); editor = page.editor; "
        "print('editor', editor.count, editor.record, editor.date_field); "
        "editor.category_buttons[1].click(); editor.step_buttons[0].click(); "
        "editor.save_button.click(); "
        f"print('changed', page.editor, page.selecting, {problems}); "
        "QApplication.processEvents(); "
        "print('rows', ascii([row.title.text() for row in page.rows])); "
        # Like the button of the other window, if automatic time is going on.
        "print('through', type(page._change_all.__self__).__name__); "
    ) + TRAY_EXIT
    output = run_script(SCRIPT.format(action=action)).splitlines()
    lines = output[next(i for i, x in enumerate(output) if x.startswith("editor")) :]
    label = STRINGS["picker.categories"][1], STRINGS["picker.steps"][0]
    title = " · ".join(label)
    assert lines == [
        "editor 2 None None",
        "changed None False []",
        f"rows {ascii([title, title])}",
        "through TimerController",
        "main returned",
    ]
    store = RecordStore(path)
    records = store.load_records()
    store.close()
    assert [(r.category, r.step) for r in records] == [label, label]
    assert [r.source for r in records] == [Source.MANUAL, Source.MANUAL]
    # Each in its own session, so they stay two records.
    assert records[0].session_id != records[1].session_id


# Only offscreen, because this shows a question.
def test_main_window_deletes_selected_records_together(run_script, path):
    problems = "[n for n, bar in page.problems.items() if bar.isVisible()]"
    add = (
        "page.add_button.click(); editor = page.editor; "
        "editor.start_field.setTime(QTime({hour}, 0)); "
        "editor.duration_field.setTime(QTime(0, 30)); "
        "editor.category_buttons[{category}].click(); "
        "editor.save_button.click(); QApplication.processEvents(); "
    )
    action = FIND_MAIN_WINDOW + (
        "from PySide6.QtCore import QTime; "
        "main.open(); page = main.records; "
        "self.panel.finish_button.click(); QApplication.processEvents(); "
        + add.format(hour=1, category=0)
        + add.format(hour=2, category=1)
        + "page.select_button.click(); "
        # The two that were added, and not the one that was finished.
        "[row.check.click() for row in page.rows if row.record.category]; "
        "page.delete_selected_button.click(); QApplication.processEvents(); "
        "box = QApplication.activeModalWidget(); "
        "print('question', ascii(box.title.text()), ascii(box.text.text()), "
        "box.parentWidget() is main); "
        "box.line.itemAt(1).widget().click(); "
        f"print('deleted', page.selecting, {problems}); "
        "QApplication.processEvents(); "
        "print('rows', ascii([row.title.text() for row in page.rows])); "
        # Like the button of the other window, if automatic time is going on.
        "print('through', type(page._delete_all.__self__).__name__); "
    ) + TRAY_EXIT
    output = run_script(SCRIPT.format(action=action)).splitlines()
    lines = output[next(i for i, x in enumerate(output) if x.startswith("question")) :]
    title = STRINGS["records.delete_all_title"].format(count=2)
    text = STRINGS["records.delete_all_text"].format(duration="1:00:00")
    nothing = STRINGS["records.nothing"]
    assert lines == [
        f"question {ascii(title)} {ascii(text)} True",
        "deleted False []",
        f"rows {ascii([nothing])}",
        "through TimerController",
        "main returned",
    ]
    store = RecordStore(path)
    (kept,) = store.load_records()
    store.close()
    assert (kept.source, kept.category, kept.step) == (Source.MANUAL, "", "")


# Only offscreen, because this shows a question.
def test_main_window_deletes_a_record_that_is_saved(run_script, path):
    rows = "QApplication.processEvents(); print('rows', len(page.rows)); "
    show = rows + "print('cards', len(self.panel.record_cards)); "
    action = FIND_MAIN_WINDOW + (
        "from PySide6.QtTest import QTest; "
        "main.open(); page = main.records; "
        "self.panel.finish_button.click(); " + show + "page.rows[0].edit.click(); "
        "page.editor.delete_button.click(); QApplication.processEvents(); "
        "box = QApplication.activeModalWidget(); "
        "print('question', ascii(box.title.text()), box.parentWidget() is main); "
        "box.line.itemAt(1).widget().click(); "
        "print('closed', page.editor, [n for n, bar in page.problems.items() "
        "if bar.isVisible()]); "
        # So that the other window says what this did to the timing.
        "print('through', type(page._delete.__self__).__name__, "
        "type(page._ends_timing.__self__).__name__); "
        # The page shows it at once, and the other window after its next tick.
        # That tick may be due already, so the cards are only looked at then.
        + rows + "QTest.qWait(1200); " + show
    ) + TRAY_EXIT
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    lines = lines[lines.index("rows 1") :]
    store = RecordStore(path)
    assert store.load_records() == []
    store.close()
    assert lines == [
        "rows 1",
        "cards 1",
        f"question {ascii(STRINGS['records.delete_title'])} True",
        "closed None []",
        "through TimerController TimerController",
        "rows 0",
        "rows 0",
        "cards 0",
        "main returned",
    ]


# Only offscreen, because this shows the editor beside the floating window.
def test_popup_of_a_recent_record_changes_it_in_the_file(run_script, path):
    action = FIND_MAIN_WINDOW + (
        "from godraw.record_popup import RecordPopup; "
        "main.open(); page = main.records; "
        "self.panel.finish_button.click(); QApplication.processEvents(); "
        "self.panel.record_cards[0].click(); "
        "popups = [w for w in QApplication.topLevelWidgets() "
        "if isinstance(w, RecordPopup) and w.isVisible()]; "
        "print('popups', len(popups)); popup = popups[0]; "
        "print('editor', popup.record == page.rows[0].record, "
        "popup.editor.delete_button is not None); "
        "popup.editor.category_buttons[1].click(); "
        "popup.editor.save_button.click(); "
        "print('closed', popup.isVisible(), popup.editor.problem.isVisible()); "
        # The page and the cards show it at once.
        "print('rows', ascii([row.title.text() for row in page.rows])); "
        "print('cards', ascii([card.title.text() "
        "for card in self.panel.record_cards])); "
    ) + TRAY_EXIT
    output = run_script(SCRIPT.format(action=action)).splitlines()
    lines = output[next(i for i, x in enumerate(output) if x.startswith("popups")) :]
    category = STRINGS["picker.categories"][1]
    assert lines == [
        "popups 1",
        "editor True True",
        "closed False False",
        f"rows {ascii([category])}",
        f"cards {ascii([category])}",
        "main returned",
    ]
    store = RecordStore(path)
    (saved,) = store.load_records()
    store.close()
    assert (saved.source, saved.category, saved.step) == (Source.MANUAL, category, "")


# Whether the question before the record is deleted is seen: the window of the
# record is above all others, like the floating window.
QUESTION_OF_A_POPUP = """from ctypes import wintypes
        from PySide6.QtTest import QTest
        from godraw.record_popup import RecordPopup
        # Its own, so that the types do not change what the app calls.
        user32 = ctypes.WinDLL("user32")
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        def wait_for(found):
            # Windows can take a while to activate a window when it is busy.
            for _ in range(100):
                if found():
                    return found()
                QTest.qWait(50)
            return found()
        def popups():
            return [
                w for w in QApplication.topLevelWidgets()
                if isinstance(w, RecordPopup) and w.isActiveWindow()
            ]
        # Why a popup closes, if one does: what called it, and what was
        # active then. One list for each try.
        import traceback
        tries, close = [], RecordPopup.close
        def closing(popup):
            active = type(QApplication.activeWindow()).__name__
            tries[-1].append((active, traceback.format_stack(limit=5)))
            return close(popup)
        RecordPopup.close = closing
        self.panel.finish_button.click()
        QTest.qWait(300)
        # Now and then, when the computer is busy, the app loses the
        # activation from outside it, and the popup then closes, as it
        # should. So it is tried a few times.
        found = []
        for _ in range(3):
            tries.append([])
            # One that is still open would only be shown again by the click,
            # instead of being opened.
            if entry.controller.popup:
                entry.controller.popup.close()
            earlier = [w for w in QApplication.topLevelWidgets() if isinstance(w, RecordPopup)]
            # Before the popup is opened, which would otherwise close when
            # this becomes active after it.
            self.activateWindow()
            wait_for(self.isActiveWindow)
            self.panel.record_cards[0].click()
            found = wait_for(popups)
            if len(found) == 1 and all(found[0] is not w for w in earlier):
                break
            found = []
        if not found:
            # What was different. Printed where the test shows it, and the
            # app ends at once instead of after 40 seconds.
            shown = [type(w).__name__ for w in QApplication.topLevelWidgets() if w.isVisible()]
            every = [
                (w.isVisible(), w.isActiveWindow())
                for w in QApplication.topLevelWidgets()
                if isinstance(w, RecordPopup)
            ]
            print(
                "no popup", "panel", self.panel.isVisible(),
                "record", entry.controller.recent_record(0) is not None,
                "shown", shown, "active", type(QApplication.activeWindow()).__name__,
                "self active", self.isActiveWindow(), "popups", every,
                "tries", tries, file=sys.stderr, flush=True,
            )
            self.exit_requested.emit()
        elif len(tries) > 1:
            print("popup after tries", tries, file=sys.stderr, flush=True)
        (popup,) = found
        RecordPopup.close = close
        popup.editor.delete_button.click()
        box = wait_for(QApplication.activeModalWidget)
        QTest.qWait(100)
        # The windows below it, nearest first, until the one of the record.
        window, below = int(box.winId()), False
        while window and not below:
            window = user32.GetWindow(window, 2)
            below = window == int(popup.winId())
        on_top = bool(user32.GetWindowLongW(int(box.winId()), -20) & 8)
        print("question", type(box).__name__, below, on_top)
        box.close()
        QTest.qWait(100)
        """


@pytest.mark.parametrize("style", ["godraw", "windows"])
def test_question_of_a_popup_of_a_record_is_above_it(run_script, path, style):
    """With windows that are really shown, on a desktop that is not."""
    write_settings(path, style=style)
    script = SCRIPT.format(action=QUESTION_OF_A_POPUP + EXIT)
    lines = run_script(script, "windows", hidden=True).splitlines()
    kind = "Question" if style == "godraw" else "QMessageBox"
    assert f"question {kind} True True" in lines, lines


@pytest.mark.parametrize(
    "arguments, code",
    [([], 7), (["--discard-records"], 1), (["--discard-records", "x"], 7), (["x"], 7)],
)
def test_built_program_only_moves_the_records_when_told(monkeypatch, arguments, code):
    """Nothing else starts then, also if that fails."""
    import godraw.__main__ as entry

    monkeypatch.setattr(entry, "main", lambda: 7)
    monkeypatch.setattr(uninstall, "main", lambda: 1)
    monkeypatch.setattr(sys, "argv", ["GoDraw.exe", *arguments])
    with pytest.raises(SystemExit) as ended:
        runpy.run_path(str(Path(__file__).parents[1] / "packaging" / "start.py"))
    assert ended.value.code == code


# Windows asks whether it may shut down, and then does or does not.
SHUTDOWN = "assert send(self, 0x11, 0, 0); send(self, 0x16, {really}, 0); "
# Like a GoDraw that was installed. Its uninstaller only says what was saved
# until it started.
INSTALLED = """
from pathlib import Path

def start_uninstaller(path, discards):
    file = Path(os.environ["LOCALAPPDATA"], "GoDraw/records.db")
    from godraw.records import RecordStore
    # Fails if GoDraw still uses the records.
    store = RecordStore(file)
    print("uninstaller", path, discards, store.load_unfinished() is not None)
    store.close()
    if FAILS:
        raise FileNotFoundError("gone")

def start_installer(path):
    store = RecordStore(Path(os.environ["LOCALAPPDATA"], "GoDraw/records.db"))
    print("installer", path, store.load_unfinished() is not None)
    store.close()
    if FAILS:
        raise FileNotFoundError("gone")

entry.find_uninstaller = lambda executable, frozen: Path("C:/app/unins000.exe")
entry.start_uninstaller = start_uninstaller
entry.start_installer = start_installer
"""
UNINSTALL = FIND_MAIN_WINDOW + (
    "main.open(); page = main.general; main.pages.setCurrentWidget(page); "
    "page.uninstall.click(); QApplication.processEvents(); "
    "box = QApplication.activeModalWidget(); "
    "from PySide6.QtWidgets import QCheckBox, QPushButton; "
    "box.findChild(QCheckBox).setChecked({discards}); "
    "confirm, = [b for b in box.findChildren(QPushButton) if b.text() == {text!r}]; "
    "print('asked'); confirm.click(); "
)


def uninstalling(action, fails=False):
    installed = INSTALLED.replace("FAILS", str(fails))
    return APP + installed + SCRIPT.format(action=action).removeprefix(APP)


@pytest.mark.parametrize("discards", [True, False])
def test_it_is_uninstalled_after_the_time_was_saved(run_script, path, discards):
    action = UNINSTALL.format(discards=discards, text=STRINGS["general.uninstall_button"])
    lines = run_script(uninstalling(action)).splitlines()
    started = str(Path("C:/app/unins000.exe"))
    expected = f"uninstaller {started} {discards} True"
    assert lines[-3:] == ["asked", expected, "main returned"]
    assert_saved(path)


def test_it_is_not_uninstalled_if_the_user_cancels_or_only_exits(run_script, path):
    action = UNINSTALL.format(discards=True, text=STRINGS["options.cancel"])
    # It goes on until it exits.
    action += "print('still', self.isVisible()); " + TRAY_EXIT
    lines = run_script(uninstalling(action)).splitlines()
    assert lines[-3:] == ["asked", "still True", "main returned"]


def test_it_is_not_uninstalled_if_the_time_was_not_saved(run_script, path):
    fail = (
        "def fail(*args): raise OSError('disk problem')\n"
        "        RecordStore.save_unfinished = fail\n        "
    )
    action = UNINSTALL.format(discards=True, text=STRINGS["general.uninstall_button"])
    output = run_script(uninstalling(fail + action))
    assert "ERROR" in output and "asked" in output
    assert "uninstaller" not in output and "main returned" in output


def test_user_is_told_if_the_uninstaller_does_not_start(run_script, path):
    action = UNINSTALL.format(discards=False, text=STRINGS["general.uninstall_button"])
    output = run_script(uninstalling(action, fails=True))
    assert f"ERROR {STRINGS['error.cannot_uninstall']}" in output
    assert_saved(path)


def test_it_is_not_uninstalled_while_windows_shuts_down(run_script, path):
    # Which begins after the user wanted to uninstall it.
    action = (
        "QApplication.instance().aboutToQuit.connect("
        "lambda: print('shuts down', send(self, 0x11, 0, 0))); "
    ) + UNINSTALL.format(discards=False, text=STRINGS["general.uninstall_button"])
    output = run_script(uninstalling(action), "windows", hidden=True)
    lines = output.splitlines()
    assert lines[-3:] == ["asked", "shuts down 1", "main returned"]
    assert_saved(path)


def test_it_is_uninstalled_after_a_shutdown_that_was_cancelled(run_script, path):
    action = SHUTDOWN.format(really=0) + UNINSTALL.format(
        discards=False, text=STRINGS["general.uninstall_button"]
    )
    lines = run_script(uninstalling(action), "windows", hidden=True).splitlines()
    started = f"uninstaller {Path('C:/app/unins000.exe')} False True"
    assert lines[-3:] == ["asked", started, "main returned"]


def test_failed_save_is_told_after_a_shutdown_that_was_cancelled(run_script, path):
    fail = (
        "def fail(*args): raise OSError('disk problem')\n"
        "        RecordStore.save_unfinished = fail\n        "
    )
    action = fail + SHUTDOWN.format(really=0) + TRAY_EXIT
    output = run_script(SCRIPT.format(action=action), "windows", hidden=True)
    assert "ERROR" in output and "disk problem" in output


def test_copy_from_the_source_has_no_uninstaller(run_script, path):
    action = FIND_MAIN_WINDOW + (
        "main.open(); print('uninstalls', hasattr(main.general, 'uninstall')); "
    ) + TRAY_EXIT
    assert "uninstalls False" in run_script(SCRIPT.format(action=action))


# Whether the installer can tell that GoDraw runs (F25).
RUNNING = (
    "found = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, {name!r}); "
    "print('running', bool(found)); ctypes.windll.kernel32.CloseHandle(found); "
)


def test_godraw_of_the_tests_does_not_say_that_a_real_one_is_running(run_script, path):
    # Once, the installer refused to repair the GoDraw of the user while
    # the tests ran.
    setup = (
        "names = []\n"
        "def mark(mark=entry.mark_running):\n"
        "    names.append(godraw.running.MUTEX)\n"
        "    return mark()\n"
        "entry.mark_running = mark\n"
    )
    script = start_with(SCRIPT.format(action="print('marked', names); " + EXIT), setup)
    lines = run_script(script).splitlines()
    assert "marked ['GoDraw-running-in-tests']" in lines
    assert running.MUTEX == "GoDraw-running"


def test_godraw_says_that_it_is_running(run_script, path):
    # Not the real name, which another GoDraw may hold, also one of the
    # tests that run at the same time.
    name = f"GoDraw-test-{uuid.uuid4()}"
    script = SCRIPT.format(action=RUNNING.format(name=name) + EXIT)
    named = f"import godraw.running\ngodraw.running.MUTEX = {name!r}\n"
    lines = run_script(APP + named + script.removeprefix(APP)).splitlines()
    assert "running True" in lines


# What the page for starting with Windows shows, and what the registry has.
GENERAL = (
    "main.open(); page = main.general; main.pages.setCurrentWidget(page); "
    "QApplication.processEvents(); "
    "print('page', list(main.navigation.items)[-1], page.isVisible()); "
    "print('switch', page.autostart.isEnabled(), page.autostart.isChecked()); "
    "print('note', ascii(page.note.text() if page.note.isVisible() else '')); "
    "print('bars', page.unknown.isVisible(), page.failed.isVisible()); "
    "print('registry', ascii(entry.registry.keys)); "
)
WROTE = (
    "print('wrote', sorted({'CreateKeyEx', 'SetValueEx', 'DeleteValue'} "
    "& set(entry.registry.calls))); "
)
RUN = "Software\\Microsoft\\Windows\\CurrentVersion\\Run"


def start_with(script, setup):
    """Return the script with this done just before the app starts."""
    start = "\ncode = entry.main()\n"
    assert script.count(start) == 1
    return script.replace(start, f"\n{setup}{start}")


def from_page(lines):
    return lines[next(i for i, line in enumerate(lines) if line.startswith("page")) :]


def test_app_from_source_code_only_shows_whether_windows_starts_godraw(run_script):
    # It is started with "python -c", so it has no command for Windows.
    action = FIND_MAIN_WINDOW + GENERAL + WROTE + TRAY_EXIT
    setup = f"entry.registry.keys[{RUN!r}] = dict(GoDraw=('other.exe', 1))\n"
    script = start_with(SCRIPT.format(action=action), setup)
    lines = from_page(run_script(script).splitlines())
    registry = {RUN: {"GoDraw": ("other.exe", 1)}}
    assert lines == [
        "page general True",
        "switch False True",
        f"note {ascii(STRINGS['general.autostart_unavailable'])}",
        "bars False False",
        f"registry {ascii(registry)}",
        "wrote []",
        "main returned",
    ]


COMMAND = "C:\\Apps\\GoDraw.exe"


@pytest.mark.parametrize(
    ("before", "after", "on", "wrote"),
    [
        # It was moved, or is installed in another way now.
        (("other.exe", 1), (COMMAND, 1), True, ["CreateKeyEx", "SetValueEx"]),
        ((COMMAND, 1), (COMMAND, 1), True, []),
        # The user has not turned it on.
        (None, None, False, []),
    ],
)
def test_app_lets_windows_start_this_copy_if_it_started_another(
    run_script, before, after, on, wrote
):
    action = FIND_MAIN_WINDOW + (
        # Before the page is opened.
        "print('page before');" + WROTE + GENERAL
        + "page.autostart.indicator.click(); "
        + "print('clicked', page.autostart.isChecked(), ascii(entry.registry.keys)); "
    ) + TRAY_EXIT
    setup = f"entry.start_command = lambda *args: {COMMAND!r}\n"
    setup += f"entry.registry.keys[{RUN!r}] = dict()\n"
    if before:
        setup += f"entry.registry.keys[{RUN!r}]['GoDraw'] = {before!r}\n"
    script = start_with(SCRIPT.format(action=action), setup)
    lines = from_page(run_script(script).splitlines())
    values = {"GoDraw": after} if after else {}
    clicked = {} if on else {"GoDraw": (COMMAND, 1)}
    assert lines == [
        "page before",
        f"wrote {wrote}",
        "page general True",
        f"switch True {on}",
        "note ''",
        "bars False False",
        f"registry {ascii({RUN: values})}",
        f"clicked {not on} {ascii({RUN: clicked})}",
        "main returned",
    ]


def test_app_gives_the_page_how_it_was_really_started(run_script):
    action = FIND_MAIN_WINDOW + (
        "import sys; "
        "print('really', ascii((sys.executable, sys.argv[0], False))); "
        "print('command', main.general._autostart.command); "
    ) + TRAY_EXIT
    setup = (
        "real = entry.start_command\n"
        "entry.start_command = lambda *args: print('asked', ascii(args)) or real(*args)\n"
    )
    lines = run_script(start_with(SCRIPT.format(action=action), setup)).splitlines()
    (asked,) = [line[len("asked ") :] for line in lines if line.startswith("asked ")]
    (really,) = [line[len("really ") :] for line in lines if line.startswith("really ")]
    assert asked == really
    # The program, then the script, and that it is not an installed one.
    program, script, frozen = eval(asked)
    assert Path(program).name.lower() in ("python.exe", "pythonw.exe")
    assert (script, frozen) == ("-c", False)
    # So this one cannot be started with Windows.
    assert "command None" in lines


def test_app_starts_even_if_the_registry_cannot_be_read(run_script, path):
    action = FIND_MAIN_WINDOW + GENERAL + WROTE + TRAY_EXIT
    setup = (
        f"entry.start_command = lambda *args: {COMMAND!r}\n"
        f"entry.registry.keys[{RUN!r}] = dict(GoDraw=('other.exe', 1))\n"
        "entry.registry.problem = 'OpenKey'\n"
    )
    script = start_with(SCRIPT.format(action=action), setup)
    lines = from_page(run_script(script).splitlines())
    registry = {RUN: {"GoDraw": ("other.exe", 1)}}
    assert lines == [
        "page general True",
        "switch False False",
        "note ''",
        "bars True False",
        f"registry {ascii(registry)}",
        "wrote []",
        "main returned",
    ]
    # The timing that was going on is still saved.
    assert_saved(path)


def test_floating_window_is_below_the_main_window_only_while_that_is_used(
    run_script,
):
    setup = (
        "below = []\n"
        "Window.stay_below = lambda self, window: below.append(type(window).__name__)\n"
    )
    action = FIND_MAIN_WINDOW + (
        "print('at first', below); main.open(); QApplication.processEvents(); "
        "print('opened', below); self.activateWindow(); "
        "QApplication.processEvents(); print('other', below); "
    ) + TRAY_EXIT
    lines = run_script(start_with(SCRIPT.format(action=action), setup)).splitlines()
    assert "at first []" in lines
    assert "opened ['MainWindow']" in lines
    assert "other ['MainWindow', 'NoneType']" in lines


def test_exiting_does_not_answer_a_question_or_save_a_name(run_script, tmp_path):
    for action, expected in (
        (ASK_TO_DELETE, "['A'] ['x']"),
        (UNSAVED_NAME, "False"),
        (ASK_FOR_COMMON, "['A'] ['x']"),
        (UNSAVED_STEP, "['A'] ['x']"),
        (ASK_TO_DELETE_PROGRAM, f"programs {DEFAULT_PROGRAMS}"),
    ):
        run_script(SCRIPT.format(action=action + TRAY_EXIT))
        show = (
            "options = entry.settings.options; "
            "print(list(options.categories), options.categories.get('A')); "
            "print('new' in options.steps); "
            "print('programs', entry.settings.programs); "
            "QApplication.quit()"
        )
        output = run_script(SCRIPT.format(action=show))
        assert expected in output.splitlines()


def test_app_does_not_load_the_library_of_fluent_widgets(run_script):
    action = (
        "print('library', sorted(name for name in sys.modules "
        "if name.split('.')[0] == 'qfluentwidgets')); QApplication.quit()"
    )
    output = run_script(SCRIPT.format(action=action))
    assert "library []" in output.splitlines()


def test_menu_of_text_fields_is_translated(run_script):
    action = MENU_COPY + "QApplication.quit()"
    output = run_script(SCRIPT.format(action=action))
    assert f"copy: {ascii(chr(0x590D) + chr(0x5236))}" in output


def test_time_continues_until_it_exits_even_if_all_windows_are_closed(
    run_script, path
):
    action = FIND_MAIN_WINDOW + (
        "main.open(); self.hide(); main.close(); "
        "QTimer.singleShot(600, lambda: ("
        "print('visible', self.isVisible(), main.isVisible()), "
        + TRAY_EXIT
        + "))"
    )
    output = run_script(SCRIPT.format(action=action))
    assert "visible False False" in output
    assert "main returned" in output
    assert_saved(path)
    assert total(disk(path)[1]) >= 800


# A new window would not be blurred.
def test_alt_f4_only_hides_the_floating_window(run_script, path):
    action = (
        "first = int(self.winId()); " + ALT_F4 + "; "
        "QTimer.singleShot(600, lambda: ("
        "print('visible', self.isVisible()), self.show(), "
        "print('same window', int(self.winId()) == first), "
        "self.exit_requested.emit()))"
    )
    output = run_script(SCRIPT.format(action=action), "windows")
    assert "visible False" in output
    assert "same window True" in output
    assert "main returned" in output
    assert_saved(path)
    assert total(disk(path)[1]) >= 800


def test_shutdown_saves_the_running_time_even_without_returning(run_script, path):
    # WM_QUERYENDSESSION must allow the shutdown. Windows may end the process
    # any time after WM_ENDSESSION.
    action = (
        "assert send(self, 0x11, 0, 0); time.sleep(0.5); send(self, 0x16, 1, 0); "
        "print('ended'); sys.stdout.flush(); os.kill(os.getpid(), 7)"
    )
    output = run_script(SCRIPT.format(action=action), "windows", code=7)
    assert "ended" in output
    assert_saved(path)
    assert total(disk(path)[1]) >= 600


@pytest.mark.parametrize("hide", ["", "self.hide(); "])
def test_time_is_saved_before_the_shutdown_and_continues_if_cancelled(
    run_script, path, hide
):
    action = hide + (
        "assert send(self, 0x11, 0, 0); "
        "db = sqlite3.connect(Path(os.environ['LOCALAPPDATA'], 'GoDraw/records.db')); "
        "print('saved', db.execute('SELECT * FROM unfinished').fetchall() != []); "
        "db.close(); send(self, 0x16, 0, 0); "
        "QTimer.singleShot(500, self.exit_requested.emit)"
    )
    output = run_script(SCRIPT.format(action=action), "windows")
    assert "saved True" in output
    assert "main returned" in output
    assert_saved(path)
    assert total(disk(path)[1]) >= 600


@pytest.mark.parametrize(
    ("action", "platform", "reported"),
    [
        ("self.exit_requested.emit()", "offscreen", True),
        # A dialog would block the shutdown, which ends the app by itself.
        ("send(self, 0x11, 0, 0); send(self, 0x16, 1, 0)", "windows", False),
    ],
)
def test_failed_last_save_is_only_reported_on_a_normal_exit(
    run_script, action, platform, reported
):
    fail = (
        "def fail(*args): raise OSError('disk problem')\n"
        "        RecordStore.save_unfinished = fail\n        "
    )
    output = run_script(SCRIPT.format(action=fail + action), platform)
    assert "main returned" in output
    assert ("ERROR" in output) == reported


def test_records_that_cannot_be_opened_are_reported(run_script, path):
    path.parent.mkdir()
    path.write_bytes(b"not a database" * 100)
    output = run_script(SCRIPT.format(action="pass"), code=1)
    assert STRINGS["error.damaged"] in output
    assert str(path) in output


def test_second_instance_is_refused_and_does_not_change_anything(run_script, path):
    store = RecordStore(path)
    before = path.read_bytes()
    output = run_script(SCRIPT.format(action="pass"), code=1)
    assert STRINGS["error.already_open"] in output
    assert path.read_bytes() == before
    store.close()


# It may neither show an error nor create a window or a server.
SECOND = APP + """
import sys

entry.show_error = lambda text: print("ERROR", text)
entry.FloatingWindow = None
entry.ReopenServer = None
sys.exit(entry.main())
"""
# Is opened again while it starts, and exits when the second one has ended.
OPEN_AGAIN_SCRIPT = APP + """
import subprocess, sys, time
from PySide6.QtCore import QTimer

class MainWindow(entry.MainWindow):
    def __init__(self, *args):
        super().__init__(*args)
        entry.opened = self
        if {minimized}:
            self.showMaximized()
            self.showMinimized()

class Window(entry.FloatingWindow):
    def __init__(self):
        super().__init__()
        command = [sys.executable, "-c", {second!r}]
        self.second = subprocess.Popen(
            command, stdout=subprocess.PIPE, encoding="utf-8"
        )
        time.sleep({delay})
        QTimer.singleShot(0, self.panel.start_button.click)
        if {hidden}:
            QTimer.singleShot(0, self.close_all)
        self.check_timer = QTimer(self, interval=50)
        self.check_timer.timeout.connect(self.check)
        self.check_timer.start()

    def close_all(self):
        entry.opened.open()
        self.hide()
        entry.opened.close()
        print("hidden", self.isHidden(), entry.opened.isHidden())

    def check(self):
        if self.second.poll() is not None:
            print("second", self.second.returncode, self.second.stdout.read())
            print("visible", self.isVisible(), entry.opened.isVisible())
            print("minimized", entry.opened.isMinimized())
            print("maximized", entry.opened.isMaximized())
            self.check_timer.stop()
            QTimer.singleShot(200, self.exit_requested.emit)

entry.FloatingWindow = Window
entry.MainWindow = MainWindow
print("main returned", entry.main())
"""


# With the longer delay, the second one asks before the first one is ready.
@pytest.mark.parametrize(
    ("delay", "minimized", "hidden"),
    [(0, False, False), (2.5, False, False), (0, True, False), (0, False, True)],
)
def test_opening_it_again_shows_both_windows(
    run_script, path, delay, minimized, hidden
):
    script = OPEN_AGAIN_SCRIPT.format(
        second=SECOND, delay=delay, minimized=minimized, hidden=hidden
    )
    output = run_script(script)
    assert "second 0" in output
    assert "ERROR" not in output
    assert ("hidden True True" in output) == hidden
    assert "visible True True" in output
    assert "minimized False" in output
    assert f"maximized {minimized}" in output
    assert "main returned 0" in output
    assert_saved(path)


def test_request_that_waits_does_not_stop_the_exit(run_script, path):
    action = f"""from PySide6.QtNetwork import QLocalSocket
        from godraw.reopen import _server_name
        self.socket = QLocalSocket()
        self.socket.connectToServer(_server_name(Path({str(path.parent)!r})))
        print("connected", self.socket.waitForConnected(1000))
        # The request must be waiting before it exits.
        time.sleep(0.2)
        self.exit_requested.emit()"""
    output = run_script(SCRIPT.format(action=action))
    assert "connected True" in output
    assert "main returned" in output
    assert_saved(path)


def test_nothing_can_be_opened_while_it_exits(run_script, path):
    # Like the dialog about the failed save, this runs an event loop. Exiting
    # like this does not close the windows first.
    action = f"""import subprocess
        def fail(*args): raise OSError("disk problem")
        RecordStore.save_unfinished = fail
        def show_error(text):
            command = [sys.executable, "-c", {REOPEN!r}, {str(path.parent)!r}]
            other = subprocess.Popen(
                command, stdout=subprocess.PIPE, encoding="utf-8"
            )
            while other.poll() is None:
                QApplication.processEvents()
                time.sleep(0.01)
            print(other.stdout.read())
            print("tray", entry.tray.isVisible())
        entry.show_error = show_error
        QApplication.exit()"""
    output = run_script(SCRIPT.format(action=action))
    assert "answered False" in output
    assert "tray False" in output
    assert "main returned" in output


# Changes settings in the main window, which stays open, and then exits.
CHANGE_SETTINGS = FIND_MAIN_WINDOW + (
    "print('visible at first', self.isVisible(), main.isVisible()); "
    "print('tray at first', entry.tray.isVisible()); "
    "main.showMinimized(); "
    "self.menu.actions()[0].trigger(); "
    "page = main.floating; "
    "page.transparency.setValue(20); page.blur.setChecked(True); "
    "page.hover_expand.setChecked(False); "
    "print('visible', main.isVisible(), main.isMinimized(), self._transparency); "
    "print('hovering', self._hover_expand); "
    "QTimer.singleShot(200, self.exit_requested.emit)"
)


def test_settings_are_applied_at_once_and_after_a_restart(run_script, path):
    output = run_script(SCRIPT.format(action=CHANGE_SETTINGS))
    assert "visible at first True False" in output
    assert "tray at first True" in output
    assert "visible True False 20" in output
    assert "hovering False" in output
    assert "main returned" in output
    assert_saved(path)
    action = (
        "print('restored', self._transparency, self.blurred, self._hover_expand); "
        "self.exit_requested.emit()"
    )
    assert "restored 20 True False" in run_script(SCRIPT.format(action=action))


SHOW_OPTIONS = (
    "rows = self.panel.category_buttons, self.panel.step_buttons; "
    "print('options', [[(b.text(), b.isChecked()) for b in row] for row in rows]); "
)
CHANGE_OPTIONS = (
    "from godraw.options import Options; "
    "self.panel.category_buttons[0].click(); self.panel.step_buttons[0].click(); "
    "names = [row[0].text() for row in (self.panel.category_buttons, "
    "self.panel.step_buttons)]; "
    "entry.settings.options = Options({'B': None, names[0]: ['x']}, ['y']); "
    + SHOW_OPTIONS
    + "entry.settings.transparency = 20; "
    + SHOW_OPTIONS
    + "QTimer.singleShot(200, self.exit_requested.emit)"
)


SHOW_HOURS = (
    "from godraw import days; auto = entry.controller._session.auto; "
    "print('hours', days.day_start(), auto._hours[auto._session_id]); "
)
CHANGE_DAY_START = FIND_MAIN_WINDOW + SHOW_HOURS + (
    # Read with the new hour already in use.
    "main.records_changed = lambda: print('read again', days.day_start()); "
    "entry.settings.day_start = 4; "
    "print('changed', days.day_start()); "
    # Neither the same hour nor another setting reads the records again.
    "entry.settings.day_start = 4; entry.settings.transparency = 30; "
    "QTimer.singleShot(200, self.exit_requested.emit)"
)


def test_day_start_is_used_at_once_and_after_a_restart(run_script, path):
    lines = run_script(SCRIPT.format(action=CHANGE_DAY_START)).splitlines()
    assert "hours 0 0" in lines
    assert "changed 4" in lines
    assert [line for line in lines if line.startswith("read")] == ["read again 4"]
    assert "main returned" in lines
    # Before the first automatic session begins.
    action = SHOW_HOURS + "self.exit_requested.emit()"
    assert "hours 4 4" in run_script(SCRIPT.format(action=action)).splitlines()


def test_options_are_applied_at_once_and_after_a_restart(run_script, path):
    category, step = STRINGS["picker.categories"][0], STRINGS["picker.steps"][0]
    output = run_script(SCRIPT.format(action=CHANGE_OPTIONS))
    assert output.count(f"options [[('B', False), ('{category}', True)], "
                        "[('x', False)]]") == 2
    assert "main returned" in output
    # The time before the change keeps the step, also from before the choice.
    labels = {tuple(label) for _, _, *label in disk(path)[1]}
    assert labels == {(category, step), (category, "")}
    action = SHOW_OPTIONS + (
        "print('at first', self.at_first); self.exit_requested.emit()"
    )
    output = run_script(SCRIPT.format(action=action))
    assert f"at first ['B', '{category}']" in output
    expected = f"options [[('B', False), ('{category}', False)], [('y', False)]]"
    assert expected in output


# The manual timing is running, because the script starts it.
STATUS = "print('status', ascii(self.panel.status.text())); "
WRITE_TEXT = FIND_MAIN_WINDOW + (
    "main.open(); page = main.texts; main.pages.setCurrentWidget(page); "
    "print('pages', list(main.navigation.items)); "
    + STATUS
    + "names = page.lists['running']; names.add_button.click(); "
    "QApplication.processEvents(); editor = names.new_row.editor; "
    "editor.edit.setText('  my   text '); editor.save_button.click(); "
    "QApplication.processEvents(); "
    "print('listed', [row.name for row in names.rows]); "
    + STATUS
)


def test_texts_of_the_user_are_shown_at_once_and_after_a_restart(run_script, path):
    lines = run_script(SCRIPT.format(action=WRITE_TEXT + TRAY_EXIT)).splitlines()
    pages = ["records", "options", "timing", "floating", "texts", "general"]
    assert f"pages {pages}" in lines
    assert "listed ['my text']" in lines
    statuses = [line for line in lines if line.startswith("status")]
    assert statuses == [f"status {ascii(STRINGS['timer.running'])}", "status 'my text'"]
    assert "main returned" in lines
    # It is in the file, and used again without opening the page.
    saved = path.with_name("settings.ini").read_text(encoding="utf-8")
    assert "my text" in saved
    action = STATUS + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "status 'my text'" in lines
    assert "main returned" in lines


def test_invalid_texts_do_not_stop_it_from_opening(run_script, path):
    path.parent.mkdir()
    settings = path.with_name("settings.ini")
    settings.write_text("[General]\ntexts=abc\ntransparency=30\n")
    action = "print('transparency', self._transparency); " + STATUS + (
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "transparency 30" in lines
    assert f"status {ascii(STRINGS['timer.running'])}" in lines
    assert "main returned" in lines


# The sections that are visible, from the top, and what the list has.
LOOK_AT_SECTIONS = (
    "from PySide6.QtCore import QPoint; content = self.panel.scroll.widget(); "
    "parts = dict(auto=self.panel.auto_time, manual=self.panel.time, "
    "picker=self.panel.category_buttons[0], totals=self.panel.today, "
    "records=self.panel.empty_state); QApplication.processEvents(); "
    "visible = [name for name in parts if parts[name].isVisible()]; "
    "print('sections', sorted(visible, key=lambda name: "
    "parts[name].mapTo(content, QPoint()).y())); "
    "listed = main.floating.sections.sections(); "
    "print('listed', list(listed.order), sorted(listed.hidden)); "
)
# In the list of the page of the main window.
ARRANGE = (
    "from PySide6.QtTest import QTest; "
    + FIND_MAIN_WINDOW
    + LOOK_AT_SECTIONS
    + "view = main.floating.sections; "
    "keys = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier; "
    "QTest.keyClick(view.rows['records'].grip, Qt.Key.Key_Up, keys); "
    "QTest.keyClick(view.rows['records'].grip, Qt.Key.Key_Up, keys); "
    "view.rows['totals'].switch.indicator.click(); "
    + LOOK_AT_SECTIONS
)
ARRANGED = ["auto", "manual", "records", "picker", "totals"]


def test_sections_are_arranged_at_once_and_after_a_restart(run_script, path):
    lines = run_script(SCRIPT.format(action=ARRANGE + TRAY_EXIT)).splitlines()
    first = ["auto", "manual", "picker", "totals", "records"]
    assert [line for line in lines if line.startswith("sections")] == [
        f"sections {first}",
        "sections ['auto', 'manual', 'records', 'picker']",
    ]
    assert [line for line in lines if line.startswith("listed")] == [
        f"listed {first} []",
        f"listed {ARRANGED} ['totals']",
    ]
    assert "main returned" in lines
    action = FIND_MAIN_WINDOW + LOOK_AT_SECTIONS + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "sections ['auto', 'manual', 'records', 'picker']" in lines
    assert f"listed {ARRANGED} ['totals']" in lines
    assert "main returned" in lines


# By the grip of the last section, to above the first one.
DRAG = (
    FIND_MAIN_WINDOW
    + LOOK_AT_SECTIONS
    + "card = self.panel.auto_card; grip = self.panel.grips['records']; "
    "grip.pressed.emit(grip.mapToGlobal(grip.rect().center()).y()); "
    "grip.dragged.emit(card.mapToGlobal(card.rect().center()).y() - 1); "
    "print('marked', self.panel.drop_mark.isVisible()); "
    "grip.released.emit(); "
    + LOOK_AT_SECTIONS
)
DRAGGED = ["records", "auto", "manual", "picker", "totals"]


def test_sections_dragged_in_the_panel_are_kept_and_listed_on_the_page(run_script, path):
    lines = run_script(SCRIPT.format(action=DRAG + TRAY_EXIT)).splitlines()
    first = ["auto", "manual", "picker", "totals", "records"]
    assert "marked True" in lines
    assert [line for line in lines if line.startswith("sections")] == [
        f"sections {first}",
        f"sections {DRAGGED}",
    ]
    assert [line for line in lines if line.startswith("listed")] == [
        f"listed {first} []",
        f"listed {DRAGGED} []",
    ]
    assert "main returned" in lines
    action = FIND_MAIN_WINDOW + LOOK_AT_SECTIONS + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert f"sections {DRAGGED}" in lines
    assert f"listed {DRAGGED} []" in lines


def test_invalid_sections_do_not_stop_it_from_opening(run_script, path):
    path.parent.mkdir()
    settings = path.with_name("settings.ini")
    settings.write_text("[General]\nsections=abc\ntransparency=30\n")
    action = "print('transparency', self._transparency); " + FIND_MAIN_WINDOW + LOOK_AT_SECTIONS + (
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "transparency 30" in lines
    assert "sections ['auto', 'manual', 'picker', 'totals', 'records']" in lines
    assert "main returned" in lines


def test_invalid_options_do_not_stop_it_from_opening(run_script, path):
    path.parent.mkdir()
    settings = path.with_name("settings.ini")
    settings.write_text("[General]\noptions=abc\ntransparency=30\n")
    action = (
        "print('transparency', self._transparency); "
        "rows = self.panel.category_buttons, self.panel.step_buttons; "
        "print('options', [[b.text() for b in row] for row in rows]); "
        "self.exit_requested.emit()"
    )
    output = run_script(SCRIPT.format(action=action))
    assert "transparency 30" in output
    expected = [STRINGS["picker.categories"], STRINGS["picker.steps"]]
    assert f"options {expected}" in output
    assert "main returned" in output


# Checks what decides if Windows lets users resize the window and shows it in
# the taskbar. Windows only sets the owner when the window is really shown, so
# this checks the one Qt would use. Then the window is closed by Alt+F4.
USE_MAIN_WINDOW = FIND_MAIN_WINDOW + (
    "main.show(); "
    "user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32; "
    "handle = ctypes.c_void_p(int(main.winId())); "
    "style = user32.GetWindowLongW(handle, -16); "
    "extra = user32.GetWindowLongW(handle, -20); "
    "print('resizable', style & 0x70000 == 0x70000); "
    "print('topmost or tool', extra & 0x88 != 0); "
    "print('owner', main.windowHandle().transientParent()); "
    "name = ctypes.c_wchar_p(); "
    "shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(name)); "
    "print('taskbar name', name.value); "
    "send(main, 0x112, 0xF060, 0); "
    "QTimer.singleShot(200, lambda: ("
    "print('closed', not main.isVisible(), self.isVisible()), "
    "self.exit_requested.emit()))"
)


def test_main_window_is_a_normal_window_and_can_be_closed(run_script, path):
    output = run_script(SCRIPT.format(action=USE_MAIN_WINDOW), "windows")
    assert "resizable True" in output
    assert "topmost or tool False" in output
    assert "owner None" in output
    assert "taskbar name GoDraw" in output
    assert "closed True True" in output
    assert "main returned" in output
    assert_saved(path)


def test_windows_keeps_the_window_and_so_its_blur(run_script):
    action = (
        "self.set_appearance(50, True); first = int(self.winId()); "
        "self.toggle(); self.toggle(); self.move(300, 300); self.resize(300, 400); "
        "print('same window', int(self.winId()) == first); "
        "self.exit_requested.emit()"
    )
    output = run_script(SCRIPT.format(action=action), "windows")
    assert "same window True" in output


def test_main_follows_system_color_scheme_changes(run_script):
    run_script(THEME_SCRIPT)


def test_main_starts_with_the_current_color_scheme(run_script):
    run_script(DARK_START_SCRIPT)


# Always finds drawing, and stops manual timing.
COUNT_CHECKS = (
    "calls = []; "
    "entry.is_drawing = lambda *args: calls.append(args) or True; "
    "self.panel.start_button.click(); "
)


def automatic(path):
    """Return the saved automatic time, in ms."""
    connection = sqlite3.connect(path)
    query = "SELECT total(duration_ms) FROM records WHERE source = 'auto'"
    (time,) = connection.execute(query).fetchone()
    connection.close()
    return time


def tooltip(output, name):
    """Return what was printed as name and the tooltip of the tray."""
    (line,) = [x for x in output.splitlines() if x.startswith(f"{name}: ")]
    return line.removeprefix(f"{name}: ")


# Uses the real detection, but replaces what it reads, and stops manual timing.
READ = """from godraw import activity
        read, front = [], ["krita.exe"]
        activity._had_input = lambda minutes: read.append(minutes) or True
        activity._front_program = lambda: read.append("front") or front[0]
        entry.is_drawing = activity.is_drawing
        self.panel.start_button.click()
        """


def at(time, *lines):
    """Return code for SCRIPT that runs these lines after this time in ms."""
    body = "".join(f"\n            {line}" for line in lines)
    return f"def step():{body}\n        QTimer.singleShot({time}, step)\n        "


def show(name):
    """Return code that prints the name, the state, and what was read since."""
    return (
        f"print({name!r}, entry.settings.automatic_timing, entry.settings.programs, "
        "entry.controller._session.auto.running, sorted(map(str, set(read)))); read.clear()"
    )


EXIT = "self.exit_requested.emit()"
CHECKED = "['120', 'front']"


@pytest.mark.parametrize(
    "content, expected",
    [
        (programs_content(), "True ()"),
        (programs_content("krita.exe", automatic="false"), "False ('krita.exe',)"),
        # Damaged.
        ("[General]\nautomatic_timing=true\n", "True ()"),
        ("[General]\nautomatic_timing=true\nprograms=krita.exe\n", "True ()"),
        (programs_content("krita.exe")[:20], "False ()"),
    ],
)
def test_nothing_is_read_if_it_is_off_or_there_are_no_programs(
    run_script, path, content, expected
):
    path.parent.mkdir()
    path.with_name("settings.ini").write_text(content)
    # The guard would also report everything else that could read something.
    action = READ + at(2700, show("state"), EXIT)
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert f"state {expected} False []" in lines
    assert "main returned" in lines
    assert_saved(path)
    assert disk(path)[0] == []


def test_nothing_is_read_until_the_programs_are_known(run_script, path):
    path.parent.mkdir()
    path.with_name("settings.ini").write_text(programs_content("krita.exe"))
    # Another program uses the file when it starts.
    start = """
from settings_files import in_use
problem = in_use(Path(os.environ["LOCALAPPDATA"], "GoDraw", "settings.ini"))
problem.__enter__()
code = entry.main()
"""
    action = (
        READ
        + at(1400, show("start"), "entry.settings.automatic_timing = True")
        + at(2800, show("unknown"), "problem.__exit__(None, None, None)")
        + at(6000, show("known"), EXIT)
    )
    script = SCRIPT.format(action=action)
    assert "\ncode = entry.main()\n" in script
    output = run_script(script.replace("\ncode = entry.main()\n", start))
    lines = output.splitlines()
    assert "start False () False []" in lines
    assert "unknown True () False []" in lines
    assert f"known True ('krita.exe',) True {CHECKED}" in lines
    assert automatic(path) > 0
    assert_saved(path)


def test_each_check_uses_the_current_programs(run_script, path):
    action = (
        READ
        + at(2500, show("default"), "entry.settings.programs = 'a.exe', 'b.exe'")
        + at(3800, show("others"), "entry.settings.programs = 'a.exe', 'Krita.EXE'")
        + at(5100, show("again"), "entry.settings.programs = ()")
        + at(6400, show("none"), EXIT)
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert f"default True {DEFAULT_PROGRAMS} True {CHECKED}" in lines
    # The next check found that, and ended it.
    assert f"others True ('a.exe', 'b.exe') False {CHECKED}" in lines
    assert f"again True ('a.exe', 'Krita.EXE') True {CHECKED}" in lines
    assert "none True () False []" in lines
    assert 2000 <= automatic(path) <= 5500
    assert_saved(path)


def test_nothing_is_read_after_the_last_program_was_deleted(run_script, path):
    path.parent.mkdir()
    path.with_name("settings.ini").write_text(programs_content("krita.exe"))
    action = (
        READ
        + at(
            2500,
            show("before"),
            ASK_TO_DELETE_PROGRAM,
            "box = QApplication.activeModalWidget()",
            "box.line.itemAt(1).widget().click()",
            # Detection may have read once while the question was open.
            "read.clear()",
            "print('page', ascii(main.timing.focus_status.text()))",
        )
        + at(3900, show("after"), "print(f'tray: {entry.tray.toolTip()}')", EXIT)
    )
    output = run_script(SCRIPT.format(action=action))
    lines = output.splitlines()
    assert f"before True ('krita.exe',) True {CHECKED}" in lines
    assert "after True () False []" in lines
    assert f"page {ascii(STRINGS['timing.focus_no_programs'])}" in lines
    assert tooltip(output, "tray") == STRINGS["app.name"]
    # What was already recorded is kept.
    assert 900 <= automatic(path) <= 4000
    assert_saved(path)


def test_other_programs_are_neither_recorded_nor_kept(run_script, tmp_path, path):
    action = READ + at(1500, "front[0] = 'secret.exe'") + at(3800, show("state"), EXIT)
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert f"state True {DEFAULT_PROGRAMS} False {CHECKED}" in lines
    assert 900 <= automatic(path) <= 2500
    assert_not_kept("secret", run_script.errors, *lines, folder=tmp_path)
    # Records do not have the name of any program.
    assert_not_kept("krita", folder=path.parent, pattern="records*")


def assert_not_kept(name, *output, folder, pattern="*"):
    assert not [line for line in output if name in line]
    files = [file for file in folder.rglob(pattern) if file.is_file()]
    assert files
    for file in files:
        content = file.read_bytes().lower()
        assert name.encode() not in content, file
        assert name.encode("utf-16-le") not in content, file


def test_failed_checks_neither_stop_it_nor_show_the_program(
    run_script, tmp_path, path
):
    action = """def check(*args):
            calls.append(args)
            if len(calls) in (2, 3):
                raise OSError("secret.exe")
            return True
        calls = []
        entry.is_drawing = check
        self.panel.start_button.click()
        """ + at(
        6600,
        "print('checks', len(calls))",
        "print('state', entry.controller._session.auto.running)",
        EXIT,
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    (checks,) = [line for line in lines if line.startswith("checks")]
    count = int(checks.split()[1])
    assert count >= 5
    assert "state True" in lines
    # Only from the first check to the second, and from the fourth to the last.
    assert abs(automatic(path) - 1000 * (1 + count - 4)) <= 500
    assert_saved(path)
    assert_not_kept("secret", run_script.errors, *lines, folder=tmp_path)


@pytest.mark.parametrize(
    "change, least, most",
    [
        ("entry.settings.automatic_timing = False", 0, 0),
        ("self.panel.start_button.click()", 0, 0),
        # The next check finds that.
        ("entry.settings.programs = ()", 900, 1500),
    ],
)
def test_changes_during_a_check_end_it(run_script, path, change, least, most):
    action = READ + f"""def had_input(minutes):
            read.append(minutes)
            {change}
            return True
        activity._had_input = had_input
        """ + at(3700, "print('read', read, entry.controller._session.auto.running)", EXIT)
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "read [120, 'front'] False" in lines
    assert least <= automatic(path) <= most
    assert_saved(path)


def test_manual_and_automatic_time_never_overlap(run_script, path):
    # The manual time runs, pauses, and runs again.
    action = (
        "calls = []; entry.is_drawing = lambda *args: calls.append(args) or True\n"
        "        "
        + at(1500, "print('running', calls)", "self.panel.start_button.click()")
        + at(
            4200,
            "print('paused', len(calls) > 1, entry.controller._session.auto.running)",
            "self.panel.start_button.click()",
            "calls.clear()",
        )
        + at(5600, "print('again', calls, entry.controller._session.auto.running)", EXIT)
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "running []" in lines
    assert "paused True True" in lines
    assert "again [] False" in lines
    records, unfinished = disk(path)
    assert (len(records), len(unfinished)) == (1, 2)
    times = sorted((start, end) for start, end, *_ in records + unfinished)
    assert all(end <= start for (_, end), (start, _) in zip(times, times[1:]))
    assert automatic(path) >= 900
    assert_saved(path)


def test_each_card_shows_its_own_time(run_script, path):
    def shown(name, time, status):
        return (
            f"print({name!r}, self.panel.{time}.text(), self.bar.time.text(), "
            f"ascii(self.panel.{status}.text()))"
        )

    # This also ends manual timing.
    action = (
        "entry.is_drawing = lambda *args: True\n        "
        "self.panel.finish_button.click()\n        "
        + at(
            3600,
            shown("automatic", "auto_time", "auto_status"),
            "self.panel.start_button.click()",
            shown("manual", "time", "status"),
            EXIT,
        )
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    (found,) = [line for line in lines if line.startswith("automatic")]
    status = ascii(STRINGS["auto.active"])
    assert found in [f"automatic 0:00:0{n} 0:00:0{n} {status}" for n in (1, 2, 3)]
    status = ascii(STRINGS["timer.running"])
    assert f"manual 0:00:00 0:00:00 {status}" in lines
    assert automatic(path) >= 900


NOON = round(datetime(2026, 11, 25, 12).timestamp() * 1000)
MINUTE = 60_000


def script_at(time, action):
    """Return SCRIPT, but with this system time in ms when it starts."""
    script = SCRIPT.format(action=action)
    start = "code = entry.main()\n"
    assert script.count(start) == 1
    return script.replace(
        start,
        f"real_time, offset = time.time_ns, {time} * 10**6 - time.time_ns()\n"
        f"time.time_ns = lambda: real_time() + offset\n{start}",
    )


def show_totals(name):
    """Return code that prints the name and what is shown about the totals."""
    labels = "panel.today", "panel.week", "panel.week_count", "bar.today"
    texts = ", ".join(f"self.{label}.text()" for label in labels)
    return (
        f"print(ascii([{name!r}, {texts}, not self.panel.goal_progress.isHidden() "
        "and self.panel.goal_progress.value()]))"
    )


def totals_line(name, today, week, count, running="manual"):
    """Return what show_totals() prints for these minutes.

    The bar also says which timer is running, if any.
    """
    today_text = format_minutes(today * 60_000)
    key = {"manual": "bar.manual", "auto": "bar.auto", None: "bar.today"}[running]
    bar = STRINGS[key].format(time=today_text)
    count = STRINGS["stats.week_count"].format(count=count)
    return ascii([name, today_text, format_minutes(week * 60_000), count, bar, today])


def unknown_line(name):
    """While manual timing runs."""
    time = STRINGS["stats.unknown"]
    count = STRINGS["stats.count_unknown"]
    bar = STRINGS["bar.manual"].format(time=time)
    return ascii([name, time, time, count, bar, False])


def add_records(path):
    """Add an hour from yesterday, and 30 minutes from today."""
    store = RecordStore(path)
    day = 24 * 60 * MINUTE
    store.add_session(Source.AUTO, [(NOON - day, NOON - day + 60 * MINUTE, "", "")])
    store.add_session(Source.MANUAL, [(NOON - 60 * MINUTE, NOON - 30 * MINUTE, "", "")])
    store.close()


def test_totals_are_shown_from_the_start_and_change_at_once(run_script, path):
    add_records(path)
    action = (
        show_totals("start")
        + "\n        self.panel.finish_button.click()\n        "
        + show_totals("finished")
        + "\n        entry.is_drawing = lambda *args: True\n        "
        + at(
            3600,
            show_totals("automatic"),
            "self.toggle(); self.toggle(); self.hide()",
            "self.panel.start_button.click()",
            show_totals("manual"),
            EXIT,
        )
    )
    lines = run_script(script_at(NOON, action)).splitlines()
    assert totals_line("start", 30, 90, 2) in lines
    assert totals_line("finished", 30, 90, 3, running=None) in lines
    assert totals_line("automatic", 30, 90, 4, running="auto") in lines
    assert totals_line("manual", 30, 90, 4) in lines

    # The saved time is also there after a restart.
    action = show_totals("again") + "; " + EXIT
    lines = run_script(script_at(NOON + MINUTE, action)).splitlines()
    assert totals_line("again", 30, 90, 4) in lines


@pytest.mark.parametrize("problem", ["damaged", "too late"])
def test_unknown_totals_do_not_stop_it_from_opening_or_recording(
    run_script, path, problem
):
    add_records(path)
    time = NOON
    if problem == "damaged":
        connection = sqlite3.connect(path)
        connection.execute("UPDATE records SET session_id = CAST(x'ff' AS TEXT)")
        connection.commit()
        connection.close()
    else:
        # Windows cannot convert later times to local dates.
        time = NOON + 1000 * 366 * 24 * 60 * MINUTE
    action = show_totals("start") + "\n        " + at(
        2600, show_totals("later"), "print('time', self.panel.time.text())", EXIT
    )
    lines = run_script(script_at(time, action)).splitlines()
    assert unknown_line("start") in lines
    assert unknown_line("later") in lines
    assert "time 0:00:01" in lines or "time 0:00:02" in lines
    assert "main returned" in lines
    assert [line for line in lines if line.startswith("ERROR")] == []
    records, unfinished = disk(path)
    assert len(records) == 2
    assert 1000 <= total(unfinished) <= 10_000


# What takes long after the second check. Only the next save does, which
# is before the next check.
@pytest.mark.parametrize("slow", ["nothing", "check", "other", "save"])
def test_checks_are_at_least_a_second_apart(run_script, slow):
    # Otherwise, Qt would make up for the delay with a much shorter interval.
    delay = {
        "nothing": "pass",
        "check": "time.sleep(1.5)",
        "other": "QTimer.singleShot(500, lambda: time.sleep(1.45))",
        "save": "delays.append(1.45)",
    }
    action = f"""from godraw.session import Session
        calls, delays, save = [], [], Session.save
        def slow_save(session):
            if delays:
                time.sleep(delays.pop())
            save(session)
        def check(*args):
            calls.append(time.monotonic())
            if len(calls) == 2:
                {delay[slow]}
            return True
        Session.save = slow_save
        entry.is_drawing = check
        self.panel.start_button.click()
        """ + at(
        6200, "print('gaps', *(b - a for a, b in zip(calls, calls[1:])))", EXIT
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    (gaps,) = [line.split()[1:] for line in lines if line.startswith("gaps")]
    assert len(gaps) >= 3
    assert slow == "nothing" or max(map(float, gaps)) >= 1.4
    # Qt uses whole milliseconds.
    assert min(map(float, gaps)) >= 0.998




@pytest.mark.parametrize(
    "end, platform, code, save_every",
    [
        (EXIT, "offscreen", 0, 10),
        ("self.hide(); " + TRAY_EXIT, "offscreen", 0, 10),
        (SHUTDOWN.format(really=1) + "os.kill(os.getpid(), 7)", "windows", 7, 10),
        (
            SHUTDOWN.format(really=0) + f"QTimer.singleShot(1200, lambda: {EXIT})",
            "windows",
            0,
            10,
        ),
        # Saves more often than usual, so that this does not take so long.
        ("os.kill(os.getpid(), 7)", "offscreen", 7, 1),
    ],
)
def test_automatic_time_is_kept_however_it_ends(
    run_script, path, end, platform, code, save_every
):
    def saved():
        connection = sqlite3.connect(path)
        query = "SELECT * FROM records WHERE source = 'auto' ORDER BY started_at"
        records = connection.execute(query).fetchall()
        connection.close()
        return records

    set_save_every = f"""import godraw.session
        godraw.session.SAVE_EVERY = {save_every}
        """
    action = READ + set_save_every + at(3500, end)
    run_script(SCRIPT.format(action=action), platform, code)
    first = saved()
    assert len(first) == 1
    assert 900 <= automatic(path) <= 5000
    # It starts again, which does not change that, and does not overlap.
    output = run_script(SCRIPT.format(action=READ + at(2700, EXIT)))
    assert "main returned" in output
    assert "ERROR" not in output
    records = saved()
    assert records[:1] == first
    assert len(records) == 2
    times = [(start, end) for start, end, *_ in disk(path)[0]]
    assert sorted(times)[0][1] <= sorted(times)[1][0]
    assert_saved(path)


def write_settings(path, **settings):
    path.parent.mkdir()
    lines = [f"{name}={value}" for name, value in settings.items()]
    path.with_name("settings.ini").write_text("\n".join(["[General]", *lines]))


@pytest.mark.parametrize(
    "programs, states",
    [
        ("('a.exe',)", ["off RUNNING", "still RUNNING", "stopped PAUSED", "again RUNNING"]),
        # The fake detection does not look at the programs. But without any,
        # the real one finds no drawing, and the time would never run.
        ("()", ["off RUNNING", "still RUNNING", "stopped RUNNING", "again RUNNING"]),
    ],
)
def test_manual_time_follows_the_drawing_once_that_is_turned_on(
    run_script, path, programs, states
):
    action = (
        "drawing = [True]; entry.is_drawing = lambda *args: drawing[0]\n        "
        f"entry.settings.programs = {programs}\n        "
        "say = lambda name: print(name, entry.controller._session.timer.state.name)\n"
        # Manual timing is already running.
        "        "
        + at(1500, "say('off')", "drawing[0] = False")
        + at(3000, "say('still')", "entry.settings.manual_follows = True")
        + at(4500, "say('stopped')", "drawing[0] = True")
        + at(6000, "say('again')", EXIT)
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert [line for line in lines if line.split()[0] in "off still stopped again"] == states
    saved = path.with_name("settings.ini").read_text().splitlines()
    assert "manual_follows=true" in saved


def test_automatic_timing_that_is_off_is_never_checked(run_script, path):
    write_settings(path, automatic_timing="false")
    action = COUNT_CHECKS + (
        "QTimer.singleShot(2700, lambda: ("
        "print('calls', calls, entry.controller._session.auto.running), "
        "self.exit_requested.emit()))"
    )
    output = run_script(SCRIPT.format(action=action))
    assert "calls [] False" in output
    assert automatic(path) == 0
    assert_saved(path)


def test_timing_settings_are_used_from_the_start_and_when_they_change(
    run_script, path
):
    write_settings(path, manual_timing="false", idle_seconds=30, break_minutes=90)
    # The start button does nothing.
    action = COUNT_CHECKS + (
        "set_timing = entry.TimerController.set_timing; "
        "entry.TimerController.set_timing = lambda *args: ("
        "print('set', *args[1:]), set_timing(*args)); "
        "print('manual', self.panel.time.text(), entry.controller._session.auto.running, "
        "self.panel.start_button.isVisible()); "
        "print(f'first: {entry.tray.toolTip()}'); "
        "QTimer.singleShot(1500, lambda: ("
        "setattr(entry.settings, 'idle_seconds', 7), "
        "print('before', sorted(set(calls)), entry.controller._session.auto.running), "
        "print(f'drawing: {entry.tray.toolTip()}'), "
        "calls.clear())); "
        "QTimer.singleShot(2800, lambda: ("
        "print('after', sorted(set(calls))), "
        "setattr(entry.settings, 'automatic_timing', False), "
        "print('off', entry.controller._session.auto.running), "
        "print(f'stopped: {entry.tray.toolTip()}'), calls.clear())); "
        "QTimer.singleShot(4100, lambda: ("
        "print('checked', calls), "
        "setattr(entry.settings, 'manual_timing', True), "
        "print('again', self.panel.start_button.isVisible()), "
        "self.exit_requested.emit()))"
    )
    output = run_script(SCRIPT.format(action=action))
    name = STRINGS["app.name"]
    assert tooltip(output, "first") == tooltip(output, "stopped") == name
    assert tooltip(output, "drawing") == STRINGS["tray.auto"]
    lines = output.splitlines()
    assert "manual 0:00:00 False False" in lines
    assert "again True" in lines
    assert "set False True 90" in lines
    assert "set False False 90" in lines
    assert f"before [({DEFAULT_PROGRAMS}, 30)] True" in lines
    assert f"after [({DEFAULT_PROGRAMS}, 7)]" in lines
    assert "off False" in lines
    assert "checked []" in lines
    assert 900 <= automatic(path) <= 4000
    assert disk(path)[1] == []


def automatic_timing_lines(path):
    lines = path.with_name("settings.ini").read_text().splitlines()
    return [line for line in lines if line.startswith("automatic_timing")]


@pytest.mark.parametrize(
    "end, code", [("self.exit_requested.emit()", 0), ("os.kill(os.getpid(), 7)", 7)]
)
def test_automatic_timing_is_saved_even_if_it_ends_at_once(
    run_script, path, end, code
):
    action = f"entry.settings.automatic_timing = False; {end}"
    run_script(SCRIPT.format(action=action), code=code)
    assert automatic_timing_lines(path) == ["automatic_timing=false"]


def test_automatic_timing_that_was_not_saved_is_saved_when_it_exits(run_script, path):
    write_settings(path, automatic_timing="true")
    action = (
        "file = Path(os.environ['LOCALAPPDATA'], 'GoDraw', 'settings.ini'); "
        "file.chmod(0o400); "
        "entry.settings.automatic_timing = False; "
        "print('unsaved', entry.settings.unsaved); "
        "file.chmod(0o600); "
        "self.exit_requested.emit()"
    )
    output = run_script(SCRIPT.format(action=action))
    assert "unsaved True" in output
    assert "main returned" in output
    assert automatic_timing_lines(path) == ["automatic_timing=false"]


def test_time_is_saved_before_the_settings_when_it_exits(run_script, path):
    # Saving the settings can wait for other programs for a long time.
    action = (
        "entry.settings.unsaved = True; "
        "entry.settings.save = lambda: os.kill(os.getpid(), 7); "
        "self.exit_requested.emit()"
    )
    run_script(SCRIPT.format(action=action), code=7)
    assert_saved(path)


def test_page_floating_window_and_tray_change_together(run_script, path):
    # The status of the card that is shown, or the line instead of both.
    status = (
        "(self.panel.status if self.panel.manual_card.isVisible() else "
        "self.panel.auto_status if self.panel.auto_card.isVisible() else "
        "self.panel.timing_off).text()"
    )
    show = (
        "print({name!r}, main.timing.automatic.isChecked(), "
        "main.timing.manual.isChecked(), entry.controller._session.auto.running, "
        f"self.panel.start_button.isVisible(), ascii({status}), "
        "len(set(calls))); print({name!r} + f': {{entry.tray.toolTip()}}'); "
        "print({name!r}, 'says', ascii(main.timing.focus_status.text())); "
    )
    # The manual time is paused first.
    action = COUNT_CHECKS + FIND_MAIN_WINDOW + (
        "main.open(); main.pages.setCurrentWidget(main.timing); "
        "QTimer.singleShot(2600, lambda: ("
        + show.format(name="drawing").replace("; ", ", ").removesuffix(", ")
        + ", main.timing.automatic.indicator.click(), calls.clear(), "
        + show.format(name="off").replace("; ", ", ").removesuffix(", ")
        + ")); "
        "QTimer.singleShot(4000, lambda: ("
        + show.format(name="later").replace("; ", ", ").removesuffix(", ")
        + ", main.timing.manual.indicator.click(), "
        + show.format(name="nothing").replace("; ", ", ").removesuffix(", ")
        + ", main.timing.automatic.indicator.click())); "
        "QTimer.singleShot(5800, lambda: ("
        + show.format(name="again").replace("; ", ", ").removesuffix(", ")
        + ", main.timing.automatic.indicator.click(), "
        "self.exit_requested.emit()))"
    )
    output = run_script(SCRIPT.format(action=action))
    lines = output.splitlines()

    def line(name, *expected):
        status = ascii(STRINGS[expected[-2]])
        values = " ".join(map(str, (*expected[:-2], status, expected[-1])))
        assert f"{name} {values}" in lines, output

    line("drawing", True, True, True, True, "timer.paused", 1)
    line("off", False, True, False, True, "timer.paused", 0)
    line("later", False, True, False, True, "timer.paused", 0)
    line("nothing", False, False, False, False, "timing.off", 0)
    line("again", True, False, True, False, "auto.active", 1)
    on = STRINGS["timing.focus_hint"]
    for name in ("drawing", "again"):
        assert tooltip(output, name) == STRINGS["tray.auto"]
        assert f"{name} says {ascii(on)}" in lines
    off = STRINGS["timing.focus_off"]
    for name in ("off", "later", "nothing"):
        assert tooltip(output, name) == STRINGS["app.name"]
        assert f"{name} says {ascii(off)}" in lines
    assert automatic_timing_lines(path) == ["automatic_timing=false"]
    assert automatic(path) > 0
    assert_saved(path)


@pytest.mark.parametrize(
    "end, code", [("self.exit_requested.emit()", 0), ("os.kill(os.getpid(), 7)", 7)]
)
def test_switch_is_saved_even_if_it_ends_at_once(run_script, path, end, code):
    action = FIND_MAIN_WINDOW + (
        f"main.open(); main.timing.automatic.indicator.click(); {end}"
    )
    run_script(SCRIPT.format(action=action), code=code)
    assert automatic_timing_lines(path) == ["automatic_timing=false"]


@pytest.mark.parametrize(
    "end, code", [("self.exit_requested.emit()", 0), ("os.kill(os.getpid(), 7)", 7)]
)
def test_deleted_program_is_saved_even_if_it_ends_at_once(
    run_script, path, end, code
):
    action = ASK_TO_DELETE_PROGRAM + (
        "box = QApplication.activeModalWidget(); "
        "box.line.itemAt(1).widget().click(); "
        f"{end}"
    )
    run_script(SCRIPT.format(action=action), code=code)
    after = programs_after_restart(path.with_name("settings.ini"))
    assert after == (True, DEFAULT_PROGRAMS[1:])


def test_timing_is_changed_before_anything_else(run_script):
    # So an error in the rest cannot keep automatic timing on.
    action = (
        "log = lambda name: lambda *args: print('changed', name); "
        "entry.TimerController.set_timing = log('timing'); "
        "entry.TimerController.set_options = log('options'); "
        "entry.TimerController.set_texts = log('texts'); "
        "self.set_appearance = log('appearance'); "
        "entry.settings.automatic_timing = False; "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    changes = [line for line in lines if line.startswith("changed")]
    assert changes[0] == "changed timing"
    assert sorted(changes[1:]) == [
        "changed appearance",
        "changed options",
        "changed texts",
    ]


@pytest.mark.parametrize("failing", [False, True])
def test_drawing_is_shown_recorded_and_saved_when_it_exits(run_script, path, failing):
    fail = (
        "def fail(*args, **kwargs): raise OSError('disk problem')\n"
        "        RecordStore.add_session = fail\n        "
    )
    action = (fail if failing else "") + COUNT_CHECKS + (
        "QTimer.singleShot(2700, lambda: ("
        "print('visible', entry.controller._session.auto.running), "
        "self.exit_requested.emit()))"
    )
    output = run_script(SCRIPT.format(action=action))
    assert "visible True" in output
    assert "main returned" in output
    reason = STRINGS["error.file"].format(error="disk problem")
    error = STRINGS["error.last_auto_save"].format(reason=reason)
    assert [x for x in output.splitlines() if x.startswith("ERROR")] == (
        [f"ERROR {error}"] if failing else []
    )
    # The manual time is always saved.
    assert_saved(path)
    assert failing or 900 <= automatic(path) <= 3000
    assert not failing or automatic(path) == 0


def test_sizes_of_the_bar_and_the_panel_are_kept(run_script, path):
    settings = path.with_name("settings.ini")
    path.parent.mkdir()
    settings.write_text(
        "[General]\nbar_width=388\nbar_height=68\npanel_width=400\npanel_height=500\n"
        # The sizes of text here are those of the look of Windows.
        "style=windows\n"
    )
    fonts = "self.bar.time.font().pixelSize(), self.bar.today.font().pixelSize()"
    action = (
        "from PySide6.QtCore import QSize; "
        "print('panel', self.width(), self.height()); self.toggle()\n        "
        + at(
            500,
            f"print('bar', self.width(), self.height(), {fonts})",
            "self.bar_size_chosen.emit(QSize(250, 40))",
            "self.panel_size_chosen.emit(QSize(420, 520))",
            EXIT,
        )
    )
    lines = run_script(script_at(NOON, action)).splitlines()
    assert "panel 400 500" in lines
    assert "bar 388 68 28 24" in lines
    text = settings.read_text()
    for line in ("bar_width=250", "bar_height=40", "panel_width=420", "panel_height=520"):
        assert line in text.splitlines()

    action = "print('again', self.width(), self.height()); self.toggle()\n        " + at(
        500, "print('bar', self.width(), self.height())", EXIT
    )
    lines = run_script(script_at(NOON, action)).splitlines()
    assert "again 420 520" in lines
    assert "bar 250 40" in lines


MAIN_SIZE = FIND_MAIN_WINDOW + "print('main', main.width(), main.height()); "


def main_size(path):
    lines = path.with_name("settings.ini").read_text().splitlines()
    return sorted(line for line in lines if line.startswith("main_"))


def test_size_of_the_main_window_is_kept(run_script, path):
    path.parent.mkdir()
    path.with_name("settings.ini").write_text(
        "[General]\nmain_width=700\nmain_height=600\n"
    )
    action = MAIN_SIZE + "main.open(); main.resize(740, 610); " + EXIT
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "main 700 600" in lines
    assert main_size(path) == ["main_height=610", "main_width=740"]
    lines = run_script(SCRIPT.format(action=MAIN_SIZE + EXIT)).splitlines()
    assert "main 740 610" in lines
    assert main_size(path) == ["main_height=610", "main_width=740"]


def test_size_of_the_main_window_is_kept_after_closing_it(run_script, path):
    action = MAIN_SIZE + (
        "main.open(); main.resize(740, 610); main.close(); "
        "sys.stdout.flush(); QTimer.singleShot(300, lambda: os.kill(os.getpid(), 7))"
    )
    lines = run_script(SCRIPT.format(action=action), code=7).splitlines()
    assert "main 800 680" in lines
    assert main_size(path) == ["main_height=610", "main_width=740"]


def test_shutdown_saves_the_size_of_the_main_window_even_without_returning(
    run_script, path
):
    action = FIND_MAIN_WINDOW + (
        "main.open(); main.resize(900, 640); QApplication.processEvents(); "
        "assert send(self, 0x11, 0, 0); time.sleep(0.5); send(self, 0x16, 1, 0); "
        "print('ended'); sys.stdout.flush(); os.kill(os.getpid(), 7)"
    )
    output = run_script(SCRIPT.format(action=action), "windows", code=7)
    assert "ended" in output
    assert main_size(path) == ["main_height=640", "main_width=900"]
    assert_saved(path)


# Prints where the floating window is, and how large.
WHERE = (
    "where = lambda name: "
    "print(name, self.x(), self.y(), self.width(), self.height()); "
)
# Without waiting for the animation.
TOGGLE = "self.toggle(); self._finish_animation(); "


def saved_position(path):
    lines = path.with_name("settings.ini").read_text().splitlines()
    return [line for line in lines if line.startswith(("bar_x=", "bar_y="))]


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
def test_place_of_the_bar_is_kept(run_script, path, platform):
    # The bar is 200 wide in the look of Windows.
    write_settings(path, style="windows")
    # At first, the panel is in the middle of the screen.
    action = WHERE + (
        "area = self.available_area(); "
        "print('middle', self.geometry().center() == area.center()); "
        + TOGGLE
        + "self.move(120, 90); where('moved'); "
        + EXIT
    )
    lines = run_script(SCRIPT.format(action=action), platform).splitlines()
    assert "middle True" in lines
    assert "moved 120 90 200 40" in lines
    assert saved_position(path) == ["bar_x=120", "bar_y=90"]
    # Then the bar is expanded where it was left, and goes back there.
    action = WHERE + (
        "print('shown at', self.shown_at.x(), self.shown_at.y()); "
        "where('again'); " + TOGGLE + "where('bar'); self.move(40, 50); "
        + TOGGLE + "where('expanded'); " + EXIT
    )
    lines = run_script(SCRIPT.format(action=action), platform).splitlines()
    # Already when it appeared.
    assert "shown at 120 90" in lines
    assert "again 120 90 384 640" in lines
    assert "bar 120 90 200 40" in lines
    # Also if it exits while the panel is shown, or the window is hidden.
    assert "expanded 40 50 384 640" in lines
    assert saved_position(path) == ["bar_x=40", "bar_y=50"]
    action = WHERE + (
        "where('third'); " + TOGGLE + "self.move(300, 20); self.hide(); " + EXIT
    )
    lines = run_script(SCRIPT.format(action=action), platform).splitlines()
    assert "third 40 50 384 640" in lines
    assert saved_position(path) == ["bar_x=300", "bar_y=20"]
    # From the tray icon too, without ever moving it.
    action = WHERE + "where('last'); " + TRAY_EXIT
    lines = run_script(SCRIPT.format(action=action), platform).splitlines()
    assert "last 300 20 384 640" in lines
    assert saved_position(path) == ["bar_x=300", "bar_y=20"]
    assert_saved(path)


def test_place_of_the_bar_is_kept_where_the_panel_does_not_fit(run_script, path):
    write_settings(path, style="windows")
    # The screen of the tests is 800 wide and high.
    action = WHERE + (
        TOGGLE + "self.move(600, 760); where('bar'); "
        + TOGGLE + "where('panel'); " + EXIT
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "bar 600 760 200 40" in lines
    assert "panel 416 160 384 640" in lines
    # Where the bar was, not the panel.
    assert saved_position(path) == ["bar_x=600", "bar_y=760"]
    action = WHERE + "where('again'); " + TOGGLE + "where('bar'); " + EXIT
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "again 416 160 384 640" in lines
    assert "bar 600 760 200 40" in lines
    assert saved_position(path) == ["bar_x=600", "bar_y=760"]


def test_place_and_sizes_of_the_bar_are_used_together(run_script, path):
    settings = path.with_name("settings.ini")
    path.parent.mkdir()
    settings.write_text(
        "[General]\nbar_width=388\nbar_height=68\npanel_width=400\npanel_height=500\n"
        "bar_x=30\nbar_y=60\n"
    )
    action = WHERE + "where('panel'); " + TOGGLE + "where('bar'); " + EXIT
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "panel 30 60 400 500" in lines
    assert "bar 30 60 388 68" in lines
    assert saved_position(path) == ["bar_x=30", "bar_y=60"]
    text = settings.read_text().splitlines()
    for line in ("bar_width=388", "bar_height=68", "panel_width=400", "panel_height=500"):
        assert line in text


@pytest.mark.parametrize(
    "content",
    [
        "bar_x=5000\nbar_y=5000\n",
        "bar_x=-3000\nbar_y=100\n",
        "bar_x=abc\nbar_y=100\n",
        "bar_x=100\n",
    ],
)
def test_place_that_cannot_be_used_is_the_middle(run_script, path, content):
    path.parent.mkdir()
    # In the look of Windows, whose panel is not as high as the screen.
    path.with_name("settings.ini").write_text("[General]\nstyle=windows\n" + content)
    action = (
        "area = self.available_area(); "
        "print('middle', self.geometry().center() == area.center()); " + EXIT
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "middle True" in lines
    # The place where it really is replaces it.
    assert saved_position(path) == ["bar_x=208", "bar_y=80"]


def test_shutdown_saves_the_place_of_the_bar_even_without_returning(
    run_script, path
):
    action = (
        TOGGLE + "self.move(150, 70); "
        "assert send(self, 0x11, 0, 0); time.sleep(0.5); send(self, 0x16, 1, 0); "
        "print('ended'); sys.stdout.flush(); os.kill(os.getpid(), 7)"
    )
    output = run_script(SCRIPT.format(action=action), "windows", code=7)
    assert "ended" in output
    assert saved_position(path) == ["bar_x=150", "bar_y=70"]
    assert_saved(path)


# Like the window of Windows for choosing a program: it has its own loop, which
# the app cannot end. Only closing it can.
CHOOSING = """from PySide6.QtCore import QEventLoop
        from godraw import file_dialog
        closed = []
        def choose(dialog, owner, title, ok_label, types):
            print('opened', flush=True)
            # So that close() calls Close of the window.
            dialog._dialog = 'open'
            while not closed:
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
            dialog._dialog = None
            print('closed', flush=True)
            return None
        file_dialog.FileDialog.choose = choose
        file_dialog._close = lambda window, result: closed.append(result)
        """
# Without showing the main window.
CHOOSE_PROGRAM = FIND_MAIN_WINDOW + "main.timing.programs.add_button.click(); "


def test_window_for_choosing_a_program_closes_when_the_app_exits(run_script, path):
    action = CHOOSING + at(200, "self.exit_requested.emit()") + CHOOSE_PROGRAM
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines[-3:] == ["opened", "closed", "main returned"]
    assert_saved(path)


def test_window_for_choosing_a_program_closes_when_windows_shuts_down(run_script, path):
    # Cancelled, so that it can still exit normally.
    shutdown = (
        "assert send(self, 0x11, 0, 0); print('asked', closed, flush=True); "
        "send(self, 0x16, 0, 0)"
    )
    action = (
        CHOOSING
        + at(200, shutdown)
        + at(600, "print('later', flush=True)", EXIT)
        + CHOOSE_PROGRAM
    )
    lines = run_script(SCRIPT.format(action=action), "windows").splitlines()
    # The records were saved first, then it closed.
    cancelled = file_dialog.CANCELLED
    assert lines[-5:] == ["opened", f"asked [{cancelled}]", "closed", "later", "main returned"]
    assert_saved(path)


# For the focus mode (F2). Stops manual timing and the system time, so that
# time only passes in wait(), with a check every 5 seconds. wait(0) is one
# check, from which the time without drawing counts. Nothing is drawn until
# drawing[0] is set.
REMIND = """drawing = [False]
        entry.is_drawing = lambda *args: drawing[0]
        self.panel.start_button.click()
        controller = self.findChild(entry.TimerController)
        now = [time.time_ns() // 10**6]
        time.time_ns = lambda: now[0] * 10**6

        def wait(seconds):
            for passed in [5] * (seconds // 5) + [seconds % 5]:
                now[0] += passed * 1000
                controller.tick()

        def state(name):
            popup = entry.popup
            print(name, popup.isVisible(), ascii(popup.text.text()))

        """


def reminder_line(name, minutes):
    """Return what state() of REMIND prints while the reminder is shown, and
    says that there was no drawing for this many minutes."""
    text = STRINGS["reminder.text"].format(minutes=minutes)
    return f"{name} True {ascii(text)}"


def hidden(lines, *names):
    """Return whether state() of REMIND found the reminder hidden every time."""
    found = [line.split(" False ")[0] for line in lines if " False " in line]
    return all(found.count(name) == 1 for name in names)


def reminder_lines(run_script, action, platform="offscreen", leave=EXIT):
    output = run_script(SCRIPT.format(action=REMIND + action + leave), platform)
    assert "ERROR" not in output
    lines = output.splitlines()
    assert lines[-1] == "main returned"
    return lines


def test_reminder_is_shown_after_the_minutes_without_drawing(run_script, path):
    write_settings(path, focus_mode="true", remind_minutes=2)
    action = (
        "state('start'); wait(0); wait(115); state('early'); "
        "wait(5); state('due'); wait(900); state('stays'); "
        "drawing[0] = True; wait(5); state('drawing'); "
        "wait(900); state('still drawing'); "
        "drawing[0] = False; wait(115); state('stopped'); "
        "wait(5); state('again'); "
        # Manual timing counts as drawing too.
        "self.panel.start_button.click(); wait(1); state('manual'); "
        "wait(900); state('still manual'); "
        "self.panel.start_button.click(); wait(115); state('paused'); "
        "wait(5); state('third'); "
    )
    lines = reminder_lines(run_script, action)
    for name in ("due", "again", "third"):
        assert reminder_line(name, 2) in lines
    # It says how long it really was, 15 minutes later.
    assert reminder_line("stays", 17) in lines
    assert hidden(
        lines,
        "start",
        "early",
        "drawing",
        "still drawing",
        "stopped",
        "manual",
        "still manual",
        "paused",
    )


def test_button_of_the_reminder_hides_it_until_the_minutes_passed_again(
    run_script, path
):
    write_settings(path, focus_mode="true", remind_minutes=1)
    action = (
        "wait(0); wait(60); state('due'); "
        "entry.popup.button.click(); state('clicked'); "
        # Without drawing meanwhile.
        "wait(55); state('early'); wait(5); state('again'); "
        "entry.popup.button.click(); wait(55); state('twice'); "
        "wait(5); state('third'); "
        # Drawing starts the time again.
        "drawing[0] = True; wait(5); state('drawing'); "
        "drawing[0] = False; wait(55); state('stopped'); wait(5); state('new'); "
    )
    lines = reminder_lines(run_script, action)
    # It says how long there was no drawing, not since when it was clicked.
    assert reminder_line("due", 1) in lines
    assert reminder_line("again", 2) in lines
    assert reminder_line("third", 3) in lines
    assert reminder_line("new", 1) in lines
    assert hidden(lines, "clicked", "early", "twice", "drawing", "stopped")


def test_focus_mode_is_off_at_first_and_reminds_once_it_is_turned_on(
    run_script, path
):
    # The entry of the menu of the tray icon changes the setting, and with it
    # the switch on the timing page and the reminder.
    show = "print('focus', entry.settings.focus_mode, main.timing.focus.isChecked()); "
    action = FIND_MAIN_WINDOW + (
        f"{show}wait(0); wait(3600); state('off'); "
        f"entry.tray.contextMenu().actions()[2].trigger(); {show}"
        "wait(0); wait(295); state('early'); wait(5); state('due'); "
        f"entry.tray.contextMenu().actions()[2].trigger(); {show}state('back'); "
        "wait(0); wait(3600); state('never'); "
    )
    lines = reminder_lines(run_script, action)
    assert [line for line in lines if line.startswith("focus")] == [
        "focus False False",
        "focus True True",
        "focus False False",
    ]
    assert hidden(lines, "off", "early", "back", "never")
    assert reminder_line("due", 5) in lines
    saved = path.with_name("settings.ini").read_text().splitlines()
    assert "focus_mode=false" in saved and "focus_mode=true" not in saved


@pytest.mark.parametrize(
    "off, on",
    [
        ("entry.settings.focus_mode = False", "entry.settings.focus_mode = True"),
        # The fake detection does not look at the programs.
        ("entry.settings.programs = ()", "entry.settings.programs = ('a.exe',)"),
        (
            "entry.settings.automatic_timing = False",
            "entry.settings.automatic_timing = True",
        ),
    ],
)
def test_reminder_needs_focus_mode_programs_and_automatic_timing(
    run_script, path, off, on
):
    write_settings(path, focus_mode="true", remind_minutes=1)
    action = (
        "wait(0); wait(60); state('due'); "
        # Hidden at once, not only after the next check.
        f"{off}; state('off'); wait(0); wait(3600); state('never'); "
        f"{on}; state('on'); wait(0); wait(55); state('early'); "
        "wait(5); state('again'); "
    )
    lines = reminder_lines(run_script, action)
    # The time without drawing starts again too.
    for name in ("due", "again"):
        assert reminder_line(name, 1) in lines
    assert hidden(lines, "off", "never", "on", "early")


@pytest.mark.parametrize(
    "content",
    [
        programs_content() + "focus_mode=true\nremind_minutes=1\n",
        programs_content("a.exe", automatic="false") + "focus_mode=true\n",
        programs_content("a.exe") + "focus_mode=false\nremind_minutes=1\n",
        programs_content("a.exe") + "remind_minutes=1\n",
    ],
)
def test_reminder_that_is_not_possible_from_the_start_never_shows(
    run_script, path, content
):
    path.parent.mkdir()
    path.with_name("settings.ini").write_text(content)
    action = "wait(0); wait(3600); print('visible', entry.popup.isVisible()); "
    assert "visible False" in reminder_lines(run_script, action)


def test_changed_minutes_of_the_reminder_are_used(run_script, path):
    write_settings(path, focus_mode="true", remind_minutes=3)
    action = (
        "wait(0); wait(60); state('before'); "
        "entry.settings.remind_minutes = 1; state('changed'); "
        "wait(0); state('shorter'); "
        "entry.settings.remind_minutes = 60; wait(0); state('longer'); "
        "wait(3535); state('early'); wait(5); state('due'); "
    )
    lines = reminder_lines(run_script, action)
    # The next check uses the minutes. The text is about the time that passed.
    assert reminder_line("shorter", 1) in lines
    assert reminder_line("due", 60) in lines
    assert hidden(lines, "before", "changed", "longer", "early")


def test_reminder_says_how_long_there_really_was_no_drawing(run_script, path):
    write_settings(path, focus_mode="true", remind_minutes=2)
    action = (
        "wait(0); wait(120); state('due'); wait(55); state('same'); "
        "wait(5); state('next'); wait(3420); state('hour'); "
        "wait(60); state('longer'); "
        # Also for the settings that do not start the time again.
        "entry.settings.remind_minutes = 1; state('changed'); "
        "entry.settings.transparency = 30; wait(0); state('other'); "
    )
    lines = reminder_lines(run_script, action)
    assert reminder_line("due", 2) in lines
    assert reminder_line("same", 2) in lines
    assert reminder_line("next", 3) in lines
    assert reminder_line("hour", 60) in lines
    for name in ("longer", "changed", "other"):
        assert reminder_line(name, 61) in lines


# Prints the title of the reminder, and where it is on the primary screen.
LOOK = """def look(name):
            popup = entry.popup
            area = QApplication.primaryScreen().availableGeometry()
            rect = popup.geometry()
            right, below = area.right() - rect.right(), area.bottom() - rect.bottom()
            left, above = rect.left() - area.left(), rect.top() - area.top()
            if (right, below) == (16, 16):
                place = "corner"
            elif abs(left - right) <= 1 and abs(above - below) <= 1:
                place = "middle"
            else:
                place = "elsewhere"
            print(name, popup.isVisible(), ascii(popup.title.text()), place)

        """


def test_reminder_has_its_own_title_in_the_corner_without_these_settings(
    run_script, path
):
    write_settings(path, focus_mode="true", remind_minutes=1)
    action = LOOK + "wait(0); wait(60); look('due'); "
    lines = reminder_lines(run_script, action)
    own = ascii(STRINGS["reminder.title"])
    assert f"due True {own} corner" in lines


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
def test_reminder_has_the_title_and_the_place_of_the_settings(
    run_script, path, platform
):
    write_settings(
        path,
        focus_mode="true",
        remind_minutes=1,
        remind_title="Draw now",
        remind_centered="true",
    )
    action = LOOK + (
        "wait(0); wait(60); look('start'); "
        # At once, while it is shown.
        "entry.settings.remind_title = ''; look('own'); "
        "entry.settings.remind_centered = False; look('corner'); "
        "entry.settings.remind_title = 'Go on'; look('other'); "
        "entry.settings.remind_centered = True; look('again'); "
        # Also while it is hidden.
        "entry.popup.button.click(); look('clicked'); "
        "entry.settings.remind_title = 'Later'; "
        "entry.settings.remind_centered = False; "
        "wait(60); look('later'); "
    )
    lines = reminder_lines(run_script, action, platform)
    own = ascii(STRINGS["reminder.title"])
    assert "start True 'Draw now' middle" in lines
    assert f"own True {own} middle" in lines
    assert f"corner True {own} corner" in lines
    assert "other True 'Go on' corner" in lines
    assert "again True 'Go on' middle" in lines
    assert "clicked False 'Go on' middle" in lines
    assert "later True 'Later' corner" in lines
    saved = path.with_name("settings.ini").read_text().splitlines()
    assert "remind_title=Later" in saved and "remind_centered=false" in saved


# What Windows uses to decide if a window gets the keyboard focus when it is
# shown or clicked, has a button in the taskbar, and stays above others.
# Nothing is really shown, so this cannot check which window is active.
EXTENDED_STYLE = (
    "style = lambda window: ctypes.windll.user32.GetWindowLongW("
    "ctypes.c_void_p(int(window.winId())), -20); "
    "show = lambda name, window: print(name, *("
    "bool(style(window) & bit) for bit in (0x08000000, 0x80, 0x8))); "
)


def test_windows_never_activates_the_reminder(run_script, path):
    write_settings(path, focus_mode="true", remind_minutes=1)
    action = EXTENDED_STYLE + FIND_MAIN_WINDOW + (
        "wait(0); wait(60); state('due'); popup = entry.popup; "
        "show('popup', popup); show('floating', self); show('main', main); "
        "print('without activating', popup.testAttribute("
        "Qt.WidgetAttribute.WA_ShowWithoutActivating)); "
        "from PySide6.QtGui import QGuiApplication; "
        "area = QGuiApplication.primaryScreen().availableGeometry(); "
        "print('corner', area.bottomRight() - popup.geometry().bottomRight()); "
        "print('inside', area.contains(popup.geometry())); "
    )
    lines = reminder_lines(run_script, action, "windows")
    assert reminder_line("due", 1) in lines
    # No activation, tool window, topmost.
    assert "popup True True True" in lines
    # The others can be activated, so the check can tell the difference.
    assert "floating False True True" in lines
    assert "main False False False" in lines
    assert "without activating True" in lines
    assert "corner PySide6.QtCore.QPoint(16, 16)" in lines
    assert "inside True" in lines


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
@pytest.mark.parametrize("leave", [TRAY_EXIT, "self.menu.actions()[-1].trigger()"])
def test_reminder_is_closed_when_the_app_exits(run_script, path, platform, leave):
    write_settings(path, focus_mode="true", remind_minutes=1)
    action = (
        "wait(0); wait(60); state('due'); "
        "QApplication.instance().aboutToQuit.connect(lambda: state('at exit')); "
    )
    lines = reminder_lines(run_script, action, platform, leave)
    assert reminder_line("due", 1) in lines
    assert hidden(lines, "at exit")
    assert_saved(path)


# What Windows knows of the main window, which has no title bar of Windows.
FRAME = FIND_MAIN_WINDOW + (
    "from ctypes import wintypes; user32 = ctypes.windll.user32; "
    "user32.SendMessageW.restype = ctypes.c_ssize_t; "
    "user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, "
    "ctypes.c_size_t, ctypes.c_ssize_t]; "
    "main.open(); main.resize(900, 600); QApplication.processEvents(); "
    "window = ctypes.c_void_p(int(main.winId())); "
    "style = user32.GetWindowLongW(window, -16); "
    # WS_CAPTION, WS_THICKFRAME, WS_SYSMENU, WS_MINIMIZEBOX, WS_MAXIMIZEBOX
    "print('styles', *(style & bit == bit for bit in "
    "(0xC00000, 0x40000, 0x80000, 0x20000, 0x10000))); "
    "user32.GetSystemMenu.restype = ctypes.c_void_p; "
    "print('menu', bool(user32.GetSystemMenu(window, False))); "
    # SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED:
    # Windows asks again how much of the window is its own.
    "user32.SetWindowPos(window, None, 0, 0, 0, 0, 0x37); "
    "outer, inner = wintypes.RECT(), wintypes.RECT(); "
    "user32.GetWindowRect(window, ctypes.byref(outer)); "
    "user32.GetClientRect(window, ctypes.byref(inner)); "
    "ratio = main.devicePixelRatioF(); "
    "print('size', outer.right - outer.left == inner.right > 0, "
    "outer.bottom - outer.top == inner.bottom > 0); "
    "hit = lambda x, y: user32.SendMessageW(window, 0x84, 0, "
    "(outer.top + round(y * ratio) & 0xFFFF) << 16 "
    "| outer.left + round(x * ratio) & 0xFFFF); "
    "print('hits', hit(450, 2), hit(450, 16), hit(20, 30), hit(761, 16), "
    "hit(763, 16), hit(880, 16), hit(450, 33), hit(450, 300), hit(898, 300), "
    "hit(830, 16)); "
    # What Windows tells if the mouse moves to the button that it knows, and
    # clicks it twice: WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN and WM_NCLBUTTONUP
    # with HTMAXBUTTON.
    "click = lambda: [user32.SendMessageW(window, message, 9, 0) "
    "for message in (0xA0, 0xA1, 0xA2)]; "
    "first = click(); QApplication.processEvents(); once = main.isMaximized(); "
    "second = click(); QApplication.processEvents(); "
    "print('clicks', first, once, second, main.isMaximized()); "
)


@pytest.mark.parametrize("hidden", [False, True])
def test_windows_takes_the_top_of_the_main_window_for_its_title_bar(
    run_script, hidden
):
    """Also with a window that is really shown, on a desktop that is not."""
    script = SCRIPT.format(action=FRAME + EXIT)
    lines = run_script(script, "windows", hidden=hidden).splitlines()
    assert "styles True True True True True" in lines
    assert "menu True" in lines
    # All of the window is its own.
    assert "size True True" in lines
    # HTTOP, HTCAPTION three times, HTCLIENT four times, HTRIGHT, HTMAXBUTTON
    assert "hits 12 2 2 2 1 1 1 1 11 9" in lines
    # The window answers the clicks itself, with 0.
    assert "clicks [0, 0, 0] True [0, 0, 0] False" in lines


def test_main_window_asks_nothing_of_windows_without_real_windows(run_script):
    action = FIND_MAIN_WINDOW + (
        "calls = []; effect = main.windowEffect; "
        "effect.addWindowAnimation = effect.addShadowEffect = calls.append; "
        "main.open(); QApplication.processEvents(); print('asked', calls); "
    )
    lines = run_script(SCRIPT.format(action=action + EXIT)).splitlines()
    assert "asked []" in lines


# A right click on the top of the main window, as Windows tells it, on a
# desktop where the window is really shown. Posted, because the menu does not
# return before it is closed. A timer looks for the menu, and then closes it or
# presses the key of something that it has.
RIGHT_CLICK = FIND_MAIN_WINDOW + """from ctypes import wintypes
        from PySide6.QtTest import QTest
        user32 = ctypes.windll.user32
        user32.GetSystemMenu.restype = ctypes.c_void_p
        class Info(ctypes.Structure):
            _fields_ = [(name, wintypes.DWORD) for name in ("size", "flags")] + [
                (name, wintypes.HWND)
                for name in ("active", "focus", "capture", "menu", "moved", "caret")
            ] + [("place", wintypes.RECT)]
        def ime_open():
            imm32 = ctypes.windll.imm32
            imm32.ImmGetContext.restype = ctypes.c_void_p
            hwnd = ctypes.c_void_p(int(main.winId()))
            context = ctypes.c_void_p(imm32.ImmGetContext(hwnd))
            if not context.value:
                return None
            try:
                return bool(imm32.ImmGetOpenStatus(context))
            finally:
                imm32.ImmReleaseContext(hwnd, context)
        def right_click(name, message, found, x, y, key=0, looks=8):
            window = ctypes.c_void_p(int(main.winId()))
            outer = wintypes.RECT()
            user32.GetWindowRect(window, ctypes.byref(outer))
            ratio = main.devicePixelRatioF()
            seen = []
            timer = QTimer()
            def look():
                info = Info()
                info.size = ctypes.sizeof(info)
                thread = ctypes.windll.kernel32.GetCurrentThreadId()
                user32.GetGUIThreadInfo(thread, ctypes.byref(info))
                # GUI_INMENUMODE or GUI_POPUPMENUMODE
                opened = bool(info.flags & 0x14)
                look.count += 1
                if not seen:
                    if not opened and look.count < looks:
                        return
                    menu = ctypes.c_void_p(user32.GetSystemMenu(window, False))
                    # Whether a menu is open, whether it is the one of
                    # this window, and MF_GRAYED of what restores, moves,
                    # resizes, minimizes, maximizes and closes the window.
                    seen.extend([opened, info.menu == window.value, [
                        user32.GetMenuState(menu, command, 0) & 1
                        for command in (0xF120, 0xF010, 0xF000, 0xF020, 0xF030, 0xF060)
                    ]])
                    look.since = look.count
                if not opened:
                    timer.stop()
                    return
                # Until the menu has closed. The script waits below the
                # menu and would never go on if the first try came
                # before the menu takes anything.
                waited = look.count - look.since
                if key and waited < 40:
                    if waited % 10 == 0:
                        # How it was, in case no key is taken.
                        shown = user32.FindWindowW("#32768", None)
                        look.states.append([
                            info.flags,
                            info.menu == window.value,
                            bool(shown and user32.IsWindowVisible(shown)),
                            info.active == window.value,
                            ime_open(),
                        ])
                        # WM_KEYDOWN, which the open menu takes.
                        user32.PostMessageW(window, 0x100, key, 0)
                        look.tries += 1
                else:
                    user32.EndMenu()
                    look.tries += 1
            look.count = look.tries = 0
            look.states = []
            timer.timeout.connect(look)
            timer.start(50)
            point = (outer.top + round(y * ratio) & 0xFFFF) << 16
            point |= outer.left + round(x * ratio) & 0xFFFF
            user32.PostMessageW(window, message, found, point)
            while not seen:
                QTest.qWait(50)
            # What was chosen is done after the menu has closed. It
            # always closes, see look().
            while timer.isActive():
                QTest.qWait(50)
            QTest.qWait(300)
            if key and look.tries >= 5:
                # Four keys and then EndMenu, again if the menu took a while
                # to close: the menu took none, which happens for a while
                # sometimes, whatever is sent.
                print("no key taken", name, look.states)
            print(name, bool(user32.IsWindowVisible(window)), main.isMaximized(), seen)
            if look.tries > 1:
                print("tries", name, look.tries)
        main.open()
        main.resize(900, 600)
        QTest.qWait(200)
        # WM_NCRBUTTONUP where Windows finds the title bar.
        right_click("title bar", 0xA5, 2, 450, 16, looks=100)
        # Where it finds the top edge, and WM_RBUTTONUP in the window's own part.
        right_click("edge", 0xA5, 12, 450, 2)
        right_click("page", 0x205, 0, 450, 300)
        # X maximizes.
        right_click("chosen", 0xA5, 2, 450, 16, 0x58, looks=100)
        right_click("maximized", 0xA5, 2, 450, 16, looks=100)
        # R restores.
        right_click("chosen again", 0xA5, 2, 450, 16, 0x52, looks=100)
        print("restored", main.isMaximized(), main.size().toTuple())
        main.close()
        """


def test_right_click_on_the_top_of_the_main_window_shows_its_menu(run_script):
    script = SCRIPT.format(action=RIGHT_CLICK + EXIT)
    output = run_script(script, "windows", hidden=True)
    lines = output.splitlines()
    # All of it if one is missing, which pytest would shorten.
    for line in (
        # Restoring is gray in the menu, of this window.
        "title bar True False [True, True, [1, 0, 0, 0, 0, 0]]",
        "edge True False [False, False, [1, 0, 0, 0, 0, 0]]",
        "page True False [False, False, [1, 0, 0, 0, 0, 0]]",
    ):
        assert line in lines, output
    # Not when the open menu took no key, which is not about the app. A key
    # that is taken without what it chose being done still fails.
    untaken = [line for line in lines if line.startswith("no key taken")]
    if untaken:
        pytest.skip("\n".join(untaken))
    for line in (
        # What is chosen there is done: the window is maximized.
        "chosen True True [True, True, [1, 0, 0, 0, 0, 0]]",
        # Moving, resizing and maximizing are gray.
        "maximized True True [True, True, [0, 1, 1, 0, 1, 0]]",
        "chosen again True False [True, True, [0, 1, 1, 0, 1, 0]]",
        "restored False (900, 600)",
    ):
        assert line in lines, output


PLACE = FIND_MAIN_WINDOW + (
    "from ctypes import wintypes; from PySide6.QtTest import QTest; "
    "main.open(); QTest.qWait(300); "
    "window = ctypes.c_void_p(int(main.winId())); "
    "area = main.screen().availableGeometry(); frame = main.frameGeometry(); "
    "middle = frame.center() - area.center(); "
    "outer = wintypes.RECT(); "
    "ctypes.windll.user32.GetWindowRect(window, ctypes.byref(outer)); "
    "ratio = main.devicePixelRatioF(); "
    "print('place', bool(ctypes.windll.user32.IsWindowVisible(window)), "
    "area.contains(frame), abs(middle.x()) <= 1, abs(middle.y()) <= 1, "
    "frame == main.geometry(), "
    # Windows has it there too.
    "(round(outer.left / ratio), round(outer.top / ratio)) == frame.topLeft().toTuple(), "
    "frame.size() == expected.boundedTo(area.size())); "
    "main.close(); "
)


@pytest.mark.parametrize("kept", [None, (1200, 800), (700, 500), (3000, 2000)])
def test_main_window_opens_in_the_middle_of_what_is_free(run_script, path, kept):
    """With a window that is really shown, on a desktop that is not."""
    if kept:
        path.parent.mkdir()
        content = f"[General]\nmain_width={kept[0]}\nmain_height={kept[1]}\n"
        path.with_name("settings.ini").write_text(content)
    size = kept or (1000, 680)
    action = f"from PySide6.QtCore import QSize; expected = QSize{size}; " + PLACE
    script = SCRIPT.format(action=action + EXIT)
    lines = run_script(script, "windows", hidden=True).splitlines()
    assert "place True True True True True True True" in lines


MAXIMIZED_AND_MINIMIZED = FIND_MAIN_WINDOW + (
    "from PySide6.QtTest import QTest; "
    "main.open(); main.resize(930, 630); QTest.qWait(200); "
    "main.showMaximized(); QTest.qWait(300); "
    "main.showMinimized(); QTest.qWait(300); "
    "print('states', main.isMaximized(), main.isMinimized()); "
)


@pytest.mark.parametrize(
    "leave",
    [
        # What the taskbar sends to close a window: WM_SYSCOMMAND with SC_CLOSE.
        "send(main, 0x112, 0xF060, 0)",
        "main.close()",
        # Only when the app exits.
        "pass",
    ],
)
def test_size_of_a_maximized_window_that_was_minimized_is_kept(
    run_script, path, leave
):
    """With a window that is really shown, on a desktop that is not.

    Windows has the size of the maximized window as the one to restore for a
    window like this when it is hidden.
    """
    action = MAXIMIZED_AND_MINIMIZED + (
        f"{leave}; QTest.qWait(300); "
        "size = entry.settings.main_size; "
        "print('left', main.isHidden(), size and size.toTuple()); "
    )
    script = SCRIPT.format(action=action + EXIT)
    lines = run_script(script, "windows", hidden=True).splitlines()
    assert "states True True" in lines
    # Minimizing already hides the window for Qt, which keeps the size then.
    hidden = leave != "pass"
    assert f"left {hidden} (930, 630)" in lines
    assert main_size(path) == ["main_height=630", "main_width=930"]


CHANGE_THE_FILE = FIND_MAIN_WINDOW + (
    "main.open(); main.resize(740, 610); QApplication.processEvents(); "
    "file = Path(os.environ['LOCALAPPDATA'], 'GoDraw', 'settings.ini'); "
    "print('before', self._transparency, self.blurred, entry.settings.manual_timing); "
    "file.write_text(file.read_text() + 'transparency=55' + chr(10) + 'blur=true' + chr(10)); "
    "main.close(); "
    "print('after', self._transparency, self.blurred, entry.settings.manual_timing); "
)


def test_app_uses_what_the_file_changed_when_the_main_window_closes(run_script, path):
    """Keeping the size of the window reads the file again."""
    path.parent.mkdir()
    path.with_name("settings.ini").write_text(
        programs_content("krita.exe", automatic="false") + "transparency=30\n"
    )
    lines = run_script(SCRIPT.format(action=CHANGE_THE_FILE + EXIT)).splitlines()
    assert "before 30 False True" in lines
    assert "after 55 True True" in lines
    assert main_size(path) == ["main_height=610", "main_width=740"]


def names_in(folder):
    return sorted(file.name for file in folder.iterdir())


def start_and_exit(run_script, action=""):
    """Return the days that it can have been while the app was running."""
    days = [datetime.now().date().isoformat()]
    output = run_script(SCRIPT.format(action=action + EXIT))
    assert "main returned" in output
    start_and_exit.output = output
    return {*days, datetime.now().date().isoformat()}


# Shows the copies while the app is running, and then saves a record.
SHOW_COPIES_AND_FINISH = (
    "copies = Path(os.environ['LOCALAPPDATA'], 'GoDraw', 'backups'); "
    "print('copies', *sorted(file.name for file in copies.rglob('*'))); "
    "self.panel.finish_button.click(); "
)


def test_records_and_settings_are_copied_when_the_app_starts(run_script, path):
    path.parent.mkdir()
    settings = path.with_name("settings.ini")
    settings.write_text("[General]\ntransparency=30\n")
    days = start_and_exit(run_script, SHOW_COPIES_AND_FINISH)
    copies = path.with_name("backups")
    (day,) = names_in(copies)
    assert day in days
    assert names_in(copies / day) == ["records.db", "settings.ini"]
    assert "transparency=30" in (copies / day / "settings.ini").read_text()
    # It was already there while the app was running, and has the records
    # as they were before this run saved one.
    assert f"copies {day} records.db settings.ini" in start_and_exit.output
    # Nothing is told about a copy that worked.
    assert "told " not in start_and_exit.output
    assert disk(copies / day / "records.db") == ([], [])
    saved, unfinished = disk(path)
    assert len(saved) == 1 and unfinished == []
    if len(days) == 1:
        # Not again on the same day.
        before = (copies / day / "records.db").read_bytes()
        assert start_and_exit(run_script, SHOW_COPIES_AND_FINISH) == days
        assert names_in(copies) == [day]
        assert (copies / day / "records.db").read_bytes() == before
        assert len(disk(path)[0]) == 2


# Is opened again while it copies the records, which takes long here, and
# exits when the second one has ended.
SLOW_COPY_SCRIPT = APP + """
import subprocess, sys, time
from PySide6.QtCore import QTimer
from godraw import session

copy = session.back_up

def slow_copy(*args):
    command = [sys.executable, "-c", {second!r}]
    entry.second = subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf-8")
    # Long enough for it to ask, and less than it waits for an answer. It
    # ends earlier if it gets none at all.
    until = time.monotonic() + 2.5
    while entry.second.poll() is None and time.monotonic() < until:
        time.sleep(0.05)
    return copy(*args)

session.back_up = slow_copy

class Window(entry.FloatingWindow):
    def __init__(self):
        super().__init__()
        self.check_timer = QTimer(self, interval=50)
        self.check_timer.timeout.connect(self.check)
        self.check_timer.start()

    def check(self):
        if entry.second.poll() is not None:
            print("second", entry.second.returncode, entry.second.stdout.read())
            self.check_timer.stop()
            QTimer.singleShot(200, self.exit_requested.emit)

entry.FloatingWindow = Window
print("main returned", entry.main())
"""


def test_opening_it_again_while_it_copies_the_records_shows_it(run_script, path):
    output = run_script(SLOW_COPY_SCRIPT.format(second=SECOND))
    assert "second 0" in output
    assert "ERROR" not in output
    assert "main returned 0" in output
    (day,) = names_in(path.with_name("backups"))
    assert names_in(path.with_name("backups") / day) == ["records.db"]


def test_copies_go_to_the_folder_of_the_setting(run_script, path, tmp_path):
    path.parent.mkdir()
    mine = tmp_path / "my copies, 备份"
    file = QSettings(str(path.with_name("settings.ini")), QSettings.Format.IniFormat)
    file.setValue("backup_folder", str(mine))
    file.sync()
    del file
    days = start_and_exit(run_script)
    (day,) = names_in(mine)
    assert day in days
    assert names_in(mine / day) == ["records.db", "settings.ini"]
    assert not path.with_name("backups").exists()
    assert_saved(path)


# Chooses this folder on the last page, without the window of Windows, and
# says what the page then shows.
CHOOSE_FOLDER = (
    "from godraw import file_dialog; "
    "file_dialog.FileDialog.choose = lambda *args: {folder!r}; "
    + FIND_MAIN_WINDOW
    + "main.general.change_folder.click(); "
    "note = main.general.backup_note.text().replace(chr(0x200B), ''); "
    "print('note', ascii(note), main.general.backup_failed.isHidden(), flush=True); "
)


def test_folder_of_the_copies_can_be_changed_on_the_last_page(
    run_script, path, tmp_path
):
    path.parent.mkdir()
    mine = tmp_path / "my copies, 备份"
    days = start_and_exit(run_script, CHOOSE_FOLDER.format(folder=str(mine)))
    # The copy of today is made there at once.
    (day,) = names_in(mine)
    assert day in days
    assert names_in(mine / day) == ["records.db", "settings.ini"]
    lines = [STRINGS["general.backup_folder"].format(folder=mine)]
    lines.append(STRINGS["general.backup_day"].format(day=day))
    note = "\n".join(lines)
    assert f"note {ascii(note)} True" in start_and_exit.output
    # The one that was made when the app started stays where it is.
    (first,) = names_in(path.with_name("backups"))
    assert first in days
    assert names_in(path.with_name("backups") / first) == ["records.db"]
    # The next run uses the folder.
    file = QSettings(str(path.with_name("settings.ini")), QSettings.Format.IniFormat)
    assert file.value("backup_folder") == str(mine)
    del file
    before = (mine / day / "records.db").read_bytes()
    if start_and_exit(run_script) == {day}:
        assert names_in(mine) == [day]
        assert (mine / day / "records.db").read_bytes() == before
        assert names_in(path.with_name("backups")) == [day]
    assert_saved(path)


# Saves a record, and exports both kinds into this folder on the first page,
# without the window of Windows. Then says what the page shows.
EXPORT_BOTH = (
    "from godraw import file_dialog; "
    "file_dialog.FileDialog.choose = lambda *args: {folder!r}; "
    "self.panel.finish_button.click(); "
    + FIND_MAIN_WINDOW
    + "[action.trigger() for action in main.records.export_menu.actions()]; "
    "print('exported', main.records.exported.isHidden(), "
    "main.records.export_failed.isHidden(), flush=True); "
)


def test_all_records_can_be_exported_on_the_first_page(run_script, path, tmp_path):
    path.parent.mkdir()
    folder = tmp_path / "exported, 导出"
    folder.mkdir()
    days = start_and_exit(run_script, EXPORT_BOTH.format(folder=str(folder)))
    assert "exported False True" in start_and_exit.output
    table, copy = (folder / name for name in names_in(folder))
    assert (table.suffix, copy.suffix) == (".csv", ".db")
    for file in (table, copy):
        assert file.stem.removeprefix("GoDraw 记录 ") in days
    with open(table, encoding="utf-8-sig", newline="") as file:
        header, *rows = csv.reader(file)
    assert header == ["日期", "开始", "结束", "时长（分钟）", "分类", "进度", "来源"]
    ((*_, source),) = rows
    assert source == "手动"
    saved, _ = disk(copy)
    assert len(saved) == 1
    assert saved == disk(path)[0]


def test_app_starts_and_saves_if_the_records_cannot_be_copied(run_script, path):
    path.parent.mkdir()
    # No folder can be made here.
    path.with_name("backups").write_bytes(b"a file")
    days = start_and_exit(run_script)
    assert path.with_name("backups").read_bytes() == b"a file"
    assert_saved(path)
    # The user is told, because the page that says it may never be opened.
    text = STRINGS["tray.backup_failed"]
    assert text == "今日备份失败，详情见“通用”页"
    told = f"told {ascii(STRINGS['app.name'])} {ascii(text)} MessageIcon.Warning"
    assert start_and_exit.output.count("told ") == 1
    assert told in start_and_exit.output.splitlines()
    # But only once a day.
    if start_and_exit(run_script) == days and len(days) == 1:
        assert "told " not in start_and_exit.output
    assert path.with_name("backups").read_bytes() == b"a file"


# What is written in the floating window, its menu, the tray, the reminder and
# the main window, and the categories and steps that can be selected.
SHOW_LANGUAGE = FIND_MAIN_WINDOW + (
    "print('texts', ascii([self.panel.finish_button.text(), "
    "self.menu.actions()[-1].text(), entry.tray.contextMenu().actions()[-1].text(), "
    "entry.popup.button.text(), main._buttons['general'].text(), "
    "main.general.change_folder.text()])); "
    "print('names', ascii([[b.text() for b in row] for row in "
    "(self.panel.category_buttons, self.panel.step_buttons)])); "
)
# So that no time has a category or a step, and no record is saved.
NO_TIME = "self.panel.start_button.click(); entry.controller._session.reset(); "


def shown(language):
    """The line of the texts in a language."""
    texts = strings.load(language)
    keys = ["timer.finish", "menu.exit", "menu.exit", "reminder.dismiss"]
    keys += ["page.general", "general.backup_change"]
    return f"texts {ascii([texts[key] for key in keys])}"


def names(language):
    """The line of the categories and steps that a language has at first."""
    texts = strings.load(language)
    return f"names {ascii([texts['picker.categories'], texts['picker.steps']])}"


def lines_of(lines, start):
    return [line for line in lines if line.startswith(start)]


def write_settings(path, **values):
    path.parent.mkdir(exist_ok=True)
    name = str(path.with_name("settings.ini"))
    file = QSettings(name, QSettings.Format.IniFormat)
    for key, value in values.items():
        file.setValue(key, value)
    file.sync()


def saved_settings(path):
    file = QSettings(str(path.with_name("settings.ini")), QSettings.Format.IniFormat)
    return {key: file.value(key) for key in file.allKeys()}


def saved_names(path):
    """The line of the categories and steps that are the user's own."""
    options = load_options(saved_settings(path)["options"])
    # None of them has steps of its own.
    assert set(options.categories.values()) == {None}
    return f"names {ascii([list(options.categories), options.steps])}"


def test_languages_of_windows_are_asked_for_in_its_order():
    from godraw.__main__ import system_languages

    languages = system_languages()
    assert languages == QLocale.system().uiLanguages()
    assert all(isinstance(language, str) for language in languages)


@pytest.mark.parametrize(
    "windows, language",
    [
        (WINDOWS, "zh_CN"),
        ("zh-Hant-TW,zh-TW,en-US", "zh_CN"),
        ("ja-Jpan-JP,ja-JP,ja,zh-CN", "ja"),
        ("en-GB,ja-JP", "en"),
        ("fr-FR,fr,zh-CN,ja-JP", "en"),
        ("", "en"),
    ],
)
def test_first_start_is_in_the_language_of_windows(run_script, path, windows, language):
    action = NO_TIME + SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows=windows).splitlines()
    assert shown(language) in lines
    # Without records, the categories and steps are those of the language.
    assert names(language) in lines
    assert "main returned" in lines
    # The choice is still left to Windows.
    saved = saved_settings(path)
    assert not saved.get("language") and "options" not in saved


@pytest.mark.parametrize("language", strings.LANGUAGES)
@pytest.mark.parametrize("windows", [WINDOWS, "ja-JP", "en-US"])
def test_language_that_the_user_chose_is_used_from_the_start(
    run_script, path, language, windows
):
    write_settings(path, language=language)
    action = NO_TIME + SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows=windows).splitlines()
    assert shown(language) in lines
    assert saved_settings(path)["language"] == language


def test_saved_language_that_does_not_exist_is_left_to_windows(run_script, path):
    write_settings(path, language="fr")
    action = SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows="ja-JP").splitlines()
    assert shown("ja") in lines


@pytest.mark.parametrize("language", ["en", "ja"])
def test_menu_of_text_fields_is_in_the_language_of_the_texts(run_script, path, language):
    # Also in Japanese, which the library had no texts for.
    write_settings(path, language=language)
    action = MENU_COPY + "QApplication.quit()"
    output = run_script(SCRIPT.format(action=action))
    assert f"copy: {ascii(strings.load(language)['field.copy'])}" in output


def test_records_that_cannot_be_opened_are_reported_in_the_language(run_script, path):
    write_settings(path, language="en")
    path.write_bytes(b"not a database" * 100)
    output = run_script(SCRIPT.format(action="pass"), code=1)
    texts = strings.load("en")
    reason = texts["error.damaged"]
    assert texts["error.cannot_open"].format(reason=reason, path=path) in output
    assert STRINGS["error.damaged"] not in output


def test_language_changes_at_once_everywhere_while_time_goes_on(run_script, path):
    state = (
        "print('time', entry.controller._session.timer.state.name, "
        "entry.controller._session.timer.elapsed_ms() > before); "
        "before = entry.controller._session.timer.elapsed_ms(); "
    )
    card = (
        "QApplication.processEvents(); record, = self.panel.record_cards; "
        # All of the second line, however narrow the panel is.
        "print('card', ascii((record.title.text(), record.when._full_text))); "
    )
    action = FIND_MAIN_WINDOW + (
        # With a record in the list of the latest ones.
        "self.panel.finish_button.click(); self.panel.start_button.click(); "
        "main.open(); before = 0; pages = [main.general]; "
        + SHOW_LANGUAGE
        + STATUS
        + card
        + MENU_COPY
        + "entry.settings.language = 'en'; "
        + SHOW_LANGUAGE
        + STATUS
        + card
        + MENU_COPY
        + state
        + "pages.append(main.general); entry.settings.language = 'ja'; "
        + SHOW_LANGUAGE
        + STATUS
        + card
        + state
        + "pages.append(main.general); entry.settings.language = ''; "
        + SHOW_LANGUAGE
        + STATUS
        + card
        + MENU_COPY
        + state
        + "pages.append(main.general); print('pages', len(set(map(id, pages)))); "
        "print('shown', main.isVisible(), self.isVisible(), "
        "main.pages.currentWidget() is main.records); "
        "QTimer.singleShot(100, self.exit_requested.emit)"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "texts") == [
        shown("zh_CN"),
        shown("en"),
        shown("ja"),
        shown("zh_CN"),
    ]
    # Not only at the next tick.
    assert lines_of(lines, "status") == [
        f"status {ascii(strings.load(language)['timer.running'])}"
        for language in ("zh_CN", "en", "ja", "zh_CN")
    ]
    cards = lines_of(lines, "card")
    assert len(cards) == 4
    for line, language in zip(cards, ("zh_CN", "en", "ja", "zh_CN")):
        texts = strings.load(language)
        assert line.startswith(f"card ({ascii(texts['records.nothing'])}, ")
        assert ascii(texts["records.manual"])[1:-1] in line
    chinese = ascii(chr(0x590D) + chr(0x5236))
    assert lines_of(lines, "copy") == [
        f"copy: {chinese}",
        "copy: 'Copy'",
        f"copy: {chinese}",
    ]
    assert lines_of(lines, "time") == ["time RUNNING True"] * 3
    # Each language has its own pages, in the windows that were open.
    assert "pages 4" in lines
    assert "shown True True True" in lines
    assert "main returned" in lines
    assert_saved(path)
    assert saved_settings(path)["shown_language"] == "zh_CN"


def test_pages_are_only_made_again_for_another_language(run_script, path):
    action = FIND_MAIN_WINDOW + (
        "main.open(); page = main.general; calls = []; again = main.retranslate; "
        "main.retranslate = lambda: (calls.append(1), again()); "
        "entry.settings.transparency = 20; entry.settings.language = 'zh_CN'; "
        "entry.settings.language = ''; entry.settings.blur = True; "
        "print('same', main.general is page, calls); "
        "entry.settings.language = 'en'; entry.settings.transparency = 30; "
        "entry.settings.language = 'en'; "
        "print('other', main.general is page, calls); "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "same True []" in lines
    assert "other False [1]" in lines


def test_title_that_is_saved_by_the_change_does_not_change_the_language_twice(
    run_script, path
):
    # The page saves what was typed when it is hidden, which reports a change
    # of the settings while the pages are made again.
    action = FIND_MAIN_WINDOW + (
        "main.open(); main.pages.setCurrentWidget(main.timing); "
        "QApplication.processEvents(); field = main.timing.title_field; "
        "field.setFocus(); field.setText('mine'); field.setModified(True); "
        "calls = []; again = main.retranslate; "
        "main.retranslate = lambda: (calls.append(1), again()); "
        "entry.settings.language = 'en'; QApplication.processEvents(); "
        "print('calls', calls, entry.settings.remind_title, "
        "main.timing.title_field.text(), ascii(entry.popup.title.text())); "
        + SHOW_LANGUAGE
        + "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert "calls [1] mine mine 'mine'" in lines
    assert shown("en") in lines


def test_names_follow_the_language_while_nothing_has_them(run_script, path):
    action = NO_TIME + (
        "entry.settings.language = 'en'; "
        + SHOW_LANGUAGE
        + "entry.settings.language = 'ja'; "
        + SHOW_LANGUAGE
        + "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "names") == [names("en"), names("ja")]
    assert "options" not in saved_settings(path)
    # Also after a restart, in another language of Windows.
    action = NO_TIME + SHOW_LANGUAGE + "entry.settings.language = ''; "
    action += SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows="en-US").splitlines()
    assert lines_of(lines, "names") == [names("ja"), names("en")]
    assert "options" not in saved_settings(path)


def test_names_of_a_language_chosen_while_it_runs_are_those_of_its_records(
    run_script, path
):
    # Nothing has the names when the language changes. Then time is kept
    # for the next start, with a category in that language.
    action = NO_TIME + (
        "entry.settings.language = 'en'; self.panel.category_buttons[0].click(); "
        "self.panel.start_button.click(); "
        + SHOW_LANGUAGE
        + "QTimer.singleShot(300, self.exit_requested.emit)"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert names("en") in lines
    assert saved_settings(path)["shown_language"] == "en"
    category = strings.load("en")["picker.categories"][0]
    assert [segment[2] for segment in disk(path)[1]] == [category]
    # They are not taken for those of the language before.
    action = SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert shown("en") in lines
    assert names("en") in lines
    assert "options" not in saved_settings(path)


@pytest.mark.parametrize(
    "use",
    [
        # Time that is running, a selected category, and a saved record.
        "pass; ",
        "entry.controller._session.reset(); self.panel.category_buttons[1].click(); ",
        "self.panel.finish_button.click(); ",
    ],
    ids=["time", "selected", "record"],
)
def test_names_that_may_be_in_records_are_kept_in_another_language(
    run_script, path, use
):
    action = (
        use
        + "entry.settings.language = 'en'; "
        + SHOW_LANGUAGE
        + "print('label', ascii(entry.controller._session.timer.label)); "
        "entry.settings.language = 'ja'; "
        + SHOW_LANGUAGE
        + "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert shown("en") in lines and shown("ja") in lines
    assert lines_of(lines, "names") == [names("zh_CN")] * 2
    if "category_buttons" in use:
        category = strings.load("zh_CN")["picker.categories"][1]
        assert f"label {ascii((category, ''))}" in lines
    # They are now the user's own, like after a change on the page.
    assert saved_names(path) == names("zh_CN")
    action = SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows="en-US").splitlines()
    assert shown("ja") in lines
    assert names("zh_CN") in lines


def test_names_of_records_are_kept_when_windows_has_another_language(
    run_script, path
):
    # Every start with this script leaves time for the next one.
    action = SHOW_LANGUAGE + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows="en-US").splitlines()
    assert names("en") in lines
    saved = saved_settings(path)
    assert saved["shown_language"] == "en" and "options" not in saved
    # In the same language, they are not made the user's own.
    lines = run_script(SCRIPT.format(action=action), windows="en-GB").splitlines()
    assert names("en") in lines
    assert "options" not in saved_settings(path)
    lines = run_script(SCRIPT.format(action=action), windows="ja-JP").splitlines()
    assert shown("ja") in lines
    assert names("en") in lines
    assert saved_settings(path)["shown_language"] == "ja"
    assert saved_names(path) == names("en")


def test_names_are_those_of_the_language_if_the_last_one_is_not_known(
    run_script, path
):
    action = SHOW_LANGUAGE + "self.exit_requested.emit()"
    run_script(SCRIPT.format(action=action), windows="en-US")
    # Like a version that had only one language, the settings are gone.
    path.with_name("settings.ini").unlink()
    assert disk(path)[1]
    lines = run_script(SCRIPT.format(action=action), windows="ja-JP").splitlines()
    assert shown("ja") in lines
    assert names("ja") in lines
    saved = saved_settings(path)
    assert saved["shown_language"] == "ja" and "options" not in saved


def test_names_of_the_user_are_never_changed_by_the_language(run_script, path):
    options = Options({"A": ["x"], "B": None}, ["y"])
    write_settings(path, options=dump_options(options))
    action = (
        "entry.settings.language = 'en'; "
        + SHOW_LANGUAGE
        + "print('saved', entry.settings.options); self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action), windows="ja-JP").splitlines()
    assert shown("en") in lines
    assert "names [['A', 'B'], ['y']]" in lines
    assert f"saved {options}" in lines


def test_names_are_kept_if_it_is_not_known_whether_records_have_them(run_script, path):
    action = NO_TIME + (
        "store = entry.controller._session._store; "
        "store.load_records = lambda limit: (_ for _ in ()).throw(OSError('busy')); "
        "entry.settings.language = 'en'; "
        + SHOW_LANGUAGE
        + "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert shown("en") in lines
    assert names("zh_CN") in lines
    assert saved_names(path) == names("zh_CN")


RELEASE = "problem.__exit__(None, None, None); "
ENGLISH = "language=en\n"


def run_in_use(run_script, action, **arguments):
    """Another program uses the settings when the app starts, so that they
    cannot be read: one that scans, copies or synchronizes files."""
    start = (
        "\nfrom settings_files import in_use\n"
        'problem = in_use(Path(os.environ["LOCALAPPDATA"], "GoDraw", "settings.ini"))\n'
        "problem.__enter__()\ncode = entry.main()\n"
    )
    script = SCRIPT.format(action=action)
    assert "\ncode = entry.main()\n" in script
    return run_script(script.replace("\ncode = entry.main()\n", start), **arguments)


@pytest.mark.parametrize("languages", ["", ENGLISH], ids=["windows", "english"])
@pytest.mark.parametrize("windows", [WINDOWS, "ja-JP"])
def test_settings_in_use_at_the_start_are_as_they_were_after_the_exit(
    run_script, path, languages, windows
):
    path.parent.mkdir()
    file = path.with_name("settings.ini")
    file.write_text(programs_content("krita.exe") + languages)
    # A start that makes the copy of today, so that the next one has none
    # to make, which would fail and be saved as told to the user.
    run_script(SCRIPT.format(action="self.exit_requested.emit()"), windows=windows)
    before = saved_settings(path)
    language = "en" if languages else strings.choose("", windows.split(","))
    assert (before.get("language"), before["shown_language"]) == (
        "en" if languages else None,
        language,
    )
    action = RELEASE + "QTimer.singleShot(300, self.exit_requested.emit)"

    lines = run_in_use(run_script, action, windows=windows).splitlines()

    assert "main returned" in lines
    # Automatic timing is not turned off, and nothing gets other names.
    assert programs_after_restart(file) == (True, ("krita.exe",))
    saved = saved_settings(path)
    assert "options" not in saved
    for key in ("language", "shown_language"):
        assert saved.get(key) == before.get(key)


@pytest.mark.parametrize("languages", ["", ENGLISH], ids=["windows", "english"])
def test_settings_in_use_until_the_exit_are_not_changed(run_script, path, languages):
    path.parent.mkdir()
    file = path.with_name("settings.ini")
    file.write_text(programs_content("krita.exe") + languages)
    before = file.read_bytes()

    lines = run_in_use(run_script, "self.exit_requested.emit()", windows="ja-JP")

    assert "main returned" in lines.splitlines()
    assert file.read_bytes() == before


def test_names_are_not_made_those_of_windows_once_the_settings_can_be_read(
    run_script, path
):
    # The user chose English, and has a record, but no names of their own.
    write_settings(path, language="en")
    action = "self.panel.finish_button.click(); " + SHOW_LANGUAGE
    action += "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert names("en") in lines
    assert len(disk(path)[0]) == 1
    saved = saved_settings(path)
    assert saved["shown_language"] == "en" and "options" not in saved
    # Until the settings can be read, it is in the language of Windows.
    action = SHOW_LANGUAGE + RELEASE + "entry.settings.transparency = 20; "
    action += SHOW_LANGUAGE + "self.exit_requested.emit()"

    lines = run_in_use(run_script, action).splitlines()

    assert lines_of(lines, "texts") == [shown("zh_CN"), shown("en")]
    assert lines_of(lines, "names") == [names("zh_CN"), names("en")]
    saved = saved_settings(path)
    assert "options" not in saved
    assert (saved["language"], saved["shown_language"]) == ("en", "en")
    assert saved["transparency"] == "20" and saved["automatic_timing"] == "true"


def test_first_start_of_a_day_with_settings_in_use_leaves_them_as_they_were(
    run_script, path
):
    path.parent.mkdir()
    file = path.with_name("settings.ini")
    file.write_text(programs_content("krita.exe"))
    action = RELEASE + "QTimer.singleShot(300, self.exit_requested.emit)"

    output = run_in_use(run_script, action)

    # The settings could not be copied, which the user is told.
    assert output.count("told ") == 1
    assert "main returned" in output.splitlines()
    # But not saved, which would turn automatic timing off.
    assert programs_after_restart(file) == (True, ("krita.exe",))
    assert "backup_warned" not in saved_settings(path)


def test_language_chosen_on_the_page_changes_everything_at_once(run_script, path):
    action = FIND_MAIN_WINDOW + (
        "main.open(); main.pages.setCurrentWidget(main.general); "
        "QApplication.processEvents(); old = main.general.language; "
        "print('button', ascii(old.text())); old.menu().actions()[2].trigger(); "
        "QApplication.processEvents(); "
        + SHOW_LANGUAGE
        + "print('button', ascii(main.general.language.text()), "
        "main.general.language is old, entry.settings.language, "
        "main.pages.currentWidget() is main.general); "
        "main.general.language.menu().actions()[0].trigger(); "
        "QApplication.processEvents(); "
        + SHOW_LANGUAGE
        + "print('button', ascii(main.general.language.text()), "
        "repr(entry.settings.language)); "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    system = ascii(STRINGS["general.language_system"])
    assert lines_of(lines, "button") == [
        f"button {system}",
        "button 'English' False en True",
        f"button {system} ''",
    ]
    assert lines_of(lines, "texts") == [shown("en"), shown("zh_CN")]
    assert "main returned" in lines
    assert not saved_settings(path)["language"]


SHOW_FONTS = FIND_MAIN_WINDOW + (
    "print('fonts', [part.font().families()[0] for part in ("
    "self.panel.finish_button, self.bar.today, entry.popup.button, "
    "main._buttons['general'], main.general.change_folder)]); "
)


def fonts_of(language):
    """The line of the first fonts of texts in a language."""
    return f"fonts {['Yu Gothic UI' if language == 'ja' else 'Segoe UI'] * 5}"


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_text_is_drawn_with_the_font_for_the_language_from_the_start(
    run_script, path, language
):
    write_settings(path, language=language, style="windows")
    action = SHOW_FONTS + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "fonts") == [fonts_of(language)]
    assert "main returned" in lines


def test_fonts_change_at_once_everywhere_with_the_language(run_script, path):
    write_settings(path, style="windows")
    # The fonts change before the texts, which are fitted to their room:
    # the names of the pages are still those of the language before.
    action = FIND_MAIN_WINDOW + (
        "change = entry.use_fonts; "
        "entry.use_fonts = lambda language: (print('before', language, "
        "ascii(main._buttons['general'].text())), change(language))[1]; "
    )
    for language in ("ja", "en", "ja", "zh_CN"):
        action += f"entry.settings.language = {language!r}; " + SHOW_FONTS
    # Also what is made after the change, like a page that is opened later.
    action += "entry.settings.language = 'ja'; main.open(); " + SHOW_FONTS
    action += "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action), windows=WINDOWS).splitlines()
    expected = [fonts_of(language) for language in ("ja", "en", "ja", "zh_CN", "ja")]
    assert lines_of(lines, "fonts") == expected
    languages = ["zh_CN", "ja", "en", "ja", "zh_CN", "ja"]
    assert lines_of(lines, "before") == [
        f"before {new} {ascii(strings.load(old)['page.general'])}"
        for old, new in zip(languages, languages[1:])
    ]
    assert "main returned" in lines


# The names of the handwriting where the tests run: the English one, which
# also draws the letters and digits of the other languages, and then that
# of the language.
OWN_FONTS = {
    "zh_CN": ["Schoolbell", "Xiguan Ti 7838 Merged"],
    "en": ["Schoolbell", "Xiguan Ti 7838 Merged"],
    "ja": ["Schoolbell", "Zen Kurenaido"],
}
# The first two fonts of the texts.
SHOW_TWO_FONTS = SHOW_FONTS.replace("families()[0]", "families()[:2]")


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_text_of_the_own_look_is_handwriting_from_the_start(run_script, path, language):
    write_settings(path, language=language, style="godraw")
    action = SHOW_TWO_FONTS + "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "fonts") == [f"fonts {[OWN_FONTS[language]] * 5}"]
    assert "main returned" in lines


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_own_look_without_its_handwriting_has_the_fonts_of_windows_from_the_start(
    run_script, path, language
):
    write_settings(path, language=language, style="godraw", handwriting="false")
    # Already when the windows are created, and not only changed afterwards.
    setup = (
        "from godraw import theme\n"
        "create = Window.__init__\n"
        "def created(self):\n"
        "    print('created with', theme.handwriting())\n"
        "    create(self)\n"
        "Window.__init__ = created\n"
    )
    action = SHOW_FONTS + "print('look', entry.style()); self.exit_requested.emit()"
    lines = run_script(start_with(SCRIPT.format(action=action), setup)).splitlines()
    assert "created with False" in lines
    assert lines_of(lines, "fonts") == [fonts_of(language)]
    assert "look godraw" in lines
    assert "main returned" in lines


def test_fonts_change_at_once_everywhere_with_the_handwriting(run_script, path):
    write_settings(path, language="ja", style="godraw")
    # The fonts change before the texts are written again, which are fitted
    # to their room.
    action = SHOW_TWO_FONTS + (
        "restyle = self.restyle; "
        "self.restyle = lambda: (print('restyled with', "
        "self.bar.today.font().families()[:2]), restyle())[1]; "
        "entry.settings.handwriting = False; "
    )
    action += SHOW_TWO_FONTS + "main.open(); " + SHOW_TWO_FONTS
    # Not again for a setting that has nothing to do with it.
    action += "entry.settings.transparency = 40; "
    action += "entry.settings.handwriting = True; " + SHOW_TWO_FONTS
    action += "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    japanese = ["Yu Gothic UI", "Segoe UI"]
    first = [OWN_FONTS["ja"], japanese, japanese, OWN_FONTS["ja"]]
    assert lines_of(lines, "fonts") == [f"fonts {[names] * 5}" for names in first]
    assert lines_of(lines, "restyled") == [
        f"restyled with {japanese}",
        f"restyled with {OWN_FONTS['ja']}",
    ]
    assert "main returned" in lines


def test_handwriting_turned_off_on_the_page_changes_the_fonts_everywhere(
    run_script, path
):
    write_settings(path, style="godraw")
    action = (
        FIND_MAIN_WINDOW
        + "main.open(); QApplication.processEvents(); "
        "main._buttons['general'].click(); QApplication.processEvents(); "
        "print('switch', main.general.handwriting_card.isVisible(), "
        "main.general.handwriting.isChecked()); "
        "main.general.handwriting.indicator.click(); "
        + SHOW_TWO_FONTS
        + "print('switch', main.general.handwriting_card.isVisible(), "
        "main.general.handwriting.isChecked(), entry.settings.handwriting); "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "switch") == ["switch True True", "switch True False False"]
    assert lines_of(lines, "fonts") == [f"fonts {[['Segoe UI', 'Microsoft YaHei']] * 5}"]
    assert "main returned" in lines
    assert saved_settings(path)["handwriting"] == "false"


SHOW_SIZES = FIND_MAIN_WINDOW + (
    "print('sizes', ([part.font().pixelSize() for part in ("
    "self.panel.finish_button, self.bar.today, entry.popup.button, "
    "main._buttons['general'], main.general.change_folder, "
    "self.panel.status)], self.bar._pixels[1:])); "
)
# How much larger the handwriting of each language is written.
OWN_SCALE = {"zh_CN": 1.4, "en": 1.12, "ja": 1.1}


def sizes_of(run_script, path, action=SHOW_SIZES, **settings):
    """The lists of the sizes of some texts, of each time that they are shown."""
    # The file can be that of an earlier start.
    write_settings(path, **{"style": "godraw", "handwriting": "true", **settings})
    lines = run_script(SCRIPT.format(action=action + "self.exit_requested.emit()"))
    assert "main returned" in lines.splitlines()
    return [eval(line[6:]) for line in lines_of(lines.splitlines(), "sizes")]


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_handwriting_is_written_larger_from_the_start(run_script, path, language):
    (usual,) = sizes_of(run_script, path, language=language, handwriting="false")
    (written,) = sizes_of(run_script, path, language=language)
    factor = OWN_SCALE[language]
    larger = [round(size * factor) for size in usual[0]], [
        round(size * factor) for size in usual[1]
    ]
    assert written == tuple(larger)
    assert min(usual[0]) >= 11 and written != usual


def test_size_of_the_handwriting_changes_at_once_with_the_language(run_script, path):
    (english,) = sizes_of(run_script, path, language="en")
    (chinese,) = sizes_of(run_script, path, language="zh_CN")
    change = SHOW_SIZES + "entry.settings.language = 'en'; main.open(); " + SHOW_SIZES
    assert sizes_of(run_script, path, change, language="zh_CN") == [chinese, english]
    assert chinese != english


def test_fonts_change_at_once_everywhere_with_the_look(run_script, path):
    write_settings(path, language="ja", style="windows")
    # The fonts change before the texts are written again, which are fitted
    # to their room.
    action = SHOW_TWO_FONTS + (
        "restyle = self.restyle; "
        "self.restyle = lambda: (print('restyled with', "
        "self.bar.today.font().families()[:2]), restyle())[1]; "
        "entry.settings.style = 'godraw'; "
    )
    action += SHOW_TWO_FONTS + "entry.settings.language = 'en'; " + SHOW_TWO_FONTS
    # Also what is made after the change, like a page that is opened later.
    action += "main.open(); " + SHOW_TWO_FONTS
    action += "entry.settings.style = 'windows'; " + SHOW_TWO_FONTS
    action += "self.exit_requested.emit()"
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    japanese, english = ["Yu Gothic UI", "Segoe UI"], ["Segoe UI", "Microsoft YaHei"]
    first = [japanese, OWN_FONTS["ja"], OWN_FONTS["en"], OWN_FONTS["en"], english]
    assert lines_of(lines, "fonts") == [f"fonts {[names] * 5}" for names in first]
    # Also for the other language, whose handwriting has another size.
    assert lines_of(lines, "restyled") == [
        f"restyled with {OWN_FONTS['ja']}",
        f"restyled with {OWN_FONTS['en']}",
        f"restyled with {english}",
    ]
    assert "main returned" in lines


# The window is asked where to be, and Windows is not asked for anything.
PLACES = (
    "places, fronts, watched = [], [None], []\n"
    "Window.stay_on_top = lambda self, on_top: places.append(on_top)\n"
    "Window.stay_below = lambda self, other: places.append(type(other).__name__)\n"
    "def in_front(programs):\n"
    "    print('asked', tuple(programs) == tuple(entry.settings.programs))\n"
    "    return fronts[-1]\n"
    "entry.in_front = in_front\n"
    "def watch_front(changed):\n"
    "    watched.append(changed)\n"
    "    return lambda: print('stopped', len(watched))\n"
    "entry.watch_front = watch_front\n"
)


def test_floating_window_stays_on_top_unless_that_is_only_wanted_for_drawing(
    run_script,
):
    action = (
        "(changed,) = watched; print('start', set(places)); "
        "changed(); changed(); print('off', set(places)); del places[:]; "
        "fronts.append(False); entry.settings.top_when_drawing = True; "
        "print('on', places); del places[:]; "
        "fronts.append(True); changed(); print('drawing', places); del places[:]; "
        "fronts.append(False); changed(); changed(); print('other', places); "
        "del places[:]; "
        # The list of the programs to draw with is asked for again.
        "fronts.append(True); entry.settings.programs = ('a.exe',); "
        "print('programs', places); del places[:]; fronts.append(False); "
        "entry.settings.top_when_drawing = False; print('off again', places); "
        # What is in front is asked for before the window leaves the place
        # below the main window, where it would be on top for a moment.
        "entry.settings.top_when_drawing = True; fronts.append(True); "
        + FIND_MAIN_WINDOW
        + "main.open(); QApplication.processEvents(); del places[:]; "
        "fronts.append(False); self.activateWindow(); "
        "QApplication.processEvents(); print('left', places); "
    ) + TRAY_EXIT
    lines = run_script(start_with(SCRIPT.format(action=action), PLACES)).splitlines()
    shown = [line for line in lines if line.split(" ")[0] in SHOWN_PLACES]
    assert shown == [
        "start {True}",
        # Nothing is read while it is always on top.
        "off {True}",
        "asked True",
        "on [False]",
        "asked True",
        "drawing [True]",
        "asked True",
        "asked True",
        "other [False, False]",
        "asked True",
        "programs [True]",
        "off again [True]",
        "asked True",
        "asked True",
        "asked True",
        "left [False, 'NoneType']",
        "stopped 1",
        "main returned",
    ]


SHOWN_PLACES = (
    "start", "off", "asked", "on", "drawing", "other", "programs", "left", "stopped",
    "main",
)


SHOW_ACCENT = FIND_MAIN_WINDOW + (
    "print('accent', self.panel._accent.name(), "
    "main.floating.blur.indicator.lightCheckedColor.name(), "
    "entry.controller._window is self and __import__('godraw.theme').theme.accent().name()); "
)
OWN_ACCENT = "accent #557a60 #557a60 #557a60"


def test_own_look_is_used_from_the_start_if_none_was_chosen(run_script, path):
    setup = (
        "from godraw import theme\n"
        "create = Window.__init__\n"
        "def created(self):\n"
        "    print('created in', theme.style(), theme.handwriting())\n"
        "    create(self)\n"
        "Window.__init__ = created\n"
    )
    action = SHOW_ACCENT + "self.exit_requested.emit()"
    lines = run_script(start_with(SCRIPT.format(action=action), setup)).splitlines()
    assert "created in godraw True" in lines
    assert lines_of(lines, "accent") == [OWN_ACCENT]
    assert "main returned" in lines
    # It is not written: only a look that was chosen is.
    assert "style" not in saved_settings(path)


def test_look_that_was_chosen_is_used_from_the_start(run_script, path):
    write_settings(path, style="godraw")
    # Already when the windows are created, and not only changed afterwards.
    setup = (
        "from godraw import theme\n"
        "create = Window.__init__\n"
        "def created(self):\n"
        "    print('created in', theme.style())\n"
        "    create(self)\n"
        "Window.__init__ = created\n"
    )
    action = SHOW_ACCENT + "self.exit_requested.emit()"
    lines = run_script(start_with(SCRIPT.format(action=action), setup)).splitlines()
    assert "created in godraw" in lines
    assert lines_of(lines, "accent") == [OWN_ACCENT]
    assert "main returned" in lines


def test_look_changes_at_once_everywhere(run_script, path):
    write_settings(path, style="windows")
    action = (
        SHOW_ACCENT
        + "entry.settings.style = 'godraw'; "
        + SHOW_ACCENT
        # Not again for a setting that has nothing to do with it.
        + "restyled = []; self.restyle = lambda: restyled.append(1); "
        "entry.settings.transparency = 40; print('again', restyled); "
        "del self.restyle; entry.settings.style = 'windows'; "
        + SHOW_ACCENT
        + "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    first, own, last = lines_of(lines, "accent")
    assert own == OWN_ACCENT and first == last != own
    assert len(set(first.split()[1:])) == 1
    assert "again []" in lines
    assert "main returned" in lines


def test_window_that_reminds_is_told_when_the_look_changes(run_script, path):
    write_settings(path, style="windows")
    action = (
        "told = []; look = __import__('godraw.theme').theme.style; "
        "entry.popup.restyle = lambda: told.append(look()); "
        "entry.settings.style = 'godraw'; print('told', told); "
        # Not again for a setting that has nothing to do with it.
        "entry.settings.transparency = 40; print('told', told); "
        "entry.settings.style = 'windows'; print('told', told); "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "told") == [
        "told ['godraw']",
        "told ['godraw']",
        "told ['godraw', 'windows']",
    ]
    assert "main returned" in lines


def test_controller_is_told_when_the_look_changes(run_script, path):
    write_settings(path, style="windows")
    action = (
        "told = []; look = __import__('godraw.theme').theme.style; "
        "entry.controller.restyle = lambda: told.append(look()); "
        "entry.settings.style = 'godraw'; print('told', told); "
        # Not again for a setting that has nothing to do with it.
        "entry.settings.transparency = 40; print('told', told); "
        "entry.settings.style = 'windows'; print('told', told); "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "told") == [
        "told ['godraw']",
        "told ['godraw']",
        "told ['godraw', 'windows']",
    ]
    assert "main returned" in lines


def test_look_chosen_on_the_page_changes_everything_at_once(run_script, path):
    action = (
        FIND_MAIN_WINDOW
        + "main.open(); QApplication.processEvents(); "
        "main.general.look.menu().actions()[1].trigger(); "
        + SHOW_ACCENT
        + "print('button', main.general.look.text(), entry.settings.style); "
        "main.general.look.menu().actions()[0].trigger(); "
        "print('button', main.general.look.text(), entry.settings.style); "
        "self.exit_requested.emit()"
    )
    lines = run_script(SCRIPT.format(action=action)).splitlines()
    assert lines_of(lines, "accent") == [OWN_ACCENT]
    assert lines_of(lines, "button") == ["button GoDraw godraw", "button Windows 11 windows"]
    assert "main returned" in lines
    assert saved_settings(path)["style"] == "windows"


# Looking for a newer release (F26). The app asks the GitHub of the tests,
# like it asks the real one. A script gets where that is after the guard,
# which lets nothing reach a proxy otherwise.
REMEMBER_UPDATES = """
class Updates(entry.Updates):
    def __init__(self, *args):
        super().__init__(*args)
        entry.updates = self

entry.Updates = Updates
os.environ.update(GITHUB)
"""
# A minute has passed since the start. Then until it has the answer.
LOOK_FOR_RELEASE = (
    "found = getattr(entry, 'updates', None); "
    "print('looks', found and (found._timer.isActive(), found._timer.interval())); "
    "found and found._timer.timeout.emit(); end = time.monotonic() + 10\n"
    "        while found and found.checking and time.monotonic() < end:\n"
    "            QApplication.processEvents()\n"
    "            time.sleep(0.01)\n"
    "        print('found', found and (found.checking, found.version)); "
)
SHOW_UPDATE = FIND_MAIN_WINDOW + (
    "entry.tray.messageClicked.emit(); QApplication.processEvents(); "
    "page = main.general; cards = [c.titleLabel.text() for c in page.findChildren("
    "__import__('godraw.controls').controls.SettingBlock)]; "
    "print('page', main.isVisible(), main.pages.currentWidget() is page, "
    "ascii(cards[-3:])); "
    "print('card', ascii(page.update_card.contentLabel.text()) "
    "if hasattr(page, 'update_card') else None); "
)


def looking(github, action, installed=True):
    start = (INSTALLED.replace("FAILS", "False") if installed else "") + REMEMBER_UPDATES
    start = start.replace("GITHUB", repr(github.environment))
    return APP + start + SCRIPT.format(action=action).removeprefix(APP)


def test_installed_godraw_looks_for_a_newer_release_and_tells_it(
    run_script, path, github
):
    github.answers[LATEST] = Answer(body=release("99.0.1"))
    action = LOOK_FOR_RELEASE + SHOW_UPDATE + "self.exit_requested.emit()"
    lines = run_script(looking(github, action)).splitlines()
    # A minute after the start.
    assert "looks (True, 60000)" in lines
    assert "found (False, '99.0.1')" in lines
    text = "有新版本 99.0.1，详情见“通用”页"
    assert text == STRINGS["tray.update"].format(version="99.0.1")
    told = f"told {ascii(STRINGS['app.name'])} {ascii(text)} MessageIcon.Information"
    assert lines_of(lines, "told") == [told]
    # A click on that opens the page that has it.
    cards = ["更新", "自动检查更新", "卸载 GoDraw"]
    assert f"page True True {ascii(cards)}" in lines
    assert f"card {ascii('有新版本 99.0.1')}" in lines
    assert "main returned" in lines
    # It asked like it asks GitHub, once.
    (request,) = github.requests
    assert request.url == LATEST
    assert request.headers["User-Agent"] == f"GoDraw/{godraw.__version__}"
    assert saved_settings(path)["update_notified"] == "99.0.1"
    # The next start does not tell it again.
    lines = run_script(looking(github, action)).splitlines()
    assert "found (False, '99.0.1')" in lines and lines_of(lines, "told") == []
    assert len(github.requests) == 2


def test_godraw_that_was_not_installed_looks_for_nothing(run_script, path, github):
    github.answers[LATEST] = Answer(body=release("99.0.1"))
    action = LOOK_FOR_RELEASE + SHOW_UPDATE + "self.exit_requested.emit()"
    lines = run_script(looking(github, action, installed=False)).splitlines()
    # It cannot be updated here, so its page has nothing about that either.
    assert "looks None" in lines and "found None" in lines
    cards = ["开机启动", "一天的开始时间", "自动备份"]
    assert f"page True True {ascii(cards)}" in lines and "card None" in lines
    assert lines_of(lines, "told") == [] and "main returned" in lines
    assert github.requests == []
    assert "update_notified" not in saved_settings(path)


def test_installed_godraw_does_not_look_while_that_is_turned_off(
    run_script, path, github
):
    github.answers[LATEST] = Answer(body=release("99.0.1"))
    write_settings(path, update_check="false")
    action = LOOK_FOR_RELEASE + "self.exit_requested.emit()"
    lines = run_script(looking(github, action)).splitlines()
    assert "looks (True, 60000)" in lines and "found (False, None)" in lines
    assert lines_of(lines, "told") == [] and "main returned" in lines
    assert github.requests == []


@pytest.mark.parametrize("answer", [Answer(404), Answer(body=release("0.0.1"))])
def test_nothing_is_told_if_there_is_nothing_newer_or_no_answer(
    run_script, path, github, answer
):
    # Such as while the repository is private.
    github.answers[LATEST] = answer
    action = LOOK_FOR_RELEASE + SHOW_UPDATE + "self.exit_requested.emit()"
    lines = run_script(looking(github, action)).splitlines()
    assert "found (False, None)" in lines
    assert lines_of(lines, "told") == [] and "ERROR" not in "".join(lines)
    version = STRINGS["general.update_version"].format(version=godraw.__version__)
    assert f"card {ascii(version)}" in lines
    assert len(github.requests) == 1 and "main returned" in lines
    assert "update_notified" not in saved_settings(path)


def test_godraw_exits_while_github_does_not_answer(run_script, path, github):
    github.answers[LATEST] = Raw(hangs=True)
    action = (
        "found = entry.updates; found._timer.timeout.emit(); "
        "print('asks', found.checking); self.exit_requested.emit()"
    )
    lines = run_script(looking(github, action)).splitlines()
    assert "asks True" in lines and "main returned" in lines
    assert_saved(path)


# Updating itself (F26). The installer of the newer version is there, like
# after the download that the user asked for.
INSTALLER = Path("C:/installers/GoDraw-Setup-99.0.1.exe")
DOWNLOADED = f"entry.updates.downloaded.emit('99.0.1', Path({str(INSTALLER)!r})); "


def updating(action, fails=False):
    start = INSTALLED.replace("FAILS", str(fails)) + REMEMBER_UPDATES
    start = start.replace("GITHUB", "{}")
    return APP + start + SCRIPT.format(action=action).removeprefix(APP)


def test_it_updates_itself_after_the_time_was_saved(run_script, path):
    # It exits by itself then.
    lines = run_script(updating(DOWNLOADED)).splitlines()
    assert lines[-2:] == [f"installer {INSTALLER} True", "main returned"]
    assert_saved(path)


def test_it_does_not_update_itself_if_the_time_was_not_saved(run_script, path):
    fail = (
        "def fail(*args): raise OSError('disk problem')\n"
        "        RecordStore.save_unfinished = fail\n        "
    )
    output = run_script(updating(fail + DOWNLOADED))
    assert "ERROR" in output and "disk problem" in output
    assert "installer" not in output and "main returned" in output


def test_user_is_told_if_the_installer_does_not_start(run_script, path):
    output = run_script(updating(DOWNLOADED, fails=True))
    assert f"installer {INSTALLER} True" in output
    assert f"ERROR {STRINGS['error.cannot_update']}" in output
    assert STRINGS["error.cannot_update"] == "无法打开安装程序，请打开 GoDraw 后重试"
    assert_saved(path)


def test_it_does_not_update_itself_while_windows_shuts_down(run_script, path):
    # Which begins after the installer was there.
    action = (
        "QApplication.instance().aboutToQuit.connect("
        "lambda: print('shuts down', send(self, 0x11, 0, 0))); "
    ) + DOWNLOADED
    output = run_script(updating(action), "windows", hidden=True)
    assert output.splitlines()[-2:] == ["shuts down 1", "main returned"]
    assert "installer" not in output
    assert_saved(path)


def test_it_is_uninstalled_instead_if_the_user_wanted_that_first(run_script, path):
    action = UNINSTALL.format(discards=False, text=STRINGS["general.uninstall_button"])
    lines = run_script(updating(action + DOWNLOADED)).splitlines()
    started = f"uninstaller {Path('C:/app/unins000.exe')} False True"
    assert lines[-3:] == ["asked", started, "main returned"]
    assert not lines_of(lines, "installer")


def test_installed_godraw_removes_the_installers_of_before(
    run_script, path, github, tmp_path
):
    github.answers[LATEST] = Answer(404)
    # Where a GoDraw puts them: among the temporary files, which are those
    # of the tests here.
    folder = tmp_path / "Temp" / "GoDraw-update"
    folder.mkdir(parents=True)
    (folder / "GoDraw-Setup-0.0.1.exe").write_bytes(b"old")
    action = (
        "print('still', len(list(Path(os.environ['TEMP'], 'GoDraw-update').iterdir()))); "
        + LOOK_FOR_RELEASE
        + "self.exit_requested.emit()"
    )
    lines = run_script(looking(github, action)).splitlines()
    # Not before it first looks.
    assert "still 1" in lines and "main returned" in lines
    assert not folder.exists() and (tmp_path / "Temp").is_dir()


# The update as the user begins it, on the page. Like the uninstaller, the
# installer of these tests only says what was saved until it was run.
UPDATE_NOW = FIND_MAIN_WINDOW + (
    "main.open_page('general'); page = main.general; "
    "page.install_update.click(); QApplication.processEvents(); "
    "box = QApplication.activeModalWidget(); "
    "from PySide6.QtWidgets import QPushButton; "
    "confirm, = [b for b in box.findChildren(QPushButton) if b.text() == {text!r}]; "
    "print('asked'); confirm.click(); "
    "print('card', ascii(page.update_card.contentLabel.text())); "
    "end = time.monotonic() + 10\n"
    "        while entry.updates.downloading and time.monotonic() < end:\n"
    "            QApplication.processEvents()\n"
    "            time.sleep(0.01)\n"
    "        print('failed', page.update_download_failed.isVisible()); "
)
RELEASED = b"the installer of the newer version" * 50_000


def release_it(github, installer=RELEASED):
    """Let the GitHub of the tests have version 99.0.1, with this as its
    installer, and return where a GoDraw downloads that from."""
    url = installer_url("99.0.1")
    line = f"{hashlib.sha256(RELEASED).hexdigest()}  GoDraw-Setup-99.0.1.exe\n"
    github.answers[LATEST] = Answer(body=release("99.0.1"))
    github.answers[url] = Answer(body=installer)
    github.answers[url + ".sha256"] = Answer(body=line.encode())
    return url


def test_installed_godraw_updates_itself_when_the_user_asks(
    run_script, path, github, tmp_path
):
    url = release_it(github)
    action = LOOK_FOR_RELEASE + UPDATE_NOW.format(text=STRINGS["general.update_button"])
    lines = run_script(looking(github, action)).splitlines()
    assert "asked" in lines and f"card {ascii('下载中')}" in lines
    # It exits by itself, and runs what it downloaded and checked.
    installer = tmp_path / "Temp" / "GoDraw-update" / "GoDraw-Setup-99.0.1.exe"
    assert lines[-3:] == ["failed False", f"installer {installer} True", "main returned"]
    assert installer.read_bytes() == RELEASED
    assert [request.url for request in github.requests] == [LATEST, url + ".sha256", url]
    assert_saved(path)


def test_installed_godraw_goes_on_if_the_download_is_not_what_was_released(
    run_script, path, github, tmp_path
):
    release_it(github, RELEASED + b"!")
    action = LOOK_FOR_RELEASE + UPDATE_NOW.format(text=STRINGS["general.update_button"])
    action += "print('still', self.isVisible()); " + TRAY_EXIT
    lines = run_script(looking(github, action)).splitlines()
    assert lines[-3:] == ["failed True", "still True", "main returned"]
    assert not lines_of(lines, "installer")
    assert list((tmp_path / "Temp" / "GoDraw-update").iterdir()) == []
