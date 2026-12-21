import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from godraw.days import use_day_start
from godraw.records import (
    MAX_TIME_MS,
    SCHEMA,
    SCHEMA_VERSION,
    UNFINISHED_SCHEMA,
    DamagedUnfinishedError,
    Record,
    RecordChangedError,
    RecordConflictError,
    RecordStore,
    Source,
    days_of_time,
    local_ms,
    split_by_day,
)

EAST8 = timezone(timedelta(hours=8))
NEW_YORK = ZoneInfo("America/New_York")
MINUTE = 60_000
HOUR = 60 * MINUTE


def ms(*args, tz=EAST8, fold=0):
    """Return a local time as milliseconds since the epoch."""
    return round(datetime(*args, tzinfo=tz, fold=fold).timestamp() * 1000)


def unlabeled(segments):
    return [(*segment, "", "") for segment in segments]


def durations(segments, tz=EAST8):
    parts = [part for segment in segments for part in split_by_day(*segment, tz)]
    return [(day, end - start) for day, start, end in parts]


def test_time_within_a_day_is_not_split():
    start, end = ms(2026, 11, 28, 10), ms(2026, 11, 28, 11, 30)
    assert split_by_day(start, end, EAST8) == [(date(2026, 11, 28), start, end)]


def test_time_is_split_at_local_midnight():
    start, end = ms(2026, 11, 28, 23, 30), ms(2026, 11, 29, 0, 45)
    midnight = ms(2026, 11, 29)
    assert split_by_day(start, end, EAST8) == [
        (date(2026, 11, 28), start, midnight),
        (date(2026, 11, 29), midnight, end),
    ]
    # The same time is within one day in UTC.
    assert len(split_by_day(start, end, UTC)) == 1


def test_time_is_split_across_weeks_months_and_years():
    # 2023-12-31 is a Sunday, so this also crosses into a new week.
    assert date(2023, 12, 31).isoweekday() == 7
    assert durations([(ms(2023, 12, 30, 22), ms(2024, 1, 1, 3))]) == [
        (date(2023, 12, 30), 2 * HOUR),
        (date(2023, 12, 31), 24 * HOUR),
        (date(2024, 1, 1), 3 * HOUR),
    ]


def test_midnight_belongs_to_the_new_day():
    midnight = ms(2026, 11, 29)
    assert durations([(midnight - 1, midnight)]) == [(date(2026, 11, 28), 1)]
    assert durations([(midnight, midnight + 1)]) == [(date(2026, 11, 29), 1)]
    assert durations([(midnight - 1, midnight + 1)]) == [
        (date(2026, 11, 28), 1),
        (date(2026, 11, 29), 1),
    ]


@pytest.mark.parametrize("length", [0, -1, -HOUR])
def test_time_that_does_not_move_forward_is_ignored(length):
    # The system clock can be set back while the timer is running.
    start = ms(2026, 11, 28, 10)
    assert split_by_day(start, start + length, EAST8) == []


@pytest.mark.parametrize(
    ("month", "day", "hours"),
    [(3, 8, 23), (11, 1, 25)],
)
def test_days_with_a_daylight_saving_change_have_their_real_length(month, day, hours):
    today = date(2026, month, day)
    start = ms(2026, month, day, tz=NEW_YORK) - HOUR
    end = start + (hours + 2) * HOUR
    assert durations([(start, end)], NEW_YORK) == [
        (today - timedelta(days=1), HOUR),
        (today, hours * HOUR),
        (today + timedelta(days=1), HOUR),
    ]


def test_midnight_that_is_skipped_by_daylight_saving():
    # In Santiago, 2026-09-05 24:00 becomes 2026-09-06 01:00.
    santiago = ZoneInfo("America/Santiago")
    start = ms(2026, 9, 5, 23, tz=santiago)
    end = ms(2026, 9, 6, 2, tz=santiago)
    assert end - start == 2 * HOUR
    assert durations([(start, end)], santiago) == [
        (date(2026, 9, 5), HOUR),
        (date(2026, 9, 6), HOUR),
    ]
    # Starting earlier does not split the first day in two.
    assert durations([(start - HOUR, end)], santiago) == [
        (date(2026, 9, 5), 2 * HOUR),
        (date(2026, 9, 6), HOUR),
    ]


def test_last_hour_of_a_day_that_is_repeated_by_daylight_saving():
    # In Santiago, 2026-04-04 24:00 becomes 2026-04-04 23:00.
    santiago = ZoneInfo("America/Santiago")
    start = ms(2026, 4, 4, 23, tz=santiago)
    end = ms(2026, 4, 5, 1, tz=santiago)
    assert end - start == 3 * HOUR
    assert durations([(start, end)], santiago) == [
        (date(2026, 4, 4), 2 * HOUR),
        (date(2026, 4, 5), HOUR),
    ]


def test_first_hour_of_a_day_that_is_repeated_by_daylight_saving():
    # In the Azores, 2026-10-25 01:00 becomes 2026-10-25 00:00.
    azores = ZoneInfo("Atlantic/Azores")
    first = ms(2026, 10, 25, tz=azores)
    second = ms(2026, 10, 25, tz=azores, fold=1)
    assert second - first == HOUR
    start, end = first - 30 * MINUTE, second + 30 * MINUTE
    assert durations([(start, end)], azores) == [
        (date(2026, 10, 24), 30 * MINUTE),
        (date(2026, 10, 25), 90 * MINUTE),
    ]


def test_midnight_that_is_repeated_by_daylight_saving():
    # In St. John's, 2010-11-07 00:01 became 2010-11-06 23:01.
    st_johns = ZoneInfo("America/St_Johns")
    end = ms(2010, 11, 7, 0, 30, tz=st_johns)
    second = ms(2010, 11, 6, 23, 30, tz=st_johns, fold=1)
    assert durations([(second, end)], st_johns) == [
        (date(2010, 11, 6), 30 * MINUTE),
        (date(2010, 11, 7), 30 * MINUTE),
    ]

    first = ms(2010, 11, 6, 23, 30, tz=st_johns)
    parts = split_by_day(first, end, st_johns)
    assert all(start < stop for _, start, stop in parts)
    assert sum(stop - start for _, start, stop in parts) == end - first


def test_system_time_zone_is_the_default():
    midnight = round(datetime(2026, 6, 15).timestamp() * 1000)
    assert split_by_day(midnight - 5, midnight + 7) == [
        (date(2026, 6, 14), midnight - 5, midnight),
        (date(2026, 6, 15), midnight, midnight + 7),
    ]


# Days that begin at another hour (F22).


def test_time_is_split_at_the_hour_the_day_begins():
    use_day_start(4)
    start, end = ms(2026, 12, 15, 23), ms(2026, 12, 16, 5)
    four = ms(2026, 12, 16, 4)
    assert split_by_day(start, end, EAST8) == [
        (date(2026, 12, 15), start, four),
        (date(2026, 12, 16), four, end),
    ]
    assert durations([(four - 1, four + 1)]) == [
        (date(2026, 12, 15), 1),
        (date(2026, 12, 16), 1),
    ]


def test_time_after_midnight_is_on_the_day_before_until_it_begins():
    use_day_start(4)
    start, end = ms(2026, 12, 15, 23, 30), ms(2026, 12, 16, 0, 45)
    assert split_by_day(start, end, EAST8) == [(date(2026, 12, 15), start, end)]
    assert durations([(ms(2026, 12, 16, 0, 30), ms(2026, 12, 16, 3))]) == [
        (date(2026, 12, 15), 150 * MINUTE)
    ]
    # Across weeks, months and years as well.
    assert durations([(ms(2023, 12, 31, 22), ms(2024, 1, 2, 5))]) == [
        (date(2023, 12, 31), 6 * HOUR),
        (date(2024, 1, 1), 24 * HOUR),
        (date(2024, 1, 2), HOUR),
    ]


def test_hour_the_day_begins_that_daylight_saving_skips():
    # In New York, 2026-03-08 02:00 becomes 03:00.
    use_day_start(2)
    start = ms(2026, 3, 8, 1, tz=NEW_YORK)
    end = ms(2026, 3, 8, 3, 30, tz=NEW_YORK)
    assert end - start == 90 * MINUTE
    assert durations([(start, end)], NEW_YORK) == [
        (date(2026, 3, 7), HOUR),
        (date(2026, 3, 8), 30 * MINUTE),
    ]


def test_parts_of_a_day_that_begins_at_a_skipped_hour_are_not_split():
    # The other time of the skipped 02:00, 01:00 EST, is still on the day
    # before, which is not where it begins.
    use_day_start(2)
    start = ms(2026, 3, 8, 0, 30, tz=NEW_YORK)
    three = ms(2026, 3, 8, 3, tz=NEW_YORK)
    end = ms(2026, 3, 8, 3, 30, tz=NEW_YORK)
    assert split_by_day(start, end, NEW_YORK) == [
        (date(2026, 3, 7), start, three),
        (date(2026, 3, 8), three, end),
    ]


@pytest.mark.parametrize(("hour", "before"), [(1, 30 * MINUTE), (2, 150 * MINUTE)])
def test_hour_the_day_begins_that_daylight_saving_repeats(hour, before):
    # In New York, 2026-11-01 02:00 becomes 01:00. A day that begins at 1
    # begins at the first one, and a day that begins at 2 after both.
    use_day_start(hour)
    start = ms(2026, 11, 1, 0, 30, tz=NEW_YORK)
    end = start + 3 * HOUR
    assert durations([(start, end)], NEW_YORK) == [
        (date(2026, 10, 31), before),
        (date(2026, 11, 1), 3 * HOUR - before),
    ]


def test_time_can_be_split_where_days_begin_at_another_hour():
    start, end = ms(2026, 12, 15, 23), ms(2026, 12, 16, 5)
    four = ms(2026, 12, 16, 4)
    assert split_by_day(start, end, EAST8, 4) == [
        (date(2026, 12, 15), start, four),
        (date(2026, 12, 16), four, end),
    ]
    use_day_start(4)
    assert split_by_day(start, end, EAST8, 0) == [
        (date(2026, 12, 15), start, ms(2026, 12, 16)),
        (date(2026, 12, 16), ms(2026, 12, 16), end),
    ]


def test_session_is_saved_on_the_days_that_begin_at_the_chosen_hour(store, path):
    use_day_start(4)
    start, end = ms(2026, 12, 15, 23), ms(2026, 12, 16, 5)
    store.add_session(Source.AUTO, [(start, end, "A", "")], EAST8)
    assert rows(path, "day, duration_ms") == [
        ("2026-12-15", 5 * HOUR),
        ("2026-12-16", HOUR),
    ]


def test_session_can_be_saved_on_days_that_begin_at_another_hour(store, path):
    use_day_start(4)
    start, end = ms(2026, 12, 15, 23), ms(2026, 12, 16, 5)
    store.add_session(Source.AUTO, [(start, end, "A", "")], EAST8, hour=0)
    assert rows(path, "day, duration_ms") == [
        ("2026-12-15", HOUR),
        ("2026-12-16", 5 * HOUR),
    ]


def test_time_of_a_record_is_on_the_days_that_begin_at_the_chosen_hour():
    use_day_start(4)
    assert days(ms(2026, 12, 16, 1), HOUR, EAST8) == [date(2026, 12, 15)]
    assert days(ms(2026, 12, 16, 3), 2 * HOUR, EAST8) == [
        date(2026, 12, 15),
        date(2026, 12, 16),
    ]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new folder" / "records.db"


@pytest.fixture
def store(path):
    store = RecordStore(path)
    yield store
    store.close()


def rows(path, columns="*"):
    """Read the file with a separate connection, so only saved data is seen."""
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            f"SELECT {columns} FROM records ORDER BY id"
        ).fetchall()
    finally:
        connection.close()


def test_session_is_saved_with_its_details(store, path):
    start, end = ms(2026, 11, 28, 10), ms(2026, 11, 28, 11)
    session = store.add_session(Source.MANUAL, [(start, end, "A", "B")], EAST8)
    columns = (
        "session_id, source, category, step, day, started_at, ended_at, duration_ms"
    )
    assert rows(path, columns) == [
        (session, "manual", "A", "B", "2026-11-28", start, end, HOUR)
    ]


def test_pauses_are_not_counted_and_each_day_has_one_record(store, path):
    first = ms(2026, 11, 28, 22)
    midnight = ms(2026, 11, 29)
    segments = [
        (first, first + 10 * MINUTE),
        (first + HOUR, first + HOUR + 5 * MINUTE),
        (midnight - MINUTE, midnight + 2 * MINUTE),
        (midnight + HOUR, midnight + HOUR + 4 * MINUTE),
    ]
    session = store.add_session(Source.MANUAL, unlabeled(segments), EAST8)
    columns = "session_id, day, started_at, ended_at, duration_ms"
    last = midnight + HOUR + 4 * MINUTE
    assert rows(path, columns) == [
        (session, "2026-11-28", first, midnight, 16 * MINUTE),
        (session, "2026-11-29", midnight, last, 6 * MINUTE),
    ]


def test_session_is_saved_if_the_clock_was_set_back_during_a_pause(store, path):
    start = ms(2026, 11, 28, 10)
    segments = [
        (start, start + 30 * MINUTE),
        (start + 5 * MINUTE, start + 40 * MINUTE),
        (start - 10 * MINUTE, start - 5 * MINUTE),
    ]
    store.add_session(Source.MANUAL, unlabeled(segments), EAST8)
    assert rows(path, "started_at, ended_at, duration_ms") == [
        (start - 10 * MINUTE, start + 40 * MINUTE, 70 * MINUTE)
    ]


