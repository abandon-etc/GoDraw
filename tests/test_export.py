import csv
import sqlite3
from datetime import date, datetime

import pytest
from sessions import Clock

from godraw import export as export_module
from godraw.export import Kind, export
from godraw.records import RecordStore, Source
from godraw.session import Session

DAY = date(2026, 12, 9)
MINUTE = 60_000
HOUR = 60 * MINUTE
START = 1_800_000_000_000
HEADER = ["日期", "开始", "结束", "时长（分钟）", "分类", "进度", "来源"]
TABLE = "GoDraw 记录 2026-12-09.csv"
FILE = "GoDraw 记录 2026-12-09.db"


@pytest.fixture
def store(tmp_path):
    store = RecordStore(tmp_path / "data" / "records.db")
    yield store
    store.close()


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "chosen"
    folder.mkdir()
    return folder


def clock_text(ms):
    return datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S")


def day_of(ms):
    return datetime.fromtimestamp(ms / 1000).date().isoformat()


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.reader(file))


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_table_has_every_record_with_the_oldest_first(store, folder):
    later = START + 30 * HOUR
    store.add_session(Source.AUTO, [(later, later + 90 * 1000, "", "")])
    store.add_session(
        Source.MANUAL,
        [(START, START + HOUR, "人物", "线稿"), (START + HOUR, START + 2 * HOUR, "人物", "")],
    )
    path = export(store, folder, Kind.TABLE, DAY)
    assert path == folder / TABLE
    assert read(path) == [
        HEADER,
        [day_of(START), clock_text(START), clock_text(START + HOUR), "60.00", "人物", "线稿", "手动"],
        [day_of(START), clock_text(START + HOUR), clock_text(START + 2 * HOUR), "60.00", "人物", "", "手动"],
        [day_of(later), clock_text(later), clock_text(later + 90 * 1000), "1.50", "练习", "", "自动"],
    ]


def test_table_opens_in_spreadsheet_programs_without_broken_text(store, folder):
    store.add_session(Source.MANUAL, [(START, START + HOUR, "人物", "")])
    data = export(store, folder, Kind.TABLE, DAY).read_bytes()
    # Excel only reads it as UTF-8 with the mark.
    assert data.startswith(b"\xef\xbb\xbf")
    assert "人物".encode() in data
    assert data.count(b"\r\n") == 2


def test_table_keeps_names_with_commas_quotes_and_lines(store, folder):
    name = 'a,"b"\nc'
    store.add_session(Source.MANUAL, [(START, START + HOUR, name, "x;y")])
    rows = read(export(store, folder, Kind.TABLE, DAY))
    assert rows[1][4:6] == [name, "x;y"]


@pytest.mark.parametrize(
    "name",
    # Also the full-width ones, which some languages of Windows run too.
    ["=1+1", "+1", "-1", "@A1", "\tx", "\rx", "\n=1+1", "＝1+1", "＋1", "－1", "＠A1"],
)
def test_names_are_not_run_as_formulas(store, folder, name):
    store.add_session(Source.MANUAL, [(START, START + HOUR, name, name)])
    rows = read(export(store, folder, Kind.TABLE, DAY))
    assert rows[1][4:6] == ["'" + name] * 2


def test_step_without_a_category_is_not_called_like_no_selection(store, folder):
    store.add_session(Source.MANUAL, [(START, START + HOUR, "", "x")])
    rows = read(export(store, folder, Kind.TABLE, DAY))
    assert rows[1][4:6] == ["", "x"]


@pytest.mark.parametrize("kind", list(Kind))
def test_file_is_written_in_the_folder_until_it_is_complete(
    store, folder, monkeypatch, kind
):
    """So that it can be renamed, also on another drive than the app."""
    seen = []
    copy_to, write_table = store.copy_to, export_module._write_table

    def copy(path):
        seen.append(names(folder))
        copy_to(path)

    def write(store, path):
        seen.append(names(folder))
        write_table(store, path)

    monkeypatch.setattr(store, "copy_to", copy)
    monkeypatch.setattr(export_module, "_write_table", write)
    path = export(store, folder, kind, DAY)
    [during] = seen
    assert len(during) == 1 and during[0].endswith(".part")
    assert names(folder) == [path.name]


def test_other_names_stay_as_they_are(store, folder):
    store.add_session(Source.MANUAL, [(START, START + HOUR, "a=1", "'x")])
    rows = read(export(store, folder, Kind.TABLE, DAY))
    assert rows[1][4:6] == ["a=1", "'x"]


def test_table_of_no_records_has_only_the_names_of_the_columns(store, folder):
    # Nor the time that is not finished yet, like in the list of records.
    store.save_unfinished("later", [(START, START + HOUR, "B", "")])
    assert read(export(store, folder, Kind.TABLE, DAY)) == [HEADER]


