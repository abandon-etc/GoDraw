"""Blurs what is behind a window. Windows does this itself, so it is cheap."""

import ctypes
from ctypes import wintypes

_WCA_ACCENT_POLICY = 19
_ACCENT_DISABLED = 0
_ACCENT_ENABLE_BLURBEHIND = 3
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_DEFAULT = 0
_DWMWCP_ROUND = 2


class _AccentPolicy(ctypes.Structure):
    _fields_ = [
        ("state", ctypes.c_int),
        ("flags", ctypes.c_int),
        ("color", ctypes.c_uint),
        ("animation", ctypes.c_int),
    ]


class _AttributeData(ctypes.Structure):
    _fields_ = [
        ("attribute", ctypes.c_int),
        ("data", ctypes.c_void_p),
        ("size", ctypes.c_size_t),
    ]


def set_blur(window_id: int, enabled: bool) -> bool:
    """Return whether this worked. If not, the window just stays translucent.

    The strength of the blur is fixed by Windows.
    """
    # This function is not documented, so it may be missing one day. The
    # documented backdrops are opaque while the window is not active.
    set_attribute = getattr(ctypes.windll.user32, "SetWindowCompositionAttribute", None)
    if set_attribute is None:
        return False
    policy = _AccentPolicy(_ACCENT_ENABLE_BLURBEHIND if enabled else _ACCENT_DISABLED)
    data = _AttributeData(
        _WCA_ACCENT_POLICY, ctypes.addressof(policy), ctypes.sizeof(policy)
    )
    window = wintypes.HWND(window_id)
    if not set_attribute(window, ctypes.byref(data)):
        return False
    # The blur fills the whole window, so Windows has to round the corners.
    # Windows 10 cannot do this, so the corners stay square there.
    corners = ctypes.c_int(_DWMWCP_ROUND if enabled else _DWMWCP_DEFAULT)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(
        window,
        _DWMWA_WINDOW_CORNER_PREFERENCE,
        ctypes.byref(corners),
        ctypes.sizeof(corners),
    )
    return True