def test_each_day_category_and_step_has_one_record(store, path):
    midnight = ms(2026, 11, 29)

    def segment(start, end, *label):
        return (midnight + start * MINUTE, midnight + end * MINUTE, *label)

    segments = [
        segment(-10, -9, "A", "x"),
        segment(-9, -7, "B", "x"),
        segment(-7, -4, "A", "x"),
        segment(-4, 5, "A", "y"),
        segment(5, 6, "", ""),
        segment(6, 8, "A", "y"),
    ]
    session = store.add_session(Source.MANUAL, segments, EAST8)
    columns = "day, started_at, ended_at, category, step, duration_ms"
    assert rows(path, columns) == [
        ("2026-11-28", *segment(-10, -4, "A", "x"), 4 * MINUTE),
        ("2026-11-28", *segment(-9, -7, "B", "x"), 2 * MINUTE),
        ("2026-11-28", *segment(-4, 0, "A", "y"), 4 * MINUTE),
        ("2026-11-29", *segment(0, 8, "A", "y"), 7 * MINUTE),
        ("2026-11-29", *segment(5, 6, "", ""), MINUTE),
    ]
    # It still counts as one session.
    assert set(rows(path, "session_id")) == {(session,)}


def test_each_session_has_its_own_id(store, path):
    segment = (ms(2026, 11, 28, 10), ms(2026, 11, 28, 11), "", "")
    ids = [
        store.add_session(source, [segment], EAST8)
        for source in (Source.MANUAL, Source.AUTO)
    ]
    assert rows(path, "session_id, source") == [(ids[0], "manual"), (ids[1], "auto")]
    assert ids[0] != ids[1]


@pytest.mark.parametrize("segments", [[], [(5, 5)], [(5, 4), (9, 9)]])
def test_session_without_any_time_is_rejected(store, path, segments):
    with pytest.raises(ValueError):
        store.add_session(Source.MANUAL, unlabeled(segments), EAST8)
    assert rows(path) == []


def test_text_is_saved_exactly(store, path):
    text = "'); DROP TABLE records; --\u7ed8\u753b\U0001f3a8"
    store.add_session(Source.MANUAL, [(0, 1, text, text)], EAST8)
    assert rows(path, "category, step") == [(text, text)]


def test_nothing_is_saved_if_any_day_fails(store, path):
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TRIGGER fail BEFORE INSERT ON records WHEN NEW.day = '2026-11-29' "
        "BEGIN SELECT RAISE(ABORT, 'disk problem'); END"
    )
    connection.commit()
    segments = [(ms(2026, 11, 28, 23), ms(2026, 11, 29, 1), "", "")]
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.add_session(Source.MANUAL, segments, EAST8)
    assert rows(path) == []

    # Saving again works once the problem is gone.
    connection.execute("DROP TRIGGER fail")
    connection.commit()
    connection.close()
    store.add_session(Source.MANUAL, segments, EAST8)
    assert rows(path, "day") == [("2026-11-28",), ("2026-11-29",)]


def test_records_are_kept_when_the_file_is_opened_again(store, path):
    store.add_session(Source.MANUAL, [(0, 1, "A", "B")], EAST8)
    store.close()
    again = RecordStore(path)
    again.add_session(Source.AUTO, [(0, 1, "C", "D")], EAST8)
    again.close()
    assert rows(path, "category") == [("A",), ("C",)]


def test_opening_waits_while_another_program_changes_the_file(path):
    def open_and_close():
        RecordStore(path).close()

    path.parent.mkdir()
    other = sqlite3.connect(path)
    other.execute("BEGIN IMMEDIATE")
    with ThreadPoolExecutor(1) as pool:
        opening = pool.submit(open_and_close)
        with pytest.raises(TimeoutError):
            opening.result(timeout=0.5)  # Waits for the other program.
        other.execute(SCHEMA)
        other.execute(UNFINISHED_SCHEMA)
        other.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        other.commit()
        other.close()
        opening.result(timeout=10)
    assert rows(path) == []


@pytest.mark.parametrize("version", [SCHEMA_VERSION + 1, 999])
def test_file_from_a_newer_version_is_not_changed(store, path, version):
    store.close()
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version = {version}")
    connection.close()
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match=f"format {version},"):
        RecordStore(path)
    assert path.read_bytes() == before
    path.unlink()  # Fails on Windows if the file was left open.


def test_file_that_is_not_a_database_is_not_changed(tmp_path):
    path = tmp_path / "records.db"
    content = b"not a database" * 100
    path.write_bytes(content)
    with pytest.raises(sqlite3.DatabaseError):
        RecordStore(path)
    assert path.read_bytes() == content
    path.unlink()  # Fails on Windows if the file was left open.


def test_more_than_200_sessions_are_kept(store, path):
    start = ms(2026, 11, 28, 10)
    for index in range(250):
        times = start + index * MINUTE, start + (index + 1) * MINUTE
        store.add_session(Source.MANUAL, [(*times, str(index), "")], EAST8)
    assert rows(path, "category") == [(str(index),) for index in range(250)]


@pytest.mark.parametrize(
    "values",
    [
        ("s", "other", "2026-11-28", 0, 1, 1),
        ("s", "manual", "2026-11-28", 0, 1, 0),
        ("s", "manual", "2026-11-28", 1, 0, 1),
        ("s", "manual", None, 0, 1, 1),
        ("s", "manual", "2026-11-28", 0, 1, "abc"),
    ],
)
def test_database_rejects_invalid_records(store, path, values):
    connection = sqlite3.connect(path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO records (session_id, source, category, step, day, "
                "started_at, ended_at, duration_ms) VALUES (?, ?, '', '', ?, ?, ?, ?)",
                values,
            )
    finally:
        connection.close()


def test_a_session_has_at_most_one_record_per_day_category_and_step(store, path):
    session = store.add_session(Source.MANUAL, [(0, 1, "A", "x")], UTC)
    insert = (
        "INSERT INTO records (session_id, source, category, step, day, "
        "started_at, ended_at, duration_ms) VALUES (?, 'manual', ?, ?, ?, 0, 1, 1)"
    )
    connection = sqlite3.connect(path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            connection.execute(insert, (session, "A", "x", "1970-01-01"))
        for values in (
            ("other", "A", "x", "1970-01-01"),
            (session, "", "x", "1970-01-01"),
            (session, "A", "", "1970-01-01"),
            (session, "A", "x", "1970-01-02"),
        ):
            connection.execute(insert, values)
    finally:
        connection.close()


def test_deleting_a_session_removes_all_of_its_records_and_nothing_else(store, path):
    day = 24 * HOUR
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.MANUAL, [(start, start + MINUTE, "A", "x")])
    gone = store.add_session(
        Source.AUTO,
        [(start, start + day, "A", ""), (start + day, start + day + MINUTE, "", "x")],
    )
    store.add_session(Source.AUTO, [(start + 2 * day, start + 2 * day + 5, "", "")])
    store.save_unfinished("open", [(start, start + 7, "B", "")])
    before = rows(path)
    assert sum(row[1] == gone for row in before) == 3
    store.delete_session(gone)
    assert rows(path) == [row for row in before if row[1] != gone]
    assert store.load_unfinished() == ("open", ((start, start + 7, "B", ""),))


def test_deleting_a_session_that_was_never_saved_changes_nothing(store, path):
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.AUTO, [(start, start + MINUTE, "", "")])
    before = rows(path)
    store.delete_session("unknown")
    assert rows(path) == before


def test_record_with_an_unknown_source_is_reported_as_an_error_of_the_file(
    store, path
):
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.AUTO, [(start, start + MINUTE, "", "")])
    store.add_session(Source.MANUAL, [(start, start + MINUTE, "", "")])
    # GoDraw never saves one, and the file does not accept it either.
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute("UPDATE records SET source = 'other' WHERE source = 'auto'")
    connection.commit()
    connection.close()
    # Like other errors of reading, so that whoever lists the records says so.
    with pytest.raises(sqlite3.Error, match="other"):
        store.load_records()
    with pytest.raises(sqlite3.DataError):
        store.load_records(5)
    # Nothing else is affected, and nothing is changed.
    assert len(rows(path)) == 2
    assert len(store.load_times("2026-11-01", "2026-11-30")) == 2


def test_number_of_changes_is_different_whenever_records_were_written(store):
    start = ms(2026, 11, 28, 10)
    seen = [store.changes]
    session = store.add_session(Source.AUTO, [(start, start + MINUTE, "", "")])
    seen.append(store.changes)
    # Saving it again replaces its records.
    longer = [(start, start + HOUR, "", "")]
    store.add_session(Source.AUTO, longer, session_id=session)
    seen.append(store.changes)
    store.delete_session(session)
    seen.append(store.changes)
    assert len(set(seen)) == 4
    # Reading writes nothing.
    store.load_records()
    store.load_times("2026-11-01", "2026-11-30")
    store.load_unfinished()
    store.delete_session("unknown")
    assert store.changes == seen[-1]


# Reading the records, for the list of them.


def test_there_are_no_records_at_first(store):
    assert store.load_records() == []
    assert store.load_records(5) == []


def test_record_is_read_with_all_its_details(store, path):
    start, end = ms(2026, 11, 28, 10), ms(2026, 11, 28, 11)
    session = store.add_session(Source.MANUAL, [(start, end, "A", "B")], EAST8)
    (record,) = store.load_records()
    assert type(record) is Record
    assert record == Record(
        record.id, session, Source.MANUAL, "A", "B", "2026-11-28", start, end, HOUR
    )
    assert type(record.source) is Source
    ((identifier,),) = rows(path, "id")
    assert record.id == identifier
    automatic = store.add_session(Source.AUTO, [(end, end + 1, "", "")], EAST8)
    latest = store.load_records()[0]
    assert (latest.session_id, latest.source) == (automatic, Source.AUTO)
    assert (latest.category, latest.step, latest.duration_ms) == ("", "", 1)


def test_records_are_read_with_the_latest_first(store):
    day = 24 * HOUR
    start = ms(2026, 11, 28, 10)
    # Saved in another order than they happened.
    middle = store.add_session(
        Source.AUTO, [(start + day, start + day + MINUTE, "A", "")], EAST8
    )
    # One session with two records on each of two days.
    first = store.add_session(
        Source.MANUAL,
        [
            (ms(2026, 11, 27, 23), ms(2026, 11, 27, 23, 30), "A", "x"),
            (ms(2026, 11, 27, 23, 30), ms(2026, 11, 28, 0, 20), "B", ""),
            (ms(2026, 11, 28, 0, 20), ms(2026, 11, 28, 0, 30), "A", "x"),
        ],
        EAST8,
    )
    last = store.add_session(
        Source.MANUAL, [(start + 2 * day, start + 2 * day + 5, "", "")], EAST8
    )
    records = store.load_records()
    found = [(r.session_id, r.day, r.category, r.duration_ms) for r in records]
    assert found == [
        (last, "2026-11-30", "", 5),
        (middle, "2026-11-29", "A", MINUTE),
        (first, "2026-11-28", "A", 10 * MINUTE),
        (first, "2026-11-28", "B", 20 * MINUTE),
        (first, "2026-11-27", "B", 30 * MINUTE),
        (first, "2026-11-27", "A", 30 * MINUTE),
    ]
    assert [r.started_at for r in records] == sorted(
        (r.started_at for r in records), reverse=True
    )


def test_time_decides_within_a_day_and_not_when_they_were_saved(store):
    start = ms(2026, 11, 28, 10)
    late = store.add_session(
        Source.AUTO, [(start + HOUR, start + HOUR + 1, "", "")], EAST8
    )
    # For example, a manual session that could only be saved later.
    early = store.add_session(Source.MANUAL, [(start, start + 2 * HOUR, "", "")], EAST8)
    assert [r.session_id for r in store.load_records()] == [late, early]


def test_records_that_started_together_are_read_in_the_order_they_were_saved(store):
    start = ms(2026, 11, 28, 10)
    sessions = [
        store.add_session(Source.AUTO, [(start, start + length, "", "")], EAST8)
        for length in (30, 10, 20)
    ]
    # The later one first, like everything else.
    assert [r.session_id for r in store.load_records()] == sessions[::-1]


def test_day_decides_before_the_time(store):
    # The time zone was changed between them, so the one that started later
    # was saved for the day before. The days stay together in the list.
    start = ms(2026, 11, 29, 0, 10)
    first = store.add_session(Source.AUTO, [(start, start + MINUTE, "", "")], EAST8)
    later = start + 4 * HOUR
    second = store.add_session(
        Source.AUTO, [(later, later + MINUTE, "", "")], NEW_YORK
    )
    records = store.load_records()
    assert [(r.session_id, r.day) for r in records] == [
        (first, "2026-11-29"),
        (second, "2026-11-28"),
    ]
    assert records[0].started_at < records[1].started_at


@pytest.mark.parametrize("limit", [0, 1, 3, 5, 6, 100])
def test_only_the_latest_records_are_read_if_there_is_a_limit(store, limit):
    start = ms(2026, 11, 28, 10)
    for number in range(5):
        begin = start + number * HOUR
        store.add_session(Source.AUTO, [(begin, begin + 1 + number, "", "")], EAST8)
    everything = store.load_records()
    assert [r.duration_ms for r in everything] == [5, 4, 3, 2, 1]
    assert store.load_records(limit) == everything[:limit]
    assert store.load_records(None) == everything


