"""Usage: hidden_desktop.py <program> <arguments...>

Runs the program on a desktop of Windows that is never shown. Its windows are
real and can be shown there, but nobody sees them, and they get nothing from
the mouse or the keyboard of the user. What the program prints is printed
here. It is stopped after 40 seconds.
"""

import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

# Long enough for a computer that is busy with other tests.
LIMIT_MS = 40_000
GENERIC_ALL = 0x10000000
STARTF_USESTDHANDLES = 0x100

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR),
        ("title", wintypes.LPWSTR),
        ("x", wintypes.DWORD),
        ("y", wintypes.DWORD),
        ("width", wintypes.DWORD),
        ("height", wintypes.DWORD),
        ("columns", wintypes.DWORD),
        ("rows", wintypes.DWORD),
        ("fill", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("show", wintypes.WORD),
        ("reserved_size", wintypes.WORD),
        ("reserved_bytes", ctypes.c_void_p),
        ("input", wintypes.HANDLE),
        ("output", wintypes.HANDLE),
        ("error", wintypes.HANDLE),
    ]


class ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("process", wintypes.HANDLE),
        ("thread", wintypes.HANDLE),
        ("process_id", wintypes.DWORD),
        ("thread_id", wintypes.DWORD),
    ]


user32.CreateDesktopW.restype = wintypes.HANDLE
user32.CreateDesktopW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]
user32.CloseDesktop.argtypes = [wintypes.HANDLE]
kernel32.GetStdHandle.restype = wintypes.HANDLE
kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
kernel32.CreateProcessW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(StartupInfo),
    ctypes.POINTER(ProcessInformation),
]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.GetExitCodeProcess.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

name = f"godraw-tests-{os.getpid()}"
desktop = user32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
if not desktop:
    raise ctypes.WinError(ctypes.get_last_error())
code = wintypes.DWORD(1)
try:
    info = StartupInfo()
    info.size = ctypes.sizeof(info)
    info.desktop = name
    # What the program prints goes where this prints.
    info.flags = STARTF_USESTDHANDLES
    # STD_INPUT_HANDLE, STD_OUTPUT_HANDLE and STD_ERROR_HANDLE
    info.input, info.output, info.error = (
        kernel32.GetStdHandle(wintypes.DWORD(number & 0xFFFFFFFF))
        for number in (-10, -11, -12)
    )
    started = ProcessInformation()
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline(sys.argv[1:]))
    if not kernel32.CreateProcessW(
        None, command, None, None, True, 0, None, None, info, started
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if kernel32.WaitForSingleObject(started.process, LIMIT_MS) != 0:
        # Only the process that was started here, and what it started: the
        # Python of a virtual environment starts another one.
        subprocess.run(
            ["taskkill", "/PID", str(started.process_id), "/T", "/F"],
            capture_output=True,
        )
        kernel32.WaitForSingleObject(started.process, 2_000)
        print("stopped after 40 seconds", file=sys.stderr)
    kernel32.GetExitCodeProcess(started.process, ctypes.byref(code))
    kernel32.CloseHandle(started.thread)
    kernel32.CloseHandle(started.process)
finally:
    user32.CloseDesktop(desktop)
sys.exit(code.value)
