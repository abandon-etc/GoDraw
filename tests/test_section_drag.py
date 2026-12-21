"""Dragging the sections of the panel by the grips at their top (F14)."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from godraw.controls import BlockCard, Separator
from godraw.floating_window import PANEL_MIN_SIZE
from godraw.section_grips import GRIP_BAR, GRIP_ROOM, GRIP_SIZE
from godraw.sections import SECTIONS, Sections
from godraw.sections_list import TITLES
from godraw.settings import DEFAULT_TRANSPARENCY
from godraw.strings import STRINGS
from godraw.views import DRAGGED_OPACITY
from helpers import click_at, contrast, send_mouse

MOVE, PRESS, RELEASE = (
    QEvent.Type.MouseMove,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseButtonRelease,
)
REVERSED = tuple(reversed(SECTIONS))
LEFT = Qt.MouseButton.LeftButton
NO_MODIFIER = Qt.KeyboardModifier.NoModifier


def settle():
    for _ in range(3):
        QApplication.processEvents()


def parts(panel):
    """Return the sections by their names."""
    return {
        "auto": panel.auto_card,
        "manual": panel.manual_card,
        "picker": panel.step_buttons[0].parentWidget(),
        "totals": panel.totals,
        "records": panel.records,
    }


def shown(panel):
    """Return the names of the sections that can be seen, from the top."""
    settle()
    sections = parts(panel)
    names = [name for name in sections if sections[name].isVisible()]
    return sorted(names, key=lambda name: sections[name].y())


def middle(widget):
    return widget.mapToGlobal(widget.rect().center())


def painted(window, place):
    """Return a picture of this part of the window, once it stays the same.

    The library takes a moment to paint another theme."""
    image = window.grab(place).toImage()
    for _ in range(20):
        QTest.qWait(100)
        earlier, image = image, window.grab(place).toImage()
        if earlier == image:
            break
    return image


def expected_grip(section):
    left = section.x() + (section.width() - GRIP_SIZE.width()) // 2
    return QRect(QPoint(left, section.y()), GRIP_SIZE)


def hold(panel, name, *ys):
    """Press the grip of the section, and move the mouse to these heights."""
    grip = panel.grips[name]
    place = middle(grip)
    send_mouse(grip, PRESS, place)
    for y in ys:
        send_mouse(grip, MOVE, QPoint(place.x(), y))
        QApplication.processEvents()


def let_go(panel, name):
    grip = panel.grips[name]
    send_mouse(grip, RELEASE, middle(grip))
    QApplication.processEvents()


def height_for(panel, dragged, position):
    """Return where the mouse must be so that the section would be at this
    position among the others, and the one that would be below it."""
    sections = parts(panel)
    others = [name for name in shown(panel) if name != dragged]
    if position < len(others):
        return middle(sections[others[position]]).y() - 1, others[position]
    return middle(sections[others[-1]]).y() + 1, None


@pytest.fixture
def chosen(window):
    found = []
    window.panel.sections_chosen.connect(found.append)
    return found


def test_all_sections_can_be_seen_in_the_panel_of_these_tests(window):
    assert shown(window.panel) == list(SECTIONS)


def test_every_section_has_a_grip_in_the_middle_of_its_top(window):
    panel = window.panel
    content = panel.scroll.widget()
    settle()
    for name, section in parts(panel).items():
        grip = panel.grips[name]
        assert grip.isVisible()
        assert grip.parentWidget() is content
        assert grip.geometry() == expected_grip(section)
        # Not in the layout, so it takes no room.
        assert content.layout().indexOf(grip) == -1
        # Nothing of the section is above it.
        assert content.childAt(grip.geometry().center()) is grip
        assert grip.cursor().shape() == Qt.CursorShape.SizeVerCursor
        assert grip.toolTip() == STRINGS["sections.drag_hint"] == "拖动调整位置"
        assert STRINGS[TITLES[name]] in grip.accessibleName()
        # Only for the mouse. The keyboard uses the list of the main window.
        assert grip.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert GRIP_SIZE.width() >= 40 and GRIP_SIZE.height() >= 16
    # It fills the room that every section leaves at its top.
    assert GRIP_SIZE.height() == GRIP_ROOM


def test_every_section_is_one_card_with_room_for_its_grip(window):
    panel = window.panel
    panel.set_records([("A", "12-07 01:30", "0:42:10")])
    settle()
    content = panel.scroll.widget()
    sections = parts(panel)
    for name, section in sections.items():
        assert isinstance(section, BlockCard), name
        assert section.parentWidget() is content
        inside = [w for w in section.findChildren(QWidget) if w.isVisible()]
        assert inside
        # Nothing of the section is in the room of its grip.
        for widget in inside:
            assert widget.mapTo(section, QPoint()).y() >= GRIP_ROOM, name
        assert min(w.mapTo(section, QPoint()).y() for w in inside) == GRIP_ROOM
    # The same room at the sides and below in all of them.
    margins = {
        (m.left(), m.top(), m.right(), m.bottom())
        for m in (section.layout().contentsMargins() for section in sections.values())
    }
    assert len(margins) == 1 and min(margins.pop()) >= 10
    # Only the records have cards of their own, in the card of the section.
    others = [
        card
        for card in content.findChildren(BlockCard)
        if card not in sections.values()
    ]
    assert others == panel.record_cards and len(others) == 1
    assert others[0].parentWidget() is panel.records


def test_totals_are_side_by_side_in_one_card(window):
    panel = window.panel
    settle()
    today, week = panel.today.parentWidget(), panel.week.parentWidget()
    line = panel.totals.findChild(Separator)
    for part in (today, week, line):
        assert part.parentWidget() is panel.totals
        assert part.isVisible()
    assert today is not week
    assert panel.goal_progress.parentWidget() is today
    assert panel.week_count.parentWidget() is week
    assert today.geometry().right() < line.x()
    assert line.geometry().right() < week.x()
    # The line is in the middle, as far from both.
    assert line.x() - today.geometry().right() == week.x() - line.geometry().right()
    assert abs(today.width() - week.width()) <= 1
    assert today.y() == week.y() == line.y() == GRIP_ROOM
    assert today.height() == week.height() == line.height()


def test_records_are_in_one_card_with_their_title(window):
    panel = window.panel
    settle()
    titles = [
        label
        for label in panel.records.findChildren(QLabel)
        if label.text() == STRINGS["records.title"]
    ]
    assert len(titles) == 1
    assert titles[0].parentWidget() is panel.records and titles[0].isVisible()
    assert panel.empty_state.parentWidget() is panel.records
    assert panel.empty_state.isVisible()
    assert titles[0].geometry().bottom() < panel.empty_state.y()
    panel.set_records([("A", "12-07 01:30", "0:42:10")] * 2)
    settle()
    assert not panel.empty_state.isVisible()
    first, second = panel.record_cards
    assert titles[0].geometry().bottom() < first.y()
    assert first.geometry().bottom() < second.y()
    assert panel.records.rect().contains(second.geometry())


def test_grips_take_no_room_in_the_panel(window):
    panel = window.panel
    settle()
    places = {name: section.geometry() for name, section in parts(panel).items()}
    for grip in panel.grips.values():
        grip.hide()
    panel.scroll.widget().layout().activate()
    settle()
    assert {name: section.geometry() for name, section in parts(panel).items()} == places


def test_grip_is_a_short_bar_that_can_be_seen(window, dark):
    panel = window.panel
    settle()
    # In the middle of the grip.
    bar = QRect(
        (GRIP_SIZE.width() - GRIP_BAR.width()) // 2,
        (GRIP_SIZE.height() - GRIP_BAR.height()) // 2,
        GRIP_BAR.width(),
        GRIP_BAR.height(),
    )
    assert GRIP_BAR.width() >= 24 and GRIP_BAR.height() >= 4
    # As far from the top of the card as from what is below it.
    assert bar.top() == GRIP_SIZE.height() - 1 - bar.bottom() >= 6
    for name in SECTIONS:
        grip = panel.grips[name]
        # With the background of the window, which is behind everything.
        place = QRect(grip.mapTo(window, QPoint()), grip.size())
        image = painted(window, place)
        # The card, below its border.
        background = image.pixelColor(1, image.height() - 1)
        points = [
            QPoint(x, y) for x in range(image.width()) for y in range(image.height())
        ]
        clear = [
            point
            for point in points
            if contrast(image.pixelColor(point), background) >= 3
        ]
        assert clear, name
        assert all(bar.contains(point) for point in clear), name
        # All of it but its round ends.
        assert min(point.x() for point in clear) <= bar.left() + 2
        assert max(point.x() for point in clear) >= bar.right() - 2
        assert {point.y() for point in clear} == set(range(bar.top(), bar.bottom() + 1))
        # Nothing else is drawn there.
        for point in points:
            if not bar.contains(point):
                assert contrast(image.pixelColor(point), background) < 1.5, name


@pytest.mark.parametrize("backdrop", ["black", "white"])
@pytest.mark.parametrize("transparency", [0, DEFAULT_TRANSPARENCY, 100])
def test_grip_can_be_seen_through_a_transparent_window(
    window, dark, transparency, backdrop
):
    assert 0 < DEFAULT_TRANSPARENCY < 100
    panel = window.panel
    window.set_appearance(transparency, False)
    settle()
    for name in SECTIONS:
        grip = panel.grips[name]
        place = QRect(grip.mapTo(window, QPoint()), grip.size())
        shot = painted(window, place)
        # Something like a white canvas or a dark program is behind it.
        image = QImage(shot.size(), QImage.Format.Format_RGB32)
        image.fill(QColor(backdrop))
        painter = QPainter(image)
        painter.drawImage(0, 0, shot)
        painter.end()
        if transparency == 100:
            # The window really lets it through.
            other = QImage(image)
            other.fill(QColor("white" if backdrop == "black" else "black"))
            painter = QPainter(other)
            painter.drawImage(0, 0, shot)
            painter.end()
            assert other != image
        # The card, below its border.
        card = image.pixelColor(1, image.height() - 1)
        middle_of_bar = image.pixelColor(image.rect().center())
        assert contrast(middle_of_bar, card) >= 3, name


def test_grips_follow_their_sections(window):
    panel = window.panel
    sections = parts(panel)
    panel.set_sections(Sections(REVERSED, frozenset({"totals"})))
    assert shown(panel) == ["records", "picker", "manual", "auto"]
    for name, section in sections.items():
        assert panel.grips[name].isVisible() == (name != "totals")
        if name != "totals":
            assert panel.grips[name].geometry() == expected_grip(section)
    window.resize(PANEL_MIN_SIZE)
    panel.set_sections(Sections())
    panel.auto_card.hide()
    settle()
    assert not panel.grips["auto"].isVisible()
    for name in ("manual", "picker", "totals", "records"):
        assert panel.grips[name].isVisible()
        assert panel.grips[name].geometry() == expected_grip(sections[name])
    panel.auto_card.show()
    settle()
    assert panel.grips["auto"].geometry() == expected_grip(sections["auto"])


def test_click_on_a_grip_changes_nothing(window, chosen):
    panel = window.panel
    settle()
    geometry = window.geometry()
    places = {name: section.geometry() for name, section in parts(panel).items()}
    grip = panel.grips["picker"]
    click_at(window, grip.mapTo(window, grip.rect().center()))
    # Neither moved nor collapsed.
    assert window.geometry() == geometry and panel.isVisible()
    assert chosen == []
    assert not panel.drop_mark.isVisible()
    assert all(section.graphicsEffect() is None for section in parts(panel).values())
    assert {name: section.geometry() for name, section in parts(panel).items()} == places


def test_section_fades_and_nothing_moves_until_it_is_dropped(window, chosen):
    panel = window.panel
    sections = parts(panel)
    settle()
    places = {name: section.geometry() for name, section in sections.items()}
    y, below = height_for(panel, "records", 1)
    assert below == "manual"
    hold(panel, "records")
    # Already when it is pressed, but nothing is marked before it moves.
    assert sections["records"].graphicsEffect().opacity() == DRAGGED_OPACITY == 0.4
    assert not panel.drop_mark.isVisible()
    hold(panel, "records", y)
    assert sections["records"].graphicsEffect().opacity() == DRAGGED_OPACITY
    for name in ("auto", "manual", "picker", "totals"):
        assert sections[name].graphicsEffect() is None
    assert panel.drop_mark.isVisible()
    assert panel.drop_mark.geometry() == places["manual"].adjusted(-3, -3, 3, 3)
    assert {name: section.geometry() for name, section in sections.items()} == places
    assert chosen == []
    let_go(panel, "records")
    assert chosen == [Sections(("auto", "records", "manual", "picker", "totals"))]
    assert all(section.graphicsEffect() is None for section in sections.values())
    assert not panel.drop_mark.isVisible()
    # The app then gives the panel what was chosen.
    assert {name: section.geometry() for name, section in sections.items()} == places


@pytest.mark.parametrize("position", range(5))
@pytest.mark.parametrize("dragged", SECTIONS)
def test_section_goes_above_the_one_that_is_marked(window, chosen, dragged, position):
    panel = window.panel
    sections = parts(panel)
    y, below = height_for(panel, dragged, position)
    hold(panel, dragged, y)
    mark = panel.drop_mark
    assert mark.isVisible()
    if below:
        assert mark.geometry() == sections[below].geometry().adjusted(-3, -3, 3, 3)
    else:
        # A line where the last section ends.
        last = sections[SECTIONS[-1]].geometry()
        assert mark.geometry() == QRect(last.left(), last.bottom() + 4, last.width(), 2)
    let_go(panel, dragged)
    order = [name for name in SECTIONS if name != dragged]
    order.insert(position, dragged)
    assert chosen == ([] if tuple(order) == SECTIONS else [Sections(tuple(order))])
    assert not mark.isVisible()


def test_mark_follows_the_mouse_and_only_the_last_place_counts(window, chosen):
    panel = window.panel
    sections = parts(panel)
    heights = [height_for(panel, "auto", position) for position in (4, 2, 0, 3)]
    for y, below in heights:
        hold(panel, "auto", y)
        if below:
            assert panel.drop_mark.geometry() == sections[below].geometry().adjusted(-3, -3, 3, 3)
    let_go(panel, "auto")
    assert chosen == [Sections(("manual", "picker", "totals", "auto", "records"))]


def test_panel_is_arranged_as_the_app_gives_it_what_was_chosen(window, chosen):
    panel = window.panel
    panel.sections_chosen.connect(panel.set_sections)
    y, _ = height_for(panel, "totals", 0)
    hold(panel, "totals", y)
    let_go(panel, "totals")
    assert shown(panel) == ["totals", "auto", "manual", "picker", "records"]
    for name, section in parts(panel).items():
        assert panel.grips[name].geometry() == expected_grip(section)
    # And on from there.
    y, _ = height_for(panel, "auto", 4)
    hold(panel, "auto", y)
    let_go(panel, "auto")
    assert shown(panel) == ["totals", "manual", "picker", "records", "auto"]
    assert [sections.order for sections in chosen] == [
        ("totals", "auto", "manual", "picker", "records"),
        ("totals", "manual", "picker", "records", "auto"),
    ]


def test_sections_that_cannot_be_seen_keep_their_place(window, chosen):
    panel = window.panel
    hidden = frozenset({"picker", "totals"})
    first = ("auto", "picker", "manual", "records", "totals")
    panel.set_sections(Sections(first, hidden))
    assert shown(panel) == ["auto", "manual", "records"]
    y, below = height_for(panel, "records", 1)
    assert below == "manual"
    hold(panel, "records", y)
    let_go(panel, "records")
    y, below = height_for(panel, "auto", 2)
    assert below is None
    hold(panel, "auto", y)
    let_go(panel, "auto")
    assert chosen == [
        # Above the one that was marked.
        Sections(("auto", "picker", "records", "manual", "totals"), hidden),
        # After all others, also those that cannot be seen.
        Sections(("picker", "manual", "records", "totals", "auto"), hidden),
    ]


def test_mark_has_the_accent_of_windows(window, set_accent):
    panel = window.panel
    for name in ("#c04060", "#40a060"):
        set_accent(name)
        y, below = height_for(panel, "records", 0)
        hold(panel, "records", y)
        mark = panel.drop_mark
        assert mark.color.name() == name
        image = mark.grab().toImage()
        assert image.pixelColor(image.width() // 2, 1).name() == name
        # Only a line around the section.
        assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 0
        let_go(panel, "records")
        # And all of the line where the last section ends.
        y, below = height_for(panel, "auto", 4)
        hold(panel, "auto", y)
        image = mark.grab().toImage()
        assert image.height() == 2
        for x in (0, image.width() // 2, image.width() - 1):
            assert image.pixelColor(x, 0).name() == image.pixelColor(x, 1).name() == name
        let_go(panel, "auto")


def test_dragging_through_the_window_neither_moves_nor_collapses_it(window, chosen):
    panel = window.panel
    settle()
    geometry = window.geometry()
    grip = panel.grips["records"]
    start = grip.mapTo(window, grip.rect().center())
    y, below = height_for(panel, "records", 0)
    end = QPoint(start.x(), window.mapFromGlobal(QPoint(0, y)).y())
    handle = window.windowHandle()
    QTest.mousePress(handle, LEFT, NO_MODIFIER, start)
    QTest.mouseMove(handle, end)
    QApplication.processEvents()
    assert panel.drop_mark.isVisible()
    QTest.mouseRelease(handle, LEFT, NO_MODIFIER, end)
    QApplication.processEvents()
    assert chosen == [Sections(("records", "auto", "manual", "picker", "totals"))]
    assert window.geometry() == geometry and panel.isVisible()


def test_dragging_near_the_edges_scrolls_the_panel(window, chosen):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    settle()
    bar = panel.scroll.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == 0
    view = panel.scroll.viewport()
    top = view.mapToGlobal(QPoint(0, 0)).y()
    # Not in the middle, neither up nor down. The grip that is pressed is
    # between the edges.
    bar.setValue(20)
    settle()
    at = view.mapFromGlobal(middle(panel.grips["manual"])).y()
    assert 24 <= at < view.height() - 24
    calm = at + 15 if at + 15 < view.height() - 24 else at - 15
    hold(panel, "manual", top + calm)
    QTest.qWait(150)
    assert panel.drop_mark.isVisible() and bar.value() == 20
    hold(panel, "manual", top + view.height() - 5)
    for _ in range(200):
        if bar.value() == bar.maximum():
            break
        QTest.qWait(20)
    assert bar.value() == bar.maximum()
    # What is under the mouse now is marked: the end of the last section.
    last = parts(panel)["records"].geometry()
    assert panel.drop_mark.geometry() == QRect(last.left(), last.bottom() + 4, last.width(), 2)
    send_mouse(panel.grips["manual"], MOVE, QPoint(middle(view).x(), top + 5))
    for _ in range(200):
        if bar.value() == 0:
            break
        QTest.qWait(20)
    assert bar.value() == 0
    send_mouse(panel.grips["manual"], MOVE, QPoint(middle(view).x(), top + view.height() - 5))
    for _ in range(200):
        if bar.value() >= 40:
            break
        QTest.qWait(20)
    let_go(panel, "manual")
    value = bar.value()
    assert 40 <= value < bar.maximum()
    # Not any more after it was dropped.
    QTest.qWait(150)
    assert bar.value() == value
    # Above what was marked when it was dropped, or where it was.
    assert len(chosen) <= 1 and all(found.order.index("manual") > 1 for found in chosen)


def test_mark_lets_the_mouse_through(window):
    panel = window.panel
    sections = parts(panel)
    y, below = height_for(panel, "auto", 0)
    assert below == "manual"
    hold(panel, "auto", y)
    assert panel.drop_mark.isVisible()
    assert panel.drop_mark.geometry().contains(sections["manual"].geometry())
    for button in (panel.start_button, panel.finish_button, panel.reset_button):
        assert QApplication.widgetAt(middle(button)) is button
    let_go(panel, "auto")


@pytest.mark.parametrize("pressed", ["button", "card", "grip"])
def test_next_press_works_and_ends_a_drag_whose_release_never_came(
    window, chosen, pressed
):
    panel = window.panel
    sections = parts(panel)
    starts = []
    panel.start_button.clicked.connect(lambda: starts.append(True))
    size = window.size()
    y, below = height_for(panel, "auto", 0)
    hold(panel, "auto", y)
    # Windows took the mouse away, for example. The mark is around the
    # card of the manual timing.
    assert panel.drop_mark.isVisible() and below == "manual"
    assert sections["auto"].graphicsEffect() is not None
    widget = {
        "button": panel.start_button,
        "card": panel.time,
        "grip": panel.grips["manual"],
    }[pressed]
    # Like a real click, which Qt gives to what is there.
    click_at(window, widget.mapTo(window, widget.rect().center()))
    assert not panel.drop_mark.isVisible()
    assert all(section.graphicsEffect() is None for section in sections.values())
    assert len(starts) == (pressed == "button")
    # A click on a card changes nothing else, as always.
    assert window.size() == size
    # The section that was dragged is not dropped later either.
    let_go(panel, "auto")
    assert chosen == []


def test_window_that_is_no_longer_active_ends_a_drag(window, chosen):
    panel = window.panel
    sections = parts(panel)
    other = QWidget()
    y, _ = height_for(panel, "auto", 2)
    hold(panel, "auto", y)
    # Another window does not matter.
    QApplication.sendEvent(other, QEvent(QEvent.Type.WindowDeactivate))
    assert panel.drop_mark.isVisible()
    assert sections["auto"].graphicsEffect() is not None
    # Windows then takes the mouse away, so the release never comes.
    QApplication.sendEvent(window, QEvent(QEvent.Type.WindowDeactivate))
    assert not panel.drop_mark.isVisible()
    assert sections["auto"].graphicsEffect() is None
    QTest.qWait(3 * 30)
    send_mouse(panel.grips["auto"], MOVE, QPoint(middle(panel.grips["auto"]).x(), y))
    assert not panel.drop_mark.isVisible()
    let_go(panel, "auto")
    assert chosen == []
    other.deleteLater()
    # Later, sections are dragged as before.
    hold(panel, "auto", y)
    assert panel.drop_mark.isVisible()
    let_go(panel, "auto")
    assert len(chosen) == 1


def test_only_the_left_button_drags(window, chosen):
    panel = window.panel
    grip = panel.grips["records"]
    right = Qt.MouseButton.RightButton
    y, _ = height_for(panel, "records", 0)
    send_mouse(grip, PRESS, middle(grip), right)
    send_mouse(grip, MOVE, QPoint(middle(grip).x(), y), right)
    assert parts(panel)["records"].graphicsEffect() is None
    assert not panel.drop_mark.isVisible()
    send_mouse(grip, RELEASE, middle(grip), right)
    assert chosen == []
    # And another button does not drop what the left one holds.
    hold(panel, "records", y)
    send_mouse(grip, PRESS, middle(grip), right)
    send_mouse(grip, RELEASE, middle(grip), right)
    assert panel.drop_mark.isVisible() and chosen == []
    assert parts(panel)["records"].graphicsEffect() is not None
    let_go(panel, "records")
    assert chosen == [Sections(("records", "auto", "manual", "picker", "totals"))]


def test_drag_ends_when_the_panel_is_given_other_sections(window, chosen):
    panel = window.panel
    y, _ = height_for(panel, "records", 0)
    hold(panel, "records", y)
    assert panel.drop_mark.isVisible()
    panel.set_sections(Sections(REVERSED))
    assert not panel.drop_mark.isVisible()
    assert parts(panel)["records"].graphicsEffect() is None
    let_go(panel, "records")
    assert chosen == []
    # The mouse is still down, but holds nothing.
    hold(panel, "records", y)
    let_go(panel, "records")
    assert chosen == [] or chosen[0].order != REVERSED


def test_drag_ends_when_the_panel_is_hidden(window, chosen):
    panel = window.panel
    y, _ = height_for(panel, "records", 0)
    hold(panel, "records", y)
    window.hide()
    settle()
    assert parts(panel)["records"].graphicsEffect() is None
    assert not panel.drop_mark.isVisible()
    window.show()
    settle()
    let_go(panel, "records")
    assert chosen == []
    assert not panel.drop_mark.isVisible()


def test_drop_that_changes_nothing_that_can_be_seen_changes_nothing(window, chosen):
    panel = window.panel
    hidden = frozenset({"totals"})
    # The last one that can be seen, with another one after it.
    panel.set_sections(Sections(("auto", "manual", "picker", "records", "totals"), hidden))
    y, below = height_for(panel, "records", 3)
    assert below is None
    hold(panel, "records", y)
    assert panel.drop_mark.isVisible()
    let_go(panel, "records")
    # Above the one that is already below it, with another one between them.
    panel.set_sections(Sections(("auto", "totals", "manual", "picker", "records"), hidden))
    y, below = height_for(panel, "auto", 0)
    assert below == "manual"
    hold(panel, "auto", y)
    let_go(panel, "auto")
    # The only one that can be seen.
    panel.set_sections(Sections(hidden=frozenset({"picker", "totals", "records"})))
    panel.auto_card.hide()
    assert shown(panel) == ["manual"]
    place = middle(parts(panel)["manual"])
    for y in (place.y() - 200, place.y() + 200):
        hold(panel, "manual", y)
        assert panel.drop_mark.isVisible()
        let_go(panel, "manual")
    assert chosen == []


@pytest.mark.parametrize("dragged", ["auto", "records"])
@pytest.mark.parametrize("comes", [False, True], ids=["goes", "comes"])
def test_drag_ends_when_a_section_comes_or_goes(window, chosen, dragged, comes):
    panel = window.panel
    # For example because the automatic timing is turned on or off.
    changing = panel.manual_card if comes and dragged == "auto" else panel.auto_card
    changing.setVisible(not comes)
    settle()
    section = parts(panel)[dragged]
    y, _ = height_for(panel, dragged, 1)
    hold(panel, dragged, y)
    assert panel.drop_mark.isVisible() and section.graphicsEffect() is not None
    changing.setVisible(comes)
    settle()
    assert not panel.drop_mark.isVisible()
    assert section.graphicsEffect() is None
    let_go(panel, dragged)
    assert chosen == []
    # Not left behind for the next time.
    changing.show()
    settle()
    assert all(part.graphicsEffect() is None for part in parts(panel).values())
    assert not panel.drop_mark.isVisible()


def test_mark_stays_around_its_section_when_the_panel_changes(window, chosen):
    panel = window.panel
    sections = parts(panel)
    y, below = height_for(panel, "records", 1)
    assert below == "manual"
    hold(panel, "records", y)
    before = sections["manual"].geometry()
    assert panel.drop_mark.geometry() == before.adjusted(-3, -3, 3, 3)
    window.resize(window.width() + 60, window.height())
    settle()
    after = sections["manual"].geometry()
    assert after.width() == before.width() + 60
    assert panel.drop_mark.geometry() == after.adjusted(-3, -3, 3, 3)
    let_go(panel, "records")
    assert chosen == [Sections(("auto", "records", "manual", "picker", "totals"))]


def test_section_that_is_dragged_looks_fainter(window, dark):
    panel = window.panel
    section = parts(panel)["manual"]
    settle()
    place = QRect(section.mapTo(window, QPoint()), section.size())
    before = painted(window, place)
    hold(panel, "manual")
    settle()
    held = window.grab(place).toImage()
    assert held != before
    # Everything in it is nearer to what is behind it.
    def spread(image):
        # Through the time.
        row = [
            image.pixelColor(x, GRIP_ROOM + 12).lightness()
            for x in range(image.width())
        ]
        return max(row) - min(row)

    assert spread(before) >= 100
    assert spread(held) <= spread(before) * 0.6
    let_go(panel, "manual")
    settle()
    assert window.grab(place).toImage() == before


@pytest.mark.parametrize("small", [False, True], ids=["default", "small"])
@pytest.mark.parametrize("earlier", [False, True], ids=["first", "after a drag"])
def test_holding_a_grip_without_moving_changes_nothing(window, chosen, small, earlier):
    panel = window.panel
    if small:
        window.resize(PANEL_MIN_SIZE)
    settle()
    bar = panel.scroll.verticalScrollBar()
    view = panel.scroll.viewport()
    if earlier:
        # One that ended near the upper edge of what scrolls.
        hold(panel, "auto", view.mapToGlobal(QPoint(0, 3)).y())
        QTest.qWait(100)
        let_go(panel, "auto")
        chosen.clear()
    marks = []
    for name in ("records", "picker", "manual"):
        # Where its grip can be pressed.
        bar.setValue(bar.maximum() if name == "records" else bar.maximum() // 2)
        settle()
        value = bar.value()
        grip = panel.grips[name]
        send_mouse(grip, PRESS, middle(grip))
        # Longer than a click usually takes, and than the panel waits to scroll.
        for _ in range(10):
            QTest.qWait(30)
            marks.append(panel.drop_mark.isVisible())
        assert parts(panel)[name].graphicsEffect() is not None
        assert bar.value() == value
        let_go(panel, name)
        assert bar.value() == value
        assert parts(panel)[name].graphicsEffect() is None
    assert not any(marks)
    assert chosen == []


def test_mark_follows_what_the_wheel_puts_under_the_mouse(window, chosen):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    settle()
    sections = parts(panel)
    bar = panel.scroll.verticalScrollBar()
    view = panel.scroll.viewport()
    # In the middle, where the panel does not scroll by itself.
    y = view.mapToGlobal(QPoint(0, view.height() // 2)).y()
    hold(panel, "auto", y)

    def under_the_mouse():
        others = [name for name in SECTIONS[1:] if middle(sections[name]).y() >= y]
        return others[0] if others else None

    first = under_the_mouse()
    assert first and panel.drop_mark.geometry() == sections[first].geometry().adjusted(-3, -3, 3, 3)
    # As the wheel does.
    bar.setValue(bar.maximum())
    settle()
    then = under_the_mouse()
    assert then != first
    if then:
        assert panel.drop_mark.geometry() == sections[then].geometry().adjusted(-3, -3, 3, 3)
    else:
        last = sections["records"].geometry()
        assert panel.drop_mark.geometry() == QRect(last.left(), last.bottom() + 4, last.width(), 2)
    let_go(panel, "auto")
    order = [name for name in SECTIONS if name != "auto"]
    order.insert(order.index(then) if then else len(order), "auto")
    assert chosen == [Sections(tuple(order))]


def test_mouse_that_only_trembles_does_not_drag(window, chosen):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    settle()
    bar = panel.scroll.verticalScrollBar()
    view = panel.scroll.viewport()
    sections = parts(panel)
    # Its grip is near the upper edge of what scrolls, with others above it.
    bar.setValue(sections["picker"].y() - 10)
    settle()
    value = bar.value()
    grip = panel.grips["picker"]
    start = middle(grip)
    assert 0 <= view.mapFromGlobal(start).y() < 24 and value > 0
    least = QApplication.startDragDistance()
    assert least >= 2
    send_mouse(grip, PRESS, start)
    marks = []
    for step in (1, -1, least - 1, 1 - least, 0):
        send_mouse(grip, MOVE, start + QPoint(step, step))
        for _ in range(3):
            QTest.qWait(30)
            marks.append(panel.drop_mark.isVisible())
    assert not any(marks)
    assert bar.value() == value
    let_go(panel, "picker")
    assert chosen == [] and bar.value() == value
    # From that far on, it is one.
    for step in (least, -least):
        send_mouse(grip, PRESS, start)
        send_mouse(grip, MOVE, start + QPoint(0, step))
        assert panel.drop_mark.isVisible()
        let_go(panel, "picker")
    assert chosen == []


@pytest.mark.parametrize("edge", ["upper", "lower"])
def test_panel_only_scrolls_the_way_the_mouse_went(window, chosen, edge):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    settle()
    bar = panel.scroll.verticalScrollBar()
    view = panel.scroll.viewport()
    sections = parts(panel)
    upper = edge == "upper"
    # The grip of a section in the middle is near that edge.
    if upper:
        bar.setValue(sections["picker"].y() - 2)
    else:
        bar.setValue(sections["picker"].y() - view.height() + GRIP_ROOM - 6)
    settle()
    value = bar.value()
    assert 0 < value < bar.maximum()
    grip = panel.grips["picker"]
    start = middle(grip)
    at = view.mapFromGlobal(start).y()
    # As far as a drag needs, and that is still near the edge.
    least = QApplication.startDragDistance()
    away = least if upper else -least
    assert 0 <= at < view.height()
    assert (at + away < 24) if upper else (at + away >= view.height() - 24)
    send_mouse(grip, PRESS, start)
    # Away from the edge, but still near it.
    send_mouse(grip, MOVE, start + QPoint(0, away))
    assert panel.drop_mark.isVisible()
    QTest.qWait(150)
    assert bar.value() == value
    # Towards it, past where the mouse was pressed.
    send_mouse(grip, MOVE, start - QPoint(0, away))
    for _ in range(100):
        if bar.value() != value:
            break
        QTest.qWait(20)
    assert bar.value() < value if upper else bar.value() > value
    let_go(panel, "picker")


def test_wheel_marks_nothing_while_a_grip_is_only_held(window, chosen):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    settle()
    bar = panel.scroll.verticalScrollBar()
    view = panel.scroll.viewport()
    # An earlier drag ended far away from the grip that is pressed next.
    earlier = view.mapToGlobal(QPoint(0, 3)).y()
    hold(panel, "auto", earlier)
    assert panel.drop_mark.isVisible()
    let_go(panel, "auto")
    chosen.clear()
    bar.setValue(bar.maximum())
    settle()
    grip = panel.grips["records"]
    assert abs(middle(grip).y() - earlier) >= 2 * QApplication.startDragDistance()
    send_mouse(grip, PRESS, middle(grip))
    for value in (bar.maximum() - 30, 0, bar.maximum() // 2):
        bar.setValue(value)
        settle()
        assert not panel.drop_mark.isVisible()
    # And when the sections change their size.
    window.resize(window.width() + 40, window.height())
    settle()
    assert not panel.drop_mark.isVisible()
    let_go(panel, "records")
    assert chosen == []


def test_drag_goes_on_when_the_mouse_comes_back_to_where_it_was_pressed(window, chosen):
    panel = window.panel
    sections = parts(panel)
    grip = panel.grips["picker"]
    start = middle(grip)
    send_mouse(grip, PRESS, start)
    send_mouse(grip, MOVE, QPoint(start.x(), middle(sections["manual"]).y() - 1))
    assert panel.drop_mark.geometry() == sections["manual"].geometry().adjusted(-3, -3, 3, 3)
    send_mouse(grip, MOVE, start + QPoint(0, 1))
    # Where it is now: above the section that is already below it.
    assert panel.drop_mark.isVisible()
    assert panel.drop_mark.geometry() == sections["totals"].geometry().adjusted(-3, -3, 3, 3)
    let_go(panel, "picker")
    assert chosen == []
