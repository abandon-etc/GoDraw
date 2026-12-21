"""Saved drawing time, shared by manual (F8) and automatic (F1) recording."""

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

from godraw.days import day_of, day_start
from godraw.file_lock import FileLock

SCHEMA_VERSION = 2
# One row per session, local day, category and step. Times are milliseconds
# since the epoch, and duration_ms leaves out pauses. The rows of a session
# share session_id, so it can still be counted or deleted as one. If nothing
# was selected, category and step are empty.
#
# Nothing limits duration_ms to the time between started_at and ended_at: they
# can disagree if the system clock is set back, and saving must still work.
SCHEMA = """
CREATE TABLE records (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('manual', 'auto')),
    category TEXT NOT NULL,
    step TEXT NOT NULL,
    day TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    ended_at INTEGER NOT NULL CHECK (ended_at > started_at),
    duration_ms INTEGER NOT NULL CHECK (duration_ms > 0),
    UNIQUE (session_id, day, category, step)
) STRICT
"""
# The segments of the manual session that was neither finished nor reset, in
# order. This is only for continuing it, and not part of any statistics.
UNFINISHED_SCHEMA = """
CREATE TABLE unfinished (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    ended_at INTEGER NOT NULL CHECK (ended_at > started_at),
    category TEXT NOT NULL DEFAULT '',
    step TEXT NOT NULL DEFAULT ''
) STRICT
"""
# The columns of records, without the ID.
COLUMNS = "session_id, source, category, step, day, started_at, ended_at, duration_ms"
# Those with text, in this order.
TEXT_COLUMNS = "session_id", "source", "category", "step", "day"
# What changes each older format into the current one, where 0 is a new file.
# If it fails, the file does not change and cannot be opened. It also fails if
# a record is invalid, so that no record is ever removed or changed.
UPGRADES = {
    0: (SCHEMA, UNFINISHED_SCHEMA),
    1: (
        "ALTER TABLE records RENAME TO records_1",
        SCHEMA,
        f"INSERT INTO records (id, {COLUMNS}) SELECT id, {COLUMNS} FROM records_1",
        "DROP TABLE records_1",
        # Adding a column also checks the existing rows. Do not stop if they are
        # invalid, because load_unfinished() can still keep them aside.
        "PRAGMA ignore_check_constraints = ON",
        "ALTER TABLE unfinished ADD COLUMN category TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE unfinished ADD COLUMN step TEXT NOT NULL DEFAULT ''",
        "PRAGMA ignore_check_constraints = OFF",
    ),
}
# The year 3000. Windows cannot convert much later times to local dates.
MAX_TIME_MS = 32_503_680_000_000
# How long to wait for other programs that use the file, once it is open.
BUSY_TIMEOUT_MS = 100

# The start, end, category and step.
type Segment = tuple[int, int, str, str]


class Source(StrEnum):
    MANUAL = "manual"
    AUTO = "auto"


class Unfinished(NamedTuple):
    session_id: str
    segments: tuple[Segment, ...]


class Record(NamedTuple):
    """What was saved for one day, category and step of a session."""

    id: int
    session_id: str
    source: Source
    category: str
    step: str
    day: str
    started_at: int
    ended_at: int
    duration_ms: int


class UnfinishedConflictError(RuntimeError):
    """There is unfinished time of another session, which was not replaced."""


class NewerVersionError(RuntimeError):
    """The file was saved by a newer version of GoDraw."""


class DamagedUnfinishedError(RuntimeError):
    """The unfinished time was invalid, and was kept in a separate table."""


class RecordChangedError(RuntimeError):
    """The record is not in the file any more as it was read."""


class RecordConflictError(RuntimeError):
    """Another record of the session has that day, category and step."""


def new_session_id() -> str:
    return uuid4().hex


def local_ms(day: date, at: time, tz: tzinfo | None = None) -> int:
    """Return a time of a day as milliseconds since the epoch.

    Uses the system time zone by default. With fold=0, a time that daylight
    saving repeats is the first one. Raises ValueError for a time that it
    skips, which the day does not have.
    """
    moment = datetime.combine(day, at, tz)
    seconds = moment.timestamp()
    back = datetime.fromtimestamp(seconds, tz)
    if back.replace(tzinfo=None) != moment.replace(tzinfo=None):
        raise ValueError("The day does not have this time.")
    return round(seconds * 1000)


