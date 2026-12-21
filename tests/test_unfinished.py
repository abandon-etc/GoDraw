"""Unfinished time: saving, restoring, finishing, and only opening it once."""

import errno
import json
import msvcrt
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime

import pytest
from sessions import DAMAGED

from godraw.file_lock import AlreadyLockedError, FileLock
from godraw.records import (
    MAX_TIME_MS,
    DamagedUnfinishedError,
    RecordStore,
    Source,
    Unfinished,
    UnfinishedConflictError,
    new_session_id,
)
from godraw.timer import State, Timer

MINUTE = 60_000
DAY = 24 * 60 * MINUTE
START = round(datetime(2026, 11, 28, 10, tzinfo=UTC).timestamp() * 1000)
LABEL = ("A", "B")
FIRST = (START, START + 10 * MINUTE, *LABEL)
SECOND = (START + 20 * MINUTE, START + 25 * MINUTE, *LABEL)
# The system time was set back, so this starts before the others.
EARLIER = (START - 60 * MINUTE, START - 59 * MINUTE, *LABEL)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "records.db"


@pytest.fixture
def store(path):
    store = RecordStore(path)
    yield store
    store.close()


def query(path, sql, *values):
    """Use a separate connection, so only saved data is seen."""
    connection = sqlite3.connect(path)
    try:
        with connection:
            return connection.execute(sql, values).fetchall()
    finally:
        connection.close()


def records(path):
    return query(path, "SELECT session_id, duration_ms FROM records ORDER BY id")


def finish(store, session_id, segments):
    return store.add_session(
        Source.MANUAL, segments, UTC, session_id=session_id
    )


def test_there_is_no_unfinished_time_at_first(store):
    assert store.load_unfinished() is None


def test_unfinished_time_is_restored_exactly_and_is_not_a_record(store, path):
    session = new_session_id()
    segments = (FIRST, SECOND, EARLIER)
    store.save_unfinished(session, segments)
    store.close()

    again = RecordStore(path)
    assert again.load_unfinished() == Unfinished(session, segments)
    # Loading it does not remove it.
    assert again.load_unfinished() == Unfinished(session, segments)
    again.close()
    assert records(path) == []


def test_every_segment_keeps_its_own_category_and_step(store):
    text = "'); DROP TABLE unfinished; --\u7ed8\u753b\U0001f3a8"
    labels = [("A", "x"), ("", "x"), ("A", ""), ("", ""), ("x", "A"), (text, text)]
    segments = tuple((time, time + 1, *label) for time, label in enumerate(labels))
    store.save_unfinished("a", segments)
    assert store.load_unfinished() == Unfinished("a", segments)


def test_saving_again_replaces_the_unfinished_time(store):
    store.save_unfinished("a", [FIRST, SECOND])
    store.save_unfinished("a", [EARLIER])
    assert store.load_unfinished() == Unfinished("a", (EARLIER,))


def test_saving_no_time_removes_the_unfinished_time(store):
    store.save_unfinished("a", [FIRST])
    store.save_unfinished("a", [])
    assert store.load_unfinished() is None
    store.save_unfinished("b", [SECOND])
    assert store.load_unfinished() == Unfinished("b", (SECOND,))


@pytest.mark.parametrize("segments", [[], [SECOND]])
def test_unfinished_time_of_another_session_is_never_replaced(store, segments):
    store.save_unfinished("a", [FIRST])
    with pytest.raises(UnfinishedConflictError):
        store.save_unfinished("b", segments)
    assert store.load_unfinished() == Unfinished("a", (FIRST,))


def test_failed_save_keeps_the_previous_unfinished_time(store, path):
    store.save_unfinished("a", [FIRST])
    query(
        path,
        "CREATE TRIGGER fail BEFORE INSERT ON unfinished "
        f"WHEN NEW.started_at = {SECOND[0]} "
        "BEGIN SELECT RAISE(ABORT, 'disk problem'); END",
    )
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.save_unfinished("a", [FIRST, SECOND])
    assert store.load_unfinished() == Unfinished("a", (FIRST,))
    query(path, "DROP TRIGGER fail")
    store.save_unfinished("a", [FIRST, SECOND])
    assert store.load_unfinished() == Unfinished("a", (FIRST, SECOND))