def test_records_are_read_after_the_file_is_opened_again(store, path):
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.MANUAL, [(start, start + MINUTE, "A", "B")], EAST8)
    before = store.load_records()
    store.close()
    again = RecordStore(path)
    try:
        assert again.load_records() == before != []
    finally:
        again.close()


def test_reading_records_changes_nothing(store, path):
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.MANUAL, [(start, start + MINUTE, "A", "B")], EAST8)
    store.save_unfinished("open", [(start, start + 7, "B", "")])
    before = rows(path)
    store.load_records()
    store.load_records(1)
    assert rows(path) == before
    assert store.load_unfinished() == ("open", ((start, start + 7, "B", ""),))


def insert(path, session_id, category, step, day, start):
    """Add a record like only another program could: the texts are SQL."""
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute(
                "INSERT INTO records (session_id, source, category, step, day, "
                f"started_at, ended_at, duration_ms) VALUES ({session_id}, 'auto', "
                f"{category}, {step}, {day}, ?, ?, 7)",
                (start, start + 7),
            )
    finally:
        connection.close()


def test_text_that_is_not_valid_is_read_with_replacement_characters(store, path):
    # An older file can contain it, and it is kept as it is. It must not hide
    # the other records.
    start = ms(2026, 11, 28, 10)
    good = store.add_session(Source.MANUAL, [(start, start + MINUTE, "A", "B")], EAST8)
    bad = "CAST(x'ff' AS TEXT)"
    insert(path, bad, "CAST(x'41ff42' AS TEXT)", bad, "'2026-11-28'", start + HOUR)
    insert(path, "'s'", "'C'", "''", "CAST(x'323032ff' AS TEXT)", start + 2 * HOUR)
    insert(path, "'t'", "''", "'D'", "''", start + 3 * HOUR)
    later = store.add_session(
        Source.AUTO, [(start + 5 * HOUR, start + 5 * HOUR + 1, "", "")], EAST8
    )
    before = rows(path, "id, CAST(session_id AS BLOB), CAST(day AS BLOB)")
    records = store.load_records()
    found = [(r.session_id, r.category, r.step, r.day, r.duration_ms) for r in records]
    assert found == [
        ("s", "C", "", "202�", 7),
        (later, "", "", "2026-11-28", 1),
        ("�", "A�B", "�", "2026-11-28", 7),
        (good, "A", "B", "2026-11-28", MINUTE),
        ("t", "", "D", "", 7),
    ]
    assert all(type(r.source) is Source for r in records)
    assert len({r.id for r in records}) == 5
    assert store.load_records(3) == records[:3]
    # Reading changes nothing: the file still has the text as it was.
    assert rows(path, "id, CAST(session_id AS BLOB), CAST(day AS BLOB)") == before
    assert b"\xff" in [row[1] for row in before]
    assert b"202\xff" in [row[2] for row in before]


# Changing the category and step of a record.


def changed_rows(before, record, gone=None):
    """Return the rows as they should be when only this record is different."""
    return [
        tuple(record) if row[0] == record.id else row
        for row in before
        if row[0] != gone
    ]


def test_category_and_step_of_a_record_are_changed_and_nothing_else(store, path):
    start = ms(2026, 11, 28, 10)
    # Other sessions have the same texts on the same day.
    early, late = start - HOUR, start + HOUR
    store.add_session(Source.MANUAL, [(early, early + 5, "A", "x")], EAST8)
    session = store.add_session(Source.AUTO, [(start, start + MINUTE, "A", "x")], EAST8)
    store.add_session(Source.MANUAL, [(late, late + 5, "C", "y")], EAST8)
    store.save_unfinished("open", [(start, start + 7, "A", "x")])
    before = rows(path)
    record = store.load_records()[1]
    assert record.session_id == session
    store.change_record(record, "C", "y")
    changed = record._replace(category="C", step="y")
    assert store.load_records()[1] == changed
    assert rows(path) == changed_rows(before, changed)
    assert len(rows(path)) == 3
    assert store.load_unfinished() == ("open", ((start, start + 7, "A", "x"),))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (("A", "x"), ("", "")),
        (("A", "x"), ("A", "")),
        (("A", "x"), ("", "x")),
        (("A", "x"), ("B", "x")),
        (("A", "x"), ("A", "y")),
        (("A", "x"), ("x", "A")),
        (("A", "x"), ("a", "X")),
        (("", ""), ("A", "x")),
        (("", ""), ("A", "")),
        (("", ""), ("", "x")),
        (("A", ""), ("", "A")),
    ],
)
def test_each_of_them_can_be_changed_chosen_or_removed(store, path, old, new):
    store.add_session(Source.MANUAL, [(0, 5, *old)], UTC)
    (record,) = store.load_records()
    store.change_record(record, *new)
    changed = record._replace(category=new[0], step=new[1])
    assert store.load_records() == [changed]
    assert rows(path) == [tuple(changed)]


def test_new_text_is_saved_exactly(store, path):
    text = "'); DROP TABLE records; --绘画\U0001f3a8 a&b "
    store.add_session(Source.MANUAL, [(0, 1, "A", "x")], EAST8)
    (record,) = store.load_records()
    store.change_record(record, text, text)
    assert rows(path, "category, step") == [(text, text)]


def parts(store, session):
    """Return the records of a session by their category and step."""
    return {
        (record.category, record.step): record
        for record in store.load_records()
        if record.session_id == session
    }


@pytest.mark.parametrize("earlier", [True, False])
def test_record_becomes_one_with_another_of_its_session_and_day(store, path, earlier):
    day = ms(2026, 11, 28)
    segments = [
        (day + 10 * HOUR, day + 10 * HOUR + 30 * MINUTE, "A", "x"),
        (day + 12 * HOUR, day + 12 * HOUR + 20 * MINUTE, "A", "y"),
        (day + 14 * HOUR, day + 14 * HOUR + 5 * MINUTE, "B", "x"),
        (day + 15 * HOUR, day + 15 * HOUR + 5 * MINUTE, "a", "y"),
    ]
    store.add_session(Source.MANUAL, segments, EAST8)
    session = store.add_session(Source.MANUAL, segments, EAST8)
    store.add_session(Source.AUTO, segments, EAST8)
    old, new = (("A", "x"), ("A", "y")) if earlier else (("A", "y"), ("A", "x"))
    record, other = parts(store, session)[old], parts(store, session)[new]
    before = rows(path)
    assert len(before) == 12
    store.change_record(record, *new)
    # It keeps its number and gets all of the time. The first start and the
    # last end are kept, like for a session that is saved.
    merged = record._replace(
        category=new[0],
        step=new[1],
        started_at=day + 10 * HOUR,
        ended_at=day + 12 * HOUR + 20 * MINUTE,
        duration_ms=50 * MINUTE,
    )
    # Not the other sessions, and not the texts that only look similar.
    assert rows(path) == changed_rows(before, merged, gone=other.id)
    assert len(rows(path)) == 11
    assert parts(store, session)[new] == merged


def test_only_one_of_the_texts_has_to_change_for_records_to_become_one(store, path):
    segments = [
        (0, 10, "A", "x"),
        (20, 50, "B", "x"),
        (60, 100, "A", "y"),
        (200, 1000, "", ""),
    ]
    session = store.add_session(Source.AUTO, segments, UTC)
    store.change_record(parts(store, session)["B", "x"], "A", "x")
    assert rows(path, "category, step, started_at, ended_at, duration_ms") == [
        ("A", "x", 0, 50, 40),
        ("A", "y", 60, 100, 40),
        ("", "", 200, 1000, 800),
    ]
    store.change_record(parts(store, session)["A", "y"], "A", "x")
    assert rows(path, "category, step, started_at, ended_at, duration_ms") == [
        ("A", "x", 0, 100, 80),
        ("", "", 200, 1000, 800),
    ]
    # Also with what was saved for nothing chosen, and then all is one record.
    store.change_record(parts(store, session)["A", "x"], "", "")
    assert rows(path, "category, step, started_at, ended_at, duration_ms") == [
        ("", "", 0, 1000, 880),
    ]


def test_records_of_other_days_stay_apart(store, path):
    midnight = ms(2026, 11, 29)
    segments = [
        (midnight - HOUR, midnight + HOUR, "A", ""),
        (midnight + 2 * HOUR, midnight + 3 * HOUR, "B", ""),
    ]
    store.add_session(Source.AUTO, segments, EAST8)
    late, early, yesterday = store.load_records()
    assert [(r.day, r.category) for r in (late, early, yesterday)] == [
        ("2026-11-29", "B"),
        ("2026-11-29", "A"),
        ("2026-11-28", "A"),
    ]
    store.change_record(yesterday, "B", "")
    assert len(rows(path)) == 3
    store.change_record(early, "B", "")
    assert [
        (r.day, r.category, r.started_at, r.ended_at, r.duration_ms)
        for r in store.load_records()
    ] == [
        ("2026-11-29", "B", midnight, midnight + 3 * HOUR, 2 * HOUR),
        ("2026-11-28", "B", midnight - HOUR, midnight, HOUR),
    ]


def test_time_and_number_of_sessions_stay_the_same(store):
    midnight = ms(2026, 11, 29)
    segments = [
        (midnight - 2 * HOUR, midnight - HOUR, "A", "x"),
        (midnight - HOUR, midnight + HOUR, "A", "y"),
        (midnight + HOUR, midnight + 2 * HOUR, "B", ""),
    ]
    session = store.add_session(Source.MANUAL, segments, EAST8)
    store.add_session(Source.AUTO, segments[:1], EAST8)
    times = store.load_times("2026-11-01", "2026-11-30")
    assert len(times) == 2
    assert times[session] == {"2026-11-28": 2 * HOUR, "2026-11-29": 2 * HOUR}
    records = [r for r in store.load_records() if r.session_id == session]
    assert len(records) == 4
    for record, left in zip(records[:3], (5, 4, 3), strict=True):
        store.change_record(record, "A", "x")
        assert len(store.load_records()) == left
        assert store.load_times("2026-11-01", "2026-11-30") == times
    # One record is left for each day of the session.
    left = store.load_records()
    assert {(r.day, r.category, r.step, r.duration_ms) for r in left} == {
        ("2026-11-29", "A", "x", 2 * HOUR),
        ("2026-11-28", "A", "x", 2 * HOUR),
        ("2026-11-28", "A", "x", HOUR),
    }


def test_same_category_and_step_write_nothing(store, path):
    store.add_session(Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC)
    before, changes = rows(path), store.changes
    for record in store.load_records():
        store.change_record(record, record.category, record.step)
    assert rows(path) == before
    assert store.changes == changes


def test_number_of_changes_is_different_after_a_record_was_changed(store):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    seen = [store.changes]
    store.change_record(parts(store, session)["A", "x"], "B", "x")
    seen.append(store.changes)
    # Also if it becomes one with another.
    store.change_record(parts(store, session)["B", "x"], "A", "y")
    seen.append(store.changes)
    assert len(set(seen)) == 3


@pytest.mark.parametrize(
    "different",
    [
        {"id": 99},
        {"session_id": "other"},
        {"source": Source.MANUAL},
        {"category": "Z"},
        {"category": ""},
        {"step": "Z"},
        {"step": ""},
        {"day": "2026-11-27"},
    ],
)
def test_record_that_is_not_what_was_read_is_not_changed(store, path, different):
    start = ms(2026, 11, 28, 10)
    segments = [
        (start, start + MINUTE, "A", "x"),
        (start + HOUR, start + 2 * HOUR, "B", "y"),
    ]
    session = store.add_session(Source.AUTO, segments, EAST8)
    record = parts(store, session)["A", "x"]
    before, changes = rows(path), store.changes
    for new in (("B", "y"), ("C", "z"), ("A", "y")):
        with pytest.raises(RecordChangedError):
            store.change_record(record._replace(**different), *new)
        assert rows(path) == before
        assert store.changes == changes
    # The record itself can still be changed.
    store.change_record(record, "C", "z")
    assert rows(path) == changed_rows(before, record._replace(category="C", step="z"))


def test_record_is_changed_with_the_times_its_session_was_saved_with_since(store, path):
    start = ms(2026, 11, 28, 10)
    first = [
        (start, start + MINUTE, "A", ""),
        (start + HOUR, start + HOUR + MINUTE, "B", ""),
    ]
    session = store.add_session(Source.AUTO, first, EAST8)
    read = parts(store, session)
    # It starts later and ends later than what was read. The new records
    # have the numbers of the old ones.
    again = [
        (start + 30_000, start + 2 * MINUTE, "A", ""),
        (start + HOUR, start + HOUR + 5 * MINUTE, "B", ""),
    ]
    store.add_session(Source.AUTO, again, EAST8, session_id=session)
    assert {key: r.id for key, r in parts(store, session).items()} == {
        key: r.id for key, r in read.items()
    }
    columns = "category, started_at, ended_at, duration_ms"
    store.change_record(read["A", ""], "C", "")
    assert rows(path, columns) == [
        ("C", start + 30_000, start + 2 * MINUTE, 90_000),
        ("B", start + HOUR, start + HOUR + 5 * MINUTE, 5 * MINUTE),
    ]
    # Also when it becomes one with another.
    store.change_record(read["B", ""], "C", "")
    assert rows(path, columns) == [
        ("C", start + 30_000, start + HOUR + 5 * MINUTE, 90_000 + 5 * MINUTE),
    ]


