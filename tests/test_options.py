import json
import subprocess
import sys

import pytest

from godraw.options import (
    MAX_LENGTH,
    Options,
    change_name,
    clean_name,
    dump_options,
    load_options,
    name_error,
)
from godraw.settings import Settings
from godraw.strings import STRINGS

DRAWING, EMOJI = chr(0x6F2B) + chr(0x753B), chr(0x1F600)
# An emoji that consists of several characters, with an invisible one between.
ARTIST = chr(0x1F469) + chr(0x200D) + chr(0x1F3A8)
CASES = [
    Options({}, []),
    Options({"A": None}, ["B"]),
    Options({"A": []}, ["B"]),
    Options({"b": None, "a": ["2", "1"], "c": None}, ["z", "y"]),
    Options({"a, b": None, 'say "hi"': ["c;d", "e=f"]}, ["back\\slash", "\\"]),
    Options({"@Invalid()": None, "%1 & $x #y": None}, ["'a'", "{}", "/", "~"]),
    Options({"[General]": None, "true": None, "1": None}, ["null", "\\n"]),
    Options({DRAWING: [DRAWING, EMOJI]}, [EMOJI, ARTIST]),
    Options({"x" * MAX_LENGTH: ["x" * MAX_LENGTH]}, ["x" * MAX_LENGTH]),
    Options({str(number): None for number in range(200)}, ["a"]),
]
# Within a process, QSettings remembers the values it wrote to a file.
READ = """
import json, sys
from pathlib import Path
from godraw.settings import Settings

options = [Settings(Path(path)).options for path in sys.argv[1:]]
print(json.dumps([[list(o.categories.items()), o.steps] for o in options]))
"""


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


def default():
    categories, steps = STRINGS["picker.categories"], STRINGS["picker.steps"]
    return Options({category: None for category in categories}, list(steps))


def test_default_options_are_those_of_the_prototype(settings):
    assert settings.options == default()
    assert list(settings.options.categories) == STRINGS["picker.categories"]
    assert len(settings.options.categories) == 6
    assert len(settings.options.steps) == 4


def test_options_are_the_same_after_a_restart(tmp_path):
    paths = [tmp_path / f"{number}.ini" for number in range(len(CASES))]
    for path, options in zip(paths, CASES):
        settings = Settings(path)
        settings.options = options
        assert settings.options == options
        settings._file.sync()  # Also happens by itself.
    command = [sys.executable, "-c", READ, *map(str, paths)]
    output = subprocess.run(command, capture_output=True, check=True).stdout
    # Also in the same order.
    assert json.loads(output) == [
        [[list(item) for item in options.categories.items()], options.steps]
        for options in CASES
    ]


def test_options_are_reported_and_do_not_change_other_settings(settings):
    settings.transparency = 40
    changes = []
    settings.changed.connect(lambda: changes.append(settings.options))
    settings.options = CASES[3]
    assert changes == [CASES[3]]
    assert settings.transparency == 40
    settings.blur = True
    assert settings.options == CASES[3]


def test_categories_use_the_common_steps_unless_they_have_their_own():
    options = Options({"a": None, "b": ["1"], "c": []}, ["2", "3"])
    assert options.steps_for("a") == ["2", "3"]
    assert options.steps_for("b") == ["1"]
    assert options.steps_for("c") == []
    # None is selected, or it does not exist any more.
    assert options.steps_for("") == ["2", "3"]
    assert options.steps_for("d") == ["2", "3"]


def test_changing_returned_options_does_not_change_the_saved_ones(settings):
    expected = default()
    for _ in range(2):
        settings.options.categories.clear()
        settings.options.steps.append("x")
        assert settings.options == expected
    settings.options = CASES[3]
    settings.options.categories["a"].clear()
    settings.options.steps.clear()
    assert settings.options == CASES[3]


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("a", "a"),
        ("  a  ", "a"),
        (" a \t\r\n  b" + chr(0x3000), "a b"),
        ("A & B", "A & B"),
        ("&", "&"),
        (DRAWING + EMOJI + ARTIST, DRAWING + EMOJI + ARTIST),
        ("x" * MAX_LENGTH, "x" * MAX_LENGTH),
        ("  " + "x" * MAX_LENGTH + "  ", "x" * MAX_LENGTH),
        ("x" * (MAX_LENGTH + 1), ""),
        ("", ""),
        (" \t\n" + chr(0x3000), ""),
        ("a\0b", ""),
        ("a\x1bb", ""),
        ("a\x7f", ""),
        # Half of an emoji cannot be saved.
        ("a" + chr(0xD83D), ""),
        (chr(0xDE00), ""),
    ],
)
def test_names_are_cleaned_or_refused(text, name):
    assert clean_name(text) == name
    assert clean_name(name) == name


INVALID_ROWS = [
    [""],
    [" a"],
    ["a "],
    ["a  b"],
    ["a\nb"],
    ["a\0"],
    [chr(0xD83D)],
    ["x" * (MAX_LENGTH + 1)],
    ["a", "b", "a"],
    ["a", "A"],
    # These only differ by case, too.
    ["stra" + chr(0xDF) + "e", "STRASSE"],
]


