"""The list of programs for drawing, for automatic timing (F1)."""

import json
import unicodedata
from collections.abc import Iterable
from pathlib import PureWindowsPath

from godraw.shortcuts import target_name

# Only programs for drawing, whose file names have a reliable source.
DEFAULT_PROGRAMS = (
    "CLIPStudioPaint.exe",
    "Photoshop.exe",
    "sai2.exe",
    "krita.exe",
)
MAX_PROGRAMS = 100
# The longest file name of Windows.
MAX_LENGTH = 255
# Shortcuts are much smaller. A larger file is not read.
MAX_SHORTCUT = 1 << 20


def is_program(name: object) -> bool:
    """Return whether this is only the file name of a program, without a folder."""
    return (
        isinstance(name, str)
        and name[-4:].lower() == ".exe"
        and bool(name[:-4].strip())
        and len(name) <= MAX_LENGTH
        # Windows does not allow the first ones. The others cannot be shown.
        and not any(
            char in '<>:"/\\|?*' or unicodedata.category(char) in ("Cc", "Cs")
            for char in name
        )
    )


def program_name(path: str) -> str | None:
    """Return the file name of the program at this path, or that it starts.

    A program is not even read. Of a shortcut, only its own bytes are read.
    """
    name: str | None = PureWindowsPath(path).name
    if name.lower().endswith(".lnk"):
        try:
            with open(path, "rb") as file:
                data = file.read(MAX_SHORTCUT + 1)
        except OSError:
            return None
        name = target_name(data) if len(data) <= MAX_SHORTCUT else None
    return name if is_program(name) else None


def load_programs(text: object) -> tuple[str, ...]:
    """Return the valid programs in the text, or none if it cannot be used.

    These are never the default ones, because the user may have removed them.
    """
    try:
        names = json.loads(text)
    # Text with too many levels causes a RecursionError.
    except (TypeError, ValueError, RecursionError):
        return ()
    programs = {}
    for name in names if isinstance(names, list) else ():
        if is_program(name):
            # Windows ignores the case.
            programs.setdefault(name.lower(), name)
    return tuple(programs.values())[:MAX_PROGRAMS]


def dump_programs(programs: Iterable[str]) -> str:
    programs = tuple(programs)
    text = json.dumps(programs)
    # Otherwise, some of them would be missing after a restart.
    if load_programs(text) != programs:
        raise ValueError("These programs are invalid.")
    return text
