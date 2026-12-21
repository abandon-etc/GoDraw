"""The layout that puts widgets in lines, as many in each as fit."""

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import QApplication, QLayout, QVBoxLayout, QWidget

from godraw.flow import SPACING, FlowLayout


class Sized(QWidget):
    """A widget that needs this much room, and at least that much."""

    def __init__(self, hint, least=None):
        super().__init__()
        self._hint = QSize(*hint)
        self._least = QSize(*(least or hint))

    def sizeHint(self):
        return self._hint

    def minimumSizeHint(self):
        return self._least


@pytest.fixture
def flow(app):
    holder = QWidget()
    layout = FlowLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setHorizontalSpacing(4)
    layout.setVerticalSpacing(4)
    yield layout
    holder.deleteLater()


def fill(flow, *sizes):
    widgets = [Sized(size) for size in sizes]
    for widget in widgets:
        flow.addWidget(widget)
    return widgets


def placed(flow, widgets, width, x=0, y=0):
    flow.setGeometry(QRect(x, y, width, 300))
    return [widget.geometry().getRect() for widget in widgets]


SIX = (60, 32), (40, 28), (80, 28), (30, 32), (50, 28), (70, 28)


def test_flow_is_not_that_of_the_library(flow):
    assert isinstance(flow, QLayout)
    for kind in type(flow).__mro__:
        assert not kind.__module__.startswith("qfluentwidgets"), kind


def test_widgets_go_in_lines_as_many_as_fit(flow):
    widgets = fill(flow, *SIX)
    # As the layout of the library did, which was measured.
    assert placed(flow, widgets, 400) == [
        (0, 0, 60, 32), (64, 0, 40, 28), (108, 0, 80, 28),
        (192, 0, 30, 32), (226, 0, 50, 28), (280, 0, 70, 28),
    ]
    assert placed(flow, widgets, 200) == [
        (0, 0, 60, 32), (64, 0, 40, 28), (108, 0, 80, 28),
        (0, 36, 30, 32), (34, 36, 50, 28), (88, 36, 70, 28),
    ]
    assert placed(flow, widgets, 100) == [
        (0, 0, 60, 32), (0, 36, 40, 28), (0, 68, 80, 28),
        (0, 100, 30, 32), (34, 100, 50, 28), (0, 136, 70, 28),
    ]


def test_lines_are_as_high_as_their_highest_widget(flow):
    widgets = fill(flow, *SIX)
    assert [flow.heightForWidth(width) for width in (60, 100, 150, 200, 400)] == [196, 164, 100, 68, 32]
    placed(flow, widgets, 150)
    assert widgets[2].y() == 32 + 4


def test_widget_that_would_end_at_the_edge_goes_on_the_next_line(flow):
    """As it always did."""
    widgets = fill(flow, (60, 28), (40, 28))
    assert placed(flow, widgets, 104)[1] == (0, 32, 40, 28)
    assert flow.heightForWidth(104) == 60
    assert placed(flow, widgets, 105)[1] == (64, 0, 40, 28)
    assert flow.heightForWidth(105) == 28


def test_widget_wider_than_the_room_has_a_line_of_its_own(flow):
    widgets = fill(flow, (60, 32), (250, 28), (30, 28))
    assert placed(flow, widgets, 100) == [(0, 0, 60, 32), (0, 36, 250, 28), (0, 68, 30, 28)]
    # Even the first.
    flow.removeWidget(widgets[0])
    assert placed(flow, widgets[1:], 100) == [(0, 0, 250, 28), (0, 32, 30, 28)]


def test_spacings_and_margins_count(flow):
    widgets = fill(flow, *SIX)
    flow.setHorizontalSpacing(9)
    flow.setVerticalSpacing(0)
    assert placed(flow, widgets, 150) == [
        (0, 0, 60, 32), (69, 0, 40, 28), (0, 32, 80, 28),
        (89, 32, 30, 32), (0, 64, 50, 28), (59, 64, 70, 28),
    ]
    assert flow.heightForWidth(150) == 92
    flow.setHorizontalSpacing(4)
    flow.setVerticalSpacing(4)
    flow.setContentsMargins(5, 7, 3, 2)
    assert placed(flow, widgets, 200) == [
        (5, 7, 60, 32), (69, 7, 40, 28), (113, 7, 80, 28),
        (5, 43, 30, 32), (39, 43, 50, 28), (93, 43, 70, 28),
    ]
    assert flow.heightForWidth(200) == 77
    # Also where the room is in what it lays out.
    assert placed(flow, widgets, 200, 10, 20)[0] == (15, 27, 60, 32)


