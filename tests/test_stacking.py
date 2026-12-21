import ctypes
from ctypes import wintypes
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

import godraw.floating_window
from godraw import stacking
from godraw.stacking import leave_top, put_below

# Without a title, which would make it larger.
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 8
GWL_EXSTYLE = -20
GW_HWNDNEXT = 2


@pytest.fixture
def user32():
    # Its own, so that the types do not change what the app calls.
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    return user32


@pytest.fixture
def create(user32):
    """Return a function that creates a window, which is never shown."""
    windows = []

    def create(topmost):
        style = WS_EX_TOPMOST if topmost else 0
        window = user32.CreateWindowExW(
            style, "STATIC", None, WS_POPUP, 5, 6, 9, 8, None, None, None, None
        )
        assert window
        windows.append(window)
        return window

    yield create
    for window in windows:
        user32.DestroyWindow(window)


def test_window_is_put_below_another_and_above_all_again(user32, create):
    def topmost(window):
        return bool(user32.GetWindowLongW(window, GWL_EXSTYLE) & WS_EX_TOPMOST)

    def place(window):
        rect = wintypes.RECT()
        assert user32.GetWindowRect(window, ctypes.byref(rect))
        return rect.left, rect.top, rect.right, rect.bottom

    other, main, floating = create(False), create(False), create(True)
    assert topmost(floating)
    assert place(floating) == (5, 6, 14, 14)
    for _ in range(2):
        assert put_below(floating, main)
        assert user32.GetWindow(main, GW_HWNDNEXT) == floating
        assert not topmost(floating)
        assert put_below(floating, None)
        assert topmost(floating)
        # Nothing else is.
        assert not topmost(main) and not topmost(other)
        # And nothing was moved or resized.
        assert place(floating) == place(main) == (5, 6, 14, 14)
    # Also if it is there already.
    assert put_below(floating, None)
    assert topmost(floating)


def test_putting_a_window_below_another_reports_windows_that_do_not_exist(
    user32, create
):
    window = create(True)
    user32.DestroyWindow(window)
    assert not put_below(window, None)
    assert not put_below(window, create(False))


def test_place_of_the_floating_window_is_only_changed_with_real_windows(
    window, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        godraw.floating_window, "put_below", lambda *args: calls.append(args)
    )
    other = QWidget()
    window.stay_below(other)
    window.stay_below(None)
    assert calls == []
    monkeypatch.setattr(
        godraw.floating_window.QGuiApplication, "platformName", lambda: "windows"
    )
    window.stay_below(other)
    window.stay_below(None)
    assert calls == [
        (int(window.winId()), int(other.winId())),
        (int(window.winId()), None),
    ]
    other.deleteLater()


def topmost(user32, window):
    return bool(user32.GetWindowLongW(window, GWL_EXSTYLE) & WS_EX_TOPMOST)


def under(user32, upper, lower):
    """Whether a window is somewhere below another one. Windows can put
    windows of its own between them.

    The walk ends early if a window on the way is closed just then, by
    other tests that run at the same time. So it is walked again: a window
    that is not below is not found in any of the walks."""
    for _ in range(20):
        window = upper
        while window := user32.GetWindow(window, GW_HWNDNEXT):
            if window == lower:
                return True
    return False


def test_order_of_windows_is_read_both_ways(user32, create):
    above, below = create(True), create(False)
    assert under(user32, above, below)
    assert not under(user32, below, above)


def test_order_of_windows_is_read_again_if_a_walk_ends_early():
    class Windows:
        """Five windows, from 1 at the top. The second question is
        answered as if the window that it is about was just closed."""

        asked = 0

        def GetWindow(self, window, direction):
            self.asked += 1
            if self.asked == 2 or window == 5:
                return None
            return window + 1

    assert under(Windows(), 1, 4)
    assert not under(Windows(), 4, 1)


@pytest.mark.parametrize("first", ["front", "floating"])
def test_window_that_leaves_the_top_goes_below_the_window_in_front(
    user32, create, first
):
    other = create(False)
    if first == "front":
        front, floating = create(False), create(True)
    else:
        floating, front = create(True), create(False)
    for _ in range(2):
        assert leave_top(floating, front)
        assert not topmost(user32, floating)
        assert under(user32, front, floating)
        # Still above the windows that were below the one in front.
        assert under(user32, floating, other)
        assert not topmost(user32, front) and not topmost(user32, other)
        assert put_below(floating, None)
        assert topmost(user32, floating)


