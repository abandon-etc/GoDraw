import itertools

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QVBoxLayout,
    QWidget,
)

from godraw.controls import Switch
from godraw.focus import framed
from godraw.section_grips import DRAGGED_OPACITY, MARK_MARGIN, MARK_WIDTH
from godraw.sections import HIDEABLE, SECTIONS, Sections
from godraw.sections_list import ROW_HEIGHT, SPACING, SectionsList
from godraw.strings import STRINGS
from helpers import send_mouse

REVERSED = tuple(reversed(SECTIONS))
ORDERS = list(itertools.permutations(SECTIONS))
CHOICES = [
    frozenset(choice)
    for count in range(len(HIDEABLE) + 1)
    for choice in itertools.combinations(sorted(HIDEABLE), count)
]
ALT_SHIFT = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier
LEFT = Qt.MouseButton.LeftButton
MOVE, PRESS, RELEASE = (
    QEvent.Type.MouseMove,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseButtonRelease,
)


class Parent(QWidget):
    """Like the floating window, which a press moves or collapses."""

    def __init__(self):
        super().__init__()
        self.presses, self.releases = [], []

    def mousePressEvent(self, event):
        self.presses.append(event.position().toPoint())

    def mouseReleaseEvent(self, event):
        self.releases.append(event.position().toPoint())


@pytest.fixture
def parent(app):
    widget = Parent()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(10, 10, 10, 10)
    widget.view = SectionsList()
    layout.addWidget(widget.view)
    widget.resize(260, 220)
    widget.move(300, 300)
    widget.show()
    QApplication.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def view(parent):
    return parent.view


@pytest.fixture
def changes(view):
    found = []
    view.changed.connect(found.append)
    return found


def shown(view):
    """Return the names of the rows from the top."""
    QApplication.processEvents()
    rows = sorted(view.rows.values(), key=lambda row: row.y())
    # One below the other, without gaps.
    assert [row.y() for row in rows] == [
        index * (ROW_HEIGHT + SPACING) for index in range(len(rows))
    ]
    assert all(row.isVisible() and row.width() == view.width() for row in rows)
    return tuple(row.name for row in rows)


def middle(row):
    return row.mapToGlobal(row.rect().center())


def drag(row, *targets):
    """Press the row, move the mouse to each of these places, and release it."""
    send_mouse(row, PRESS, middle(row))
    for target in targets:
        send_mouse(row, MOVE, target)
        QApplication.processEvents()
    send_mouse(row, RELEASE, targets[-1])


def test_all_sections_are_listed_with_their_names_at_first(view):
    assert shown(view) == SECTIONS
    assert view.sections() == Sections()
    titles = {name: row.title.text() for name, row in view.rows.items()}
    # Those that have a title in the panel are called the same here.
    assert titles == {
        "auto": STRINGS["timing.automatic"],
        "manual": STRINGS["timing.manual"],
        "picker": STRINGS["sections.picker"],
        "totals": STRINGS["sections.totals"],
        "records": STRINGS["records.title"],
    }
    assert len(set(titles.values())) == 5 and all(titles.values())
    assert titles["picker"] == "分类和进度"
    assert titles["totals"] == "今日和本周统计"
    # Only what can be hidden has a switch, which is on.
    switches = {name for name, row in view.rows.items() if row.switch}
    assert switches == HIDEABLE
    for row in view.rows.values():
        assert row.findChildren(Switch) == ([row.switch] if row.switch else [])
        assert row.switch is None or row.switch.isChecked()


def test_list_is_as_high_as_its_rows_and_the_line_below_them(view):
    size = view.minimumSizeHint()
    rows = 5 * ROW_HEIGHT + 4 * SPACING
    assert size.height() == rows + MARK_MARGIN + MARK_WIDTH == 161


@pytest.mark.parametrize("order", ORDERS, ids="-".join)
def test_given_sections_are_shown_without_reporting_a_change(view, changes, order):
    for hidden in CHOICES:
        sections = Sections(order, hidden)
        view.set_sections(sections)
        assert view.sections() == sections
        assert shown(view) == order
        for name, row in view.rows.items():
            if row.switch:
                assert row.switch.isChecked() == (name not in hidden)
    assert changes == []


def hold(row, *targets):
    """Press the row, and move the mouse to each of these places."""
    send_mouse(row, PRESS, middle(row))
    for target in targets:
        send_mouse(row, MOVE, target)
        QApplication.processEvents()


