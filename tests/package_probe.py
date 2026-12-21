"""Usage: package_probe.py <GoDraw.exe> <folder for LOCALAPPDATA>

Run on a hidden desktop (hidden_desktop.py): starts a built GoDraw with
data in a folder of the tests, starts it again, which only opens the first
one, and prints what it saw. The first one is stopped at the end, which is
only right because its data is not the user's.

It cannot be told not to read what the user does, like the tests tell the
app, so automatic timing is off and there are no programs: then it reads
nothing (see test_main.py).
"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
# What Qt would write for automatic timing turned off, without programs.
SETTINGS = '[General]\nautomatic_timing=false\nprograms="[]"\n'
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def windows(pid: int) -> list[tuple[str, str]]:
    """Return the class and title of each window of the process that is
    shown on this desktop."""
    found = []

    def each(window, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(window):
            name = ctypes.create_unicode_buffer(256)
            title = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(window, name, 256)
            user32.GetWindowTextW(window, title, 256)
            found.append((name.value, title.value))
        return True

    user32.EnumWindows(EnumWindowsProc(each), 0)
    return found


def main(exe: Path, root: Path) -> None:
    environment = dict(os.environ, LOCALAPPDATA=str(root))
    environment.pop("QT_QPA_PLATFORM", None)
    data = root / "GoDraw"
    data.mkdir(parents=True)
    (data / "settings.ini").write_text(SETTINGS, encoding="utf-8")
    first = subprocess.Popen([str(exe)], env=environment)
    try:
        start = time.monotonic()
        while time.monotonic() - start < 20 and not (data / "records.db").exists():
            time.sleep(0.2)
        # Until its windows are shown, or the error of a failed start is.
        time.sleep(2)
        print("first", ascii(windows(first.pid)), flush=True)
        second = subprocess.run([str(exe)], env=environment, timeout=15)
        print("second", second.returncode, flush=True)
        time.sleep(1)
        print("opened", ascii(windows(first.pid)), flush=True)
        print("running", first.poll() is None, flush=True)
    finally:
        first.kill()
        first.wait()
    print("files", sorted(p.name for p in data.iterdir()), flush=True)


main(Path(sys.argv[1]), Path(sys.argv[2]))