def test_finishing_saves_the_record_and_removes_the_unfinished_time(store, path):
    store.save_unfinished("a", [FIRST])
    assert finish(store, "a", [FIRST, SECOND]) == "a"
    assert records(path) == [("a", 15 * MINUTE)]
    assert store.load_unfinished() is None


@pytest.mark.parametrize("table", ["records", "unfinished"])
def test_failed_finish_changes_nothing_and_can_be_repeated(store, path, table):
    # Part of it may have been saved before.
    finish(store, "a", [SECOND])
    store.save_unfinished("a", [FIRST])
    change = "INSERT" if table == "records" else "DELETE"
    query(
        path,
        f"CREATE TRIGGER fail BEFORE {change} ON {table} "
        "BEGIN SELECT RAISE(ABORT, 'disk problem'); END",
    )
    with pytest.raises(sqlite3.Error, match="disk problem"):
        finish(store, "a", [FIRST])
    assert records(path) == [("a", 5 * MINUTE)]
    assert store.load_unfinished() == Unfinished("a", (FIRST,))
    query(path, "DROP TRIGGER fail")
    finish(store, "a", [FIRST])
    assert records(path) == [("a", 10 * MINUTE)]
    assert store.load_unfinished() is None


def test_finishing_a_session_again_replaces_its_record(store, path):
    # It may have been saved even though an error was reported. The user can
    # then continue, so the latest time is the right one.
    finish(store, "other", [FIRST])
    finish(store, "a", [FIRST, (START + DAY, START + DAY + MINUTE, *LABEL)])
    assert len(records(path)) == 3
    store.save_unfinished("a", [SECOND])
    finish(store, "a", [SECOND])
    assert records(path) == [("other", 10 * MINUTE), ("a", 5 * MINUTE)]
    assert store.load_unfinished() is None


def test_finishing_again_removes_labels_that_are_no_longer_used(store, path):
    finish(store, "other", [(0, 1, "A", "x")])
    finish(store, "a", [(0, 1, "A", "x"), (1, 3, "B", ""), (3, 6, "", "")])
    finish(store, "a", [(0, 9, "B", "")])
    columns = "session_id, category, step, duration_ms"
    assert query(path, f"SELECT {columns} FROM records ORDER BY id") == [
        ("other", "A", "x", 1),
        ("a", "B", "", 9),
    ]


def test_rejected_session_changes_nothing(store, path):
    finish(store, "a", [FIRST])
    store.save_unfinished("a", [SECOND])
    with pytest.raises(ValueError):
        finish(store, "a", [])
    assert records(path) == [("a", 10 * MINUTE)]
    assert store.load_unfinished() == Unfinished("a", (SECOND,))


def test_other_sessions_do_not_affect_the_unfinished_time(store, path):
    store.save_unfinished("a", [FIRST])
    other = store.add_session(Source.AUTO, [SECOND], UTC)
    assert other != "a"
    assert records(path) == [(other, 5 * MINUTE)]
    assert store.load_unfinished() == Unfinished("a", (FIRST,))


def test_any_session_id_is_used_as_it_is(store, path):
    store.save_unfinished("", [FIRST])
    assert finish(store, "", [FIRST]) == ""
    assert records(path) == [("", 10 * MINUTE)]
    assert store.load_unfinished() is None


def test_new_session_ids_are_different():
    assert len({new_session_id() for _ in range(100)}) == 100


INSERT = "INSERT INTO unfinished (session_id, started_at, ended_at) VALUES "