def let_go(row, at=None):
    send_mouse(row, RELEASE, at or middle(row))
    QApplication.processEvents()


def faded(view):
    """Return the names of the rows that look fainter."""
    found = []
    for name, row in view.rows.items():
        effect = row.graphicsEffect()
        if effect is not None:
            assert isinstance(effect, QGraphicsOpacityEffect)
            assert effect.opacity() == DRAGGED_OPACITY
            found.append(name)
    return found


def line_below(row):
    """Where the line is that marks the end of the list."""
    place = row.geometry()
    return QRect(place.left(), place.bottom() + 1 + MARK_MARGIN, place.width(), MARK_WIDTH)


def test_row_only_moves_when_it_is_dropped(view, changes):
    rows = view.rows
    assert not view.drop_mark.isVisible() and faded(view) == []
    below = middle(rows["manual"]) + QPoint(0, 1)
    hold(rows["auto"], below)
    # It stays where it is, and looks fainter. The row that will be below it
    # is marked.
    assert shown(view) == SECTIONS
    assert changes == []
    assert faded(view) == ["auto"]
    assert view.drop_mark.isVisible()
    assert view.drop_mark.geometry() == rows["picker"].geometry()
    let_go(rows["auto"], below)
    assert shown(view) == ("manual", "auto", "picker", "totals", "records")
    assert changes == [Sections(("manual", "auto", "picker", "totals", "records"))]
    assert faded(view) == [] and not view.drop_mark.isVisible()
    # Not before the middle of the next row.
    drag(rows["auto"], middle(rows["picker"]) - QPoint(0, 1))
    assert shown(view) == ("manual", "auto", "picker", "totals", "records")
    assert len(changes) == 1
    # Up again, and by several places at once.
    drag(rows["records"], middle(rows["manual"]) - QPoint(0, 1))
    assert shown(view) == ("records", "manual", "auto", "picker", "totals")
    assert changes[1:] == [Sections(("records", "manual", "auto", "picker", "totals"))]
    assert view.sections() == changes[-1]
    assert faded(view) == [] and not view.drop_mark.isVisible()


def test_mark_follows_the_mouse_and_only_the_drop_is_reported(view, changes):
    rows = view.rows
    row = rows["auto"]
    send_mouse(row, PRESS, middle(row))
    marks = []
    for name in SECTIONS[1:]:
        send_mouse(row, MOVE, middle(rows[name]) + QPoint(0, 1))
        QApplication.processEvents()
        assert view.drop_mark.isVisible()
        marks.append(view.drop_mark.geometry())
    # Below the last row, there is none to mark, so a line is there.
    line = line_below(rows["records"])
    assert marks == [rows[name].geometry() for name in SECTIONS[2:]] + [line]
    assert view.rect().contains(line)
    assert line.top() > rows["records"].geometry().bottom()
    assert shown(view) == SECTIONS and changes == []
    assert faded(view) == ["auto"]
    # Above the first row again, in the same drag.
    first = middle(rows["manual"]) - QPoint(0, 1)
    send_mouse(row, MOVE, first)
    assert view.drop_mark.geometry() == rows["manual"].geometry()
    send_mouse(row, MOVE, first + QPoint(30, 0))
    let_go(row, first + QPoint(30, 0))
    # It is where it was, so nothing is reported.
    assert shown(view) == SECTIONS and changes == []
    # And to the end.
    hold(row, middle(rows["records"]) + QPoint(0, 1))
    assert changes == []
    let_go(row, middle(rows["records"]) + QPoint(0, 1))
    assert shown(view) == ("manual", "picker", "totals", "records", "auto")
    assert [change.order.index("auto") for change in changes] == [4]


def test_line_is_below_the_dragged_row_when_that_is_the_last(view, changes):
    rows = view.rows
    row = rows["records"]
    hold(row, middle(row) + QPoint(0, 60))
    assert view.drop_mark.isVisible()
    assert view.drop_mark.geometry() == line_below(row)
    let_go(row, middle(row) + QPoint(0, 60))
    assert shown(view) == SECTIONS and changes == []


