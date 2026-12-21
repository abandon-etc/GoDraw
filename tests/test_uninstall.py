import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from godraw import uninstall
from godraw.file_lock import AlreadyLockedError, FileLock
from godraw.records import RecordStore
from godraw.uninstall import (
    UNINSTALL_KEY,
    discard,
    find_uninstaller,
    start_uninstaller,
)
from registry import REG_SZ, FakeRegistry

DATA = {
    "records.db": b"records",
    "records.db-journal": b"journal",
    "settings.ini": b"[General]\n",
    "backups/2026-12-19/records.db": b"copy",
}


@pytest.fixture(autouse=True)
def nothing_waits_for_a_lock(monkeypatch):
    monkeypatch.setattr("godraw.file_lock.TIMEOUT_S", 0)


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "GoDraw"
    for name, content in DATA.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)
    (folder / "records.db.lock").touch()
    return folder


@pytest.fixture
def bin(tmp_path):
    """Stands for the recycle bin. Nothing in kept can be moved into it."""

    class Bin:
        kept = ()
        place = tmp_path / "bin"

        def __call__(self, path):
            if path.name in self.kept:
                return False
            self.place.mkdir(exist_ok=True)
            path.rename(self.place / path.name)
            return True

        def names(self):
            return sorted(p.name for p in self.place.iterdir()) if self.place.exists() else []

    return Bin()


