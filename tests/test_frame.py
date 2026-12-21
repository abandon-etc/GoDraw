import ctypes
from ctypes import wintypes

import pytest

import godraw.frame
from godraw.frame import (
    button_event,
    hit_point,
    menu_point,
    restored_size,
    show_system_menu,
    watch_leaving,
)

WM_NCHITTEST = 0x84
WM_NCCALCSIZE = 0x83
WS_POPUP = 0x80000000


@pytest.fixture
def window():
    """A window of Windows at (30, 40) that is not visible, and never shown."""
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = ctypes.c_void_p
    # Without a frame, so its own pixels start where it does.
    hidden = user32.CreateWindowExW(
        0, "STATIC", None, WS_POPUP, 30, 40, 200, 100, None, None, None, None
    )
    assert hidden
    yield hidden
    user32.DestroyWindow(ctypes.c_void_p(hidden))


def asked(window, message, x, y):
    """Return the address of what Windows asks, and what has to stay alive."""
    question = wintypes.MSG()
    question.hWnd = window
    question.message = message
    question.lParam = (y & 0xFFFF) << 16 | (x & 0xFFFF)
    return ctypes.addressof(question), question


@pytest.mark.parametrize(
    ("screen", "inside"),
    [
        ((30, 40), (0, 0)),
        ((130, 60), (100, 20)),
        ((229, 139), (199, 99)),
        # Outside of it, and on a screen left of or above the main one.
        ((10, 25), (-20, -15)),
        ((-300, -200), (-330, -240)),
        ((-32768, 32767), (-32798, 32727)),
    ],
)
def test_point_that_windows_asks_about_is_in_pixels_of_the_window(
    window, screen, inside
):
    address, alive = asked(window, WM_NCHITTEST, *screen)
    assert hit_point(address) == inside
    assert alive.message == WM_NCHITTEST


def test_other_questions_have_no_point(window):
    for message in (WM_NCCALCSIZE, 0, WM_NCHITTEST + 1, WM_NCHITTEST - 1):
        address, alive = asked(window, message, 130, 60)
        assert hit_point(address) is None
        assert alive.message == message


def test_point_of_what_is_not_a_window_is_the_one_of_the_screen():
    """Windows refuses it, which must not stop the app."""
    address, alive = asked(0, WM_NCHITTEST, 130, 60)
    assert hit_point(address) == (130, 60)
    assert alive.message == WM_NCHITTEST


def test_restored_size_is_the_one_that_windows_has_for_the_window(window):
    assert restored_size(window) == (200, 100)
    user32 = ctypes.WinDLL("user32")
    # SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE
    user32.SetWindowPos(ctypes.c_void_p(window), None, 0, 0, 321, 123, 0x16)
    assert restored_size(window) == (321, 123)


def test_what_is_not_a_window_has_no_restored_size():
    assert restored_size(0) is None


WM_NCRBUTTONUP = 0xA5
HTCAPTION = 2


def told(message, found, x, y):
    """Return the address of what Windows tells, and what has to stay alive."""
    event = wintypes.MSG()
    event.hWnd = 5
    event.message = message
    event.wParam = found
    event.lParam = (y & 0xFFFF) << 16 | (x & 0xFFFF)
    return ctypes.addressof(event), event


@pytest.mark.parametrize("point", [(130, 60), (0, 0), (-300, -200), (3000, 1700)])
def test_right_click_on_the_title_bar_has_its_point_of_the_screen(point):
    address, alive = told(WM_NCRBUTTONUP, HTCAPTION, *point)
    assert menu_point(address) == point
    assert alive.message == WM_NCRBUTTONUP


@pytest.mark.parametrize(
    ("message", "found"),
    [
        # Elsewhere: the rest, the buttons that Windows knows, an edge.
        (WM_NCRBUTTONUP, 1),
        (WM_NCRBUTTONUP, 0),
        (WM_NCRBUTTONUP, 9),
        (WM_NCRBUTTONUP, 20),
        (WM_NCRBUTTONUP, 12),
        # When the right button is pressed, or another one is released.
        (0xA4, HTCAPTION),
        (0xA6, HTCAPTION),
        (0xA2, HTCAPTION),
        (0xA0, HTCAPTION),
        (0x205, HTCAPTION),
        (0x84, HTCAPTION),
        (0, HTCAPTION),
    ],
)
def test_other_messages_are_no_right_click_on_the_title_bar(message, found):
    address, alive = told(message, found, 130, 60)
    assert menu_point(address) is None
    assert alive.wParam == found


SC_SIZE, SC_MOVE, SC_MINIMIZE, SC_MAXIMIZE, SC_CLOSE, SC_RESTORE = (
    0xF000,
    0xF010,
    0xF020,
    0xF030,
    0xF060,
    0xF120,
)
MF_GRAYED = 1