def test_record_is_not_changed_if_its_session_was_saved_again_with_other_numbers(
    store, path
):
    session = store.add_session(Source.AUTO, [(0, 5, "A", "")], UTC)
    (record,) = store.load_records()
    store.add_session(Source.AUTO, [(10, 15, "A", "")], UTC)
    store.add_session(Source.AUTO, [(0, 7, "A", "")], UTC, session_id=session)
    before = rows(path)
    assert record.id not in [row[0] for row in before]
    with pytest.raises(RecordChangedError):
        store.change_record(record, "B", "")
    assert rows(path) == before
    # Read again, it can be changed.
    store.change_record(parts(store, session)["A", ""], "B", "")
    assert rows(path, "category, duration_ms") == [("A", 5), ("B", 7)]


def test_record_that_was_removed_is_not_changed(store, path):
    session = store.add_session(Source.AUTO, [(0, 5, "A", "")], UTC)
    kept = store.add_session(Source.AUTO, [(0, 5, "B", "")], UTC)
    record = parts(store, session)["A", ""]
    store.delete_session(session)
    before = rows(path)
    with pytest.raises(RecordChangedError):
        store.change_record(record, "B", "")
    assert rows(path) == before == [tuple(parts(store, kept)["B", ""])]


def test_nothing_changes_if_changing_a_record_fails(store, path):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    before = rows(path)
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TRIGGER fail BEFORE UPDATE ON records "
        "BEGIN SELECT RAISE(ABORT, 'disk problem'); END"
    )
    connection.commit()
    # The other record was already removed when it fails, and is back.
    for new in (("A", "x"), ("B", "")):
        with pytest.raises(sqlite3.Error, match="disk problem"):
            store.change_record(parts(store, session)["A", "y"], *new)
        assert rows(path) == before

    # It works once the problem is gone.
    connection.execute("DROP TRIGGER fail")
    connection.commit()
    connection.close()
    store.change_record(parts(store, session)["A", "y"], "A", "x")
    assert rows(path, "category, step, duration_ms") == [("A", "x", 9)]


@pytest.mark.parametrize("statement", ["BEGIN IMMEDIATE", "BEGIN"])
def test_record_is_not_changed_while_another_program_uses_the_file(
    store, path, statement
):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    before = rows(path)
    other = sqlite3.connect(path)
    other.execute(statement)
    # Reading is enough to keep everyone else from writing.
    assert len(other.execute("SELECT * FROM records").fetchall()) == 2
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        store.change_record(record, "A", "x")
    other.rollback()
    other.close()
    assert rows(path) == before
    # Nothing is left of the first attempt.
    store.change_record(record, "B", "y")
    assert rows(path) == changed_rows(before, record._replace(category="B"))


@pytest.mark.parametrize(
    "new", [("\ud800", "x"), ("A", "\udfff"), ("\ud800", "\ud800")]
)
def test_text_that_cannot_be_saved_changes_nothing(store, path, new):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "B", "y")], UTC
    )
    before, changes = rows(path), store.changes
    with pytest.raises(UnicodeEncodeError):
        store.change_record(parts(store, session)["B", "y"], *new)
    assert rows(path) == before
    assert store.changes == changes
    # And the store still works.
    store.change_record(parts(store, session)["B", "y"], "A", "x")
    assert rows(path, "category, step, duration_ms") == [("A", "x", 9)]


def test_text_that_is_not_valid_is_kept_unless_it_is_changed(store, path):
    start = ms(2026, 11, 28, 10)
    bad = "CAST(x'ff' AS TEXT)"
    invalid = "CAST(x'41ff42' AS TEXT)"
    insert(path, bad, invalid, "'x'", bad, start)
    insert(path, bad, invalid, "'y'", bad, start + HOUR)
    insert(path, bad, "'A�B'", "'z'", bad, start + 2 * HOUR)
    columns = (
        "id, CAST(session_id AS BLOB), CAST(category AS BLOB), CAST(step AS BLOB), "
        "CAST(day AS BLOB), started_at, duration_ms"
    )
    valid = "A�B".encode()
    before = rows(path, columns)
    assert before == [
        (1, b"\xff", b"A\xffB", b"x", b"\xff", start, 7),
        (2, b"\xff", b"A\xffB", b"y", b"\xff", start + HOUR, 7),
        (3, b"\xff", valid, b"z", b"\xff", start + 2 * HOUR, 7),
    ]
    # They all look the same when they are read.
    last, late, early = store.load_records()
    assert last.category == late.category == early.category == "A�B"
    assert (last.session_id, last.day) == ("�", "�")

    # The category is given as it was read, and stays as it is in the file.
    store.change_record(late, late.category, "w")
    assert rows(path, columns) == [
        before[0],
        (2, b"\xff", b"A\xffB", b"w", b"\xff", start + HOUR, 7),
        before[2],
    ]
    # The session and the day are compared as they are in the file too, so
    # records become one. But not with text that only looks the same.
    late = store.load_records()[1]
    store.change_record(late, late.category, "z")
    assert len(rows(path, "id")) == 3
    late = store.load_records()[1]
    store.change_record(late, late.category, "x")
    assert rows(path, columns) == [
        (2, b"\xff", b"A\xffB", b"x", b"\xff", start, 14),
        before[2],
    ]
    # Changing the text that is not valid replaces it.
    late = store.load_records()[1]
    store.change_record(late, "C", late.step)
    assert rows(path, columns) == [
        (2, b"\xff", b"C", b"x", b"\xff", start, 14),
        before[2],
    ]


def test_record_with_an_unknown_source_is_not_changed(store, path):
    store.add_session(Source.AUTO, [(0, 5, "A", "")], UTC)
    (record,) = store.load_records()
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute("UPDATE records SET source = 'other'")
    connection.commit()
    connection.close()
    before = rows(path)
    # Like when the records are read.
    with pytest.raises(sqlite3.DataError):
        store.change_record(record, "B", "")
    assert rows(path) == before


def test_changed_record_is_kept_when_the_file_is_opened_again(store, path):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    store.change_record(parts(store, session)["A", "y"], "A", "x")
    after = store.load_records()
    store.close()
    again = RecordStore(path)
    try:
        assert again.load_records() == after
        assert [(r.category, r.step, r.duration_ms) for r in after] == [("A", "x", 9)]
    finally:
        again.close()


def test_other_programs_cannot_write_while_a_record_is_changed(store, path):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    other = sqlite3.connect(path, timeout=0)
    failed = []

    def write(statement):
        # After the record was compared with what was read, and before it
        # is changed.
        if statement.startswith("SELECT other.id"):
            try:
                with other:
                    other.execute("UPDATE records SET duration_ms = 1000")
            except sqlite3.OperationalError as error:
                failed.append(str(error))

    store._db.set_trace_callback(write)
    try:
        store.change_record(record, "A", "x")
    finally:
        store._db.set_trace_callback(None)
        other.close()
    assert failed == ["database is locked"]
    assert rows(path, "category, step, duration_ms") == [("A", "x", 9)]


@pytest.mark.parametrize(
    ("other", "new"),
    [
        # Only the step changes, and the categories differ in case.
        (("a", "y"), ("A", "y")),
        # Only the category changes, and the steps differ in case.
        (("B", "X"), ("B", "x")),
        (("b", "x"), ("B", "x")),
        (("A", "Y"), ("A", "y")),
        (("b", "Y"), ("B", "y")),
    ],
)
def test_texts_that_only_differ_in_case_stay_apart(store, path, other, new):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, *other)], UTC
    )
    record = parts(store, session)["A", "x"]
    before = rows(path)
    store.change_record(record, *new)
    changed = record._replace(category=new[0], step=new[1])
    assert rows(path) == changed_rows(before, changed)
    assert rows(path, "category, step, started_at, ended_at, duration_ms") == [
        (*new, 0, 5, 5),
        (*other, 5, 9, 4),
    ]


# Deleting a record.


def everything(path):
    """Return all that the file has, with text as bytes, so that text that is
    not valid is compared as it is in the file."""
    connection = sqlite3.connect(path)
    try:
        tables = [
            name
            for (name,) in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY name"
            )
        ]
        connection.text_factory = bytes
        found = {"version": connection.execute("PRAGMA user_version").fetchall()}
        for table in ("sqlite_schema", *tables):
            found[table] = connection.execute(
                f"SELECT * FROM {table} ORDER BY rowid"
            ).fetchall()
        return found
    finally:
        connection.close()


def without(before, *ids):
    """Return all that the file should have when only these records are gone."""
    return {**before, "records": [row for row in before["records"] if row[0] not in ids]}


def test_only_the_record_is_deleted_and_nothing_else(store, path):
    start = ms(2026, 11, 28, 10)
    # Its session has another record that day, and other sessions have the
    # same texts on the same day.
    early, late = start - HOUR, start + HOUR
    store.add_session(Source.MANUAL, [(early, early + 5, "A", "x")], EAST8)
    session = store.add_session(
        Source.AUTO,
        [(start, start + MINUTE, "A", "x"), (start + MINUTE, start + 2 * MINUTE, "B", "")],
        EAST8,
    )
    store.add_session(Source.MANUAL, [(late, late + 5, "A", "x")], EAST8)
    # Unfinished time that was kept aside, and some that was not.
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO unfinished (session_id, started_at, ended_at) "
            "VALUES ('a', 0, 1), ('b', 1, 2)"
        )
    connection.close()
    with pytest.raises(DamagedUnfinishedError):
        store.load_unfinished()
    store.save_unfinished("open", [(start, start + 7, "A", "x")])
    before, changes = everything(path), store.changes
    assert before["unfinished_damaged_1"] and before["unfinished"]
    record = parts(store, session)["A", "x"]
    store.delete_record(record)
    assert everything(path) == without(before, record.id)
    assert len(rows(path)) == 3
    assert record not in store.load_records()
    assert store.changes != changes
    assert store.load_unfinished() == ("open", ((start, start + 7, "A", "x"),))


def test_deleting_the_only_record_of_a_session_removes_the_session(store, path):
    start = ms(2026, 11, 28, 10)
    kept = store.add_session(Source.MANUAL, [(start, start + HOUR, "A", "x")], EAST8)
    gone = store.add_session(
        Source.AUTO, [(start + 2 * HOUR, start + 3 * HOUR, "A", "x")], EAST8
    )
    store.delete_record(parts(store, gone)["A", "x"])
    assert store.load_times("2026-11-28", "2026-11-28") == {kept: {"2026-11-28": HOUR}}
    assert [record.session_id for record in store.load_records()] == [kept]


def test_times_leave_out_a_record_that_is_deleted(store):
    midnight = ms(2026, 11, 29)
    session = store.add_session(
        Source.MANUAL,
        [
            (midnight - HOUR, midnight + HOUR, "A", "x"),
            (midnight + HOUR, midnight + 2 * HOUR, "B", ""),
        ],
        EAST8,
    )
    other = store.add_session(
        Source.AUTO, [(midnight + 3 * HOUR, midnight + 4 * HOUR, "A", "x")], EAST8
    )
    (record,) = [
        r
        for r in store.load_records()
        if (r.session_id, r.day, r.category) == (session, "2026-11-29", "A")
    ]
    store.delete_record(record)
    assert store.load_times("2026-11-28", "2026-11-29") == {
        session: {"2026-11-28": HOUR, "2026-11-29": HOUR},
        other: {"2026-11-29": HOUR},
    }
    assert store.load_sums() == {("A", "x"): 2 * HOUR, ("B", ""): HOUR}
    assert store.load_day_times("2026-11-28", "2026-11-29") == {
        "2026-11-28": HOUR,
        "2026-11-29": 2 * HOUR,
    }


@pytest.mark.parametrize(
    "different",
    [
        {"id": 99},
        # The other record of its session and day.
        {"id": 2},
        {"session_id": "other"},
        {"source": Source.MANUAL},
        {"category": "Z"},
        {"category": ""},
        {"step": "Z"},
        {"step": ""},
        {"day": "2026-11-27"},
    ],
)
def test_record_that_is_not_what_was_read_is_not_deleted(store, path, different):
    start = ms(2026, 11, 28, 10)
    segments = [
        (start, start + MINUTE, "A", "x"),
        (start + HOUR, start + 2 * HOUR, "B", "y"),
    ]
    session = store.add_session(Source.AUTO, segments, EAST8)
    record = parts(store, session)["A", "x"]
    assert (record.id, parts(store, session)["B", "y"].id) == (1, 2)
    before, changes = everything(path), store.changes
    with pytest.raises(RecordChangedError):
        store.delete_record(record._replace(**different))
    assert everything(path) == before
    assert store.changes == changes
    # The record itself can still be deleted.
    store.delete_record(record)
    assert everything(path) == without(before, record.id)


def test_record_is_deleted_although_its_session_was_saved_again_with_more_time(
    store, path
):
    start = ms(2026, 11, 28, 10)
    first = [
        (start, start + MINUTE, "A", ""),
        (start + HOUR, start + HOUR + MINUTE, "B", ""),
    ]
    session = store.add_session(Source.AUTO, first, EAST8)
    read = parts(store, session)
    # It starts later and ends later than what was read. The new records
    # have the numbers of the old ones.
    again = [
        (start + 30_000, start + 2 * MINUTE, "A", ""),
        (start + HOUR, start + HOUR + 5 * MINUTE, "B", ""),
    ]
    store.add_session(Source.AUTO, again, EAST8, session_id=session)
    assert {key: r.id for key, r in parts(store, session).items()} == {
        key: r.id for key, r in read.items()
    }
    store.delete_record(read["A", ""])
    assert rows(path, "category, started_at, ended_at, duration_ms") == [
        ("B", start + HOUR, start + HOUR + 5 * MINUTE, 5 * MINUTE),
    ]