def test_hidden_widgets_take_no_room(flow):
    """Unlike in the layout of the library, which left a gap for them."""
    widgets = fill(flow, *SIX)
    for index in (1, 4):
        widgets[index].hide()
    flow.parentWidget().show()
    shown = [widget for widget in widgets if not widget.isHidden()]
    assert placed(flow, shown, 400) == [(0, 0, 60, 32), (64, 0, 80, 28), (148, 0, 30, 32), (182, 0, 70, 28)]
    assert placed(flow, shown, 60)[1] == (0, 36, 80, 28)
    flow.parentWidget().hide()


def test_flow_needs_the_room_of_its_largest_widget(flow):
    flow.addWidget(Sized((302, 20)))
    flow.addWidget(Sized((70, 30), (20, 12)))
    flow.addWidget(Sized((10, 10)))
    assert flow.minimumSize() == flow.sizeHint() == QSize(302, 20)
    flow.setContentsMargins(5, 7, 3, 2)
    assert flow.minimumSize() == QSize(310, 29)
    assert flow.hasHeightForWidth()
    assert flow.expandingDirections() == Qt.Orientation(0)


def test_flow_has_the_spacing_and_margins_it_always_had(app):
    holder = QWidget()
    flow = FlowLayout(holder)
    assert SPACING == 10
    assert (flow.horizontalSpacing(), flow.verticalSpacing()) == (10, 10)
    # Those of the other layouts of Qt.
    other_holder = QWidget()
    other = QVBoxLayout(other_holder)
    assert flow.contentsMargins() == other.contentsMargins()
    holder.deleteLater()
    other_holder.deleteLater()


def test_hidden_widgets_need_no_room(flow):
    wide = Sized((302, 40))
    flow.addWidget(wide)
    flow.addWidget(Sized((70, 30), (20, 12)))
    assert flow.minimumSize() == QSize(302, 40)
    wide.hide()
    assert flow.minimumSize() == flow.sizeHint() == QSize(20, 12)


def test_flow_knows_where_it_is(flow):
    fill(flow, (60, 28))
    rect = QRect(10, 20, 200, 100)
    flow.setGeometry(rect)
    assert flow.geometry() == rect


def test_widgets_are_as_large_as_they_would_be(flow):
    """Not as small as they could be."""
    widgets = [Sized((70, 30), (20, 12)), Sized((40, 28))]
    for widget in widgets:
        flow.addWidget(widget)
    assert placed(flow, widgets, 200) == [(0, 0, 70, 30), (74, 0, 40, 28)]


def test_room_on_the_right_counts(flow):
    widgets = fill(flow, (60, 28), (40, 28))
    flow.setContentsMargins(0, 0, 3, 0)
    assert placed(flow, widgets, 108)[1] == (64, 0, 40, 28)
    assert placed(flow, widgets, 107)[1] == (0, 32, 40, 28)


def test_spacings_are_each_their_own(flow):
    flow.setHorizontalSpacing(4)
    flow.setVerticalSpacing(7)
    assert (flow.horizontalSpacing(), flow.verticalSpacing()) == (4, 7)


def test_widgets_can_be_taken_out(flow):
    widgets = fill(flow, (60, 28), (40, 28), (80, 28))
    assert flow.count() == 3
    assert flow.itemAt(1).widget() is widgets[1]
    assert flow.itemAt(3) is None and flow.itemAt(-1) is None
    flow.removeWidget(widgets[0])
    assert [flow.itemAt(index).widget() for index in range(flow.count())] == widgets[1:]
    item = flow.takeAt(0)
    assert item.widget() is widgets[1]
    assert flow.count() == 1
    assert flow.takeAt(5) is None
    assert flow.takeAt(-1) is None
    assert flow.count() == 1


def test_flow_is_laid_out_again_when_it_changes(flow):
    holder = flow.parentWidget()
    widgets = fill(flow, (60, 28), (40, 28))
    holder.resize(200, 100)
    holder.show()
    QApplication.processEvents()
    assert widgets[1].pos().x() == 64
    flow.setHorizontalSpacing(9)
    QApplication.processEvents()
    assert widgets[1].pos().x() == 69
    holder.resize(100, 100)
    QApplication.processEvents()
    assert widgets[1].pos().y() == 32
    flow.setVerticalSpacing(0)
    QApplication.processEvents()
    assert widgets[1].pos().y() == 28
    holder.hide()
