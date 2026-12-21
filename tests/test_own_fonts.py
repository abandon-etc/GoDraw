"""The handwriting that draws the text in the own look of GoDraw."""

import hashlib
import math
from importlib.resources import files

import pytest
from PySide6.QtGui import (
    QFont,
    QFontDatabase,
    QFontInfo,
    QFontMetricsF,
    QImage,
    QPainter,
    QRawFont,
    QTextLayout,
)
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from godraw import strings, theme, views
from godraw.buttons import Button
from godraw.controls import Switch, setting_card
from godraw.fields import TextField
from godraw.labels import BodyLabel, CaptionLabel
from godraw.settings import STYLES
from godraw.strings import LANGUAGES
from godraw.theme import (
    font_families,
    handwriting,
    make_font,
    scaled,
    set_font,
    use_fonts,
    use_handwriting,
    use_style,
    used_families,
)

FOLDER = files("godraw") / "fonts"
# How large each file is, and its SHA-256: they are as their makers gave
# them, but for the Chinese font, whose outlines were merged. The file
# README.md of the folder says how.
FILES = {
    "XiguanTi-7838-Merged.otf": (
        3736084,
        "90a5fb3a2b4ca32d0fb2233f7263153e57c16259411abb326026861ff8417eec",
    ),
    "XiguanTi-7838.txt": (
        1298,
        "8b49fabe3e1d97c5bdeebde8ea530c2bb88ad2de8032ab4cf9faaf66f251f05a",
    ),
    "ARPHICPL.TXT": (
        6959,
        "ba74a961aaa5fa7e73dc67276df2781ba405da2cb30c52c9d9eee9c200d4d11e",
    ),
    "Schoolbell-Regular.ttf": (
        47912,
        "5c95c4513ba2908d82ae7f2205dabb6c3e887181bd7ee4d78e1fb5f8b618d701",
    ),
    "Schoolbell-LICENSE.txt": (
        11560,
        "3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5",
    ),
    "ZenKurenaido-Regular.ttf": (
        4303064,
        "89b7253fed71b11215c28f3c9b6415daded3765dd0cb417e52208db05edb96b7",
    ),
    "ZenKurenaido-OFL.txt": (
        4493,
        "31d7eface0bbcfc2bea600a7af42b6355e76f0aa87f0c7f811006d8366257f25",
    ),
}
FONT_FILES = {
    "zh_CN": "XiguanTi-7838-Merged.otf",
    "en": "Schoolbell-Regular.ttf",
    "ja": "ZenKurenaido-Regular.ttf",
}
# The names of the fonts where the tests run. Windows has a Chinese name
# for the first one.
CHINESE, ENGLISH, JAPANESE = "Xiguan Ti 7838 Merged", "Schoolbell", "Zen Kurenaido"
USUAL = ["Segoe UI", "Microsoft YaHei", "PingFang SC"]
USUAL_JAPANESE = ["Yu Gothic UI", "Segoe UI", "Microsoft YaHei"]
# The English one is first in every language: it draws the letters and the
# digits, and the others what it does not have.
OWN = {
    "zh_CN": [ENGLISH, CHINESE, *USUAL],
    "en": [ENGLISH, CHINESE, *USUAL],
    "ja": [ENGLISH, JAPANESE, CHINESE, *USUAL_JAPANESE],
}
# The characters of the texts that the handwriting of a language does not
# have, with the English one. Another font draws them: they are arrows.
MISSING = {"zh_CN": {0x2191, 0x2193}, "en": {0x2191, 0x2193}, "ja": set()}


# How much larger the handwriting of each language is written: the user
# chose these from pictures.
SCALE = {"zh_CN": 1.4, "en": 1.12, "ja": 1.1}
# What 11, 12, 13 and 14 become.
SIZES = {"zh_CN": [15, 17, 18, 20], "en": [12, 13, 15, 16], "ja": [12, 13, 14, 15]}


def usual(language):
    return USUAL_JAPANESE if language == "ja" else USUAL


@pytest.fixture
def fonts(app):
    """Change the look and the fonts for a language, until the test ends."""

    def change(style, language):
        use_style(style)
        use_fonts(language)

    yield change
    use_handwriting(True)
    change(STYLES[0], LANGUAGES[0])