def test_record_is_not_deleted_if_its_session_was_saved_again_with_other_numbers(
    store, path
):
    session = store.add_session(Source.AUTO, [(0, 5, "A", "")], UTC)
    (record,) = store.load_records()
    store.add_session(Source.AUTO, [(10, 15, "A", "")], UTC)
    store.add_session(Source.AUTO, [(0, 7, "A", "")], UTC, session_id=session)
    before = everything(path)
    assert record.id not in [row[0] for row in before["records"]]
    with pytest.raises(RecordChangedError):
        store.delete_record(record)
    assert everything(path) == before


def test_record_that_was_removed_is_not_deleted_again(store, path):
    session = store.add_session(Source.AUTO, [(0, 5, "A", ""), (5, 9, "B", "")], UTC)
    first, second = parts(store, session)["A", ""], parts(store, session)["B", ""]
    store.delete_record(first)
    before, changes = everything(path), store.changes
    with pytest.raises(RecordChangedError):
        store.delete_record(first)
    assert everything(path) == before
    assert store.changes == changes
    # Also if all of its session was removed.
    store.delete_session(session)
    with pytest.raises(RecordChangedError):
        store.delete_record(second)
    assert rows(path) == []


@pytest.mark.parametrize(
    "trigger",
    [
        "BEFORE DELETE ON records BEGIN SELECT RAISE(ABORT, 'disk problem'); END",
        # The record is already removed when this fails, and the transaction
        # goes on.
        "AFTER DELETE ON records BEGIN SELECT RAISE(FAIL, 'disk problem'); END",
    ],
)
def test_nothing_changes_if_deleting_a_record_fails(store, path, trigger):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    connection = sqlite3.connect(path)
    connection.execute(f"CREATE TRIGGER fail {trigger}")
    connection.commit()
    before = everything(path)
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.delete_record(record)
    assert everything(path) == before

    # It works once the problem is gone.
    connection.execute("DROP TRIGGER fail")
    connection.commit()
    connection.close()
    store.delete_record(record)
    assert rows(path, "category, step, duration_ms") == [("A", "x", 5)]


@pytest.mark.parametrize("statement", ["BEGIN IMMEDIATE", "BEGIN"])
def test_record_is_not_deleted_while_another_program_uses_the_file(
    store, path, statement
):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    before = everything(path)
    other = sqlite3.connect(path)
    other.execute(statement)
    # Reading is enough to keep everyone else from writing.
    assert len(other.execute("SELECT * FROM records").fetchall()) == 2
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        store.delete_record(record)
    other.rollback()
    other.close()
    assert everything(path) == before
    # Nothing is left of the first attempt.
    store.delete_record(record)
    assert everything(path) == without(before, record.id)


def test_other_programs_cannot_write_while_a_record_is_deleted(store, path):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    other = sqlite3.connect(path, timeout=0)
    failed = []

    def write(statement):
        # After the record was compared with what was read, and before it
        # is deleted.
        if statement.startswith("DELETE"):
            try:
                with other:
                    other.execute("UPDATE records SET category = 'B'")
            except sqlite3.OperationalError as error:
                failed.append(str(error))

    store._db.set_trace_callback(write)
    try:
        store.delete_record(record)
    finally:
        store._db.set_trace_callback(None)
        other.close()
    assert failed == ["database is locked"]
    assert rows(path, "category, step, duration_ms") == [("A", "x", 5)]


def test_text_that_is_not_valid_is_kept_when_a_record_is_deleted(store, path):
    start = ms(2026, 11, 28, 10)
    bad = "CAST(x'ff' AS TEXT)"
    invalid = "CAST(x'41ff42' AS TEXT)"
    insert(path, bad, invalid, "'x'", bad, start)
    insert(path, bad, invalid, "'y'", bad, start + HOUR)
    insert(path, bad, "'A�B'", "'x'", bad, start + 2 * HOUR)
    good = store.add_session(
        Source.MANUAL, [(start + 3 * HOUR, start + 3 * HOUR + MINUTE, "A", "B")], EAST8
    )
    before = everything(path)
    assert [row[0] for row in before["records"]] == [1, 2, 3, 4]
    assert b"A\xffB" in [row[3] for row in before["records"]]
    store.delete_record(parts(store, good)["A", "B"])
    assert everything(path) == without(before, 4)
    # Such a record can be deleted as it was read. The others that look the
    # same when they are read stay as they are.
    last, late, early = store.load_records()
    assert last.category == late.category == early.category == "A�B"
    store.delete_record(late)
    assert everything(path) == without(before, 4, late.id)
    assert late.id == 2


def test_record_with_an_unknown_source_is_not_deleted(store, path):
    store.add_session(Source.AUTO, [(0, 5, "A", "")], UTC)
    (record,) = store.load_records()
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute("UPDATE records SET source = 'other'")
    connection.commit()
    connection.close()
    before = everything(path)
    # Like when the records are read.
    with pytest.raises(sqlite3.DataError):
        store.delete_record(record)
    assert everything(path) == before


# The time of each category and step.


def test_times_of_categories_and_steps_are_added_for_all_days(store):
    assert store.load_sums() == {}
    first = ms(2026, 12, 1, 10)
    store.add_session(
        Source.MANUAL,
        [(first, first + 5 * MINUTE, "A", "x"), (first + 5 * MINUTE, first + 6 * MINUTE, "A", "y")],
        EAST8,
    )
    store.add_session(
        Source.AUTO,
        [
            (first + HOUR, first + HOUR + 2 * MINUTE, "A", "x"),
            (first + 2 * HOUR, first + 2 * HOUR + 3 * MINUTE, "", ""),
        ],
        EAST8,
    )
    other = ms(2026, 12, 3, 9)
    store.add_session(
        Source.AUTO,
        [(other, other + MINUTE, "B", ""), (other + MINUTE, other + 3 * MINUTE, "", "x")],
        EAST8,
    )
    # Manual and automatic time, and all days, together.
    assert store.load_sums() == {
        ("A", "x"): 7 * MINUTE,
        ("A", "y"): MINUTE,
        ("", ""): 3 * MINUTE,
        ("B", ""): MINUTE,
        ("", "x"): 2 * MINUTE,
    }
    assert store.load_sums(None) == store.load_sums()


def test_times_of_categories_and_steps_are_added_for_some_days(store):
    # Each day has its part of a session across midnight.
    store.add_session(
        Source.MANUAL, [(ms(2026, 12, 1, 23, 30), ms(2026, 12, 2, 0, 45), "A", "x")], EAST8
    )
    store.add_session(
        Source.AUTO, [(ms(2026, 12, 2, 8), ms(2026, 12, 2, 8, 10), "B", "")], EAST8
    )
    store.add_session(
        Source.AUTO, [(ms(2026, 12, 4, 8), ms(2026, 12, 4, 8, 1), "A", "x")], EAST8
    )
    first, second = ("A", "x"), ("B", "")
    assert store.load_sums(("2026-12-01", "2026-12-01")) == {first: 30 * MINUTE}
    assert store.load_sums(("2026-12-02", "2026-12-02")) == {
        first: 45 * MINUTE,
        second: 10 * MINUTE,
    }
    # The first and the last day are included.
    assert store.load_sums(("2026-12-01", "2026-12-02")) == {
        first: 75 * MINUTE,
        second: 10 * MINUTE,
    }
    assert store.load_sums(("2026-12-02", "2026-12-04")) == {
        first: 46 * MINUTE,
        second: 10 * MINUTE,
    }
    assert store.load_sums(("2026-12-03", "2026-12-03")) == {}
    assert store.load_sums(("2026-11-01", "2026-11-30")) == {}
    assert store.load_sums(("2026-12-05", "2027-12-31")) == {}
    # Nothing is between a day and an earlier one.
    assert store.load_sums(("2026-12-02", "2026-12-01")) == {}
    assert store.load_sums(("2026-01-01", "2026-12-31")) == store.load_sums()


def test_times_of_texts_that_only_differ_in_case_stay_apart(store):
    store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "a", "x"), (9, 10, "A", "X")], UTC
    )
    assert store.load_sums() == {("A", "x"): 5, ("a", "x"): 4, ("A", "X"): 1}


def test_times_are_added_although_some_text_is_not_valid(store, path):
    # An older file can contain it. It must not hide the other times.
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.MANUAL, [(start, start + MINUTE, "A", "B")], EAST8)
    day = "'2026-11-28'"
    insert(path, "'r'", "CAST(x'41ff' AS TEXT)", "''", day, start + HOUR)
    # Another text that is read as the same one.
    insert(path, "'s'", "CAST(x'41fe' AS TEXT)", "''", day, start + 2 * HOUR)
    insert(path, "CAST(x'ff' AS TEXT)", "'A'", "CAST(x'ff42' AS TEXT)", day, start + 3 * HOUR)
    # Days that are not days are only in the time of all days.
    insert(path, "'t'", "'C'", "''", "CAST(x'323032ff' AS TEXT)", start + 4 * HOUR)
    insert(path, "'u'", "'A'", "'B'", "''", start + 5 * HOUR)
    before = rows(path, "id, CAST(category AS BLOB), CAST(step AS BLOB), CAST(day AS BLOB)")
    some = {("A", "B"): MINUTE, ("A\ufffd", ""): 14, ("A", "\ufffdB"): 7}
    assert store.load_sums(("2026-11-28", "2026-11-28")) == some
    assert store.load_sums(("2026-11-01", "2026-11-30")) == some
    assert store.load_sums() == {**some, ("A", "B"): MINUTE + 7, ("C", ""): 7}
    # Reading changes nothing: the file still has the text as it was.
    assert rows(path, "id, CAST(category AS BLOB), CAST(step AS BLOB), CAST(day AS BLOB)") == before
    assert b"A\xff" in [row[1] for row in before]


def test_times_follow_a_record_that_is_changed(store):
    session = store.add_session(Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "B", "y")], UTC)
    record = parts(store, session)["A", "x"]
    store.change_record(record, "B", "y")
    assert store.load_sums() == {("B", "y"): 9}


def test_time_that_is_not_finished_is_not_added(store):
    start = ms(2026, 12, 2, 8)
    store.add_session(Source.MANUAL, [(start, start + 9, "B", "y")], EAST8)
    store.save_unfinished(
        "open", [(start + 20, start + 27, "B", "y"), (start + 30, start + 31, "C", "")]
    )
    assert store.load_unfinished() is not None
    assert store.load_sums() == {("B", "y"): 9}
    assert store.load_sums(("2026-01-01", "2027-12-31")) == {("B", "y"): 9}


# The time of each day.


def test_times_of_days_are_added_from_all_sessions(store):
    assert store.load_day_times("2026-01-01", "2026-12-31") == {}
    first = ms(2026, 12, 2, 8)
    store.add_session(
        Source.MANUAL,
        [(first, first + 5 * MINUTE, "A", "x"), (first + HOUR, first + HOUR + MINUTE, "", "")],
        EAST8,
    )
    store.add_session(Source.AUTO, [(first + 2 * HOUR, first + 2 * HOUR + 3 * MINUTE, "B", "")], EAST8)
    other = ms(2026, 12, 4, 9)
    store.add_session(Source.AUTO, [(other, other + 7, "A", "x")], EAST8)
    # Manual and automatic time, and all categories and steps, together.
    assert store.load_day_times("2026-12-01", "2026-12-31") == {
        "2026-12-02": 9 * MINUTE,
        "2026-12-04": 7,
    }


def test_times_of_days_are_only_those_from_the_first_to_the_last_day(store):
    # Each day has its part of a session across midnight.
    store.add_session(
        Source.MANUAL, [(ms(2026, 12, 1, 23, 30), ms(2026, 12, 2, 0, 45), "A", "x")], EAST8
    )
    store.add_session(Source.AUTO, [(ms(2026, 12, 4, 8), ms(2026, 12, 4, 8, 1), "", "")], EAST8)
    first, second, fourth = 30 * MINUTE, 45 * MINUTE, MINUTE
    assert store.load_day_times("2026-12-01", "2026-12-01") == {"2026-12-01": first}
    assert store.load_day_times("2026-12-02", "2026-12-02") == {"2026-12-02": second}
    assert store.load_day_times("2026-12-02", "2026-12-04") == {
        "2026-12-02": second,
        "2026-12-04": fourth,
    }
    assert store.load_day_times("2026-12-03", "2026-12-03") == {}
    assert store.load_day_times("2026-11-01", "2026-11-30") == {}
    assert store.load_day_times("2026-12-05", "2027-12-31") == {}
    # A span that ends before it starts has no days.
    assert store.load_day_times("2026-12-04", "2026-12-01") == {}
    assert store.load_day_times("2025-12-01", "2026-12-31") == {
        "2026-12-01": first,
        "2026-12-02": second,
        "2026-12-04": fourth,
    }


