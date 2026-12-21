"""The keyboard in the floating window: the frame around the control with the
focus, and the Enter key, like in the main window."""

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from godraw.floating_window import BAR_SIZE, PANEL_MIN_SIZE
from godraw.focus import framed
from godraw.theme import OWN_ACCENT, use_style
from helpers import click_at
from test_focus import Painted, around, counter, frame_rect, hold, press, tab_to, update

NO_MODIFIER = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def middle(widget, window):
    return widget.mapTo(window, widget.rect().center())


def test_tab_key_shows_which_button_of_the_panel_has_the_focus(window, dark):
    panel = window.panel
    assert frame_rect(window) is None
    button = panel.start_button
    # Its outer line, which is outside of the button.
    line = around(button, window).topLeft() + QPoint(8, 1)
    before = window.grab().toImage().pixelColor(line).lightness()
    tab_to(window, button)
    assert frame_rect(window) == around(button, window)
    # All of it is in the window.
    frame = window.keyboard.frame
    assert frame.visibleRegion().boundingRect() == frame.rect()
    # White in a dark window, and black in a light one.
    after = window.grab().toImage().pixelColor(line).lightness()
    assert after == 255 if dark else after < before - 100


def test_frame_of_the_panel_has_the_accent_in_the_own_look(window, dark):
    button = window.panel.start_button
    tab_to(window, button)

    def line():
        # Its outer line, where it is straight, above the button.
        place = around(button, window).topLeft() + QPoint(button.width() // 2, 1)
        return window.grab().toImage().pixelColor(place).getRgb()[:3]

    before = line()
    frame = window.keyboard.frame
    painted = Painted(frame)
    update()
    painted.area = QRect()
    try:
        # While it is shown. The button is then somewhere else.
        use_style("godraw")
        window.restyle()
        update()
        assert frame_rect(window) == around(button, window)
        # Before the window is drawn for the test, which draws all of it.
        assert painted.area == frame.rect()
        assert line() == OWN_ACCENT[dark].getRgb()[:3]
        painted.area = QRect()
        use_style("windows")
        window.restyle()
        update()
        assert frame_rect(window) == around(button, window)
        assert painted.area == frame.rect()
        assert line() == before != OWN_ACCENT[dark].getRgb()[:3]
    finally:
        use_style("windows")


def test_tab_key_shows_the_focus_wherever_it_stops(window):
    panel = window.panel
    shown = set()
    for _ in range(30):
        press(window, Qt.Key.Key_Tab)
        focused = window.focusWidget()
        assert focused.isVisible()
        # What scrolls takes the arrow keys, and shows no frame.
        if focused is panel.scroll:
            assert frame_rect(window) is None
        else:
            assert frame_rect(window) == around(framed(focused), window)
            shown.add(focused)
    buttons = {panel.start_button, panel.pin_button, panel.menu_button}
    assert buttons | set(panel.step_buttons) <= shown


def test_tab_key_reaches_the_pin_button_before_the_menu_button(window):
    panel = window.panel
    tab_to(window, panel.pin_button)
    assert frame_rect(window) == around(panel.pin_button, window)
    press(window, Qt.Key.Key_Tab)
    assert window.focusWidget() is panel.menu_button
    press(window, Qt.Key.Key_Backtab, SHIFT)
    assert window.focusWidget() is panel.pin_button


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_keys_click_the_pin_button_with_the_focus(window, key):
    panel = window.panel
    tab_to(window, panel.pin_button)
    assert panel.pin_button.isChecked()
    press(window, key)
    assert panel.isHidden() and window.bar.isVisible()
    assert window.size() == BAR_SIZE
    # It keeps the focus, but does not react while it cannot be seen.
    assert window.focusWidget() is panel.pin_button
    clicks = counter(panel.pin_button.clicked)
    for other in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
        press(window, other)
    assert panel.isHidden()
    assert clicks == []


def test_enter_key_clicks_the_button_with_the_focus(window):
    button = window.panel.start_button
    clicks = counter(button.clicked)
    tab_to(window, button)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        press(window, key)
    assert len(clicks) == 2
    assert window.panel.isVisible()


def test_enter_key_does_not_click_a_button_of_the_collapsed_panel(window):
    button = window.panel.start_button
    tab_to(window, button)
    window.toggle()
    update()
    # Nothing else can have the focus, so it stays there.
    assert window.focusWidget() is button
    clicks = counter(button.clicked)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        press(window, key)
    assert clicks == []
    assert window.panel.isHidden()


def test_keyboard_opens_a_recent_record(window):
    panel = window.panel
    panel.set_records([("A", "11-28 18:30", "0:04:58"), ("B", "11-28 16:56", "0:34:37")])
    clicked = counter(panel.record_clicked)
    card = panel.record_cards[1]
    tab_to(window, card)
    assert frame_rect(window) == around(card, window)
    keys = Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space
    for key in keys:
        press(window, key)
    assert clicked == [(1,)] * 3
    # Once, even if a key is held down.
    hold(window, Qt.Key.Key_Space)
    assert len(clicked) == 4
    assert panel.isVisible()
    # Not while it cannot be seen.
    window.toggle()
    update()
    assert window.focusWidget() is card
    for key in keys:
        press(window, key)
    assert len(clicked) == 4


RECENT = [
    ("A", "11-28 18:30", "0:04:58"),
    ("B", "11-28 16:56", "0:34:37"),
    ("C", "11-27 21:02", "1:05:00"),
]


@pytest.mark.parametrize("count", [3, 1, 0])
def test_keyboard_stays_on_recent_records_that_are_shown_again(window, count):
    panel = window.panel
    panel.set_records(RECENT[:2])
    clicked = counter(panel.record_clicked)
    tab_to(window, panel.record_cards[1])
    pinned = panel.pin_button.isChecked()
    # Like after automatic time was saved, with more time.
    panel.set_records([("A", "11-28 18:30", "0:05:58"), *RECENT[1:]][:count])
    if count:
        # The one at the same place, or else the last one. At once, so that
        # the frame does not go away meanwhile.
        card = panel.record_cards[min(1, count - 1)]
        assert window.focusWidget() is card
        update()
        assert frame_rect(window) == around(card, window)
        press(window, Qt.Key.Key_Return)
        assert clicked == [(min(1, count - 1),)]
    else:
        update()
        # Not on a button, which Enter would click.
        assert frame_rect(window) is None
        press(window, Qt.Key.Key_Return)
        assert clicked == []
    assert panel.pin_button.isChecked() == pinned
    assert panel.isVisible()


def test_keyboard_stays_on_another_control_when_records_are_shown_again(window):
    panel = window.panel
    panel.set_records(RECENT[:2])
    clicked = counter(panel.record_clicked)
    button = panel.start_button
    started = counter(button.clicked)
    tab_to(window, button)
    panel.set_records([("A", "11-28 18:30", "0:05:58"), *RECENT[1:]])
    update()
    assert window.focusWidget() is button
    assert frame_rect(window) == around(button, window)
    press(window, Qt.Key.Key_Return)
    assert len(started) == 1
    assert clicked == []


def test_keyboard_stays_on_recent_records_shown_again_while_another_window_is_used(
    window,
):
    panel = window.panel
    panel.set_records(RECENT[:2])
    clicked = counter(panel.record_clicked)
    tab_to(window, panel.record_cards[1])
    other = QWidget()
    try:
        other.show()
        other.activateWindow()
        update()
        assert QApplication.activeWindow() is other
        panel.set_records([("A", "11-28 18:30", "0:05:58"), *RECENT[1:]])
        update()
        # It is not brought to the front, but remembers where the keyboard is.
        assert QApplication.activeWindow() is other
        card = panel.record_cards[1]
        assert window.focusWidget() is card
        window.activateWindow()
        update()
        assert QApplication.activeWindow() is window
        assert frame_rect(window) == around(card, window)
        press(window, Qt.Key.Key_Return)
        assert clicked == [(1,)]
    finally:
        other.close()
        other.deleteLater()


def test_mouse_hides_the_frame_until_the_tab_key_is_used_again(window):
    panel = window.panel
    button = panel.start_button
    tab_to(window, button)
    assert frame_rect(window) == around(button, window)
    # On a button, because a click on the title bar would collapse the panel.
    option = panel.step_buttons[0]
    click_at(window, middle(option, window))
    assert option.isChecked() and panel.isVisible()
    assert frame_rect(window) is None
    press(window, Qt.Key.Key_Tab)
    focused = window.focusWidget()
    assert frame_rect(window) == around(framed(focused), window)


def test_collapsed_window_shows_no_frame(window):
    panel = window.panel
    tab_to(window, panel.start_button)
    window.toggle()
    update()
    assert panel.isHidden() and window.bar.isVisible()
    assert frame_rect(window) is None
    press(window, Qt.Key.Key_Tab)
    assert frame_rect(window) is None
    window.toggle()
    update()
    focused = window.focusWidget()
    assert focused.isVisible()
    assert frame_rect(window) == around(framed(focused), window)


def test_frame_is_gone_while_the_window_is_hidden(window):
    button = window.panel.start_button
    tab_to(window, button)
    window.hide()
    update()
    assert frame_rect(window) is None
    window.show()
    update()
    # Only once it has the keyboard again, which the platform of the tests
    # does not give back to a window that was hidden.
    assert window.focusWidget() is button
    assert frame_rect(window) == (around(button, window) if button.hasFocus() else None)


def test_frame_is_never_out_of_view_in_a_panel_that_scrolls(window):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    update()
    assert panel.scroll.verticalScrollBar().maximum() > 0
    frame = window.keyboard.frame
    last = panel.step_buttons[-1]
    for key, modifier, first in (
        (Qt.Key.Key_Tab, NO_MODIFIER, panel.menu_button),
        (Qt.Key.Key_Backtab, SHIFT, panel.pin_button),
    ):
        # From the header into what scrolls, at either end.
        first.setFocus()
        update()
        seen = []
        for _ in range(30):
            press(window, key, modifier)
            focused = window.focusWidget()
            if focused is not panel.scroll:
                seen.append(focused)
                assert frame_rect(window) == around(framed(focused), window)
                # All of it can be seen, not only the control.
                assert frame.visibleRegion().boundingRect() == frame.rect()
        assert {panel.start_button, panel.menu_button, last} <= set(seen)
        if modifier:
            assert seen[0] is last


def test_frame_is_only_shown_while_the_floating_window_is_used(window):
    button = window.panel.start_button
    tab_to(window, button)
    other = QWidget()
    other.show()
    other.activateWindow()
    update()
    assert QApplication.activeWindow() is other
    # The window stays on top of the other one, which has the keyboard now.
    assert window.focusWidget() is button and button.isVisible()
    assert frame_rect(window) is None
    window.activateWindow()
    update()
    assert QApplication.focusWidget() is button
    assert frame_rect(window) == around(button, window)
    other.close()


def test_using_the_window_again_does_not_scroll_the_panel(window):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    update()
    bar = panel.scroll.verticalScrollBar()
    first, last = panel.start_button, panel.step_buttons[-1]
    for focused, aimed in ((first, last), (last, first)):
        # It may already have the focus, without the keyboard.
        press(window, Qt.Key.Key_Tab)
        tab_to(window, focused)
        assert frame_rect(window) == around(focused, window)
        other = QWidget()
        other.show()
        other.activateWindow()
        update()
        assert QApplication.activeWindow() is other
        # The wheel also scrolls a window that is not used: to the other
        # button, and away from the one with the focus.
        view = panel.scroll.viewport()
        bar.setValue(bar.value() + aimed.mapTo(view, QPoint()).y() - 60)
        update()
        value = bar.value()
        assert view.rect().contains(QRect(aimed.mapTo(view, QPoint()), aimed.size()))
        assert not view.rect().intersects(QRect(focused.mapTo(view, QPoint()), focused.size()))
        place = middle(aimed, window)
        # A click first makes the window the one that is used.
        clicks = counter(aimed.clicked)
        window.activateWindow()
        update()
        assert QApplication.activeWindow() is window
        assert bar.value() == value
        click_at(window, place)
        assert len(clicks) == 1
        assert bar.value() == value
        assert frame_rect(window) is None
        other.close()


def test_focus_that_the_app_moved_meanwhile_does_not_scroll_the_panel(window):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    update()
    bar = panel.scroll.verticalScrollBar()
    view = panel.scroll.viewport()
    first, last = panel.start_button, panel.step_buttons[-1]
    press(window, Qt.Key.Key_Tab)
    tab_to(window, first)
    other = QWidget()
    other.show()
    other.activateWindow()
    update()
    value = bar.value()
    assert view.rect().contains(QRect(first.mapTo(view, QPoint()), first.size()))
    assert not view.rect().intersects(QRect(last.mapTo(view, QPoint()), last.size()))
    # For example because the button with the focus is not shown any more.
    last.setFocus()
    update()
    assert QApplication.activeWindow() is other and window.focusWidget() is last
    clicks = counter(first.clicked)
    place = middle(first, window)
    window.activateWindow()
    update()
    assert QApplication.focusWidget() is last
    assert bar.value() == value
    click_at(window, place)
    assert len(clicks) == 1
    assert bar.value() == value
    other.close()
