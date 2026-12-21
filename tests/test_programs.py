import json

import pytest
from PySide6.QtTest import QTest
from settings_files import (
    DAMAGED,
    PROBLEMS,
    in_use,
    open_settings,
    programs_after_restart,
    read_only,
    wait_until_saved,
)
from settings_files import programs_content as content
from settings_files import saved_programs as saved

from godraw.options import Options
from godraw.programs import (
    DEFAULT_PROGRAMS,
    dump_programs,
    is_program,
    load_programs,
)
from godraw.settings import Settings


@pytest.fixture
def path(app, tmp_path):
    # Without an app, Qt does not save by itself.
    return tmp_path / "new folder" / "settings.ini"


def record(settings):
    """Return a list of all changes."""
    changes = []
    settings.changed.connect(
        lambda: changes.append(
            (settings.automatic_timing, settings.programs, settings.unsaved)
        )
    )
    return changes


def test_only_programs_for_drawing_with_known_names_are_there_by_default():
    assert DEFAULT_PROGRAMS == (
        "CLIPStudioPaint.exe",
        "Photoshop.exe",
        "sai2.exe",
        "krita.exe",
    )
    assert load_programs(dump_programs(DEFAULT_PROGRAMS)) == DEFAULT_PROGRAMS


@pytest.mark.parametrize(
    "name",
    [
        "a.exe",
        "KRITA.EXE",
        "a.b.exe",
        "a.lnk.exe",
        " a  b .exe",
        "\u7ed8\u753b \u8f6f\u4ef6.exe",
        "\U0001f58c.exe",
        "#1's (x86) [a] {b} & c; 100%, =@!~.exe",
        251 * "a" + ".exe",
    ],
)
def test_file_names_of_programs_are_valid(name):
    assert is_program(name)
    assert load_programs(dump_programs([name])) == (name,)


@pytest.mark.parametrize(
    "name",
    [
        "",
        " ",
        "a",
        ".exe",
        "   .exe",
        "\u3000.exe",
        "exe",
        "a.exe ",
        "a.exe.",
        "a.exe.lnk",
        "a.com",
        "a.exe\n",
        "a\n.exe",
        "a\0.exe",
        "a\x7f.exe",
        "a\ud800.exe",
        r"C:\Users\name\a.exe",
        r"folder\a.exe",
        "folder/a.exe",
        r"\\server\share\a.exe",
        "C:a.exe",
        "a:b.exe",
        *(f"a{char}.exe" for char in '<>"|?*'),
        252 * "a" + ".exe",
        10_000 * "a" + ".exe",
        None,
        True,
        5,
        ["a.exe"],
        {"a.exe": 1},
    ],
)
def test_anything_else_is_left_out_and_cannot_be_saved(name):
    assert not is_program(name)
    assert load_programs(json.dumps([name, "b.exe", name])) == ("b.exe",)
    with pytest.raises(ValueError):
        dump_programs(["b.exe", name])


def test_the_same_program_is_only_there_once_in_upper_or_lower_case():
    names = ["b.exe", "A.exe", "a.EXE", "B.exe", "\u00c4.exe", "\u00e4.exe", "c.exe"]
    once = ("b.exe", "A.exe", "\u00c4.exe", "c.exe")
    assert load_programs(json.dumps(names)) == once
    for programs in names[1:3], ["a.exe", "a.exe"]:
        with pytest.raises(ValueError):
            dump_programs(programs)


def test_too_many_programs_are_left_out():
    names = tuple(f"{number}.exe" for number in range(101))
    assert load_programs(json.dumps(names)) == names[:100]
    assert load_programs(dump_programs(names[:100])) == names[:100]
    with pytest.raises(ValueError):
        dump_programs(names)


@pytest.mark.parametrize(
    "text",
    [
        None,
        5,
        ["a.exe"],
        "",
        "a.exe",
        '"a.exe"',
        "[]",
        "[",
        '["a.exe"',
        '["a.exe"],',
        '{"a.exe": null}',
        "null",
        "true",
        "5",
        "[" + 5000 * "9" + "]",
        100_000 * "[",
    ],
)
def test_there_are_no_programs_if_the_text_cannot_be_used(text):
    # Not the default ones, because the user may have removed them.
    assert load_programs(text) == ()


def test_settings_have_the_default_programs_at_first(path):
    assert Settings(path).programs == DEFAULT_PROGRAMS
    # Also if the file is from before there were any.
    settings = open_settings(path, "[General]\nblur=true\ntransparency=75\n")
    assert settings.automatic_timing
    assert settings.programs == DEFAULT_PROGRAMS
    changes = record(settings)
    settings.transparency = 40
    settings._file.sync()
    # They are saved, so that they can be compared with the file later.
    assert saved(path) == [*DEFAULT_PROGRAMS]
    assert changes == [(True, DEFAULT_PROGRAMS, False)]
    assert programs_after_restart(path) == (True, DEFAULT_PROGRAMS)


