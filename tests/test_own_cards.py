"""The cards of the pages in the own look of GoDraw: blocks of one color
without a line around them, like the sections of the floating window."""

import pytest
from PySide6.QtCore import QPoint, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPen, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from godraw.breakdown_view import BreakdownView
from godraw.controls import BlockCard
from godraw.heat_view import HeatView
from godraw.labels import BodyLabel
from godraw.options_page import Card
from godraw.records import Record, Source
from godraw.records_page import RecordRow
from godraw.sections_list import SectionRow
from godraw.texts_page import StateCard
from godraw.theme import CARD_BORDER, background, block, ink, use_style
from test_own_look import near, over, seen

RECORD = Record(1, "a", Source.MANUAL, "Category", "Step", "2026-12-13", 0, 60_000, 60_000)


def plain():
    card = BlockCard()
    card.setMinimumHeight(60)
    return card


def state_card():
    return StateCard("Text", QWidget())


# How each kind of card is made, and how round its corners are in the own
# look: 14 like every block, or 10 where it is one low line of a list.
KINDS = {
    "plain": (plain, 14),
    "of an option": (lambda: Card(BodyLabel("Text")), 14),
    "of a state": (state_card, 14),
    "of a record": (lambda: RecordRow(RECORD), 10),
    "of a section": (lambda: SectionRow("records"), 10),
}


@pytest.fixture
def on_page(app):
    """Show a widget on what has the color of a page of the look that is
    used when it is shown, until the test ends."""
    holders = []

    def show(widget, dark):
        holder = QWidget()
        palette = holder.palette()
        palette.setColor(QPalette.ColorRole.Window, background(dark, 0))
        holder.setPalette(palette)
        holder.setAutoFillBackground(True)
        holder.resize(420, 120)
        widget.setParent(holder)
        high = max(widget.sizeHint().height(), widget.minimumHeight(), 28)
        widget.setGeometry(10, 10, 400, high)
        holder.show()
        for _ in range(3):
            QApplication.processEvents()
        holders.append(holder)
        return holder

    yield show
    for holder in holders:
        holder.close()
        holder.deleteLater()
    use_style("windows")


def alone(card):
    """What a card draws itself, without what is in it."""
    image = QImage(card.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    card.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))
    return image


@pytest.mark.parametrize("kind", KINDS)
def test_cards_are_blocks_without_a_line_in_the_own_look(dark, on_page, kind):
    use_style("godraw")
    make, radius = KINDS[kind]
    card = make()
    holder = on_page(card, dark)
    image = seen(holder, card)
    behind, fill = background(dark, 0), block(dark, 0)
    assert behind != fill
    right, bottom = card.width() - 1, card.height() - 1
    middle = bottom // 2
    # Without a line: also its outermost points have the color.
    for x, y in ((0, middle), (right, middle), (200, 0), (200, bottom)):
        assert image.pixelColor(x, y) == fill, (x, y)
    # Next to each other in every corner, a point that is outside and one
    # that is inside.
    out, within = (3, 4) if radius == 14 else (2, 3)
    for x, y in ((0, 0), (out, out), (right - out, out), (out, bottom - out)):
        assert near(image.pixelColor(x, y), behind, 2), (x, y)
    assert near(image.pixelColor(right - out, bottom - out), behind, 2)
    for x in (within, right - within):
        for y in (within, bottom - within):
            assert near(image.pixelColor(x, y), fill, 2), (x, y)
    # The corners are smooth: some points have a color between.
    mixed = [
        (x, y)
        for x in range(radius)
        for y in range(radius)
        if not near(image.pixelColor(x, y), behind, 3)
        and not near(image.pixelColor(x, y), fill, 3)
    ]
    assert mixed


# CardBackgroundFillColorDefault of WinUI, as (light, dark), written here
# again so that a wrong number in the code is noticed.
CARD_FILL = QColor("#B3FFFFFF"), QColor("#0DFFFFFF")
# How round each kind of card is in the look of Windows, as it always was:
# 5, or ControlCornerRadius of WinUI.
WINDOWS_RADII = {
    "plain": 5,
    "of an option": 4,
    "of a state": 4,
    "of a record": 4,
    "of a section": 5,
}


@pytest.mark.parametrize("kind", KINDS)
def test_cards_are_cards_of_winui_in_the_look_of_windows(dark, on_page, kind):
    use_style("windows")
    card = KINDS[kind][0]()
    holder = on_page(card, dark)
    radius = WINDOWS_RADII[kind]
    assert card.borderRadius == radius
    # What it draws itself is like a shape with these numbers: its line of
    # one point on its outermost points but one, nearly in the color of the
    # page.
    drawn = QImage(card.size(), QImage.Format.Format_ARGB32_Premultiplied)
    drawn.fill(0)
    painter = QPainter(drawn)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(CARD_BORDER[dark], 1))
    painter.setBrush(CARD_FILL[dark])
    painter.drawRoundedRect(QRectF(drawn.rect()).adjusted(1, 1, -1, -1), radius, radius)
    painter.end()
    assert alone(card) == drawn
    image = seen(holder, card)
    assert image.pixelColor(0, 0) == background(dark, 0)
    # And again after the own look.
    use_style("godraw")
    assert alone(card) != drawn
    use_style("windows")
    assert alone(card) == drawn


def test_cards_of_statistics_and_days_are_blocks(app):
    for view in (BreakdownView(), HeatView()):
        assert type(view.card) is BlockCard
        view.deleteLater()


def test_item_in_a_card_has_a_faint_line_above_it(dark, on_page):
    for style, line in (("windows", CARD_BORDER[dark]), ("godraw", ink(dark, 12))):
        use_style(style)
        item = Card(BodyLabel("Text"), True)
        holder = on_page(item, dark)
        image = seen(holder, item)
        behind = background(dark, 0)
        for x in (0, 200, item.width() - 1):
            assert near(image.pixelColor(x, 0), over(line, behind), 1), (style, x)
            # Nothing else is drawn: it is in a card.
            assert image.pixelColor(x, 1) == behind
        assert image.pixelColor(0, item.height() - 1) == behind
