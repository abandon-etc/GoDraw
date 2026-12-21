import ctypes
import subprocess
import sys
import winreg

import guard
import pytest

from godraw import activity, stacking
from godraw.file_dialog import FileDialog

# Nothing may be called before this, in case the guard does not work.
CHECK = """
import ctypes, guard, winreg
from godraw import activity, file_dialog, stacking
for name in guard.NAMES:
    for library in (
        ctypes.windll.user32,
        ctypes.WinDLL("user32"),
        activity._user32,
        stacking._user32,
    ):
        assert isinstance(getattr(library, name), guard.Blocked)
        assert isinstance(library[name], guard.Blocked)
for name in guard.WINDOWS:
    for library in (
        ctypes.windll.ole32, ctypes.OleDLL("ole32"), file_dialog._ole32
    ):
        assert isinstance(getattr(library, name), guard.Blocked)
        assert isinstance(library[name], guard.Blocked)
for name in guard.REGISTRY:
    assert isinstance(getattr(winreg, name), guard.Blocked)
"""


@pytest.fixture
def check():
    exec(CHECK, {})


@pytest.mark.parametrize("name", guard.NAMES)
def test_tests_cannot_read_what_the_user_is_doing(check, name):
    with pytest.raises(guard.ReadError, match="what the user is doing"):
        getattr(ctypes.windll.user32, name)()
    # Otherwise, this test would fail, even if the error was ignored.
    assert guard.blocked == [name]
    guard.blocked.clear()


@pytest.mark.parametrize(
    "function, arguments",
    [("_had_input", [2]), ("_front_program", []), ("in_front", [["a.exe"]])],
)
def test_detection_is_blocked_unless_it_is_replaced(check, function, arguments):
    with pytest.raises(guard.ReadError, match="what the user is doing"):
        getattr(activity, function)(*arguments)
    assert len(guard.blocked) == 1
    guard.blocked.clear()


@pytest.mark.parametrize(
    "function, arguments", [("front", []), ("watch_front", [lambda: None])]
)
def test_window_in_front_is_not_asked_for_unless_that_is_replaced(
    check, function, arguments
):
    with pytest.raises(guard.ReadError, match="what the user is doing"):
        getattr(stacking, function)(*arguments)
    assert len(guard.blocked) == 1
    guard.blocked.clear()


@pytest.mark.parametrize("name", guard.WINDOWS)
def test_tests_cannot_open_windows_of_windows(check, name):
    with pytest.raises(guard.ReadError, match="would open a window of Windows"):
        getattr(ctypes.windll.ole32, name)()
    assert guard.blocked == [name]
    guard.blocked.clear()


def test_window_for_choosing_a_file_is_blocked_unless_it_is_replaced(check):
    dialog = FileDialog()
    with pytest.raises(guard.ReadError, match="would open a window of Windows"):
        dialog.choose(0, "Title", "Add", [("Programs", "*.exe")])
    assert guard.blocked == ["CoCreateInstance"]
    guard.blocked.clear()
    # Nothing is left open, so that it can be tried again.
    assert dialog._dialog is None


def test_error_is_not_handled_like_others():
    assert not issubclass(guard.ReadError, Exception)


def test_other_processes_cannot_read_it_either():
    script = guard.GUARD + CHECK + "print('checked')\nactivity.is_drawing(['a.exe'], 2)"
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert (result.returncode, result.stdout) == (1, "checked\n")
    assert "would read what the user is doing" in result.stderr


def test_other_functions_still_work():
    assert ctypes.windll.kernel32.GetCurrentProcessId() > 0
    assert ctypes.windll.user32.GetSystemMetrics(0) > 0


@pytest.mark.parametrize("name", guard.REGISTRY)
def test_tests_cannot_change_the_registry(check, name):
    with pytest.raises(guard.ReadError, match="would change the registry"):
        getattr(winreg, name)(winreg.HKEY_CURRENT_USER, r"Software\GoDraw test")
    assert guard.blocked == [name]
    guard.blocked.clear()


def test_everything_of_winreg_that_changes_something_is_blocked():
    functions = {
        name
        for name in dir(winreg)
        if name[0].isupper() and not name.isupper() and callable(getattr(winreg, name))
    }
    # These only read, or end the use of a key.
    reading = {
        "CloseKey",
        "ConnectRegistry",
        "EnumKey",
        "EnumValue",
        "ExpandEnvironmentStrings",
        "FlushKey",
        "HKEYType",
        "OpenKey",
        "OpenKeyEx",
        "QueryInfoKey",
        "QueryReflectionKey",
        "QueryValue",
        "QueryValueEx",
    }
    assert functions == reading | set(guard.REGISTRY)
    assert not reading & set(guard.REGISTRY)