def test_mouse_that_only_trembles_does_not_drag(view, changes):
    least = QApplication.startDragDistance()
    assert least >= 4
    row = view.rows["picker"]
    place = middle(row)
    send_mouse(row, PRESS, place)
    # It is held, which can already be seen.
    assert faded(view) == ["picker"]
    for offset in (QPoint(0, least - 1), QPoint(3, 1 - least), QPoint(200, 0), QPoint()):
        send_mouse(row, MOVE, place + offset)
        assert not view.drop_mark.isVisible()
    let_go(row)
    assert faded(view) == [] and changes == []
    # From that distance on, it is a drag, also when the mouse comes back.
    send_mouse(row, PRESS, place)
    send_mouse(row, MOVE, place + QPoint(0, least))
    assert view.drop_mark.isVisible()
    send_mouse(row, MOVE, middle(view.rows["records"]) + QPoint(0, 1))
    assert view.drop_mark.geometry() == line_below(view.rows["records"])
    # The mark comes back with it.
    send_mouse(row, MOVE, place)
    assert view.drop_mark.isVisible()
    assert view.drop_mark.geometry() == view.rows["totals"].geometry()
    let_go(row)
    assert not view.drop_mark.isVisible()
    assert shown(view) == SECTIONS and changes == []
    # Upwards too.
    send_mouse(row, PRESS, place)
    send_mouse(row, MOVE, place - QPoint(0, least))
    assert view.drop_mark.isVisible()
    let_go(row)
    assert changes == []


def test_moves_without_a_press_mark_nothing(view, changes):
    row = view.rows["auto"]
    target = middle(view.rows["records"])
    send_mouse(row, MOVE, target)
    assert not view.drop_mark.isVisible() and faded(view) == []
    send_mouse(row, RELEASE, target)
    assert shown(view) == SECTIONS and changes == []
    # Nor after the row was dropped.
    drag(row, middle(view.rows["manual"]) + QPoint(0, 1))
    assert len(changes) == 1
    send_mouse(row, MOVE, target)
    send_mouse(row, RELEASE, target)
    assert not view.drop_mark.isVisible() and len(changes) == 1


def test_press_after_a_lost_release_drags_only_the_new_row(view, changes):
    rows = view.rows
    hold(rows["auto"], middle(rows["totals"]))
    assert view.drop_mark.isVisible() and faded(view) == ["auto"]
    # The release went to another window, for example.
    send_mouse(rows["records"], PRESS, middle(rows["records"]))
    assert faded(view) == ["records"]
    assert not view.drop_mark.isVisible()
    let_go(rows["records"])
    assert faded(view) == []
    assert shown(view) == SECTIONS and changes == []


LOST = ["switch", "title", "grip", "other row", "beside the list"]


@pytest.mark.parametrize("pressed", LOST)
def test_next_press_works_and_ends_a_drag_whose_release_never_came(
    parent, view, changes, pressed
):
    rows = view.rows
    # Windows took the mouse away, for example. The mark is on this row.
    hold(rows["auto"], middle(rows["manual"]) + QPoint(0, 1))
    marked = rows["picker"]
    assert view.drop_mark.geometry() == marked.geometry()
    assert faded(view) == ["auto"]
    widget, point = {
        "switch": (marked.switch.indicator, None),
        "title": (marked.title, None),
        "grip": (marked.grip, None),
        "other row": (rows["records"].title, None),
        "beside the list": (parent, QPoint(3, 3)),
    }[pressed]
    # Like a real click, which Qt gives to what is there.
    press_at(parent, widget, point)
    assert faded(view) == [] and not view.drop_mark.isVisible()
    assert shown(view) == SECTIONS
    if pressed == "switch":
        assert changes == [Sections(hidden=frozenset({"picker"}))]
    else:
        assert changes == []
    if pressed in ("title", "grip"):
        assert QApplication.focusWidget() is marked.grip
    assert len(parent.presses) == (pressed == "beside the list")
    # The row that was dragged is not dropped later either.
    send_mouse(rows["auto"], MOVE, middle(rows["records"]))
    let_go(rows["auto"], middle(rows["records"]))
    assert shown(view) == SECTIONS and len(changes) == (pressed == "switch")


