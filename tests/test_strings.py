import json
import re
from importlib.resources import files
from string import Formatter

import pytest

from godraw import strings
from godraw.strings import LANGUAGES, STRINGS

# The one that the other files are compared with, and that the tests use.
FIRST = "zh_CN"
OTHERS = [language for language in LANGUAGES if language != FIRST]
# Chinese characters, and the two kinds of letters that only Japanese has.
CHINESE = re.compile(f"[{chr(0x4E00)}-{chr(0x9FFF)}]")
JAPANESE = re.compile(f"[{chr(0x3040)}-{chr(0x30FF)}]")
# What English has besides the letters and signs of a keyboard.
SIGNS = {chr(code) for code in (0x201C, 0x201D, 0xB7, 0x2013, 0x2014, 0x2191, 0x2193)}
# Between the parts of the text of the bar.
GAP = "   "
# What Windows does not allow in the name of a file.
NOT_IN_FILE_NAMES = set('\\/:*?"<>|')


@pytest.fixture
def restored():
    """Use the language of all other tests again."""
    yield
    strings.use(FIRST)


def fields(text: str) -> list[str]:
    """Return the names that the text is given when it is formatted."""
    return sorted(name for _, name, _, _ in Formatter().parse(text) if name is not None)


def test_languages_are_the_files_that_exist():
    # Other data, like the lines of the icons, has other names.
    names = {
        path.name
        for path in files("godraw").iterdir()
        if path.name.startswith("strings.") and path.name.endswith(".json")
    }

    assert names == {f"strings.{language}.json" for language in LANGUAGES}


@pytest.mark.parametrize("language", LANGUAGES)
def test_language_has_every_text_once(language):
    text = files("godraw").joinpath(f"strings.{language}.json").read_text("utf-8")

    # A dictionary would silently keep the last of two.
    keys = [key for key, _ in json.loads(text, object_pairs_hook=list)]

    assert len(set(keys)) == len(keys)


def test_the_first_language_is_the_one_that_is_used():
    assert LANGUAGES[0] == FIRST
    assert STRINGS == strings.load(FIRST)


def test_english_is_a_language():
    assert "en" in LANGUAGES


@pytest.mark.parametrize("language", OTHERS)
def test_language_has_the_same_texts(language):
    assert list(strings.load(language)) == list(strings.load(FIRST))


@pytest.mark.parametrize("language", OTHERS)
def test_language_has_lists_of_the_same_length(language):
    first, other = strings.load(FIRST), strings.load(language)

    for key, value in first.items():
        assert type(other[key]) is type(value), key
        if isinstance(value, list):
            assert len(other[key]) == len(value), key
            # The empty ones are the days that the heatmap does not name.
            assert [bool(text) for text in other[key]] == [
                bool(text) for text in value
            ], key


@pytest.mark.parametrize("language", OTHERS)
def test_language_formats_texts_with_the_same_names(language):
    first, other = strings.load(FIRST), strings.load(language)

    for key, value in first.items():
        if isinstance(value, str):
            assert fields(other[key]) == fields(value), key


@pytest.mark.parametrize("language", LANGUAGES)
def test_language_has_no_empty_text(language):
    for key, value in strings.load(language).items():
        if isinstance(value, str):
            assert value.strip(), key
            assert value == value.strip() or key == "records.separator", key


@pytest.mark.parametrize("language", LANGUAGES)
def test_names_in_lists_are_different_and_can_be_options(language):
    from godraw.options import Options, dump_options

    texts = strings.load(language)
    categories, steps = texts["picker.categories"], texts["picker.steps"]

    assert len(set(categories)) == len(categories)
    assert len(set(steps)) == len(steps)
    # Raises if a name is too long or has characters that cannot be used.
    dump_options(Options(dict.fromkeys(categories), list(steps)))


@pytest.mark.parametrize("language", LANGUAGES)
def test_exported_file_can_have_its_name(language):
    name = strings.load(language)["export.file_name"].format(day="2026-12-12")

    assert not NOT_IN_FILE_NAMES & set(name)


def test_english_has_no_chinese_or_japanese():
    for key, value in strings.load("en").items():
        for text in value if isinstance(value, list) else [value]:
            assert not CHINESE.search(text) and not JAPANESE.search(text), key


def test_english_has_only_its_own_letters_and_signs():
    for key, value in strings.load("en").items():
        for text in value if isinstance(value, list) else [value]:
            assert all(sign.isascii() or sign in SIGNS for sign in text), key


@pytest.mark.parametrize("language", OTHERS)
def test_language_names_the_app_the_same(language):
    assert strings.load(language)["app.name"] == strings.load(FIRST)["app.name"]


@pytest.mark.parametrize("language", OTHERS)
def test_language_joins_names_the_same(language):
    key = "records.separator"

    assert strings.load(language)[key] == strings.load(FIRST)[key]