@pytest.fixture
def loaded(app, monkeypatch):
    """Forget which fonts were loaded, and list the sizes of the files
    that are loaded from now on."""
    sizes = []
    load = QFontDatabase.addApplicationFontFromData

    def counted(data):
        sizes.append(len(data))
        return load(data)

    monkeypatch.setattr(theme, "_own_families", {})
    monkeypatch.setattr(QFontDatabase, "addApplicationFontFromData", counted)
    return sizes


def characters(texts):
    """Every character of the texts of a language."""
    if isinstance(texts, str):
        return set(texts)
    values = texts.values() if isinstance(texts, dict) else texts
    return set().union(*(characters(value) for value in values))


@pytest.mark.parametrize("name", FILES)
def test_files_of_the_fonts_have_not_changed(name):
    data = (FOLDER / name).read_bytes()
    assert (len(data), hashlib.sha256(data).hexdigest()) == FILES[name]


def test_folder_of_the_fonts_has_nothing_else():
    names = {entry.name for entry in FOLDER.iterdir()}
    assert names == {*FILES, "README.md"}
    readme = (FOLDER / "README.md").read_text(encoding="utf-8")
    for name in FILES:
        assert name in readme


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_language_has_its_own_handwriting(app, fonts, language):
    assert font_families(language) == usual(language)
    fonts("godraw", language)
    assert font_families(language) == used_families() == OWN[language]
    label, button = BodyLabel("a"), Button("a")
    assert label.font().families() == button.font().families() == OWN[language]
    # It is what draws the text, and not only named.
    assert QFontInfo(label.font()).family() == ENGLISH
    fonts("windows", language)
    assert font_families(language) == used_families() == usual(language)
    assert BodyLabel("a").font().families() == usual(language)


@pytest.mark.parametrize("language", LANGUAGES)
def test_fonts_are_the_files_of_the_app(app, fonts, language):
    fonts("godraw", language)
    data = (FOLDER / FONT_FILES[language]).read_bytes()
    assert QRawFont(data, 14).familyName() in OWN[language][:2]
    assert QRawFont(data, 14).familyName() == {
        "zh_CN": CHINESE,
        "en": ENGLISH,
        "ja": JAPANESE,
    }[language]
    assert theme.OWN_FONT_FILES == FONT_FILES


def test_windows_look_loads_no_font(app, fonts, loaded):
    for language in LANGUAGES:
        fonts("windows", language)
        assert font_families(language) == used_families() == usual(language)
    assert loaded == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_own_look_can_write_in_the_fonts_of_windows(app, fonts, loaded, language):
    assert handwriting()
    use_handwriting(False)
    assert not handwriting()
    fonts("godraw", language)
    assert font_families(language) == used_families() == usual(language)
    label = BodyLabel("a")
    assert label.font().families() == usual(language)
    assert drawn_by("A", used_families()) != ENGLISH
    # Its files are not even read.
    assert loaded == []
    # What exists is written in the handwriting again, when that is wanted.
    use_handwriting(True)
    fonts("godraw", language)
    assert used_families() == label.font().families() == OWN[language]
    assert drawn_by("A", used_families()) == ENGLISH
    use_handwriting(False)
    fonts("godraw", language)
    assert used_families() == label.font().families() == usual(language)
    # The look of Windows has none in any case.
    use_handwriting(True)
    fonts("windows", language)
    assert used_families() == usual(language)


def test_each_font_is_loaded_once_and_only_when_it_is_needed(app, fonts, loaded):
    sizes = {language: FILES[name][0] for language, name in FONT_FILES.items()}
    fonts("godraw", "en")
    # Chinese too, for the names that the user gave.
    assert loaded == [sizes["en"], sizes["zh_CN"]]
    # Nothing more for Chinese, which has the English one for its letters.
    fonts("godraw", "zh_CN")
    fonts("windows", "zh_CN")
    fonts("godraw", "en")
    assert loaded == [sizes["en"], sizes["zh_CN"]]
    fonts("godraw", "ja")
    fonts("godraw", "en")
    fonts("godraw", "ja")
    assert loaded == [sizes["en"], sizes["zh_CN"], sizes["ja"]]
    assert used_families() == OWN["ja"]


def test_font_that_qt_cannot_use_is_left_out(app, fonts, monkeypatch):
    monkeypatch.setattr(theme, "_own_families", {})
    monkeypatch.setattr(QFontDatabase, "addApplicationFontFromData", lambda data: -1)
    for language in LANGUAGES:
        fonts("godraw", language)
        assert font_families(language) == used_families() == usual(language)
        assert BodyLabel("a").font().families() == usual(language)


