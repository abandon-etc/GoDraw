"""The texts of the pages in the own look of GoDraw: every label that was
given the usual color for text, the one for a hint or the one for what is
wrong, has the color of the look for that."""

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

import godraw.heat_view
from godraw.breakdown_view import Line
from godraw.heat_view import Squares
from godraw.labels import BodyLabel, CaptionLabel, StrongBodyLabel
from godraw.main_window import MainWindow
from godraw.settings import Settings
from godraw.theme import (
    ERROR_TEXT,
    HINT_TEXT,
    OWN_BACKGROUND,
    OWN_BLOCK,
    OWN_ERROR,
    OWN_INK,
    OWN_SECONDARY,
    SECONDARY_TEXT,
    background,
    hint_color,
    use_dark,
    use_style,
)
from helpers import contrast
from test_labels import shown
from test_own_buttons import looks  # noqa: F401
from test_own_cards import on_page  # noqa: F401
from test_own_look import furthest, near, over, seen

USUAL = QColor("black"), QColor("white")
KINDS = [BodyLabel, StrongBodyLabel, CaptionLabel]


def written(holder, label, dark):
    """The color of the text of a label, where it is the most itself."""
    for _ in range(3):
        QApplication.processEvents()
    return furthest(seen(holder, label), background(dark, 0))


def hint(label):
    label.setTextColor(*HINT_TEXT)


def usual(label):
    pass


def wrong(label):
    label.setTextColor(*ERROR_TEXT)


def chosen(label):
    label.setTextColor(QColor("#c04060"), QColor("#40c060"))


# What a label is given, and the colors of its text in the look of Windows
# and in the own look.
GIVEN = {
    "nothing": (usual, USUAL, OWN_INK),
    "the color of a hint": (hint, HINT_TEXT, OWN_SECONDARY),
    "the color of what is wrong": (wrong, ERROR_TEXT, OWN_ERROR),
    "another color": (chosen, ("#c04060", "#40c060"), ("#c04060", "#40c060")),
}


@pytest.mark.parametrize("given", GIVEN)
@pytest.mark.parametrize("kind", KINDS)
def test_labels_have_the_colors_of_the_look(dark, looks, on_page, kind, given):
    give, windows, own = GIVEN[given]
    for style, colors in (("windows", windows), ("godraw", own)):
        looks(style)
        label = kind("Text")
        give(label)
        holder = on_page(label, dark)
        expected = over(QColor(colors[dark]), background(dark, 0))
        assert near(written(holder, label, dark), expected, 40), style
        # Where it is dark, the usual color and that of the look are alike.
        assert shown(label) == QColor(colors[dark]), style


def test_labels_follow_the_look_and_the_theme_when_they_change(looks, on_page):
    looks("windows")
    label, faint = BodyLabel("Text"), CaptionLabel("Text")
    hint(faint)
    holders = [on_page(label, False), on_page(faint, False)]
    try:
        for style, colors in (
            ("godraw", (OWN_INK, OWN_SECONDARY)),
            ("windows", (USUAL, HINT_TEXT)),
            ("godraw", (OWN_INK, OWN_SECONDARY)),
        ):
            use_style(style)
            for dark in (True, False):
                use_dark(dark)
                for widget, holder, color in zip((label, faint), holders, colors):
                    # The holder keeps the color of the page that it had.
                    behind = holder.palette().window().color()
                    found = furthest(seen(holder, widget), behind)
                    expected = over(QColor(color[dark]), behind)
                    if abs(expected.lightness() - behind.lightness()) > 60:
                        assert near(found, expected, 40), (style, dark)
        # What it was given is as it was: only what is drawn changes.
        assert (label.lightColor, label.darkColor) == USUAL
        assert (faint.lightColor, faint.darkColor) == HINT_TEXT
    finally:
        use_dark(False)


def test_what_is_wrong_is_in_the_red_of_the_own_look_and_can_be_read(dark, looks, on_page):
    looks("windows")
    label = CaptionLabel("Text")
    wrong(label)
    on_page(label, dark)
    assert ERROR_TEXT[dark] != OWN_ERROR[dark]
    # Also one that is there already, and back.
    for style, red in (("godraw", OWN_ERROR), ("windows", ERROR_TEXT), ("godraw", OWN_ERROR)):
        use_style(style)
        assert shown(label) == red[dark], style
    # What it was given is as it was: only what is drawn changes.
    assert (label.lightColor, label.darkColor) == ERROR_TEXT
    # On a block and on a page, like the text of a hint.
    for behind in (OWN_BLOCK, OWN_BACKGROUND):
        assert contrast(QColor(OWN_ERROR[dark]), QColor(behind[dark])) >= 4.5


def test_color_of_a_hint_that_is_drawn_is_that_of_the_look(dark, looks):
    looks("windows")
    assert hint_color(dark) == HINT_TEXT[dark]
    looks("godraw")
    assert hint_color(dark) == OWN_SECONDARY[dark]
    assert hint_color(dark) is not OWN_SECONDARY[dark]


def test_names_of_days_are_drawn_in_the_color_of_a_hint(dark, on_page, monkeypatch):
    # The two colors of a hint are alike, and the names are thin: a color
    # that cannot be mistaken shows that it is asked for.
    asked = []

    def color(dark):
        asked.append(dark)
        return QColor("#ff0000")

    monkeypatch.setattr(godraw.heat_view, "hint_color", color)
    squares = Squares()
    holder = on_page(squares, dark)
    squares.resize(400, 100)
    for _ in range(3):
        QApplication.processEvents()
    assert asked and set(asked) == {dark}
    # Before the squares, as far as the holder shows them.
    names = seen(holder, squares).copy(0, 0, squares.left - 2, 100)
    drawn = furthest(names, background(dark, 0))
    assert drawn.red() > drawn.green() + 80 and drawn.red() > drawn.blue() + 80


def test_steps_of_the_statistics_have_the_secondary_color_of_the_look(
    dark, looks, on_page
):
    for style, colors in (("windows", SECONDARY_TEXT), ("godraw", OWN_SECONDARY)):
        looks(style)
        line = Line("Text", 60_000, 120_000, (80, 60), QColor("#557a60"), step=True)
        holder = on_page(line, dark)
        expected = over(QColor(colors[dark]), background(dark, 0))
        for label in (line.name, line.time):
            assert near(written(holder, label, dark), expected, 40), style
            # Where it is light, the two colors are alike.
            assert (label.lightColor, label.darkColor) == colors, style


def test_every_label_of_the_pages_has_a_color_of_the_own_look(dark, app, tmp_path):
    use_style("godraw")
    window = MainWindow(Settings(tmp_path / "settings.ini"), lambda limit: [])
    try:
        window.show()
        for _ in range(3):
            QApplication.processEvents()
        labels = window.findChildren(BodyLabel)
        assert len(labels) > 30
        for label in labels:
            assert shown(label) not in (USUAL[dark], HINT_TEXT[dark]), label.text()
        inked = [label for label in labels if shown(label) == OWN_INK[dark]]
        assert len(inked) > 10
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        use_style("windows")
