import ctypes
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

import pytest

from godraw import activity

# Otherwise, errors in the functions that replace Windows would be ignored.
pytestmark = pytest.mark.filterwarnings(
    "error::pytest.PytestUnraisableExceptionWarning"
)
# The program of the tests.
NAME = Path(sys.executable).name
MINUTE = 60_000
LIMIT = 2 * MINUTE
WRAP = 2**32
DAY = 24 * 60 * 60 * 1000


def is_drawing(programs, idle_seconds=120):
    return activity.is_drawing(programs, idle_seconds)


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    """Replace everything that could read what the user is doing.

    Anything else of user32, like the title of a window, cannot be used.
    """
    fake = SimpleNamespace(
        window=None, process=None, now=0, last_input=0, godraw=None
    )
    real = activity._user32, activity._kernel32
    user32 = SimpleNamespace()

    def last_input(info):
        # Like the real one.
        if fake.last_input is None or info.contents.size != 8:
            return False
        info.contents.time = fake.last_input
        return True

    def owner(window, process):
        if fake.process is None:
            # Only for windows of the tests.
            return real[0].GetWindowThreadProcessId(window, process)
        process.contents.value = fake.process
        return 1

    def replace(target, name, function):
        # With the same types, so that mistakes in them are found.
        library = real[target is activity._kernel32]
        types = getattr(library, name)
        prototype = ctypes.WINFUNCTYPE(types.restype, *(types.argtypes or ()))
        monkeypatch.setattr(target, name, prototype(function), raising=False)

    replace(user32, "GetForegroundWindow", lambda: fake.window)
    replace(user32, "GetWindowThreadProcessId", owner)
    replace(user32, "GetLastInputInfo", last_input)
    replace(activity._kernel32, "GetTickCount", lambda: fake.now)
    monkeypatch.setattr(activity, "_user32", user32)
    # The tests are usually another program than GoDraw.
    ids = SimpleNamespace(getpid=lambda: fake.godraw)
    monkeypatch.setattr(activity, "os", ids)
    return fake


@pytest.fixture
def own_window(windows):
    """A window of the tests that is in front. It is never shown."""
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    windows.window = user32.CreateWindowExW(
        0, "STATIC", None, 0, 0, 0, 9, 9, None, None, None, None
    )
    assert windows.window
    yield
    user32.DestroyWindow(wintypes.HWND(windows.window))


@pytest.fixture
def child(windows):
    """Another program that is in front, until it ends."""
    process = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import sys; sys.stdin.read()"],
        stdin=subprocess.PIPE,
    )
    windows.process = process.pid
    yield process
    process.communicate()


def handles():
    count = wintypes.DWORD()
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    process = wintypes.HANDLE(kernel32.GetCurrentProcess())
    assert kernel32.GetProcessHandleCount(process, ctypes.byref(count))
    return count.value


@pytest.mark.parametrize("name", [NAME, NAME.upper(), NAME.title()])
def test_programs_in_the_list_count_when_they_are_in_front(own_window, name):
    assert is_drawing([name])
    assert is_drawing(["other.exe", name])


def test_other_programs_do_not_count(own_window):
    stem = Path(NAME).stem
    others = ["other.exe", stem, NAME[1:], f"{NAME}.exe", sys.executable, ""]
    assert not is_drawing(others)
    assert not is_drawing([])


def test_godraw_itself_does_not_count(windows, own_window):
    assert is_drawing([NAME])
    windows.godraw = os.getpid()
    assert not is_drawing([NAME])


def test_path_can_be_long_and_have_any_characters(monkeypatch, own_window):
    # In another case than in the list.
    name = chr(0x753B) + chr(0x1F3A8) + chr(0xC9) + " 1.2.EXE"
    path = "C:\\" + 120 * (250 * "x" + "\\") + name
    assert len(path) > 30_000

    def query(process, flags, buffer, size):
        space = ctypes.cast(size, wintypes.LPDWORD).contents
        if flags or space.value <= len(path):
            return False
        buffer.value = path
        space.value = len(path)
        return True

    monkeypatch.setattr(activity._kernel32, "QueryFullProcessImageNameW", query)
    assert is_drawing([name.lower()])
    assert not is_drawing([NAME])


def test_nothing_counts_if_no_window_is_in_front(windows):
    assert windows.window is None
    assert not is_drawing([NAME, ""])


def test_nothing_counts_if_the_window_was_just_closed(windows, own_window):
    assert is_drawing([NAME])
    ctypes.WinDLL("user32").DestroyWindow(wintypes.HWND(windows.window))
    assert not is_drawing([NAME, ""])


def test_nothing_counts_if_the_program_just_ended(child):
    assert is_drawing([NAME])
    # Its ID is not used again before child is deleted.
    child.communicate()
    assert not is_drawing([NAME, ""])


