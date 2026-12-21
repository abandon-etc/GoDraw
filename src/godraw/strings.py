import json
from collections.abc import Iterable
from importlib.resources import files
from typing import Any

# Each has a file with the same texts. The first is used until another is.
LANGUAGES = ("zh_CN", "en", "ja")


def load(language: str) -> dict[str, Any]:
    """Return the texts of a language, without using them."""
    if language not in LANGUAGES:
        raise ValueError(f"There are no texts in this language: {language!r}")
    name = f"strings.{language}.json"
    return json.loads(files("godraw").joinpath(name).read_text(encoding="utf-8"))


def names() -> dict[str, str]:
    """Return the name of each language, in that language."""
    return {language: load(language)["language.name"] for language in LANGUAGES}


def use(language: str) -> None:
    """Change the texts to those of a language, for all that is written later."""
    global _used
    texts = load(language)
    # Not a new dictionary, because every module has imported this one.
    STRINGS.clear()
    STRINGS.update(texts)
    _used = language


def language() -> str:
    """Return the language that the texts are in now."""
    return _used


def choose(wanted: object, system: Iterable[str]) -> str:
    """Return the wanted language. If it is none of them, return the one for
    the first language of the system, which is English for all others."""
    if wanted in LANGUAGES:
        return wanted
    first = next(iter(system), "")
    start = first.replace("_", "-").split("-")[0].lower()
    return {"zh": "zh_CN", "ja": "ja"}.get(start, "en")


# Values are text, or lists of text for the default picker options.
STRINGS: dict[str, Any] = load(LANGUAGES[0])
_used = LANGUAGES[0]
