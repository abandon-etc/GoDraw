import itertools

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from godraw.floating_window import PANEL_MIN_SIZE, PANEL_SIZE
from godraw.scrolling import ARROW_ROOM
from godraw.sections import HIDEABLE, SECTIONS, Sections
from godraw.strings import STRINGS
from godraw.totals import Totals
from helpers import click_at

REVERSED = tuple(reversed(SECTIONS))
ORDERS = list(itertools.permutations(SECTIONS))
CHOICES = [
    frozenset(choice)
    for count in range(len(HIDEABLE) + 1)
    for choice in itertools.combinations(sorted(HIDEABLE), count)
]
RECORDS = [("A", "11-28 18:30", "0:04:58"), ("B", "11-28 16:56", "0:34:37")]
# Between the sections, and around them.
SPACING, MARGIN = 10, 10


def parts(panel):
    """Return something that is only in each section."""
    return {
        "auto": panel.auto_time,
        "manual": panel.time,
        "picker": (panel.category_buttons + panel.step_buttons)[0],
        "totals": panel.today,
        "records": panel.empty_state,
    }


def places(window):
    """Return where each visible section is, from the top."""
    for _ in range(3):
        QApplication.processEvents()
    panel = window.panel
    content = panel.scroll.widget()
    found = {}
    for name, part in parts(panel).items():
        if part.isVisible():
            # The section is what the column of the content holds.
            section = part
            while section.parentWidget() is not content:
                section = section.parentWidget()
            found[name] = QRect(section.mapTo(content, QPoint()), section.size())
    return dict(sorted(found.items(), key=lambda item: item[1].top()))


def check(window, expected):
    """Check that these sections are shown in this order, without gaps."""
    found = places(window)
    assert tuple(found) == tuple(expected)
    content = window.panel.scroll.widget()
    top = MARGIN
    for rect in found.values():
        assert rect.top() == top
        assert rect.height() > 0
        assert (rect.left(), rect.right()) == (MARGIN, content.width() - MARGIN - 1)
        top = rect.bottom() + 1 + SPACING
    return found


def test_sections_are_in_their_order_at_first(window):
    check(window, ("auto", "manual", "picker", "totals", "records"))


@pytest.mark.parametrize("order", ORDERS, ids="-".join)
def test_sections_are_shown_in_every_order(window, order):
    assert len(ORDERS) == 120
    first = check(window, SECTIONS)
    window.panel.set_sections(Sections(order))
    found = check(window, order)
    # None of them changes with its place.
    assert {name: rect.size() for name, rect in found.items()} == {
        name: rect.size() for name, rect in first.items()
    }
    # Again, and back.
    window.panel.set_sections(Sections(order))
    assert check(window, order) == found
    window.panel.set_sections(Sections())
    assert check(window, SECTIONS) == first


@pytest.mark.parametrize("order", [SECTIONS, REVERSED], ids=["first", "reversed"])
@pytest.mark.parametrize("hidden", CHOICES, ids=lambda choice: "-".join(sorted(choice)) or "none")
def test_hidden_sections_leave_no_gap(window, order, hidden):
    assert len(CHOICES) == 8
    window.panel.set_sections(Sections(order, hidden))
    check(window, [name for name in order if name not in hidden])
    # They come back where they belong.
    window.panel.set_sections(Sections(order))
    check(window, order)


@pytest.mark.parametrize(
    "timing",
    # Whether the automatic and the manual timing are on.
    [(True, True), (True, False), (False, True), (False, False)],
    ids=["timing", "automatic", "manual", "off"],
)
@pytest.mark.parametrize(
    "hidden",
    # Also as the panel is at first, before it is given any sections.
    [None, *CHOICES],
    ids=lambda choice: "first" if choice is None else "-".join(sorted(choice)) or "none",
)
def test_sections_are_not_taller_in_a_panel_with_room_left(window, hidden, timing):
    panel = window.panel
    given = hidden is not None
    hidden = hidden or frozenset()
    # As the controller does it.
    automatic, manual = timing
    panel.auto_card.setVisible(automatic)
    panel.manual_card.setVisible(manual)
    panel.timing_off.setVisible(not any(timing))
    if given:
        panel.set_sections(Sections(hidden=hidden))
    content, viewport = panel.scroll.widget(), panel.scroll.viewport()
    # First in the smallest panel. With both cards of the timing, it is
    # shorter than its content, so nothing can grow.
    window.resize(PANEL_SIZE.width(), PANEL_MIN_SIZE.height())
    short = {name: rect.size() for name, rect in places(window).items()}
    assert content.height() > viewport.height() or not all(timing)
    assert len(short) == 5 - len(hidden) - timing.count(False)
    for height in (PANEL_SIZE.height(), 900):
        window.resize(PANEL_SIZE.width(), height)
        found = places(window)
        assert {name: rect.size() for name, rect in found.items()} == short
        # All the room that is left is below them.
        top = MARGIN
        if not any(timing):
            top += panel.timing_off.height() + SPACING
        for rect in found.values():
            assert rect.top() == top
            top = rect.bottom() + 1 + SPACING
        # And what they show is not cut off.
        if "totals" not in hidden:
            for part in (panel.today, panel.goal_progress, panel.week, panel.week_count):
                card = part.parentWidget()
                place = QRect(part.mapTo(card, QPoint()), part.size())
                assert part.isVisible() and card.rect().contains(place)
                # The bar of the goal always has the height of its line.
                if part is not panel.goal_progress:
                    assert part.height() >= part.minimumSizeHint().height()
    assert content.height() == viewport.height()
    # Giving it the sections that it has changes nothing, at any height.
    for height in (900, PANEL_SIZE.height(), PANEL_MIN_SIZE.height()):
        window.resize(PANEL_SIZE.width(), height)
        before = places(window)
        panel.set_sections(Sections(hidden=hidden))
        assert places(window) == before
    assert {name: rect.size() for name, rect in before.items()} == short


