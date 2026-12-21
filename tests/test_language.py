"""What is written in the language of the texts, besides the texts (F19)."""

from datetime import datetime

import pytest
from PySide6.QtCore import QDate
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from godraw import strings, views
from godraw.breakdown_view import BreakdownView
from godraw.buttons import Button
from godraw.clicks import ClickFilter
from godraw.heat_view import month_text
from godraw.labels import BodyLabel
from godraw.options import Options
from godraw.record_editor import RecordEditor
from godraw.record_text import LOCALES, day_text, locale
from godraw.records import Record, Source
from godraw.strings import LANGUAGES, STRINGS
from godraw.theme import set_font, use_fonts, used_families
from godraw.timing_page import MinutesBox

FIRST = LANGUAGES[0]
# A Thursday.
DAY = "2026-12-03"
LONG = {
    "zh_CN": chr(0x661F) + chr(0x671F) + chr(0x56DB),
    "en": "Thursday, December 3, 2026",
    "ja": chr(0x6728) + chr(0x66DC) + chr(0x65E5),
}
SHORT = {"en": "Dec 3"}
FIELD = {"en": "Dec 3, 2026"}
JANUARY, DECEMBER = {"en": "Jan"}, {"en": "Dec"}
MONTH = chr(0x6708)


@pytest.fixture(autouse=True)
def starts_in_the_first_language():
    """No test may leave another language to the tests after it."""
    assert strings.language() == FIRST
    assert STRINGS["menu.exit"] == strings.load(FIRST)["menu.exit"]


@pytest.fixture
def window(app):
    """A window that an editor or a view is shown in."""
    window = QWidget()
    window.resize(600, 700)
    window.show()
    yield window
    window.close()
    window.deleteLater()
    QApplication.processEvents()


def record():
    start = round(datetime.fromisoformat(f"{DAY} 14:05").timestamp() * 1000)
    return Record(1, "s", Source.MANUAL, "", "", DAY, start, start + 60_000, 5)


def test_language_is_the_first_until_another_is_used(use_language):
    assert strings.language() == FIRST

    use_language("en")

    assert strings.language() == "en"


def test_language_is_not_changed_by_one_that_is_refused(use_language):
    use_language("en")

    with pytest.raises(ValueError):
        use_language("fr")

    assert strings.language() == "en"
    assert STRINGS == strings.load("en")


def test_every_language_names_days_and_months_itself():
    assert set(LOCALES) == set(LANGUAGES)
    names = {language: LOCALES[language].dayName(4) for language in LANGUAGES}
    assert len(set(names.values())) == len(LANGUAGES)


@pytest.mark.parametrize("language", LANGUAGES)
def test_day_is_written_in_the_language(language, use_language):
    use_language(language)

    assert locale() is LOCALES[language]
    assert LONG[language] in day_text(DAY)
    if language in SHORT:
        assert day_text(DAY) == LONG[language]
        assert day_text(DAY, short=True) == SHORT[language]
    # Nothing of another language, like the name of a month of Windows.
    for other in LANGUAGES:
        if other != language:
            assert LONG[other] not in day_text(DAY)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("key", ["records.date_format", "records.day_format"])
def test_every_day_is_read_back_from_how_it_is_written(language, key, use_language):
    use_language(language)
    written = set()

    for month in range(1, 13):
        for day in (1, 9, 28):
            date = QDate(2026, month, day)
            text = locale().toString(date, STRINGS[key])
            written.add(text)
            assert "2026" in text and str(day) in text, text
            assert locale().toDate(text, STRINGS[key]) == date, text
    assert len(written) == 36


@pytest.mark.parametrize("language", LANGUAGES)
def test_short_day_tells_month_and_day(language, use_language):
    use_language(language)

    days = [f"2026-{month:02}-{day:02}" for month in range(1, 13) for day in (1, 9, 28)]
    texts = {day_text(day, short=True) for day in days}

    assert len(texts) == 36
    assert not any("2026" in text for text in texts)


@pytest.mark.parametrize("language", LANGUAGES)
def test_field_of_the_editor_shows_the_day_in_the_language(
    window, language, use_language
):
    use_language(language)
    accent, clicks = QColor("#005fb8"), ClickFilter(window)
    editor = RecordEditor(record(), Options({}, []), accent, clicks, window)
    editor.show()
    QApplication.processEvents()
    date = QDate(2026, 12, 3)

    text = editor.date_field.text()

    assert text == locale().toString(date, STRINGS["records.date_format"])
    assert text == FIELD.get(language, text)
    assert editor.date_field.date() == date
    assert editor.date_field.locale() == locale()