def invalid_options():
    for row in INVALID_ROWS:
        yield Options({"a": None}, row)
        yield Options({"a": row}, ["b"])
        if len(set(row)) == len(row):
            yield Options(dict.fromkeys(row), ["b"])


@pytest.mark.parametrize("options", list(invalid_options()), ids=ascii)
def test_invalid_options_are_neither_saved_nor_loaded(settings, options):
    settings.options = CASES[3]
    changes = []
    settings.changed.connect(lambda: changes.append(settings.options))
    with pytest.raises(ValueError):
        settings.options = options
    assert changes == []
    assert settings.options == CASES[3]
    assert load_options(json.dumps(options._asdict())) == default()


def test_the_same_name_can_be_used_in_different_rows():
    options = Options({"a": ["a", "b"], "b": ["A"]}, ["a", "B"])
    assert load_options(dump_options(options)) == options


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "abc",
        "null",
        "1",
        "NaN",
        "true",
        '"abc"',
        "[]",
        "{}",
        '{"categories": {}}',
        '{"steps": []}',
        '{"categories": null, "steps": []}',
        '{"categories": [], "steps": []}',
        '{"categories": ["a"], "steps": []}',
        '{"categories": "a", "steps": []}',
        '{"categories": {}, "steps": null}',
        '{"categories": {}, "steps": {}}',
        '{"categories": {}, "steps": {"a": null}}',
        '{"categories": {}, "steps": "abc"}',
        '{"categories": {}, "steps": [1]}',
        '{"categories": {}, "steps": [null]}',
        '{"categories": {}, "steps": [["a"]]}',
        '{"categories": {"a": 1}, "steps": []}',
        '{"categories": {"a": false}, "steps": []}',
        '{"categories": {"a": "bc"}, "steps": []}',
        '{"categories": {"a": {}}, "steps": []}',
        '{"categories": {"a": [1]}, "steps": []}',
        '{"categories": {}, "steps": []',
        # Too many levels, and a number with too many digits.
        "[" * 100_000,
        "1" * 10_000,
        # Values that QSettings can return instead of text.
        ["a", "b"],
        1,
        float("inf"),
        b"\xff",
    ],
    ids=lambda text: ascii(text)[:50],
)
def test_invalid_text_is_replaced_by_the_defaults(text):
    assert load_options(text) == default()


@pytest.mark.parametrize(
    "text",
    [
        "",
        "abc",
        "1, 2",
        "@Invalid()",
        "{}",
        '{"categories": {}, "steps": []}',
        r"@Variant(\0\0\0\x6\x7f\xf0\0\0\0\0\0\0)",
    ],
)
def test_invalid_options_in_the_file_are_replaced_by_the_defaults(tmp_path, text):
    path = tmp_path / "settings.ini"
    path.write_text(f"[General]\noptions={text}\ntransparency=30\n")
    settings = Settings(path)
    assert settings.options == default()
    assert settings.transparency == 30
    settings.options = CASES[3]
    assert settings.options == CASES[3]


FACE = chr(0x1F600)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("A", ""),
        ("  new \t name \n", ""),
        ("onee", ""),
        ("x" * MAX_LENGTH, ""),
        (" " + " ".join("x" * 10) + " ", ""),
        (FACE * MAX_LENGTH, ""),
        ("", "empty"),
        (" \t\r\n" + chr(0x3000), "empty"),
        ("x" * (MAX_LENGTH + 1), "long"),
        (FACE * (MAX_LENGTH + 1), "long"),
        ("a" + chr(0) + "b", "characters"),
        ("a" + chr(0xD800), "characters"),
        ("one", "duplicate"),
        (" ONE ", "duplicate"),
        ("Two  Words", "duplicate"),
        ("STRASSE", "duplicate"),
    ],
)
def test_reason_why_a_name_cannot_be_used(text, reason):
    others = ["One", "two words", "stra" + chr(0xDF) + "e"]
    error = name_error(text, others)
    assert error == (reason and STRINGS[f"options.error.{reason}"])
    assert str(MAX_LENGTH) in STRINGS["options.error.long"]

    # Otherwise, saving it could fail, or all options could get lost.
    for options in (
        Options(dict.fromkeys([*others, clean_name(text)]), []),
        Options({}, [*others, clean_name(text)]),
        Options({"A": [*others, clean_name(text)]}, []),
    ):
        if reason:
            with pytest.raises(ValueError):
                dump_options(options)
        else:
            assert load_options(dump_options(options)) == options


def test_names_can_be_added_changed_and_removed():
    names = {"A": None, "B": ["x"], "C": []}
    original = list(names.items())

    def changed(old, new):
        return list(change_name(names, old, new).items())

    assert changed("", "D") == [*original, ("D", None)]
    # It keeps its position and its own steps.
    assert changed("B", "D") == [("A", None), ("D", ["x"]), ("C", [])]
    assert changed("A", "a") == [("a", None), ("B", ["x"]), ("C", [])]
    assert changed("B", "") == [("A", None), ("C", [])]
    assert changed("C", "") == [("A", None), ("B", ["x"])]
    assert list(change_name({}, "", "A").items()) == [("A", None)]
    assert change_name({"A": None}, "A", "") == {}
    assert list(names.items()) == original
