"""The categories and steps that can be selected (F7)."""

import json
import unicodedata
from collections.abc import Iterable
from typing import NamedTuple

from godraw.strings import STRINGS

MAX_LENGTH = 20


class Options(NamedTuple):
    """The names in each row, in the order in which they are shown."""

    # Each with its own steps, or None if it uses the common steps.
    categories: dict[str, list[str] | None]
    # The common steps.
    steps: list[str]

    def steps_for(self, category: str) -> list[str]:
        """Return the steps of a category, or the common ones if there is none."""
        steps = self.categories.get(category)
        return self.steps if steps is None else steps

    def existing(self, category: str, step: str) -> tuple[str, str]:
        """Return both, with "" for a category or step that does not exist."""
        if category not in self.categories:
            category = ""
        if step not in self.steps_for(category):
            step = ""
        return category, step


def clean_name(text: str, limit: int = MAX_LENGTH) -> str:
    """Return the name without extra spaces, or "" if it cannot be used."""
    name = " ".join(text.split())
    # Control characters, and halves of characters, which cannot be saved.
    refused = any(unicodedata.category(char) in ("Cc", "Cs") for char in name)
    return "" if refused or len(name) > limit else name


def name_error(
    text: str, others: Iterable[str], limit: int = MAX_LENGTH, kind: str = "options"
) -> str:
    """Return why a name cannot be added to the others, or "" if it can.

    The kind is that of the names, which have their own words for it.
    """
    name = clean_name(text, limit)
    if not text.split():
        reason = "empty"
    elif len(" ".join(text.split())) > limit:
        reason = "long"
    elif not name:
        reason = "characters"
    elif name.casefold() in {other.casefold() for other in others}:
        reason = "duplicate"
    else:
        return ""
    return STRINGS[f"{kind}.error.{reason}"]


def change_name[T](names: dict[str, T], old: str, new: str) -> dict[str, T | None]:
    """Return a copy of the names where one was changed, in the same position.

    If old is empty, add the new one at the end. If new is empty, remove the
    old one.
    """
    if not old:
        return {**names, new: None}
    return {
        new if name == old else name: value
        for name, value in names.items()
        if new or name != old
    }


def change_step(steps: list[str], old: str, new: str) -> list[str]:
    """Like change_name(), for steps."""
    return list(change_name(dict.fromkeys(steps), old, new))


def _is_valid(options: Options) -> bool:
    if not isinstance(options.categories, dict):
        return False
    rows = [list(options.categories), options.steps]
    rows += [steps for steps in options.categories.values() if steps is not None]
    return all(
        isinstance(row, list)
        and all(isinstance(name, str) for name in row)
        and all(name and name == clean_name(name) for name in row)
        # Names in the same row must differ by more than case.
        and len({name.casefold() for name in row}) == len(row)
        for row in rows
    )


def load_options(text: object) -> Options:
    """Return the default options if the text is missing or invalid."""
    try:
        data = json.loads(text)
        options = Options(data["categories"], data["steps"])
        if _is_valid(options):
            return options
    # Text with too many levels causes a RecursionError.
    except (TypeError, ValueError, KeyError, RecursionError):
        pass
    categories, steps = STRINGS["picker.categories"], STRINGS["picker.steps"]
    return Options(dict.fromkeys(categories), list(steps))


def dump_options(options: Options) -> str:
    # They would all be replaced by the defaults after a restart.
    if not _is_valid(options):
        raise ValueError("These options are invalid.")
    return json.dumps(options._asdict())
