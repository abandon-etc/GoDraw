"""Finds out whether the user is drawing (F1).

Only the file name of the program in front is read, never the title of its
window. It is compared with the list, and then forgotten.
"""

import ctypes
import os
from collections.abc import Collection
from ctypes import wintypes
from pathlib import Path

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# The longest path that Windows supports.
_MAX_PATH = 32768


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


_user32 = ctypes.WinDLL("user32")
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]
_user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInputInfo)]
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    wintypes.LPDWORD,
]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def is_drawing(programs: Collection[str], idle_seconds: int) -> bool:
    """Return whether there was input lately, and one of these is in front.

    Drawing also includes this many seconds without any input. The programs are
    file names, in upper or lower case. Without any, nothing is read. GoDraw
    itself never counts, and nothing does if Windows cannot tell.
    """
    return (
        bool(programs)
        and _had_input(idle_seconds)
        and _front_program() in {name.lower() for name in programs}
    )


def _had_input(idle_seconds: int) -> bool:
    info = _LastInputInfo(ctypes.sizeof(_LastInputInfo))
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return False
    # Both times start again from 0 after 49.7 days, and the last input can
    # seem to be a little newer than now.
    age = ctypes.c_int32(_kernel32.GetTickCount() - info.time).value
    return abs(age) <= idle_seconds * 1000


def in_front(programs: Collection[str]) -> bool:
    """Return whether one of these programs, or GoDraw itself, is in front.

    Input does not matter for this. Without programs, no name is read.
    """
    process_id = _front_process()
    if process_id == os.getpid():
        return True
    names = {name.lower() for name in programs}
    return bool(names) and _program(process_id) in names


def _front_process() -> int:
    """Return the ID of the process of the window in front."""
    process_id = wintypes.DWORD()
    window = _user32.GetForegroundWindow()
    # Without a window, it stays 0, which cannot be opened.
    _user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
    return process_id.value


def _front_program() -> str | None:
    """Return the file name in lower case.

    Or None if it is unknown, or for GoDraw itself.
    """
    process_id = _front_process()
    return None if process_id == os.getpid() else _program(process_id)


def _program(process_id: int) -> str | None:
    """Return the file name in lower case, or None if it is unknown."""
    # Programs that ended, or that have more rights, can fail here.
    process = _kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION, False, process_id
    )
    if not process:
        return None
    path = ctypes.create_unicode_buffer(_MAX_PATH)
    size = wintypes.DWORD(_MAX_PATH)
    found = _kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
    _kernel32.CloseHandle(process)
    return Path(path.value).name.lower() if found else None
