import ctypes
import os
import socket
import subprocess
import sys
import urllib.request
import winreg

import guard
import pytest
from PySide6.QtGui import QDesktopServices

from godraw import activity, general_page, stacking, updates
from godraw.file_dialog import FileDialog
from godraw.settings import Settings
from godraw.updates import Updates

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


@pytest.mark.parametrize(
    "family, address",
    [
        # Addresses and a name that nothing has, in case the guard fails.
        (socket.AF_INET, ("192.0.2.1", 443)),
        (socket.AF_INET, ("github.invalid", 443)),
        (socket.AF_INET6, ("2001:db8::1", 443, 0, 0)),
    ],
)
@pytest.mark.parametrize("name", ["connect", "connect_ex"])
def test_tests_cannot_reach_another_computer(family, address, name):
    with socket.socket(family) as sock:
        # At once, and not only when nothing answers.
        sock.settimeout(2)
        with pytest.raises(guard.ReadError, match="would use the network"):
            getattr(sock, name)(address)
    assert guard.blocked == [name]
    guard.blocked.clear()


@pytest.mark.parametrize("host", ["github.invalid", "192.0.2.1", "2001:db8::1"])
def test_tests_cannot_ask_where_another_computer_is(host):
    with pytest.raises(guard.ReadError, match="would use the network"):
        socket.getaddrinfo(host, 443)
    assert guard.blocked == ["getaddrinfo"]
    guard.blocked.clear()
    # What opens a connection asks first.
    with pytest.raises(guard.ReadError, match="would use the network"):
        socket.create_connection((host, 443), timeout=2)
    assert guard.blocked == ["getaddrinfo"]
    guard.blocked.clear()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_tests_can_still_reach_this_computer(host):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.create_server((host, 0), family=family) as server:
        port = server.getsockname()[1]
        assert socket.getaddrinfo(host, port)
        # Not by the name, which is first looked for at another address.
        with socket.create_connection(server.getsockname()[:2], timeout=30) as sock:
            assert sock.getpeername()[1] == port
        with socket.socket(family) as sock:
            assert sock.connect_ex(server.getsockname()) == 0
    # Where a server listens to every address of this computer.
    assert socket.getaddrinfo(None, 0)


def test_tests_use_no_proxy_that_windows_has():
    # It can be on this computer, where a connection is not blocked.
    proxies = urllib.request.getproxies()
    assert proxies == dict.fromkeys(("http", "https", "all"), guard.NOWHERE)
    assert not urllib.request.proxy_bypass("api.github.com")
    with pytest.raises(OSError):
        urllib.request.urlopen("https://api.github.com/", timeout=10)


def test_nothing_is_where_the_proxy_of_the_tests_would_be():
    assert guard.NOWHERE == "http://127.0.0.1:1"
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", 1), timeout=10)


@pytest.mark.parametrize("start", ["", guard.GUARD])
def test_other_processes_use_no_proxy_of_windows_either(start):
    script = (
        "import urllib.request as r\n"
        "print(sorted(r.getproxies().items()), bool(r.proxy_bypass('github.com')))"
    )
    environment = dict(os.environ)
    if start:
        # Whatever the guard finds when it starts.
        environment |= {"HTTPS_PROXY": "http://127.0.0.1:2", "NO_PROXY": "*"}
    result = subprocess.run(
        [sys.executable, "-c", start + script],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        env=environment,
    )
    nowhere = [(kind, guard.NOWHERE) for kind in ("all", "http", "https")]
    assert result.stdout == f"{nowhere} False\n", result.stderr


def test_other_processes_cannot_use_the_network_either():
    script = guard.GUARD + "import socket\nsocket.create_connection(('192.0.2.1', 443), 2)"
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 1
    assert "would use the network" in result.stderr


def test_tests_cannot_download_among_the_temporary_files_of_the_user(app, tmp_path):
    assert isinstance(updates.default_folder, guard.Blocked)
    calls = []
    checker = Updates(
        Settings(tmp_path / "settings.ini"), load=lambda *given: calls.append(given)
    )
    checker.version = "99.0.0"
    with pytest.raises(guard.ReadError, match="would download among the temporary"):
        checker.download()
    assert guard.blocked == ["default_folder"]
    guard.blocked.clear()
    # And nothing has begun.
    assert not checker.downloading and calls == []


def test_tests_cannot_open_the_browser_of_the_user():
    # Not called before this is known: it would open.
    assert isinstance(QDesktopServices.openUrl, guard.Blocked)
    with pytest.raises(guard.ReadError, match="would open a page in the browser"):
        general_page.open_page("https://github.invalid/")
    assert guard.blocked == ["openUrl"]
    guard.blocked.clear()