@pytest.mark.parametrize("front", ["none", "itself", "topmost", "desktop"])
def test_window_only_leaves_the_top_where_it_cannot_go_below_the_front(
    user32, create, monkeypatch, front
):
    floating = create(True)
    fronts = {"none": None, "itself": floating, "topmost": create(True)}
    if front == "desktop":
        # Like the desktop of the shell, which other windows of its thread
        # can stand for. Below one of them, nothing would be seen.
        shell = create(False)
        fronts[front] = create(False)
        monkeypatch.setattr(stacking._user32, "GetShellWindow", lambda: shell)
    below = create(False)
    assert leave_top(floating, fronts[front])
    assert not topmost(user32, floating)
    # It is above the windows that are not above all others.
    assert under(user32, floating, below)
    if front == "desktop":
        assert under(user32, floating, fronts[front])
        assert under(user32, floating, shell)
    if front == "topmost":
        assert topmost(user32, fronts[front])
        assert under(user32, fronts[front], floating)


def test_window_goes_below_the_front_without_a_shell(user32, create, monkeypatch):
    front, floating = create(False), create(True)
    monkeypatch.setattr(stacking._user32, "GetShellWindow", lambda: None)
    assert leave_top(floating, front)
    assert under(user32, front, floating)
    assert not topmost(user32, floating)


def test_window_in_front_is_the_one_that_windows_reports(monkeypatch):
    monkeypatch.setattr(stacking._user32, "GetForegroundWindow", lambda: 1234)
    assert stacking.front() == 1234
    monkeypatch.setattr(stacking._user32, "GetForegroundWindow", lambda: None)
    assert stacking.front() is None


def test_leaving_the_top_reports_windows_that_do_not_exist(user32, create):
    window = create(True)
    user32.DestroyWindow(window)
    assert not leave_top(window, None)
    assert not leave_top(window, create(False))


@pytest.fixture
def places(window, monkeypatch):
    """What the floating window asks for, as if its windows were real."""
    calls = []
    module = godraw.floating_window
    monkeypatch.setattr(module, "put_below", lambda *args: calls.append(("below", *args)))
    monkeypatch.setattr(module, "leave_top", lambda *args: calls.append(("leave", *args)))
    monkeypatch.setattr(module, "front", lambda: 77)
    monkeypatch.setattr(module, "is_on_top", lambda window: False)
    monkeypatch.setattr(module.QGuiApplication, "platformName", lambda: "windows")
    return calls


def test_floating_window_leaves_the_top_and_comes_back_once(window, places):
    own = int(window.winId())
    # It is above all windows at first.
    window.stay_on_top(True)
    assert places == []
    window.stay_on_top(False)
    assert places == [("leave", own, 77)]
    # Not again, which would move it below every window that comes in front.
    window.stay_on_top(False)
    assert places == [("leave", own, 77)]
    window.stay_on_top(True)
    window.stay_on_top(True)
    assert places == [("leave", own, 77), ("below", own, None)]


def test_floating_window_is_below_the_main_window_before_anything_else(window, places):
    own, other = int(window.winId()), QWidget()
    main = int(other.winId())
    window.stay_below(other)
    window.stay_on_top(False)
    assert places == [("below", own, main)] * 2
    # Not above all windows again, while it should not be.
    window.stay_below(None)
    assert places[2:] == [("leave", own, 77)]
    window.stay_below(other)
    window.stay_on_top(True)
    window.stay_below(None)
    assert places[3:] == [("below", own, main)] * 2 + [("below", own, None)]
    other.deleteLater()


def test_floating_window_does_not_leave_the_top_without_real_windows(
    window, monkeypatch
):
    calls = []
    monkeypatch.setattr(godraw.floating_window, "leave_top", calls.append)
    monkeypatch.setattr(godraw.floating_window, "put_below", calls.append)
    window.stay_on_top(False)
    window.stay_on_top(True)
    assert calls == []


@pytest.fixture
def hooks(monkeypatch):
    """What is asked of Windows, which the guard does not let through."""
    calls = SimpleNamespace(set=[], removed=[], hook=55)

    def set_hook(*args):
        calls.set.append(args)
        return calls.hook

    monkeypatch.setattr(stacking._user32, "SetWinEventHook", set_hook)
    monkeypatch.setattr(stacking._user32, "UnhookWinEvent", calls.removed.append)
    return calls