@pytest.fixture
def menus(monkeypatch):
    """Records what Windows is asked about menus, and answers with this."""

    class Menus:
        calls = []
        menu = 500
        chosen = 0

    class User32:
        @staticmethod
        def GetSystemMenu(window, revert):
            Menus.calls.append(("menu", window.value, revert))
            return Menus.menu

        @staticmethod
        def EnableMenuItem(menu, command, flags):
            Menus.calls.append(("enable", menu.value, command, flags))
            return 0

        @staticmethod
        def TrackPopupMenu(menu, flags, x, y, reserved, window, area):
            Menus.calls.append(
                ("track", menu.value, flags, x, y, reserved, window.value, area)
            )
            return Menus.chosen

        @staticmethod
        def PostMessageW(window, message, first, second):
            Menus.calls.append(("post", window.value, message, first, second))
            return 1

    class Windll:
        user32 = User32

    monkeypatch.setattr(godraw.frame.ctypes, "windll", Windll)
    return Menus


@pytest.mark.parametrize("maximized", [False, True])
def test_system_menu_is_shown_with_what_the_window_can_do(menus, maximized):
    show_system_menu(77, 1300, -40, maximized)
    usable, gray = 0, MF_GRAYED
    assert menus.calls == [
        # The one of the window, not a new copy of the default one.
        ("menu", 77, False),
        ("enable", 500, SC_RESTORE, usable if maximized else gray),
        ("enable", 500, SC_MOVE, gray if maximized else usable),
        ("enable", 500, SC_SIZE, gray if maximized else usable),
        ("enable", 500, SC_MAXIMIZE, gray if maximized else usable),
        # TPM_RETURNCMD: nothing is sent to the window by the menu itself.
        ("track", 500, 0x100, 1300, -40, 0, 77, None),
    ]


@pytest.mark.parametrize(
    "chosen", [SC_SIZE, SC_MOVE, SC_MINIMIZE, SC_MAXIMIZE, SC_CLOSE, SC_RESTORE]
)
def test_what_is_chosen_in_the_system_menu_is_done(menus, chosen):
    menus.chosen = chosen
    show_system_menu(77, 10, 20, False)
    # WM_SYSCOMMAND, when the menu is gone.
    assert menus.calls[-1] == ("post", 77, 0x112, chosen, 0)
    assert menus.calls[-2][0] == "track"
    assert [call[0] for call in menus.calls].count("post") == 1


def test_nothing_is_done_if_the_system_menu_is_closed(menus):
    show_system_menu(77, 10, 20, False)
    assert [call[0] for call in menus.calls][-1] == "track"


def test_no_menu_is_shown_for_a_window_without_one(menus):
    menus.menu = 0
    show_system_menu(77, 10, 20, False)
    assert menus.calls == [("menu", 77, False)]


def test_windows_has_no_system_menu_for_what_is_not_a_window():
    """So nothing is shown, and nothing fails."""
    show_system_menu(0, 10, 20, False)

# WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCLBUTTONDBLCLK and
# WM_NCMOUSELEAVE
MOVE, DOWN, UP, DOUBLE, LEAVE = 0xA0, 0xA1, 0xA2, 0xA3, 0x2A2
HTMAXBUTTON = 9


def mouse(message, found):
    """Return the address of what the mouse did, and what has to stay alive."""
    told = wintypes.MSG()
    told.hWnd = 5
    told.message = message
    told.wParam = found
    return ctypes.addressof(told), told


@pytest.mark.parametrize(
    ("message", "event"),
    # The second press of a double click is a press too.
    [(MOVE, "move"), (DOWN, "press"), (DOUBLE, "press"), (UP, "release")],
)
def test_mouse_on_the_maximize_button_is_told(message, event):
    address, alive = mouse(message, HTMAXBUTTON)
    assert button_event(address) == event
    assert alive.message == message


@pytest.mark.parametrize("message", [MOVE, DOWN, UP, DOUBLE])
@pytest.mark.parametrize("found", [0, 1, 2, 8, 10, 12, 20])
def test_mouse_on_the_rest_of_the_window_is_not_told(message, found):
    """Like on the title bar, the edges, or other buttons that Windows knows."""
    address, alive = mouse(message, found)
    assert button_event(address) is None
    assert alive.wParam == found


@pytest.mark.parametrize("found", [0, 2, HTMAXBUTTON])
def test_mouse_that_leaves_what_is_not_the_window_s_own_is_told(found):
    address, alive = mouse(LEAVE, found)
    assert button_event(address) == "leave"
    assert alive.message == LEAVE


@pytest.mark.parametrize("message", [0, 0x84, 0x200, 0x201, 0x202, 0x2A3, 0xA4, 0xA5])
def test_other_messages_are_not_about_the_maximize_button(message):
    """Like the mouse in the window's own part, or its right button."""
    address, alive = mouse(message, HTMAXBUTTON)
    assert button_event(address) is None
    assert alive.message == message


def test_windows_is_asked_to_tell_when_the_mouse_leaves(monkeypatch):
    calls = []

    class User32:
        @staticmethod
        def TrackMouseEvent(tracked):
            tracked = tracked._obj
            calls.append(
                (tracked.size, tracked.flags, tracked.window, tracked.hover_time)
            )
            return 1

    class Windll:
        user32 = User32

    monkeypatch.setattr(godraw.frame.ctypes, "windll", Windll)
    watch_leaving(77)
    # TME_LEAVE and TME_NONCLIENT, in a structure of 24 bytes.
    assert calls == [(24, 0x12, 77, 0)]


def test_windows_takes_the_request_for_a_window_and_refuses_what_is_not_one(window):
    watch_leaving(window)
    watch_leaving(0)