def test_font_whose_file_cannot_be_read_is_left_out(app, fonts, monkeypatch):
    monkeypatch.setattr(theme, "_own_families", {})
    monkeypatch.setitem(theme.OWN_FONT_FILES, "en", "missing.ttf")
    fonts("godraw", "en")
    assert font_families("en") == used_families() == [CHINESE, *USUAL]
    # It is not tried again.
    monkeypatch.setitem(theme.OWN_FONT_FILES, "en", FONT_FILES["en"])
    fonts("godraw", "ja")
    assert used_families() == [JAPANESE, CHINESE, *USUAL_JAPANESE]
    fonts("godraw", "en")
    assert used_families() == [CHINESE, *USUAL]


def test_what_exists_is_drawn_with_the_fonts_of_another_look(app, fonts):
    root = QWidget()
    label, small, button = BodyLabel("a", root), BodyLabel("a", root), Button("a", root)
    set_font(small, 11, QFont.Weight.DemiBold)
    # These have fonts for something else, or none of their own.
    time, plain = views._mono("0", 14), QLabel("a", root)
    time.setParent(root)
    others = {part: part.font().families() for part in (time, plain)}
    root.show()
    QApplication.processEvents()
    try:
        steps = (("godraw", "zh_CN"), ("godraw", "ja"), ("windows", "ja"), ("godraw", "en"))
        for style, language in steps:
            fonts(style, language)
            expected = OWN[language] if style == "godraw" else usual(language)
            for part in (label, small, button):
                assert part.font().families() == expected
            # In the size of the handwriting of the language, or in their own.
            factor = SCALE[language] if style == "godraw" else 1
            assert (small.font().pixelSize(), small.font().weight()) == (
                round(11 * factor),
                QFont.Weight.DemiBold,
            )
            assert label.font().pixelSize() == round(14 * factor)
            assert time.font().pixelSize() == 14
            for part, families in others.items():
                assert part.font().families() == families
    finally:
        root.close()


def filled(path, rule):
    """What a shape covers when it is filled by a rule: how much of each
    point of a square."""
    image = QImage(64, 64, QImage.Format.Format_Grayscale8)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(Qt.GlobalColor.white)
    painter.translate(8, 52)
    path.setFillRule(rule)
    painter.drawPath(path)
    painter.end()
    return image.constBits().tobytes()


def test_lines_of_the_chinese_handwriting_do_not_lie_over_each_other(app):
    # Its outlines are those of PostScript. The font engines of Windows
    # draw holes where closed lines of such a font lie over each other,
    # and in the file as it was given, every piece of a stroke was a
    # closed line of its own.
    data = (FOLDER / FONT_FILES["zh_CN"]).read_bytes()
    assert data[:4] == b"OTTO"
    font = QRawFont(data, 48)
    assert font.isValid()
    count = int.from_bytes(font.fontTable("maxp")[4:6].data(), "big")
    assert count == 6883
    # The glyphs of the texts, and many of the others.
    texts = "".join(sorted(characters(strings.load("zh_CN")) - {"\n"}))
    glyphs = {*font.glyphIndexesForString(texts), *range(0, count, 16)} - {0}
    assert len(glyphs) > 700
    covered = 0
    for glyph in sorted(glyphs):
        path = font.pathForGlyph(glyph)
        any_line = filled(path, Qt.FillRule.WindingFill)
        odd_lines = filled(path, Qt.FillRule.OddEvenFill)
        covered += sum(any_line) / 255
        # Where two lines lie over each other, only one of the rules
        # fills. That was a tenth of the shape of a glyph and more.
        apart = sum(abs(a - b) for a, b in zip(any_line, odd_lines)) / 255
        assert apart < 0.5, glyph
    # The glyphs are not empty: each covers hundreds of points.
    assert covered > 200 * len(glyphs)


@pytest.mark.parametrize("language", LANGUAGES)
def test_handwriting_has_the_characters_of_the_texts(language):
    data = (FOLDER / FONT_FILES[language]).read_bytes()
    font = QRawFont(data, 14)
    english = QRawFont((FOLDER / FONT_FILES["en"]).read_bytes(), 14)
    assert font.isValid() and english.isValid()
    texts = characters(strings.load(language)) - {"\n"}
    missing = {
        ord(c)
        for c in texts
        if not any(part.supportsCharacter(ord(c)) for part in (english, font))
    }
    assert missing == MISSING[language]
    # The Chinese one has the characters that the others miss in names.
    if language == "zh_CN":
        assert all(font.supportsCharacter(ord(c)) for c in "画草稿线")