def test_one_order_follows_another(window):
    panel = window.panel
    orders = [ORDERS[7], ORDERS[100], REVERSED, ORDERS[55], SECTIONS, ORDERS[119]]
    for order, hidden in zip(orders, itertools.cycle(CHOICES)):
        panel.set_sections(Sections(order, hidden))
        check(window, [name for name in order if name not in hidden])


def test_text_that_timing_is_off_stays_at_the_top(window):
    panel = window.panel
    # As the controller does it if both kinds of timing are off.
    panel.timing_off.show()
    panel.auto_card.hide()
    panel.manual_card.hide()
    content = panel.scroll.widget()
    for order in (SECTIONS, REVERSED, ORDERS[40]):
        panel.set_sections(Sections(order))
        found = places(window)
        assert tuple(found) == tuple(n for n in order if n not in ("auto", "manual"))
        text = QRect(panel.timing_off.mapTo(content, QPoint()), panel.timing_off.size())
        assert panel.timing_off.isVisible() and text.top() == MARGIN
        assert next(iter(found.values())).top() == text.bottom() + 1 + SPACING


def test_hidden_options_stay_hidden_when_they_change(window):
    panel = window.panel
    panel.set_sections(Sections(hidden=frozenset({"picker"})))
    check(window, ("auto", "manual", "totals", "records"))
    for row, names in enumerate((["A", "B"], ["x"])):
        buttons = panel.set_options(row, names)
        assert [button.text() for button in buttons] == names
    check(window, ("auto", "manual", "totals", "records"))
    assert not any(b.isVisible() for b in panel.category_buttons + panel.step_buttons)
    # They are shown as they are now.
    panel.set_sections(Sections())
    check(window, SECTIONS)
    assert [button.text() for button in panel.category_buttons] == ["A", "B"]
    assert all(b.isVisible() for b in panel.category_buttons + panel.step_buttons)


def test_section_without_options_is_not_shown_even_if_it_is_not_hidden(window):
    panel = window.panel
    card = panel.category_buttons[0].parentWidget()
    assert card.isVisible() and card.isAncestorOf(panel.step_buttons[0])
    for row in range(2):
        panel.set_options(row, [])
    assert not card.isVisible()
    for sections in (
        Sections(),
        Sections(REVERSED),
        Sections(hidden=frozenset({"picker"})),
        Sections(),
    ):
        panel.set_sections(sections)
        for _ in range(3):
            QApplication.processEvents()
        # It would be an empty card.
        assert not card.isVisible()
        assert panel.today.isVisible() and panel.empty_state.isVisible()
    panel.set_sections(Sections(REVERSED))
    panel.set_options(1, ["x"])
    check(window, REVERSED)
    assert card.isVisible() and card.isAncestorOf(panel.step_buttons[0])


def test_hidden_sections_still_get_what_they_show(window):
    panel = window.panel
    panel.set_sections(Sections(hidden=frozenset({"totals", "records"})))
    check(window, ("auto", "manual", "picker"))
    panel.set_totals(Totals(42 * 60_000, 90 * 60_000, 3))
    panel.set_records(RECORDS)
    assert not panel.today.isVisible()
    assert not any(card.isVisible() for card in panel.record_cards)
    panel.set_sections(Sections())
    for _ in range(3):
        QApplication.processEvents()
    assert panel.today.isVisible() and panel.today.text() == "42m"
    assert panel.week.isVisible() and panel.week.text() == "1h 30m"
    assert [card.title.text() for card in panel.record_cards] == ["A", "B"]
    assert all(card.isVisible() for card in panel.record_cards)
    assert not panel.empty_state.isVisible()
    assert STRINGS["stats.week_count"].format(count=3) == panel.week_count.text()