@pytest.mark.parametrize("values", DAMAGED)
def test_damaged_unfinished_time_is_kept_aside(store, path, values):
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute(INSERT + values)
    connection.commit()
    connection.close()
    columns = "SELECT id, hex(session_id), started_at, ended_at FROM "
    damaged = query(path, columns + "unfinished")

    # It is not replaced before it was loaded.
    with pytest.raises(UnfinishedConflictError):
        store.save_unfinished("new", [FIRST])
    assert query(path, columns + "unfinished") == damaged

    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_1"):
        store.load_unfinished()
    assert query(path, columns + "unfinished_damaged_1") == damaged

    # Everything works again, also after a restart.
    assert store.load_unfinished() is None
    store.save_unfinished("new", [FIRST])
    store.close()
    again = RecordStore(path)
    assert again.load_unfinished() == Unfinished("new", (FIRST,))

    # More damage does not replace what was kept before.
    query(path, INSERT + "('other', 0, 1)")
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_2"):
        again.load_unfinished()
    again.close()
    assert query(path, columns + "unfinished_damaged_1") == damaged
    assert len(query(path, columns + "unfinished_damaged_2")) == 2
    assert records(path) == []


@pytest.mark.parametrize("column", ["category", "step"])
def test_time_with_an_unreadable_label_is_kept_aside(store, path, column):
    store.save_unfinished("a", [FIRST, SECOND])
    query(
        path,
        f"UPDATE unfinished SET {column} = CAST(x'ff' AS TEXT) "
        f"WHERE started_at = {SECOND[0]}",
    )
    columns = "SELECT session_id, started_at, hex(category), hex(step) FROM "
    damaged = query(path, columns + "unfinished")
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_1"):
        store.load_unfinished()
    assert query(path, columns + "unfinished_damaged_1") == damaged
    assert store.load_unfinished() is None


def test_damaged_time_never_uses_a_table_name_that_is_taken(store, path):
    damage = INSERT + "('a', 0, 1), ('b', 1, 2)"
    for table in ("unfinished_damaged_1", "unfinished_damaged_2"):
        query(path, damage)
        with pytest.raises(DamagedUnfinishedError, match=table):
            store.load_unfinished()
    kept = query(path, "SELECT * FROM unfinished_damaged_2")
    assert len(kept) == 2

    # The user may remove some after looking at them. GoDraw never does.
    query(path, "DROP TABLE unfinished_damaged_1")
    query(path, damage)
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_1"):
        store.load_unfinished()
    # Now both names are taken again.
    query(path, damage)
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_3"):
        store.load_unfinished()
    assert query(path, "SELECT * FROM unfinished_damaged_2") == kept
    store.save_unfinished("new", [FIRST])
    assert store.load_unfinished() == Unfinished("new", (FIRST,))


def test_table_names_are_compared_like_sqlite_does(store, path):
    # SQLite ignores upper and lower case.
    query(path, "CREATE TABLE Unfinished_Damaged_1 (note TEXT)")
    query(path, INSERT + "('a', 0, 1), ('b', 1, 2)")
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_2"):
        store.load_unfinished()
    assert query(path, "SELECT * FROM unfinished_damaged_1") == []
    assert store.load_unfinished() is None


def test_damaged_time_is_moved_completely_or_not_at_all(store, path, monkeypatch):
    query(path, INSERT + "('a', 0, 1), ('b', 1, 2)")
    with monkeypatch.context() as patch:
        patch.setattr("godraw.records.UNFINISHED_SCHEMA", "broken")
        with pytest.raises(sqlite3.OperationalError, match="broken"):
            store.load_unfinished()
    assert len(query(path, "SELECT * FROM unfinished")) == 2
    with pytest.raises(DamagedUnfinishedError, match="unfinished_damaged_1"):
        store.load_unfinished()
    assert len(query(path, "SELECT * FROM unfinished_damaged_1")) == 2
    assert store.load_unfinished() is None


def test_damaged_time_stays_in_place_if_it_cannot_be_kept_aside(store, path):
    query(path, INSERT + "('a', 0, 1), ('b', 1, 2)")
    reader = sqlite3.connect(path)
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM unfinished").fetchall()
    store._db.execute("PRAGMA busy_timeout = 0")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        store.load_unfinished()
    reader.close()
    assert len(query(path, "SELECT * FROM unfinished")) == 2
    with pytest.raises(DamagedUnfinishedError):
        store.load_unfinished()


