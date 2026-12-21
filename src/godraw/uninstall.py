"""Uninstalls GoDraw, and moves the records and the settings to the recycle
bin if the user wants that (F10)."""

import os
import subprocess
import winreg
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QFile

from godraw.file_lock import AlreadyLockedError, FileLock

# What tells GoDraw.exe to do only this. The uninstaller runs it like that
# (packaging/godraw.iss).
DISCARD = "--discard-records"
# Everything that GoDraw keeps in its folder, with the records first. The
# copies of the records can also be in a folder that the user chose, which
# stays.
DATA = "records.db", "records.db-journal", "settings.ini", "backups"
# Where Windows keeps a key for each program that this user installed.
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def find_uninstaller(executable: str, frozen: bool, registry=winreg) -> Path | None:
    """Return the uninstaller of this GoDraw, or None if it was not
    installed, such as one that runs from the source code.

    It is the one of the program that has GoDraw.exe as its icon. Another
    one beside GoDraw.exe can be that of another program, which the user
    installed into the same folder.
    """
    if not frozen:
        return None
    program = Path(executable)
    root, read = registry.HKEY_CURRENT_USER, registry.KEY_QUERY_VALUE
    access = read | registry.KEY_ENUMERATE_SUB_KEYS
    try:
        with registry.OpenKey(root, UNINSTALL_KEY, 0, access) as key:
            count = registry.QueryInfoKey(key)[0]
            names = [registry.EnumKey(key, index) for index in range(count)]
    except OSError:
        return None
    for name in names:
        try:
            with registry.OpenKey(root, rf"{UNINSTALL_KEY}\{name}", 0, read) as key:
                icon = registry.QueryValueEx(key, "DisplayIcon")[0]
                command = registry.QueryValueEx(key, "UninstallString")[0]
        except OSError:
            # Not every program has both.
            continue
        path = Path(str(command).strip('"'))
        # Paths are equal in other letters, too.
        if Path(str(icon)) == program and path.parent == program.parent:
            if path.match("unins*.exe") and path.is_file():
                return path
    return None


def start_uninstaller(path: Path, discards: bool) -> None:
    """Start it without the questions that GoDraw has asked already. It waits
    until GoDraw has ended. Raises OSError if it cannot be started."""
    records = "/records=discard" if discards else "/records=keep"
    # Not in the folder of the program, which could not be deleted then. And
    # the GoDraw that it runs is not a part of this one (PyInstaller).
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([path, "/SILENT", records], cwd=path.anchor, env=environment)


def recycle(path: Path) -> bool:
    """Move a file or a folder to the recycle bin. Return whether this
    worked: if it cannot go there, it stays where it is."""
    return QFile(str(path)).moveToTrash()


def discard(folder: Path, throw: Callable[[Path], bool] = recycle) -> bool:
    """Move what GoDraw keeps in this folder to the recycle bin, and remove
    the folder if nothing else is in it. Return whether all of it was moved.

    Nothing is moved if the records cannot be, like while another GoDraw
    uses them.
    """
    if not folder.exists():
        return True
    path = folder / "records.db.lock"
    try:
        lock = FileLock(path)
    except (AlreadyLockedError, OSError):
        return False
    moved = []
    try:
        for name in DATA:
            if (folder / name).exists():
                moved.append(throw(folder / name))
                if name == DATA[0] and not moved[0]:
                    return False
    finally:
        lock.release()
    try:
        path.unlink()
        folder.rmdir()
    except OSError:
        # Something else is in it, or another GoDraw has just started.
        pass
    return all(moved)


def main() -> int:
    """Do this for the user, and return 0 if it worked."""
    return 0 if discard(Path(os.environ["LOCALAPPDATA"]) / "GoDraw") else 1
