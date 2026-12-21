import shutil
import sqlite3
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import QSettings
from sessions import Clock
from settings_files import after_restart, in_use

from godraw import backup
from godraw.backup import KEPT, Backups, back_up
from godraw.days import use_day_start
from godraw.records import SCHEMA_VERSION, RecordStore, Source
from godraw.session import Session
from godraw.settings import Settings

DAY = date(2026, 12, 8)
HOUR = 3_600_000
START = 1_800_000_000_000
SETTINGS = b"[General]\nautomatic_timing=true\n"
INI = QSettings.Format.IniFormat


@pytest.fixture
def data(tmp_path):
    """The folder of the app, with records and settings."""
    folder = tmp_path / "data"
    store = RecordStore(folder / "records.db")
    store.add_session(Source.MANUAL, [(START, START + HOUR, "A", "x")])
    store.add_session(Source.AUTO, [(START + 2 * HOUR, START + 3 * HOUR, "", "")])
    store.save_unfinished("later", [(START + 4 * HOUR, START + 5 * HOUR, "B", "")])
    (folder / "settings.ini").write_bytes(SETTINGS)
    yield store, folder / "settings.ini"
    store.close()


def rows(path, table="records"):
    """Return everything of a table of a file, which is closed again."""
    file = sqlite3.connect(path)
    try:
        found = file.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
        (version,) = file.execute("PRAGMA user_version").fetchone()
    finally:
        file.close()
    assert version == SCHEMA_VERSION
    return found


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def make_days(folder, count, last=DAY - timedelta(days=1)):
    """Make copies for this many days up to the last one, and return them."""
    made = []
    for back in reversed(range(count)):
        day = folder / (last - timedelta(days=back)).isoformat()
        day.mkdir(parents=True)
        (day / "records.db").write_bytes(b"old")
        (day / "settings.ini").write_bytes(b"old")
        made.append(day)
    return made


