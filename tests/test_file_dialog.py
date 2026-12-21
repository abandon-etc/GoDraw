"""The window of Windows for choosing a program, with Windows replaced.

Instead of the window, a COM object made here answers the calls. Its methods
are listed by name, in the order of shobjidl_core.h, so a call to the wrong
place in the table shows up as a call to the wrong method.
"""

import ctypes
import threading
import uuid
import winreg
from ctypes import wintypes

import pytest

from godraw import file_dialog
from godraw.file_dialog import (
    CANCELLED,
    CLIENT,
    DONT_ADD_TO_RECENT,
    FILE_MUST_EXIST,
    FORCE_FILE_SYSTEM,
    NO_DEREFERENCE_LINKS,
    PICK_FOLDERS,
    FileDialog,
)

UNKNOWN = ["QueryInterface", "AddRef", "Release"]
DIALOG = UNKNOWN + [
    "Show",
    "SetFileTypes",
    "SetFileTypeIndex",
    "GetFileTypeIndex",
    "Advise",
    "Unadvise",
    "SetOptions",
    "GetOptions",
    "SetDefaultFolder",
    "SetFolder",
    "GetFolder",
    "GetCurrentSelection",
    "SetFileName",
    "GetFileName",
    "SetTitle",
    "SetOkButtonLabel",
    "SetFileNameLabel",
    "GetResult",
    "AddPlace",
    "SetDefaultExtension",
    "Close",
    "SetClientGuid",
    "ClearClientData",
    "SetFilter",
    "GetResults",
    "GetSelectedItems",
]
ITEM = UNKNOWN + ["BindToHandler", "GetParent", "GetDisplayName", "GetAttributes", "Compare"]
E_FAIL = 0x80004005 - (1 << 32)
E_NOTIMPL = 0x80004001 - (1 << 32)
SIGDN_FILESYSPATH = 0x80058000
# What Windows has set before any are added.
DEFAULT_OPTIONS = 0x1808


class FilterSpec(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("spec", ctypes.c_wchar_p)]


HRESULT = ctypes.c_long
ARGUMENTS = {
    "Release": (wintypes.ULONG,),
    "Show": (HRESULT, wintypes.HWND),
    "SetFileTypes": (HRESULT, wintypes.UINT, ctypes.POINTER(FilterSpec)),
    "SetOptions": (HRESULT, wintypes.DWORD),
    "GetOptions": (HRESULT, ctypes.POINTER(wintypes.DWORD)),
    "SetTitle": (HRESULT, ctypes.c_wchar_p),
    "SetOkButtonLabel": (HRESULT, ctypes.c_wchar_p),
    "GetResult": (HRESULT, ctypes.POINTER(ctypes.c_void_p)),
    "Close": (HRESULT, HRESULT),
    "SetClientGuid": (HRESULT, ctypes.POINTER(ctypes.c_ubyte * 16)),
    "GetDisplayName": (HRESULT, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)),
}

ole32 = ctypes.WinDLL("ole32")
ole32.CoTaskMemAlloc.argtypes = [ctypes.c_size_t]
ole32.CoTaskMemAlloc.restype = ctypes.c_void_p
ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = HRESULT


class Fake:
    """A window and the chosen item, which only write down what is called."""

    def __init__(self):
        self.calls = []
        self.path = "C:\\Tools\\画图 paint.exe"
        self.result = 0
        self.default_options = DEFAULT_OPTIONS
        # Called while it is "open", like a slot.
        self.while_open = lambda: None
        self.closed_with = None
        # Texts that it gave, which have to be freed.
        self.allocated = []
        self.made = []
        self.dialog = self.make("dialog", DIALOG)
        self.item = self.make("item", ITEM)

    def make(self, name, methods):
        """Return a pointer to a COM object, whose table holds these methods."""
        callbacks = []
        for method in methods:
            restype, *arguments = ARGUMENTS.get(method, (HRESULT,))
            prototype = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *arguments)
            answer = getattr(self, method, None)

            def call(this, *values, method=method, answer=answer):
                self.calls.append((name, method))
                return E_NOTIMPL if answer is None else answer(*values)

            callbacks.append(prototype(call))
        table = (ctypes.c_void_p * len(methods))(
            *[ctypes.cast(callback, ctypes.c_void_p) for callback in callbacks]
        )
        pointer = ctypes.c_void_p(ctypes.addressof(table))
        self.made.append((callbacks, table, pointer))
        return ctypes.addressof(pointer)

    def Release(self):
        return 0

    def Show(self, owner):
        self.owner = owner
        # Only once, so that a window shown from it does not do it again.
        action, self.while_open = self.while_open, lambda: None
        action()
        return self.closed_with if self.closed_with is not None else self.result

    def SetFileTypes(self, count, specs):
        self.types = [(specs[i].name, specs[i].spec) for i in range(count)]
        return 0

    def SetOptions(self, options):
        self.options = options
        return 0

    def GetOptions(self, options):
        options[0] = self.default_options
        return 0

    def SetTitle(self, title):
        self.title = title
        return 0

    def SetOkButtonLabel(self, label):
        self.ok_label = label
        return 0

    def GetResult(self, item):
        item[0] = self.item
        return 0

    def Close(self, result):
        self.closed_with = result
        return 0

    def SetClientGuid(self, guid):
        self.client = uuid.UUID(bytes_le=bytes(guid.contents))
        return 0

    def ClearClientData(self):
        return 0

    def GetDisplayName(self, kind, text):
        self.kind = kind
        data = ctypes.create_unicode_buffer(self.path)
        text[0] = ole32.CoTaskMemAlloc(ctypes.sizeof(data))
        ctypes.memmove(text[0], data, ctypes.sizeof(data))
        self.allocated.append(text[0])
        return 0


