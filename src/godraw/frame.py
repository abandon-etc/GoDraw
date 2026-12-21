"""What Windows asks a window that has no title bar of Windows."""

import ctypes
from ctypes import wintypes

_WM_NCHITTEST = 0x84
_WM_NCRBUTTONUP = 0xA5
_WM_SYSCOMMAND = 0x112
# What a window can be asked to do with WM_SYSCOMMAND, and its menu has.
_SC_SIZE = 0xF000
_SC_MOVE = 0xF010
_SC_MAXIMIZE = 0xF030
_SC_RESTORE = 0xF120
_MF_GRAYED = 0x1
_TPM_RETURNCMD = 0x100
# What the mouse does where the window is not its own, with what Windows found
# there: WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCLBUTTONDBLCLK.
_EVENTS = {0xA0: "move", 0xA1: "press", 0xA2: "release", 0xA3: "press"}
_WM_NCMOUSELEAVE = 0x2A2
_TME_LEAVE = 0x2
_TME_NONCLIENT = 0x10
# What Windows can find at a point: HTCLIENT, HTCAPTION, HTMAXBUTTON, and the
# edges from HTLEFT to HTBOTTOMRIGHT, by whether the point is at the start (-1)
# or the end (1) of the rows and of the columns.
CLIENT = 1
CAPTION = 2
MAXIMIZE = 9
EDGES = {
    (0, -1): 10,
    (0, 1): 11,
    (-1, 0): 12,
    (-1, -1): 13,
    (-1, 1): 14,
    (1, 0): 15,
    (1, -1): 16,
    (1, 1): 17,
}


def hit_point(message: int) -> tuple[int, int] | None:
    """Return the point that Windows asks about, in pixels of the window.

    None if the message at this address asks something else.
    """
    asked = wintypes.MSG.from_address(message)
    if asked.message != _WM_NCHITTEST:
        return None
    point = wintypes.POINT(*_screen_point(asked))
    ctypes.windll.user32.ScreenToClient(wintypes.HWND(asked.hWnd), ctypes.byref(point))
    return point.x, point.y


def _screen_point(message: wintypes.MSG) -> tuple[int, int]:
    # Two numbers of 16 bits, which are negative on a screen that is left of
    # or above the main one.
    x, y = (ctypes.c_short(message.lParam >> bits).value for bits in (0, 16))
    return x, y


def menu_point(message: int) -> tuple[int, int] | None:
    """Return the point of the screen where the title bar was right-clicked.

    None if the message at this address tells something else.
    """
    told = wintypes.MSG.from_address(message)
    if told.message != _WM_NCRBUTTONUP or told.wParam != CAPTION:
        return None
    return _screen_point(told)


def show_system_menu(window_id: int, x: int, y: int, maximized: bool) -> None:
    """Show the menu of the window at this point of the screen.

    What is chosen there is done. Windows shows this menu for a right click
    on its own title bar, but not on what a window says is its title bar.
    """
    user32 = ctypes.windll.user32
    window = wintypes.HWND(window_id)
    menu = wintypes.HMENU(user32.GetSystemMenu(window, False))
    if not menu:
        return
    # Windows only grays what the window can not do in the menus that it
    # shows itself.
    for command, usable in (
        (_SC_RESTORE, maximized),
        (_SC_MOVE, not maximized),
        (_SC_SIZE, not maximized),
        (_SC_MAXIMIZE, not maximized),
    ):
        user32.EnableMenuItem(menu, command, 0 if usable else _MF_GRAYED)
    chosen = user32.TrackPopupMenu(menu, _TPM_RETURNCMD, x, y, 0, window, None)
    if chosen:
        user32.PostMessageW(window, _WM_SYSCOMMAND, chosen, 0)


class _Placement(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("show", wintypes.UINT),
        ("minimized", wintypes.POINT),
        ("maximized", wintypes.POINT),
        ("restored", wintypes.RECT),
    ]


def restored_size(window_id: int) -> tuple[int, int] | None:
    """Return the size in pixels that the window has when it is not maximized.

    None if Windows has no such window.
    """
    placement = _Placement()
    placement.length = ctypes.sizeof(placement)
    window = wintypes.HWND(window_id)
    if not ctypes.windll.user32.GetWindowPlacement(window, ctypes.byref(placement)):
        return None
    area = placement.restored
    return area.right - area.left, area.bottom - area.top


def button_event(message: int) -> str | None:
    """Return what the mouse does on the button that maximizes.

    "move", "press" or "release" there, or "leave" if it left what is not the
    window's own, which the button is for Windows. None if the message at this
    address tells something else.
    """
    told = wintypes.MSG.from_address(message)
    if told.message == _WM_NCMOUSELEAVE:
        return "leave"
    return _EVENTS.get(told.message) if told.wParam == MAXIMIZE else None


class _Tracked(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("window", wintypes.HWND),
        ("hover_time", wintypes.DWORD),
    ]


def watch_leaving(window_id: int) -> None:
    """Ask Windows to tell when the mouse leaves what is not the window's own.

    It only tells once.
    """
    flags = _TME_LEAVE | _TME_NONCLIENT
    tracked = _Tracked(ctypes.sizeof(_Tracked), flags, wintypes.HWND(window_id), 0)
    ctypes.windll.user32.TrackMouseEvent(ctypes.byref(tracked))
