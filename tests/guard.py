"""Stops tests from reading what the user is doing, opening windows of
Windows, changing the registry, or using the network.

Must be imported before anything that uses ctypes, winreg or socket.
"""

import ctypes
import ipaddress
import os
import socket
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
# Where nothing is. The tests, and every program that they start, have it
# as their proxy, instead of one that Windows has: that one can be on this
# computer, where it would be reached, and could ask anything else.
NOWHERE = "http://127.0.0.1:1"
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


def is_local(host) -> bool:
    """Return whether this is the computer of the tests itself."""
    if host in (None, "", "localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        # A name, which is looked up somewhere else.
        return False


def _guarded(name, real, host_of):
    def call(*arguments, **more):
        if not is_local(host_of(*arguments, **more)):
            Blocked(name, "use the network")()
        return real(*arguments, **more)

    return call


# Servers of the tests, such as the one that stands for GitHub, are on this
# computer. Everything else that opens a connection asks for the address
# first, or has it.
for _name in ("connect", "connect_ex"):
    _real = getattr(socket.socket, _name)
    setattr(
        socket.socket,
        _name,
        _guarded(
            _name,
            _real,
            lambda self, address: address[0]
            if self.family in (socket.AF_INET, socket.AF_INET6)
            else None,
        ),
    )
socket.getaddrinfo = _guarded(
    "getaddrinfo", socket.getaddrinfo, lambda host, *_, **__: host
)
for _name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ[_name] = NOWHERE
# It would make an exception for some addresses.
os.environ.pop("NO_PROXY", None)
