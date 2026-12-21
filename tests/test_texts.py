import json
import subprocess
import sys

import pytest

from godraw.settings import Settings
from godraw.texts import (
    DEFAULT_INTERVAL,
    INTERVALS,
    MAX_LENGTH,
    MAX_RUN,
    MAX_TEXTS,
    STATES,
    ZERO_WIDTH_SPACE,
    Rotation,
    Texts,
    breakable,
    clean_text,
    dump_texts,
    load_texts,
)

DRAWING, EMOJI = chr(0x6F2B) + chr(0x753B), chr(0x1F600)
# An emoji that consists of several characters, with an invisible one between.
ARTIST = chr(0x1F469) + chr(0x200D) + chr(0x1F3A8)


def texts(random=False, interval=DEFAULT_INTERVAL, **states):
    """Return texts where only these states have any."""
    return Texts({state: states.get(state, []) for state in STATES}, random, interval)


CASES = [
    texts(),
    texts(idle=["a"]),
    texts(True, 3, running=["b", "a", "c"], inactive=["z"]),
    texts(False, 600, **{state: [state, "x"] for state in STATES}),
    texts(paused=["a, b", 'say "hi"', "c;d", "e=f", "back\\slash", "\\"]),
    texts(active=["@Invalid()", "%1 & $x #y", "'a'", "{}", "/", "~"]),
    texts(idle=["[General]", "true", "1", "null", "\\n"]),
    texts(running=[DRAWING, EMOJI, ARTIST, DRAWING + EMOJI]),
    texts(paused=["x" * MAX_LENGTH, EMOJI * MAX_LENGTH]),
    texts(inactive=[str(number) for number in range(MAX_TEXTS)]),
]
# Within a process, QSettings remembers the values it wrote to a file.
READ = """
import json, sys
from pathlib import Path
from godraw.settings import Settings

texts = [Settings(Path(path)).texts for path in sys.argv[1:]]
print(json.dumps([[list(t.states.items()), t.random, t.interval] for t in texts]))
"""


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


def test_there_are_no_texts_by_default(settings):
    assert settings.texts == texts()
    assert list(settings.texts.states) == [
        "idle",
        "running",
        "paused",
        "waiting",
        "active",
        "inactive",
    ]
    # One after the other, every 10 seconds, like in the prototype.
    assert settings.texts.random is False
    assert settings.texts.interval == 10
    assert (INTERVALS.start, INTERVALS.stop - 1) == (3, 600)


def test_texts_are_the_same_after_a_restart(tmp_path):
    paths = [tmp_path / f"{number}.ini" for number in range(len(CASES))]
    for path, case in zip(paths, CASES):
        settings = Settings(path)
        settings.texts = case
        assert settings.texts == case
        settings._file.sync()  # Also happens by itself.
    command = [sys.executable, "-c", READ, *map(str, paths)]
    output = subprocess.run(command, capture_output=True, check=True).stdout
    # Also in the same order.
    assert json.loads(output) == [
        [[list(item) for item in case.states.items()], case.random, case.interval]
        for case in CASES
    ]


def test_texts_are_reported_and_do_not_change_other_settings(settings):
    settings.transparency = 40
    changes = []
    settings.changed.connect(lambda: changes.append(settings.texts))
    settings.texts = CASES[2]
    assert changes == [CASES[2]]
    assert settings.transparency == 40
    settings.blur = True
    assert settings.texts == CASES[2]


def test_changing_returned_texts_does_not_change_the_saved_ones(settings):
    for _ in range(2):
        settings.texts.states["idle"].append("x")
        settings.texts.states.clear()
        assert settings.texts == texts()
    settings.texts = CASES[2]
    settings.texts.states["running"].clear()
    assert settings.texts == CASES[2]


