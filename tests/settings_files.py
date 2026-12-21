"""Settings files that cannot be used, and settings that use them."""

import ctypes
import json
import stat
import subprocess
import sys
from contextlib import contextmanager
from ctypes import wintypes

import pytest
from PySide6.QtTest import QTest

from godraw.settings import Settings


@contextmanager
def in_use(path):
    """Read the file without sharing it, like some other programs."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = wintypes.HANDLE(
        kernel32.CreateFileW(str(path), wintypes.DWORD(1 << 31), 0, None, 3, 0, None)
    )
    assert handle.value != wintypes.HANDLE(-1).value
    try:
        yield
    finally:
        kernel32.CloseHandle(handle)


AFTER_RESTART = """
import sys
from pathlib import Path
from godraw.settings import Settings
settings = Settings(Path(sys.argv[1]))
print(settings.automatic_timing, settings.transparency, settings.blur)
"""


def after_restart(path):
    """Return the settings after another start, which needs another process."""
    command = [sys.executable, "-c", AFTER_RESTART, path]
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert not result.stderr
    automatic, transparency, blur = result.stdout.split()
    return automatic == "True", int(transparency), blur == "True"


PROGRAMS_AFTER_RESTART = """
import json
import sys
from pathlib import Path
from godraw.settings import Settings
settings = Settings(Path(sys.argv[1]))
print(json.dumps([settings.automatic_timing, settings.programs]))
"""


def programs_after_restart(path):
    """Return automatic timing and its programs after another start."""
    command = [sys.executable, "-c", PROGRAMS_AFTER_RESTART, path]
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert not result.stderr
    automatic, programs = json.loads(result.stdout)
    return automatic, tuple(programs)


@contextmanager
def open_to_read(path):
    """Others can also read and write the file, but not replace it."""
    with path.open("rb"):
        yield


@contextmanager
def read_only(path):
    path.chmod(stat.S_IREAD)
    try:
        yield
    finally:
        path.chmod(stat.S_IWRITE)


PROBLEMS = pytest.mark.parametrize("problem", [in_use, open_to_read, read_only])
DAMAGED = pytest.mark.parametrize(
    "damaged",
    [
        b"",
        bytes(200),
        bytes(range(256)) * 4,
        b"[General",
        b"not settings\n",
        # Other settings can still be read.
        b"[General]\n\x00\xffdamaged\x01\ntransparency=50\n",
        b"[General]\nautomatic_tim\ntransparency=50\n",
    ],
)


def says(path, automatic):
    line = f"automatic_timing={str(automatic).lower()}"
    return line in path.read_text().splitlines()


def programs_content(*programs, automatic="true"):
    """Return the content of a file like the one that Qt would write."""
    # It is text with quotes, inside of quotes.
    text = json.dumps(json.dumps(programs))
    return f"[General]\nautomatic_timing={automatic}\nprograms={text}\n"


def saved_programs(path):
    """Return what is in the file, or None if there are no programs in it."""
    for line in path.read_text().splitlines():
        if line.startswith("programs="):
            text = line.removeprefix("programs=")
            # Qt only adds quotes around it if it has a comma or so.
            quoted = text if text[0] == '"' else f'"{text}"'
            return json.loads(json.loads(quoted))
    return None


def open_settings(path, content=None):
    """Return settings that try to save again much sooner than usual."""
    if content is not None:
        path.parent.mkdir()
        path.write_text(content, encoding="latin-1")
    settings = Settings(path)
    assert settings._retry.interval() == 1000
    settings._retry.setInterval(20)
    return settings


def wait_until_saved(settings):
    for _ in range(500):
        if not settings.unsaved:
            return
        QTest.qWait(10)
    raise AssertionError("It is still not saved.")