def test_window_that_is_no_longer_active_ends_a_drag(parent, view, changes):
    rows = view.rows
    other = QWidget()
    hold(rows["auto"], middle(rows["totals"]))
    # Another window does not matter.
    QApplication.sendEvent(other, QEvent(QEvent.Type.WindowDeactivate))
    QApplication.sendEvent(parent, QEvent(QEvent.Type.WindowActivate))
    assert view.drop_mark.isVisible() and faded(view) == ["auto"]
    # Windows then takes the mouse away, so the release never comes.
    QApplication.sendEvent(parent, QEvent(QEvent.Type.WindowDeactivate))
    assert not view.drop_mark.isVisible() and faded(view) == []
    send_mouse(rows["auto"], MOVE, middle(rows["records"]))
    assert not view.drop_mark.isVisible()
    let_go(rows["auto"], middle(rows["records"]))
    assert shown(view) == SECTIONS and changes == []
    other.deleteLater()
    # Later, rows are dragged as before.
    drag(rows["auto"], middle(rows["manual"]) + QPoint(0, 1))
    assert shown(view)[:2] == ("manual", "auto") and len(changes) == 1


def test_given_sections_end_a_drag(view, changes):
    rows = view.rows
    hold(rows["auto"], middle(rows["totals"]))
    assert view.drop_mark.isVisible() and faded(view) == ["auto"]
    # For example, a section was dragged in the floating window.
    view.set_sections(Sections(REVERSED))
    assert not view.drop_mark.isVisible() and faded(view) == []
    send_mouse(rows["auto"], MOVE, middle(rows["totals"]) + QPoint(0, 30))
    assert not view.drop_mark.isVisible()
    let_go(rows["auto"], middle(rows["totals"]))
    assert shown(view) == REVERSED and changes == []


def test_hiding_the_list_ends_a_drag(parent, view, changes):
    rows = view.rows
    hold(rows["auto"], middle(rows["totals"]))
    assert view.drop_mark.isVisible()
    view.hide()
    assert not view.drop_mark.isVisible() and faded(view) == []
    view.show()
    QApplication.processEvents()
    assert not view.drop_mark.isVisible()
    let_go(rows["auto"], middle(rows["totals"]))
    assert shown(view) == SECTIONS and changes == []


def test_mark_is_an_outline_in_the_accent_on_the_row(parent, view):
    accent = QColor("#c04060")
    view.set_accent(accent)
    assert view.drop_mark.color == accent
    rows = view.rows
    hold(rows["auto"], middle(rows["manual"]) + QPoint(0, 1))
    marked = rows["picker"]
    # Above the rows, so nothing of them covers it. But the mouse goes
    # through it, to the row.
    assert view.drop_mark.geometry() == marked.geometry()
    assert view.children().index(view.drop_mark) > view.children().index(marked)
    assert QApplication.widgetAt(middle(marked.title)) is marked.title
    image = parent.grab(QRect(marked.mapTo(parent, QPoint()), marked.size())).toImage()
    middle_x, middle_y = image.width() // 2, image.height() // 2
    edges = [
        QPoint(middle_x, 0),
        QPoint(middle_x, image.height() - 1),
        QPoint(0, middle_y),
        QPoint(image.width() - 1, middle_y),
    ]
    for point in edges:
        assert image.pixelColor(point).name() == accent.name(), point
    # Only around it: the row can still be read.
    for point in (QPoint(middle_x, MARK_WIDTH + 1), QPoint(MARK_WIDTH + 1, middle_y)):
        assert image.pixelColor(point).name() != accent.name()
    # The line at the end is all in that color.
    send_mouse(rows["auto"], MOVE, middle(rows["records"]) + QPoint(0, 40))
    line = line_below(rows["records"])
    image = parent.grab(QRect(view.mapTo(parent, line.topLeft()), line.size())).toImage()
    colors = {
        image.pixelColor(x, y).name()
        for x in range(image.width())
        for y in range(image.height())
    }
    assert colors == {accent.name()}
    let_go(rows["auto"])


def test_row_that_is_dragged_too_far_is_the_first_or_the_last(view, changes):
    rows = view.rows
    drag(rows["picker"], middle(rows["records"]) + QPoint(0, 500))
    assert shown(view) == ("auto", "manual", "totals", "records", "picker")
    drag(rows["picker"], middle(rows["auto"]) - QPoint(300, 500))
    assert shown(view) == ("picker", "auto", "manual", "totals", "records")
    assert len(changes) == 2
    # Farther changes nothing.
    drag(rows["picker"], middle(rows["auto"]) - QPoint(0, 900))
    assert len(changes) == 2


