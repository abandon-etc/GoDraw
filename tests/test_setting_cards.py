"""The cards of the settings: an icon, a title with a hint below it, and what
changes the setting on the right. In the look of Windows, a card of WinUI;
in the own look of GoDraw, a block."""

import pytest
from PySide6.QtCore import QEvent, QObject, QRect, QRectF
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QWidget

from godraw.controls import SettingBlock, Switch, setting_card
from godraw.icons import IconView, LookIcon
from godraw.strings import LANGUAGES, STRINGS
from godraw.theme import OWN_INK, OWN_SECONDARY, background, block, use_dark, use_style
from test_own_buttons import looks  # noqa: F401
from test_own_cards import alone, on_page  # noqa: F401
from test_own_look import near, over, seen

# The theme resources of WinUI, as (light, dark), written here again so
# that a wrong number in the code is noticed: CardBackgroundFillColorDefault,
# CardStrokeColorDefault, and TextFillColorSecondary for the hint.
FILL = QColor("#B3FFFFFF"), QColor("#0DFFFFFF")
LINE = QColor("#0F000000"), QColor("#19000000")
HINT = QColor("#9E000000"), QColor("#C5FFFFFF")
TITLE = QColor("black"), QColor("white")
# A name with a hint, and one without.
WITH_HINT, WITHOUT_HINT = "timing.focus", "general.autostart"


def settle():
    for _ in range(3):
        QApplication.processEvents()


def half(color):
    color = QColor(color)
    color.setAlphaF(color.alphaF() / 2)
    return color


def test_card_is_not_one_of_the_library(app):
    card = setting_card(WITH_HINT, "RINGER", [Switch("a")])
    assert type(card) is SettingBlock
    for widget in (card, *card.findChildren(QWidget)):
        for kind in type(widget).__mro__:
            assert not kind.__module__.startswith("qfluentwidgets"), kind
    card.deleteLater()


@pytest.mark.parametrize("style", ["windows", "godraw"])
@pytest.mark.parametrize("name", [WITH_HINT, WITHOUT_HINT])
def test_parts_are_where_they_always_were(on_page, style, name):
    use_style(style)
    switch = Switch("a")
    card = setting_card(name, "RINGER", [switch])
    on_page(card, False)
    assert card.height() == card.minimumHeight() == card.maximumHeight() == 70
    icon, title, hint = card.iconLabel, card.titleLabel, card.contentLabel
    assert title.text() == STRINGS[name]
    assert hint.text() == STRINGS.get(f"{name}_hint", "")
    assert hint.isVisible() == bool(hint.text())
    # The icon is 16 wide and high, 16 from the left; the texts 16 after it.
    assert (icon.x(), icon.width(), icon.height()) == (16, 16, 16)
    assert title.x() == 48
    texts = [title, hint] if hint.isVisible() else [title]
    # Each text is as large as it needs, and the hint is right below the
    # title.
    for label in texts:
        assert label.size() == label.sizeHint()
    if hint.isVisible():
        assert hint.x() == 48
        assert hint.y() == title.geometry().bottom() + 1
    # They and the switch are in the middle of a row that is as high as
    # the highest of them, which is in the middle of the card. Qt puts what
    # can not be exactly in the middle one point higher.
    column = sum(label.height() for label in texts)
    row = max(icon.height(), column, switch.height())
    top = (70 - row) // 2
    assert icon.y() == top + (row - icon.height()) // 2
    assert title.y() == top + (row - column) // 2
    assert switch.y() == top + (row - switch.height()) // 2
    # The switch is 16 from the right.
    assert switch.geometry().right() == card.width() - 1 - 16
    # It is as wide as what it has, and never narrower.
    room = 16 + 16 + 16 + max(title.sizeHint().width(), hint.sizeHint().width() * hint.isVisible())
    assert card.minimumSizeHint().width() == room + 16 + switch.sizeHint().width() + 16


def test_title_and_hint_have_the_sizes_of_body_and_caption(app):
    card = setting_card(WITH_HINT, "RINGER", [])
    assert card.titleLabel.font().pixelSize() == 14
    assert card.contentLabel.font().pixelSize() == 12
    card.deleteLater()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("style, handwriting", [("windows", False), ("godraw", False), ("godraw", True)])
def test_title_and_hint_are_not_bold_in_any_font(looks, style, handwriting, language):
    looks(style, language, handwriting)
    card = setting_card(WITH_HINT, "RINGER", [])
    for label in (card.titleLabel, card.contentLabel):
        assert label.font().weight() == QFont.Weight.Normal, label.text()
    card.deleteLater()