def test_copy_has_everything_that_the_file_has(store, folder):
    store.add_session(Source.MANUAL, [(START, START + HOUR, "人物", "线稿")])
    store.save_unfinished("later", [(START + 2 * HOUR, START + 3 * HOUR, "B", "")])
    path = export(store, folder, Kind.FILE, DAY)
    assert path == folder / FILE
    copy = RecordStore(path)
    try:
        assert copy.load_records() == store.load_records()
        assert copy.load_unfinished() == store.load_unfinished()
    finally:
        copy.close()


@pytest.mark.parametrize("kind, name", [(Kind.TABLE, TABLE), (Kind.FILE, FILE)])
def test_files_that_are_there_are_never_replaced(store, folder, kind, name):
    stem, suffix = name.rsplit(".", 1)
    (folder / name).write_bytes(b"mine")
    (folder / f"{stem} (3).{suffix}").write_bytes(b"also mine")
    made = [export(store, folder, kind, DAY) for _ in range(3)]
    assert [path.name for path in made] == [
        f"{stem} (2).{suffix}",
        f"{stem} (4).{suffix}",
        f"{stem} (5).{suffix}",
    ]
    assert (folder / name).read_bytes() == b"mine"
    assert (folder / f"{stem} (3).{suffix}").read_bytes() == b"also mine"
    assert len(names(folder)) == 5


def test_a_file_that_is_made_meanwhile_is_not_replaced(store, folder, monkeypatch):
    rename = export_module.Path.rename

    def first_taken(self, target):
        # Another program makes it just before.
        if not target.exists() and target.name == TABLE:
            target.write_bytes(b"other")
        return rename(self, target)

    monkeypatch.setattr(export_module.Path, "rename", first_taken)
    path = export(store, folder, Kind.TABLE, DAY)
    assert path.name == "GoDraw 记录 2026-12-09 (2).csv"
    assert (folder / TABLE).read_bytes() == b"other"
    assert names(folder) == sorted([TABLE, path.name])


@pytest.mark.parametrize("error", [PermissionError, FileNotFoundError])
def test_other_errors_of_renaming_are_not_tried_again(store, folder, monkeypatch, error):
    """Such as a path that is too long once the file has its name."""
    calls = []

    def fail(self, target):
        calls.append(target)
        # Trying again would never end.
        assert len(calls) == 1
        raise error("cannot")

    monkeypatch.setattr(export_module.Path, "rename", fail)
    with pytest.raises(error):
        export(store, folder, Kind.TABLE, DAY)
    assert len(calls) == 1
    assert names(folder) == []


def test_nothing_is_left_when_reading_fails(store, folder, monkeypatch):
    (folder / "other.txt").write_bytes(b"x")

    def fail(*args, **kwargs):
        raise sqlite3.DataError("damaged")

    monkeypatch.setattr(store, "load_records", fail)
    with pytest.raises(sqlite3.DataError):
        export(store, folder, Kind.TABLE, DAY)
    monkeypatch.setattr(store, "copy_to", fail)
    with pytest.raises(sqlite3.DataError):
        export(store, folder, Kind.FILE, DAY)
    assert names(folder) == ["other.txt"]


def test_nothing_is_left_when_writing_fails(store, folder, monkeypatch):
    store.add_session(Source.MANUAL, [(START, START + HOUR, "A", "")])
    store.add_session(Source.MANUAL, [(START + 2 * HOUR, START + 3 * HOUR, "B", "")])
    row = export_module._row
    written = []

    def full_disk(record):
        written.append(record)
        if len(written) == 2:
            raise OSError("The disk is full.")
        return row(record)

    monkeypatch.setattr(export_module, "_row", full_disk)
    with pytest.raises(OSError):
        export(store, folder, Kind.TABLE, DAY)
    assert len(written) == 2
    assert names(folder) == []


def test_folder_that_is_gone_is_not_made_again(store, tmp_path):
    gone = tmp_path / "gone"
    for kind in Kind:
        with pytest.raises(OSError):
            export(store, gone, kind, DAY)
    assert not gone.exists()


def test_times_that_a_damaged_file_has_do_not_stop_the_table(store, folder):
    store.add_session(Source.MANUAL, [(START, START + HOUR, "A", "")])
    file = sqlite3.connect(folder.parent / "data" / "records.db")
    with file:
        file.execute("UPDATE records SET started_at = ?, day = '=x'", (-(10**18),))
    file.close()
    rows = read(export(store, folder, Kind.TABLE, DAY))
    assert rows[1][0] == "'=x"
    assert rows[1][2:4] == [clock_text(START + HOUR), "60.00"]


def test_session_names_the_file_after_the_day_of_its_clock(store, folder):
    clock = Clock()
    session = Session(store, clock)
    store.add_session(Source.MANUAL, [(START, START + HOUR, "A", "")])
    path = session.export(folder, Kind.TABLE)
    assert path.name == f"GoDraw 记录 {session.today().isoformat()}.csv"
    assert len(read(path)) == 2
    # Also a copy of the file.
    path = session.export(folder, Kind.FILE)
    assert path.name == f"GoDraw 记录 {session.today().isoformat()}.db"
    copy = RecordStore(path)
    try:
        assert copy.load_records() == store.load_records()
    finally:
        copy.close()