def test_function_is_called_whenever_another_window_comes_in_front(hooks):
    changes = []
    stop = stacking.watch_front(lambda: changes.append(1))
    ((first, last, module, report, process, thread, flags),) = hooks.set
    # Only that the window in front changed, in any program, and with the
    # function called here, in the loop of this thread.
    assert (first, last, module, process, thread, flags) == (3, 3, None, 0, 0, 0)
    assert changes == []
    assert isinstance(report, stacking._WinEventProc)
    # As Windows calls it: with the window, which is not looked at.
    report(55, 3, 1234, 0, 0, 0, 0)
    report(55, 3, None, 0, 0, 77, 99)
    assert changes == [1, 1]
    assert hooks.removed == []
    # Windows could call it until then, so it must still exist.
    assert stop.report is report
    stop()
    assert hooks.removed == [55]


def test_function_that_windows_calls_has_the_types_of_windows():
    assert stacking._WinEventProc._restype_ is None
    assert stacking._WinEventProc._argtypes_ == (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.HWND,
        wintypes.LONG,
        wintypes.LONG,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    assert stacking._user32.UnhookWinEvent.argtypes == [wintypes.HANDLE]
    # A handle is as wide as a pointer, which an int is not.
    assert stacking._user32.SetWinEventHook.restype is wintypes.HANDLE
    assert stacking._user32.SetWinEventHook.argtypes == [
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HMODULE,
        stacking._WinEventProc,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
    ]


@pytest.mark.parametrize("hook", [None, 0])
def test_nothing_is_ended_if_windows_does_not_report_the_front(hooks, hook):
    hooks.hook = hook
    stop = stacking.watch_front(lambda: None)
    stop()
    assert hooks.removed == []


def test_windows_above_the_floating_window_stay_there_when_it_is_on_top_again(
    window, places, monkeypatch
):
    own = int(window.winId())
    # Like its menu, a window to change a record, and the main window. The
    # last one was above all others when it was hidden.
    menu, editor, main, hidden = (QWidget() for _ in range(4))
    for other in (menu, editor, main):
        other.show()
    above = {int(other.winId()) for other in (menu, editor, hidden)} | {own}
    monkeypatch.setattr(godraw.floating_window, "is_on_top", above.__contains__)
    window.stay_on_top(False)
    assert places == [("leave", own, 77)]
    del places[:]
    try:
        # Windows puts it above them, where it would cover them.
        window.stay_on_top(True)
        assert places[0] == ("below", own, None)
        assert sorted(places[1:]) == sorted(
            ("below", int(other.winId()), None) for other in (menu, editor)
        )
        del places[:]
        # Also when it comes from below the main window.
        window.stay_below(main)
        assert places == [("below", own, int(main.winId()))]
        window.stay_below(None)
        assert places[1] == ("below", own, None) and len(places) == 4
    finally:
        for other in (menu, editor, main, hidden):
            other.close()
            other.deleteLater()


@pytest.mark.parametrize("first", [False, True])
def test_windows_above_the_floating_window_stay_above_their_own_windows(
    window, places, monkeypatch, first
):
    own = int(window.winId())
    # Like the window for a record, and the question before it is deleted,
    # which would be covered by it. Windows have no order for Qt.
    editor = QWidget()
    question = QWidget(QWidget(editor), Qt.WindowType.Dialog)
    others = [question, editor] if first else [editor, question]
    monkeypatch.setattr(
        QApplication, "topLevelWidgets", staticmethod(lambda: [window, *others])
    )
    above = [int(other.winId()) for other in (editor, question)]
    monkeypatch.setattr(godraw.floating_window, "is_on_top", above.__contains__)
    for other in others:
        other.show()
    window.stay_on_top(False)
    del places[:]
    try:
        window.stay_on_top(True)
        assert places == [("below", own, None)] + [
            ("below", other, None) for other in above
        ]
    finally:
        editor.close()
        editor.deleteLater()


@pytest.mark.parametrize("on_top", [False, True])
def test_windows_that_a_window_owns_are_not_placed_with_it(user32, create, on_top):
    # Windows would place them too, and can then leave the window itself
    # where it was, although it reports that this worked. The hidden window
    # of an input method is one that the floating window owns.
    owner, front = create(not on_top), create(False)
    owned = user32.CreateWindowExW(
        0, "STATIC", None, WS_POPUP, 5, 6, 9, 8, wintypes.HWND(owner), None, None, None
    )
    assert owned
    try:
        if not on_top:
            # It stays above all others, like the input method does.
            assert put_below(owned, None)
        assert topmost(user32, owned) != on_top
        assert put_below(owner, None) if on_top else leave_top(owner, front)
        assert topmost(user32, owner) == on_top
        assert topmost(user32, owned) != on_top
    finally:
        user32.DestroyWindow(owned)