def drawn_by(character, families, size=14):
    """The font that draws a character of a text with these fonts."""
    font = QFont()
    font.setFamilies(families)
    font.setPixelSize(size)
    layout = QTextLayout(character, font)
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    (run,) = layout.glyphRuns()
    return run.rawFont().familyName()


# A Chinese character that Japanese has too, one that it does not have, and
# one of the letters of Japanese.
BOTH, SIMPLIFIED, KANA = "\u753b", "\u7ebf", "\u306e"


@pytest.mark.parametrize("language", LANGUAGES)
def test_letters_and_digits_are_written_alike_in_every_language(app, fonts, language):
    fonts("godraw", language)
    families = used_families()
    # Also the dot between two names, and the dash between two times: the
    # dot of the Chinese handwriting is as wide as a Chinese character.
    for character in "Aaz059:%\u00b7\u2013":
        assert drawn_by(character, families) == ENGLISH, character
    fonts("windows", language)
    assert drawn_by("A", used_families()) != ENGLISH


def test_characters_are_written_in_the_handwriting_of_the_language(app, fonts):
    # Again after another language, at the same size: Qt must not keep what
    # it found for the fonts after the first one.
    for language in ("zh_CN", "ja", "zh_CN", "en", "ja"):
        fonts("godraw", language)
        families = used_families()
        japanese = language == "ja"
        assert drawn_by(BOTH, families) == (JAPANESE if japanese else CHINESE)
        assert drawn_by(SIMPLIFIED, families) == CHINESE
        if japanese:
            assert drawn_by(KANA, families) == JAPANESE


@pytest.mark.parametrize("language", LANGUAGES)
def test_handwriting_is_written_larger(app, fonts, language):
    assert theme.OWN_SCALE == SCALE
    assert [scaled(size) for size in (11, 12, 13, 14)] == [11, 12, 13, 14]
    fonts("godraw", language)
    assert [scaled(size) for size in (11, 12, 13, 14)] == SIZES[language]
    # Everything that the app writes.
    small, usual_size, large = SIZES[language][1], SIZES[language][3], scaled(20)
    assert CaptionLabel("a").font().pixelSize() == small
    assert BodyLabel("a").font().pixelSize() == usual_size
    assert Button("a").font().pixelSize() == usual_size
    assert TextField().font().pixelSize() == usual_size
    assert make_font(20).pixelSize() == large
    assert make_font(13, QFont.Weight.DemiBold).weight() == QFont.Weight.DemiBold
    label = QLabel("a")
    set_font(label, 13)
    assert label.font().pixelSize() == SIZES[language][2]
    # Not without the handwriting, and not in the look of Windows.
    use_handwriting(False)
    fonts("godraw", language)
    assert scaled(14) == BodyLabel("a").font().pixelSize() == 14
    assert label.font().pixelSize() == 13
    use_handwriting(True)
    fonts("windows", language)
    assert scaled(14) == BodyLabel("a").font().pixelSize() == make_font().pixelSize() == 14
    assert label.font().pixelSize() == 13


def test_what_exists_is_written_in_the_size_of_another_language(app, fonts):
    root = QWidget()
    label, small = BodyLabel("a", root), CaptionLabel("a", root)
    # The fonts of Chinese and English are the same, but not their sizes.
    for style, language in (
        ("godraw", "zh_CN"),
        ("godraw", "en"),
        ("godraw", "zh_CN"),
        ("godraw", "ja"),
        ("windows", "ja"),
        ("godraw", "en"),
        ("windows", "en"),
    ):
        fonts(style, language)
        factor = SCALE[language] if style == "godraw" else 1
        assert label.font().pixelSize() == round(14 * factor), (style, language)
        assert small.font().pixelSize() == round(12 * factor), (style, language)
    root.deleteLater()