def test_card_of_windows_is_a_card_of_winui(dark, on_page):
    use_style("windows")
    card = setting_card(WITH_HINT, "RINGER", [])
    holder = on_page(card, dark)
    image = seen(holder, card)
    page = background(dark, 0)
    inside = over(FILL[dark], page)
    right, bottom = card.width() - 1, card.height() - 1
    assert image.pixelColor(200, 5) == inside
    # What fills it lets the page show through, as much as in WinUI.
    assert near(alone(card).pixelColor(200, 5), FILL[dark])
    # Its line is one point wide, half on its outermost points and half on
    # those within them, over what fills it.
    for x, y in ((200, 0), (200, bottom), (0, 35), (right, 35)):
        assert near(image.pixelColor(x, y), over(half(LINE[dark]), page)), (x, y)
    for x, y in ((200, 1), (200, bottom - 1), (1, 35), (right - 1, 35)):
        assert near(image.pixelColor(x, y), over(half(LINE[dark]), inside)), (x, y)
    # Its corners are round by 6.
    for x, y in ((0, 0), (1, 1), (right - 1, 1), (1, bottom - 1), (right - 1, bottom - 1)):
        assert image.pixelColor(x, y) == page, (x, y)
    for x, y in ((4, 4), (right - 4, 4), (4, bottom - 4), (right - 4, bottom - 4)):
        assert near(image.pixelColor(x, y), inside, 2), (x, y)
    # Each corner is like that of a shape with these numbers.
    drawn = QImage(card.size(), QImage.Format.Format_RGB32)
    drawn.fill(page)
    painter = QPainter(drawn)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(LINE[dark], 1))
    painter.setBrush(FILL[dark])
    painter.drawRoundedRect(QRectF(1, 1, card.width() - 2, card.height() - 2), 6, 6)
    painter.end()
    for left in (0, right - 9):
        for high in (0, bottom - 9):
            for x in range(left, left + 10):
                for y in range(high, high + 10):
                    assert near(image.pixelColor(x, y), drawn.pixelColor(x, y)), (x, y)


def test_card_of_the_own_look_is_a_block(dark, on_page):
    use_style("godraw")
    card = setting_card(WITH_HINT, "RINGER", [])
    holder = on_page(card, dark)
    image = seen(holder, card)
    for x, y in ((200, 0), (0, 35), (200, 5)):
        assert image.pixelColor(x, y) == block(dark, 0), (x, y)


@pytest.mark.parametrize("style", ["windows", "godraw"])
def test_texts_have_the_colors_of_the_look(dark, on_page, style):
    use_style(style)
    card = setting_card(WITH_HINT, "RINGER", [])
    on_page(card, dark)
    found = []
    for label in (card.titleLabel, card.contentLabel):
        label.ensurePolished()
        found.append(label.palette().color(QPalette.ColorRole.WindowText).rgba())
    title, hint = (TITLE, HINT) if style == "windows" else (OWN_INK, OWN_SECONDARY)
    assert found == [title[dark].rgba(), hint[dark].rgba()]


def test_hint_can_be_changed_and_shown(app):
    card = setting_card(WITHOUT_HINT, "RINGER", [])
    card.contentLabel.setText("Now")
    card.contentLabel.show()
    assert card.contentLabel.text() == "Now"
    card.deleteLater()


@pytest.mark.parametrize("style", ["windows", "godraw"])
def test_card_keeps_its_icon(app, style):
    use_style(style)
    card = setting_card(WITH_HINT, "PIN", [])
    assert isinstance(card.iconLabel, IconView)
    assert isinstance(card.iconLabel.icon, LookIcon) and card.iconLabel.icon.name == "PIN"
    card.deleteLater()
    use_style("windows")


class Paints(QObject):
    """Notes what of a widget is drawn."""

    def __init__(self, widget):
        super().__init__()
        self.drawn = QRect()
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.drawn = self.drawn.united(event.rect())
        return False


def test_card_is_drawn_again_when_the_look_changes(on_page):
    use_style("windows")
    card = setting_card(WITH_HINT, "RINGER", [])
    on_page(card, False)
    paints = Paints(card)
    # All of it, and not only where its texts are, which are drawn again
    # in other colors.
    for change in (lambda: use_dark(True), lambda: use_style("godraw")):
        paints.drawn = QRect()
        change()
        settle()
        assert paints.drawn.contains(card.rect())
    use_dark(False)

