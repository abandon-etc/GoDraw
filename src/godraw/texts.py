"""What the user wants to read in each state of the timing (F13)."""

import json
import random
import time
import unicodedata
from collections.abc import Callable
from typing import NamedTuple

from godraw.options import clean_name, name_error

# Of the manual timing, and then of the automatic one.
# The first three are of manual timing. Automatic timing is "waiting" while it
# is not timing and has no time, and "inactive" while it is not timing. So
# without texts for "waiting", those for "inactive" are shown then too.
STATES = ("idle", "running", "paused", "waiting", "active", "inactive")
# Of a text, in characters.
MAX_LENGTH = 40
# For each state.
MAX_TEXTS = 20
# How long each text is shown, in seconds. Like in the prototype.
INTERVALS = range(3, 601)
DEFAULT_INTERVAL = 10
# How many characters without a place to end a line fit into the narrowest
# status of the floating window.
MAX_RUN = 8
ZERO_WIDTH_SPACE = "\u200b"


class Texts(NamedTuple):
    """The texts for each state, in the order in which they were written.

    A state without any shows the text of GoDraw.
    """

    states: dict[str, list[str]]
    # Instead of one after the other.
    random: bool = False
    interval: int = DEFAULT_INTERVAL


class Rotation:
    """Remembers which text of each state is shown, and since when.

    A text is replaced when that is longer ago than the interval, also if
    another state was shown meanwhile. But not while it is the text that is
    held, because not all of it was seen yet.
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        choose: Callable[[int], int] = random.randrange,
    ):
        self._clock = clock
        self._choose = choose
        self._shown: dict[str, tuple[int, float]] = {}

    def text(self, texts: Texts, state: str, held: str | None = None) -> str | None:
        """Return what to show now, or None if the state has no texts."""
        row = texts.states[state]
        if not row:
            return None
        now = self._clock()
        if state not in self._shown:
            index, since = self._choose(len(row)) if texts.random else 0, now
        else:
            index, since = self._shown[state]
            if now - since >= texts.interval and row[index % len(row)] != held:
                # In a random order, it is one of the others.
                others = len(row) - 1
                index += 1 + (self._choose(others) if texts.random and others else 0)
                since = now
        # Texts can have been removed.
        index %= len(row)
        self._shown[state] = index, since
        return row[index]


def clean_text(text: str) -> str:
    """Return the text as one line, or "" if it cannot be used."""
    return clean_name(text, MAX_LENGTH)


def breakable(text: str, fits: Callable[[str], bool] | None = None) -> str:
    """Return the text so that lines can also end within long words or
    numbers.

    A label only ends lines between words. One long word would make it wider
    than the floating window, so this adds places to end a line that cannot
    be seen. Characters like the Chinese ones need none, and neither does a
    word of which this is told that it fits: a line would otherwise end in
    it, where the next line could have started with it.
    """
    parts, run = [], ""
    for char in text + " ":
        if char in " \n" or unicodedata.east_asian_width(char) in "WF":
            whole = len(run) <= MAX_RUN or (fits is not None and fits(run))
            parts += run if whole else _cut(run), char
            run = ""
        else:
            run += char
    # Without the space that ended the last run.
    return "".join(parts)[:-1]


def _cut(run: str) -> str:
    parts, length = [], 0
    for char in run:
        # Not within a character that consists of several.
        if unicodedata.category(char)[0] not in "MC":
            length += 1
            if length > MAX_RUN:
                parts.append(ZERO_WIDTH_SPACE)
                length = 1
        parts.append(char)
    return "".join(parts)


def text_error(text: str, others: list[str]) -> str:
    """Return why a text cannot be added to the others of its state, or ""."""
    return name_error(text, others, MAX_LENGTH, "texts")


def _is_valid(texts: Texts) -> bool:
    return (
        isinstance(texts.states, dict)
        and list(texts.states) == list(STATES)
        and all(
            isinstance(row, list)
            and len(row) <= MAX_TEXTS
            and all(isinstance(text, str) for text in row)
            and all(text and text == clean_text(text) for text in row)
            # Showing the same one twice would look like nothing changed.
            and len({text.casefold() for text in row}) == len(row)
            for row in texts.states.values()
        )
        and isinstance(texts.random, bool)
        # True is a number too.
        and type(texts.interval) is int
        and texts.interval in INTERVALS
    )


def load_texts(text: object) -> Texts:
    """Return no texts, with the default settings, if the text is missing or
    invalid.

    States that are missing have no texts, and unknown ones are left out, so
    that other versions of GoDraw can have other states.
    """
    try:
        data = json.loads(text)
        states = {state: data["states"].get(state, []) for state in STATES}
        texts = Texts(states, data["random"], data["interval"])
        if _is_valid(texts):
            return texts
    # Text with too many levels causes a RecursionError.
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
        pass
    return Texts({state: [] for state in STATES})


def dump_texts(texts: Texts) -> str:
    # They would all be gone after a restart.
    if not _is_valid(texts):
        raise ValueError("These texts are invalid.")
    return json.dumps(texts._asdict())
