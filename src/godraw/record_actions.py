"""Changing and deleting one saved record, for the page of records and for
the editor beside the floating window (F16, F18)."""

import sqlite3
from collections.abc import Callable

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from godraw.question import ask
from godraw.record_text import (
    day_text,
    format_time,
    source_text,
    times_text,
    title_text,
)
from godraw.records import (
    Record,
    RecordChangedError,
    RecordConflictError,
)
from godraw.session import UnsavedSessionError
from godraw.strings import STRINGS


def try_on_record(
    load: Callable[[int], list[Record]],
    limit: int,
    record: Record,
    action: Callable[[Record], object],
) -> tuple[Record, str]:
    """Do this with the record, or with the same one as it is now among this
    many of the latest records.

    Return that record, and what kept it from working, which has a title and
    a hint in the strings, or else an empty text.
    """
    try:
        try:
            action(record)
        except RecordChangedError:
            # Its session can have been saved again, with other numbers
            # for its records. Then it is still the only one like this.
            same = [r for r in load(limit) if r[1:6] == record[1:6]]
            if len(same) != 1:
                raise
            (record,) = same
            action(record)
    except RecordChangedError:
        return record, "changed"
    except UnsavedSessionError:
        return record, "unsaved"
    except RecordConflictError:
        return record, "conflict"
    except ValueError:
        return record, "invalid"
    except (OSError, sqlite3.Error):
        return record, "not_saved"
    return record, ""


def ask_to_delete(
    parent: QWidget,
    clicks: QObject,
    record: Record,
    ends_timing: bool,
    confirmed: Callable[[], object],
) -> None:
    """Ask above the parent before the record is deleted, and say so if that
    ends the automatic timing that is going on, see ask()."""
    key = "records.delete_text_auto" if ends_timing else "records.delete_text"
    ask(
        parent,
        clicks,
        STRINGS["records.delete_title"],
        STRINGS[key].format(
            day=day_text(record.day),
            times=times_text(record),
            title=title_text(record),
            source=source_text(record),
            duration=format_time(record.duration_ms),
        ),
        STRINGS["options.delete"],
        confirmed,
    )