@pytest.mark.parametrize(
    "programs",
    [(), DEFAULT_PROGRAMS[1:], ("\u753b.exe",), (*DEFAULT_PROGRAMS, "SAI, 1; %.exe")],
)
@pytest.mark.parametrize("text", [None, "[General]\nblur=true\n", content("a.exe")])
def test_changed_programs_are_saved_at_once(path, text, programs):
    settings = open_settings(path, text)
    changes = record(settings)
    # They are already used when they are saved, in case this takes long.
    settings.changed.connect(lambda: changes.append(path.exists() and saved(path)))
    before = saved(path) if text else False
    settings.programs = programs
    # The event loop did not run.
    assert saved(path) == [*programs]
    assert changes == [(True, programs, False), before]
    assert not settings.unsaved
    assert programs_after_restart(path) == (True, programs)


def test_invalid_programs_change_nothing(path):
    settings = open_settings(path, content("a.exe", "b.exe"))
    changes = record(settings)
    with pytest.raises(ValueError):
        settings.programs = ["a.exe", r"C:\c.exe"]
    assert not changes
    assert settings.programs == ("a.exe", "b.exe")
    assert saved(path) == ["a.exe", "b.exe"]


LOST = [
    None,
    b"",
    bytes(200),
    bytes(range(128, 256)),
    b"[General]\ntransparency=50\n",
    b"[General]\nautomatic_timing=true\n",
    b"[General]\nautomatic_timing=true\nprog",
]


@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize("lost", LOST)
def test_removed_programs_stay_removed_if_the_file_is_lost_or_damaged_later(
    path, lost, earlier
):
    programs = (DEFAULT_PROGRAMS[0], "a.exe")
    start = programs if earlier else DEFAULT_PROGRAMS
    settings = open_settings(path, content(*start))
    if not earlier:
        settings.programs = programs
        # So that Qt does not save it again later.
        settings._file.sync()
        assert saved(path) == [*programs]
    path.unlink() if lost is None else path.write_bytes(lost)
    changes = record(settings)
    # Qt reads the file again before it saves the first change.
    for transparency in 40, 41:
        settings.transparency = transparency
        settings._file.sync()
    assert changes == 2 * [(True, programs, False)]
    assert saved(path) == [*programs]
    assert programs_after_restart(path) == (True, programs)


CHANGES = {
    "transparency": 40,
    "blur": True,
    "options": Options({"a": ["b"]}, []),
    "manual_timing": False,
    "automatic_timing": False,
    "idle_seconds": 30,
    "break_minutes": 10,
}


@pytest.mark.parametrize("name", CHANGES)
def test_removed_programs_stay_removed_whatever_is_changed_later(path, name):
    settings = open_settings(path, content("a.exe"))
    path.unlink()
    setattr(settings, name, CHANGES[name])
    settings._file.sync()
    assert getattr(settings, name) == CHANGES[name]
    assert settings.programs == ("a.exe",)
    automatic = name != "automatic_timing"
    assert programs_after_restart(path) == (automatic, ("a.exe",))


@DAMAGED
def test_there_are_no_programs_if_the_file_is_damaged(path, damaged):
    path.parent.mkdir()
    path.write_bytes(damaged)
    settings = Settings(path)
    assert (settings.automatic_timing, settings.programs) == (False, ())
    changes = record(settings)
    settings.transparency = 40
    settings._file.sync()
    assert changes == [(False, (), False)]
    assert programs_after_restart(path) == (False, ())
    # They can be added again.
    settings.automatic_timing = True
    settings.programs = ("a.exe",)
    assert programs_after_restart(path) == (True, ("a.exe",))


@pytest.mark.parametrize(
    "text, automatic, programs",
    [
        ("[General]\nautomatic_timing=true\nblur=true\n", True, ()),
        ("[General]\nautomatic_timing=false\n", False, ()),
        ("[General]\nautomatic_timing\nblur=true\n", False, ()),
        ('[General]\nprograms="[\\"a.exe\\"]"\n', False, ("a.exe",)),
        ("[General]\nprograms=\nblur=true\n", False, ()),
    ],
)
def test_file_is_damaged_if_only_the_switch_or_the_programs_are_missing(
    path, text, automatic, programs
):
    # They are always saved together. The file could have been cut off.
    settings = open_settings(path, text)
    assert (settings.automatic_timing, settings.programs) == (automatic, programs)
    for transparency in 40, 41:
        settings.transparency = transparency
        settings._file.sync()
        assert (settings.automatic_timing, settings.programs) == (automatic, programs)
    assert programs_after_restart(path) == (automatic, programs)