def test_times_of_days_are_added_although_some_text_is_not_valid(store, path):
    # An older file can contain it. It must not hide the other times.
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.MANUAL, [(start, start + MINUTE, "A", "B")], EAST8)
    day = "'2026-11-28'"
    insert(path, "CAST(x'ff' AS TEXT)", "CAST(x'41ff' AS TEXT)", "CAST(x'ff42' AS TEXT)", day, start + HOUR)
    # Days that are not days, of which one is between the first and the last.
    insert(path, "'t'", "'C'", "''", "CAST(x'323032362d31312d32ff' AS TEXT)", start + 4 * HOUR)
    # Another text that is read as the same one.
    insert(path, "'v'", "'C'", "''", "CAST(x'323032362d31312d32fe' AS TEXT)", start + 6 * HOUR)
    insert(path, "'u'", "'A'", "'B'", "''", start + 5 * HOUR)
    before = rows(path, "id, CAST(day AS BLOB)")
    assert len({row[1] for row in before}) == 4
    assert store.load_day_times("2026-11-01", "2026-11-30") == {
        "2026-11-28": MINUTE + 7,
        "2026-11-2\ufffd": 14,
    }
    assert store.load_day_times("2026-11-28", "2026-11-28") == {"2026-11-28": MINUTE + 7}
    # Reading changes nothing: the file still has the text as it was.
    assert rows(path, "id, CAST(day AS BLOB)") == before


def test_unfinished_time_is_not_in_the_times_of_days(store):
    start = ms(2026, 12, 2, 8)
    store.add_session(Source.MANUAL, [(start, start + 9, "B", "y")], EAST8)
    store.save_unfinished("open", [(start + 20, start + 27, "B", "y")])
    assert store.load_day_times("2026-01-01", "2027-12-31") == {"2026-12-02": 9}


def test_times_of_days_follow_a_record_that_is_changed(store):
    session = store.add_session(Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "B", "y")], UTC)
    store.change_record(parts(store, session)["A", "x"], "B", "y")
    assert store.load_day_times("1970-01-01", "1970-01-01") == {"1970-01-01": 9}


# Local times that the user gives.


def test_local_time_of_a_day_is_in_milliseconds_since_the_epoch():
    day = date(2026, 11, 28)
    assert local_ms(day, time(10, 30), EAST8) == ms(2026, 11, 28, 10, 30)
    assert local_ms(day, time(), EAST8) == ms(2026, 11, 28)
    assert local_ms(day, time(23, 59, 59), UTC) == ms(2026, 11, 28, 23, 59, 59, tz=UTC)
    # Also the part of a second.
    assert local_ms(day, time(10, 30, 0, 250_000), EAST8) == ms(2026, 11, 28, 10, 30) + 250


def test_local_time_is_in_the_system_time_zone_by_default():
    expected = round(datetime(2026, 6, 15, 9, 5).timestamp() * 1000)
    assert local_ms(date(2026, 6, 15), time(9, 5)) == expected


def test_local_time_that_daylight_saving_skips_is_rejected():
    # In New York, 2026-03-08 02:00 becomes 03:00.
    day = date(2026, 3, 8)
    for skipped in (time(2), time(2, 30), time(2, 59, 59)):
        with pytest.raises(ValueError):
            local_ms(day, skipped, NEW_YORK)
    before = local_ms(day, time(1, 59), NEW_YORK)
    assert local_ms(day, time(3), NEW_YORK) - before == MINUTE
    # In Santiago, 2026-09-06 has no midnight.
    santiago = ZoneInfo("America/Santiago")
    with pytest.raises(ValueError):
        local_ms(date(2026, 9, 6), time(), santiago)
    assert local_ms(date(2026, 9, 6), time(1), santiago) == ms(2026, 9, 6, 1, tz=santiago)


def test_local_time_that_happens_twice_is_the_first_one():
    # In New York, 2026-11-01 02:00 becomes 01:00.
    day = date(2026, 11, 1)
    first = local_ms(day, time(1, 30), NEW_YORK)
    assert first == ms(2026, 11, 1, 1, 30, tz=NEW_YORK)
    assert local_ms(day, time(1, 30, fold=1), NEW_YORK) == first + HOUR
    assert local_ms(day, time(2), NEW_YORK) == first + 90 * MINUTE


# Times that a record can have.


def days(start, duration, tz):
    return [day for day, _, _ in days_of_time(start, duration, tz)]


def test_time_that_ends_by_the_next_midnight_is_on_its_day():
    day = date(2026, 11, 28)
    midnight = ms(2026, 11, 29)
    assert days(ms(2026, 11, 28), 24 * HOUR, EAST8) == [day]
    assert days(midnight - HOUR, HOUR, EAST8) == [day]
    assert days(midnight - 1, 1, EAST8) == [day]
    assert days(midnight, 1, EAST8) == [day + timedelta(days=1)]
    # The same time is on another day in UTC.
    assert days(midnight + 5 * HOUR, HOUR, UTC) == [day]
    # From 1970 until the year 3000.
    assert days(0, 1, UTC) == [date(1970, 1, 1)]
    assert days(MAX_TIME_MS - 2, 1, UTC) == [date(2999, 12, 31)]


def test_days_of_a_time_are_in_the_system_time_zone_by_default():
    noon = round(datetime(2026, 6, 15, 12).timestamp() * 1000)
    assert days_of_time(noon, HOUR) == [(date(2026, 6, 15), noon, noon + HOUR)]


@pytest.mark.parametrize(
    ("start", "duration", "count"),
    [
        ((2026, 11, 28, 23), HOUR + 1, 2),
        ((2026, 11, 28), 24 * HOUR + 1, 2),
        ((2026, 11, 28, 23, 59, 59), 2 * HOUR, 2),
        ((2026, 11, 28, 12), 48 * HOUR, 3),
    ],
)
def test_time_that_ends_after_the_next_midnight_has_a_part_for_each_day(
    start, duration, count
):
    parts = days_of_time(ms(*start), duration, EAST8)
    assert [day for day, _, _ in parts] == [
        date(2026, 11, 28) + timedelta(days=number) for number in range(count)
    ]
    # Together, they are all of it.
    assert parts[0][1] == ms(*start) and parts[-1][2] == ms(*start) + duration
    assert all(one[2] == next_one[1] for one, next_one in zip(parts, parts[1:]))


@pytest.mark.parametrize(("month", "day", "hours"), [(3, 8, 23), (11, 1, 25)])
def test_time_can_be_as_long_as_a_day_with_a_daylight_saving_change(month, day, hours):
    start = ms(2026, month, day, tz=NEW_YORK)
    assert days(start, hours * HOUR, NEW_YORK) == [date(2026, month, day)]
    assert len(days(start, hours * HOUR + 1, NEW_YORK)) == 2


# A start and a duration that no record can have, and the error for them.
INVALID_TIMES = [
    (ms(2026, 11, 28, 10), 0, ValueError),
    (ms(2026, 11, 28, 10), -1, ValueError),
    (ms(2026, 11, 28, 10), -HOUR, ValueError),
    (-1, 2, ValueError),
    (MAX_TIME_MS - 1, 1, ValueError),
    (MAX_TIME_MS, HOUR, ValueError),
]


@pytest.mark.parametrize(("start", "duration", "error"), INVALID_TIMES)
def test_time_that_no_record_can_have_has_no_days(start, duration, error):
    with pytest.raises(error, match="not valid"):
        days_of_time(start, duration, EAST8)


def test_time_has_a_part_for_each_of_its_days():
    late, midnight = ms(2026, 11, 28, 23), ms(2026, 11, 29)
    assert days_of_time(late, HOUR, EAST8) == [(date(2026, 11, 28), late, midnight)]
    assert days_of_time(late, 26 * HOUR, EAST8) == [
        (date(2026, 11, 28), late, midnight),
        (date(2026, 11, 29), midnight, midnight + 24 * HOUR),
        (date(2026, 11, 30), midnight + 24 * HOUR, midnight + 25 * HOUR),
    ]
    assert days_of_time(MAX_TIME_MS - 2, 1, UTC) == [
        (date(2999, 12, 31), MAX_TIME_MS - 2, MAX_TIME_MS - 1)
    ]


# Changing the time of a record.


def with_times(before, record_id, day, start, duration):
    """Return all that the file should have when only the day and the times
    of this record are different."""
    return {
        **before,
        "records": [
            (*row[:5], day.encode(), start, start + duration, duration)
            if row[0] == record_id
            else row
            for row in before["records"]
        ],
    }


def test_time_of_a_record_is_changed_and_nothing_else(store, path):
    start = ms(2026, 11, 28, 10)
    # Its session has another record that day, and other sessions have the
    # same texts on the same day.
    early, late = start - HOUR, start + HOUR
    store.add_session(Source.MANUAL, [(early, early + 5, "A", "x")], EAST8)
    session = store.add_session(
        Source.AUTO,
        [(start, start + MINUTE, "A", "x"), (start + MINUTE, start + 2 * MINUTE, "B", "")],
        EAST8,
    )
    store.add_session(Source.MANUAL, [(late, late + 5, "A", "x")], EAST8)
    store.save_unfinished("open", [(start, start + 7, "A", "x")])
    before, changes = everything(path), store.changes
    record = parts(store, session)["A", "x"]
    new = ms(2026, 11, 28, 9, 15)
    store.edit_record(record, "A", "x", new, 20 * MINUTE, EAST8)
    assert everything(path) == with_times(before, record.id, "2026-11-28", new, 20 * MINUTE)
    assert store.changes != changes
    assert parts(store, session)["A", "x"] == record._replace(
        started_at=new, ended_at=new + 20 * MINUTE, duration_ms=20 * MINUTE
    )
    assert store.load_unfinished() == ("open", ((start, start + 7, "A", "x"),))


def test_end_is_the_start_and_the_duration_without_pauses(store, path):
    start = ms(2026, 11, 28, 10)
    store.add_session(
        Source.MANUAL,
        [
            (start, start + 10 * MINUTE, "A", ""),
            (start + 30 * MINUTE, start + 40 * MINUTE, "A", ""),
        ],
        EAST8,
    )
    (record,) = store.load_records()
    assert (record.ended_at, record.duration_ms) == (start + 40 * MINUTE, 20 * MINUTE)
    columns = "started_at, ended_at, duration_ms"
    # Only the duration is different.
    store.edit_record(record, "A", "", start, 25 * MINUTE, EAST8)
    assert rows(path, columns) == [(start, start + 25 * MINUTE, 25 * MINUTE)]
    # Only the start is different.
    (record,) = store.load_records()
    store.edit_record(record, "A", "", start + HOUR, 25 * MINUTE, EAST8)
    assert rows(path, columns) == [(start + HOUR, start + 85 * MINUTE, 25 * MINUTE)]


@pytest.fixture
def paused(store):
    """Save a session with A, then B, then A again, so that the record of A
    ends 40 minutes after its start, but has 20 minutes, and return it."""
    start = ms(2026, 11, 28, 10)
    session = store.add_session(
        Source.MANUAL,
        [
            (start, start + 10 * MINUTE, "A", ""),
            (start + 10 * MINUTE, start + 30 * MINUTE, "B", ""),
            (start + 30 * MINUTE, start + 40 * MINUTE, "A", ""),
        ],
        EAST8,
    )
    return parts(store, session)


def test_time_that_was_read_keeps_the_end_of_a_record_with_a_pause(store, path, paused):
    record = paused["A", ""]
    start = record.started_at
    assert record.ended_at - start > record.duration_ms
    # As the editor gives it when only the category is different. It still
    # becomes one with the other record of its session.
    store.edit_record(record, "B", "", start, record.duration_ms, EAST8)
    columns = "category, started_at, ended_at, duration_ms"
    assert rows(path, columns) == [("B", start, start + 40 * MINUTE, 40 * MINUTE)]


def test_duration_from_the_start_to_the_end_is_saved_as_given(store, path, paused):
    record = paused["A", ""]
    start, end = record.started_at, record.ended_at
    # The same end, but not the same duration.
    store.edit_record(record, "A", "", start, end - start, EAST8)
    columns = "category, started_at, ended_at, duration_ms"
    assert ("A", start, end, end - start) in rows(path, columns)


@pytest.mark.parametrize("given", ["start", "duration", "neither"])
def test_time_that_is_not_given_is_that_of_the_file(store, path, given):
    start = ms(2026, 11, 28, 10)
    session = store.add_session(Source.AUTO, [(start, start + MINUTE, "A", "")], EAST8)
    read = parts(store, session)["A", ""]
    # Its session was saved again with the same number. It starts later and
    # has more time.
    later, more = start + 30_000, 4 * MINUTE + 30_000
    store.add_session(
        Source.AUTO, [(later, later + more, "A", "")], EAST8, session_id=session
    )
    assert parts(store, session)["A", ""].id == read.id
    new_start = start - HOUR if given == "start" else None
    new_duration = 2 * MINUTE if given == "duration" else None
    store.edit_record(read, "B", "", new_start, new_duration, EAST8)
    saved = {
        "start": (start - HOUR, start - HOUR + more, more),
        "duration": (later, later + 2 * MINUTE, 2 * MINUTE),
        "neither": (later, later + more, more),
    }[given]
    assert rows(path, "category, started_at, ended_at, duration_ms") == [("B", *saved)]


def test_time_of_the_file_that_is_not_given_can_end_after_midnight(store, path):
    start = ms(2026, 11, 28, 23)
    session = store.add_session(Source.AUTO, [(start, start + MINUTE, "A", "")], EAST8)
    read = parts(store, session)["A", ""]
    store.add_session(
        Source.AUTO, [(start, start + 50 * MINUTE, "A", "")], EAST8, session_id=session
    )
    # With the duration that was read, it would end before midnight.
    store.edit_record(read, "A", "", start + 30 * MINUTE, None, EAST8)
    midnight = ms(2026, 11, 29)
    assert rows(path, "day, started_at, ended_at, duration_ms") == [
        ("2026-11-28", start + 30 * MINUTE, midnight, 30 * MINUTE),
        ("2026-11-29", midnight, midnight + 20 * MINUTE, 20 * MINUTE),
    ]


