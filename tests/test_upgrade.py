"""Opening files of format 1, where a session had one record per day."""

import sqlite3
import subprocess
import sys

import pytest
from sessions import DAMAGED, START, Clock

from godraw import records
from godraw.records import DamagedUnfinishedError, RecordStore, Unfinished
from godraw.session import Session

# Exactly what older versions created, so never change this. The line breaks
# before the semicolons are also saved.
FORMAT_1 = """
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
    UNIQUE (session_id, day)
) STRICT
;
CREATE TABLE unfinished (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    ended_at INTEGER NOT NULL CHECK (ended_at > started_at)
) STRICT
;
PRAGMA user_version = 1;
"""
SEGMENTS = ((START + 5000, START + 9000), (START, START + 1000))
# With gaps between the IDs, and text that is not valid UTF-8.
ROWS = f"""
INSERT INTO records VALUES
    (1, 'a', 'manual', '', '', '2026-11-28', 1000, 2000, 1000),
    (2, 'a', 'manual', '', '', '2026-11-29', 2000, 4000, 500),
    (5, 'b', 'auto', 'A', 'x''', '2026-11-29', -5, 3, 9007199254740993),
    (9, CAST(x'ff' AS TEXT), 'manual', CAST(x'fe' AS TEXT), '', '', 0, 1, 1);
INSERT INTO unfinished VALUES
    (3, 'c', {SEGMENTS[0][0]}, {SEGMENTS[0][1]}),
    (7, 'c', {SEGMENTS[1][0]}, {SEGMENTS[1][1]});
"""


def create(path):
    connection = sqlite3.connect(path)
    connection.executescript(FORMAT_1 + ROWS)
    connection.close()
    return path


@pytest.fixture
def path(tmp_path):
    return create(tmp_path / "records.db")


def query(path, sql):
    """Use a separate connection, so only saved data is seen. Text is bytes."""
    connection = sqlite3.connect(path)
    connection.text_factory = bytes
    try:
        with connection:
            return connection.execute(sql).fetchall()
    finally:
        connection.close()


def damage(path, sql):
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute(sql)
    connection.commit()
    connection.close()


def unfinished(path, table="unfinished"):
    columns = "id, session_id, started_at, ended_at"
    return query(path, f"SELECT {columns} FROM {table} ORDER BY id")


def content(path):
    """Return everything that format 1 can save."""
    columns = (
        "id, session_id, source, category, step, day, started_at, ended_at, duration_ms"
    )
    return query(path, f"SELECT {columns} FROM records ORDER BY id"), unfinished(path)


def structure(path):
    """Return the version and all tables and indexes, without spaces."""
    rows = query(
        path,
        "SELECT type, name, tbl_name, coalesce(sql, '') FROM sqlite_schema "
        "ORDER BY name",
    )
    tables = [(*names, b"".join(sql.split())) for *names, sql in rows]
    return query(path, "PRAGMA user_version"), tables


def test_upgrade_keeps_everything(path):
    before = content(path)
    assert [len(rows) for rows in before] == [4, 2]
    store = RecordStore(path)
    assert content(path) == before
    segments = tuple((*times, "", "") for times in SEGMENTS)
    assert store.load_unfinished() == Unfinished("c", segments)
    store.close()
    assert query(path, "PRAGMA user_version") == [(2,)]
    assert query(path, "PRAGMA integrity_check") == [(b"ok",)]


def test_all_records_of_an_upgraded_file_can_be_read(path):
    before = content(path)
    store = RecordStore(path)
    try:
        found = store.load_records()
    finally:
        store.close()
    # The latest first. The one with invalid text and without a day is last,
    # and does not hide the others.
    assert [(r.id, r.session_id, r.source, r.category, r.step, r.day) for r in found] == [
        (2, "a", "manual", "", "", "2026-11-29"),
        (5, "b", "auto", "A", "x'", "2026-11-29"),
        (1, "a", "manual", "", "", "2026-11-28"),
        (9, "�", "manual", "�", "", ""),
    ]
    assert [(r.started_at, r.ended_at, r.duration_ms) for r in found] == [
        (2000, 4000, 500),
        (-5, 3, 9007199254740993),
        (1000, 2000, 1000),
        (0, 1, 1),
    ]
    assert content(path) == before


def test_upgraded_and_new_files_have_the_same_tables(path, tmp_path):
    new = tmp_path / "new.db"
    RecordStore(path).close()
    RecordStore(new).close()
    assert structure(path) == structure(new)
    for sql in (
        "PRAGMA table_info(records)",
        "PRAGMA table_info(unfinished)",
        "PRAGMA index_list(records)",
        "PRAGMA index_info(sqlite_autoindex_records_1)",
    ):
        assert query(path, sql) == query(new, sql) != []


def test_file_is_only_upgraded_once(path):
    RecordStore(path).close()
    upgraded = path.read_bytes()
    RecordStore(path).close()
    assert path.read_bytes() == upgraded


