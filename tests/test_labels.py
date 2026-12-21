"""The labels of GoDraw: text in the kinds of the type ramp of Windows, in
the colors of the look that is used now."""

import pytest
from PySide6.QtCore import SIGNAL, QEvent
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from godraw.labels import BodyLabel, CaptionLabel, StrongBodyLabel, SubtitleLabel
from godraw.theme import (
    ERROR_TEXT,
    HINT_TEXT,
    OWN_ERROR,
    OWN_INK,
    OWN_SECONDARY,
    SECONDARY_TEXT,
    USUAL_TEXT,
    look_events,
    make_font,
    use_dark,
    use_style,
)
from test_own_buttons import looks  # noqa: F401

DEMI = QFont.Weight.DemiBold
KINDS = [
    (BodyLabel, 14, QFont.Weight.Normal),
    (StrongBodyLabel, 14, DEMI),
    (CaptionLabel, 12, QFont.Weight.Normal),
    (SubtitleLabel, 20, DEMI),
]


def shown(label):
    """Return the color that a label writes its text in."""
    label.ensurePolished()
    return label.palette().color(QPalette.ColorRole.WindowText)


@pytest.mark.parametrize("kind, size, weight", KINDS)
@pytest.mark.parametrize("handwriting", [False, True])
def test_every_kind_of_label_writes_in_its_size_and_weight(
    kind, size, weight, handwriting, looks
):
    looks("godraw", "zh_CN", handwriting)
    label = kind("Text")
    expected = make_font(size, weight)
    font = label.font()
    assert font.families() == expected.families()
    assert font.pixelSize() == expected.pixelSize()
    assert font.weight() == weight
    assert label.text() == "Text"


@pytest.mark.parametrize("kind, size, weight", KINDS)
def test_label_follows_the_fonts_of_another_language(kind, size, weight, looks):
    looks("godraw", "zh_CN", True)
    label = kind("Text")
    looks("godraw", "en", True)
    assert label.font().families() == make_font(size, weight).families()
    assert label.font().pixelSize() == make_font(size, weight).pixelSize()


def test_label_can_be_given_only_its_parent(app):
    parent = QWidget()
    label = BodyLabel(parent)
    assert label.parent() is parent
    assert label.text() == ""


@pytest.mark.parametrize("style", ["windows", "godraw"])
def test_label_writes_in_the_usual_color_of_text_unless_it_is_given_one(
    style, looks
):
    looks(style)
    usual = OWN_INK if style == "godraw" else USUAL_TEXT
    label = CaptionLabel("Text")
    other = BodyLabel("Text")
    other.setTextColor(QColor("#123456"), QColor("#654321"))
    for dark in (False, True, False):
        use_dark(dark)
        assert shown(label) == usual[dark]
        assert shown(other) == QColor(("#123456", "#654321")[dark])
    assert (label.lightColor, label.darkColor) == USUAL_TEXT


@pytest.mark.parametrize(
    "given, own",
    [
        (USUAL_TEXT, OWN_INK),
        (HINT_TEXT, OWN_SECONDARY),
        (ERROR_TEXT, OWN_ERROR),
        (SECONDARY_TEXT, SECONDARY_TEXT),
    ],
)
def test_colors_of_the_look_of_windows_become_those_of_the_own_look(
    given, own, dark, looks
):
    looks("windows")
    label = StrongBodyLabel("Text")
    label.setTextColor(*given)
    for style, expected in (("godraw", own), ("windows", given), ("godraw", own)):
        use_style(style)
        assert shown(label) == expected[dark], style
    # What it was given is as it was: only what is drawn changes.
    assert (label.lightColor, label.darkColor) == given


def test_label_has_its_color_also_where_what_is_around_it_gives_another(dark):
    holder = QWidget()
    holder.setStyleSheet("QLabel { color: #ff0000; } QWidget { color: #00ff00; }")
    QVBoxLayout(holder).addWidget(label := BodyLabel("Text"))
    label.setTextColor(*HINT_TEXT)
    holder.ensurePolished()
    assert shown(label) == HINT_TEXT[dark]


def test_label_that_is_gone_is_not_told_of_another_look(app):
    signals = [SIGNAL("dark_changed()"), SIGNAL("style_changed()")]

    def told():
        return [look_events.receivers(signal) for signal in signals]

    before = told()
    label = BodyLabel("Text")
    assert told() == [count + 1 for count in before]
    label.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert told() == before
