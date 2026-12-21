"""Exporting all saved records into a new file: a table that spreadsheet
programs open, or a copy of the file of the records."""

import csv
import os
import tempfile
from datetime import date
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QDateTime

from godraw.records import Record, RecordStore
from godraw.strings import STRINGS

# The columns of the table, in this order.
COLUMNS = (
    "export.day",
    "export.start",
    "export.end",
    "export.minutes",
    "export.category",
    "export.step",
    "export.source",
)
# Spreadsheet programs run a cell that starts like this as a formula. Some
# languages of Windows also take the full-width = + - and @ for them.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")


class Kind(StrEnum):
    """What is exported, named by the extension of its file."""

    TABLE = "csv"
    FILE = "db"


def export(store: RecordStore, folder: Path, kind: Kind, day: date) -> Path:
    """Write everything that is saved now into a new file in the folder, and
    return it. Its name has the day, and it never replaces a file.

    The table has the records with the oldest first. The time that is not
    finished yet is not in it, like in the list of the records.

    Raises OSError or sqlite3.Error if that fails, and then leaves no file.
    The folder is not made if it is not there.
    """
    handle, name = tempfile.mkstemp(".part", "GoDraw-", folder)
    os.close(handle)
    part = Path(name)
    try:
        if kind is Kind.TABLE:
            _write_table(store, part)
        else:
            store.copy_to(part)
        return _rename(part, folder, STRINGS["export.file_name"].format(day=day), kind)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _write_table(store: RecordStore, path: Path) -> None:
    records = store.load_records()
    # With the mark, Excel reads it as UTF-8.
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([STRINGS[name] for name in COLUMNS])
        for record in reversed(records):
            writer.writerow(_row(record))


def _row(record: Record) -> list[str]:
    start, end = (
        # Any time of a damaged file can be written like this.
        QDateTime.fromMSecsSinceEpoch(ms).toString("HH:mm:ss")
        for ms in (record.started_at, record.ended_at)
    )
    # Like in the app, if nothing was selected.
    nothing = not (record.category or record.step)
    category = STRINGS["records.nothing"] if nothing else record.category
    return [
        _text(record.day),
        start,
        end,
        f"{record.duration_ms / 60_000:.2f}",
        _text(category),
        _text(record.step),
        STRINGS[f"records.{record.source.value}"],
    ]


def _text(text: str) -> str:
    """Return text that the user wrote, or that a damaged file has, so that it
    is shown as it is."""
    return "'" + text if text.startswith(FORMULA_STARTS) else text


def _rename(part: Path, folder: Path, stem: str, kind: Kind) -> Path:
    """Give the file the first name with this stem that no file has."""
    number = 1
    while True:
        suffix = "" if number == 1 else f" ({number})"
        target = folder / f"{stem}{suffix}.{kind.value}"
        number += 1
        try:
            # On Windows, unlike replace(), it fails if there is a file.
            part.rename(target)
        except FileExistsError:
            continue
        return target