@pytest.fixture
def fake(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(file_dialog, "_create", lambda: ctypes.c_void_p(fake.dialog))
    return fake


TYPES = [("程序或快捷方式", "*.exe;*.lnk")]


def choose(dialog=None, owner=0x1234):
    return (dialog or FileDialog()).choose(owner, "选择绘画软件", "添加", TYPES)


def test_chosen_file_is_returned(fake):
    assert choose() == fake.path
    assert fake.owner == 0x1234
    assert fake.title == "选择绘画软件"
    assert fake.ok_label == "添加"
    assert fake.types == TYPES
    assert fake.kind == SIGDN_FILESYSPATH


def test_folder_is_chosen_if_there_are_no_types(fake):
    fake.path = "D:\\My copies"
    dialog = FileDialog()
    assert dialog.choose(0x1234, "Folder for the copies", "Choose", []) == fake.path
    assert fake.owner == 0x1234
    assert fake.title == "Folder for the copies"
    assert fake.ok_label == "Choose"
    assert fake.kind == SIGDN_FILESYSPATH
    # No kinds of files, which the window would then show to choose from.
    assert ("dialog", "SetFileTypes") not in fake.calls
    assert len(fake.calls) == 12
    assert PICK_FOLDERS == 0x20
    assert fake.options == (
        DEFAULT_OPTIONS
        | DONT_ADD_TO_RECENT
        | NO_DEREFERENCE_LINKS
        | FORCE_FILE_SYSTEM
        | FILE_MUST_EXIST
        | PICK_FOLDERS
    )


def test_methods_are_called_in_this_order(fake):
    choose()
    assert fake.calls == [
        ("dialog", "SetClientGuid"),
        ("dialog", "ClearClientData"),
        ("dialog", "GetOptions"),
        ("dialog", "SetOptions"),
        ("dialog", "SetTitle"),
        ("dialog", "SetOkButtonLabel"),
        ("dialog", "SetFileTypes"),
        ("dialog", "Show"),
        ("dialog", "ClearClientData"),
        ("dialog", "GetResult"),
        ("item", "GetDisplayName"),
        ("item", "Release"),
        ("dialog", "Release"),
    ]


@pytest.mark.parametrize("default", [DEFAULT_OPTIONS, 0])
def test_what_windows_remembers_is_kept_apart_and_cleared(fake, default):
    fake.default_options = default
    choose()
    assert fake.client == CLIENT
    assert fake.client.version == 4
    # Not added to the recent files, shortcuts not followed, only real files
    # that exist. What Windows has set stays.
    assert fake.options == (
        default
        | DONT_ADD_TO_RECENT
        | NO_DEREFERENCE_LINKS
        | FORCE_FILE_SYSTEM
        | FILE_MUST_EXIST
    )
    assert (
        DONT_ADD_TO_RECENT,
        NO_DEREFERENCE_LINKS,
        FORCE_FILE_SYSTEM,
        FILE_MUST_EXIST,
    ) == (0x2000000, 0x100000, 0x40, 0x1000)


def test_choosing_works_even_if_windows_does_not_clear(fake):
    # As Windows did before the first window was shown.
    fake.ClearClientData = lambda: E_FAIL
    fake.dialog = fake.make("dialog", DIALOG)
    assert choose() == fake.path
    assert fake.calls.count(("dialog", "ClearClientData")) == 2
    fake.calls.clear()
    fake.result = CANCELLED
    assert choose() is None
    assert fake.calls[-2:] == [("dialog", "ClearClientData"), ("dialog", "Release")]


def test_cancelled_returns_none(fake):
    fake.result = CANCELLED
    assert CANCELLED == 0x800704C7 - (1 << 32)
    assert choose() is None
    assert ("dialog", "GetResult") not in fake.calls
    assert fake.calls[-2:] == [("dialog", "ClearClientData"), ("dialog", "Release")]


def test_failure_raises_but_nothing_is_left_open(fake):
    fake.result = E_FAIL
    dialog = FileDialog()
    with pytest.raises(OSError) as error:
        choose(dialog)
    assert error.value.winerror == E_FAIL
    assert fake.calls[-2:] == [("dialog", "ClearClientData"), ("dialog", "Release")]
    # It can be shown again.
    fake.result = 0
    assert choose(dialog) == fake.path


def test_failure_of_any_method_releases_the_window(fake):
    fake.SetTitle = None
    fake.dialog = fake.make("dialog", DIALOG)
    with pytest.raises(OSError):
        choose()
    assert fake.calls[-1] == ("dialog", "Release")
    assert ("dialog", "Show") not in fake.calls


def test_failure_after_it_was_shown_releases_both(fake):
    fake.GetDisplayName = None
    fake.item = fake.make("item", ITEM)
    with pytest.raises(OSError):
        choose()
    assert fake.calls[-3:] == [
        ("item", "GetDisplayName"),
        ("item", "Release"),
        ("dialog", "Release"),
    ]


def test_slot_can_close_it_while_it_is_open(fake):
    dialog = FileDialog()
    fake.while_open = dialog.close
    assert choose(dialog) is None
    assert fake.closed_with == CANCELLED
    assert ("dialog", "GetResult") not in fake.calls


def test_closing_without_a_window_does_nothing(fake):
    dialog = FileDialog()
    dialog.close()
    choose(dialog)
    dialog.close()
    assert ("dialog", "Close") not in fake.calls


def test_only_one_window_at_a_time(fake):
    dialog = FileDialog()
    inner = []
    fake.while_open = lambda: inner.append(choose(dialog))
    assert choose(dialog) == fake.path
    assert inner == [None]
    assert fake.calls.count(("dialog", "Show")) == 1
    # Another one does not count.
    fake.while_open = lambda: inner.append(choose())
    assert choose(dialog) == fake.path
    assert inner == [None, fake.path]


def test_com_is_left_as_it_was(fake):
    """Each CoInitializeEx needs its CoUninitialize, even if it failed after."""
    answers = []

    def run():
        try:
            choose()
        except OSError:
            pass
        # In a new thread COM was not used before, so it starts again.
        answers.append(ole32.CoInitializeEx(None, 0x2))
        ole32.CoUninitialize()

    for result in (0, E_FAIL):
        fake.result = result
        thread = threading.Thread(target=run)
        thread.start()
        thread.join()
    assert answers == [0, 0]


RPC_E_CHANGED_MODE = 0x80010106 - (1 << 32)
S_FALSE = 1


def in_new_thread(function):
    """Return what it returns, in a thread in which COM was not used before."""
    results = []

    def run():
        try:
            results.append((function(), None))
        except BaseException as error:
            results.append((None, error))

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    ((result, error),) = results
    if error is not None:
        raise error
    return result


def test_com_that_was_started_before_stays_started(fake):
    """As on the main thread of GoDraw, where Qt calls OleInitialize."""

    def run():
        assert ole32.CoInitializeEx(None, 0x2) == 0
        try:
            path = choose()
            # Still started once, by the one before.
            again = ole32.CoInitializeEx(None, 0x2)
            ole32.CoUninitialize()
        finally:
            ole32.CoUninitialize()
        return path, again

    assert in_new_thread(run) == (fake.path, S_FALSE)


def test_com_started_in_another_mode_is_left_alone(fake):
    """The window needs a single thread, so it cannot be shown in this one."""

    def run():
        assert ole32.CoInitializeEx(None, 0x0) == 0
        try:
            with pytest.raises(OSError) as error:
                choose()
            # Not stopped by it, so still started once.
            again = ole32.CoInitializeEx(None, 0x0)
            ole32.CoUninitialize()
        finally:
            ole32.CoUninitialize()
        return error.value.winerror, again

    assert in_new_thread(run) == (RPC_E_CHANGED_MODE, S_FALSE)
    assert fake.calls == []


def test_text_from_windows_is_freed(fake, monkeypatch):
    freed = []
    real = file_dialog._ole32.CoTaskMemFree

    def free(text):
        freed.append(text.value)
        real(text)

    monkeypatch.setattr(file_dialog._ole32, "CoTaskMemFree", free)
    assert choose() == fake.path
    assert len(fake.allocated) == 1
    assert freed == fake.allocated
    # Nothing was given, so nothing is freed.
    fake.result = CANCELLED
    assert choose() is None
    assert len(freed) == 1


def test_class_is_the_open_window_of_windows():
    # Only read, to check the constant against Windows itself.
    name = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, "CLSID\\{%s}" % uuid.UUID(
        bytes_le=file_dialog._CLSID
    ))
    assert name == "File Open Dialog"