@pytest.mark.parametrize("language", LANGUAGES)
def test_text_sized_by_a_style_sheet_is_written_larger(app, fonts, language):
    def sizes():
        """Of a card of the settings with a hint, of its switch, and of a
        button, once Qt has read their style sheets."""
        holder = QWidget()
        switch = Switch("a")
        card = setting_card("timing.focus", "SAVE", [switch])
        card.setParent(holder)
        button = Button("a", holder)
        holder.show()
        QApplication.processEvents()
        parts = card.titleLabel, card.contentLabel, switch.label, button
        found = [part.font().pixelSize() for part in parts]
        holder.close()
        holder.deleteLater()
        return found

    assert strings.STRINGS.get("timing.focus_hint")
    assert sizes() == [14, 12, 14, 14]
    fonts("godraw", language)
    factor = SCALE[language]
    # The text beside a switch of the own look is smaller.
    assert sizes() == [round(size * factor) for size in (14, 12, 13, 14)]
    use_handwriting(False)
    fonts("godraw", language)
    assert sizes() == [14, 12, 13, 14]


# How large the times, the totals, the durations and the time of the bar
# are written: in the look of Windows, in the own look without its
# handwriting, and in its handwriting, which is that of English for the
# digits of every language.
TIME_SIZES = {
    "time": (25, 38, 43),
    "total": (14, 20, 22),
    "duration": (13, 13, 15),
    "bar_time": (14, 14, 16),
}
DISPLAY = "Segoe UI Variable Display"


def times_of(window):
    """The labels of the window that show a time, by their kinds."""
    panel = window.panel
    # The card of a record writes its duration itself.
    found = {
        label: label.property(views.KIND) or "duration"
        for label in panel.findChildren(views.TimeLabel)
    }
    found[window.bar.time] = "bar_time"
    assert set(found.values()) >= {"time", "total", "bar_time"}
    return found


@pytest.mark.parametrize("language", LANGUAGES)
def test_times_are_written_in_the_handwriting_with_digits_of_one_width(
    app, window, fonts, language
):
    window.panel.set_records([("a", "b", "1h 25m")])
    QApplication.processEvents()
    times = times_of(window)
    assert "duration" in times.values()
    for label, kind in times.items():
        assert label.font().families() == views.MONO_FONTS
        assert label.font().pixelSize() == TIME_SIZES[kind][0]
        assert not label.cells
    fonts("godraw", language)
    window.restyle()
    for label, kind in times_of(window).items():
        # The same in every language: the English handwriting has the digits.
        assert label.font().families() == OWN[language], kind
        assert label.font().pixelSize() == TIME_SIZES[kind][2], kind
        assert label.cells, kind
        assert not label.font().featureTags()
    use_handwriting(False)
    fonts("godraw", language)
    window.restyle()
    for label, kind in times_of(window).items():
        assert label.font().families()[0].startswith(DISPLAY), kind
        assert label.font().families()[1:] == usual(language)
        assert label.font().pixelSize() == TIME_SIZES[kind][1], kind
        assert not label.cells, kind
        assert label.font().featureTags() == [views.SAME_WIDTH]
    use_handwriting(True)
    fonts("windows", language)
    window.restyle()
    for label, kind in times_of(window).items():
        assert label.font().families() == views.MONO_FONTS
        assert label.font().pixelSize() == TIME_SIZES[kind][0]
        assert not label.cells


def ink(label, text):
    """The columns of a label in which a text has something drawn."""
    label.setText(text)
    label.resize(label.sizeHint())
    image = label.grab().toImage()
    ground = image.pixelColor(image.width() - 1, 0)
    return [
        x
        for x in range(image.width())
        if any(image.pixelColor(x, y) != ground for y in range(image.height()))
    ]


