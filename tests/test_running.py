"""GoDraw says that it is running, for its installer (F25)."""

import ctypes
import uuid
from ctypes import wintypes

from godraw import running

SYNCHRONIZE = 0x00100000
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def held(name):
    """Return whether a process holds a mutex of this name."""
    found = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if found:
        kernel32.CloseHandle(found)
    return bool(found)


def test_name_is_the_one_the_installer_looks_for():
    assert running.MUTEX == "GoDraw-running"


def test_others_find_it_while_it_is_held():
    # Not the real name, which a GoDraw of the user may hold.
    name = f"GoDraw-test-{uuid.uuid4()}"
    assert not held(name)
    handle = running.mark_running(name)
    try:
        assert handle and held(name)
    finally:
        kernel32.CloseHandle(handle)
    assert not held(name)


def test_name_is_the_one_of_then(monkeypatch):
    # Which the tests change, so that they do not find the mutex of another
    # GoDraw that runs.
    name = f"GoDraw-test-{uuid.uuid4()}"
    monkeypatch.setattr(running, "MUTEX", name)
    handle = running.mark_running()
    try:
        assert handle and held(name)
    finally:
        kernel32.CloseHandle(handle)


def test_nothing_goes_wrong_if_windows_refuses():
    class Refusing:
        def CreateMutexW(self, *args):
            return 0

    assert running.mark_running(kernel32=Refusing()) is None