def test_dragging_within_the_place_of_a_row_changes_nothing(view, changes):
    row = view.rows["picker"]
    place = middle(row)
    drag(row, place + QPoint(0, 10), place - QPoint(0, 12), place + QPoint(40, 0))
    assert shown(view) == SECTIONS
    assert changes == []


@pytest.mark.parametrize("button", [Qt.MouseButton.RightButton, Qt.MouseButton.NoButton])
def test_only_the_left_button_drags(view, changes, button):
    row = view.rows["auto"]
    target = middle(view.rows["records"])
    send_mouse(row, PRESS, middle(row), button)
    # It is not held either.
    assert faded(view) == []
    send_mouse(row, MOVE, target, button)
    assert not view.drop_mark.isVisible()
    send_mouse(row, RELEASE, target, button)
    assert shown(view) == SECTIONS
    assert changes == []
    assert faded(view) == []


def test_other_buttons_do_not_drop_the_row(view, changes):
    rows = view.rows
    row = rows["auto"]
    target = middle(rows["totals"])
    hold(row, target)
    for button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
        send_mouse(row, PRESS, target, button)
        send_mouse(row, RELEASE, target, button)
        # Still dragged.
        assert view.drop_mark.isVisible() and faded(view) == ["auto"]
        assert changes == []
    let_go(row, target)
    assert shown(view) == ("manual", "picker", "auto", "totals", "records")
    assert len(changes) == 1


def test_dragging_keeps_what_is_hidden(view, changes):
    hidden = frozenset({"picker", "records"})
    view.set_sections(Sections(REVERSED, hidden))
    drag(view.rows["picker"], middle(view.rows["records"]) - QPoint(0, 1))
    order = ("picker", "records", "totals", "manual", "auto")
    assert changes == [Sections(order, hidden)]
    assert not view.rows["picker"].switch.isChecked()
    assert view.rows["totals"].switch.isChecked()


def press_at(parent, widget, point=None):
    position = widget.mapTo(parent, point or widget.rect().center())
    handle = parent.windowHandle()
    QTest.mousePress(handle, LEFT, Qt.KeyboardModifier.NoModifier, position)
    QTest.mouseRelease(handle, LEFT, Qt.KeyboardModifier.NoModifier, position)
    QApplication.processEvents()