def test_time_from_before_the_upgrade_can_be_continued_and_finished(path):
    clock = Clock()
    session = Session(RecordStore(path), clock)
    assert session.timer.elapsed_ms() == 5000
    assert session.timer.label == ("", "")
    session.set_label("A", "x")
    session.start()
    clock.run(300)
    assert session.finish()
    session.close()
    assert session.save_error is None
    columns = "category, step, sum(duration_ms)"
    sql = f"SELECT {columns} FROM records WHERE session_id = 'c' GROUP BY 1, 2"
    assert query(path, sql) == [(b"", b"", 5000), (b"A", b"x", 300)]
    assert unfinished(path) == []


@pytest.mark.parametrize("values", DAMAGED)
def test_damaged_unfinished_time_can_still_be_kept_aside(path, values):
    query(path, "DELETE FROM unfinished")
    columns = "session_id, started_at, ended_at"
    damage(path, f"INSERT INTO unfinished ({columns}) VALUES {values}")
    before = content(path)
    store = RecordStore(path)
    assert content(path) == before
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_1"):
        store.load_unfinished()
    assert unfinished(path, "unfinished_damaged_1") == before[1]

    # The same connection still rejects invalid time.
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        store.save_unfinished("new", [(5, 5, "", "")])
    assert store.load_unfinished() is None
    store.save_unfinished("new", [(5, 6, "A", "x")])
    assert store.load_unfinished() == Unfinished("new", ((5, 6, "A", "x"),))
    store.close()
    assert content(path)[0] == before[0]


@pytest.mark.parametrize(
    "change", ["ended_at = started_at", "duration_ms = 0", "source = 'other'"]
)
def test_invalid_record_stops_the_upgrade_and_nothing_changes(path, change):
    # GoDraw never saves one, but must not remove or change it either.
    damage(path, f"UPDATE records SET {change} WHERE id = 5")
    unchanged = path.read_bytes()
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        RecordStore(path)
    assert path.read_bytes() == unchanged

    query(path, "DELETE FROM records WHERE id = 5")
    before = content(path)
    RecordStore(path).close()
    assert content(path) == before


def test_failed_upgrade_changes_nothing_and_can_be_repeated(tmp_path, monkeypatch):
    upgrade = records.UPGRADES[1]
    for position in range(len(upgrade) + 1):
        path = create(tmp_path / f"{position}.db")
        before, unchanged = content(path), path.read_bytes()
        with monkeypatch.context() as patch:
            failing = (*upgrade[:position], "broken", *upgrade[position:])
            patch.setitem(records.UPGRADES, 1, failing)
            with pytest.raises(sqlite3.OperationalError, match="broken"):
                RecordStore(path)
        assert path.read_bytes() == unchanged
        RecordStore(path).close()
        assert query(path, "PRAGMA user_version") == [(2,)]
        assert content(path) == before


def test_upgrade_changes_nothing_if_another_program_is_still_reading(
    path, monkeypatch
):
    before, unchanged = content(path), path.read_bytes()
    reader = sqlite3.connect(path)
    reader.execute("BEGIN")
    reader.execute("SELECT id FROM records").fetchall()
    statements = []

    def connect(path):
        connection = real_connect(path, timeout=0)
        connection.set_trace_callback(statements.append)
        return connection

    real_connect = sqlite3.connect
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", connect)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            RecordStore(path)
    # Everything else was already done.
    assert statements[-2:] == ["COMMIT", "ROLLBACK"]
    reader.close()
    assert path.read_bytes() == unchanged
    RecordStore(path).close()
    assert query(path, "PRAGMA user_version") == [(2,)]
    assert content(path) == before


# Ends the process without any cleanup right before the given statement.
CRASH = """
import faulthandler, os, sqlite3, sys
from pathlib import Path
faulthandler.dump_traceback_later(30, exit=True)
from godraw.records import RecordStore

left = int(sys.argv[2])

def trace(statement):
    global left
    left -= 1
    if left == 0:
        os.kill(os.getpid(), 9)

def connect(path):
    connection = real_connect(path)
    connection.set_trace_callback(trace)
    return connection

real_connect, sqlite3.connect = sqlite3.connect, connect
RecordStore(Path(sys.argv[1]))
print("done", flush=True)
os.kill(os.getpid(), 9)
"""


def test_a_crash_at_any_point_upgrades_everything_or_nothing(path, tmp_path):
    before, old = content(path), structure(path)
    RecordStore(path).close()
    new = structure(path)
    found = []
    output = ""
    while not output:
        crashed = create(tmp_path / f"{len(found)}.db")
        result = subprocess.run(
            [sys.executable, "-c", CRASH, str(crashed), str(len(found) + 1)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = result.stdout
        assert (result.returncode, result.stderr) == (9, "")
        assert content(crashed) == before
        found.append(structure(crashed))
        RecordStore(crashed).close()
        assert (structure(crashed), content(crashed)) == (new, before)
    # It is only upgraded at the end, when everything is saved together.
    upgraded = found.index(new)
    assert upgraded > len(records.UPGRADES[1])
    assert found == [old] * upgraded + [new] * (len(found) - upgraded)
