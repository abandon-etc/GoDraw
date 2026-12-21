"""Changes which windows are above others. Qt cannot put a window below
another one."""

import ctypes
from collections.abc import Callable
from ctypes import wintypes

_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
# Windows also places the windows that a window owns, like the hidden one
# of an input method. If one of them is above all others already, the
# window itself can stay where it was, although Windows reports success.
_SWP_NOOWNERZORDER = 0x0200
_GWL_EXSTYLE = -20
_WS_EX_TOPMOST = 0x0008
_EVENT_SYSTEM_FOREGROUND = 0x0003
# The function is called in this process, from the loop of the thread.
_WINEVENT_OUTOFCONTEXT = 0x0000
_WinEventProc = ctypes.WINFUNCTYPE(
    None,
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.HWND,
    wintypes.LONG,
    wintypes.LONG,
    wintypes.DWORD,
    wintypes.DWORD,
)

_user32 = ctypes.WinDLL("user32")
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetShellWindow.restype = wintypes.HWND
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.SetWinEventHook.restype = wintypes.HANDLE
_user32.SetWinEventHook.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HMODULE,
    _WinEventProc,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
]
_user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]


def put_below(window_id: int, other_id: int | None) -> bool:
    """Put the window just below the other one, or above all windows if there
    is none. Return whether this worked.

    Below a window that is not above all others, Windows does not keep the
    window above all others either.
    """
    return _put_after(window_id, other_id or _HWND_TOPMOST)


def front() -> int | None:
    """Return the window that is used now, if there is one."""
    return _user32.GetForegroundWindow()


def watch_front(changed: Callable[[], None]) -> Callable[[], None]:
    """Call the function whenever another window comes in front, in any
    program. Return a function that ends this.

    Windows calls from the loop of the thread that asks here. The same
    thread must end it, and keep what is returned until then.
    """

    @_WinEventProc
    def report(*_) -> None:
        changed()

    hook = _user32.SetWinEventHook(
        _EVENT_SYSTEM_FOREGROUND,
        _EVENT_SYSTEM_FOREGROUND,
        None,
        report,
        0,
        0,
        _WINEVENT_OUTOFCONTEXT,
    )

    def stop() -> None:
        if hook:
            _user32.UnhookWinEvent(hook)

    # Windows calls it for as long as this exists.
    stop.report = report
    return stop


def leave_top(window_id: int, front_id: int | None) -> bool:
    """No longer keep the window above all others. Return whether this worked.

    It goes just below the window in front, which can cover it at once.
    Otherwise, it would still be above all windows that are not above all
    others. That is where it stays if the window in front is above all
    others too, below which it would remain so, or the desktop, below which
    nothing could be seen.
    """
    if front_id and not is_on_top(front_id) and not _is_desktop(front_id):
        return _put_after(window_id, front_id)
    return _put_after(window_id, _HWND_NOTOPMOST)


def _put_after(window_id: int, other_id: int) -> bool:
    return bool(
        ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(window_id),
            wintypes.HWND(other_id),
            0,
            0,
            0,
            0,
            _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE | _SWP_NOOWNERZORDER,
        )
    )


def is_on_top(window_id: int) -> bool:
    """Return whether the window is kept above all others."""
    style = _user32.GetWindowLongW(wintypes.HWND(window_id), _GWL_EXSTYLE)
    return bool(style & _WS_EX_TOPMOST)


def _is_desktop(window_id: int) -> bool:
    """The shell reports one window of its desktop. Another one of the same
    thread can be in front instead."""
    return _thread(window_id) == _thread(_user32.GetShellWindow())


def _thread(window_id: int) -> int:
    return _user32.GetWindowThreadProcessId(wintypes.HWND(window_id), None)