def tab_stops(panel):
    """Return the buttons of the sections as the Tab key reaches them after
    the menu."""
    known = {
        panel.auto_finish_button: "auto",
        panel.auto_undo_button: "auto",
        panel.auto_reset_button: "auto",
        panel.start_button: "manual",
        panel.finish_button: "manual",
        panel.undo_button: "manual",
        panel.reset_button: "manual",
        **dict.fromkeys(panel.category_buttons + panel.step_buttons, "picker"),
        **dict.fromkeys(panel.record_cards, "records"),
    }
    found, reached = [], []
    widget = panel.menu_button
    while (widget := widget.nextInFocusChain()) is not panel.menu_button:
        if widget in known:
            found.append(widget)
        # Others, like cards and labels, are skipped.
        if widget.focusPolicy() & Qt.FocusPolicy.TabFocus and widget.isVisible():
            reached.append(widget)
    assert len(found) == len(known)
    # After the menu, the Tab key reaches what can be scrolled, then these,
    # the pin button, and the menu again. Nothing else is between them.
    shown = [button for button in found if button.isVisible()]
    assert reached == [panel.scroll, *shown, panel.pin_button]
    return found, [known[widget] for widget in found]


def expected_stops(panel, order):
    stops = {
        "auto": [panel.auto_finish_button, panel.auto_undo_button, panel.auto_reset_button],
        "manual": [
            panel.start_button,
            panel.finish_button,
            panel.undo_button,
            panel.reset_button,
        ],
        "picker": panel.category_buttons + panel.step_buttons,
        "records": panel.record_cards,
    }
    return [stop for name in order for stop in stops.get(name, [])]


@pytest.mark.parametrize("order", ORDERS, ids="-".join)
def test_tab_key_goes_through_the_sections_from_the_top(window, order):
    panel = window.panel
    assert tab_stops(panel)[0] == expected_stops(panel, SECTIONS)
    panel.set_sections(Sections(order))
    assert tab_stops(panel)[0] == expected_stops(panel, order)
    # New options are in their place too, even while they are hidden.
    panel.set_sections(Sections(order, frozenset({"picker"})))
    for row, names in enumerate((["B", "A", "C"], ["y", "x"])):
        panel.set_options(row, names)
    stops, names = tab_stops(panel)
    assert stops == expected_stops(panel, order)
    assert [button.text() for button in stops if names[stops.index(button)] == "picker"] == [
        "B",
        "A",
        "C",
        "y",
        "x",
    ]
    # And when they are shown, the menu still comes after all of them.
    panel.set_sections(Sections(order))
    assert tab_stops(panel)[0] == expected_stops(panel, order)
    for row, names in enumerate((["D"], ["z", "w"])):
        panel.set_options(row, names)
    assert tab_stops(panel)[0] == expected_stops(panel, order)
    panel.set_sections(Sections())
    assert tab_stops(panel)[0] == expected_stops(panel, SECTIONS)


@pytest.mark.parametrize(
    "order", [SECTIONS, REVERSED, ("auto", "records", "manual", "picker", "totals")]
)
def test_tab_key_reaches_the_recent_records_in_their_place(window, order):
    panel = window.panel
    panel.set_sections(Sections(order))
    panel.set_records(RECORDS)
    assert tab_stops(panel)[0] == expected_stops(panel, order)
    # Also the cards of other records.
    panel.set_records(RECORDS[:1])
    assert tab_stops(panel)[0] == expected_stops(panel, order)
    # And none while they are hidden.
    panel.set_sections(Sections(order, frozenset({"records"})))
    assert tab_stops(panel)[0] == expected_stops(panel, order)


def test_tab_key_skips_the_arrows_of_the_scroll_bar(window):
    panel = window.panel
    window.resize(PANEL_SIZE.width(), PANEL_MIN_SIZE.height())
    for _ in range(3):
        QApplication.processEvents()
    bar = panel.scroll.bar
    assert bar.isVisible()
    # Nothing else is reached between the buttons of the sections.
    assert tab_stops(panel)[0] == expected_stops(panel, SECTIONS)
    # The mouse still scrolls with its arrows, and does not give it the focus.
    scrolled = panel.scroll.verticalScrollBar()
    assert scrolled.value() == 0
    middle = bar.width() // 2
    arrows = QPoint(middle, bar.height() - ARROW_ROOM // 2), QPoint(middle, ARROW_ROOM // 2)
    for arrow, down in zip(arrows, (True, False)):
        click_at(window, bar.mapTo(window, arrow))
        # It scrolls there in a moment.
        for _ in range(300):
            if (scrolled.value() > 0) is down:
                break
            QTest.qWait(10)
        assert (scrolled.value() > 0) is down
        assert window.focusWidget() is panel.scroll
    assert not window.panel.isHidden()