def test_press_on_a_row_does_not_reach_what_the_list_is_in(parent, view, changes):
    for row in view.rows.values():
        for widget in (row, row.title, row.grip):
            press_at(parent, widget)
    assert parent.presses == [] and parent.releases == []
    assert changes == []
    # Between the rows, and beside the list, it does.
    row = view.rows["manual"]
    press_at(parent, row, QPoint(row.width() // 2, -2))
    press_at(parent, parent, QPoint(3, 3))
    assert len(parent.presses) == 2 and len(parent.releases) == 2


def test_row_is_also_dragged_by_its_grip(parent, view, changes):
    row = view.rows["auto"]
    start = row.grip.mapToGlobal(row.grip.rect().center())
    # The mouse reaches the row through the grip.
    assert row.grip.isVisible()
    assert QApplication.widgetAt(start) is row
    drag(QApplication.widgetAt(start), middle(view.rows["manual"]) + QPoint(0, 2))
    assert shown(view)[:2] == ("manual", "auto")
    assert len(changes) == 1 and parent.presses == []
    assert parent.releases == []
    # The title is only text, so the row gets what it does not take.
    assert QApplication.widgetAt(row.title.mapToGlobal(QPoint(2, 2))) is row.title
    assert not row.title.testAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)


def test_switch_reports_what_is_hidden(view, changes):
    QTest.mouseClick(view.rows["totals"].switch.indicator, LEFT)
    assert changes == [Sections(hidden=frozenset({"totals"}))]
    QTest.mouseClick(view.rows["records"].switch.indicator, LEFT)
    assert changes[-1] == Sections(hidden=frozenset({"totals", "records"}))
    QTest.mouseClick(view.rows["totals"].switch.indicator, LEFT)
    assert changes[-1] == Sections(hidden=frozenset({"records"}))
    assert len(changes) == 3
    assert view.sections() == changes[-1]
    assert shown(view) == SECTIONS


# From the left of a switch. The library leaves room before the part that
# is switched, which looks like the row.
IN_SWITCH = [0, 1, 6, 13, 14, 20, 55]


def test_switch_has_room_before_the_part_that_is_switched(view):
    switch = view.rows["records"].switch
    assert (switch.indicator.x(), switch.width()) == (14, 56)
    found = [
        QApplication.widgetAt(switch.mapToGlobal(QPoint(x, switch.height() // 2)))
        for x in IN_SWITCH
    ]
    assert found == [switch] * 4 + [switch.indicator] * 3


@pytest.mark.parametrize("x", IN_SWITCH)
def test_row_is_not_dragged_by_its_switch(parent, view, changes, x):
    row = view.rows["records"]
    start = row.switch.mapToGlobal(QPoint(x, row.switch.height() // 2))
    # The mouse stays with what was pressed, as Qt does it.
    pressed = QApplication.widgetAt(start)
    assert row.switch.isAncestorOf(pressed) or pressed is row.switch
    send_mouse(pressed, PRESS, start)
    for step in (1, 2):
        send_mouse(pressed, MOVE, start - QPoint(0, step * (ROW_HEIGHT + SPACING)))
        QApplication.processEvents()
    # Where the switch of this row would be now, if the row had moved.
    above = start - QPoint(0, 2 * (ROW_HEIGHT + SPACING))
    assert view.rows["picker"].switch.isAncestorOf(QApplication.widgetAt(above)) or (
        QApplication.widgetAt(above) is view.rows["picker"].switch
    )
    send_mouse(pressed, RELEASE, above)
    assert shown(view) == SECTIONS
    assert changes == [] and view.sections() == Sections()
    assert not row.switch.indicator.isDown()
    # Back on the switch, it is a click on it, like for other buttons.
    send_mouse(pressed, PRESS, start)
    send_mouse(pressed, MOVE, above)
    send_mouse(pressed, MOVE, start)
    send_mouse(pressed, RELEASE, start)
    assert shown(view) == SECTIONS
    assert changes == [Sections(hidden=frozenset({"records"}))]
    # Nothing of it reached the window, which a press moves or collapses.
    assert parent.presses == [] and parent.releases == []


def test_pointer_shows_that_a_row_moves_up_and_down_but_not_on_its_switch(view):
    for row in view.rows.values():
        # Dragging shows nothing else.
        for widget in (row, row.title):
            assert widget.cursor().shape() == Qt.CursorShape.SizeVerCursor
        if row.switch:
            for widget in (row.switch, row.switch.indicator):
                assert widget.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_keys_move_the_row_that_has_the_focus(view, changes):
    grip = view.rows["manual"].grip
    grip.setFocus()
    QTest.keyClick(grip, Qt.Key.Key_Down, ALT_SHIFT)
    assert shown(view) == ("auto", "picker", "manual", "totals", "records")
    # It keeps the focus, so it can be moved on.
    assert QApplication.focusWidget() is grip
    QTest.keyClick(grip, Qt.Key.Key_Down, ALT_SHIFT)
    QTest.keyClick(grip, Qt.Key.Key_Down, ALT_SHIFT)
    assert shown(view) == ("auto", "picker", "totals", "records", "manual")
    assert [change.order.index("manual") for change in changes] == [2, 3, 4]
    # It is the last one now.
    QTest.keyClick(grip, Qt.Key.Key_Down, ALT_SHIFT)
    assert len(changes) == 3
    for _ in range(4):
        QTest.keyClick(grip, Qt.Key.Key_Up, ALT_SHIFT)
    assert shown(view) == ("manual", "auto", "picker", "totals", "records")
    QTest.keyClick(grip, Qt.Key.Key_Up, ALT_SHIFT)
    assert len(changes) == 7
    assert QApplication.focusWidget() is grip


def test_press_on_a_row_gives_its_grip_the_focus(parent, view, changes):
    other = view.rows["manual"].grip
    for name in ("totals", "auto"):
        row = view.rows[name]
        for widget in (row, row.title, row.grip):
            other.setFocus()
            press_at(parent, widget)
            assert QApplication.focusWidget() is row.grip
    # So the keys move the row that was pressed last.
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down, ALT_SHIFT)
    assert shown(view) == ("manual", "auto", "picker", "totals", "records")
    assert len(changes) == 1
    # Already while the mouse is down.
    row = view.rows["picker"]
    send_mouse(row, PRESS, middle(row))
    assert QApplication.focusWidget() is row.grip
    send_mouse(row, RELEASE, middle(row))
    assert len(changes) == 1


def test_row_that_was_dragged_has_the_focus(view, changes):
    view.rows["manual"].grip.setFocus()
    row = view.rows["records"]
    drag(row, middle(view.rows["auto"]) - QPoint(0, 1))
    assert shown(view) == ("records", "auto", "manual", "picker", "totals")
    assert QApplication.focusWidget() is row.grip
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down, ALT_SHIFT)
    assert shown(view) == ("auto", "records", "manual", "picker", "totals")
    assert len(changes) == 2
    # The keys move it at once, so nothing is marked.
    assert not view.drop_mark.isVisible() and faded(view) == []


def test_press_on_a_switch_does_not_give_the_grip_the_focus(parent, view):
    other = view.rows["manual"].grip
    for name in sorted(HIDEABLE):
        row = view.rows[name]
        other.setFocus()
        press_at(parent, row.switch.indicator)
        assert QApplication.focusWidget() is not row.grip


@pytest.mark.parametrize(
    "modifiers",
    [
        Qt.KeyboardModifier.NoModifier,
        Qt.KeyboardModifier.AltModifier,
        Qt.KeyboardModifier.ShiftModifier,
        Qt.KeyboardModifier.ControlModifier,
        ALT_SHIFT | Qt.KeyboardModifier.ControlModifier,
    ],
)
def test_other_keys_do_not_move_a_row(view, changes, modifiers):
    grip = view.rows["manual"].grip
    grip.setFocus()
    for key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
        QTest.keyClick(grip, key, modifiers)
    for key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Space, Qt.Key.Key_Return):
        QTest.keyClick(grip, key, ALT_SHIFT)
    assert shown(view) == SECTIONS
    assert changes == []


def test_grip_says_what_it_moves_and_how(view):
    for row in view.rows.values():
        title = row.title.text()
        assert row.grip.accessibleName() == STRINGS["sections.move"].format(name=title)
        assert title in row.grip.accessibleName()
        assert row.grip.toolTip() == STRINGS["sections.move_hint"]
        # "GripperBarHorizontal" of the icon font of Windows.
        assert row.grip.text() == chr(0xE76F)
        assert row.grip.font().families()[0] == "Segoe Fluent Icons"
        assert "Alt+Shift" in row.grip.toolTip()
        # The keyboard shows that it has the focus, like for other buttons.
        assert framed(row.grip) is row.grip
        assert row.grip.focusPolicy() & Qt.FocusPolicy.TabFocus
        if row.switch:
            # The row has the name, so the switch shows none, but says it.
            assert row.switch.indicator.accessibleName() == title
            assert row.switch.label.text() == ""
            row.switch.setChecked(False)
            assert row.switch.label.text() == ""


def test_switches_have_the_accent_that_they_are_given(view):
    for name in ("#c04060", "#40a060"):
        view.set_accent(QColor(name))
        switches = [row.switch for row in view.rows.values() if row.switch]
        assert len(switches) == 3
        for switch in switches:
            assert switch.indicator.lightCheckedColor.name() == name
            assert switch.indicator.darkCheckedColor.name() == name
        assert view.drop_mark.color.name() == name


def tab_stops(view):
    stops = {}
    for name, row in view.rows.items():
        stops[row.grip] = name
        if row.switch:
            stops[row.switch.indicator] = name + " switch"
    first = view.rows[view.sections().order[0]].grip
    found, widget = [stops[first]], first
    while (widget := widget.nextInFocusChain()) is not first:
        if widget in stops:
            found.append(stops[widget])
    return found


@pytest.mark.parametrize("order", [SECTIONS, REVERSED, ORDERS[37], ORDERS[90]], ids="-".join)
def test_tab_key_goes_through_the_rows_from_the_top(view, order):
    view.set_sections(Sections(order))
    expected = []
    for name in order:
        expected += [name, name + " switch"] if name in HIDEABLE else [name]
    assert tab_stops(view) == expected
    # Also after a row was moved.
    grip = view.rows[order[1]].grip
    grip.setFocus()
    QTest.keyClick(grip, Qt.Key.Key_Up, ALT_SHIFT)
    moved = (order[1], order[0], *order[2:])
    assert shown(view) == moved
    expected = []
    for name in moved:
        expected += [name, name + " switch"] if name in HIDEABLE else [name]
    assert tab_stops(view) == expected