def test_every_digit_of_a_time_has_the_room_of_the_widest_one(app, fonts):
    fonts("godraw", "en")
    label = views._mono("0:00:00", 25)
    views.dress(label, "time")
    assert label.cells and label.font().pixelSize() == 43
    metrics = label.fontMetrics()
    advances = {digit: metrics.horizontalAdvance(digit) for digit in "0123456789"}
    # The handwriting has digits of several widths.
    assert len(set(advances.values())) > 1
    exact = QFontMetricsF(label.font(), label)
    widest = math.ceil(max(exact.horizontalAdvance(digit) for digit in advances))
    for digit in advances:
        assert label.width_of(digit) == widest, digit
    assert label.width_of("1") == label.width_of("8")
    # What is not a digit has its own width.
    assert label.width_of(":") < label.width_of("1")
    assert label.width_of("h") != label.width_of("1")
    times = "0:00:00", "1:11:11", "5:55:55", "9:59:59", "8:08:08"
    assert len({label.width_of(time) for time in times}) == 1
    assert views._text_width(label, "1:11:11") == label.width_of("1:11:11")
    label.setText("1:11:11")
    assert label.sizeHint().width() == label.minimumSizeHint().width() == label.width_of("1:11:11")
    label.setText("11:11:11")
    assert label.sizeHint().width() == label.width_of("11:11:11") > label.width_of("1:11:11")
    # Each digit is drawn in the middle of its room, and the colons stay
    # where they are, whichever digits are beside them.
    room = label.width_of("1")
    for digit in "18":
        columns = ink(label, digit)
        assert abs((columns[0] + columns[-1]) / 2 - (room - 1) / 2) <= 1.5, digit
        assert 0 <= columns[0] and columns[-1] < room
    colon = label.width_of(":")
    between = range(room, room + colon)
    narrow, wide = (set(ink(label, time)) & set(between) for time in ("1:1", "8:8"))
    assert narrow == wide and narrow
    # The last digit is as far from the first one as their rooms are.
    columns = ink(label, "8:8")
    first = [column for column in columns if column < room]
    last = [column for column in columns if column >= room + colon]
    apart = max(exact.horizontalAdvance(digit) for digit in advances)
    apart += exact.horizontalAdvance(":")
    assert abs(last[0] - first[0] - apart) < 1 and abs(last[-1] - first[-1] - apart) < 1
    assert last[-1] < label.width_of("8:8")
    # Without the handwriting, the label draws as any other does.
    use_handwriting(False)
    fonts("godraw", "en")
    views.dress(label, "time")
    assert not label.cells
    label.setText("1:11:11")
    plain = views.StrongBodyLabel("1:11:11")
    plain.setFont(label.font())
    assert label.sizeHint() == plain.sizeHint()


@pytest.mark.parametrize("language", LANGUAGES)
def test_time_of_the_bar_has_its_room_while_it_runs(app, window, fonts, language):
    fonts("godraw", language)
    window.restyle()
    bar = window.bar
    widths = set()
    for time in ("0:00:00", "1:11:11", "5:55:55", "0:07:38"):
        bar.set_time(time)
        assert bar.time.minimumWidth() == bar.time.width_of(time)
        widths.add(bar.time.minimumWidth())
    assert len(widths) == 1
    # It grows with the bar, like its other texts.
    assert bar._pixels[0] == 16


def rows_of_ink(label, text, height):
    """The rows in which a label of this height has something of a text."""
    label.setText(text)
    label.resize(label.sizeHint().width(), height)
    image = label.grab().toImage()
    ground = image.pixelColor(image.width() - 1, 0)
    return [
        y
        for y in range(image.height())
        if any(image.pixelColor(x, y) != ground for x in range(image.width()))
    ]


def test_time_in_rooms_is_drawn_in_the_color_of_text(dark, fonts):
    fonts("godraw", "en")
    holder = QWidget()
    label = views._mono("8", 25)
    label.setParent(holder)
    views.dress(label, "time")
    assert label.cells
    holder.show()
    QApplication.processEvents()
    wanted = theme.text_colors()[dark]
    image = label.grab().toImage()
    found = {
        image.pixelColor(x, y).name()
        for x in range(image.width())
        for y in range(image.height())
    }
    # The middle of its lines has the color itself, which differs where it
    # is dark.
    assert wanted.name() in found
    assert theme.text_colors()[not dark].name() not in found
    holder.close()
    holder.deleteLater()


def test_time_in_rooms_is_in_the_middle_of_a_higher_label(app, fonts):
    fonts("godraw", "en")
    label = views._mono("8", 14)
    views.dress(label, "bar_time")
    line = label.sizeHint().height()
    usual = rows_of_ink(label, "8:08", line)
    for height in (line + 10, line + 27):
        rows = rows_of_ink(label, "8:08", height)
        # As far from the top as from the bottom, like in a label that is
        # as high as a line. Qt puts half a pixel at the top.
        assert len(rows) == len(usual)
        assert abs(rows[0] - (height - line) / 2 - usual[0]) <= 0.5
    # Like a plain label does.
    plain = views._mono("8", 14)
    plain.setFont(label.font())
    assert not plain.cells
    assert rows_of_ink(plain, "8:08", line + 10) == rows_of_ink(label, "8:08", line + 10)
