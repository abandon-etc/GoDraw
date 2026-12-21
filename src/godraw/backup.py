"""Copies of the records and the settings, one for each day."""

import shutil
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from godraw.records import RecordStore

if TYPE_CHECKING:
    from godraw.session import Session
    from godraw.settings import Settings

# How many days have a copy, before the oldest is removed.
KEPT = 30
# What a copy consists of, and what SQLite leaves if it cannot finish one. The
# records are first, so that a copy stays whole if they cannot be removed.
FILES = "records.db", "records.db-journal", "settings.ini"


def back_up(store: RecordStore, settings: Path, folder: Path, day: date) -> Path | None:
    """Copy the records and the file of the settings into a folder for this
    day, and return it. Nothing happens if the day already has one.

    After that, only the copies of the latest days are kept. One that cannot
    be removed now, such as one that another program has open, stays until a
    later day. Nothing else in the folder is ever removed or changed, because
    the user can choose it.

    Raises OSError or sqlite3.Error if copying fails. The folder then has no
    copy for this day, and no older one was removed.
    """
    target = folder / day.isoformat()
    if target.exists():
        return None
    # Only named like a copy once it is complete.
    part = folder / (target.name + ".part")
    _remove(part)
    part.mkdir(parents=True, exist_ok=True)
    try:
        store.copy_to(part / "records.db")
        if settings.exists():
            shutil.copyfile(settings, part / "settings.ini")
        part.rename(target)
    except BaseException:
        _remove(part)
        raise
    # Never the one of this day, even if there are copies of later days,
    # which a clock that was ahead once has left.
    others = [copy for copy in copies(folder) if copy != target]
    for old in others[: max(0, len(others) - KEPT + 1)]:
        _remove(old)
    return target


def copies(folder: Path) -> list[Path]:
    """Return the copies in a folder, with the latest day last."""
    if not folder.is_dir():
        return []
    return sorted(
        path
        for path in folder.iterdir()
        if _is_day(path.name) and (path / "records.db").is_file()
    )


def _is_day(name: str) -> bool:
    try:
        # Not the other ways of writing a day that Python also reads.
        return date.fromisoformat(name).isoformat() == name
    except ValueError:
        return False


def _remove(copy: Path) -> None:
    """Remove a copy if that is possible, but nothing that was not put into
    it here.
    """
    try:
        for name in FILES:
            (copy / name).unlink(missing_ok=True)
        copy.rmdir()
    except OSError:
        # It is not there, one of its files is in use, or the user keeps
        # something else in it.
        pass


class Backups:
    """Where the copies go, and how the last one went.

    They go into a folder next to the records, unless the user chose another
    one. The copies that a folder has stay there when another one is used.
    """

    def __init__(self, session: "Session", settings: "Settings", data: Path):
        self._session = session
        self._settings = settings
        # The folder with the records and the settings.
        self._data = data

    @property
    def folder(self) -> Path:
        return self._settings.backup_folder or self._data / "backups"

    @property
    def chosen(self) -> bool:
        """Whether the user chose the folder."""
        return self._settings.backup_folder is not None

    @property
    def failed(self) -> bool:
        """Whether the last try made no copy."""
        return self._session.backup_error is not None

    @property
    def day(self) -> date | None:
        """The day of the copy that the last try made or found, if it worked."""
        return self._session.backup_day

    def back_up(self) -> None:
        """Make the copy of today, if the folder has none, see Session."""
        self._session.back_up(self._data / "settings.ini", self.folder)

    def warn(self) -> bool:
        """Return whether to tell the user now that the last copy failed.
        That is once a day, however often the app is started, unless the
        settings could not be read."""
        if not self.failed:
            return False
        try:
            day = self._session.calendar_day().isoformat()
        except OSError:
            # The time of the system is no day, which is also why it failed.
            return True
        if self._settings.backup_warned == day:
            return False
        # Saving a setting also saves the others. If they could not be read,
        # they are not the user's: automatic timing would be off from then
        # on. So this may be told again on the same day.
        if self._settings.readable:
            self._settings.backup_warned = day
        return True

    def choose(self, folder: Path | None) -> None:
        """Use this folder from now on, or the one next to the records, and
        make the copy of today there at once, so that the user sees whether
        that works."""
        self._settings.backup_folder = folder
        # Now, so that the copy has the choice too.
        self._settings.save()
        self.back_up()