# All but the number of a record.
DETAILS = "session_id, source, category, step, day, started_at, ended_at, duration_ms"


def test_record_that_is_given_a_time_after_midnight_is_split_like_a_session(
    store, path
):
    start = ms(2026, 11, 28, 10)
    session = store.add_session(Source.AUTO, [(start, start + HOUR, "A", "x")], EAST8)
    other = store.add_session(Source.AUTO, [(start, start + HOUR, "B", "")], EAST8)
    (read,) = parts(store, session).values()
    late, midnight, DAY = ms(2026, 11, 28, 23, 30), ms(2026, 11, 29), 24 * HOUR
    store.edit_record(read, "B", "x", late, 90 * MINUTE + DAY, EAST8)
    saved = [row for row in rows(path, "id, " + DETAILS) if row[1] == session]
    # It keeps the time of its day, and each later day has a record of its own
    # with the rest.
    assert [row[1:] for row in saved] == [
        (session, "auto", "B", "x", "2026-11-28", late, midnight, 30 * MINUTE),
        (session, "auto", "B", "x", "2026-11-29", midnight, midnight + DAY, DAY),
        (session, "auto", "B", "x", "2026-11-30", midnight + DAY, midnight + DAY + HOUR, HOUR),
    ]
    assert saved[0][0] == read.id
    others = (read.id, *(r.id for r in parts(store, other).values()))
    assert saved[1][0] not in others and saved[2][0] not in others
    # The other session is as it was.
    assert [row[4] for row in rows(path, DETAILS) if row[0] == other] == ["2026-11-28"]


def test_record_can_start_on_the_day_before_and_keep_the_rest_of_its_own(store, path):
    start = ms(2026, 11, 29, 10)
    session = store.add_session(Source.MANUAL, [(start, start + HOUR, "", "")], EAST8)
    (read,) = parts(store, session).values()
    late, midnight = ms(2026, 11, 28, 23), ms(2026, 11, 29)
    store.edit_record(read, "", "", late, None, EAST8)
    assert rows(path, "id, day, started_at, ended_at, duration_ms") == [
        (read.id, "2026-11-28", late, midnight, HOUR),
    ]
    # One more minute is on its old day again, in a record of its own.
    (read,) = parts(store, session).values()
    store.edit_record(read, "", "", None, HOUR + MINUTE, EAST8)
    assert rows(path, "day, started_at, ended_at, duration_ms") == [
        ("2026-11-28", late, midnight, HOUR),
        ("2026-11-29", midnight, midnight + MINUTE, MINUTE),
    ]


def test_record_cannot_get_time_of_a_day_that_another_of_its_session_has(store, path):
    start, midnight = ms(2026, 11, 28, 23), ms(2026, 11, 29)
    segments = [(midnight, midnight + HOUR, "A", ""), (start, start + MINUTE, "B", "")]
    session = store.add_session(Source.AUTO, segments, EAST8)
    assert rows(path, "category, day") == [("A", "2026-11-29"), ("B", "2026-11-28")]
    before = everything(path)
    (changed,) = [r for r in store.load_records() if r.category == "B"]
    # Only the next day would get a second record with these texts.
    with pytest.raises(RecordConflictError):
        store.edit_record(changed, "A", "", start, 90 * MINUTE, EAST8)
    assert everything(path) == before
    # With other texts, it is split.
    store.edit_record(changed, "C", "", start, 90 * MINUTE, EAST8)
    assert rows(path, "category, day, duration_ms") == [
        ("A", "2026-11-29", HOUR),
        ("C", "2026-11-28", HOUR),
        ("C", "2026-11-29", 30 * MINUTE),
    ]
    assert {row[0] for row in rows(path, "session_id")} == {session}


def test_new_record_that_ends_after_midnight_is_one_session_with_a_record_per_day(
    store, path
):
    start, midnight = ms(2026, 11, 28, 23, 15), ms(2026, 11, 29)
    record = store.add_record("A", "x", start, 2 * HOUR, EAST8)
    session = record.session_id
    assert rows(path, "id, " + DETAILS) == [
        (record.id, session, "manual", "A", "x", "2026-11-28", start, midnight, 45 * MINUTE),
        (record.id + 1, session, "manual", "A", "x", "2026-11-29", midnight, start + 2 * HOUR, 75 * MINUTE),
    ]
    # The first one is returned, as it was saved.
    assert record in store.load_records()
    assert record.duration_ms == 45 * MINUTE


def test_record_without_a_new_time_still_becomes_one_with_another(store, path):
    start = ms(2026, 11, 28, 10)
    segments = [(start, start + MINUTE, "A", ""), (start + HOUR, start + 61 * MINUTE, "B", "")]
    session = store.add_session(Source.AUTO, segments, EAST8)
    read = parts(store, session)["A", ""]
    segments[0] = (start, start + 5 * MINUTE, "A", "")
    store.add_session(Source.AUTO, segments, EAST8, session_id=session)
    # The start that the file has, as given, is not a new time either.
    store.edit_record(read, "B", "", start, None, EAST8)
    assert rows(path, "category, started_at, ended_at, duration_ms") == [
        ("B", start, start + 61 * MINUTE, 6 * MINUTE)
    ]


def test_texts_and_time_of_a_record_are_changed_together(store):
    start = ms(2026, 11, 28, 10)
    store.add_session(Source.MANUAL, [(start, start + HOUR, "A", "x")], EAST8)
    (record,) = store.load_records()
    new = ms(2026, 11, 27, 8)
    store.edit_record(record, "B", "", new, 30 * MINUTE, EAST8)
    assert store.load_records() == [
        record._replace(
            category="B",
            step="",
            day="2026-11-27",
            started_at=new,
            ended_at=new + 30 * MINUTE,
            duration_ms=30 * MINUTE,
        )
    ]


def test_record_can_be_moved_to_another_day(store):
    start = ms(2026, 11, 28, 10)
    session = store.add_session(
        Source.MANUAL,
        [(start, start + HOUR, "A", "x"), (start + HOUR, start + 2 * HOUR, "B", "")],
        EAST8,
    )
    other = store.add_session(
        Source.AUTO, [(start + 3 * HOUR, start + 4 * HOUR, "A", "x")], EAST8
    )
    record = parts(store, session)["A", "x"]
    earlier = ms(2026, 11, 25, 22)
    store.edit_record(record, "A", "x", earlier, 2 * HOUR, EAST8)
    assert parts(store, session)["A", "x"] == record._replace(
        day="2026-11-25",
        started_at=earlier,
        ended_at=earlier + 2 * HOUR,
        duration_ms=2 * HOUR,
    )
    assert store.load_times("2026-11-25", "2026-11-28") == {
        session: {"2026-11-25": 2 * HOUR, "2026-11-28": HOUR},
        other: {"2026-11-28": HOUR},
    }
    assert store.load_times("2026-11-28", "2026-11-28") == {
        session: {"2026-11-28": HOUR},
        other: {"2026-11-28": HOUR},
    }
    assert store.load_day_times("2026-11-01", "2026-11-30") == {
        "2026-11-25": 2 * HOUR,
        "2026-11-28": 2 * HOUR,
    }
    assert store.load_sums(("2026-11-28", "2026-11-28")) == {
        ("A", "x"): HOUR,
        ("B", ""): HOUR,
    }
    assert store.load_sums(("2026-11-25", "2026-11-25")) == {("A", "x"): 2 * HOUR}
    assert store.load_sums() == {("A", "x"): 3 * HOUR, ("B", ""): HOUR}


def test_record_without_other_times_only_gets_other_texts(store, path):
    start = ms(2026, 11, 28, 10)
    first = [
        (start, start + MINUTE, "A", ""),
        (start + HOUR, start + HOUR + MINUTE, "B", ""),
    ]
    session = store.add_session(Source.AUTO, first, EAST8)
    read = parts(store, session)
    # Its session was saved again with more time since it was read.
    again = [
        (start, start + 2 * MINUTE, "A", ""),
        (start + HOUR, start + HOUR + 5 * MINUTE, "B", ""),
    ]
    store.add_session(Source.AUTO, again, EAST8, session_id=session)
    before, changes = rows(path), store.changes
    record = read["A", ""]
    # Nothing is different, so nothing is written.
    store.edit_record(record, "A", "", None, None, EAST8)
    assert rows(path) == before
    assert store.changes == changes
    # Other texts are saved like change_record() does, with the times of the
    # file.
    store.edit_record(record, "C", "", None, None, EAST8)
    columns = "category, started_at, ended_at, duration_ms"
    assert rows(path, columns) == [
        ("C", start, start + 2 * MINUTE, 2 * MINUTE),
        ("B", start + HOUR, start + HOUR + 5 * MINUTE, 5 * MINUTE),
    ]
    # Also when it becomes one with another record of its session and day.
    record = read["B", ""]
    store.edit_record(record, "C", "", None, None, EAST8)
    assert rows(path, columns) == [("C", start, start + HOUR + 5 * MINUTE, 7 * MINUTE)]


@pytest.mark.parametrize(
    "different",
    [
        {"id": 99},
        # The other record of its session and day.
        {"id": 2},
        {"session_id": "other"},
        {"source": Source.MANUAL},
        {"category": "Z"},
        {"step": "Z"},
        {"day": "2026-11-27"},
    ],
)
def test_record_that_is_not_what_was_read_gets_no_other_time(store, path, different):
    start = ms(2026, 11, 28, 10)
    segments = [
        (start, start + MINUTE, "A", "x"),
        (start + HOUR, start + 2 * HOUR, "B", "y"),
    ]
    session = store.add_session(Source.AUTO, segments, EAST8)
    record = parts(store, session)["A", "x"]
    before, changes = everything(path), store.changes
    new = ms(2026, 11, 28, 8)
    with pytest.raises(RecordChangedError):
        store.edit_record(record._replace(**different), "A", "x", new, MINUTE, EAST8)
    assert everything(path) == before
    assert store.changes == changes
    # The record itself can still get it.
    store.edit_record(record, "A", "x", new, MINUTE, EAST8)
    assert everything(path) == with_times(before, record.id, "2026-11-28", new, MINUTE)


def test_record_does_not_get_the_day_and_texts_of_another_of_its_session(
    store, path
):
    midnight = ms(2026, 11, 29)
    session = store.add_session(
        Source.AUTO,
        [
            (midnight - HOUR, midnight + HOUR, "A", "x"),
            (midnight + HOUR, midnight + 2 * HOUR, "B", ""),
        ],
        EAST8,
    )
    # Another session has the same texts on the other day.
    store.add_session(
        Source.AUTO, [(midnight - 5 * HOUR, midnight - 4 * HOUR, "B", "")], EAST8
    )
    records = {
        (r.day, r.category): r for r in store.load_records() if r.session_id == session
    }
    yesterday = records["2026-11-28", "A"]
    today = records["2026-11-29", "A"]
    other = records["2026-11-29", "B"]
    before, changes = everything(path), store.changes
    morning = ms(2026, 11, 29, 9)
    # Becoming one would change the time that was given.
    for record, texts in (
        (yesterday, ("A", "x")),
        (today, ("B", "")),
        (other, ("A", "x")),
    ):
        with pytest.raises(RecordConflictError):
            store.edit_record(record, *texts, morning, HOUR, EAST8)
        assert everything(path) == before
        assert store.changes == changes
    # Not texts that only differ in case, or those of another session.
    store.edit_record(yesterday, "a", "x", morning, HOUR, EAST8)
    store.edit_record(other, "B", "", ms(2026, 11, 28, 9), HOUR, EAST8)
    assert rows(path, "category, step, day, started_at, duration_ms") == [
        ("a", "x", "2026-11-29", morning, HOUR),
        ("A", "x", "2026-11-29", midnight, HOUR),
        ("B", "", "2026-11-28", ms(2026, 11, 28, 9), HOUR),
        ("B", "", "2026-11-28", midnight - 5 * HOUR, HOUR),
    ]


@pytest.mark.parametrize(("start", "duration", "error"), INVALID_TIMES)
def test_time_that_no_record_can_have_changes_nothing(
    store, path, start, duration, error
):
    store.add_session(
        Source.MANUAL, [(ms(2026, 11, 28, 10), ms(2026, 11, 28, 11), "A", "x")], EAST8
    )
    (record,) = store.load_records()
    before, changes = everything(path), store.changes
    with pytest.raises(error):
        store.edit_record(record, "B", "y", start, duration, EAST8)
    assert everything(path) == before
    assert store.changes == changes


@pytest.mark.parametrize(
    "trigger",
    [
        "BEFORE UPDATE ON records BEGIN SELECT RAISE(ABORT, 'disk problem'); END",
        # The record is already changed when this fails, and the transaction
        # goes on.
        "AFTER UPDATE ON records BEGIN SELECT RAISE(FAIL, 'disk problem'); END",
    ],
)
def test_nothing_changes_if_changing_the_time_fails(store, path, trigger):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    connection = sqlite3.connect(path)
    connection.execute(f"CREATE TRIGGER fail {trigger}")
    connection.commit()
    before = everything(path)
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.edit_record(record, "B", "", 100, 50, UTC)
    assert everything(path) == before

    # It works once the problem is gone.
    connection.execute("DROP TRIGGER fail")
    connection.commit()
    connection.close()
    store.edit_record(record, "B", "", 100, 50, UTC)
    assert rows(path, "category, step, started_at, ended_at, duration_ms") == [
        ("A", "x", 0, 5, 5),
        ("B", "", 100, 150, 50),
    ]