@pytest.mark.parametrize("language", LANGUAGES)
def test_months_of_the_heatmap_are_named_in_the_language(language, use_language):
    use_language(language)

    names = [month_text(2026, month) for month in range(1, 13)]

    assert len(set(names)) == 12
    assert names[0] == JANUARY.get(language, "1" + MONTH)
    assert names[11] == DECEMBER.get(language, "12" + MONTH)


def test_step_without_a_name_is_called_what_the_texts_say_now(window, monkeypatch):
    monkeypatch.setitem(STRINGS, "statistics.no_step", "none of them")
    view = BreakdownView()
    view.setParent(window)
    view.resize(520, 600)
    view.show()
    view.show_sums({("role", ""): 60_000, ("role", "line"): 120_000})
    QApplication.processEvents()

    view.expanders[0].click()
    QApplication.processEvents()

    assert "none of them" in [line.name.text() for line in view.lines]


def test_widest_total_is_written_like_the_texts_say_now(monkeypatch):
    assert views.widest_total() == views.format_minutes(24 * 60 * 60_000 - 1)

    monkeypatch.setitem(STRINGS, "stats.hours_minutes", "{hours} hours {minutes}")

    assert views.widest_total() == "23 hours 59"


OTHER_FONTS = ["Segoe UI", "Microsoft YaHei", "PingFang SC"]
JAPANESE_FONTS = ["Yu Gothic UI", "Segoe UI", "Microsoft YaHei"]


@pytest.fixture
def fonts():
    """Change the fonts to those of a language, until the test ends."""
    yield use_fonts
    use_fonts(FIRST)


@pytest.mark.parametrize("language", LANGUAGES)
def test_japanese_has_the_font_that_windows_draws_it_with(app, fonts, language):
    expected = JAPANESE_FONTS if language == "ja" else OTHER_FONTS
    assert used_families() == OTHER_FONTS
    fonts(language)
    assert used_families() == expected
    label, button = BodyLabel("a"), Button("a")
    assert label.font().families() == button.font().families() == expected
    fonts(FIRST)
    assert used_families() == OTHER_FONTS
    assert BodyLabel("a").font().families() == OTHER_FONTS


@pytest.mark.parametrize("first", ["inside", "box"])
def test_what_exists_is_drawn_with_the_fonts_of_another_language(
    app, fonts, monkeypatch, first
):
    root = QWidget()
    label, small, button = BodyLabel("a", root), BodyLabel("a", root), Button("a", root)
    set_font(small, 11, QFont.Weight.DemiBold)
    # These have fonts for something else, or none of their own.
    time, plain = views._mono("0", 14), QLabel("a", root)
    time.setParent(root)
    others = {part: part.font().families() for part in (time, plain)}
    box = QWidget(root)
    set_font(box, 13)
    inside = QLabel("a", box)
    # A field with buttons, whose field for the text follows its font.
    number = MinutesBox("a", range(1, 100))
    number.setParent(root)
    # Qt gives the widgets in any order. What follows the font of another
    # widget can come before it, or after it.
    all_widgets = QApplication.allWidgets
    ahead = inside if first == "inside" else box

    def ordered():
        return sorted(all_widgets(), key=lambda part: part is not ahead)

    monkeypatch.setattr(QApplication, "allWidgets", ordered)
    root.show()
    QApplication.processEvents()
    try:
        for language, expected in (("ja", JAPANESE_FONTS), ("en", OTHER_FONTS)):
            fonts(language)
            for part in (label, small, button, box, inside, number, number.lineEdit()):
                assert part.font().families() == expected
            assert number.lineEdit().font().pixelSize() == number.font().pixelSize()
            assert (small.font().pixelSize(), small.font().weight()) == (
                11,
                QFont.Weight.DemiBold,
            )
            assert label.font().pixelSize() == 14
            for part, families in others.items():
                assert part.font().families() == families
            # What only follows the font around it still does.
            set_font(box, 20 if language == "ja" else 13)
            assert inside.font().pixelSize() == box.font().pixelSize()
            assert inside.font().families() == expected
    finally:
        root.close()
        root.deleteLater()