@pytest.mark.parametrize(
    "text, programs",
    [
        ("a.exe", ()),
        ("a.exe, b.exe", ()),
        ("", ()),
        ("@Invalid()", ()),
        (r"@Variant(\0\0\0\x6\x7f\xf0\0\0\0\0\0\0)", ()),
        (r'"[\"a.exe\", \"b.exe"', ()),
        (
            r'"[\"a.exe\", \"C:\\\\b.exe\", \"A.EXE\", \"c.exe\", 5]"',
            ("a.exe", "c.exe"),
        ),
    ],
)
def test_only_valid_programs_in_the_file_are_used(path, text, programs):
    line = f"automatic_timing=true\nprograms={text}\n"
    settings = open_settings(path, f"[General]\n{line}")
    assert (settings.automatic_timing, settings.programs) == (True, programs)
    settings.transparency = 40
    settings._file.sync()
    assert saved(path) == [*programs]
    assert b"C:" not in path.read_bytes()


@pytest.mark.parametrize("programs", [(), ("a.exe",), DEFAULT_PROGRAMS])
def test_programs_are_kept_if_the_file_was_only_in_use(path, programs):
    path.parent.mkdir()
    path.write_text(content(*programs))
    with in_use(path):
        settings = Settings(path)
        assert (settings.automatic_timing, settings.programs) == (False, ())
    changes = record(settings)
    settings.transparency = 40
    assert changes == [(True, programs, False)]
    settings._file.sync()
    assert programs_after_restart(path) == (True, programs)


@pytest.mark.parametrize("count", [1, 2, 3])
@pytest.mark.parametrize(
    "text, programs",
    [
        ("[General]\nblur=true\n", ()),
        (content(), ()),
        (content("a.exe"), ("a.exe",)),
        (content(*DEFAULT_PROGRAMS), DEFAULT_PROGRAMS),
    ],
)
def test_programs_are_not_replaced_if_the_file_stays_in_use(
    path, text, programs, count
):
    path.parent.mkdir()
    path.write_text(text)
    with in_use(path):
        settings = Settings(path)
        for transparency in range(40, 40 + count):
            settings.transparency = transparency
            settings._file.sync()
            assert (settings.automatic_timing, settings.programs) == (False, ())
    # Now it is saved, with the programs that were in the file.
    settings._file.sync()
    changes = record(settings)
    settings.transparency = 50
    settings._file.sync()
    assert changes == [(False, programs, False)]
    assert programs_after_restart(path) == (False, programs)


def test_programs_are_found_after_automatic_timing_was_turned_on(path):
    path.parent.mkdir()
    path.write_text(content("a.exe"))
    with in_use(path):
        settings = open_settings(path)
        changes = record(settings)
        settings.automatic_timing = True
        assert changes == [(True, (), False), (True, (), True)]
    wait_until_saved(settings)
    assert changes[2:] == [(True, ("a.exe",), False)]
    assert programs_after_restart(path) == (True, ("a.exe",))


def test_programs_can_be_changed_before_the_file_can_be_read(path):
    path.parent.mkdir()
    path.write_text(content("a.exe"))
    with in_use(path):
        settings = open_settings(path)
        # This is what was shown, so it also is what remains.
        settings.programs = ("b.exe",)
        assert settings.unsaved
    wait_until_saved(settings)
    assert (settings.automatic_timing, settings.programs) == (False, ("b.exe",))
    assert programs_after_restart(path) == (False, ("b.exe",))


def test_programs_never_change_without_being_reported(app, path):
    settings = open_settings(path, "")
    settings.transparency = 40
    # Qt then reads the file again by itself.
    path.write_text(content("a.exe"))
    changes = record(settings)
    app.processEvents()
    assert not changes
    assert settings.programs == ()
    settings.transparency = 41
    assert changes == [(False, ("a.exe",), False)]


def test_programs_that_were_found_later_are_kept_at_once(app, path):
    path.parent.mkdir()
    path.write_text(content("a.exe"))
    with in_use(path):
        settings = Settings(path)
    settings.transparency = 40
    assert settings.programs == ("a.exe",)
    path.write_text(content("a.exe", "b.exe"))
    # Qt reads the file again before it saves.
    app.processEvents()
    assert settings.programs == ("a.exe",)
    assert saved(path) == ["a.exe"]
    assert programs_after_restart(path) == (True, ("a.exe",))


@pytest.mark.parametrize(
    "now, programs",
    [
        (["a.exe", "b.exe", "c.exe"], ("a.exe", "b.exe", "c.exe")),
        # Qt compares the size and the time of the file.
        (["c.exe", "other.exe", "a.exe"], ("a.exe", "c.exe")),
        # Windows ignores the case.
        (["C.EXE", "A.exe"], ("a.exe", "c.exe")),
        (["other.exe"], ()),
        ([], ()),
    ],
)
def test_programs_must_be_here_and_in_the_file(path, now, programs):
    settings = open_settings(path, content("a.exe", "b.exe", "c.exe"))
    # For example, the user changes it by hand, or an old copy is restored.
    path.write_text(content(*now))
    changes = record(settings)
    settings.transparency = 40
    assert changes == [(True, programs, False)]
    settings._file.sync()
    assert saved(path) == [*programs]
    assert programs_after_restart(path) == (True, programs)