def test_copy_has_the_records_and_the_settings(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    made = back_up(store, settings, folder, DAY)
    assert made == folder / "2026-12-08"
    assert names(folder) == ["2026-12-08"]
    assert names(made) == ["records.db", "settings.ini"]
    original = settings.with_name("records.db")
    for table in ("records", "unfinished"):
        assert rows(made / "records.db", table) == rows(original, table)
    assert len(rows(made / "records.db")) == 2
    assert (made / "settings.ini").read_bytes() == SETTINGS


def test_copy_can_be_used_as_the_records(data, tmp_path):
    store, settings = data
    made = back_up(store, settings, tmp_path / "copies", DAY)
    copy = RecordStore(made / "records.db")
    try:
        assert copy.load_records() == store.load_records()
        assert copy.load_unfinished() == store.load_unfinished()
    finally:
        copy.close()


def test_copy_is_not_kept_open_and_does_not_follow_the_records(data, tmp_path):
    store, settings = data
    made = back_up(store, settings, tmp_path / "copies", DAY)
    before = (made / "records.db").read_bytes()
    # The records can still be used, and what is saved later is not copied.
    store.add_session(Source.MANUAL, [(START + 6 * HOUR, START + 7 * HOUR, "", "")])
    assert len(store.load_records()) == 3
    assert (made / "records.db").read_bytes() == before
    # Windows would not remove a file that is still open.
    (made / "records.db").unlink()


def test_a_day_is_only_copied_once(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    made = back_up(store, settings, folder, DAY)
    before = {path.name: path.read_bytes() for path in made.iterdir()}
    store.add_session(Source.MANUAL, [(START + 6 * HOUR, START + 7 * HOUR, "", "")])
    settings.write_bytes(b"other")
    assert back_up(store, settings, folder, DAY) is None
    assert names(folder) == ["2026-12-08"]
    assert {path.name: path.read_bytes() for path in made.iterdir()} == before


def test_each_day_gets_its_own_copy(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    first = back_up(store, settings, folder, DAY)
    store.add_session(Source.MANUAL, [(START + 6 * HOUR, START + 7 * HOUR, "", "")])
    second = back_up(store, settings, folder, DAY + timedelta(days=1))
    assert names(folder) == ["2026-12-08", "2026-12-09"]
    assert len(rows(first / "records.db")) == 2
    assert len(rows(second / "records.db")) == 3


def test_copy_without_settings_only_has_the_records(data, tmp_path):
    store, settings = data
    settings.unlink()
    made = back_up(store, settings, tmp_path / "copies", DAY)
    assert names(made) == ["records.db"]


@pytest.mark.parametrize("extra", [0, 1, 5])
def test_only_the_latest_days_are_kept(data, tmp_path, extra):
    store, settings = data
    folder = tmp_path / "copies"
    old = make_days(folder, KEPT - 1 + extra)
    made = back_up(store, settings, folder, DAY)
    kept = [path.name for path in old[extra:]] + [made.name]
    assert names(folder) == kept
    assert len(kept) == KEPT == 30
    # The ones that stay are as they were.
    for path in old[extra:]:
        assert (path / "records.db").read_bytes() == b"old"
        assert (path / "settings.ini").read_bytes() == b"old"


def test_fewer_days_are_all_kept(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    old = make_days(folder, KEPT - 2)
    back_up(store, settings, folder, DAY)
    assert len(names(folder)) == KEPT - 1
    assert all(path.is_dir() for path in old)


def test_nothing_else_in_the_folder_is_removed(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    make_days(folder, KEPT + 3)
    # Things of the user, which are older than every copy.
    (folder / "notes.txt").write_bytes(b"mine")
    (folder / "2000-01-01").write_bytes(b"a file")
    for name in ("2000-01-02", "20000103", "2000-1-4", "2000-01-05 photos"):
        (folder / name).mkdir()
        (folder / name / "photo.png").write_bytes(b"mine")
    # A folder with records that also has something else in it.
    mixed = folder / "2000-01-06"
    mixed.mkdir()
    (mixed / "records.db").write_bytes(b"old")
    (mixed / "photo.png").write_bytes(b"mine")
    back_up(store, settings, folder, DAY)
    assert (folder / "notes.txt").read_bytes() == b"mine"
    assert (folder / "2000-01-01").read_bytes() == b"a file"
    for name in ("2000-01-02", "20000103", "2000-1-4", "2000-01-05 photos"):
        assert (folder / name / "photo.png").read_bytes() == b"mine"
    assert (mixed / "photo.png").read_bytes() == b"mine"
    days = [name for name in names(folder) if name.startswith("2026")]
    assert len(days) == KEPT and days[-1] == "2026-12-08"


def test_old_copy_that_is_in_use_stays_and_the_new_one_is_made(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    old = make_days(folder, KEPT + 2)
    # As if the user looks at it with another program. Windows then does not
    # remove the file.
    with open(old[0] / "records.db", "rb"):
        made = back_up(store, settings, folder, DAY)
    assert made == folder / "2026-12-08"
    assert len(rows(made / "records.db")) == 2
    # The one in use is still whole, and the others that were too old are gone.
    assert names(old[0]) == ["records.db", "settings.ini"]
    assert names(folder) == [old[0].name] + [path.name for path in old[3:]] + [made.name]
    # It is removed with the next copy.
    back_up(store, settings, folder, DAY + timedelta(days=1))
    assert names(folder) == [path.name for path in old[4:]] + ["2026-12-08", "2026-12-09"]


def test_copy_of_a_day_before_all_others_is_kept(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    # The clock was ahead once, which left copies of days that are still to come.
    later = make_days(folder, KEPT, last=DAY + timedelta(days=60))
    made = back_up(store, settings, folder, DAY)
    assert made == folder / "2026-12-08" and made.is_dir()
    assert len(rows(made / "records.db")) == 2
    assert names(folder) == [made.name] + [path.name for path in later[1:]]
    # Not made again, and still there.
    assert back_up(store, settings, folder, DAY) is None
    assert len(names(folder)) == KEPT and made.is_dir()


@pytest.mark.parametrize("broken", ["records", "damaged", "settings"])
def test_copy_that_fails_leaves_nothing_and_removes_nothing(
    data, tmp_path, monkeypatch, broken
):
    store, settings = data
    folder = tmp_path / "copies"
    old = make_days(folder, KEPT + 2)
    error = sqlite3.OperationalError if broken == "damaged" else OSError

    def fail(*args):
        if broken == "damaged":
            # SQLite got this far.
            part = folder / "2026-12-08.part"
            (part / "records.db").write_bytes(b"half")
            (part / "records.db-journal").write_bytes(b"half")
        raise error("no room")

    if broken == "settings":
        monkeypatch.setattr(shutil, "copyfile", fail)
    else:
        monkeypatch.setattr(RecordStore, "copy_to", fail)
    with pytest.raises(error, match="no room"):
        back_up(store, settings, folder, DAY)
    assert names(folder) == [path.name for path in old]
    monkeypatch.undo()
    # The next try works.
    assert back_up(store, settings, folder, DAY) == folder / "2026-12-08"
    assert len(names(folder)) == KEPT


def test_copy_that_was_interrupted_is_made_again(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    part = folder / "2026-12-08.part"
    part.mkdir(parents=True)
    (part / "records.db").write_bytes(b"half")
    # SQLite leaves this if the process ends while it writes the copy.
    (part / "records.db-journal").write_bytes(b"half")
    made = back_up(store, settings, folder, DAY)
    assert names(folder) == ["2026-12-08"]
    assert names(made) == ["records.db", "settings.ini"]
    assert len(rows(made / "records.db")) == 2
    assert (made / "settings.ini").read_bytes() == SETTINGS


def test_interrupted_copy_with_something_else_in_it_is_made_again(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    part = folder / "2026-12-08.part"
    part.mkdir(parents=True)
    (part / "records.db").write_bytes(b"half")
    (part / "notes.txt").write_bytes(b"mine")
    made = back_up(store, settings, folder, DAY)
    assert names(folder) == ["2026-12-08"]
    assert names(made) == ["notes.txt", "records.db", "settings.ini"]
    assert len(rows(made / "records.db")) == 2
    assert (made / "notes.txt").read_bytes() == b"mine"


def test_folder_of_the_copies_is_made(data, tmp_path):
    store, settings = data
    folder = tmp_path / "a" / "b" / "copies"
    assert back_up(store, settings, folder, DAY) == folder / "2026-12-08"


def test_name_of_a_day_that_is_taken_is_left_alone(data, tmp_path):
    store, settings = data
    folder = tmp_path / "copies"
    folder.mkdir()
    (folder / "2026-12-08").write_bytes(b"a file of the user")
    assert back_up(store, settings, folder, DAY) is None
    assert (folder / "2026-12-08").read_bytes() == b"a file of the user"
    assert names(folder) == ["2026-12-08"]


def test_copies_are_the_folders_named_like_a_day_with_records(tmp_path, monkeypatch):
    for name in ("2026-12-07", "2026-12-06", "2026-12-05", "20261204", "x"):
        (tmp_path / name).mkdir()
    for name in ("2026-12-07", "2026-12-06", "20261204", "x"):
        (tmp_path / name / "records.db").write_bytes(b"")
    (tmp_path / "2026-12-03").write_bytes(b"")
    # Not records, but a folder with that name.
    (tmp_path / "2026-12-02" / "records.db").mkdir(parents=True)
    wanted = [tmp_path / "2026-12-06", tmp_path / "2026-12-07"]
    assert backup.copies(tmp_path) == wanted
    assert backup.copies(tmp_path / "missing") == []
    # In the order of the days, whatever the order of the file system is.
    listed = sorted(tmp_path.iterdir(), reverse=True)
    monkeypatch.setattr(type(tmp_path), "iterdir", lambda self: iter(listed))
    assert backup.copies(tmp_path) == wanted


@pytest.mark.parametrize("name", ["copies", "my copies, old; new", "备份 文件夹"])
def test_folder_for_the_copies_is_a_setting(app, tmp_path, name):
    path = tmp_path / "settings.ini"
    settings = Settings(path)
    # None is the folder that GoDraw chooses.
    assert settings.backup_folder is None
    changes = []
    settings.changed.connect(lambda: changes.append(settings.backup_folder))
    settings.backup_folder = tmp_path / name
    assert settings.backup_folder == tmp_path / name
    assert changes == [tmp_path / name]
    settings.save()
    assert Settings(path).backup_folder == tmp_path / name
    settings.backup_folder = None
    assert settings.backup_folder is None
    settings.save()
    assert Settings(path).backup_folder is None
    assert "backup_folder=\n" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "line",
    [
        "backup_folder=",
        "backup_folder=copies",
        "backup_folder=..\\\\copies",
        # Where that is depends on the folder that the drive is in now.
        "backup_folder=C:copies",
        "backup_folder=a, b",
        "backup_folder=@Invalid()",
        "other=1",
    ],
)
def test_folder_that_is_not_a_whole_path_is_not_used(app, tmp_path, line):
    path = tmp_path / "settings.ini"
    path.write_text(f"[General]\ntransparency=40\n{line}\n", encoding="utf-8")
    settings = Settings(path)
    assert settings.backup_folder is None
    assert settings.transparency == 40


# What the page of the settings uses.


def noon(day):
    return round(datetime(day.year, day.month, day.day, 12).timestamp() * 1000)


@pytest.fixture
def clock():
    clock = Clock()
    clock.wall = noon(DAY)
    return clock


@pytest.fixture
def settings(app, data):
    return Settings(data[1])


@pytest.fixture
def backups(data, settings, clock):
    store, file = data
    return Backups(Session(store, clock), settings, file.parent)


def test_copies_go_into_a_folder_next_to_the_records_at_first(backups, data):
    folder = data[1].parent / "backups"
    assert backups.folder == folder
    assert not backups.chosen
    # Nothing was tried yet.
    assert backups.day is None and not backups.failed
    assert not folder.exists()
    backups.back_up()
    assert names(folder) == ["2026-12-08"]
    assert names(folder / "2026-12-08") == ["records.db", "settings.ini"]
    assert rows(folder / "2026-12-08" / "records.db") == rows(data[1].parent / "records.db")
    assert backups.day == DAY and not backups.failed
    assert backups.folder == folder and not backups.chosen


def test_chosen_folder_is_kept_and_gets_a_copy_at_once(
    backups, settings, data, tmp_path
):
    mine = tmp_path / "my copies"
    backups.choose(mine)
    assert settings.backup_folder == mine
    assert backups.folder == mine and backups.chosen
    assert names(mine) == ["2026-12-08"]
    assert names(mine / "2026-12-08") == ["records.db", "settings.ini"]
    assert backups.day == DAY and not backups.failed
    # The settings of the copy already have the choice.
    copied = QSettings(str(mine / "2026-12-08" / "settings.ini"), INI)
    assert copied.value("backup_folder") == str(mine)
    # Nothing goes to where the copies were at first.
    assert not (data[1].parent / "backups").exists()
    backups.back_up()
    assert not (data[1].parent / "backups").exists()
    # Another run finds it.
    settings.save()
    assert Settings(data[1]).backup_folder == mine


def test_folder_of_the_setting_is_used(backups, settings, tmp_path):
    settings.backup_folder = tmp_path / "from the file"
    assert backups.chosen and backups.folder == tmp_path / "from the file"
    backups.back_up()
    assert names(tmp_path / "from the file") == ["2026-12-08"]


def test_going_back_keeps_the_copies_in_the_chosen_folder(
    backups, settings, data, clock, tmp_path
):
    mine = tmp_path / "my copies"
    backups.choose(mine)
    clock.wall = noon(DAY + timedelta(days=1))
    backups.choose(None)
    assert settings.backup_folder is None
    folder = data[1].parent / "backups"
    assert backups.folder == folder and not backups.chosen
    assert names(folder) == ["2026-12-09"]
    assert backups.day == DAY + timedelta(days=1)
    assert names(mine) == ["2026-12-08"]
    assert names(mine / "2026-12-08") == ["records.db", "settings.ini"]


def test_copy_that_fails_is_said_and_has_no_day(backups, settings, tmp_path):
    backups.back_up()
    assert backups.day == DAY
    (tmp_path / "taken").write_bytes(b"a file")
    backups.choose(tmp_path / "taken" / "copies")
    assert backups.failed and backups.day is None
    # The choice stays, so that the user sees where it failed.
    assert backups.chosen and backups.folder == tmp_path / "taken" / "copies"
    assert settings.backup_folder == tmp_path / "taken" / "copies"
    assert (tmp_path / "taken").read_bytes() == b"a file"
    backups.back_up()
    assert backups.failed and backups.day is None
    backups.choose(tmp_path / "free")
    assert not backups.failed and backups.day == DAY
    assert names(tmp_path / "free") == ["2026-12-08"]


def test_day_is_the_one_of_the_last_copy(backups, clock):
    backups.back_up()
    clock.wall = noon(DAY + timedelta(days=2))
    # Only when it is tried again.
    assert backups.day == DAY
    backups.back_up()
    assert backups.day == DAY + timedelta(days=2)
    assert names(backups.folder) == ["2026-12-08", "2026-12-10"]


# Telling the user that a copy failed, also without the page.


def test_failed_copy_is_told_once_a_day(backups, settings, data, clock, tmp_path):
    store, file = data
    # Nothing was tried, and then it worked.
    assert not backups.warn()
    backups.back_up()
    assert not backups.warn()
    assert settings.backup_warned == ""
    (tmp_path / "taken").write_bytes(b"a file")
    settings.backup_folder = tmp_path / "taken" / "copies"
    backups.back_up()
    assert backups.warn()
    assert settings.backup_warned == "2026-12-08"
    # Not again on that day, also after another try.
    assert not backups.warn()
    backups.back_up()
    assert not backups.warn()
    # Nor when the app is started again.
    settings.save()
    again = Backups(Session(store, clock), Settings(file), file.parent)
    again.back_up()
    assert again.failed and not again.warn()
    # But on the next day that it fails.
    clock.wall = noon(DAY + timedelta(days=1))
    backups.back_up()
    assert backups.warn() and not backups.warn()
    assert settings.backup_warned == "2026-12-09"
    # A copy that works is never told.
    clock.wall = noon(DAY + timedelta(days=2))
    backups.choose(None)
    assert not backups.failed and not backups.warn()
    assert settings.backup_warned == "2026-12-09"


def test_failed_copy_is_told_once_a_calendar_day(backups, settings, clock, tmp_path):
    use_day_start(4)
    (tmp_path / "taken").write_bytes(b"a file")
    settings.backup_folder = tmp_path / "taken" / "copies"
    clock.wall = noon(DAY) - 12 * HOUR + HOUR
    backups.back_up()
    assert backups.warn()
    # After midnight, although the day of the records begins at 4.
    assert settings.backup_warned == "2026-12-08"


def test_failed_copy_is_told_without_saving_settings_that_could_not_be_read(
    app, data, clock
):
    store, file = data
    assert file.read_bytes() == SETTINGS
    # Another program uses the settings when the app starts.
    with in_use(file):
        settings = Settings(file)
        backups = Backups(Session(store, clock), settings, file.parent)
        backups.back_up()
        assert backups.failed and not settings.readable

        assert backups.warn()

    # Nothing waits to be saved: with it, the settings that were not read
    # would be, and automatic timing would be off from then on.
    assert not settings.readable
    # So it is told again on that day, until the day can be kept.
    assert backups.warn()
    assert not settings.readable and settings.backup_warned == ""
    settings.save()
    # As it was, with the ends of lines of Windows.
    assert file.read_bytes().splitlines() == SETTINGS.splitlines()
    assert after_restart(file)[0]
    # Saving read them.
    assert settings.readable
    assert backups.warn() and not backups.warn()
    assert settings.backup_warned == "2026-12-08"
    settings.save()
    assert after_restart(file)[0]


def test_failed_copy_is_told_even_if_the_day_is_not_known(backups, settings, clock):
    # Windows cannot convert later times to local dates.
    clock.wall = noon(DAY) + 1000 * 366 * 24 * 3_600_000
    with pytest.raises(OSError):
        backups._session.today()
    backups.back_up()
    assert backups.failed
    # Each time, because no day can be kept.
    assert backups.warn() and backups.warn()
    assert settings.backup_warned == ""
    # Then as usual.
    clock.wall = noon(DAY)
    backups.back_up()
    assert not backups.failed and not backups.warn()


def test_day_of_the_last_warning_is_a_setting(app, tmp_path):
    path = tmp_path / "settings.ini"
    settings = Settings(path)
    assert settings.backup_warned == ""
    changes = []
    settings.changed.connect(lambda: changes.append(settings.backup_warned))
    settings.backup_warned = "2026-12-08"
    assert changes == ["2026-12-08"]
    settings.save()
    assert Settings(path).backup_warned == "2026-12-08"
    # Something else than one text is as if there was none.
    path.write_text("[General]\nbackup_warned=a, b\n", encoding="utf-8")
    assert Settings(path).backup_warned == ""