def days_of_time(
    start: int, duration: int, tz: tzinfo | None = None
) -> list[tuple[date, int, int]]:
    """Return the local days of a time that the user gave for a record, from
    start for duration milliseconds, each with its part of that time, see
    split_by_day().

    Raises ValueError if it is not a valid time. Uses the system time zone by
    default.
    """
    end = start + duration
    if not 0 <= start < end < MAX_TIME_MS:
        raise ValueError("The time is not valid.")
    return split_by_day(start, end, tz)


def split_by_day(
    start: int, end: int, tz: tzinfo | None = None, hour: int | None = None
) -> list[tuple[date, int, int]]:
    """Split a time span where each local day begins into (day, start, end),
    see day_of(). Days begin at the hour, or else the one that is used now.

    Uses the system time zone by default. Returns nothing if end is not after
    start, which can happen if the system clock is set back.
    """
    hour = day_start() if hour is None else hour
    parts = []
    while start < end:
        day = day_of(start, tz, hour)
        part_end = end
        # Daylight saving can repeat the hour (fold=1) or skip it. Only a later
        # time can end this part, so start always moves forward. If the hour
        # is skipped, one of the two times is still on the same day.
        for fold in (0, 1):
            begins = datetime.combine(
                day + timedelta(days=1), time(hour, fold=fold), tz
            )
            boundary = round(begins.timestamp() * 1000)
            if start < boundary < part_end and day_of(boundary, tz, hour) > day:
                part_end = boundary
        parts.append((day, start, part_end))
        start = part_end
    return parts


