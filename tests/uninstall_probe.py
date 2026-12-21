"""Usage: uninstall_probe.py <log> <answers> <unins000.exe> <options...>

Run on a hidden desktop (hidden_desktop.py): starts the uninstaller of a
GoDraw of the tests, or its installer, and answers what it asks, in order, with a button each:
its ID, such as 6 for yes, or its text if the uninstaller gave it one. Prints
the texts of each box that it answered, with that of the button for the Enter
key first, and ends when the log of the uninstaller does.
"""

import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5
GWL_STYLE = -16
# The kinds of the button for the Enter key: BS_DEFPUSHBUTTON, and
# BS_DEFCOMMANDLINK for one with a text of its own.
DEFAULT = 0x1, 0xF


def read(function, window) -> str:
    buffer = ctypes.create_unicode_buffer(1000)
    function(window, buffer, 1000)
    return buffer.value


def inside(window=None) -> list[int]:
    """Return what is in the window, or the windows of this desktop."""
    found = []
    each = EnumWindowsProc(lambda child, _: found.append(child) or True)
    if window:
        user32.EnumChildWindows(window, each, 0)
    else:
        user32.EnumDesktopWindows(None, each, 0)
    return found


def boxes() -> list[int]:
    return [
        window
        for window in inside()
        if user32.IsWindowVisible(window)
        and read(user32.GetClassNameW, window) == "#32770"
    ]


def click(box: int, buttons: dict[str, int], answer: str) -> None:
    if answer.isdigit():
        user32.PostMessageW(box, WM_COMMAND, int(answer), 0)
    else:
        user32.PostMessageW(buttons[answer], BM_CLICK, 0, 0)


def stop() -> None:
    """End an uninstaller or installer that still waits for an answer, which
    would wait forever on a desktop that nobody sees."""
    for box in boxes():
        process = wintypes.DWORD()
        user32.GetWindowThreadProcessId(box, ctypes.byref(process))
        for name in ("_unins.tmp", "GoDraw-Setup*"):
            only = "/FI", f"IMAGENAME eq {name}"
            subprocess.run(
                ["taskkill", "/F", "/PID", str(process.value), *only],
                capture_output=True,
            )


def main(log: Path, answers: list[str], command: list[str]) -> None:
    subprocess.Popen(command)
    answered = set()
    start = time.monotonic()
    while time.monotonic() - start < 30:
        for box in boxes():
            if box in answered or not answers:
                continue
            answered.add(box)
            # Until all of it is there.
            time.sleep(0.3)
            texts = {child: read(user32.GetWindowTextW, child) for child in inside(box)}
            buttons = {
                text: child
                for child, text in texts.items()
                if read(user32.GetClassNameW, child) == "Button"
            }
            (default,) = (
                text
                for text, child in buttons.items()
                if user32.GetWindowLongW(child, GWL_STYLE) & 0xF in DEFAULT
            )
            shown = [default, *(text for text in texts.values() if text)]
            print("box", ascii(shown), flush=True)
            click(box, buttons, answers.pop(0))
        if log.exists() and "Log closed." in log.read_text("utf-8", errors="replace"):
            print("answers left", len(answers), flush=True)
            return
        time.sleep(0.1)
    raise TimeoutError([read(user32.GetWindowTextW, box) for box in boxes()])


try:
    main(Path(sys.argv[1]), sys.argv[2].split(","), sys.argv[3:])
finally:
    stop()
