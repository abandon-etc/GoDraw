import itertools
import json
import subprocess
import sys

import pytest

from godraw.sections import (
    HIDEABLE,
    SECTIONS,
    Sections,
    dump_sections,
    load_sections,
)
from godraw.settings import Settings

REVERSED = tuple(reversed(SECTIONS))
CASES = [
    Sections(),
    Sections(REVERSED),
    Sections(("manual", "auto", "records", "picker", "totals")),
    Sections(hidden=frozenset({"picker"})),
    Sections(hidden=frozenset({"totals", "records"})),
    Sections(REVERSED, frozenset(HIDEABLE)),
    Sections(("picker", "totals", "records", "auto", "manual"), frozenset({"records"})),
]
# Within a process, QSettings remembers the values it wrote to a file.
READ = """
import json, sys
from pathlib import Path
from godraw.settings import Settings

sections = [Settings(Path(path)).sections for path in sys.argv[1:]]
print(json.dumps([[list(s.order), sorted(s.hidden)] for s in sections]))
"""


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


def test_all_sections_are_shown_in_their_order_by_default(settings):
    assert settings.sections == Sections()
    assert settings.sections.order == ("auto", "manual", "picker", "totals", "records")
    assert settings.sections.hidden == frozenset()
    # The two kinds of timing are turned off in their own settings.
    assert HIDEABLE == {"picker", "totals", "records"}
    assert isinstance(HIDEABLE, frozenset)


def test_sections_are_the_same_after_a_restart(tmp_path):
    paths = [tmp_path / f"{number}.ini" for number in range(len(CASES))]
    for path, case in zip(paths, CASES):
        settings = Settings(path)
        settings.sections = case
        assert settings.sections == case
        settings._file.sync()  # Also happens by itself.
    command = [sys.executable, "-c", READ, *map(str, paths)]
    output = subprocess.run(command, capture_output=True, check=True).stdout
    assert json.loads(output) == [[list(c.order), sorted(c.hidden)] for c in CASES]


def test_every_order_and_every_choice_of_hidden_sections_can_be_saved():
    orders = list(itertools.permutations(SECTIONS))
    choices = [
        frozenset(choice)
        for count in range(len(HIDEABLE) + 1)
        for choice in itertools.combinations(sorted(HIDEABLE), count)
    ]
    assert (len(orders), len(choices)) == (120, 8)
    for order, hidden in itertools.product(orders, choices):
        sections = Sections(order, hidden)
        saved = json.loads(dump_sections(sections))
        assert load_sections(json.dumps(saved)) == sections
        # The hidden ones are saved in any order, but each of them once.
        assert saved["order"] == list(order)
        assert sorted(saved.pop("hidden")) == sorted(hidden)
        assert list(saved) == ["order"]


def test_sections_are_reported_and_do_not_change_other_settings(settings):
    settings.transparency = 40
    changes = []
    settings.changed.connect(lambda: changes.append(settings.sections))
    settings.sections = CASES[5]
    assert changes == [CASES[5]]
    assert settings.transparency == 40
    settings.blur = True
    assert settings.sections == CASES[5]


INVALID = [
    # A section is missing, twice, or unknown.
    Sections(SECTIONS[:4]),
    Sections(SECTIONS[1:]),
    Sections(()),
    Sections(SECTIONS + ("auto",)),
    Sections(("auto", "auto", "picker", "totals", "records")),
    Sections(SECTIONS + ("later",)),
    Sections(("auto", "manual", "picker", "totals", "later")),
    Sections(("auto", "manual", "picker", "totals", 5)),
    Sections(("auto", "manual", "picker", "totals", None)),
    Sections(("auto", "manual", "picker", "totals", ["records"])),
    # Not as it is read again.
    Sections(list(SECTIONS)),
    Sections("".join(SECTIONS)),
    Sections(None),
    # The timing cannot be hidden here, and neither can unknown sections.
    Sections(hidden=frozenset({"auto"})),
    Sections(hidden=frozenset({"manual", "picker"})),
    Sections(hidden=frozenset({"later"})),
    Sections(hidden=frozenset({5})),
    Sections(hidden={"picker"}),
    Sections(hidden=["picker"]),
    Sections(hidden=("picker",)),
    Sections(hidden="picker"),
    Sections(hidden=None),
]


@pytest.mark.parametrize("invalid", INVALID, ids=lambda case: ascii(case)[:70])
def test_invalid_sections_are_not_saved(settings, invalid):
    settings.sections = CASES[2]
    with pytest.raises(ValueError, match="invalid"):
        settings.sections = invalid
    assert settings.sections == CASES[2]
    with pytest.raises(ValueError, match="invalid"):
        dump_sections(invalid)