@pytest.mark.parametrize("language", OTHERS)
def test_language_has_the_same_gaps_in_the_bar(language):
    first, other = strings.load(FIRST), strings.load(language)

    for key in (key for key in first if key.startswith("bar.")):
        assert other[key].count(GAP) == first[key].count(GAP), key
        # Not a wider or a narrower one either.
        parts = other[key].split(GAP)
        assert all(part == part.strip() and "  " not in part for part in parts), key


def test_japanese_is_a_language():
    assert "ja" in LANGUAGES


def test_japanese_has_its_own_letters_in_most_texts():
    texts = [text for text in strings.load("ja").values() if isinstance(text, str)]
    written = [text for text in texts if CHINESE.search(text) or JAPANESE.search(text)]

    # The others are numbers, names and formats, like in the other languages.
    assert len(written) > len(texts) * 0.8
    # Not Chinese, which has none of these letters.
    assert sum(1 for text in written if JAPANESE.search(text)) > len(written) * 0.6


def test_japanese_differs_from_chinese_where_the_words_differ():
    first, japanese = strings.load(FIRST), strings.load("ja")

    for key in ("menu.exit", "timer.start", "records.delete_selected", "page.timing"):
        assert japanese[key] != first[key], key


def test_using_a_language_changes_the_texts_where_they_are(restored):
    before = dict(STRINGS)

    strings.use("en")

    # Every module has imported this dictionary itself.
    assert STRINGS is strings.STRINGS
    assert STRINGS == strings.load("en")
    assert STRINGS != before


def test_using_the_first_language_again_restores_all_texts(restored):
    before = dict(STRINGS)
    strings.use("en")

    strings.use(FIRST)

    assert STRINGS == before
    assert list(STRINGS) == list(before)


def test_using_a_language_leaves_no_text_of_the_one_before(restored):
    STRINGS["only.here"] = "left"

    strings.use("en")

    assert "only.here" not in STRINGS


@pytest.mark.parametrize("language", ["fr", "", "zh_CN/../en", "EN"])
def test_unknown_language_is_refused_and_changes_nothing(language, restored):
    before = dict(STRINGS)

    with pytest.raises(ValueError):
        strings.use(language)

    assert STRINGS == before


@pytest.mark.parametrize("language", ["fr", "", "zh_CN/../en"])
def test_unknown_language_is_not_loaded(language):
    with pytest.raises(ValueError):
        strings.load(language)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("system", [[], ["fr-FR"], ["zh-Hans-CN"], ["ja-JP"]])
def test_language_that_the_user_chose_is_used_whatever_windows_has(language, system):
    assert strings.choose(language, system) == language


@pytest.mark.parametrize(
    "system, language",
    [
        (["zh-Hans-CN", "zh-CN", "zh-Hans", "zh", "en-US", "ja-JP"], "zh_CN"),
        (["zh"], "zh_CN"),
        (["zh_CN"], "zh_CN"),
        (["ZH-cn"], "zh_CN"),
        # GoDraw has one kind of Chinese.
        (["zh-Hant-TW", "zh-TW", "ja-JP"], "zh_CN"),
        (["zh-HK"], "zh_CN"),
        (["ja-Jpan-JP", "ja-JP", "ja", "zh-CN"], "ja"),
        (["ja"], "ja"),
        (["ja_JP"], "ja"),
        (["en-Latn-US", "en-US", "en"], "en"),
        (["en-GB", "zh-CN"], "en"),
        # Only what Windows itself is shown in, not what else the user reads.
        (["fr-Latn-CA", "fr-CA", "fr", "ja-JP", "zh-CN"], "en"),
        (["de-DE"], "en"),
        (["ko-KR", "ja-JP"], "en"),
        # Not a language that begins like one of these.
        (["jam"], "en"),
        (["zha-CN"], "en"),
        ([""], "en"),
        ([], "en"),
    ],
)
@pytest.mark.parametrize("wanted", ["", "fr", "zh", "zh-CN", "EN", "en ", None, ["en"]])
def test_language_of_windows_is_used_unless_the_user_chose_one(system, language, wanted):
    assert strings.choose(wanted, system) == language
    # It can be given what is read once.
    assert strings.choose(wanted, iter(system)) == language


def test_choosing_a_language_does_not_use_it():
    assert strings.choose("ja", ["en"]) == "ja"
    assert strings.language() == FIRST


def test_each_language_has_its_name_in_itself():
    names = strings.names()
    assert list(names) == list(LANGUAGES)
    assert names["en"] == "English"
    assert CHINESE.search(names["zh_CN"]) and not JAPANESE.search(names["zh_CN"])
    assert CHINESE.search(names["ja"]) and names["ja"] != names["zh_CN"]
    assert len(set(names.values())) == len(LANGUAGES)
    for language in LANGUAGES:
        assert names[language] == strings.load(language)["language.name"]


def test_names_of_languages_do_not_depend_on_the_one_that_is_used(restored):
    names = strings.names()
    strings.use("ja")
    assert strings.names() == names
    # And asking for them uses none.
    assert strings.language() == "ja"
