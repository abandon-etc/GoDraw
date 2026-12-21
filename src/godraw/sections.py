"""The parts of the panel, which the user can put in another order, and some
of which can be hidden (F14)."""

import json
from typing import NamedTuple

# From the top, as they are at first.
SECTIONS = ("auto", "manual", "picker", "totals", "records")
# The two kinds of timing are turned off in their own settings, which also
# stops them.
HIDEABLE = frozenset({"picker", "totals", "records"})
# The texts that name them. The cards of the timing and the records already
# have a title.
TITLES = {
    "auto": "timing.automatic",
    "manual": "timing.manual",
    "picker": "sections.picker",
    "totals": "sections.totals",
    "records": "records.title",
}


class Sections(NamedTuple):
    """All sections from the top, and those that are not shown."""

    order: tuple[str, ...] = SECTIONS
    hidden: frozenset[str] = frozenset()


def _is_valid(sections: Sections) -> bool:
    return (
        isinstance(sections.order, tuple)
        and all(isinstance(name, str) for name in sections.order)
        # Each of them once.
        and sorted(sections.order) == sorted(SECTIONS)
        and isinstance(sections.hidden, frozenset)
        and sections.hidden <= HIDEABLE
    )


def load_sections(text: object) -> Sections:
    """Return the sections as they are at first if the text is missing or
    invalid.

    Unknown sections are left out, and missing ones come last, so that other
    versions of GoDraw can have other sections.
    """
    try:
        data = json.loads(text)
        order, hidden = data["order"], data["hidden"]
        # The characters of a text are not names.
        if isinstance(order, list) and isinstance(hidden, list):
            known = [name for name in order if name in SECTIONS]
            known += [name for name in SECTIONS if name not in known]
            sections = Sections(tuple(known), frozenset(hidden) & HIDEABLE)
            if _is_valid(sections):
                return sections
    # Text with too many levels causes a RecursionError.
    except (TypeError, ValueError, KeyError, RecursionError):
        pass
    return Sections()


def dump_sections(sections: Sections) -> str:
    # A section could be gone, or one that cannot be turned on again.
    if not _is_valid(sections):
        raise ValueError("These sections are invalid.")
    return json.dumps({"order": sections.order, "hidden": list(sections.hidden)})