def text(order=SECTIONS, hidden=()):
    return json.dumps({"order": order, "hidden": hidden})


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # A section that this version does not have is left out.
        (text([*REVERSED, "later"]), Sections(REVERSED)),
        (text(["later", *REVERSED]), Sections(REVERSED)),
        (text(["auto", "later", "manual", 5, "records", "totals", "picker"]),
         Sections(("auto", "manual", "records", "totals", "picker"))),
        # A section that another version did not have comes last.
        (text(["records", "manual", "auto"]),
         Sections(("records", "manual", "auto", "picker", "totals"))),
        (text(["totals"]), Sections(("totals", "auto", "manual", "picker", "records"))),
        (text([]), Sections()),
        (text(["later"], ["later"]), Sections()),
        # And what it could hide stays hidden only if this one can hide it.
        (text(hidden=["later", "picker"]), Sections(hidden=frozenset({"picker"}))),
        (text(hidden=["auto", "manual", "records", 5, None]),
         Sections(hidden=frozenset({"records"}))),
        (text(hidden=["picker", "picker"]), Sections(hidden=frozenset({"picker"}))),
        (text(["records"], ["totals"]),
         Sections(("records", "auto", "manual", "picker", "totals"), frozenset({"totals"}))),
    ],
    ids=lambda value: ascii(value)[:60],
)
def test_sections_of_other_versions_are_left_out_or_come_last(data, expected):
    assert load_sections(data) == expected
    # What is saved again has the sections of this version.
    saved = json.loads(dump_sections(load_sections(data)))
    assert saved == {"order": list(expected.order), "hidden": list(expected.hidden)}


@pytest.mark.parametrize(
    "data",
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
        '[["auto"], []]',
        '{"order": ["records", "auto", "manual", "picker", "totals"]}',
        '{"hidden": ["picker"]}',
        # Not with the other one either, which would then be as at first.
        text(REVERSED, None),
        text(REVERSED, "picker"),
        text(REVERSED, {"picker": True}),
        text(REVERSED, 1),
        text(REVERSED, [["picker"]]),
        text(REVERSED, [{"picker": 1}]),
        text(None, ["picker"]),
        text("records", ["picker"]),
        text({"records": 1}, ["picker"]),
        text(1, ["picker"]),
        # A section twice.
        text(["records", "records"], ["picker"]),
        text([*SECTIONS, "auto"], ["picker"]),
        text(REVERSED, ["picker"])[:-1],
        # Too many levels, and a number with too many digits.
        "[" * 100_000,
        '{"order": ' + "[" * 100_000,
        "1" * 10_000,
        # Values that QSettings can return instead of text.
        ["a", "b"],
        1,
        float("inf"),
        b"\xff",
    ],
    ids=lambda value: ascii(value)[:50],
)
def test_invalid_text_is_replaced_by_the_sections_as_they_are_at_first(data):
    assert load_sections(data) == Sections()


def test_valid_text_is_loaded():
    assert load_sections('{"order": [], "hidden": []}') == Sections()
    data = '{"order": ["records", "totals", "picker", "manual", "auto"], "hidden": ["totals"]}'
    assert load_sections(data) == Sections(REVERSED, frozenset({"totals"}))
    # Other things in it are ignored.
    data = '{"order": [], "hidden": ["records"], "later": 1}'
    assert load_sections(data) == Sections(hidden=frozenset({"records"}))


def quoted(data):
    """Return the text as Qt writes it into the file."""
    return '"' + data.replace("\\", "\\\\").replace('"', '\\"') + '"'


def test_valid_sections_in_a_file_that_was_not_written_here_are_loaded(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text(f"[General]\nsections={quoted(text(REVERSED, ['picker']))}\n")
    assert Settings(path).sections == Sections(REVERSED, frozenset({"picker"}))
    # Qt writes the same.
    other = Settings(tmp_path / "other.ini")
    other.sections = Sections(REVERSED, frozenset({"picker"}))
    other._file.sync()
    saved = (tmp_path / "other.ini").read_text()
    assert f"sections={quoted(text(REVERSED, ['picker']))}\n" in saved


@pytest.mark.parametrize(
    "data",
    [
        "",
        "abc",
        "1, 2",
        "@Invalid()",
        "{}",
        # Without quotation marks, Qt reads a list of several parts.
        text(REVERSED, ["picker"]),
        # As Qt writes it, but something is missing or wrong.
        quoted('{"order": ["records", "auto", "manual", "picker", "totals"]}'),
        quoted('{"hidden": ["picker"]}'),
        quoted(text(["records", "records"], ["picker"])),
        r"@Variant(\0\0\0\x6\x7f\xf0\0\0\0\0\0\0)",
    ],
)
def test_invalid_sections_in_the_file_are_replaced_by_those_at_first(tmp_path, data):
    path = tmp_path / "settings.ini"
    path.write_text(f"[General]\nsections={data}\ntransparency=30\n")
    settings = Settings(path)
    assert settings.sections == Sections()
    assert settings.transparency == 30
    settings.sections = CASES[2]
    assert settings.sections == CASES[2]