def test_changes_in_the_file_are_also_reported_when_it_is_saved(path):
    settings = open_settings(path, content("a.exe", "b.exe"))
    changes = record(settings)
    settings.save()
    assert not changes
    path.write_text(content("b.exe"))
    settings.save()
    assert changes == [(True, ("b.exe",), False)]
    settings.save()
    assert len(changes) == 1


def test_other_settings_in_the_file_are_also_reported_when_it_is_saved(path):
    settings = open_settings(path, content("a.exe", "b.exe"))
    changes = []
    settings.changed.connect(
        lambda: changes.append((settings.transparency, settings.manual_timing))
    )
    settings.save()
    assert not changes
    path.write_text(content("a.exe", "b.exe") + "transparency=55\n")
    settings.save()
    assert changes == [(55, True)]
    settings.save()
    assert len(changes) == 1
    path.write_text(
        content("a.exe", "b.exe") + "transparency=55\nmanual_timing=false\n"
    )
    settings.save()
    assert changes[1:] == [(55, False)]
    assert (settings.automatic_timing, settings.programs) == (True, ("a.exe", "b.exe"))


@PROBLEMS
@pytest.mark.parametrize("programs", [(), ("a.exe",), ("a.exe", "b.exe", "c.exe")])
def test_programs_are_saved_as_soon_as_possible(app, path, problem, programs):
    settings = open_settings(path, content("a.exe", "b.exe"))
    changes = record(settings)
    with problem(path):
        settings.programs = programs
        # They are already used.
        assert changes == [(True, programs, False), (True, programs, True)]
        QTest.qWait(200)
        assert len(changes) == 2
        assert settings.unsaved
    assert saved(path) == ["a.exe", "b.exe"]
    wait_until_saved(settings)
    assert changes[2:] == [(True, programs, False)]
    assert saved(path) == [*programs]
    assert programs_after_restart(path) == (True, programs)


@PROBLEMS
@pytest.mark.parametrize(
    "lost",
    [None, b"", bytes(200), b"not settings\n", content("a.exe", "b.exe").encode()],
)
def test_programs_stay_removed_if_the_file_changes_before_they_are_saved(
    app, path, problem, lost
):
    settings = open_settings(path, content("a.exe", "b.exe"))
    with problem(path):
        settings.programs = ("b.exe",)
        assert settings.unsaved
    path.unlink() if lost is None else path.write_bytes(lost)
    changes = record(settings)
    wait_until_saved(settings)
    assert changes == [(True, ("b.exe",), False)]
    assert saved(path) == ["b.exe"]
    assert programs_after_restart(path) == (True, ("b.exe",))


@PROBLEMS
def test_programs_and_automatic_timing_are_saved_together(app, path, problem):
    settings = open_settings(path, content("a.exe", "b.exe"))
    with problem(path):
        settings.programs = ("b.exe",)
        settings.automatic_timing = False
        # It is not saved as long as one of them is missing.
        settings.programs = ("a.exe", "b.exe")
        assert settings.unsaved
        settings.automatic_timing = True
        settings.programs = ("a.exe",)
        assert settings.unsaved
    wait_until_saved(settings)
    assert programs_after_restart(path) == (True, ("a.exe",))


@PROBLEMS
def test_programs_are_saved_when_it_closes(path, problem):
    settings = open_settings(path, content("a.exe", "b.exe"))
    with problem(path):
        settings.programs = ()
        settings.close()
        assert settings.unsaved
    settings.close()
    assert not settings.unsaved
    assert programs_after_restart(path) == (True, ())


@pytest.mark.parametrize(
    "text, is_saved",
    [
        (content("b.exe"), True),
        (content("a.exe", "b.exe"), False),
        (content("B.exe"), False),
        (content(), False),
        (content("b.exe", automatic="false"), False),
        ("[General]\nautomatic_timing=true\n", False),
        ('[General]\nprograms="[\\"b.exe\\"]"\n', False),
    ],
)
def test_only_the_file_shows_if_programs_are_saved(path, text, is_saved):
    settings = open_settings(path, content("a.exe", "b.exe"))
    settings._file.sync()
    path.write_text(text)
    with read_only(path):
        settings.automatic_timing = True
        settings.programs = ("b.exe",)
        assert settings.programs == ("b.exe",)
        assert settings.unsaved != is_saved
        if is_saved:
            assert programs_after_restart(path) == (True, ("b.exe",))
