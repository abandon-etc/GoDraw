"""Tells the installer and the uninstaller of GoDraw that it is running (F25),
so that they ask the user to quit it, instead of replacing what it uses."""

import ctypes
from ctypes import wintypes

# What the installer looks for (AppMutex in packaging/godraw.iss).
MUTEX = "GoDraw-running"


def _kernel32() -> ctypes.WinDLL:
    # Its own, so that the types do not change what the app calls.
    library = ctypes.WinDLL("kernel32", use_last_error=True)
    library.CreateMutexW.restype = wintypes.HANDLE
    library.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    return library


def mark_running(name: str | None = None, kernel32=None) -> int | None:
    """Hold a mutex of this name, or of MUTEX as it is then, until the
    process ends, and return it.

    None if Windows refused, which only means that the installer cannot
    tell that GoDraw is running.
    """
    kernel32 = kernel32 or _kernel32()
    return kernel32.CreateMutexW(None, False, name or MUTEX) or None