@pytest.mark.parametrize(
    ("text", "cleaned"),
    [
        ("a", "a"),
        ("  a  ", "a"),
        (" a \t\r\n  b" + chr(0x3000), "a b"),
        (DRAWING + EMOJI + ARTIST, DRAWING + EMOJI + ARTIST),
        ("x" * MAX_LENGTH, "x" * MAX_LENGTH),
        ("  " + "x" * MAX_LENGTH + "  ", "x" * MAX_LENGTH),
        # Longer than the names of categories can be.
        ("x" * 21, "x" * 21),
        ("x" * (MAX_LENGTH + 1), ""),
        ("", ""),
        (" \t\n" + chr(0x3000), ""),
        ("a\0b", ""),
        ("a\x1bb", ""),
        # Half of an emoji cannot be saved.
        ("a" + chr(0xD83D), ""),
    ],
)
def test_texts_are_cleaned_or_refused(text, cleaned):
    assert MAX_LENGTH == 40
    assert clean_text(text) == cleaned
    assert clean_text(cleaned) == cleaned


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
    [chr(0x3C3), chr(0x3C2)],
    [str(number) for number in range(MAX_TEXTS + 1)],
    [1],
    [None],
    [["a"]],
    "abc",
    {"a": None},
    None,
]
INVALID = [
    *[texts(**{state: row}) for row in INVALID_ROWS for state in ("idle", "inactive")],
    # States are missing, unknown, or in another order.
    Texts({}),
    Texts({state: [] for state in STATES[:-1]}),
    Texts({**texts().states, "other": []}),
    Texts({state: [] for state in reversed(STATES)}),
    Texts([]),
    Texts(None),
    *[texts(random) for random in (None, 0, 1, "true", "")],
    *[texts(False, interval) for interval in (2, 601, 0, -10, 10.0, "10", None, True)],
]


@pytest.mark.parametrize("invalid", INVALID, ids=lambda case: ascii(case)[:60])
def test_invalid_texts_are_not_saved(settings, invalid):
    assert MAX_TEXTS == 20
    settings.texts = CASES[2]
    changes = []
    settings.changed.connect(lambda: changes.append(settings.texts))
    with pytest.raises(ValueError):
        settings.texts = invalid
    with pytest.raises(ValueError):
        dump_texts(invalid)
    assert changes == []
    assert settings.texts == CASES[2]


@pytest.mark.parametrize("row", INVALID_ROWS, ids=lambda row: ascii(row)[:40])
@pytest.mark.parametrize("state", ["idle", "inactive"])
def test_invalid_texts_of_one_state_are_not_loaded_either(row, state):
    data = {**texts(True, 30, paused=["a"])._asdict(), "states": {state: row}}
    assert load_texts(json.dumps(data)) == texts()


def test_texts_from_before_a_state_was_added_have_none_for_it():
    old = {"idle": ["a"], "running": [], "paused": [], "active": [], "inactive": ["n"]}
    data = {"states": old, "random": False, "interval": 10}
    assert load_texts(json.dumps(data)) == texts(idle=["a"], inactive=["n"])
    assert load_texts(json.dumps(data)).states["waiting"] == []


def test_states_of_other_versions_do_not_remove_the_texts():
    data = {"states": {"running": ["a"], "later": ["b"]}, "random": True, "interval": 5}
    assert load_texts(json.dumps(data)) == texts(True, 5, running=["a"])
    # What is saved again has the states of this version.
    saved = json.loads(dump_texts(load_texts(json.dumps(data))))
    assert list(saved["states"]) == list(STATES)
    assert saved == {**data, "states": texts(running=["a"]).states}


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
        '{"states": {}}',
        '{"states": {}, "random": false}',
        '{"states": {}, "interval": 10}',
        '{"random": false, "interval": 10}',
        # Not with texts either, which would then use the default.
        '{"states": {"idle": ["a"]}, "interval": 10}',
        '{"states": {"idle": ["a"]}, "random": false}',
        '{"states": {"idle": ["a"]}, "random": true}',
        '{"states": {"idle": ["a"]}, "interval": 30}',
        '{"states": null, "random": false, "interval": 10}',
        '{"states": [], "random": false, "interval": 10}',
        '{"states": "idle", "random": false, "interval": 10}',
        '{"states": 1, "random": false, "interval": 10}',
        '{"states": {"idle": "a"}, "random": false, "interval": 10}',
        '{"states": {"idle": [1]}, "random": false, "interval": 10}',
        '{"states": {"idle": {"a": 1}}, "random": false, "interval": 10}',
        '{"states": {}, "random": 0, "interval": 10}',
        '{"states": {}, "random": "false", "interval": 10}',
        '{"states": {}, "random": null, "interval": 10}',
        '{"states": {}, "random": false, "interval": 2}',
        '{"states": {}, "random": false, "interval": 601}',
        '{"states": {}, "random": false, "interval": 10.0}',
        '{"states": {}, "random": false, "interval": "10"}',
        '{"states": {}, "random": false, "interval": true}',
        '{"states": {}, "random": false, "interval": 10',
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
def test_invalid_text_is_replaced_by_no_texts(text):
    assert load_texts(text) == texts()


def test_valid_text_is_loaded():
    text = '{"states": {}, "random": false, "interval": 10}'
    assert load_texts(text) == texts()
    text = '{"states": {"paused": ["a", "b"]}, "random": true, "interval": 600}'
    assert load_texts(text) == texts(True, 600, paused=["a", "b"])


