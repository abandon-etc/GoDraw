"""Stops tests from reading what the user is doing, opening windows of
Windows, or changing the registry.

Must be imported before anything that uses ctypes or winreg.
"""

import ctypes
import winreg
from pathlib import Path

NAMES = "GetForegroundWindow", "GetLastInputInfo", "SetWinEventHook"
# Such as the window for choosing a file, which the user would see.
WINDOWS = ("CoCreateInstance",)
# Everything of winreg that writes, such as what Windows starts for the user.
REGISTRY = (
    "CreateKey",
    "CreateKeyEx",
    "DeleteKey",
    "DeleteKeyEx",
    "DeleteTree",
    "DeleteValue",
    "DisableReflectionKey",
    "EnableReflectionKey",
    "LoadKey",
    "SaveKey",
    "SetValue",
    "SetValueEx",
)
# Scripts that start the app in another process must begin with this.
GUARD = (
    f"import sys; sys.path.insert(0, {str(Path(__file__).parent)!r}); import guard\n"
)
# What was called in this process. Errors in slots would otherwise be ignored.
blocked = []


class ReadError(BaseException):
    """Not an Exception, so that the app cannot handle it."""


class Blocked:
    restype = ctypes.c_int
    argtypes = None

    def __init__(self, name, what="read what the user is doing"):
        self.name = name
        self.what = what

    def __call__(self, *args):
        blocked.append(self.name)
        raise ReadError(f"{self.name} would {self.what}")


def get_function(self, name):
    if name in NAMES:
        return Blocked(name)
    if name in WINDOWS:
        return Blocked(name, "open a window of Windows")
    return real_get_function(self, name)


real_get_function = ctypes.CDLL.__getitem__
ctypes.CDLL.__getitem__ = get_function
for _name in REGISTRY:
    setattr(winreg, _name, Blocked(_name, "change the registry"))