def files(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_records_settings_and_copies_go_to_the_recycle_bin(folder, bin):
    assert discard(folder, bin)
    # As they were, so that they can be put back.
    assert files(bin.place) == DATA
    assert not folder.exists()


def test_everything_else_in_the_folder_stays(folder, bin):
    # Such as the program, and copies in a folder that the user chose.
    others = {"app/GoDraw.exe": b"program", "copies/2026-12-19/records.db": b"copy"}
    for name, content in others.items():
        (folder / name).parent.mkdir(parents=True)
        (folder / name).write_bytes(content)
    assert discard(folder, bin)
    assert files(bin.place) == DATA
    assert files(folder) == others


def test_nothing_is_moved_while_another_godraw_uses_the_records(folder, bin):
    for name in ("records.db", "records.db-journal"):
        (folder / name).unlink()
    store = RecordStore(folder / "records.db")
    before = sorted(folder.iterdir())
    assert not discard(folder, bin)
    assert bin.names() == []
    assert sorted(folder.iterdir()) == before
    store.close()
    assert discard(folder, bin)
    assert bin.names() == ["backups", "records.db", "settings.ini"]


def test_no_godraw_can_use_the_records_until_all_is_moved(folder, bin):
    moved = []

    def throw(path):
        with pytest.raises(AlreadyLockedError):
            FileLock(folder / "records.db.lock")
        moved.append(path.name)
        return bin(path)

    assert discard(folder, throw)
    assert sorted(moved) == bin.names() and len(moved) == 4


def test_nothing_is_moved_if_the_lock_cannot_be_opened(folder, bin):
    (folder / "records.db.lock").unlink()
    (folder / "records.db.lock").mkdir()
    assert not discard(folder, bin)
    assert bin.names() == []
    assert files(folder) == DATA


def test_nothing_else_is_moved_if_the_records_cannot_be(folder, bin):
    before = files(folder)
    bin.kept = ("records.db",)
    assert not discard(folder, bin)
    assert bin.names() == []
    assert files(folder) == before


def test_the_rest_is_moved_if_the_settings_cannot_be(folder, bin):
    bin.kept = ("settings.ini",)
    assert not discard(folder, bin)
    assert bin.names() == ["backups", "records.db", "records.db-journal"]
    assert files(folder) == {"settings.ini": DATA["settings.ini"]}


def test_there_can_be_nothing_to_move(tmp_path, bin):
    assert discard(tmp_path / "GoDraw", bin)
    assert not (tmp_path / "GoDraw").exists()
    # Without the records, such as after GoDraw was only opened once.
    (tmp_path / "GoDraw").mkdir()
    (tmp_path / "GoDraw" / "settings.ini").write_bytes(b"")
    assert discard(tmp_path / "GoDraw", bin)
    assert bin.names() == ["settings.ini"]
    assert not (tmp_path / "GoDraw").exists()


def test_files_are_never_deleted_for_good(tmp_path, monkeypatch):
    moved = []

    class File:
        # Nothing else of a file can be used.
        def __init__(self, name):
            self.name = name

        def moveToTrash(self):
            moved.append(self.name)
            return len(moved) == 1

    monkeypatch.setattr(uninstall, "QFile", File)
    path = tmp_path / "records.db"
    assert uninstall.recycle(path) is True
    assert uninstall.recycle(path) is False
    assert moved == [str(path)] * 2


def test_uninstaller_only_moves_them_to_the_recycle_bin(folder, bin, monkeypatch):
    class File:
        def __init__(self, name):
            self.name = name

        def moveToTrash(self):
            return bin(Path(self.name))

    monkeypatch.setattr(uninstall, "QFile", File)
    monkeypatch.setenv("LOCALAPPDATA", str(folder.parent))
    assert uninstall.main() == 0
    # None of it is gone for good.
    assert files(bin.place) == DATA
    assert not folder.exists()


@pytest.mark.parametrize("worked", [True, False])
def test_uninstaller_is_told_whether_it_worked(tmp_path, monkeypatch, worked):
    asked = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(uninstall, "discard", lambda folder: asked.append(folder) or worked)
    assert uninstall.main() == (0 if worked else 1)
    assert asked == [tmp_path / "GoDraw"]


@pytest.fixture
def app_folder(tmp_path):
    """Where GoDraw was installed, in the folder of another program that has
    an uninstaller of the same kind."""
    for name in ("GoDraw.exe", "unins000.exe", "unins001.exe"):
        (tmp_path / name).touch()
    return tmp_path


def programs(folder, **changed):
    """What Windows knows of the programs that were installed."""
    known = {
        "Other": {"DisplayName": "No icon"},
        "{1}_is1": {
            "DisplayIcon": rf"{folder}\Other.exe",
            "UninstallString": rf'"{folder}\unins000.exe"',
        },
        "{2}_is1": {
            "DisplayIcon": rf"{folder}\GoDraw.exe",
            "UninstallString": rf'"{folder}\unins001.exe"',
        }
        | changed,
    }
    keys = {UNINSTALL_KEY: {}}
    for key, values in known.items():
        kept = {name: (value, REG_SZ) for name, value in values.items() if value}
        keys[rf"{UNINSTALL_KEY}\{key}"] = kept
    return FakeRegistry(keys)


def test_installed_godraw_finds_its_own_uninstaller(app_folder):
    registry = programs(app_folder)
    program = str(app_folder / "GoDraw.exe")
    expected = app_folder / "unins001.exe"
    assert find_uninstaller(program, True, registry) == expected
    # It can be started from a path in other letters.
    assert find_uninstaller(program.upper(), True, registry) == expected
    # It only reads.
    assert set(registry.calls) == {"OpenKey", "QueryInfoKey", "EnumKey", "QueryValueEx"}
    assert all(not key.open for key in registry.opened)


def test_copy_that_windows_does_not_know_has_no_uninstaller(app_folder, tmp_path):
    registry = programs(app_folder)
    # Such as one that was copied from where it was installed, or Python, for
    # a GoDraw that runs from its source code.
    copy = tmp_path / "copy" / "GoDraw.exe"
    assert find_uninstaller(str(copy), True, registry) is None
    assert find_uninstaller(str(app_folder / "GoDraw.exe"), False, registry) is None
    # No program was ever installed.
    assert find_uninstaller(str(copy), True, FakeRegistry()) is None


@pytest.mark.parametrize(
    "command",
    [
        None,
        "",
        r"{folder}\elsewhere\unins001.exe",
        r"{folder}\unins002.exe",
        r"{folder}\other.exe",
        r'"{folder}\unins001.exe" /x',
    ],
)
def test_nothing_else_is_taken_for_the_uninstaller(app_folder, command):
    (app_folder / "other.exe").touch()
    (app_folder / "elsewhere").mkdir()
    (app_folder / "elsewhere" / "unins001.exe").touch()
    command = command and command.format(folder=app_folder)
    registry = programs(app_folder, UninstallString=command)
    assert find_uninstaller(str(app_folder / "GoDraw.exe"), True, registry) is None


def test_registry_that_cannot_be_read_has_no_uninstaller(app_folder):
    registry = programs(app_folder)
    program = str(app_folder / "GoDraw.exe")
    for problem in ("OpenKey", "QueryInfoKey", "EnumKey", "QueryValueEx"):
        registry.problem = problem
        assert find_uninstaller(program, True, registry) is None


@pytest.mark.parametrize("discards", [True, False])
def test_uninstaller_starts_on_its_own_and_knows_the_answer(monkeypatch, tmp_path, discards):
    started = []

    def start(command, **options):
        started.append((command, options))

    monkeypatch.setattr(uninstall, "subprocess", SimpleNamespace(Popen=start))
    path = tmp_path / "app" / "unins000.exe"
    start_uninstaller(path, discards)
    ((command, options),) = started
    answer = "discard" if discards else "keep"
    assert command == [path, "/SILENT", f"/records={answer}"]
    # Windows would keep a folder that it works in.
    assert options.pop("cwd") == tmp_path.anchor
    environment = options.pop("env")
    # Or GoDraw.exe would take itself for a part of the one that started this.
    assert environment.pop("PYINSTALLER_RESET_ENVIRONMENT") == "1"
    assert environment == dict(os.environ)
    assert options == {}