def quoted(text):
    """Return the text as Qt writes it into the file."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def test_valid_texts_in_a_file_that_was_not_written_here_are_loaded(tmp_path):
    path = tmp_path / "settings.ini"
    text = '{"states": {"idle": ["a", "b"]}, "random": true, "interval": 30}'
    path.write_text(f"[General]\ntexts={quoted(text)}\n")
    assert Settings(path).texts == texts(True, 30, idle=["a", "b"])
    # Qt writes the same.
    other = Settings(tmp_path / "other.ini")
    other.texts = texts(True, 30, idle=["a", "b"])
    other._file.sync()
    saved = (tmp_path / "other.ini").read_text()
    assert f"texts={quoted(dump_texts(other.texts))}\n" in saved


@pytest.mark.parametrize(
    "text",
    [
        "",
        "abc",
        "1, 2",
        "@Invalid()",
        "{}",
        # Without quotation marks, Qt reads a list of two parts.
        '{"states": {"idle": ["a"]}, "random": false}',
        # As Qt writes it, but something is missing or wrong.
        quoted('{"states": {"idle": ["a"]}, "random": false}'),
        quoted('{"states": {"idle": ["a"]}, "interval": 10}'),
        quoted('{"states": {"idle": ["a", "A"]}, "random": false, "interval": 10}'),
        r"@Variant(\0\0\0\x6\x7f\xf0\0\0\0\0\0\0)",
    ],
)
def test_invalid_texts_in_the_file_are_replaced_by_none(tmp_path, text):
    path = tmp_path / "settings.ini"
    path.write_text(f"[General]\ntexts={text}\ntransparency=30\n")
    settings = Settings(path)
    assert settings.texts == texts()
    assert settings.transparency == 30
    settings.texts = CASES[2]
    assert settings.texts == CASES[2]


class Chosen:
    """Chooses what it is told to, and keeps what it was asked."""

    def __init__(self, *numbers):
        self.numbers = list(numbers)
        self.asked = []

    def __call__(self, count):
        self.asked.append(count)
        return self.numbers.pop(0)


@pytest.fixture
def now():
    """The time in seconds, which only passes when told to."""
    return [1000.0]


def test_state_without_texts_shows_none():
    rotation = Rotation(choose=None)
    for random in (False, True):
        assert rotation.text(texts(random, idle=["a"]), "running") is None


def test_texts_are_shown_one_after_the_other_for_the_interval(now):
    rotation = Rotation(lambda: now[0], None)
    written = texts(interval=5, idle=["a", "b", "c"])
    shown = []
    for _ in range(40):
        shown.append(rotation.text(written, "idle"))
        now[0] += 0.5
    # Each for 5 seconds, and then from the first one again.
    assert shown == ["a"] * 10 + ["b"] * 10 + ["c"] * 10 + ["a"] * 10


def test_text_that_is_held_is_not_replaced_after_the_interval(now):
    rotation = Rotation(lambda: now[0], None)
    written = texts(interval=5, idle=["a", "b", "c"], running=["a", "x"])
    assert rotation.text(written, "idle", "a") == "a"
    now[0] += 5
    # Like while it still moves in the bar.
    assert rotation.text(written, "idle", "a") == "a"
    now[0] += 100
    assert rotation.text(written, "idle", "a") == "a"
    # Only that one: another text is held, or none.
    assert rotation.text(written, "idle", "b") == "b"
    # The next one is shown for all of the interval.
    now[0] += 4.5
    assert rotation.text(written, "idle") == "b"
    now[0] += 0.5
    assert rotation.text(written, "idle", "b") == "b"
    assert rotation.text(written, "idle") == "c"
    # Before the interval, holding changes nothing.
    assert rotation.text(written, "running", "x") == "a"
    now[0] += 5
    assert rotation.text(written, "running", "x") == "x"


def test_text_that_was_removed_is_not_held(now):
    rotation = Rotation(lambda: now[0], None)
    assert rotation.text(texts(interval=5, idle=["a", "b", "c"]), "idle") == "a"
    now[0] += 5
    assert rotation.text(texts(interval=5, idle=["a", "b", "c"]), "idle") == "b"
    now[0] += 5
    # Another text is where "b" was, so the next one is shown.
    assert rotation.text(texts(interval=5, idle=["a", "c"]), "idle", "b") == "a"
    more = texts(interval=5, idle=["a", "c", "d"])
    for expected in ("c", "d"):
        now[0] += 5
        assert rotation.text(more, "idle") == expected
    now[0] += 5
    # Fewer texts are left than the place of the one that was shown.
    assert rotation.text(texts(interval=5, idle=["a", "c"]), "idle", "d") == "c"


def test_text_is_only_replaced_once_however_long_it_was_not_asked_for(now):
    rotation = Rotation(lambda: now[0], None)
    written = texts(interval=5, idle=["a", "b", "c"], running=["x", "y"])

    def shown():
        return rotation.text(written, "idle"), rotation.text(written, "running")

    assert rotation.text(written, "idle") == "a"
    # Another state is shown later, and has its own time.
    now[0] += 3
    assert shown() == ("a", "x")
    now[0] += 2
    assert shown() == ("b", "x")
    now[0] += 3
    assert shown() == ("b", "y")
    now[0] += 1000
    assert shown() == ("c", "x")
    now[0] += 4.5
    assert shown() == ("c", "x")
    now[0] += 0.5
    assert shown() == ("a", "y")


def test_random_texts_are_never_the_same_twice_in_a_row(now):
    choose = Chosen(2, 0, 2, 1, 0)
    rotation = Rotation(lambda: now[0], choose)
    written = texts(True, 3, paused=["a", "b", "c", "d"])
    shown = []
    for _ in range(5):
        shown.append(rotation.text(written, "paused"))
        now[0] += 2
        shown.append(rotation.text(written, "paused"))
        now[0] += 1
    # Any of the 4 at first, and then one of the 3 others: the next one,
    # the one before, the one after the next, and the next one again.
    assert shown == ["c", "c", "d", "d", "c", "c", "a", "a", "b", "b"]
    assert choose.asked == [4, 3, 3, 3, 3]
    assert choose.numbers == []


def test_random_text_that_is_held_is_not_replaced_either(now):
    choose = Chosen(1, 0)
    rotation = Rotation(lambda: now[0], choose)
    written = texts(True, 3, paused=["a", "b", "c"])
    assert rotation.text(written, "paused") == "b"
    now[0] += 30
    assert rotation.text(written, "paused", "b") == "b"
    # Nothing was drawn for it meanwhile.
    assert choose.asked == [3]
    # Then it is one of the others.
    assert rotation.text(written, "paused") == "c"
    assert choose.asked == [3, 2]
    assert choose.numbers == []


def test_one_random_text_is_always_shown(now):
    choose = Chosen(0)
    rotation = Rotation(lambda: now[0], choose)
    written = texts(True, 3, active=["a"])
    for _ in range(4):
        assert rotation.text(written, "active") == "a"
        now[0] += 3
    assert choose.asked == [1]


def test_random_texts_really_change_and_all_of_them_are_shown(now):
    rotation = Rotation(lambda: now[0])
    written = texts(True, 3, inactive=["a", "b", "c"])
    shown = []
    for _ in range(300):
        shown.append(rotation.text(written, "inactive"))
        now[0] += 3
    assert set(shown) == {"a", "b", "c"}
    assert all(first != second for first, second in zip(shown, shown[1:]))
    # Not one after the other.
    assert shown != (shown[:3] * 100)


def test_changed_texts_and_settings_are_used_at_once(now):
    rotation = Rotation(lambda: now[0], Chosen(1))
    assert rotation.text(texts(interval=600, idle=["a", "b", "c"]), "idle") == "a"
    now[0] += 3
    # A shorter interval.
    assert rotation.text(texts(interval=3, idle=["a", "b", "c"]), "idle") == "b"
    now[0] += 3
    assert rotation.text(texts(interval=3, idle=["a", "b", "c"]), "idle") == "c"
    # The text that was shown is removed, and so are others.
    assert rotation.text(texts(interval=3, idle=["a", "b"]), "idle") == "a"
    assert rotation.text(texts(interval=3, idle=["z"]), "idle") == "z"
    assert rotation.text(texts(interval=3), "idle") is None
    # It did not start again.
    now[0] += 2.5
    assert rotation.text(texts(interval=3, idle=["a", "b"]), "idle") == "a"
    now[0] += 0.5
    # Random from now on: the one after the next of the 3 others.
    written = texts(True, 3, idle=["a", "b", "c", "d"])
    assert rotation.text(written, "idle") == "c"


def test_time_of_the_computer_and_real_chance_are_used_by_default():
    import random
    import time

    rotation = Rotation()
    assert rotation._clock is time.monotonic
    assert rotation._choose is random.randrange


Z = ZERO_WIDTH_SPACE
# A letter with an accent that is a character of its own.
ACCENTED = "e" + chr(0x301)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "a",
        "12345678",
        "keep going and draw every day",
        "abcdefgh ijklmnop qrstuvwx",
        # These can end a line anywhere.
        DRAWING * 20,
        EMOJI * 40,
        ARTIST * 13,
        chr(0xFF21) * 40,
        DRAWING + "abcdefgh" + DRAWING + "12345678" + EMOJI + "abcdefgh",
        ACCENTED * 8,
    ],
)
def test_texts_that_fit_already_get_no_other_places_to_end_a_line(text):
    assert MAX_RUN == 8
    assert breakable(text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("123456789", "12345678" + Z + "9"),
        ("x" * 40, Z.join(["x" * 8] * 5)),
        ("1234567890" * 4, Z.join(["12345678", "90123456", "78901234", "56789012", "34567890"])),
        ("ab " + "W" * 17, "ab " + Z.join(["W" * 8, "W" * 8, "W"])),
        # Each run is counted from its start.
        (DRAWING + "a" * 9 + DRAWING + "b" * 9, DRAWING + "a" * 8 + Z + "a" + DRAWING + "b" * 8 + Z + "b"),
        ("a" * 9 + " " + "b" * 9, "a" * 8 + Z + "a " + "b" * 8 + Z + "b"),
        ("https://example.com/a/b", "https://" + Z + "example." + Z + "com/a/b"),
        (chr(0x430) * 10, chr(0x430) * 8 + Z + chr(0x430) * 2),
        # Never between a letter and its accent, which does not count.
        (ACCENTED * 9, ACCENTED * 8 + Z + ACCENTED),
        # Nor where characters are joined on purpose.
        ("a" + chr(0x2060) + "b" * 8, "a" + chr(0x2060) + "b" * 7 + Z + "b"),
        ("a" * 8 + chr(0x200D) + "b", "a" * 8 + chr(0x200D) + Z + "b"),
    ],
)
def test_long_runs_get_places_to_end_a_line_that_cannot_be_seen(text, expected):
    assert Z == chr(0x200B)
    assert breakable(text) == expected
    assert breakable(text).replace(Z, "") == text
    # No run is longer than 8 characters that take space. Chinese ones end
    # a run too.
    for run in breakable(text).replace(" ", Z).replace(DRAWING, Z).split(Z):
        counted = [c for c in run if c not in (chr(0x301), chr(0x2060), chr(0x200D))]
        assert len(counted) <= 8


def test_new_line_starts_a_run_like_a_space_does():
    text = "a" * 8 + "\n" + "b" * 8 + "\n\n" + "c" * 9

    assert breakable(text) == "a" * 8 + "\n" + "b" * 8 + "\n\n" + "c" * 8 + Z + "c"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A word that fits is left whole, however many letters it has.
        ("automatically", "automatically"),
        ("could not be overwritten", "could not be overwritten"),
        ("i" * 16, "i" * 16),
        # One that does not fit is cut like without asking.
        ("i" * 17, "i" * 8 + Z + "i" * 8 + Z + "i"),
        ("unfinished " + "W" * 9 + " automatically", "unfinished " + "W" * 8 + Z + "W automatically"),
        ("automatically\n" + "x" * 20, "automatically\n" + "x" * 8 + Z + "x" * 8 + Z + "xxxx"),
        (DRAWING + "automatically" + DRAWING + "W" * 9, DRAWING + "automatically" + DRAWING + "W" * 8 + Z + "W"),
    ],
)
def test_runs_that_fit_get_no_places_to_end_a_line(text, expected):
    asked = []

    def fits(run):
        asked.append(run)
        # As if a W were twice as wide as another letter, and 8 of them fit.
        return sum(2 if char == "W" else 1 for char in run) <= 16

    assert breakable(text, fits) == expected
    # Only what could be too long is asked about, without what ends a run.
    assert asked and all(len(run) > MAX_RUN for run in asked)
    assert not any(char in run for run in asked for char in " \n" + DRAWING)


def test_nothing_is_asked_about_runs_that_are_short_enough():
    def fits(run):
        raise AssertionError(run)

    text = "keep going and draw every day " + "12345678"
    assert breakable(text, fits) == text


def test_every_valid_text_stays_the_same_except_for_those_places():
    import random

    chance = random.Random(13)
    alphabet = "aW1.-_ " + DRAWING + EMOJI + chr(0x301) + chr(0x200D) + chr(0x430)
    for _ in range(2000):
        text = "".join(chance.choice(alphabet) for _ in range(chance.randrange(41)))
        made = breakable(text)
        assert made.replace(Z, "") == text
        assert Z + Z not in made and not made.startswith(Z) and not made.endswith(Z)
        # Not before an accent or a joiner.
        assert Z + chr(0x301) not in made and Z + chr(0x200D) not in made
