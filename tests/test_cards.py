"""The cards of the app: what they share, and how a card of a record of the
floating window answers the mouse."""

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from godraw.controls import BlockCard
from godraw.theme import use_style
from godraw.views import RecordCard
from test_own_cards import on_page  # noqa: F401


def settle():
    for _ in range(3):
        QApplication.processEvents()


def test_cards_are_not_those_of_the_library(app):
    for card in (BlockCard(), RecordCard("a", "b", "c")):
        for kind in type(card).__mro__:
            assert not kind.__module__.startswith("qfluentwidgets"), kind
        card.deleteLater()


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


def test_card_is_drawn_again_when_its_corners_change(on_page):
    use_style("windows")
    card = BlockCard()
    on_page(card, False)
    assert card.borderRadius == 5
    paints = Paints(card)
    card.setBorderRadius(4)
    settle()
    assert paints.drawn.contains(card.rect())
    assert card.borderRadius == 4


def press(card, kind, button):
    buttons = button if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
    point = QPointF(10, 10)
    event = QMouseEvent(
        kind,
        point,
        QPointF(card.mapToGlobal(point.toPoint())),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(card, event)
    return event.isAccepted()


@pytest.mark.parametrize(
    "button",
    [Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton],
)
def test_card_of_a_record_is_pressed_by_any_button_and_leaves_it_to_the_window(on_page, button):
    card = RecordCard("a", "b", "c")
    on_page(card, False)
    paints = Paints(card)
    assert not card.isHover and not card.isPressed
    # Then the pointer is over it, also if it did not come.
    assert not press(card, QEvent.Type.MouseButtonPress, button)
    assert card.isPressed and card.isHover
    settle()
    assert paints.drawn.contains(card.rect())
    paints.drawn = QRect()
    assert not press(card, QEvent.Type.MouseButtonRelease, button)
    assert not card.isPressed and card.isHover
    settle()
    assert paints.drawn.contains(card.rect())


def test_card_of_a_record_knows_whether_the_pointer_is_over_it(on_page):
    card = RecordCard("a", "b", "c")
    on_page(card, False)
    paints = Paints(card)
    inside = QPointF(5, 5)
    QApplication.sendEvent(card, QEnterEvent(inside, inside, QPointF(card.mapToGlobal(QPoint(5, 5)))))
    assert card.isHover
    settle()
    assert paints.drawn.contains(card.rect())
    press(card, QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton)
    paints.drawn = QRect()
    QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))
    # Still pressed, until the button is let go.
    assert not card.isHover and card.isPressed
    settle()
    assert paints.drawn.contains(card.rect())