@pytest.mark.parametrize("statement", ["BEGIN IMMEDIATE", "BEGIN"])
def test_time_is_not_changed_while_another_program_uses_the_file(
    store, path, statement
):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    before = everything(path)
    other = sqlite3.connect(path)
    other.execute(statement)
    # Reading is enough to keep everyone else from writing.
    assert len(other.execute("SELECT * FROM records").fetchall()) == 2
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        store.edit_record(record, "A", "y", 100, 50, UTC)
    other.rollback()
    other.close()
    assert everything(path) == before
    # Nothing is left of the first attempt.
    store.edit_record(record, "A", "y", 100, 50, UTC)
    assert everything(path) == with_times(before, record.id, "1970-01-01", 100, 50)


def test_other_programs_cannot_write_while_the_time_is_changed(store, path):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "A", "y")], UTC
    )
    record = parts(store, session)["A", "y"]
    other = sqlite3.connect(path, timeout=0)
    failed = []

    def write(statement):
        # After the record and the others of its session were compared with
        # what it gets, and before it is changed.
        if statement.startswith("UPDATE"):
            try:
                with other:
                    other.execute("UPDATE records SET duration_ms = 1000")
            except sqlite3.OperationalError as error:
                failed.append(str(error))

    store._db.set_trace_callback(write)
    try:
        store.edit_record(record, "A", "y", 100, 50, UTC)
    finally:
        store._db.set_trace_callback(None)
        other.close()
    assert failed == ["database is locked"]
    assert rows(path, "step, started_at, duration_ms") == [("x", 0, 5), ("y", 100, 50)]


@pytest.mark.parametrize("new", [("\ud800", "x"), ("A", "\udfff")])
def test_text_that_cannot_be_saved_changes_no_time(store, path, new):
    session = store.add_session(
        Source.MANUAL, [(0, 5, "A", "x"), (5, 9, "B", "y")], UTC
    )
    before, changes = everything(path), store.changes
    with pytest.raises(UnicodeEncodeError):
        store.edit_record(parts(store, session)["B", "y"], *new, 100, 50, UTC)
    assert everything(path) == before
    assert store.changes == changes


def test_text_that_is_not_valid_is_kept_when_the_time_is_changed(store, path):
    start = ms(2026, 11, 28, 10)
    bad = "CAST(x'ff' AS TEXT)"
    invalid = "CAST(x'41ff42' AS TEXT)"
    insert(path, bad, invalid, "'x'", "'2026-11-28'", start)
    insert(path, bad, invalid, "'x'", "'2026-11-27'", start)
    # Text that only looks the same when it is read.
    insert(path, bad, "'A�B'", "'x'", "'2026-11-26'", start)
    # A day that is not valid.
    insert(path, "'s'", "'C'", "''", bad, start)
    before = everything(path)
    records = {r.id: r for r in store.load_records()}
    assert records[2].category == records[3].category == "A�B"

    # It keeps its session and texts as they are in the file.
    later = ms(2026, 11, 26, 10)
    store.edit_record(records[2], "A�B", "x", later, 7, EAST8)
    after = with_times(before, 2, "2026-11-26", later, 7)
    assert everything(path) == after
    # They are compared as they are in the file too.
    records = {r.id: r for r in store.load_records()}
    with pytest.raises(RecordConflictError):
        store.edit_record(records[2], "A�B", "x", start + HOUR, 7, EAST8)
    assert everything(path) == after
    # A day that is not valid is replaced.
    store.edit_record(records[4], "C", "", start + MINUTE, 7, EAST8)
    assert everything(path) == with_times(after, 4, "2026-11-28", start + MINUTE, 7)


# Adding a record.


def test_new_record_is_a_manual_session_of_its_own(store, path):
    start = ms(2026, 11, 28, 10)
    old = store.add_session(Source.AUTO, [(start, start + HOUR, "A", "x")], EAST8)
    store.save_unfinished("open", [(start, start + 7, "A", "x")])
    before = everything(path)
    new = ms(2026, 11, 28, 20, 30)
    record = store.add_record("A", "x", new, 90 * MINUTE, EAST8)
    assert type(record.source) is Source
    assert record[2:] == (
        Source.MANUAL,
        "A",
        "x",
        "2026-11-28",
        new,
        new + 90 * MINUTE,
        90 * MINUTE,
    )
    assert record.session_id not in (old, "open")
    assert store.load_records() == [
        record,
        *(r for r in store.load_records() if r.session_id == old),
    ]
    after = everything(path)
    assert after["records"][:-1] == before["records"]
    assert after["unfinished"] == before["unfinished"]
    # The same again is another session.
    again = store.add_record("A", "x", new, 90 * MINUTE, EAST8)
    assert again.session_id != record.session_id
    assert again.id != record.id
    assert len(rows(path)) == 3


def test_texts_of_a_new_record_are_saved_exactly(store, path):
    text = "'); DROP TABLE records; --绘画\U0001f3a8 a&b "
    store.add_record(text, text, 0, 1, UTC)
    store.add_record("", "", 1, 1, UTC)
    assert rows(path, "category, step") == [(text, text), ("", "")]


def test_times_include_a_new_record(store):
    start = ms(2026, 11, 28, 10)
    session = store.add_session(Source.MANUAL, [(start, start + HOUR, "A", "x")], EAST8)
    record = store.add_record("A", "x", ms(2026, 11, 27, 22), 2 * HOUR, EAST8)
    assert store.load_times("2026-11-27", "2026-11-28") == {
        session: {"2026-11-28": HOUR},
        record.session_id: {"2026-11-27": 2 * HOUR},
    }
    assert store.load_sums() == {("A", "x"): 3 * HOUR}
    assert store.load_day_times("2026-11-01", "2026-11-30") == {
        "2026-11-27": 2 * HOUR,
        "2026-11-28": HOUR,
    }


@pytest.mark.parametrize(("start", "duration", "error"), INVALID_TIMES)
def test_time_that_no_record_can_have_adds_nothing(store, path, start, duration, error):
    store.add_session(Source.MANUAL, [(0, 5, "A", "x")], UTC)
    before, changes = everything(path), store.changes
    with pytest.raises(error):
        store.add_record("A", "x", start, duration, EAST8)
    assert everything(path) == before
    assert store.changes == changes


def test_nothing_is_added_if_saving_a_new_record_fails(store, path):
    store.add_session(Source.MANUAL, [(0, 5, "A", "x")], UTC)
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TRIGGER fail AFTER INSERT ON records "
        "BEGIN SELECT RAISE(FAIL, 'disk problem'); END"
    )
    connection.commit()
    before = everything(path)
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.add_record("B", "", 100, 50, UTC)
    assert everything(path) == before
    connection.execute("DROP TRIGGER fail")
    connection.commit()
    connection.close()

    before, changes = everything(path), store.changes
    with pytest.raises(UnicodeEncodeError):
        store.add_record("\ud800", "", 100, 50, UTC)
    assert everything(path) == before
    assert store.changes == changes


# Changing or deleting several records at once.


def three_sessions(store):
    """Save three sessions with one record each, and return their records in
    the order of their starts."""
    start = ms(2026, 11, 28, 10)
    for number, texts in enumerate([("", ""), ("A", "x"), ("", "")]):
        begin = start + number * HOUR
        store.add_session(Source.AUTO, [(begin, begin + MINUTE, *texts)], EAST8)
    return sorted(store.load_records(), key=lambda record: record.started_at)


def test_records_get_the_same_texts_together(store, path):
    records = three_sessions(store)
    store.change_records(records, "B", "y")
    columns = "id, category, step, started_at, duration_ms"
    assert rows(path, columns) == [
        (r.id, "B", "y", r.started_at, r.duration_ms) for r in records
    ]


@pytest.mark.parametrize("reverse", [False, True])
def test_selected_records_that_become_one_are_changed_together(store, path, reverse):
    start = ms(2026, 11, 28, 10)
    segments = [
        (start, start + MINUTE, "X", ""),
        (start + HOUR, start + HOUR + 2 * MINUTE, "Z", ""),
    ]
    session = store.add_session(Source.AUTO, segments, EAST8)
    selected = list(parts(store, session).values())
    if reverse:
        selected.reverse()
    store.change_records(selected, "Z", "")
    columns = "category, started_at, ended_at, duration_ms"
    assert rows(path, columns) == [("Z", start, start + HOUR + 2 * MINUTE, 3 * MINUTE)]


@pytest.mark.parametrize("wrong", [0, 1, 2])
def test_no_record_is_changed_if_one_is_not_what_was_read(store, path, wrong):
    records = three_sessions(store)
    before, changes = everything(path), store.changes
    records[wrong] = records[wrong]._replace(step="other")
    with pytest.raises(RecordChangedError):
        store.change_records(records, "B", "y")
    assert everything(path) == before
    assert store.changes == changes


def test_no_record_is_changed_if_saving_one_fails(store, path):
    records = three_sessions(store)
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TRIGGER fail BEFORE UPDATE ON records WHEN OLD.id = 3 "
        "BEGIN SELECT RAISE(FAIL, 'disk problem'); END"
    )
    connection.commit()
    connection.close()
    before = everything(path)
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.change_records(records, "B", "y")
    assert everything(path) == before


@pytest.mark.parametrize(
    ("category", "step", "expected"),
    [
        (None, "y", [("", "y"), ("A", "y"), ("", "y")]),
        ("B", None, [("B", ""), ("B", "x"), ("B", "")]),
    ],
)
def test_none_keeps_the_category_or_step_of_each_record(
    store, path, category, step, expected
):
    records = three_sessions(store)
    store.change_records(records, category, step)
    columns = "id, category, step, started_at, duration_ms"
    assert rows(path, columns) == [
        (r.id, *texts, r.started_at, r.duration_ms)
        for r, texts in zip(records, expected)
    ]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    ("labels", "category", "step", "expected"),
    [
        # The same category, and the step that one of them has.
        ([("X", "s"), ("X", "t")], None, "t", [("X", "t")]),
        # The same step, and another category for both.
        ([("X", "s"), ("Y", "s")], "Z", None, [("Z", "s")]),
        # They keep different categories, so they stay two.
        ([("X", "s"), ("Y", "s")], None, "t", [("X", "t"), ("Y", "t")]),
    ],
)
def test_selected_records_that_keep_a_text_and_become_one_are_changed_together(
    store, path, reverse, labels, category, step, expected
):
    start = ms(2026, 11, 28, 10)
    segments = [
        (start, start + MINUTE, *labels[0]),
        (start + HOUR, start + HOUR + 2 * MINUTE, *labels[1]),
    ]
    session = store.add_session(Source.AUTO, segments, EAST8)
    selected = list(parts(store, session).values())
    if reverse:
        selected.reverse()
    store.change_records(selected, category, step)
    if len(expected) == 1:
        # One record with all of the time.
        whole = (start, start + HOUR + 2 * MINUTE, 3 * MINUTE)
        assert rows(path, "category, step, started_at, ended_at, duration_ms") == [
            (*expected[0], *whole)
        ]
    else:
        assert rows(path, "category, step, duration_ms") == [
            (*texts, duration)
            for texts, duration in zip(expected, (MINUTE, 2 * MINUTE))
        ]


@pytest.mark.parametrize("wrong", [0, 1, 2])
@pytest.mark.parametrize(("category", "step"), [(None, "y"), ("B", None)])
def test_no_record_keeps_or_changes_a_text_if_one_is_not_what_was_read(
    store, path, wrong, category, step
):
    records = three_sessions(store)
    before, changes = everything(path), store.changes
    records[wrong] = records[wrong]._replace(step="other")
    with pytest.raises(RecordChangedError):
        store.change_records(records, category, step)
    assert everything(path) == before
    assert store.changes == changes


def test_records_are_deleted_together(store, path):
    records = three_sessions(store)
    before = everything(path)
    store.delete_records([records[0], records[2]])
    assert everything(path) == without(before, records[0].id, records[2].id)


@pytest.mark.parametrize("wrong", [0, 1, 2])
def test_no_record_is_deleted_if_one_is_not_what_was_read(store, path, wrong):
    records = three_sessions(store)
    before, changes = everything(path), store.changes
    records[wrong] = records[wrong]._replace(session_id="other")
    with pytest.raises(RecordChangedError):
        store.delete_records(records)
    assert everything(path) == before
    assert store.changes == changes


def test_no_record_is_deleted_if_deleting_one_fails(store, path):
    records = three_sessions(store)
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TRIGGER fail AFTER DELETE ON records WHEN OLD.id = 3 "
        "BEGIN SELECT RAISE(FAIL, 'disk problem'); END"
    )
    connection.commit()
    connection.close()
    before = everything(path)
    with pytest.raises(sqlite3.Error, match="disk problem"):
        store.delete_records(records)
    assert everything(path) == before


def test_no_records_are_neither_changed_nor_deleted(store, path):
    three_sessions(store)
    before, changes = everything(path), store.changes
    store.change_records([], "B", "y")
    store.delete_records([])
    assert everything(path) == before
    assert store.changes == changes
