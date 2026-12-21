"""The window of Windows for choosing a program to add (F1).

Only the path of the chosen file is returned. A shortcut is returned as it is,
not what it points to, so Windows does not look for its target. GoDraw's
choices are kept apart from other programs', and are cleared again, so that
Windows remembers as little of them as it can.
"""

import contextlib
import ctypes
import uuid
from collections.abc import Sequence
from ctypes import wintypes

# FileOpenDialog and IFileOpenDialog, as Windows stores them.
_CLSID = uuid.UUID("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7").bytes_le
_IID = uuid.UUID("D57C7288-D4AD-4768-BE02-9D969532D960").bytes_le
# GoDraw's own, so that what Windows remembers of its choices can be cleared.
CLIENT = uuid.UUID("24FF1238-269E-4DE8-985B-5F3752F9D937")
_CLSCTX_INPROC_SERVER = 0x1
_COINIT_APARTMENTTHREADED = 0x2
PICK_FOLDERS = 0x20
FORCE_FILE_SYSTEM = 0x40
# Set by Windows already, but nothing else would do.
FILE_MUST_EXIST = 0x1000
NO_DEREFERENCE_LINKS = 0x100000
DONT_ADD_TO_RECENT = 0x2000000
_SIGDN_FILESYSPATH = 0x80058000
# HRESULT_FROM_WIN32(ERROR_CANCELLED), as Show returns it.
CANCELLED = 0x800704C7 - (1 << 32)


class _FilterSpec(ctypes.Structure):
    _fields_ = [("name", wintypes.LPCWSTR), ("spec", wintypes.LPCWSTR)]


_ole32 = ctypes.WinDLL("ole32")
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
_ole32.CoInitializeEx.restype = ctypes.HRESULT
_ole32.CoUninitialize.restype = None
_ole32.CoCreateInstance.argtypes = [
    ctypes.c_char_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_void_p),
]
_ole32.CoCreateInstance.restype = ctypes.HRESULT
_ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
_ole32.CoTaskMemFree.restype = None


def _method(index, *argtypes, restype=ctypes.HRESULT):
    """Return a caller of this method of a COM object, whose first argument is it."""
    return ctypes.WINFUNCTYPE(restype, *argtypes)(index, f"method {index}")


# In the order of IUnknown, IModalWindow and IFileDialog.
_release = _method(2, restype=wintypes.ULONG)
_show = _method(3, wintypes.HWND)
_set_file_types = _method(4, wintypes.UINT, ctypes.POINTER(_FilterSpec))
_set_options = _method(9, wintypes.DWORD)
_get_options = _method(10, ctypes.POINTER(wintypes.DWORD))
_set_title = _method(17, wintypes.LPCWSTR)
_set_ok_button_label = _method(18, wintypes.LPCWSTR)
_get_result = _method(20, ctypes.POINTER(ctypes.c_void_p))
_close = _method(23, ctypes.c_long)
_set_client_guid = _method(24, ctypes.c_char_p)
_clear_client_data = _method(25)
# Of IShellItem.
_get_display_name = _method(5, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))


def _create() -> ctypes.c_void_p:
    dialog = ctypes.c_void_p()
    _ole32.CoCreateInstance(
        _CLSID, None, _CLSCTX_INPROC_SERVER, _IID, ctypes.byref(dialog)
    )
    return dialog


class FileDialog:
    """Shows one window at a time, and can close it from a slot."""

    def __init__(self) -> None:
        self._dialog: ctypes.c_void_p | None = None

    def choose(
        self, owner: int, title: str, ok_label: str, types: Sequence[tuple[str, str]]
    ) -> str | None:
        """Return the path of the chosen file, or None if the user cancelled.

        The types are names and patterns such as "*.exe;*.lnk". Without any,
        a folder is chosen instead of a file. The window is
        modal to the owner, and runs its own event loop, so slots are called
        while it is open. Then this returns None at once. Raises OSError if
        Windows cannot show it.
        """
        if self._dialog is not None:
            return None
        _ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        try:
            dialog = _create()
            self._dialog = dialog
            try:
                return _choose(dialog, owner, title, ok_label, types)
            finally:
                self._dialog = None
                _release(dialog)
        finally:
            _ole32.CoUninitialize()

    @property
    def shown(self) -> bool:
        """Whether the window is open, and what opened it still waits."""
        return self._dialog is not None

    def close(self) -> None:
        """Close the window if it is open, as if the user had cancelled it."""
        if self._dialog is not None:
            _close(self._dialog, CANCELLED)


def _choose(dialog, owner, title, ok_label, types) -> str | None:
    # Microsoft asks for this right after the window was made.
    _set_client_guid(dialog, CLIENT.bytes_le)
    # Not where GoDraw last chose a file.
    _forget(dialog)
    options = wintypes.DWORD()
    _get_options(dialog, ctypes.byref(options))
    _set_options(
        dialog,
        options.value
        | FORCE_FILE_SYSTEM
        | FILE_MUST_EXIST
        | NO_DEREFERENCE_LINKS
        | DONT_ADD_TO_RECENT
        | (0 if types else PICK_FOLDERS),
    )
    _set_title(dialog, title)
    _set_ok_button_label(dialog, ok_label)
    if types:
        _set_file_types(dialog, len(types), (_FilterSpec * len(types))(*types))
    try:
        _show(dialog, owner)
    except OSError as error:
        if error.winerror == CANCELLED:
            return None
        raise
    finally:
        _forget(dialog)
    return _path(dialog)


def _forget(dialog) -> None:
    """Clear what Windows remembered of GoDraw's choices, such as the folder.

    Windows can refuse. It did before the first window was shown. It is not
    needed for choosing a file, so that is ignored.
    """
    with contextlib.suppress(OSError):
        _clear_client_data(dialog)


def _path(dialog) -> str:
    item = ctypes.c_void_p()
    _get_result(dialog, ctypes.byref(item))
    try:
        text = ctypes.c_void_p()
        _get_display_name(item, _SIGDN_FILESYSPATH, ctypes.byref(text))
        try:
            return ctypes.wstring_at(text.value)
        finally:
            _ole32.CoTaskMemFree(text)
    finally:
        _release(item)