def test_the_latest_valid_time_is_accepted(store):
    first = (0, 1, *LABEL)
    segment = (MAX_TIME_MS - 2, MAX_TIME_MS - 1, *LABEL)
    store.save_unfinished("a", [first, segment])
    assert store.load_unfinished() == Unfinished("a", (first, segment))
    finish(store, "a", [segment])


def test_database_rejects_invalid_unfinished_time(store, path):
    for values in ["('a', 1, 1)", "('a', 1, 'x')", "(NULL, 0, 1)"]:
        with pytest.raises(sqlite3.IntegrityError):
            query(path, INSERT + values)
    for label in [(None, ""), ("", None)]:
        with pytest.raises(sqlite3.IntegrityError):
            store.save_unfinished("a", [(0, 1, *label)])


def test_records_can_only_be_opened_once_at_a_time(store, path):
    store.save_unfinished("a", [FIRST])
    before = path.read_bytes()
    with pytest.raises(AlreadyLockedError):
        RecordStore(path)
    assert path.read_bytes() == before
    store.close()
    store.close()
    again = RecordStore(path)
    # Closing the first one again does not unlock the second one.
    store.close()
    with pytest.raises(AlreadyLockedError):
        RecordStore(path)
    again.close()


def test_records_are_unlocked_if_they_cannot_be_opened(path):
    path.write_bytes(b"not a database" * 100)
    # Keep the errors, because they keep the failed stores alive. Otherwise,
    # Python would close their files, which also unlocks them.
    errors = []
    for _ in range(2):
        with pytest.raises(sqlite3.DatabaseError) as error:
            RecordStore(path)
        errors.append(error)
    path.unlink()
    RecordStore(path).close()


def test_other_problems_are_not_reported_as_already_locked(tmp_path):
    with pytest.raises(OSError) as error:
        FileLock(tmp_path)  # A folder cannot be opened as a file.
    assert not isinstance(error.value, AlreadyLockedError)


def test_other_locking_problems_are_reported_and_close_the_file(
    tmp_path, monkeypatch
):
    def fail(*args):
        raise OSError(errno.EINVAL, "broken")

    path = tmp_path / "lock"
    monkeypatch.setattr(msvcrt, "locking", fail)
    with pytest.raises(OSError, match="broken") as error:
        FileLock(path)
    path.unlink()  # Fails on Windows if the file was left open.
    del error


def test_lock_waits_briefly_for_windows_to_release_it(tmp_path, monkeypatch):
    # After a crash, Windows may take a moment to release the lock.
    path = tmp_path / "lock"
    first = FileLock(path)
    monkeypatch.setattr("godraw.file_lock.sleep", lambda _: first.release())
    second = FileLock(path)
    second.release()


def test_existing_content_of_the_lock_file_does_not_matter(tmp_path):
    path = tmp_path / "lock"
    first = FileLock(path)
    with path.open("r+b") as file:
        file.seek(10)  # Writing to the locked part would fail.
        file.write(b"text")
    with pytest.raises(AlreadyLockedError):
        FileLock(path)
    first.release()
    FileLock(path).release()
    assert path.read_bytes() == bytes(10) + b"text"


# The tests below use real processes. They always end by themselves, so a
# problem cannot leave them running.
SETUP = """
import faulthandler, json, os, sqlite3, sys, time
from pathlib import Path
faulthandler.dump_traceback_later(30, exit=True)
from godraw.file_lock import AlreadyLockedError
from godraw.records import RecordStore, Source
from godraw.timer import Timer
path = Path(sys.argv[1])
"""


def kill(process):
    if process.poll() is None:
        # The venv launcher starts a child process, so stop the whole tree.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True
        )
    process.wait(timeout=10)