def test_nothing_counts_if_the_program_is_protected(windows):
    # Windows itself.
    windows.process = 4
    assert not is_drawing(["System", NAME, ""])


def test_nothing_counts_if_the_program_cannot_be_opened(monkeypatch, own_window):
    calls = []

    def fail(*args):
        calls.append(args)

    monkeypatch.setattr(activity._kernel32, "OpenProcess", fail)
    monkeypatch.setattr(activity._kernel32, "QueryFullProcessImageNameW", fail)
    assert not is_drawing([NAME, ""])
    # The only right that also works for programs with more rights.
    ((rights, *_),) = calls
    assert rights == 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION


def test_nothing_counts_if_the_name_cannot_be_read(monkeypatch, own_window):
    def fail(process, flags, buffer, size):
        buffer.value = NAME
        return False

    monkeypatch.setattr(activity._kernel32, "QueryFullProcessImageNameW", fail)
    assert not is_drawing([NAME, ""])


@pytest.mark.parametrize("ended", [False, True])
def test_no_handles_stay_open(child, ended):
    if ended:
        child.communicate()
    assert is_drawing([NAME]) != ended
    before = handles()
    for _ in range(100):
        is_drawing([NAME])
    # Other threads can also open a few.
    assert handles() - before < 50


@pytest.mark.parametrize(
    "now, last_input, counts",
    [
        (0, 0, True),
        (LIMIT, 0, True),
        (LIMIT + 1, 0, False),
        (DAY, DAY - LIMIT, True),
        (DAY, DAY - LIMIT - 1, False),
        # Both start again from 0.
        (5, WRAP - 10, True),
        (LIMIT - 10, WRAP - 10, True),
        (LIMIT - 9, WRAP - 10, False),
        # The last input can seem to be newer than now.
        (DAY, DAY + 16, True),
        (WRAP - 5, 11, True),
        # It can also be many days old.
        (20 * DAY, 0, False),
        (25 * DAY, 0, False),
        (WRAP - DAY, 0, False),
        (5 * DAY, WRAP - 40 * DAY, False),
    ],
)
def test_only_recent_input_counts(windows, own_window, now, last_input, counts):
    windows.now, windows.last_input = now, last_input
    assert is_drawing([NAME]) == counts


@pytest.mark.parametrize("seconds", [5, 90, 1800])
def test_limit_can_be_chosen(windows, own_window, seconds):
    for last_input in (0, DAY, WRAP - 10):
        windows.last_input = last_input
        for age in (0, seconds * 1000, seconds * 1000 + 1):
            windows.now = (last_input + age) % WRAP
            assert is_drawing([NAME], seconds) == (age <= seconds * 1000)


def test_nothing_counts_if_the_last_input_is_unknown(windows, own_window):
    windows.last_input = None
    assert not is_drawing([NAME])


def test_program_is_not_read_without_recent_input(monkeypatch, windows, own_window):
    windows.now = LIMIT + 1
    monkeypatch.delattr(activity, "_front_program")
    assert not is_drawing([NAME])


def test_nothing_is_called_without_any_programs(monkeypatch):
    monkeypatch.setattr(activity, "_user32", None)
    monkeypatch.setattr(activity, "_kernel32", None)
    for programs in ([], (), set()):
        assert is_drawing(programs) is False
    # Otherwise, something would be called.
    with pytest.raises(AttributeError):
        is_drawing([NAME])


@pytest.mark.parametrize("name", [NAME, NAME.upper()])
def test_program_in_the_list_is_in_front_also_without_input(windows, own_window, name):
    windows.last_input = None
    assert not is_drawing([name])
    assert activity.in_front([name])
    assert activity.in_front(["other.exe", name])
    assert not activity.in_front(["other.exe", Path(NAME).stem, ""])


def test_godraw_itself_is_in_front_whatever_the_list_is(windows, own_window):
    assert not activity.in_front([])
    windows.godraw = os.getpid()
    assert activity.in_front([])
    assert activity.in_front(["other.exe"])
    # But it is still not a program to draw with.
    assert not is_drawing([NAME])


def test_no_program_is_read_to_know_what_is_in_front_without_a_list(
    monkeypatch, windows, own_window
):
    calls = []
    monkeypatch.setattr(activity._kernel32, "OpenProcess", calls.append)
    assert not activity.in_front([])
    windows.godraw = os.getpid()
    assert activity.in_front([NAME])
    assert calls == []


def test_nothing_is_in_front_without_a_window_or_a_program_that_can_be_read(windows):
    assert windows.window is None
    assert not activity.in_front([NAME, ""])
    # Windows itself, which is protected.
    windows.process = 4
    assert not activity.in_front(["System", NAME, ""])