class RecordStore:
    """The saved records and unfinished time.

    Only one store can open a file at a time, even across processes. Otherwise,
    two instances could both continue the same unfinished time. Others raise
    AlreadyLockedError until the store is closed or its process ends.
    """

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = FileLock(path.with_name(path.name + ".lock"))
        try:
            self._db = sqlite3.connect(path)
            try:
                self._prepare()
                # From now on, do not block the interface for long.
                self._db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            except BaseException:
                self._db.close()
                raise
        except BaseException:
            self._lock.release()
            raise

    def _prepare(self) -> None:
        with self._db:
            # Other programs can still use the file, so lock it first.
            self._db.execute("BEGIN IMMEDIATE")
            (version,) = self._db.execute("PRAGMA user_version").fetchone()
            if version > SCHEMA_VERSION:
                raise NewerVersionError(
                    f"The records were saved by a newer version of GoDraw "
                    f"(format {version}, expected up to {SCHEMA_VERSION})."
                )
            if version in UPGRADES:
                for statement in UPGRADES[version]:
                    self._db.execute(statement)
                self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def add_session(
        self,
        source: Source,
        segments: Iterable[Segment],
        tz: tzinfo | None = None,
        *,
        session_id: str | None = None,
        hour: int | None = None,
    ) -> str:
        """Save a session and return its ID. It is split where days begin at
        the hour, or else at the one that is used now, see split_by_day().

        Segments are the times between pauses or changes of the category or
        step. Either all of the session is saved and its unfinished time is
        removed, or an exception is raised and nothing changes.

        An error can be reported even though the session was saved. To try
        again without saving it twice, use the same session_id. This replaces
        everything that was saved for it, so never use it for another session.
        By default, the session gets a new one.
        """
        records: dict[tuple[str, str, date], tuple[int, int, int]] = {}
        for segment_start, segment_end, category, step in segments:
            for day, start, end in split_by_day(
                segment_start, segment_end, tz, hour
            ):
                key = category, step, day
                first, last, duration = records.get(key, (start, end, 0))
                records[key] = (
                    min(first, start),
                    max(last, end),
                    duration + end - start,
                )
        if not records:
            raise ValueError("The session has no time to save.")

        session_id = new_session_id() if session_id is None else session_id
        with self._db:
            self._db.execute("DELETE FROM records WHERE session_id = ?", (session_id,))
            self._db.execute(
                "DELETE FROM unfinished WHERE session_id = ?", (session_id,)
            )
            self._db.executemany(
                f"INSERT INTO records ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (session_id, source.value, category, step, day.isoformat(), *times)
                    for (category, step, day), times in records.items()
                ],
            )
        return session_id

    def delete_session(self, session_id: str) -> None:
        """Remove all records of a session. If this raises an exception, nothing
        changes, but it can also be reported after the records were removed.
        """
        with self._db:
            self._db.execute("DELETE FROM records WHERE session_id = ?", (session_id,))

    def save_unfinished(self, session_id: str, segments: Iterable[Segment]) -> None:
        """Replace the unfinished time of a session. Without any, remove it.

        If this raises an exception, nothing changes. Unfinished time of other
        sessions is never replaced. This raises UnfinishedConflictError
        instead, for example if it was not loaded first.
        """
        with self._db:
            self._db.execute(
                "DELETE FROM unfinished WHERE session_id = ?", (session_id,)
            )
            if self._db.execute("SELECT 1 FROM unfinished").fetchone():
                raise UnfinishedConflictError("Another session is unfinished.")
            self._db.executemany(
                "INSERT INTO unfinished "
                "(session_id, started_at, ended_at, category, step) "
                "VALUES (?, ?, ?, ?, ?)",
                [(session_id, *segment) for segment in segments],
            )

    def load_unfinished(self) -> Unfinished | None:
        """Return the unfinished time, if any, without removing it.

        If it is invalid, this moves it to a separate table, so nothing is lost
        and new time can be saved, and then raises DamagedUnfinishedError.
        After any other exception, nothing has changed.
        """
        # As bytes, because text that is not valid UTF-8 cannot be read.
        rows = self._db.execute(
            "SELECT CAST(session_id AS BLOB), started_at, ended_at, "
            "CAST(category AS BLOB), CAST(step AS BLOB) FROM unfinished ORDER BY id"
        ).fetchall()
        if not rows:
            return None
        try:
            # Also raises ValueError if there is more than one session.
            (session_id,) = {row[0].decode() for row in rows}
            segments = tuple(
                (start, end, category.decode(), step.decode())
                for _, start, end, category, step in rows
            )
            if not all(0 <= start < end < MAX_TIME_MS for start, end, *_ in segments):
                raise ValueError("invalid time")
        except ValueError as error:
            table = self._keep_damaged_unfinished()
            raise DamagedUnfinishedError(
                f"The unfinished time was invalid and was moved to {table}."
            ) from error
        return Unfinished(session_id, segments)

    def load_times(self, first_day: str, last_day: str) -> dict[str, dict[str, int]]:
        """Return the saved time of each session on each of these days."""
        rows = self._db.execute(
            "SELECT session_id, day, sum(duration_ms) FROM records "
            "WHERE day BETWEEN ? AND ? GROUP BY session_id, day",
            (first_day, last_day),
        ).fetchall()
        times: dict[str, dict[str, int]] = {}
        for session_id, day, duration in rows:
            times.setdefault(session_id, {})[day] = duration
        return times

    def load_day_times(self, first_day: str, last_day: str) -> dict[str, int]:
        """Return the saved time of each of these days that has any."""
        # As bytes, like in _records(). Days are compared as text.
        rows = self._db.execute(
            "SELECT CAST(day AS BLOB), sum(duration_ms) FROM records "
            "WHERE day BETWEEN ? AND ? GROUP BY day",
            (first_day, last_day),
        )
        times: dict[str, int] = {}
        for day, time in rows:
            key = day.decode(errors="replace")
            # Texts that are not valid can be read as the same one.
            times[key] = times.get(key, 0) + time
        return times

    def load_sums(
        self, days: tuple[str, str] | None = None
    ) -> dict[tuple[str, str], int]:
        """Return the saved time of each category and step, from the first
        to the last of these days, or of all days."""
        # As bytes, like in _records(). Days are compared as text.
        rows = self._db.execute(
            "SELECT CAST(category AS BLOB), CAST(step AS BLOB), sum(duration_ms) "
            "FROM records WHERE ? OR day BETWEEN ? AND ? GROUP BY category, step",
            (days is None, *(days or ("", ""))),
        )
        sums: dict[tuple[str, str], int] = {}
        for category, step, time in rows:
            key = category.decode(errors="replace"), step.decode(errors="replace")
            # Texts that are not valid can be read as the same one.
            sums[key] = sums.get(key, 0) + time
        return sums

    def load_records(self, limit: int | None = None) -> list[Record]:
        """Return the saved records, or only this many, with the latest first."""
        return self._records(
            # For SQLite, a negative limit is none.
            "ORDER BY day DESC, started_at DESC, id DESC LIMIT ?",
            (-1 if limit is None else limit,),
        )

    def change_record(self, record: Record, category: str, step: str) -> None:
        """Save another category and step for a record, empty for none.

        If its session already has a record with them on that day, the two
        become one: this record gets the time of both, and the other one is
        removed. So the time and the number of sessions stay the same.

        Either all of this is saved, or an exception is raised and nothing
        changes. That is RecordChangedError if the file has no record any
        more with this number, session, day, category and step. Its times
        can be different, because its session can have been saved again with
        more time since it was read. Only those of the file are used.

        add_session() with the ID of its session replaces the record, without
        this change. So only use it for sessions that are never saved again.
        """
        new = _new_texts(record, category, step)
        if new == [None, None]:
            return
        with self._db:
            self._begin_change(record)
            self._change_texts(record, new)

    def change_records(
        self, records: list[Record], category: str | None, step: str | None
    ) -> None:
        """Save another category and step for each of these records, like
        change_record() does for one. None keeps each record's own. One that
        becomes one with an earlier of them already has them, so it is left
        as it is.

        Either all of this is saved, or an exception is raised and nothing
        changes. That is RecordChangedError if the file does not have one of
        them, see change_record().
        """
        if not records:
            return
        with self._db:
            self._begin_change(*records)
            for record in records:
                self._change_texts(record, _new_texts(record, category, step))

    def _change_texts(self, record: Record, new: list[str | None]) -> None:
        """Do what change_record() says after _begin_change()."""
        if new != [None, None]:
            other = self._db.execute(
                "SELECT other.id, other.started_at, other.ended_at, other.duration_ms "
                "FROM records AS this JOIN records AS other USING (session_id, day) "
                "WHERE this.id = ? AND other.id != this.id "
                "AND other.category = coalesce(?, this.category) "
                "AND other.step = coalesce(?, this.step)",
                (record.id, *new),
            ).fetchone()
            if other:
                identifier, *times = other
                # First, because no two records can have the same texts.
                self._db.execute("DELETE FROM records WHERE id = ?", (identifier,))
                self._db.execute(
                    "UPDATE records SET started_at = min(started_at, ?), "
                    "ended_at = max(ended_at, ?), duration_ms = duration_ms + ? "
                    "WHERE id = ?",
                    (*times, record.id),
                )
            self._db.execute(
                "UPDATE records SET category = coalesce(?, category), "
                "step = coalesce(?, step) WHERE id = ?",
                (*new, record.id),
            )

    def edit_record(
        self,
        record: Record,
        category: str,
        step: str,
        start: int | None,
        duration: int | None,
        tz: tzinfo | None = None,
    ) -> None:
        """Save the category, step, start and duration that the user gave for
        a record. The start decides the day, and the end is start + duration.
        A start or duration that is None is the one that the file has then,
        which can be later than what was read, see change_record().

        With the start and duration of the file, this is change_record(), so
        the times of the file stay. Otherwise, days_of_time() says what is
        not valid. If the time ends after its day, the record keeps the part
        of that day, and its session gets a new record with the same texts for
        each later day, like a session that is saved. No record ever becomes
        one with another, because that would change the time that was given:
        if the session already has one with the category and step for one of
        these days, this raises RecordConflictError.

        Either all of this is saved, or an exception is raised and nothing
        changes, like for change_record(). Only use it for sessions that are
        never saved again, like there.
        """
        new = _new_texts(record, category, step)
        with self._db:
            (found,) = self._begin_change(record)
            start = found.started_at if start is None else start
            duration = found.duration_ms if duration is None else duration
            if (start, duration) == (found.started_at, found.duration_ms):
                self._change_texts(record, new)
                return
            parts = [
                (day.isoformat(), first, last, last - first)
                for day, first, last in days_of_time(start, duration, tz)
            ]
            for day, *_ in parts:
                if self._db.execute(
                    "SELECT 1 FROM records AS this JOIN records AS other "
                    "USING (session_id) WHERE this.id = ? AND other.id != this.id "
                    "AND other.day = ? "
                    "AND other.category = coalesce(?, this.category) "
                    "AND other.step = coalesce(?, this.step)",
                    (record.id, day, *new),
                ).fetchone():
                    raise RecordConflictError("The session has such a record that day.")
            self._db.execute(
                "UPDATE records SET category = coalesce(?, category), "
                "step = coalesce(?, step), day = ?, started_at = ?, ended_at = ?, "
                "duration_ms = ? WHERE id = ?",
                (*new, *parts[0], record.id),
            )
            # With the texts that it has now.
            self._db.executemany(
                f"INSERT INTO records ({COLUMNS}) SELECT session_id, source, "
                "category, step, ?, ?, ?, ? FROM records WHERE id = ?",
                [(*part, record.id) for part in parts[1:]],
            )

    def add_record(
        self,
        category: str,
        step: str,
        start: int,
        duration: int,
        tz: tzinfo | None = None,
    ) -> Record:
        """Save a manual session with this time, like edit_record() would
        give it to a record: one record, or one for each day if it ends after
        its day. Return the first record. If this raises an exception,
        nothing changes."""
        session_id, source = new_session_id(), Source.MANUAL
        records = [
            # The number is only known once it is saved.
            Record(
                0, session_id, source, category, step, day.isoformat(), first, last,
                last - first,
            )
            for day, first, last in days_of_time(start, duration, tz)
        ]
        with self._db:
            numbers = [
                self._db.execute(
                    f"INSERT INTO records ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (session_id, source.value, *record[3:]),
                ).lastrowid
                for record in records
            ]
        return records[0]._replace(id=numbers[0])

    def delete_record(self, record: Record) -> None:
        """Remove a record, and so its session if it has no other.

        Either it is removed, or an exception is raised and nothing changes.
        That is RecordChangedError like for change_record(). Like there, only
        use it for sessions that are never saved again: add_session() with
        the ID of its session would bring the record back.
        """
        with self._db:
            self._begin_change(record)
            self._db.execute("DELETE FROM records WHERE id = ?", (record.id,))

    def delete_records(self, records: list[Record]) -> None:
        """Remove these records, like delete_record() does for one.

        Either all are removed, or an exception is raised and nothing changes.
        That is RecordChangedError if the file does not have one of them.
        """
        if not records:
            return
        with self._db:
            self._begin_change(*records)
            self._db.executemany(
                "DELETE FROM records WHERE id = ?", [(record.id,) for record in records]
            )

    def _begin_change(self, *records: Record) -> list[Record]:
        """Start changing the file within `with self._db`, and return these
        records as the file has them, or raise RecordChangedError if it does
        not have one of them, see change_record()."""
        # Nothing else may write between reading and changing it.
        self._db.execute("BEGIN IMMEDIATE")
        found = []
        for record in records:
            same = self._records("WHERE id = ?", (record.id,))
            if [other[:6] for other in same] != [record[:6]]:
                raise RecordChangedError("The record is not what was read.")
            found += same
        return found

    def _records(self, rest: str, values: tuple) -> list[Record]:
        """Return the records that the rest of a query selects."""
        # An older file can contain text that is not valid. As bytes, it does
        # not stop the other records from being read.
        texts = ", ".join(f"CAST({name} AS BLOB)" for name in TEXT_COLUMNS)
        rows = self._db.execute(
            f"SELECT id, started_at, ended_at, duration_ms, {texts} FROM records "
            + rest,
            values,
        )
        records = []
        for identifier, start, end, duration, *texts in rows:
            session_id, source, category, step, day = (
                text.decode(errors="replace") for text in texts
            )
            try:
                source = Source(source)
            except ValueError as error:
                # The file does not accept it either. Like its other errors,
                # so that whoever lists the records can say so.
                raise sqlite3.DataError(str(error)) from error
            records.append(
                Record(
                    identifier, session_id, source, category, step, day, start, end, duration
                )
            )
        return records

    def _keep_damaged_unfinished(self) -> str:
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            # SQLite ignores the case of names. Earlier tables may have been
            # removed by hand, so counting them would not be enough.
            names = {
                name
                for (name,) in self._db.execute("SELECT lower(name) FROM sqlite_schema")
            }
            number = 1
            while f"unfinished_damaged_{number}" in names:
                number += 1
            table = f"unfinished_damaged_{number}"
            self._db.execute(f"ALTER TABLE unfinished RENAME TO {table}")
            self._db.execute(UNFINISHED_SCHEMA)
        return table

    @property
    def changes(self) -> int:
        """A number that is different after anything was written to the file."""
        return self._db.total_changes

    def copy_to(self, path: Path) -> None:
        """Write everything that is saved now into another file, which is
        closed again. What is saved later is not in it.
        """
        copy = sqlite3.connect(path)
        try:
            self._db.backup(copy)
        finally:
            copy.close()

    def close(self) -> None:
        self._db.close()
        self._lock.release()


def _new_texts(record: Record, category: str, step: str) -> list[str | None]:
    """Return the category and step for a record, or None for what stays as
    it was read, so that text that is not valid is kept as it is."""
    return [
        None if text == old else text
        for text, old in ((category, record.category), (step, record.step))
    ]