@pytest.fixture
def start():
    processes = []

    def start(script, *args):
        process = subprocess.Popen(
            [sys.executable, "-c", SETUP + script, *map(str, args)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        processes.append(process)
        return process

    yield start
    for process in processes:
        kill(process)
        process.stdin.close()
        process.stdout.close()


RUNNING = """
store = RecordStore(path)
timer = Timer(no_label=("", ""))
timer.start()
time.sleep(0.1)
segments = timer.snapshot()
store.save_unfinished("a", segments)
print(json.dumps(segments), flush=True)
sys.stdin.read()
"""


def test_time_of_a_killed_process_is_restored_and_saved_once(start, path):
    process = start(RUNNING, path)
    segments = tuple(map(tuple, json.loads(process.stdout.readline())))
    assert len(segments) == 1
    with pytest.raises(AlreadyLockedError):
        RecordStore(path)

    kill(process)
    time.sleep(0.2)  # The time until it is opened again is not counted.
    store = RecordStore(path)
    unfinished = store.load_unfinished()
    assert unfinished == Unfinished("a", segments)
    total = segments[0][1] - segments[0][0]
    timer = Timer(segments=unfinished.segments)
    assert timer.state == State.PAUSED
    assert timer.elapsed_ms() == total
    assert timer.finish(lambda saved: finish(store, unfinished.session_id, saved))
    assert store.load_unfinished() is None
    store.close()
    assert sum(duration for _, duration in records(path)) == total
    assert {session for session, _ in records(path)} == {"a"}


OPEN_TOGETHER = """
print("ready", flush=True)
sys.stdin.readline()
try:
    store = RecordStore(path)
except AlreadyLockedError:
    print("refused", flush=True)
else:
    print("opened", flush=True)
sys.stdin.read()
"""


def test_only_one_of_several_processes_opens_the_records(start, path):
    processes = [start(OPEN_TOGETHER, path) for _ in range(4)]
    for process in processes:
        assert process.stdout.readline() == "ready\n"
    for process in processes:
        process.stdin.write("go\n")
        process.stdin.flush()
    answers = [process.stdout.readline() for process in processes]
    assert sorted(answers) == ["opened\n"] + ["refused\n"] * 3


# Ends the process without any cleanup right before the given statement.
CRASH = """
statements = []

def trace(statement):
    statements.append(statement)
    if armed and len(statements) == int(sys.argv[2]):
        os.kill(os.getpid(), 9)

def connect(*args):
    connection = real_connect(*args)
    connection.set_trace_callback(trace)
    return connection

armed = False
real_connect, sqlite3.connect = sqlite3.connect, connect
store = RecordStore(path)
statements.clear()
armed = True
{action}
print(json.dumps(statements), flush=True)
os.kill(os.getpid(), 9)
"""
TWO_DAYS = [FIRST, (START + DAY, START + DAY + MINUTE, "C", "")]
SAVE = f'store.save_unfinished("a", {TWO_DAYS})'
FINISH = f'store.add_session(Source.MANUAL, {TWO_DAYS}, session_id="a")'


@pytest.mark.parametrize("saved_before", [False, True])
@pytest.mark.parametrize("action", [SAVE, FINISH])
def test_a_crash_at_any_point_neither_loses_nor_repeats_time(
    start, tmp_path, action, saved_before
):
    script = CRASH.format(action=action)
    old = Unfinished("a", (FIRST,))
    old_records = [("a", 5 * MINUTE)] if saved_before else []
    crashes = 0
    while True:
        path = tmp_path / str(crashes) / "records.db"
        store = RecordStore(path)
        if saved_before:
            finish(store, "a", [SECOND])
        store.save_unfinished(*old)
        store.close()
        process = start(script, path, crashes + 1)
        output, _ = process.communicate(timeout=20)
        assert process.returncode == 9

        store = RecordStore(path)
        unfinished = store.load_unfinished()
        store.close()
        saved = records(path)
        if output:
            break
        assert (unfinished, saved) == (old, old_records)
        crashes += 1

    # This time, it crashed after everything was done.
    statements = json.loads(output)
    assert len(statements) == crashes
    assert statements[-1] == "COMMIT"
    if action == SAVE:
        assert unfinished == Unfinished("a", tuple(TWO_DAYS))
        assert saved == old_records
    else:
        assert unfinished is None
        assert sum(duration for _, duration in saved) == 11 * MINUTE
        assert {session for session, _ in saved} == {"a"}
