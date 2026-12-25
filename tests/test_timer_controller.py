import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QDateTime, QEvent, QPoint, QRect, QSize, Qt, QTime
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget
from shiboken6 import isValid
from helpers import click_at, send_mouse, wait_for_new_click
from sessions import Clock, FlakyStore, disk, per_label, recorded, total

from godraw.clicks import CLICK_MARGIN
from godraw.file_lock import AlreadyLockedError
from godraw.floating_window import BAR_SIZE, PANEL_MIN_SIZE, PANEL_SIZE
from godraw.options import Options, load_options
from godraw.options_page import OptionsPage
from godraw.record_popup import RecordPopup, place_beside
from godraw.record_text import day_text, times_text
from godraw.records import (
    RecordChangedError,
    RecordConflictError,
    RecordStore,
    Source,
)
from godraw.records_page import RecordsPage
from godraw.sections import SECTIONS, Sections
from godraw.session import (
    MAX_UNSAVED,
    SAVE_EVERY,
    AutoRecorder,
    Session,
    UnsavedSessionError,
)
from godraw.settings import Settings
from godraw.icons import LookIcon
from godraw.strings import STRINGS
from godraw.texts import STATES, ZERO_WIDTH_SPACE, Rotation, Texts, breakable
from godraw.theme import ERROR_TEXT, apply_color_scheme, use_style
from godraw.timer import CHOICE_MS, UNDO_MS
from godraw.totals import RETRY_MS
from godraw.views import format_minutes
from godraw.timer_controller import (
    OPEN_ERRORS,
    TimerController,
    error_text,
    format_time,
    open_session,
)

SECOND = 1000
MINUTE = 60 * SECOND
CATEGORIES = STRINGS["picker.categories"]
STEPS = STRINGS["picker.steps"]
NO_MINUTES = STRINGS["stats.minutes"].format(minutes=0)
TODAY = STRINGS["bar.today"].format(time=NO_MINUTES)
# What is between the parts of the text of the bar: as wide as the dot with
# its spaces was, so that as much fits as before.
GAP = "   "
AUTO_TODAY = STRINGS["bar.auto"].format(time=NO_MINUTES)
MANUAL_TODAY = STRINGS["bar.manual"].format(time=NO_MINUTES)
# What select() selects.
SELECTED = [[CATEGORIES[0]], [STEPS[1]]]
DEFAULT = load_options(None)
# Of the own steps of "C", only "x" is also a common step.
CUSTOM = Options({"A": None, "B": None, "C": ["z", "x"], "D": []}, ["x", "y"])


@pytest.fixture
def path(tmp_path):
    return tmp_path / "records.db"


@pytest.fixture
def store(path):
    store = FlakyStore(path)
    yield store
    store.close()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def user():
    """What the user is doing."""
    return SimpleNamespace(drawing=False)


@pytest.fixture
def make_controller(window, store, clock, user):
    controllers = []

    def make(options=DEFAULT):
        session = Session(store, clock, lambda: user.drawing)
        controller = TimerController(session, window, options)
        controllers.append(controller)
        return controller

    yield make
    for controller in controllers:
        controller.close()


@pytest.fixture
def controller(make_controller):
    return make_controller()


@pytest.fixture
def panel(window, controller):
    return window.panel


@pytest.fixture
def saves(store, monkeypatch):
    """List all saves. The time passes whenever the clock is read.

    So even the shortest time with another label is saved.
    """

    def read(self):
        self.run(1)
        return real_read(self)

    def save(*args):
        saves.append(args)
        real_save(*args)

    saves = []
    real_read, real_save = Clock.__call__, store.save_unfinished
    monkeypatch.setattr(Clock, "__call__", read)
    monkeypatch.setattr(store, "save_unfinished", save)
    return saves


def rows(panel):
    return panel.category_buttons, panel.step_buttons


def names(panel):
    return [[button.text() for button in buttons] for buttons in rows(panel)]


def pick(panel, *label):
    """Click the option of each row, unless it is empty."""
    for row, name in enumerate(label):
        if name:
            rows(panel)[row][names(panel)[row].index(name)].click()


def selected(panel):
    """Return the selected options of both rows."""
    return [
        [button.text() for button in buttons if button.isChecked()]
        for buttons in rows(panel)
    ]


def select(panel):
    panel.category_buttons[0].click()
    panel.step_buttons[1].click()
    assert selected(panel) == SELECTED


def times(window):
    return {window.panel.time.text(), window.bar.time.text()}


@pytest.mark.parametrize(
    ("ms", "text"),
    [
        (0, "0:00:00"),
        (999, "0:00:00"),
        (59 * SECOND, "0:00:59"),
        (61 * MINUTE + SECOND, "1:01:01"),
        (100 * 60 * MINUTE, "100:00:00"),
    ],
)
def test_time_is_formatted(ms, text):
    assert format_time(ms) == text


def test_buttons_start_pause_resume_and_finish(window, panel, path, clock):
    assert panel.start_button.text() == STRINGS["timer.start"]
    assert panel.status.text() == ""
    panel.start_button.click()
    assert panel.start_button.text() == STRINGS["timer.pause"]
    assert panel.status.text() == STRINGS["timer.running"]
    clock.run(MINUTE)
    panel.start_button.click()
    assert panel.start_button.text() == STRINGS["timer.resume"]
    assert panel.status.text() == STRINGS["timer.paused"]
    assert times(window) == {"0:01:00"}
    assert total(disk(path)[1]) == MINUTE
    clock.run(MINUTE)
    panel.start_button.click()
    clock.run(SECOND)
    panel.finish_button.click()
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:01")
    assert times(window) == {"0:00:00"}
    records, unfinished = disk(path)
    assert [duration for _, _, duration, *_ in records] == [MINUTE + SECOND]
    assert unfinished == []

    # Messages are only shown until the next action.
    panel.start_button.click()
    assert panel.status.text() == STRINGS["timer.running"]


def test_button_that_starts_has_the_icon_of_what_a_click_does(panel, clock):
    def shown():
        icon = panel.start_button._icon
        # One that follows the look.
        assert isinstance(icon, LookIcon)
        return icon.name

    assert shown() == "PLAY"
    panel.start_button.click()
    assert shown() == "PAUSE"
    clock.run(MINUTE)
    panel.start_button.click()
    assert shown() == "PLAY"
    panel.start_button.click()
    assert shown() == "PAUSE"
    panel.finish_button.click()
    assert shown() == "PLAY"


def test_others_are_told_after_the_records_were_written(
    panel, controller, store, clock, user
):
    # What is saved when they are told.
    told = []
    controller.records_changed.connect(lambda: told.append(store.load_records()))
    run(controller, clock, 3)
    assert told == []
    panel.start_button.click()
    run(controller, clock, 1)
    panel.finish_button.click()
    (finished,) = store.load_records()
    assert told[-1] == [finished]
    assert finished.source == Source.MANUAL
    # Not again while nothing is written.
    count = len(told)
    run(controller, clock, 3)
    panel.finish_button.click()
    assert len(told) == count

    # Automatic time is saved again and again.
    user.drawing = True
    run(controller, clock, SAVE_EVERY)
    first = told[-1]
    assert [found.source for found in first] == [Source.AUTO, Source.MANUAL]
    run(controller, clock, SAVE_EVERY)
    assert told[-1][0].duration_ms > first[0].duration_ms
    assert told[-1][1:] == [finished]
    # And removed when it is reset.
    panel.auto_reset_button.click()
    assert told[-1] == [finished]
    count = len(told)
    panel.auto_undo_button.click()
    assert len(told) == count + 1
    assert len(told[-1]) == 2


def test_closed_file_is_not_asked_whether_it_changed(panel, controller, store, clock):
    panel.start_button.click()
    clock.run(SECOND)
    told = []
    controller.records_changed.connect(lambda: told.append(True))
    # This saves the time, but nobody can read the records any more.
    assert controller.close() == ""
    with pytest.raises(sqlite3.ProgrammingError):
        store.changes
    controller.set_options(CUSTOM)
    controller.set_timing(True, False, 5)
    assert told == []


def cards(panel):
    """Return the texts of the latest records, from top to bottom."""
    QApplication.processEvents()
    shown = sorted(panel.record_cards, key=lambda card: card.y())
    assert panel.empty_state.isVisible() == (not shown)
    return [
        (card.title.text(), card.when.text(), card.duration.text()) for card in shown
    ]


def when(start, end, source=Source.MANUAL):
    """Return the small text for a record with these times of the clock."""
    first, last = (datetime.fromtimestamp(ms / 1000) for ms in (start, end))
    kind = STRINGS[f"records.{source.value}"]
    return f"{first.month}月{first.day}日 {first:%H:%M} – {last:%H:%M} · {kind}"


def test_latest_records_are_listed_in_the_panel(panel, controller, store, clock):
    assert cards(panel) == []
    texts = [label.text() for label in panel.empty_state.findChildren(QLabel)]
    assert texts == [STRINGS["records.empty"]] == ["无记录"]

    expected = []
    for number, minutes in enumerate((1, 75, 2, 3)):
        if number == 1:
            select(panel)
        start = clock.wall
        panel.start_button.click()
        clock.run(minutes * MINUTE + 5 * SECOND)
        panel.finish_button.click()
        title = STRINGS["records.nothing"]
        if number == 1:
            title = f"{SELECTED[0][0]} · {SELECTED[1][0]}"
        time = format_time(minutes * MINUTE + 5 * SECOND)
        expected.insert(0, (title, when(start, clock.wall), time))
        # Only the latest, with the latest first.
        assert cards(panel) == expected[:3]
        clock.run(10 * MINUTE)
    assert [card[2] for card in cards(panel)] == ["0:03:05", "0:02:05", "1:15:05"]
    assert len(store.load_records()) == 4


def damage(path, change):
    """Change the records as only another program could."""
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute(f"UPDATE records SET {change}")
    connection.commit()
    connection.close()


def test_card_shows_the_time_that_was_recorded_and_not_from_start_to_end(
    panel, controller, clock
):
    start = clock.wall
    panel.start_button.click()
    clock.run(MINUTE)
    panel.start_button.click()
    # Paused.
    clock.run(5 * MINUTE)
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    assert clock.wall - start == 7 * MINUTE
    nothing = STRINGS["records.nothing"]
    assert cards(panel) == [(nothing, when(start, clock.wall), "0:02:00")]


def test_texts_of_a_damaged_file_are_listed_as_they_are(
    window, store, path, clock, make_controller
):
    segment = (clock.wall, clock.wall + SECOND, "<b>A</b>", "<i>x</i>")
    store.add_session(Source.AUTO, [segment])
    damage(path, "day = '<b>day</b><img src=x height=120>'")
    make_controller()
    ((title, small, time),) = cards(window.panel)
    assert title == "<b>A</b> · <i>x</i>"
    assert small.startswith("<b>day</b><img src=x height=120> ")
    assert time == "0:00:01"
    (card,) = window.panel.record_cards
    for label in card.findChildren(QLabel):
        assert label.textFormat() == Qt.TextFormat.PlainText
    assert len(card.findChildren(QLabel)) == 3


def test_record_that_cannot_be_read_does_not_stop_anything_else(
    panel, controller, store, path, clock
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    (old,) = cards(panel)
    damage(path, "source = 'other'")
    panel.start_button.click()
    run(controller, clock, 60)
    assert panel.time.text() == "0:01:00"
    panel.finish_button.click()
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:00")
    assert panel.time.text() == "0:00:00"
    assert cards(panel) == [old]


def test_records_from_before_are_listed_at_once(window, store, clock, make_controller):
    start = clock.wall
    for number in range(4):
        segment = (start + number * MINUTE, start + number * MINUTE + SECOND, "A", "")
        store.add_session(Source.AUTO, [segment])
    make_controller()
    assert [card[0] for card in cards(window.panel)] == ["A"] * 3
    latest = start + 3 * MINUTE
    small = when(latest, latest + SECOND, Source.AUTO)
    assert cards(window.panel)[0] == ("A", small, "0:00:01")


def test_automatic_time_is_listed_as_often_as_it_is_saved(
    panel, controller, clock, user
):
    user.drawing = True
    start = clock.wall + SECOND
    run(controller, clock, SAVE_EVERY)
    (first,) = cards(panel)
    assert first[0] == STRINGS["records.nothing"]
    assert first[1] == when(start, clock.wall, Source.AUTO)
    run(controller, clock, SAVE_EVERY)
    (second,) = cards(panel)
    assert second[1] == when(start, clock.wall, Source.AUTO)
    assert second[2] > first[2]
    # Removed with a reset, and back when that is undone.
    panel.auto_reset_button.click()
    assert cards(panel) == []
    panel.auto_undo_button.click()
    assert cards(panel) == [second]


def test_cards_stay_while_the_latest_records_are_the_same(
    panel, controller, store, clock
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    shown = list(panel.record_cards)
    assert len(shown) == 1
    # Unfinished time is written meanwhile, but no record.
    before = store.changes
    panel.start_button.click()
    run(controller, clock, 3 * SAVE_EVERY)
    assert store.changes != before
    assert panel.record_cards == shown
    panel.finish_button.click()
    assert len(panel.record_cards) == 2
    assert shown[0] not in panel.record_cards


def test_recent_record_is_the_one_on_the_card(panel, controller, store, clock):
    assert controller.recent_record(0) is None
    for minutes in (1, 2, 3, 4):
        panel.start_button.click()
        clock.run(minutes * MINUTE)
        panel.finish_button.click()
    latest = store.load_records(3)
    assert len(panel.record_cards) == 3
    assert [controller.recent_record(index) for index in range(3)] == latest
    assert controller.recent_record(3) is None
    assert controller.recent_record(-1) is None
    # Saved again as another record that looks the same, so the cards stay.
    shown = list(panel.record_cards)
    first = latest[0]
    store.delete_record(first)
    again = store.add_record(first.category, first.step, first.started_at, first.duration_ms)
    assert again != first
    controller.tick()
    assert panel.record_cards == shown
    assert controller.recent_record(0) == again
    assert controller.recent_record(1) == latest[1]


def finish_records(panel, clock, count):
    """Time and finish this many records, the latest with the most minutes."""
    for minutes in range(1, count + 1):
        panel.start_button.click()
        clock.run(minutes * MINUTE)
        panel.finish_button.click()
    QApplication.processEvents()


def shown_popups():
    return [
        widget
        for widget in QApplication.topLevelWidgets()
        if isinstance(widget, RecordPopup) and widget.isVisible()
    ]


@pytest.fixture
def kept(window, monkeypatch):
    """List what the floating window is told about staying expanded."""
    kept = []
    keep = window.keep_expanded

    def spy(keep_it):
        kept.append(keep_it)
        keep(keep_it)

    monkeypatch.setattr(window, "keep_expanded", spy)
    return kept


def test_clicking_a_recent_record_opens_its_editor_beside_the_window(
    window, panel, controller, clock, kept, set_accent
):
    set_accent("#40a060")
    finish_records(panel, clock, 3)
    card = panel.record_cards[1]
    card.click()
    popup = controller.popup
    assert shown_popups() == [popup]
    assert popup.record is controller.recent_record(1)
    assert popup.editor.record is popup.record
    assert popup.editor.delete_button is not None
    beside = place_beside(
        window.geometry(),
        QRect(card.mapToGlobal(QPoint()), card.size()),
        popup.size(),
        window.screen().availableGeometry(),
    )
    assert popup.pos() == beside
    image = popup.editor.save_button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == "#40a060"
    assert kept == [True]
    QApplication.processEvents()
    assert popup.isActiveWindow()


def test_clicking_another_record_closes_the_open_editor_first(
    panel, controller, clock, kept
):
    finish_records(panel, clock, 3)
    panel.record_cards[0].click()
    first = controller.popup
    closed = []
    first.closed.connect(lambda: closed.append(first))
    panel.record_cards[2].click()
    assert closed == [first]
    assert shown_popups() == [controller.popup]
    assert controller.popup.record is controller.recent_record(2)
    assert kept == [True, False, True]
    # A place without a card only closes it.
    panel.record_clicked.emit(3)
    assert controller.popup is None
    assert shown_popups() == []
    assert kept == [True, False, True, False]


def test_a_second_click_on_the_same_record_keeps_its_editor(
    window, panel, controller, clock, kept, monkeypatch
):
    """Like a double click, which clicks the card twice."""
    finish_records(panel, clock, 2)
    panel.record_clicked.emit(0)
    panel.record_clicked.emit(0)
    popup = controller.popup
    assert shown_popups() == [popup]
    # What was changed there stays.
    popup.editor.category_buttons[0].click()
    # On the screen, a press on the card activates the window first.
    card = panel.record_cards[0]
    on_card = card.mapToGlobal(card.rect().center())
    monkeypatch.setattr(RecordPopup, "cursor_position", lambda self: on_card)
    QApplication.processEvents()
    window.activateWindow()
    QApplication.processEvents()
    send_mouse(card, QEvent.Type.MouseButtonPress, on_card)
    send_mouse(card, QEvent.Type.MouseButtonRelease, on_card)
    QApplication.processEvents()
    assert controller.popup is popup
    assert shown_popups() == [popup]
    assert popup.isActiveWindow()
    assert popup.editor.choice[0] == CATEGORIES[0]
    assert kept == [True]


def test_a_second_click_keeps_the_editor_of_a_record_that_was_saved_again(
    window, store, clock, make_controller, kept
):
    """Like the record of automatic timing, which has more time each time it
    is saved, and can get another number."""
    segment = (clock.wall, clock.wall + MINUTE, "A", "")
    store.add_session(Source.AUTO, [segment], session_id="s")
    # An earlier one, so that saving the other again gives it a new number.
    earlier = (clock.wall - 10 * MINUTE, clock.wall - 9 * MINUTE, "", "")
    store.add_session(Source.AUTO, [earlier])
    controller = make_controller()
    panel = window.panel
    panel.record_clicked.emit(0)
    popup = controller.popup
    read = popup.record
    popup.editor.category_buttons[1].click()
    shown = list(panel.record_cards)
    longer = (clock.wall, clock.wall + 2 * MINUTE, "A", "")
    store.add_session(Source.AUTO, [longer], session_id="s")
    controller.tick()
    again = controller.recent_record(0)
    assert again[1:6] == read[1:6]
    assert again.id != read.id
    assert again.duration_ms == 2 * MINUTE != read.duration_ms
    # The card shows the longer time.
    assert panel.record_cards[0] not in shown
    panel.record_clicked.emit(0)
    assert controller.popup is popup
    assert shown_popups() == [popup]
    assert popup.editor.choice[0] == CATEGORIES[1]
    assert kept == [True]


@pytest.mark.parametrize("how", ["escape", "cancel", "click outside", "other window"])
def test_closed_editor_lets_the_panel_collapse_again(
    window, panel, controller, clock, kept, monkeypatch, how
):
    # Not on the card, which would wait for the click.
    monkeypatch.setattr(
        RecordPopup, "cursor_position", lambda self: window.geometry().topLeft()
    )
    finish_records(panel, clock, 2)
    panel.record_cards[1].click()
    popup = controller.popup
    QApplication.processEvents()
    if how == "escape":
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    elif how == "cancel":
        popup.editor.cancel_button.click()
    elif how == "click outside":
        window.activateWindow()
    else:
        # Like the main window: it keeps the keyboard.
        other = QWidget()
        other.show()
        other.activateWindow()
    QApplication.processEvents()
    assert controller.popup is None
    assert shown_popups() == []
    assert kept == [True, False]
    if how == "other window":
        assert QApplication.activeWindow() is other
        assert not window.isActiveWindow()
        other.close()
        other.deleteLater()
        return
    assert window.isActiveWindow()
    if how != "click outside":
        # The keyboard goes back to the card, like in the main window.
        assert QApplication.focusWidget() is panel.record_cards[1]


@pytest.fixture
def elsewhere(window, monkeypatch):
    """The pointer is not on a card, so losing the activation closes the
    editor beside the window."""
    monkeypatch.setattr(
        RecordPopup, "cursor_position", lambda self: window.geometry().topLeft()
    )


@pytest.fixture
def failing(controller, monkeypatch):
    """Let the session raise the errors in these lists before it changes or
    deletes a record."""
    errors = {"edit_record": [], "delete_record": []}
    session = controller._session
    for name in errors:

        def fail(*args, name=name, real=getattr(session, name)):
            if errors[name]:
                raise errors[name].pop(0)
            real(*args)

        monkeypatch.setattr(session, name, fail)
    return errors


def problem_of(popup):
    """Return the title and hint that the editor of the popup says, if any."""
    label = popup.editor.problem
    if label.isHidden():
        return None
    assert (label.lightColor, label.darkColor) == ERROR_TEXT
    # All of it can be seen.
    place = QRect(label.mapTo(popup, QPoint()), label.size())
    assert popup.rect().contains(place)
    assert popup.screen().availableGeometry().contains(popup.geometry())
    return tuple(label.text().split("\n"))


def question_of(popup):
    """Return the question that is shown above the popup."""
    QApplication.processEvents()
    (box,) = [box for box in popup.findChildren(QMessageBox) if box.isVisible()]
    return box


def confirm(box):
    (button,) = [b for b in box.buttons() if b is not box.escapeButton()]
    button.click()
    QApplication.processEvents()


def test_saving_in_the_popup_changes_the_record_and_closes_it(
    window, panel, controller, store, clock, kept, elsewhere
):
    finish_records(panel, clock, 3)
    latest, middle, first = store.load_records()
    told = []
    controller.records_changed.connect(lambda: told.append(store.load_records()))
    panel.record_cards[1].click()
    # It takes the keyboard.
    QApplication.processEvents()
    editor = controller.popup.editor
    editor.category_buttons[1].click()
    editor.step_buttons[0].click()
    editor.start_field.setTime(QTime(9, 0))
    editor.duration_field.setTime(QTime(0, 30))
    editor.save_button.click()
    assert controller.popup is None
    assert shown_popups() == []
    assert kept == [True, False]
    records = store.load_records()
    (changed,) = [record for record in records if record.category]
    label = CATEGORIES[1], STEPS[0]
    assert changed[1:5] == (middle.session_id, Source.MANUAL, *label)
    assert changed.started_at == at_time_of_day(middle.started_at, 9, 0)
    assert changed.duration_ms == 30 * MINUTE
    assert {record for record in records if not record.category} == {latest, first}
    # The cards and the others know at once, without waiting for a tick.
    assert told[-1] == records
    assert " · ".join(label) in [card[0] for card in cards(panel)]
    # The keyboard goes back to the card, like after cancelling.
    assert window.isActiveWindow()
    assert QApplication.focusWidget() is panel.record_cards[1]


def test_saving_a_time_that_ends_after_midnight_in_the_popup_adds_a_record(
    window, panel, controller, store, clock, kept, elsewhere
):
    finish_records(panel, clock, 3)
    latest, middle, first = store.load_records()
    panel.record_cards[1].click()
    QApplication.processEvents()
    editor = controller.popup.editor
    editor.category_buttons[1].click()
    editor.start_field.setTime(QTime(23, 50))
    editor.duration_field.setTime(QTime(0, 30))
    editor.save_button.click()
    assert controller.popup is None
    assert shown_popups() == []
    records = store.load_records()
    changed = sorted((r for r in records if r.category), key=lambda r: r.started_at)
    start = at_time_of_day(middle.started_at, 23, 50)
    midnight = start + 10 * MINUTE
    label = middle.session_id, Source.MANUAL, CATEGORIES[1], ""
    assert [record[1:5] for record in changed] == [label, label]
    assert [record[6:] for record in changed] == [
        (start, midnight, 10 * MINUTE),
        (midnight, midnight + 20 * MINUTE, 20 * MINUTE),
    ]
    assert changed[0].id == middle.id
    assert {record for record in records if not record.category} == {latest, first}
    # Both are the latest records now.
    assert [card[0] for card in cards(panel)][:2] == [CATEGORIES[1]] * 2


def test_popup_finds_its_record_again_after_it_was_saved_again(
    window, store, clock, make_controller, kept, elsewhere, monkeypatch
):
    segment = (clock.wall, clock.wall + MINUTE, "A", "")
    store.add_session(Source.AUTO, [segment], session_id="s")
    # An earlier one, so that saving the other again gives it a new number.
    earlier = (clock.wall - 10 * MINUTE, clock.wall - 9 * MINUTE, "", "")
    store.add_session(Source.AUTO, [earlier])
    # A later one, so that it is not found among the latest record alone.
    later = store.add_record("", "", clock.wall + 10 * MINUTE, MINUTE)
    controller = make_controller()
    window.panel.record_cards[1].click()
    popup = controller.popup
    read = popup.record
    # Its session was saved again, with more time and another number.
    longer = (clock.wall, clock.wall + 2 * MINUTE, "A", "")
    store.add_session(Source.AUTO, [longer], session_id="s")
    assert store.load_records(1) == [later]
    _, again, other = store.load_records()
    assert again.id != read.id
    assert again[1:6] == read[1:6]
    tried = []
    edit = controller.edit_record

    def spy(record, *given):
        tried.append(record)
        edit(record, *given)

    monkeypatch.setattr(controller, "edit_record", spy)
    popup.editor.category_buttons[1].click()
    popup.editor.save_button.click()
    assert tried == [read, again]
    _, saved, kept_as_it_was = store.load_records()
    assert (saved.category, saved.duration_ms) == (CATEGORIES[1], 2 * MINUTE)
    assert kept_as_it_was == other
    assert controller.popup is None
    assert kept == [True, False]


def test_popup_tries_again_with_the_record_that_it_found(
    window, store, clock, make_controller, kept, elsewhere, monkeypatch
):
    segment = (clock.wall, clock.wall + MINUTE, "A", "")
    store.add_session(Source.AUTO, [segment], session_id="s")
    earlier = (clock.wall - 10 * MINUTE, clock.wall - 9 * MINUTE, "", "")
    store.add_session(Source.AUTO, [earlier])
    controller = make_controller()
    window.panel.record_cards[0].click()
    popup = controller.popup
    read = popup.record
    longer = (clock.wall, clock.wall + 2 * MINUTE, "A", "")
    store.add_session(Source.AUTO, [longer], session_id="s")
    again, _ = store.load_records()
    tried = []
    edit = controller.edit_record

    def spy(record, *given):
        tried.append(record)
        # It is found again, but cannot be saved like that.
        if len(tried) == 2:
            raise RecordConflictError("same texts that day")
        edit(record, *given)

    monkeypatch.setattr(controller, "edit_record", spy)
    popup.editor.save_button.click()
    assert tried == [read, again]
    assert problem_of(popup)[0] == STRINGS["records.conflict"]
    # The editor says when it ends now.
    editor = popup.editor
    editor.category_buttons[1].click()
    end = QDateTime.fromMSecsSinceEpoch(again.ended_at).toString("HH:mm")
    assert end != QDateTime.fromMSecsSinceEpoch(read.ended_at).toString("HH:mm")
    assert editor.end.text() == STRINGS["records.end"].format(time=end)
    # Trying again starts with it.
    editor.save_button.click()
    assert tried == [read, again, again]
    assert controller.popup is None
    assert store.load_records()[0].category == CATEGORIES[1]


SAVE_PROBLEMS = {
    "conflict": [RecordConflictError("same texts that day")],
    "invalid": [ValueError("not valid")],
    "unsaved": [UnsavedSessionError("not saved yet")],
    "not_saved": [sqlite3.OperationalError("database is locked")],
    # It is tried again with the record as it is now.
    "changed": [RecordChangedError("gone"), RecordChangedError("gone")],
}


@pytest.mark.parametrize("problem", list(SAVE_PROBLEMS))
def test_popup_says_why_it_did_not_save(
    window, panel, controller, store, clock, kept, elsewhere, failing, problem
):
    finish_records(panel, clock, 2)
    before = store.load_records()
    panel.record_cards[0].click()
    popup = controller.popup
    closed = []
    popup.closed.connect(lambda: closed.append(True))
    popup.editor.category_buttons[1].click()
    failing["edit_record"] += SAVE_PROBLEMS[problem]
    popup.editor.save_button.click()
    QApplication.processEvents()
    assert failing["edit_record"] == []
    # It stays open, with what was chosen, and says why in the editor.
    assert controller.popup is popup
    assert shown_popups() == [popup]
    assert popup.isActiveWindow()
    assert closed == []
    assert kept == [True]
    # Some problems have no title.
    texts = STRINGS.get(f"records.{problem}"), STRINGS[f"records.{problem}_hint"]
    assert problem_of(popup) == tuple(filter(None, texts))
    assert popup.editor.choice[0] == CATEGORIES[1]
    assert store.load_records() == before
    # Trying again works then, and closes it.
    popup.editor.save_button.click()
    assert controller.popup is None
    assert closed == [True]
    assert kept == [True, False]
    assert store.load_records()[0].category == CATEGORIES[1]


def test_deleting_in_the_popup_asks_first(
    window, panel, controller, store, clock, kept, elsewhere
):
    finish_records(panel, clock, 2)
    latest, first = store.load_records()
    panel.record_cards[0].click()
    popup = controller.popup
    popup.editor.delete_button.click()
    box = question_of(popup)
    # Like the page of records.
    assert box.parentWidget() is popup
    assert box.text() == STRINGS["records.delete_title"] == "删除这条记录？"
    nothing = STRINGS["records.nothing"]
    assert box.informativeText() == (
        f"{day_text(latest.day)} {times_text(latest)}\n"
        f"{nothing} · 手动 · 0:02:00\n\n删除后无法撤销。"
    )
    assert [button.text() for button in box.buttons()] == ["删除", "取消"]
    assert box.defaultButton() is box.escapeButton()
    # It is above the popup, which stays open meanwhile.
    assert QApplication.activeWindow() is box
    assert controller.popup is popup and popup.isVisible()
    assert kept == [True]
    assert store.load_records() == [latest, first]
    # Cancelling keeps the record and the popup, which takes the keyboard back.
    box.escapeButton().click()
    QApplication.processEvents()
    assert controller.popup is popup and popup.isActiveWindow()
    assert popup.isAncestorOf(QApplication.focusWidget())
    assert kept == [True]
    assert store.load_records() == [latest, first]
    # Confirming deletes it, and closes the popup.
    popup.editor.delete_button.click()
    confirm(question_of(popup))
    assert store.load_records() == [first]
    assert controller.popup is None
    assert shown_popups() == []
    assert kept == [True, False]
    # The panel shows it at once.
    assert len(cards(panel)) == 1
    # The keyboard goes back to the card, like after cancelling.
    assert window.isActiveWindow()
    assert QApplication.focusWidget() is panel.record_cards[0]


def test_question_in_the_popup_says_that_automatic_timing_ends(
    window, panel, controller, clock, user, path, kept, elsewhere
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    panel.record_cards[0].click()
    popup = controller.popup
    popup.editor.delete_button.click()
    box = question_of(popup)
    assert box.informativeText().endswith(
        "\n\n该记录为进行中的自动计时，计时将被截断。删除后无法撤销。"
    )
    confirm(box)
    assert recorded(path) == {}
    assert controller.popup is None
    assert kept == [True, False]


DELETE_PROBLEMS = {
    "delete_unsaved": [UnsavedSessionError("not saved yet")],
    "delete_not_saved": [PermissionError("denied")],
    # It is tried again with the record as it is now.
    "delete_changed": [RecordChangedError("gone"), RecordChangedError("gone")],
}


@pytest.mark.parametrize("problem", list(DELETE_PROBLEMS))
def test_popup_says_why_it_did_not_delete(
    window, panel, controller, store, clock, kept, elsewhere, failing, problem
):
    finish_records(panel, clock, 2)
    latest, first = store.load_records()
    panel.record_cards[0].click()
    popup = controller.popup
    failing["delete_record"] += DELETE_PROBLEMS[problem]
    popup.editor.delete_button.click()
    confirm(question_of(popup))
    assert failing["delete_record"] == []
    # It stays open, and says why in the editor.
    assert controller.popup is popup
    assert shown_popups() == [popup]
    assert kept == [True]
    # Some problems have no title.
    texts = STRINGS.get(f"records.{problem}"), STRINGS[f"records.{problem}_hint"]
    assert problem_of(popup) == tuple(filter(None, texts))
    assert store.load_records() == [latest, first]
    # It takes the keyboard back after the question.
    assert popup.isActiveWindow()
    # Trying again works then, and closes it.
    popup.editor.delete_button.click()
    confirm(question_of(popup))
    assert store.load_records() == [first]
    assert controller.popup is None
    assert kept == [True, False]
    assert window.isActiveWindow()
    assert QApplication.focusWidget() is panel.record_cards[0]


@pytest.mark.parametrize("how", ["collapsed", "hidden", "records closed"])
def test_editor_closes_with_the_panel_and_the_records(
    window, panel, controller, clock, kept, how
):
    finish_records(panel, clock, 1)
    panel.record_cards[0].click()
    if how == "collapsed":
        window.toggle()
    elif how == "hidden":
        window.hide()
    else:
        controller.close()
    assert controller.popup is None
    assert shown_popups() == []
    assert kept == [True, False]


@pytest.mark.parametrize(
    "error", [sqlite3.OperationalError("database is locked"), PermissionError()]
)
def test_latest_records_are_read_again_until_it_works(
    panel, controller, store, clock, monkeypatch, error
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    (old,) = cards(panel)
    told = []
    controller.records_changed.connect(lambda: told.append(True))

    def fail(limit=None):
        reads.append(limit)
        raise error

    reads = []
    with monkeypatch.context() as patch:
        patch.setattr(store, "load_records", fail)
        panel.start_button.click()
        clock.run(MINUTE)
        panel.finish_button.click()
        # What was read before stays.
        assert cards(panel) == [old]
        assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:00")
        assert reads == [3]
        # With every check, and the others are told again too.
        run(controller, clock, 2)
        assert reads == [3] * 3
        assert len(told) == 3
        assert cards(panel) == [old]
    run(controller, clock, 1)
    assert len(cards(panel)) == 2
    assert cards(panel)[1] == old
    # And not again once it worked.
    count = len(told)
    run(controller, clock, 3)
    assert len(told) == count


def test_other_errors_of_reading_are_not_hidden(
    panel, controller, store, clock, monkeypatch
):
    def fail(limit=None):
        raise ZeroDivisionError

    monkeypatch.setattr(store, "load_records", fail)
    segment = (clock.wall, clock.wall + SECOND, "", "")
    store.add_session(Source.AUTO, [segment])
    with pytest.raises(ZeroDivisionError):
        controller.tick()


def test_every_finished_time_gets_its_own_record(panel, path, clock):
    for duration in (MINUTE, SECOND):
        panel.start_button.click()
        clock.run(duration)
        panel.finish_button.click()
    assert [duration for _, _, duration, *_ in disk(path)[0]] == [MINUTE, SECOND]


def test_time_is_shown_and_saved_in_every_window_state(
    window, controller, path, clock
):
    window.panel.start_button.click()
    for second in range(1, 2 * SAVE_EVERY + 1):
        clock.run(SECOND)
        window.toggle()
        controller.tick()
        assert times(window) == {format_time(second * SECOND)}
    assert total(disk(path)[1]) == 2 * SAVE_EVERY * SECOND


def test_ticks_come_about_every_second_until_closed(panel, controller, clock):
    timer = controller.tick_timer
    assert (timer.interval(), timer.isActive()) == (SECOND, True)
    panel.start_button.click()
    clock.run(SECOND)
    QTest.qWait(1200)
    assert panel.time.text() == "0:00:01"
    controller.close()
    assert not timer.isActive()


@pytest.mark.parametrize("delay, fails", [(0, False), (300, False), (300, True)])
def test_next_tick_is_a_second_after_the_last_one_ended(
    monkeypatch, controller, delay, fails
):
    def tick(session):
        QTest.qSleep(delay)
        if fails:
            raise RuntimeError("broken")

    monkeypatch.setattr(Session, "tick", tick)
    timer = controller.tick_timer
    timer.start()
    # Without any events.
    QTest.qSleep(200)
    if fails:
        with pytest.raises(RuntimeError, match="broken"):
            controller.tick()
    else:
        controller.tick()
    assert timer.remainingTime() > 900
    assert timer.isActive()


def test_restored_time_is_shown_as_paused(window, store, clock, make_controller):
    first = Session(store, clock)
    first.start()
    clock.run(MINUTE)
    first.pause()
    make_controller()
    assert times(window) == {"0:01:00"}
    assert window.panel.start_button.text() == STRINGS["timer.resume"]
    assert window.panel.status.text() == STRINGS["timer.paused"]


def test_restored_time_keeps_its_label_but_no_options_are_selected(
    window, store, path, clock, make_controller
):
    panel = window.panel
    first = Session(store, clock)
    first.set_label(CATEGORIES[0], STEPS[1])
    first.start()
    clock.run(MINUTE)
    first.pause()
    panel.category_buttons[0].setChecked(True)
    make_controller()
    assert selected(panel) == [[], []]
    panel.start_button.click()
    clock.run(SECOND)
    panel.finish_button.click()
    assert recorded(path) == {
        (CATEGORIES[0], STEPS[1]): MINUTE,
        ("", ""): SECOND,
    }


def test_damaged_time_is_reported(window, store, make_controller):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    make_controller()
    assert window.panel.status.text() == STRINGS["timer.damaged"]


def test_finishing_without_any_time_says_so(panel, path):
    select(panel)
    panel.finish_button.click()
    assert selected(panel) == SELECTED
    assert panel.status.text() == STRINGS["timer.nothing"]
    assert disk(path)[0] == []


def test_reset_can_be_undone_until_it_expires(panel, controller, path, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    assert panel.status.text() == STRINGS["timer.reset_done"]
    assert panel.time.text() == "0:00:00"
    assert panel.undo_button.isVisible()
    assert not panel.finish_button.isVisible()

    clock.run(UNDO_MS - 1)
    controller.tick()
    panel.undo_button.click()
    assert total(disk(path)[1]) == MINUTE
    assert panel.time.text() == "0:01:00"
    assert panel.status.text() == STRINGS["timer.paused"]
    assert not panel.undo_button.isVisible()
    assert panel.finish_button.isVisible()

    panel.reset_button.click()
    clock.run(UNDO_MS)
    controller.tick()
    assert not panel.undo_button.isVisible()
    assert panel.status.text() == ""


@pytest.mark.parametrize("with_time", [False, True])
def test_reset_deselects_all_options(panel, clock, with_time):
    select(panel)
    if with_time:
        panel.start_button.click()
        clock.run(MINUTE)
    panel.reset_button.click()
    assert selected(panel) == [[], []]
    assert panel.undo_button.isVisible() == with_time


def test_undo_selects_the_earlier_options_again(panel, path, clock):
    select(panel)
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    panel.category_buttons[2].click()
    assert selected(panel) == [[CATEGORIES[2]], []]
    panel.undo_button.click()
    assert selected(panel) == SELECTED
    assert per_label(disk(path)[1]) == {(CATEGORIES[0], STEPS[1]): MINUTE}


def test_options_do_not_change_if_undo_is_too_late(panel, clock):
    select(panel)
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    panel.category_buttons[2].click()
    clock.run(UNDO_MS)
    panel.undo_button.click()
    assert panel.status.text() == STRINGS["timer.undo_expired"]
    assert selected(panel) == [[CATEGORIES[2]], []]


def test_undo_that_just_expired_is_reported(panel, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    clock.run(UNDO_MS)
    panel.undo_button.click()
    assert panel.status.text() == STRINGS["timer.undo_expired"]
    assert panel.time.text() == "0:00:00"
    assert not panel.undo_button.isVisible()


def test_starting_after_a_reset_hides_undo(panel, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    panel.start_button.click()
    assert not panel.undo_button.isVisible()
    assert panel.finish_button.isVisible()
    assert panel.time.text() == "0:00:00"


def test_resetting_twice_still_offers_undo(panel, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    for _ in range(2):
        panel.reset_button.click()
    assert panel.undo_button.isVisible()


def test_undo_takes_the_place_of_finish_and_never_of_reset(window, panel, clock):
    def rect(button):
        return QRect(button.mapTo(window, QPoint()), button.size())

    QApplication.processEvents()
    finish, reset = rect(panel.finish_button), rect(panel.reset_button)
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    QApplication.processEvents()
    # So a double click on reset cannot undo it, and nothing else moves.
    assert rect(panel.undo_button) == finish
    assert rect(panel.reset_button) == reset


def center(window, button):
    QApplication.processEvents()
    return button.mapTo(window, button.rect().center())


def area(window, button):
    QApplication.processEvents()
    return QRect(button.mapTo(window, QPoint()), button.size())


def click(window, button):
    click_at(window, center(window, button))


def double_click(window, button):
    # Both clicks are sent at once, so also update the layout between them.
    button.clicked.connect(lambda: QApplication.sendPostedEvents())
    click_at(window, center(window, button), QTest.mouseDClick)


def triple_click(window, button):
    position = center(window, button)
    double_click(window, button)
    # For Qt, this is a normal click.
    click_at(window, position)


def shaky_click(window, button):
    # With a pen, clicks can be too far apart for Qt to see a double click.
    # QTest also claims that they are slow, but only the real time counts.
    position = center(window, button)
    for offset in (QPoint(), QPoint(12, -5), QPoint(4, 3)):
        click_at(window, position + offset)


def chained_click(window, button):
    # Each click soon follows the one before, but not the first one.
    position = center(window, button)
    click_at(window, position)
    for _ in range(2):
        QTest.qWait(QApplication.doubleClickInterval() * 7 // 10)
        click_at(window, position)


REPEATED = pytest.mark.parametrize(
    "repeat", [double_click, triple_click, shaky_click, chained_click]
)


@REPEATED
def test_repeated_click_on_undo_does_not_also_finish(
    window, panel, path, clock, repeat
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    repeat(window, panel.undo_button)
    records, unfinished = disk(path)
    assert records == []
    assert total(unfinished) == MINUTE
    assert panel.status.text() == STRINGS["timer.paused"]

    # Finish works as usual after that.
    wait_for_new_click()
    click(window, panel.finish_button)
    assert [duration for _, _, duration, *_ in disk(path)[0]] == [MINUTE]


@pytest.mark.parametrize("x", [-50, 50])
def test_quick_second_click_anywhere_on_undo_does_not_finish(
    window, panel, path, clock, x
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    position = center(window, panel.undo_button)
    assert abs(x) < panel.undo_button.width() / 2
    click_at(window, position)
    click_at(window, position + QPoint(x, 0))
    assert disk(path)[0] == []
    assert panel.time.text() == "0:01:00"


def test_undo_works_right_after_reset_even_at_the_edge(window, panel, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    reset = panel.reset_button
    QApplication.processEvents()
    click_at(window, reset.mapTo(window, QPoint(3, reset.height() // 2)))
    undo = panel.undo_button
    click_at(window, undo.mapTo(window, QPoint(undo.width() - 4, undo.height() // 2)))
    assert panel.time.text() == "0:01:00"


@REPEATED
def test_repeated_click_on_finish_still_says_it_was_saved(
    window, panel, path, clock, repeat
):
    panel.start_button.click()
    clock.run(MINUTE)
    repeat(window, panel.finish_button)
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:00")
    assert len(disk(path)[0]) == 1


@REPEATED
def test_repeated_click_on_start_does_not_pause(window, panel, repeat):
    repeat(window, panel.start_button)
    assert panel.status.text() == STRINGS["timer.running"]


@REPEATED
def test_repeated_click_on_reset_can_be_undone(window, panel, clock, repeat):
    panel.start_button.click()
    clock.run(MINUTE)
    repeat(window, panel.reset_button)
    assert panel.undo_button.isVisible()
    assert window.panel.isVisible()


@REPEATED
@pytest.mark.parametrize("row", [0, 1])
@pytest.mark.parametrize("options", [DEFAULT, CUSTOM], ids=["first", "new"])
def test_repeated_click_on_an_option_counts_once(
    window, panel, controller, repeat, row, options
):
    controller.set_options(options)
    QApplication.processEvents()
    button = rows(panel)[row][0]
    expected = [[], []]
    expected[row] = [(list(options.categories), options.steps)[row][0]]
    # After three clicks, the result alone would look like after one.
    changes = []
    button.toggled.connect(changes.append)
    repeat(window, button)
    assert changes == [True]
    assert selected(panel) == expected
    wait_for_new_click()
    repeat(window, button)
    assert changes == [True, False]
    assert selected(panel) == [[], []]
    assert panel.isVisible()


def test_quick_clicks_on_different_options_all_count(window, panel):
    click(window, panel.category_buttons[0])
    click(window, panel.category_buttons[1])
    assert selected(panel) == [[CATEGORIES[1]], []]
    click(window, panel.step_buttons[0])
    click(window, panel.step_buttons[1])
    assert selected(panel) == [[CATEGORIES[1]], [STEPS[1]]]


def test_quick_clicks_on_an_option_and_start_all_count(window, panel):
    click(window, panel.category_buttons[0])
    click(window, panel.step_buttons[1])
    click(window, panel.start_button)
    assert selected(panel) == SELECTED
    assert panel.status.text() == STRINGS["timer.running"]


def test_quick_clicks_close_to_each_other_all_count(window, panel):
    left, right = (area(window, button) for button in panel.category_buttons[1:3])
    positions = [
        QPoint(left.right() - 1, left.center().y()),
        QPoint(right.left() + 1, right.center().y()),
    ]
    distance = (positions[1] - positions[0]).manhattanLength()
    assert distance < QApplication.startDragDistance()
    for position in positions:
        click_at(window, position)
    assert selected(panel) == [[CATEGORIES[2]], []]


def prepare_moving_buttons(window, panel, controller, clock, lower=True):
    """Start the timer, and return where the third category is.

    Also return where start ("s") and finish ("f") will be after it is clicked.
    Both will be in its place, next to each other, and reach a little
    lower than it, or a little higher.
    """

    def select_and_scroll(button):
        button.click()
        QApplication.processEvents()
        scroll_bar = panel.scroll.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.maximum())
        QApplication.processEvents()

    # With fewer steps, the panel becomes shorter and scrolls up, by one
    # row of steps more or less.
    count, height = (16, 473) if lower else (12, 441)
    many = [f"step {number}" for number in range(count)]
    options = Options({**DEFAULT.categories, CATEGORIES[0]: many}, STEPS)
    controller.set_options(options)
    window.resize(358, height)
    long, _, category, *_ = panel.category_buttons
    panel.start_button.click()
    clock.run(MINUTE)
    select_and_scroll(long)
    place = area(window, category)
    select_and_scroll(category)
    later = {
        "s": area(window, panel.start_button),
        "f": area(window, panel.finish_button),
    }
    select_and_scroll(long)
    assert area(window, category) == place
    for button in later.values():
        assert button.intersects(place)
        if lower:
            assert button.top() > place.top() and button.bottom() > place.bottom()
        else:
            assert button.top() < place.top() and button.bottom() < place.bottom()
    return place, later


def check_only_the_category_was_clicked(window, panel, path, later):
    assert area(window, panel.start_button) == later["s"]
    assert area(window, panel.finish_button) == later["f"]
    assert selected(panel) == [[CATEGORIES[2]], []]
    assert panel.status.text() == STRINGS["timer.running"]
    assert disk(path)[0] == []


# Where start ("s") or finish ("f") will be. All of these are clicks on the
# same category, because both buttons only move there after the first click.
@pytest.mark.parametrize("clicks", ["ss", "ff", "sf", "fs", "sfs", "fsf", "sff"])
def test_repeated_clicks_ignore_other_buttons_that_move_there(
    window, panel, controller, path, clock, clicks
):
    place, later = prepare_moving_buttons(window, panel, controller, clock)
    positions = {key: (place & rect).center() for key, rect in later.items()}
    for position in positions.values():
        assert window.childAt(position) is panel.category_buttons[2]
    for key in clicks:
        click_at(window, positions[key])
    assert window.childAt(positions["s"]) is panel.start_button
    assert window.childAt(positions["f"]) is panel.finish_button
    check_only_the_category_was_clicked(window, panel, path, later)

    # Later, they work as usual.
    wait_for_new_click()
    click_at(window, positions["s"])
    assert panel.status.text() == STRINGS["timer.paused"]
    click_at(window, positions["f"])
    assert len(disk(path)[0]) == 1


@pytest.mark.parametrize("side", ["left", "right", "top", "bottom"])
def test_repeated_click_can_be_a_little_beyond_the_edge(
    window, panel, controller, path, clock, side
):
    place, later = prepare_moving_buttons(
        window, panel, controller, clock, lower=side != "top"
    )
    start, finish = place & later["s"], place & later["f"]
    first, offset, target = {
        "left": (QPoint(place.left(), start.center().y()), QPoint(-5, 0), "s"),
        "right": (QPoint(place.right(), finish.center().y()), QPoint(5, 0), "f"),
        "top": (QPoint(start.center().x(), place.top()), QPoint(0, -5), "s"),
        "bottom": (QPoint(start.center().x(), place.bottom()), QPoint(0, 5), "s"),
    }[side]
    second = first + offset
    assert later[target].contains(second) and not place.contains(second)
    assert window.childAt(first) is panel.category_buttons[2]
    click_at(window, first)
    click_at(window, second)
    check_only_the_category_was_clicked(window, panel, path, later)


def test_repeated_click_on_a_button_that_moves_counts_once(
    window, panel, store, clock
):
    window.resize(280, 512)
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    panel.start_button.click()
    store.problem = None
    # This removes the error, which has two lines, so the button moves up. The
    # layout needs more than one round of events for that.
    QTest.qWait(50)
    before = area(window, panel.start_button)
    first = QPoint(before.center().x(), before.top() + 2)
    click_at(window, first)
    assert panel.status.text() == STRINGS["timer.running"]
    QTest.qWait(50)
    after = area(window, panel.start_button)
    second = first - QPoint(0, 10)
    assert after.contains(second) and before.top() - second.y() > CLICK_MARGIN
    click_at(window, second)
    assert panel.status.text() == STRINGS["timer.running"]


def test_separate_clicks_work(window, panel, path, clock):
    click(window, panel.start_button)
    assert panel.status.text() == STRINGS["timer.running"]
    wait_for_new_click()
    click(window, panel.start_button)
    assert panel.status.text() == ""


def test_quick_clicks_on_different_buttons_work(window, panel, path, clock):
    click(window, panel.start_button)
    clock.run(MINUTE)
    click(window, panel.finish_button)
    assert len(disk(path)[0]) == 1
    click(window, panel.start_button)
    clock.run(MINUTE)
    click(window, panel.reset_button)
    assert panel.undo_button.isVisible()


def test_options_are_saved_with_the_time_after_them(panel, path, clock):
    assert selected(panel) == [[], []]
    panel.step_buttons[0].click()
    panel.start_button.click()
    clock.run(MINUTE)
    panel.step_buttons[0].click()
    panel.category_buttons[0].click()
    assert selected(panel) == [[CATEGORIES[0]], []]
    clock.run(SECOND)
    panel.step_buttons[1].click()
    assert selected(panel) == [[CATEGORIES[0]], [STEPS[1]]]
    clock.run(2 * SECOND)
    panel.category_buttons[2].click()
    assert selected(panel) == [[CATEGORIES[2]], [STEPS[1]]]
    expected = {
        ("", STEPS[0]): MINUTE,
        (CATEGORIES[0], ""): SECOND,
        (CATEGORIES[0], STEPS[1]): 2 * SECOND,
    }
    assert per_label(disk(path)[1]) == expected
    clock.run(3 * SECOND)
    panel.finish_button.click()
    expected[CATEGORIES[2], STEPS[1]] = 3 * SECOND
    assert recorded(path) == expected

    # Then nothing is selected until the user selects something again.
    assert selected(panel) == [[], []]
    panel.start_button.click()
    clock.run(SECOND)
    panel.finish_button.click()
    expected["", ""] = SECOND
    assert recorded(path) == expected


@pytest.mark.parametrize("first_row", [0, 1])
@pytest.mark.parametrize("paused", [False, True])
def test_options_are_also_used_for_earlier_time_if_nothing_was_selected(
    panel, path, clock, first_row, paused
):
    panel.start_button.click()
    clock.run(20 * MINUTE)
    if paused:
        panel.start_button.click()
    buttons = [panel.category_buttons[0], panel.step_buttons[1]]
    buttons[first_row].click()
    clock.run(SECOND)
    buttons[not first_row].click()
    assert selected(panel) == SELECTED
    label = (CATEGORIES[0], STEPS[1])
    time = 20 * MINUTE if paused else 20 * MINUTE + SECOND
    assert per_label(disk(path)[1]) == {label: time}
    if paused:
        panel.start_button.click()
    clock.run(40 * MINUTE)
    panel.finish_button.click()
    assert recorded(path) == {label: time + 40 * MINUTE}


def test_options_do_not_change_earlier_time_if_anything_was_selected(
    panel, path, clock
):
    first, second = CATEGORIES[:2]
    pick(panel, first)
    panel.start_button.click()
    clock.run(10 * MINUTE)
    pick(panel, second)
    clock.run(20 * MINUTE)
    panel.finish_button.click()
    expected = Counter({(first, ""): 10 * MINUTE, (second, ""): 20 * MINUTE})
    assert recorded(path) == expected

    # Nor does deselecting it, unless it was only just selected.
    panel.start_button.click()
    clock.run(40 * MINUTE)
    pick(panel, first)
    clock.run(10 * MINUTE)
    pick(panel, first)
    assert selected(panel) == [[], []]
    clock.run(5 * MINUTE)
    panel.finish_button.click()
    expected += Counter({(first, ""): 50 * MINUTE, ("", ""): 5 * MINUTE})
    assert recorded(path) == expected


def test_option_that_was_only_just_selected_can_be_cancelled(panel, path, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.category_buttons[0].click()
    clock.run(CHOICE_MS - 1)
    panel.category_buttons[0].click()
    assert selected(panel) == [[], []]
    assert per_label(disk(path)[1]) == {("", ""): MINUTE + CHOICE_MS - 1}


def test_category_without_the_step_is_also_used_for_earlier_time(
    panel, controller, path, clock
):
    controller.set_options(CUSTOM)
    panel.start_button.click()
    clock.run(MINUTE)
    pick(panel, "A", "y")
    assert per_label(disk(path)[1]) == {("A", "y"): MINUTE}
    # It does not have this step, so nothing is saved with both.
    pick(panel, "C")
    assert selected(panel) == [["C"], []]
    assert per_label(disk(path)[1]) == {("C", ""): MINUTE}


@pytest.mark.parametrize("renamed", [False, True])
def test_changed_options_never_change_earlier_time_or_belong_to_the_choice(
    panel, controller, path, clock, renamed
):
    controller.set_options(CUSTOM)
    panel.start_button.click()
    clock.run(MINUTE)
    pick(panel, "A", "x")
    clock.run(SECOND)
    categories = {"new" if renamed else "B": None}
    controller.set_options(Options(categories, ["x"]))
    assert selected(panel) == [[], ["x"]]
    time = MINUTE + SECOND
    assert per_label(disk(path)[1]) == {("A", "x"): time}
    clock.run(SECOND)
    (name,) = categories
    pick(panel, name)
    clock.run(SECOND)
    panel.finish_button.click()
    assert recorded(path) == {
        ("A", "x"): time,
        ("", "x"): SECOND,
        (name, "x"): SECOND,
    }


def test_options_are_also_used_for_time_from_before_a_restart(
    window, store, path, clock, make_controller
):
    first = Session(store, clock)
    first.start()
    clock.run(MINUTE)
    first.pause()
    make_controller()
    select(window.panel)
    assert per_label(disk(path)[1]) == {(CATEGORIES[0], STEPS[1]): MINUTE}


def test_options_do_not_change_manual_time_while_it_is_hidden(
    panel, controller, path, clock
):
    panel.start_button.click()
    clock.run(MINUTE)
    controller.set_timing(False, True, 5)
    select(panel)
    assert selected(panel) == SELECTED
    controller.set_timing(True, True, 5)
    assert selected(panel) == SELECTED
    assert per_label(disk(path)[1]) == {("", ""): MINUTE}


def test_every_option_replaces_the_others_in_its_row(panel):
    for category, button in zip(CATEGORIES, panel.category_buttons, strict=True):
        button.click()
        assert selected(panel) == [[category], []]
    for step, button in zip(STEPS, panel.step_buttons, strict=True):
        button.click()
        assert selected(panel) == [[CATEGORIES[-1]], [step]]


@pytest.mark.parametrize("row", [0, 1])
def test_clicking_a_selected_option_again_deselects_it(panel, path, clock, row):
    select(panel)
    rows(panel)[row][row].click()
    expected = list(SELECTED)
    expected[row] = []
    assert selected(panel) == expected
    panel.start_button.click()
    clock.run(SECOND)
    panel.finish_button.click()
    label = tuple("".join(options) for options in expected)
    assert recorded(path) == {label: SECOND}


# With and without another option in the same row, and the selected ones.
@pytest.mark.parametrize("option", [(0, 0), (0, 1), (1, 1), (1, 2)])
def test_options_do_not_change_if_the_clock_fails(
    panel, path, clock, monkeypatch, option
):
    select(panel)
    panel.start_button.click()
    clock.run(MINUTE)
    failures = [OSError("no clock")]

    def read(self):
        if failures:
            raise failures.pop()
        return real_read(self)

    real_read = Clock.__call__
    monkeypatch.setattr(Clock, "__call__", read)
    row, index = option
    rows(panel)[row][index].click()
    assert not failures
    # Qt has already changed the clicked button, so this had to be undone.
    assert selected(panel) == SELECTED
    assert "no clock" in panel.status.text()
    panel.finish_button.click()
    assert recorded(path) == {(CATEGORIES[0], STEPS[1]): MINUTE}


def test_options_are_right_even_if_the_time_cannot_be_shown(
    panel, clock, monkeypatch
):
    def fail(self):
        raise OSError("no clock")

    select(panel)
    panel.start_button.click()
    # Errors outside of actions are only reported there.
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args[1]))
    with monkeypatch.context() as patch:
        patch.setattr(Clock, "__call__", fail)
        panel.category_buttons[1].click()
    assert [str(error) for error in errors] == ["no clock"]
    assert selected(panel) == SELECTED


@pytest.mark.parametrize("step", ["", STEPS[0]])
@pytest.mark.parametrize("problem", ["before", "after"])
def test_options_still_change_if_saving_fails(
    panel, controller, store, path, clock, problem, step
):
    pick(panel, "", step)
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = problem
    select(panel)
    failed = STRINGS["timer.save_failed"].format(reason="disk problem")
    assert panel.status.text() == failed
    store.problem = None
    clock.run(SECOND)
    controller.tick()
    assert panel.status.text() == STRINGS["timer.running"]
    label = (CATEGORIES[0], STEPS[1])
    # If nothing was selected before, they are also used for earlier time.
    earlier = Counter({("", step) if step else label: MINUTE})
    assert per_label(disk(path)[1]) == earlier + Counter({label: SECOND})


MORE = Options({"A": None, **DEFAULT.categories}, ["x", *DEFAULT.steps])


def test_buttons_follow_the_options(panel, controller):
    assert names(panel) == [CATEGORIES, STEPS]
    assert [len(buttons) for buttons in rows(panel)] == [6, 4]
    for options in (
        Options({"B": None, "A": None}, ["y", "x"]),
        # Options with another order of categories are still equal.
        Options({"A": None, "B": None}, ["y", "x"]),
        Options({"A": None, "B": None}, ["x", "y"]),
        Options({"A": None, "B": None, "C": None}, ["x"]),
        Options({}, ["x"]),
        Options({}, []),
        Options({"x": None}, []),
        Options({"x": None}, ["x"]),
        DEFAULT,
    ):
        controller.set_options(options)
        expected = [list(options.categories), options.steps]
        assert names(panel) == expected
        for label in zip(*expected):
            pick(panel, *label)
            assert selected(panel) == [[name] for name in label]
            pick(panel, *label)
        assert selected(panel) == [[], []]


@pytest.mark.parametrize("width", [280, 384])
def test_buttons_are_shown_in_the_order_of_the_options(
    window, panel, controller, width
):
    def place(button):
        position = button.mapTo(window, QPoint())
        return position.y(), position.x()

    window.resize(width, 512)
    many = [f"step {number}" for number in range(20, 0, -1)]
    for options in (
        DEFAULT,
        Options({"B": None, "A": None, "C": None}, ["z", "x", "y"]),
        Options(dict.fromkeys(many), many),
    ):
        controller.set_options(options)
        QApplication.processEvents()
        shown = [sorted(buttons, key=place) for buttons in rows(panel)]
        assert [[button.text() for button in buttons] for buttons in shown] == [
            list(options.categories),
            options.steps,
        ]
    # These need several lines.
    for buttons in shown:
        assert len({place(button)[0] for button in buttons}) > 1


def test_tab_key_follows_the_order_of_the_options(panel, controller):
    def check():
        order = []
        widget = panel.reset_button
        while (widget := widget.nextInFocusChain()) is not panel.reset_button:
            # Others, like cards and labels, are skipped.
            if widget.focusPolicy() & Qt.FocusPolicy.TabFocus and widget.isVisible():
                order.append(widget)
        options = panel.category_buttons + panel.step_buttons
        header = [panel.pin_button, panel.menu_button]
        assert order[: len(options) + 2] == [*options, *header]

    check()
    for options in (
        # Both rows, only the categories, or only the steps are replaced.
        Options({"A": None, "B": None}, ["x", "y"]),
        Options({"B": None, "A": None, "C": ["z"]}, ["x", "y"]),
        Options({"B": None, "A": None, "C": ["z"]}, ["y"]),
        Options({}, ["y"]),
        Options({"A": None}, ["y"]),
        Options({"A": None}, []),
        Options({"A": None, "C": ["z", "x"]}, ["y"]),
    ):
        controller.set_options(options)
        check()
    pick(panel, "C")
    check()


def test_first_buttons_use_the_options(make_controller, window):
    make_controller(CUSTOM)
    assert names(window.panel) == [["A", "B", "C", "D"], ["x", "y"]]


def test_same_options_do_not_change_anything(panel, controller, path, clock):
    select(panel)
    panel.start_button.click()
    buttons = [list(buttons) for buttons in rows(panel)]
    for _ in range(3):
        clock.run(SECOND)
        # The same is sent when another setting changes.
        controller.set_options(load_options(None))
        assert [list(buttons) for buttons in rows(panel)] == buttons
        assert selected(panel) == SELECTED
    panel.start_button.click()
    assert len(disk(path)[1]) == 1
    panel.finish_button.click()
    controller.set_options(load_options(None))
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:00:03")


def test_categories_show_their_own_steps(panel, controller):
    controller.set_options(CUSTOM)
    for category, steps in (
        ("A", ["x", "y"]),
        ("C", ["z", "x"]),
        ("D", []),
        ("B", ["x", "y"]),
        ("D", []),
        ("C", ["z", "x"]),
    ):
        pick(panel, category)
        assert names(panel) == [list(CUSTOM.categories), steps]
        assert selected(panel) == [[category], []]
    # None is selected.
    pick(panel, "C")
    assert names(panel)[1] == ["x", "y"]


def test_category_and_step_change_together(panel, controller, path, saves):
    controller.set_options(CUSTOM)
    pick(panel, "A", "y")
    panel.start_button.click()
    for clicked, label in (
        (("C",), ("C", "")),
        (("", "z"), ("C", "z")),
        (("A",), ("A", "")),
        (("", "x"), ("A", "x")),
        # These have the same step.
        (("C",), ("C", "x")),
        (("B",), ("B", "x")),
        (("D",), ("D", "")),
        (("C",), ("C", "")),
        (("", "z"), ("C", "z")),
        # None is selected, so the common steps are used.
        (("C",), ("", "")),
    ):
        saves.clear()
        pick(panel, *clicked)
        assert selected(panel) == [[name] if name else [] for name in label]
        assert len(saves) == 1
        labels = [tuple(saved) for _, _, *saved in disk(path)[1]]
        assert labels[-1] == label
    assert labels == [
        ("A", "y"),
        ("C", ""),
        ("C", "z"),
        ("A", ""),
        ("A", "x"),
        ("C", "x"),
        ("B", "x"),
        ("D", ""),
        ("C", ""),
        ("C", "z"),
        ("", ""),
    ]


# What was selected, the new options, and what is selected then.
EDITS = pytest.mark.parametrize(
    ("before", "options", "after"),
    [
        # Deleted, renamed, or only changed to upper or lower case.
        (("A", "x"), Options({"B": None}, ["x", "y"]), ("", "x")),
        (("A", "x"), Options({"E": None, "B": None}, ["x", "y"]), ("", "x")),
        (("A", "x"), Options({"a": None, "B": None}, ["x", "y"]), ("", "x")),
        (("A", "x"), Options({"A": None}, ["y"]), ("A", "")),
        (("A", "x"), Options({"A": None}, ["w", "y"]), ("A", "")),
        (("A", "x"), Options({"A": None}, ["X", "y"]), ("A", "")),
        (("A", ""), Options({"B": None}, ["x"]), ("", "")),
        (("", "x"), Options({"A": None}, ["y"]), ("", "")),
        (("A", "x"), Options({}, []), ("", "")),
        # The name is now only used in the other row.
        (("A", "x"), Options({"x": None}, ["A"]), ("", "")),
        # The steps of the category changed.
        (("A", "y"), Options({"A": ["x"]}, ["x", "y"]), ("A", "")),
        (("A", "y"), Options({"A": ["y"]}, ["x"]), ("A", "y")),
        (("C", "z"), Options({"C": ["x"]}, ["x", "z"]), ("C", "")),
        (("C", "z"), Options({"C": None}, ["x", "y"]), ("C", "")),
        (("C", "x"), Options({"C": None}, ["x", "y"]), ("C", "x")),
        # A category was deleted or renamed together with its steps.
        (("C", "z"), Options({"A": None}, ["x", "y"]), ("", "")),
        (("C", "z"), Options({"c": ["z"]}, ["x", "y"]), ("", "")),
        (("C", "x"), Options({"c": ["z", "x"]}, ["x", "y"]), ("", "x")),
        # Only other options changed.
        (("A", "x"), Options({"E": None, "A": None}, ["w", "x"]), ("A", "x")),
        (("A", "x"), Options({"B": ["w"], "A": None}, ["y", "x"]), ("A", "x")),
        (("C", "z"), Options({"C": ["w", "z"]}, []), ("C", "z")),
        (("", ""), Options({"B": None}, ["w"]), ("", "")),
    ],
)


@EDITS
@pytest.mark.parametrize("state", ["running", "paused", "collapsed", "hidden"])
def test_changed_options_are_deselected_but_earlier_time_stays(
    window, panel, controller, path, clock, before, options, after, state
):
    controller.set_options(CUSTOM)
    pick(panel, *before)
    panel.start_button.click()
    clock.run(MINUTE)
    if state == "paused":
        panel.start_button.click()
    elif state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.hide()
    controller.set_options(options)
    assert selected(panel) == [[name] if name else [] for name in after]
    assert names(panel) == [list(options.categories), options.steps_for(after[0])]
    if before != after:
        assert per_label(disk(path)[1]) == {before: MINUTE}
    if state == "paused":
        panel.start_button.click()
    clock.run(SECOND)
    panel.finish_button.click()
    assert recorded(path) == Counter({before: MINUTE}) + Counter({after: SECOND})


def test_changing_own_steps_only_affects_later_time(
    panel, controller, path, clock, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = Options({"A": None}, ["x", "y"])
    settings.changed.connect(lambda: controller.set_options(settings.options))
    controller.set_options(settings.options)
    page = OptionsPage(settings)
    page.show()
    row = page.categories.rows[0]
    row.steps_button.click()
    pick(panel, "A", "y")
    panel.start_button.click()
    clock.run(MINUTE)
    # They are a copy, so it can stay selected.
    row.section.own_switch.indicator.click()
    assert selected(panel) == [["A"], ["y"]]
    clock.run(SECOND)
    row.section.own.rows[1].delete_button.click()
    assert selected(panel) == [["A"], []]
    assert names(panel) == [["A"], ["x"]]
    clock.run(2 * SECOND)
    pick(panel, "", "x")
    clock.run(4 * SECOND)
    page.steps.rows[0].delete_button.click()
    assert selected(panel) == [["A"], ["x"]]
    # Nothing changes until it is confirmed.
    row.section.own_switch.indicator.click()
    (box,) = page.findChildren(QMessageBox)
    assert selected(panel) == [["A"], ["x"]]
    clock.run(8 * SECOND)
    next(b for b in box.buttons() if b is not box.defaultButton()).click()
    assert selected(panel) == [["A"], []]
    assert names(panel) == [["A"], ["y"]]
    clock.run(16 * SECOND)
    panel.finish_button.click()
    assert recorded(path) == {
        ("A", "y"): MINUTE + SECOND,
        ("A", ""): 18 * SECOND,
        ("A", "x"): 12 * SECOND,
    }
    page.close()
    page.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@EDITS
def test_changed_options_are_deselected_together(
    panel, controller, path, saves, before, options, after
):
    controller.set_options(CUSTOM)
    pick(panel, *before)
    panel.start_button.click()
    saves.clear()
    controller.set_options(options)
    assert len(saves) == (before != after)
    labels = [tuple(saved) for _, _, *saved in disk(path)[1]]
    assert labels == list(dict.fromkeys((before, after)))


@EDITS
def test_undo_only_selects_options_that_still_exist(
    panel, controller, path, clock, before, options, after
):
    controller.set_options(CUSTOM)
    pick(panel, *before)
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    controller.set_options(options)
    assert selected(panel) == [[], []]
    assert names(panel) == [list(options.categories), options.steps]
    panel.undo_button.click()
    assert panel.status.text() == STRINGS["timer.paused"]
    assert selected(panel) == [[name] if name else [] for name in after]
    assert names(panel) == [list(options.categories), options.steps_for(after[0])]
    assert per_label(disk(path)[1]) == {before: MINUTE}
    panel.start_button.click()
    clock.run(SECOND)
    panel.finish_button.click()
    assert recorded(path) == Counter({before: MINUTE}) + Counter({after: SECOND})


def test_options_can_change_without_any_time(panel, controller, path):
    controller.set_options(CUSTOM)
    pick(panel, "C", "z")
    controller.set_options(Options({"A": None}, ["x"]))
    assert selected(panel) == [[], []]
    assert names(panel) == [["A"], ["x"]]
    assert panel.status.text() == ""
    assert disk(path) == ([], [])


def test_finish_and_reset_show_the_common_steps_again(panel, controller, clock):
    controller.set_options(CUSTOM)
    for button in (panel.finish_button, panel.reset_button):
        pick(panel, "C", "z")
        panel.start_button.click()
        clock.run(SECOND)
        button.click()
        assert selected(panel) == [[], []]
        assert names(panel)[1] == ["x", "y"]
    panel.undo_button.click()
    assert selected(panel) == [["C"], ["z"]]
    assert names(panel)[1] == ["z", "x"]


@pytest.mark.parametrize("problem", ["before", "after"])
def test_changed_options_are_deselected_even_if_saving_fails(
    panel, controller, store, path, clock, problem
):
    controller.set_options(CUSTOM)
    pick(panel, "C", "z")
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = problem
    controller.set_options(Options({"A": None}, ["x"]))
    assert selected(panel) == [[], []]
    failed = STRINGS["timer.save_failed"].format(reason="disk problem")
    assert panel.status.text() == failed
    store.problem = None
    clock.run(SECOND)
    controller.tick()
    assert panel.status.text() == STRINGS["timer.running"]
    assert per_label(disk(path)[1]) == {("C", "z"): MINUTE, ("", ""): SECOND}


def test_removed_options_stay_visible_until_they_are_deselected(
    panel, controller, path, clock, monkeypatch
):
    def fail(self):
        raise OSError("no clock")

    def check(label, expected):
        assert selected(panel) == label
        assert names(panel) == expected

    controller.set_options(CUSTOM)
    pick(panel, "C", "z")
    panel.start_button.click()
    clock.run(MINUTE)
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args[1]))
    with monkeypatch.context() as patch:
        patch.setattr(Clock, "__call__", fail)
        with pytest.raises(OSError):
            controller.set_options(Options({"B": None}, ["x"]))
        # Time would still be saved with these names.
        check([["C"], ["z"]], [["A", "B", "C", "D"], ["z", "x"]])
        for name in ("B", "C", "A"):
            pick(panel, name)
            check([["C"], ["z"]], [["A", "B", "C", "D"], ["z", "x"]])
    clock.run(SECOND)
    controller.tick()
    check([[], []], [["B"], ["x"]])
    clock.run(2 * SECOND)
    panel.finish_button.click()
    assert recorded(path) == {
        ("C", "z"): MINUTE + SECOND,
        ("", ""): 2 * SECOND,
    }


def test_ampersands_are_shown_and_saved(panel, controller, path, clock):
    options = ["A & B", "&", "&&", "&a", "b&"]
    controller.set_options(Options(dict.fromkeys(options), options))
    # Qt shows "&&" as "&", and uses a single one to mark a shortcut.
    shown = ["A && B", "&&", "&&&&", "&&a", "b&&"]
    assert names(panel) == [shown, shown]
    for buttons in rows(panel):
        assert all(button.shortcut().isEmpty() for button in buttons)
    for text in shown:
        pick(panel, text, text)
        assert selected(panel) == [[text], [text]]
        panel.start_button.click()
        clock.run(SECOND)
        panel.finish_button.click()
    assert recorded(path) == {(option, option): SECOND for option in options}


def test_old_buttons_are_removed_at_once_and_then_deleted(window, panel, controller):
    controller.set_options(CUSTOM)
    QApplication.processEvents()
    old = [list(buttons) for buttons in rows(panel)]
    assert all(button.isVisible() for buttons in old for button in buttons)
    # Only the steps are replaced, so the clicked button stays.
    pick(panel, "C")
    assert list(panel.category_buttons) == old[0]
    assert not any(button.isVisible() for button in old[1])
    old[1] += panel.step_buttons
    controller.set_options(Options({}, []))
    assert not any(button.isVisible() for button in old[0] + old[1])
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not any(isValid(button) for button in old[0] + old[1])
    # The library remembers which widgets have a style.
    try:
        apply_color_scheme(Qt.ColorScheme.Dark)
        QApplication.processEvents()
    finally:
        apply_color_scheme(Qt.ColorScheme.Light)


def color(button):
    image = button.grab().toImage()
    return image.pixelColor(6, image.height() // 2).name()


def test_options_look_selected_exactly_while_they_are(
    window, panel, controller, clock
):
    palette = QApplication.palette()
    accents = [palette.color(QPalette.ColorRole.Accent).name()]

    def set_accent(name):
        new = QPalette(palette)
        new.setColor(QPalette.ColorRole.Accent, QColor(name))
        QApplication.setPalette(new)
        accents.append(name)

    def check():
        QApplication.processEvents()
        assert selected(panel) == SELECTED
        for buttons, options in zip(rows(panel), SELECTED):
            for button in buttons:
                is_selected = button.text() in options
                assert (color(button) == accents[-1]) == is_selected, button.text()

    try:
        select(panel)
        check()
        for change in (
            window.toggle,
            window.toggle,
            lambda: window.resize(500, 600),
            lambda: apply_color_scheme(Qt.ColorScheme.Dark),
            lambda: set_accent("#c04060"),
            lambda: apply_color_scheme(Qt.ColorScheme.Light),
            lambda: set_accent("#40a060"),
            controller.tick,
            lambda: controller.set_options(MORE),
            lambda: set_accent("#4060c0"),
            lambda: controller.set_options(DEFAULT),
            lambda: apply_color_scheme(Qt.ColorScheme.Dark),
            lambda: controller.set_options(MORE),
        ):
            change()
            check()
        panel.start_button.click()
        clock.run(SECOND)
        panel.finish_button.click()
        QApplication.processEvents()
        for buttons in rows(panel):
            assert len({color(button) for button in buttons}) == 1
            assert color(buttons[0]) != accents[-1]
    finally:
        QApplication.setPalette(palette)
        apply_color_scheme(Qt.ColorScheme.Light)


@pytest.mark.parametrize("button", ["finish_button", "reset_button"])
def test_failed_actions_keep_the_time_and_say_why(
    panel, controller, store, path, clock, button
):
    select(panel)
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    getattr(panel, button).click()
    failed = STRINGS["timer.failed"].format(reason="disk problem")
    assert panel.status.text() == failed
    controller.tick()
    save_failed = STRINGS["timer.save_failed"].format(reason="disk problem")
    assert panel.status.text() == f"{failed}\n{save_failed}"
    assert panel.time.text() == "0:01:00"
    assert panel.start_button.text() == STRINGS["timer.resume"]
    assert not panel.undo_button.isVisible()

    store.problem = None
    controller.tick()
    assert panel.status.text() == failed  # The action still failed.
    assert selected(panel) == SELECTED
    getattr(panel, button).click()
    assert selected(panel) == [[], []]
    assert "disk problem" not in panel.status.text()
    assert panel.time.text() == "0:00:00"
    assert len(disk(path)[0]) == (button == "finish_button")


def test_file_errors_in_actions_are_shown(panel, store, clock, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("device gone")

    panel.start_button.click()
    clock.run(MINUTE)
    monkeypatch.setattr(store, "add_session", fail)
    panel.finish_button.click()
    assert "device gone" in panel.status.text()
    assert panel.time.text() == "0:01:00"


def test_failed_saves_are_shown_until_they_work_even_while_collapsed(
    window, panel, controller, store, clock
):
    panel.start_button.click()
    store.problem = "before"
    for _ in range(SAVE_EVERY):
        clock.run(SECOND)
        controller.tick()
    for _ in range(3):
        clock.run(SECOND)
        controller.tick()
        expected = STRINGS["timer.save_failed"].format(reason="disk problem")
        assert expected in panel.status.text()
        assert window.bar.today.text() == STRINGS["bar.save_failed"]
        assert panel.start_button.text() == STRINGS["timer.pause"]
    store.problem = None
    controller.tick()
    assert panel.status.text() == STRINGS["timer.running"]
    assert window.bar.today.text() == MANUAL_TODAY


def test_errors_never_open_a_dialog(panel, controller, store, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    for button in (panel.finish_button, panel.reset_button, panel.start_button):
        button.click()
        controller.tick()
        assert QApplication.activeModalWidget() is None


def test_closing_saves_the_time_and_can_be_repeated(
    panel, controller, path, clock
):
    panel.start_button.click()
    clock.run(MINUTE)
    assert controller.close() == ""
    assert total(disk(path)[1]) == MINUTE
    clock.run(MINUTE)
    controller.save()
    assert controller.close() == ""
    assert total(disk(path)[1]) == MINUTE
    RecordStore(path).close()


def test_closing_reports_if_the_last_save_failed(panel, controller, store, clock):
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    expected = STRINGS["error.last_save"].format(reason="disk problem")
    for _ in range(2):
        assert controller.close() == expected


def test_saving_for_a_shutdown_does_not_stop_the_timer(
    panel, controller, path, clock
):
    # The shutdown can still be cancelled.
    panel.start_button.click()
    clock.run(SECOND)
    controller.save()
    assert total(disk(path)[1]) == SECOND
    clock.run(SECOND)
    controller.tick()
    assert panel.time.text() == "0:00:02"


def run(controller, clock, seconds):
    for _ in range(seconds):
        clock.run(SECOND)
        controller.tick()


def automatic(path):
    """Return the saved automatic time."""
    connection = sqlite3.connect(path)
    query = "SELECT total(duration_ms) FROM records WHERE source = 'auto'"
    (time,) = connection.execute(query).fetchone()
    connection.close()
    return time


def test_window_shows_whether_timing_is_manual_or_automatic(
    window, panel, controller, clock, user
):

    def check(automatic, status):
        assert recording(controller) == automatic
        # Nothing above the cards says so.
        top = panel.scroll.mapTo(panel, QPoint()).y()
        above = [
            label.text()
            for label in panel.findChildren(QLabel)
            if label.mapTo(panel, QPoint()).y() + label.height() <= top
        ]
        assert above == [STRINGS["app.name"]]
        assert panel.status.text() == STRINGS.get(status, "")
        auto_status = "auto.active" if automatic else "auto.inactive"
        assert panel.auto_status.text() == STRINGS[auto_status]
        running = status == "timer.running"
        # Which the dots of the own look show.
        assert (panel.auto_status.running, panel.status.running) == (automatic, running)
        # The bar: whether the time that it shows counts.
        assert window.bar.running == (automatic or running)
        text = AUTO_TODAY if automatic else MANUAL_TODAY if running else TODAY
        assert window.bar.today.text() == text

    check(False, "timer.idle")
    user.drawing = True
    controller.tick()
    check(True, "timer.idle")
    # At once, without waiting for the next tick.
    panel.start_button.click()
    check(False, "timer.running")
    run(controller, clock, 2)
    check(False, "timer.running")
    panel.start_button.click()
    check(False, "timer.paused")
    run(controller, clock, 1)
    check(True, "timer.paused")
    # Automatic time is not added to it. The bar shows the running time.
    assert panel.time.text() == "0:00:02"
    assert window.bar.time.text() == panel.auto_time.text() == "0:00:00"
    user.drawing = False
    run(controller, clock, 1)
    check(False, "timer.paused")


def recording(controller):
    """Return whether automatic timing is running. The cards, the bar and the
    icon in the tray say so, each in its own way."""
    return controller._session.auto.running


@pytest.mark.parametrize("state", ["expanded", "collapsed", "hidden"])
def test_automatic_card_shows_the_time_of_this_session(
    window, panel, controller, clock, user, check, state
):
    if state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.hide()
    buttons = "start", "finish", "reset"
    check("0:00:00", "auto.inactive", *buttons)
    user.drawing = True
    controller.tick()
    check("0:00:00", "auto.active", *buttons)
    for seconds in range(1, 4):
        run(controller, clock, 1)
        check(f"0:00:0{seconds}", "auto.active", *buttons)
        assert window.bar.time.text() == f"0:00:0{seconds}"
        assert recording(controller)
    # It stays after drawing, and continues after a short break.
    user.drawing = False
    run(controller, clock, 1)
    check("0:00:04", "auto.inactive", *buttons)
    run(controller, clock, 5 * 60 - 3)
    check("0:00:04", "auto.inactive", *buttons)
    user.drawing = True
    run(controller, clock, 3)
    check("0:00:06", "auto.active", *buttons)
    # A new session starts from 0.
    user.drawing = False
    run(controller, clock, 5 * 60 + 1)
    check("0:00:07", "auto.inactive", *buttons)
    user.drawing = True
    run(controller, clock, 1)
    check("0:00:00", "auto.active", *buttons)
    run(controller, clock, 2)
    check("0:00:02", "auto.active", *buttons)
    # The manual card stays as it is.
    check("0:00:00", "timer.idle", *buttons)


def test_each_card_shows_its_own_time(window, panel, controller, clock, user, path, check):
    buttons = "start", "finish", "reset"
    user.drawing = True
    controller.tick()
    run(controller, clock, 65)
    check("0:01:05", "auto.active", *buttons)
    # At once, even without any time yet. Manual timing starts the automatic
    # time again from zero.
    panel.start_button.click()
    check("0:00:00", "timer.running", *buttons)
    assert panel.auto_time.text() == "0:00:00"
    saved = STRINGS["auto.saved"].format(time="0:01:05")
    assert panel.auto_status.text() == saved
    assert not recording(controller)
    run(controller, clock, 10)
    check("0:00:10", "timer.running", *buttons)
    panel.start_button.click()
    check("0:00:10", "timer.paused", *buttons)
    assert not recording(controller)
    controller.tick()
    for seconds in range(3):
        check("0:00:10", "timer.paused", *buttons)
        check(f"0:00:0{seconds}", "auto.active", *buttons)
        assert recording(controller)
        run(controller, clock, 1)
    user.drawing = False
    run(controller, clock, 1)
    check("0:00:10", "timer.paused", *buttons)
    check("0:00:04", "auto.inactive", *buttons)
    assert not recording(controller)

    panel.finish_button.click()
    assert panel.time.text() == "0:00:00"
    # The bar shows the time that ran last.
    assert window.bar.time.text() == "0:00:04"
    saved = STRINGS["timer.saved"].format(time="0:00:10")
    assert panel.status.text() == saved
    run(controller, clock, 3)
    assert panel.status.text() == saved
    user.drawing = True
    run(controller, clock, 2)
    check("0:00:05", "auto.active", *buttons)
    assert panel.status.text() == saved
    controller.close()
    assert recorded(path) == {("", ""): 80 * SECOND}
    assert automatic(path) == 70 * SECOND


def test_automatic_card_does_not_change_while_a_reset_can_be_undone(
    panel, controller, clock, user, check
):
    buttons, undo = ("start", "finish", "reset"), ("start", "undo", "reset")
    user.drawing = True
    controller.tick()
    run(controller, clock, 5)
    panel.start_button.click()
    run(controller, clock, 3)
    panel.reset_button.click()
    check("0:00:00", "timer.reset_done", *undo)
    assert not recording(controller)
    controller.tick()
    run(controller, clock, 2)
    check("0:00:00", "timer.reset_done", *undo)
    check("0:00:02", "auto.active", *undo)
    panel.undo_button.click()
    check("0:00:03", "timer.paused", *buttons)
    check("0:00:02", "auto.active", *buttons)

    panel.reset_button.click()
    run(controller, clock, UNDO_MS // SECOND - 1)
    check("0:00:00", "timer.reset_done", *undo)
    check("0:00:09", "auto.active", *undo)
    run(controller, clock, 1)
    check("0:00:00", "timer.idle", *buttons)
    check("0:00:10", "auto.active", *buttons)
    assert recording(controller)


def test_unfinished_time_is_shown_after_a_restart(
    window, store, make_controller, clock, user
):
    store.save_unfinished("a", [(0, 5 * SECOND, "", "")])
    controller = make_controller()
    assert times(window) == {"0:00:05"}
    user.drawing = True
    controller.tick()
    run(controller, clock, 2)
    assert window.panel.time.text() == "0:00:05"
    assert window.panel.status.text() == STRINGS["timer.paused"]
    assert window.panel.auto_time.text() == window.bar.time.text() == "0:00:02"


def test_automatic_card_is_hidden_while_automatic_timing_is_off(
    panel, controller, clock, user, check
):
    buttons = "start", "finish", "reset"
    user.drawing = True
    controller.tick()
    run(controller, clock, 5)
    controller.set_timing(True, False, 5)
    for _ in range(2):
        assert panel.auto_card.isHidden()
        check("0:00:00", "timer.idle", *buttons)
        assert not recording(controller)
        run(controller, clock, 1)
    controller.set_timing(True, True, 5)
    check("0:00:05", "auto.inactive", *buttons)
    controller.tick()
    run(controller, clock, 1)
    check("0:00:06", "auto.active", *buttons)


def test_message_of_manual_timing_stays_when_automatic_timing_starts(
    panel, controller, clock, user, check
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    saved = STRINGS["timer.saved"].format(time="0:01:00")
    run(controller, clock, 20)
    assert panel.status.text() == saved
    user.drawing = True
    controller.tick()
    check("0:00:00", "auto.active", "start", "finish", "reset")
    user.drawing = False
    run(controller, clock, 2)
    check("0:00:01", "auto.inactive", "start", "finish", "reset")
    assert panel.status.text() == saved


def test_message_about_manual_time_stays_during_automatic_timing(
    window, panel, controller, store, clock, user
):
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    panel.finish_button.click()
    store.problem = None
    failed = STRINGS["timer.failed"].format(reason="disk problem")
    assert panel.status.text() == failed
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    assert panel.time.text() == "0:01:00"
    assert panel.status.text() == failed
    assert panel.auto_time.text() == window.bar.time.text() == "0:00:03"


def test_message_about_damaged_time_stays_during_automatic_timing(
    window, store, make_controller, clock, user
):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    controller = make_controller()
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    assert window.panel.auto_time.text() == window.bar.time.text() == "0:00:03"
    assert window.panel.time.text() == "0:00:00"
    assert window.panel.status.text() == STRINGS["timer.damaged"]


@pytest.mark.parametrize("name", ["finish", "reset"])
def test_buttons_of_manual_timing_do_not_change_automatic_time(
    window, panel, controller, clock, user, path, name
):
    button = getattr(panel, f"{name}_button")
    nothing = STRINGS["timer.nothing"] if name == "finish" else ""
    button.click()
    assert panel.status.text() == nothing
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    # Using the window ends the drawing at the next tick.
    for drawing in (True, False):
        user.drawing = drawing
        button.click()
        assert panel.auto_time.text() == ("0:00:03" if drawing else "0:00:04")
        assert panel.status.text() == nothing
        user.drawing = False
        run(controller, clock, 1)
        assert panel.auto_time.text() == "0:00:04"
        assert panel.status.text() == nothing
    controller.close()
    assert automatic(path) == 4 * SECOND


def test_switching_automatic_timing_keeps_the_manual_card(
    panel, controller, clock, user, check
):
    buttons = "start", "finish", "reset"
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    panel.finish_button.click()
    check("0:00:00", "timer.nothing", *buttons)
    # Nothing is recorded any more.
    controller.set_timing(True, False, 5)
    for _ in range(3):
        check("0:00:00", "timer.nothing", *buttons)
        run(controller, clock, 1)
    controller.set_timing(True, False, 7)
    check("0:00:00", "timer.nothing", *buttons)
    controller.set_timing(True, True, 7)
    check("0:00:00", "timer.nothing", *buttons)
    check("0:00:03", "auto.inactive", *buttons)


def test_other_messages_stay_if_automatic_timing_is_switched(
    window, store, make_controller, clock, user
):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    controller = make_controller()
    panel = window.panel
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    for automatic in (False, True):
        controller.set_timing(True, automatic, 5)
        assert panel.auto_card.isHidden() != automatic
        assert panel.time.text() == "0:00:00"
        assert panel.status.text() == STRINGS["timer.damaged"]

    panel.start_button.click()
    run(controller, clock, 5)
    store.problem = "before"
    panel.finish_button.click()
    store.problem = None
    failed = STRINGS["timer.failed"].format(reason="disk problem")
    for automatic in (False, True):
        controller.set_timing(True, automatic, 5)
        run(controller, clock, 1)
        assert panel.time.text() == "0:00:05"
        assert panel.status.text() == failed


def test_reset_without_manual_time_only_deselects_the_options(
    panel, controller, clock, user, path, check
):
    buttons = "start", "finish", "reset"
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 61)
    panel.finish_button.click()
    check("0:00:00", "timer.nothing", *buttons)
    assert selected(panel) == SELECTED
    panel.reset_button.click()
    check("0:00:00", "timer.idle", *buttons)
    check("0:01:01", "auto.active", *buttons)
    assert selected(panel) == [[], []]
    # One option is enough.
    for row, name in enumerate((CATEGORIES[0], STEPS[1])):
        pick(panel, *([""] * row), name)
        panel.reset_button.click()
        assert selected(panel) == [[], []]
        check("0:00:00", "timer.idle", *buttons)
    run(controller, clock, 60)
    assert panel.auto_time.text() == "0:02:01"
    controller.close()
    # Automatic timing uses them from the next tick.
    assert recorded(path) == {
        (CATEGORIES[0], STEPS[1]): 62 * SECOND,
        ("", ""): 59 * SECOND,
    }


def test_paused_manual_time_is_shown_even_if_it_is_short(
    panel, controller, clock, user, check
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    panel.start_button.click()
    clock.run(1)
    panel.start_button.click()
    run(controller, clock, 2)
    check("0:00:00", "timer.paused", "start", "finish", "reset")
    check("0:00:01", "auto.active", "start", "finish", "reset")


def test_reset_explains_nothing_while_it_can_be_undone(
    panel, controller, clock, user, check
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    panel.start_button.click()
    run(controller, clock, 3)
    for _ in range(2):
        panel.reset_button.click()
        check("0:00:00", "timer.reset_done", "start", "undo", "reset")


def seen(label):
    """Return the text of a label without the places to end a line, which
    cannot be seen."""
    return label.text().replace(ZERO_WIDTH_SPACE, "")


def fail_to_save(monkeypatch, store, manual, auto, problems=None):
    """Let saving fail for manual or automatic time, or for both or none."""
    real_add, real_save = FlakyStore.add_session, FlakyStore.save_unfinished
    manual_problem, auto_problem = problems or ("manual problem", "automatic problem")

    def add_session(source, *args, **kwargs):
        if auto and source == Source.AUTO:
            raise sqlite3.OperationalError(auto_problem)
        return real_add(store, source, *args, **kwargs)

    def save_unfinished(*args):
        if manual:
            raise OSError(manual_problem)
        real_save(store, *args)

    monkeypatch.setattr(store, "add_session", add_session)
    monkeypatch.setattr(store, "save_unfinished", save_unfinished)


def save_errors(manual, auto, keys):
    reasons = (
        STRINGS["error.file"].format(error="manual problem") if manual else "",
        "automatic problem" if auto else "",
    )
    return [
        STRINGS[key].format(reason=reason)
        for key, reason in zip(keys, reasons)
        if reason
    ]


BOTH = pytest.mark.parametrize("auto", [False, True])
MANUAL = pytest.mark.parametrize("manual", [False, True])


@BOTH
@MANUAL
def test_errors_of_manual_and_automatic_time_are_shown_separately(
    window, panel, controller, store, clock, user, path, monkeypatch, manual, auto
):
    user.drawing = True
    fail_to_save(monkeypatch, store, manual, auto)
    run(controller, clock, 5)
    panel.start_button.click()
    run(controller, clock, 2 * SAVE_EVERY)
    keys = ["timer.save_failed", "auto.save_failed"]
    errors = save_errors(manual, auto, keys)
    # Each in its own card.
    manual_errors = save_errors(manual, False, keys) or [STRINGS["timer.running"]]
    assert panel.status.text() == "\n".join(manual_errors)
    # Starting manual timing saved the automatic time, if it could.
    saved = STRINGS["auto.saved"].format(time="0:00:04")
    auto_errors = save_errors(False, auto, keys) or [saved]
    assert seen(panel.auto_status) == "\n".join(auto_errors)
    expected = STRINGS["bar.save_failed"] if errors else MANUAL_TODAY
    assert window.bar.today.text() == expected
    # Saving one does not depend on the other.
    assert (total(disk(path)[1]) > 0) != manual
    assert (automatic(path) == 4 * SECOND) != auto

    # They disappear when it works again.
    fail_to_save(monkeypatch, store, False, False)
    run(controller, clock, 1)
    assert panel.status.text() == STRINGS["timer.running"]
    assert panel.auto_status.text() == (STRINGS["auto.inactive"] if auto else saved)
    assert window.bar.today.text() == MANUAL_TODAY
    assert automatic(path) == 4 * SECOND


def test_automatic_errors_are_also_shown_while_it_is_running(
    window, panel, controller, store, clock, user, monkeypatch
):
    user.drawing = True
    fail_to_save(monkeypatch, store, False, True)
    run(controller, clock, SAVE_EVERY)
    (error,) = save_errors(False, True, ["timer.save_failed", "auto.save_failed"])
    assert seen(panel.auto_status) == error
    assert panel.status.text() == ""
    assert recording(controller)
    assert window.bar.today.text() == STRINGS["bar.save_failed"]
    fail_to_save(monkeypatch, store, False, False)
    run(controller, clock, 1)
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert window.bar.today.text() == AUTO_TODAY


def test_automatic_errors_do_not_affect_manual_timing(
    panel, controller, store, clock, user, path, monkeypatch
):
    user.drawing = True
    fail_to_save(monkeypatch, store, False, True)
    run(controller, clock, 2 * SAVE_EVERY)
    panel.start_button.click()
    run(controller, clock, 3)
    assert panel.time.text() == "0:00:03"
    panel.start_button.click()
    select(panel)
    panel.reset_button.click()
    panel.undo_button.click()
    assert panel.time.text() == "0:00:03"
    panel.finish_button.click()
    assert STRINGS["timer.saved"].format(time="0:00:03") in panel.status.text()
    assert STRINGS["timer.failed"].split("{")[0] not in panel.status.text()
    assert recorded(path).total() == 3 * SECOND


def test_manual_timing_continues_if_automatic_timing_breaks(
    panel, controller, clock, user, path, monkeypatch
):
    def fail(*args):
        raise RuntimeError("broken")

    panel.start_button.click()
    monkeypatch.setattr(AutoRecorder, "tick", fail)
    for second in range(1, 2 * SAVE_EVERY + 1):
        clock.run(SECOND)
        with pytest.raises(RuntimeError, match="broken"):
            controller.tick()
        assert panel.time.text() == f"0:00:{second:02}"
    assert total(disk(path)[1]) > SAVE_EVERY * SECOND

    # Options that could not be deselected at first are still updated.
    def fail_to_read(self):
        raise OSError("no clock")

    select(panel)
    with monkeypatch.context() as patch:
        patch.setattr(Clock, "__call__", fail_to_read)
        with pytest.raises(OSError, match="no clock"):
            controller.set_options(Options({"B": None}, ["x"]))
    assert selected(panel) == SELECTED
    with pytest.raises(RuntimeError, match="broken"):
        controller.tick()
    assert (selected(panel), names(panel)) == ([[], []], [["B"], ["x"]])
    panel.finish_button.click()
    assert recorded(path).total() == 2 * SAVE_EVERY * SECOND


@BOTH
@MANUAL
@pytest.mark.parametrize("closing", [False, True])
def test_all_time_is_saved_before_a_shutdown_or_exit_if_possible(
    panel, controller, store, clock, user, path, monkeypatch, closing, manual, auto
):
    user.drawing = True
    run(controller, clock, 4)
    # So that the automatic time is not saved when manual timing starts.
    store.problem = "before"
    panel.start_button.click()
    run(controller, clock, 2)
    store.problem = None
    fail_to_save(monkeypatch, store, manual, auto)
    if closing:
        errors = save_errors(manual, auto, ["error.last_save", "error.last_auto_save"])
        for _ in range(2):
            assert controller.close() == "\n".join(errors)
        RecordStore(path).close()
    else:
        controller.save()
    assert total(disk(path)[1]) == (0 if manual else 2 * SECOND)
    assert automatic(path) == (0 if auto else 3 * SECOND)


@pytest.mark.parametrize("closing", [False, True])
def test_every_automatic_session_is_tried_before_a_shutdown_or_exit(
    controller, store, clock, user, path, monkeypatch, closing
):
    user.drawing = True
    fail_to_save(monkeypatch, store, False, True)
    lengths = [1, 2, 4]
    for seconds in lengths:
        clock.run(60 * MINUTE)
        controller.tick()
        run(controller, clock, seconds)
    tried = []

    def add_session(*args, session_id, **kwargs):
        tried.append(session_id)
        if len(tried) == 1:
            raise sqlite3.OperationalError("automatic problem")
        return FlakyStore.add_session(store, *args, session_id=session_id, **kwargs)

    monkeypatch.setattr(store, "add_session", add_session)
    controller.close() if closing else controller.save()
    assert len(tried) == len(set(tried)) == 3
    assert sum(lengths) - automatic(path) // SECOND in lengths


def test_switches_and_break_limit_are_used_at_once(
    window, panel, controller, clock, user, path
):
    user.drawing = True
    run(controller, clock, 4)
    assert recording(controller)
    controller.set_timing(True, False, 5)
    assert not recording(controller)
    assert window.bar.today.text() == TODAY
    assert automatic(path) == 3 * SECOND
    run(controller, clock, 2)
    assert not recording(controller)

    panel.start_button.click()
    run(controller, clock, 2)
    controller.set_timing(False, True, 1)
    assert total(disk(path)[1]) == 2 * SECOND
    panel.start_button.click()
    clock.run(MINUTE + 1)
    controller.tick()
    run(controller, clock, 1)
    assert recording(controller)
    controller.close()
    assert total(disk(path)[1]) == 2 * SECOND
    connection = sqlite3.connect(path)
    query = "SELECT duration_ms FROM records WHERE source = 'auto' ORDER BY started_at"
    assert connection.execute(query).fetchall() == [(3 * SECOND,), (SECOND,)]
    connection.close()


@pytest.fixture
def check(window, panel):
    """Check the time and status of a card, and which buttons can be used.

    The card is the one that shows this status.
    """

    def check(time, status, *buttons):
        if status.startswith("auto."):
            assert not panel.auto_card.isHidden()
            assert panel.auto_time.text() == time
            assert panel.auto_status.text() == STRINGS[status]
        elif status == "timing.off":
            assert panel.auto_card.isHidden() and panel.manual_card.isHidden()
            assert not panel.timing_off.isHidden()
            assert panel.timing_off.text() == STRINGS[status]
            assert window.bar.time.text() == time
        else:
            assert not panel.manual_card.isHidden()
            assert panel.time.text() == time
            # Nothing is said before it starts.
            assert panel.status.text() == STRINGS.get(status, "")
        shown = [
            name
            for name in ("start", "finish", "undo", "reset")
            if not getattr(panel, f"{name}_button").isHidden()
        ]
        assert shown == list(buttons)

    return check


def test_dot_of_the_bar_is_for_the_time_that_it_shows(
    window, panel, controller, clock, monkeypatch
):
    panel.start_button.click()
    run(controller, clock, 2)
    assert window.bar.time.text() == "0:00:02"
    assert window.bar.running
    # As if pausing it failed when manual timing is turned off: it still
    # counts, but the bar shows the automatic time, which does not.
    monkeypatch.setattr(controller._session, "pause", lambda: None)
    controller.set_timing(False, True, 5)
    assert window.bar.time.text() == "0:00:00"
    assert not window.bar.running


@pytest.mark.parametrize("state", ["expanded", "collapsed", "hidden"])
def test_only_automatic_time_is_shown_while_manual_timing_is_off(
    window, panel, controller, clock, user, path, check, state
):
    if state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.hide()
    panel.start_button.click()
    run(controller, clock, 2)
    user.drawing = True
    controller.set_timing(False, True, 5)
    assert panel.manual_card.isHidden()
    check("0:00:00", "auto.inactive")
    controller.tick()
    check("0:00:00", "auto.active")
    run(controller, clock, 65)
    check("0:01:05", "auto.active")
    # Clicks are only sent like this, because there are no buttons any more.
    panel.start_button.click()
    check("0:01:05", "auto.active")
    user.drawing = False
    run(controller, clock, 5 * 60)
    check("0:01:06", "auto.inactive")
    user.drawing = True
    run(controller, clock, 4)
    check("0:00:03", "auto.active")
    controller.set_timing(False, False, 5)
    check("0:00:03", "timing.off")
    run(controller, clock, 3)
    check("0:00:03", "timing.off")

    # The manual time was only paused.
    for is_automatic in (False, True):
        controller.set_timing(True, is_automatic, 5)
        controller.tick()
        check("0:00:02", "timer.paused", "start", "finish", "reset")
        assert recording(controller) == is_automatic
    assert panel.start_button.text() == STRINGS["timer.resume"]
    panel.start_button.click()
    run(controller, clock, 5)
    check("0:00:07", "timer.running", "start", "finish", "reset")
    panel.finish_button.click()
    assert disk(path)[1] == []
    assert recorded(path) == {("", ""): (7 + 66 + 3) * SECOND}
    assert automatic(path) == (66 + 3) * SECOND


def test_undo_is_only_offered_while_manual_timing_is_on(
    panel, controller, clock, check
):
    panel.start_button.click()
    run(controller, clock, 3)
    panel.reset_button.click()
    check("0:00:00", "timer.reset_done", "start", "undo", "reset")
    controller.set_timing(False, True, 5)
    check("0:00:00", "auto.inactive")
    run(controller, clock, 1)
    check("0:00:00", "auto.inactive")
    controller.set_timing(True, True, 5)
    check("0:00:00", "timer.reset_done", "start", "undo", "reset")
    panel.undo_button.click()
    check("0:00:03", "timer.paused", "start", "finish", "reset")


def test_messages_disappear_if_manual_timing_is_switched(
    panel, controller, clock, check
):
    for manual, others, status in (
        (False, [(True, 7)], "auto.inactive"),
        # Without manual timing, this does not change which time is shown.
        (True, [(False, 7), (True, 5)], "timer.idle"),
    ):
        panel.start_button.click()
        clock.run(MINUTE)
        panel.finish_button.click()
        message = panel.status.text()
        assert message in (
            STRINGS["timer.saved"].format(time="0:01:00"),
            STRINGS["timer.nothing"],
        )
        # Other settings do not matter.
        for is_automatic, break_minutes in others:
            controller.set_timing(not manual, is_automatic, break_minutes)
            assert panel.status.text() == message
        controller.set_timing(manual, True, 5)
        label = panel.status if manual else panel.auto_status
        assert label.text() == STRINGS.get(status, "")


def test_damaged_time_is_also_reported_if_manual_timing_is_off(
    window, store, make_controller
):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    controller = make_controller()
    panel = window.panel
    for manual in (False, True, False):
        controller.set_timing(manual, True, 5)
        controller.tick()
        # In the card that is shown.
        label = panel.status if manual else panel.auto_status
        assert label.text() == STRINGS["timer.damaged"]
    panel.category_buttons[0].click()
    assert panel.auto_status.text() == STRINGS["auto.inactive"]


def test_only_the_message_about_damaged_time_stays(window, store, make_controller):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    controller = make_controller()
    window.panel.finish_button.click()
    assert window.panel.status.text() == STRINGS["timer.nothing"]
    controller.set_timing(False, True, 5)
    assert window.panel.auto_status.text() == STRINGS["auto.inactive"]


@pytest.mark.parametrize("name", ["start", "finish", "reset"])
@pytest.mark.parametrize("manual", [False, True])
def test_hidden_buttons_do_not_react_to_the_keyboard(
    window, panel, controller, clock, path, name, manual
):
    # Otherwise, Qt would only activate the window, and move the focus, between
    # the press and the release below.
    QApplication.processEvents()
    panel.start_button.click()
    run(controller, clock, 3)
    panel.start_button.click()
    button = getattr(panel, f"{name}_button")
    button.setFocus()
    # Without anything else that could have it, the focus stays there.
    window.toggle()
    if not manual:
        controller.set_timing(False, True, 5)
        window.toggle()
    QTest.keyClick(window.windowHandle(), Qt.Key.Key_Space)
    assert not button.isDown()
    run(controller, clock, 2)
    assert controller._session.timer.elapsed_ms() == 3 * SECOND
    assert total(disk(path)[1]) == 3 * SECOND
    assert recorded(path) == {}
    if not manual:
        # Tab can still move the focus to something that can be seen.
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_Tab)
        assert window.focusWidget() is panel.category_buttons[0]


def test_hidden_buttons_do_not_react_if_the_window_was_inactive(
    window, panel, controller, clock, path
):
    QApplication.processEvents()
    panel.start_button.click()
    run(controller, clock, 3)
    panel.start_button.click()
    panel.reset_button.setFocus()
    window.toggle()
    # Like the main window. After that, nothing has the focus for Qt, but the
    # keys still go to the button.
    other = QWidget()
    other.show()
    other.activateWindow()
    QApplication.processEvents()
    controller.set_timing(False, True, 5)
    window.activateWindow()
    QApplication.processEvents()
    assert QApplication.focusWidget() is None
    window.toggle()
    QTest.keyClick(window.windowHandle(), Qt.Key.Key_Space)
    run(controller, clock, 2)
    assert total(disk(path)[1]) == 3 * SECOND
    other.close()


def test_hidden_options_do_not_react_to_the_keyboard(window, panel, controller):
    QApplication.processEvents()
    panel.category_buttons[0].setFocus()
    window.toggle()
    QTest.keyClick(window.windowHandle(), Qt.Key.Key_Space)
    assert selected(panel) == [[], []]
    # They still do once they can be seen.
    window.toggle()
    QTest.keyClick(window.windowHandle(), Qt.Key.Key_Space)
    assert selected(panel) == [[CATEGORIES[0]], []]


def test_options_are_also_used_while_manual_timing_is_off(
    panel, controller, clock, user, path, check
):
    user.drawing = True
    controller.set_timing(False, True, 5)
    select(panel)
    controller.tick()
    run(controller, clock, 3)
    assert selected(panel) == SELECTED
    check("0:00:03", "auto.active")
    controller.close()
    assert recorded(path) == {(CATEGORIES[0], STEPS[1]): 3 * SECOND}


@BOTH
@MANUAL
def test_errors_are_also_shown_while_manual_timing_is_off(
    window, panel, controller, store, clock, user, monkeypatch, manual, auto
):
    panel.start_button.click()
    clock.run(SECOND)
    fail_to_save(monkeypatch, store, manual, auto)
    controller.set_timing(False, True, 5)
    user.drawing = True
    run(controller, clock, 2 * SAVE_EVERY)
    errors = save_errors(manual, auto, ["timer.save_failed", "auto.save_failed"])
    # The manual card is hidden, so its error is in the other one.
    assert seen(panel.auto_status) == "\n".join(errors or [STRINGS["auto.active"]])
    expected = STRINGS["bar.save_failed"] if errors else AUTO_TODAY
    assert window.bar.today.text() == expected


@BOTH
@MANUAL
def test_state_is_reported_whenever_the_window_changes(
    panel, controller, store, clock, user, monkeypatch, manual, auto
):
    states = []
    controller.refreshed.connect(lambda *state: states.append(state))

    def check(*state):
        assert states.pop() == state
        assert recording(controller) == state[0]
        states.clear()

    panel.start_button.click()
    check(False, False)
    run(controller, clock, 1)
    check(False, False)
    fail_to_save(monkeypatch, store, manual, auto)
    panel.start_button.click()
    check(False, manual)
    user.drawing = True
    controller.tick()
    check(True, manual)
    run(controller, clock, 2 * SAVE_EVERY)
    check(True, manual or auto)
    controller.set_timing(False, False, 5)
    check(False, manual or auto)
    fail_to_save(monkeypatch, store, False, False)
    run(controller, clock, 1)
    check(False, False)


@pytest.mark.parametrize("state", ["expanded", "collapsed", "hidden"])
def test_state_is_also_reported_if_the_window_is_not_visible(
    window, controller, clock, user, state
):
    states = []
    controller.refreshed.connect(lambda *state: states.append(state))
    if state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.hide()
    for user.drawing in (True, False):
        run(controller, clock, 1)
        assert states.pop() == (user.drawing, False)


def test_messages_are_not_reported_as_failed_saves(panel, controller, clock):
    states = []
    controller.refreshed.connect(lambda *state: states.append(state))
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:00")
    assert set(states) == {(False, False)}


@pytest.mark.parametrize("running", [False, True])
def test_state_is_reported_even_if_the_time_cannot_be_shown(
    panel, controller, clock, user, monkeypatch, running
):
    def fail(self):
        raise OSError("no clock")

    panel.start_button.click()
    run(controller, clock, 3)
    if not running:
        panel.reset_button.click()
        user.drawing = True
        controller.tick()
        assert recording(controller)
    states = []
    controller.refreshed.connect(lambda *state: states.append(state))
    monkeypatch.setattr(Clock, "__call__", fail)
    # It is needed for the running time, and to know if undo is still possible.
    with pytest.raises(OSError, match="no clock"):
        controller.set_timing(True, False, 5)
    assert states == [(False, False)]
    assert not recording(controller)


def open_error(path):
    with pytest.raises(OPEN_ERRORS) as error:
        open_session(path, lambda: False)
    return error.value


def test_already_open_records_are_reported(path, store):
    error = open_error(path)
    assert isinstance(error, AlreadyLockedError)
    assert error_text(error) == STRINGS["error.already_open"]


def test_problems_with_the_lock_file_are_not_reported_as_already_open(path):
    path.with_name(path.name + ".lock").mkdir()
    text = error_text(open_error(path))
    assert text.startswith(STRINGS["error.file"].split("{")[0])


def test_damaged_records_are_reported_and_not_changed(path):
    content = b"not a database" * 100
    path.write_bytes(content)
    assert error_text(open_error(path)) == STRINGS["error.damaged"]
    assert path.read_bytes() == content


def shown_totals(window):
    """Return what the panel shows, with the progress only if it is visible.

    The bar must show the same time.
    """
    panel = window.panel
    # Whether automatic timing runs is checked where it starts and stops.
    keys = ["bar.today", "bar.auto"]
    if panel.start_button.text() == STRINGS["timer.pause"]:
        keys = ["bar.manual", "bar.auto"]
    said = [STRINGS[key].format(time=panel.today.text()) for key in keys]
    assert window.bar.today.text() in said
    assert window.bar.today.text().endswith(panel.today.text())
    progress = panel.goal_progress
    return (
        panel.today.text(),
        None if progress.isHidden() else progress.value(),
        panel.week.text(),
        panel.week_count.text(),
    )


def totals_text(today, week, count):
    """Return what is shown for these minutes and this number of sessions."""
    return (
        format_minutes(today * MINUTE),
        min(today, 60),
        format_minutes(week * MINUTE),
        STRINGS["stats.week_count"].format(count=count),
    )


NOTHING = totals_text(0, 0, 0)
UNKNOWN = (
    STRINGS["stats.unknown"],
    None,
    STRINGS["stats.unknown"],
    STRINGS["stats.count_unknown"],
)


@pytest.fixture
def noon(clock):
    """Make it noon on a Wednesday, so that tests do not cross midnight."""
    clock.wall = round(datetime(2026, 11, 25, 12).timestamp() * 1000)
    return clock.wall


def add_records(store, noon):
    """Add two hours from Tuesday and 58.5 minutes from today."""
    start = noon - 24 * 60 * MINUTE
    store.add_session(Source.MANUAL, [(start, start + 120 * MINUTE, "", "")])
    start = noon - 120 * MINUTE
    end = start + 58 * MINUTE + 30 * SECOND
    store.add_session(Source.AUTO, [(start, end, "A", "x")])


def test_totals_include_automatic_time_at_once(
    window, make_controller, store, clock, user, noon, monkeypatch
):
    def load(*days):
        reads.append(days)
        return load_times(*days)

    reads = []
    load_times = store.load_times
    monkeypatch.setattr(store, "load_times", load)
    add_records(store, noon)
    controller = make_controller()
    panel = window.panel
    assert shown_totals(window) == totals_text(58, 178, 2)
    user.drawing = True
    controller.tick()
    panel.start_button.setFocus()
    for second in range(1, 160):
        run(controller, clock, 1)
        minutes = (58 * 60 + 30 + second) // 60
        assert shown_totals(window) == totals_text(minutes, minutes + 120, 3)
    assert minutes == 61
    # There is only enough space for a short name.
    name = window.bar.today.text().split()[0]
    assert STRINGS["timing.automatic"].startswith(name)
    user.drawing = False
    run(controller, clock, 20)
    assert shown_totals(window) == totals_text(61, 181, 3)
    # Refreshing is quick, and does not disturb the user.
    assert len(reads) == 1
    assert window.focusWidget() is panel.start_button


@pytest.mark.parametrize("state", ["collapsed", "hidden"])
def test_totals_also_change_while_the_panel_is_not_visible(
    window, make_controller, store, clock, user, noon, state
):
    add_records(store, noon)
    controller = make_controller()
    window.toggle() if state == "collapsed" else window.hide()
    user.drawing = True
    controller.tick()
    run(controller, clock, 90)
    assert not window.panel.isVisible()
    assert shown_totals(window) == totals_text(60, 180, 3)


def test_totals_include_time_that_cannot_be_saved(
    window, make_controller, store, clock, user, noon, path, monkeypatch
):
    add_records(store, noon)
    controller = make_controller()
    saved = automatic(path)
    fail_to_save(monkeypatch, store, False, True)
    user.drawing = True
    controller.tick()
    run(controller, clock, 90)
    assert window.bar.today.text() == STRINGS["bar.save_failed"]
    shown = [window.panel.today.text(), window.panel.week.text()]
    assert shown == [STRINGS["stats.hours"].format(hours=x) for x in (1, 3)]
    assert window.panel.goal_progress.value() == 60
    assert automatic(path) == saved
    fail_to_save(monkeypatch, store, False, False)
    run(controller, clock, 1)
    assert shown_totals(window) == totals_text(60, 180, 3)
    assert automatic(path) == saved + 91 * SECOND


def test_totals_include_manual_time_only_after_it_is_finished(
    window, make_controller, clock, noon
):
    controller = make_controller()
    panel = window.panel
    assert shown_totals(window) == NOTHING
    panel.start_button.click()
    run(controller, clock, 90)
    for button in (panel.start_button, panel.reset_button, panel.undo_button):
        assert shown_totals(window) == NOTHING
        button.click()
    assert shown_totals(window) == NOTHING
    controller.set_timing(False, True, 5)
    assert shown_totals(window) == NOTHING
    controller.set_timing(True, True, 5)
    panel.finish_button.click()
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:30")
    assert shown_totals(window) == totals_text(1, 1, 1)

    # Reset time never counts.
    panel.start_button.click()
    run(controller, clock, 90)
    panel.reset_button.click()
    run(controller, clock, UNDO_MS // SECOND + 1)
    assert shown_totals(window) == totals_text(1, 1, 1)
    window.toggle()
    run(controller, clock, 1)
    window.toggle()
    assert shown_totals(window) == totals_text(1, 1, 1)


@pytest.mark.parametrize("problem", ["before", "after"])
def test_totals_show_what_was_saved_after_an_error(
    window, make_controller, store, clock, noon, problem
):
    controller = make_controller()
    panel = window.panel
    panel.start_button.click()
    run(controller, clock, 60)
    store.problem = problem
    for _ in range(2):
        panel.finish_button.click()
        assert "disk problem" in panel.status.text()
        saved = totals_text(1, 1, 1)
        assert shown_totals(window) == (saved if problem == "after" else NOTHING)
    store.problem = None
    panel.finish_button.click()
    assert shown_totals(window) == saved


@pytest.mark.parametrize(
    "error", [OSError("problem"), sqlite3.DatabaseError("malformed")]
)
def test_unknown_totals_are_not_shown_as_zero_or_as_old_numbers(
    window, make_controller, store, clock, noon, monkeypatch, error
):
    def fail(*days):
        raise error

    add_records(store, noon)
    panel = window.panel
    with monkeypatch.context() as patch:
        patch.setattr(store, "load_times", fail)
        controller = make_controller()
        for _ in range(25):
            assert shown_totals(window) == UNKNOWN
            run(controller, clock, 1)
        # Nothing else changes.
        assert panel.status.text() == ""
        panel.start_button.click()
        panel.start_button.setFocus()
    run(controller, clock, RETRY_MS // SECOND)
    assert shown_totals(window) == totals_text(58, 178, 2)
    run(controller, clock, 90 - RETRY_MS // SECOND)
    with monkeypatch.context() as patch:
        patch.setattr(store, "load_times", fail)
        panel.finish_button.click()
        # It was saved, but the old numbers do not include it.
        assert panel.status.text() == STRINGS["timer.saved"].format(time="0:01:30")
        assert shown_totals(window) == UNKNOWN
        run(controller, clock, 5)
        assert shown_totals(window) == UNKNOWN
    run(controller, clock, RETRY_MS // SECOND)
    assert shown_totals(window) == totals_text(60, 180, 3)
    assert window.focusWidget() is panel.start_button


def test_totals_start_again_on_a_new_day_and_week(
    window, make_controller, store, clock, user
):
    # A Monday.
    midnight = round(datetime(2026, 11, 30).timestamp() * 1000)
    for hours in (2, 14, 38):
        start = midnight - hours * 60 * MINUTE
        store.add_session(Source.AUTO, [(start, start + 30 * MINUTE, "", "")])
    clock.wall = midnight - 24 * 60 * MINUTE - 30 * SECOND
    controller = make_controller()
    panel = window.panel
    assert shown_totals(window) == totals_text(30, 90, 3)
    run(controller, clock, 30)
    assert shown_totals(window) == totals_text(60, 90, 3)
    clock.run(24 * 60 * MINUTE - 90 * SECOND)
    user.drawing = True
    controller.tick()
    run(controller, clock, 89)
    assert shown_totals(window) == totals_text(61, 91, 4)
    run(controller, clock, 1)
    assert shown_totals(window) == NOTHING
    run(controller, clock, 59)
    assert shown_totals(window) == totals_text(0, 0, 1)
    run(controller, clock, 1)
    assert shown_totals(window) == totals_text(1, 1, 1)


def test_wrong_system_time_only_makes_the_totals_unknown(
    window, make_controller, store, clock, noon
):
    add_records(store, noon)
    # Windows cannot convert this to a local date.
    clock.wall = round(datetime(2500, 1, 1).timestamp() * 1000) * 2
    controller = make_controller()
    panel = window.panel
    assert shown_totals(window) == UNKNOWN
    panel.start_button.click()
    run(controller, clock, 5)
    controller.set_timing(True, False, 5)
    assert panel.time.text() == "0:00:05"
    assert panel.status.text() == STRINGS["timer.running"]
    assert shown_totals(window) == UNKNOWN
    clock.wall = noon
    run(controller, clock, 1)
    assert shown_totals(window) == totals_text(58, 178, 2)


def test_everything_else_is_updated_even_if_the_totals_fail(
    window, panel, controller, store, clock, user, path, monkeypatch
):
    def fail():
        raise RuntimeError("problem")

    def tick(seconds):
        for _ in range(seconds):
            clock.run(SECOND)
            controller.tick_timer.stop()
            with pytest.raises(RuntimeError):
                controller.tick()
            assert controller.tick_timer.isActive()

    refreshed, errors = [], []
    controller.refreshed.connect(lambda *args: refreshed.append(args))
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args[1]))
    assert shown_totals(window) == NOTHING
    monkeypatch.setattr(controller._session, "totals", fail)
    user.drawing = True
    tick(SAVE_EVERY + 5)
    # The old numbers may be wrong.
    assert shown_totals(window) == UNKNOWN
    time = format_time((SAVE_EVERY + 4) * SECOND)
    assert panel.auto_time.text() == window.bar.time.text() == time
    assert recording(controller)
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert refreshed[-1] == (True, False)
    assert automatic(path) >= (SAVE_EVERY - 1) * SECOND

    fail_to_save(monkeypatch, store, False, True)
    tick(SAVE_EVERY)
    (error,) = save_errors(False, True, ["timer.save_failed", "auto.save_failed"])
    assert seen(panel.auto_status) == error
    assert window.bar.today.text() == STRINGS["bar.save_failed"]
    assert refreshed[-1] == (True, True)

    assert errors == []
    select(panel)
    panel.start_button.click()
    assert [str(problem) for problem in errors] == ["problem"] * 3
    assert selected(panel) == SELECTED
    assert panel.start_button.text() == STRINGS["timer.pause"]
    assert not recording(controller)
    tick(3)
    assert times(window) == {"0:00:03"}
    fail_to_save(monkeypatch, store, False, False)
    tick(1)
    # Both are selected, but there is only room for the step.
    assert window.bar.today.text() == said("bar.today", STEPS[1], time=UNKNOWN[0])


def test_records_from_a_newer_version_are_reported_and_not_changed(path):
    RecordStore(path).close()
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA user_version = 999")
    connection.close()
    content = path.read_bytes()
    assert error_text(open_error(path)) == STRINGS["error.newer"]
    assert path.read_bytes() == content


def test_records_that_stay_in_use_are_reported_and_unlocked(path, monkeypatch):
    RecordStore(path).close()
    other = sqlite3.connect(path)

    def load(self):
        other.execute("BEGIN EXCLUSIVE")
        return real_load(self)

    real_load = RecordStore.load_unfinished
    monkeypatch.setattr(RecordStore, "load_unfinished", load)
    # Keep the error, because it keeps the failed store alive.
    error = open_error(path)
    assert error_text(error) == STRINGS["error.busy"]
    other.close()
    RecordStore(path).close()


@pytest.mark.parametrize(
    ("code", "key"),
    [
        (sqlite3.SQLITE_BUSY, "error.busy"),
        (sqlite3.SQLITE_BUSY_RECOVERY, "error.busy"),
        (sqlite3.SQLITE_LOCKED, "error.busy"),
        (sqlite3.SQLITE_CORRUPT, "error.damaged"),
        (sqlite3.SQLITE_CORRUPT_INDEX, "error.damaged"),
        (sqlite3.SQLITE_NOTADB, "error.damaged"),
        (sqlite3.SQLITE_FULL, "error.full"),
        (sqlite3.SQLITE_READONLY, "error.read_only"),
        (sqlite3.SQLITE_READONLY_DBMOVED, "error.read_only"),
    ],
)
def test_database_errors_are_explained(code, key):
    error = sqlite3.DatabaseError("details")
    error.sqlite_errorcode = code
    assert error_text(error) == STRINGS[key]


def test_other_errors_are_shown_as_they_are():
    assert "disk problem" in error_text(sqlite3.OperationalError("disk problem"))


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("automatic", [False, True])
def test_cards_follow_the_switches(panel, controller, manual, automatic):
    controller.set_timing(manual, automatic, 5)
    assert panel.manual_card.isHidden() != manual
    assert panel.auto_card.isHidden() != automatic
    assert panel.timing_off.isHidden() == (manual or automatic)
    if not manual and not automatic:
        assert panel.timing_off.text() == STRINGS["timing.off"]


@MANUAL
@BOTH
def test_errors_of_a_hidden_card_are_shown_in_the_other_or_instead_of_both(
    panel, controller, store, clock, user, monkeypatch, manual, auto
):
    keys = ["timer.save_failed", "auto.save_failed"]
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    fail_to_save(monkeypatch, store, manual, auto)
    # This tries to save the automatic time.
    panel.start_button.click()
    run(controller, clock, 2 * SAVE_EVERY)
    controller.set_timing(True, False, 5)
    errors = save_errors(manual, auto, keys)
    # The automatic card is hidden.
    assert seen(panel.status) == "\n".join(errors or [STRINGS["timer.running"]])
    controller.set_timing(False, False, 5)
    run(controller, clock, 1)
    assert seen(panel.timing_off) == "\n".join([STRINGS["timing.off"], *errors])
    controller.set_timing(True, True, 5)
    manual_errors = save_errors(manual, False, keys) or [STRINGS["timer.paused"]]
    assert panel.status.text() == "\n".join(manual_errors)
    auto_errors = save_errors(False, auto, keys) or [STRINGS["auto.inactive"]]
    assert seen(panel.auto_status) == "\n".join(auto_errors)


def auto_buttons(panel):
    """Return which buttons of the automatic card can be used."""
    return [
        name
        for name in ("finish", "undo", "reset")
        if not getattr(panel, f"auto_{name}_button").isHidden()
    ]


def test_finishing_automatic_time_saves_it_and_starts_from_zero(
    panel, controller, clock, user, path, check
):
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 30)
    panel.auto_finish_button.click()
    saved = STRINGS["auto.saved"].format(time="0:00:30")
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == saved
    # Like manual timing, it deselects the options.
    assert selected(panel) == [[], []]
    assert automatic(path) == 30 * SECOND
    # The message stays until there is drawing again.
    user.drawing = False
    run(controller, clock, 3)
    assert panel.auto_status.text() == saved
    user.drawing = True
    run(controller, clock, 1)
    check("0:00:00", "auto.active", "start", "finish", "reset")
    panel.auto_finish_button.click()
    assert panel.auto_status.text() == STRINGS["timer.nothing"]


def test_resetting_automatic_time_can_be_undone(
    panel, controller, clock, user, path
):
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 20)
    user.drawing = False
    run(controller, clock, 1)
    assert auto_buttons(panel) == ["finish", "reset"]
    panel.auto_reset_button.click()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["timer.reset_done"]
    assert selected(panel) == [[], []]
    assert automatic(path) == 0
    # Undo is not where Reset is, so a double click cannot undo.
    assert auto_buttons(panel) == ["undo", "reset"]
    run(controller, clock, 2)
    panel.auto_undo_button.click()
    assert panel.auto_time.text() == "0:00:21"
    assert panel.auto_status.text() == STRINGS["auto.inactive"]
    assert selected(panel) == SELECTED
    assert automatic(path) == 21 * SECOND
    assert auto_buttons(panel) == ["finish", "reset"]


def test_undo_of_automatic_time_expires(panel, controller, clock, user):
    user.drawing = True
    controller.tick()
    run(controller, clock, 5)
    user.drawing = False
    run(controller, clock, 1)
    panel.auto_reset_button.click()
    run(controller, clock, UNDO_MS // SECOND)
    assert auto_buttons(panel) == ["finish", "reset"]
    assert panel.auto_status.text() == STRINGS["auto.inactive"]
    # A click that was already on its way.
    controller._run(controller._auto_undo, auto=True)
    assert panel.auto_status.text() == STRINGS["timer.undo_expired"]
    assert panel.auto_time.text() == "0:00:00"


def test_a_failed_reset_of_automatic_time_keeps_it_and_says_why(
    panel, controller, store, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    user.drawing = False
    run(controller, clock, 1)
    store.problem = "before"
    panel.auto_reset_button.click()
    store.problem = None
    failed = STRINGS["timer.failed"].format(reason="disk problem")
    assert panel.auto_status.text() == failed
    assert panel.auto_time.text() == format_time((SAVE_EVERY + 3) * SECOND)
    assert auto_buttons(panel) == ["finish", "reset"]
    assert automatic(path) > 0


def test_starting_manual_timing_says_that_automatic_time_was_saved(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 12)
    panel.start_button.click()
    assert panel.auto_time.text() == "0:00:00"
    saved = STRINGS["auto.saved"].format(time="0:00:12")
    assert panel.auto_status.text() == saved
    assert automatic(path) == 12 * SECOND
    # Not if there was nothing to save.
    panel.start_button.click()
    panel.start_button.click()
    assert panel.auto_status.text() == saved
    panel.finish_button.click()
    panel.start_button.click()
    assert panel.auto_status.text() == saved


def test_continuing_by_itself_says_that_automatic_time_was_saved(
    panel, controller, clock, user, path
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.start_button.click()
    user.drawing = True
    controller.tick()
    run(controller, clock, 12)
    assert panel.auto_time.text() == "0:00:12"
    # Now the manual time that is paused follows the drawing.
    controller._session.set_following(True)
    run(controller, clock, 1)
    assert panel.start_button.text() == STRINGS["timer.pause"]
    assert panel.auto_time.text() == "0:00:00"
    saved = STRINGS["auto.saved"].format(time="0:00:12")
    assert panel.auto_status.text() == saved
    assert automatic(path) == 12 * SECOND
    # Not if there was nothing to save.
    user.drawing = False
    run(controller, clock, 1)
    assert panel.start_button.text() == STRINGS["timer.resume"]
    panel.auto_finish_button.click()
    assert panel.auto_status.text() != saved
    shown = panel.auto_status.text()
    user.drawing = True
    run(controller, clock, 1)
    assert panel.start_button.text() == STRINGS["timer.pause"]
    assert panel.auto_status.text() == shown


def test_what_was_said_about_manual_time_ends_once_it_continues_by_itself(
    panel, controller, store, clock, user
):
    controller._session.set_following(True)
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    panel.finish_button.click()
    store.problem = None
    failed = STRINGS["timer.failed"].format(reason="disk problem")
    assert panel.status.text() == failed
    # It stays while the time does.
    run(controller, clock, 3)
    assert panel.status.text() == failed
    assert panel.start_button.text() == STRINGS["timer.resume"]
    user.drawing = True
    run(controller, clock, 1)
    assert panel.start_button.text() == STRINGS["timer.pause"]
    assert panel.status.text() == STRINGS["timer.running"]
    user.drawing = False
    run(controller, clock, 1)
    assert panel.start_button.text() == STRINGS["timer.resume"]
    assert panel.status.text() == STRINGS["timer.paused"]


def test_message_of_the_automatic_card_disappears_when_it_is_turned_off(
    panel, controller, clock, user
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    panel.auto_finish_button.click()
    controller.set_timing(True, False, 5)
    assert panel.status.text() == ""
    controller.set_timing(True, True, 5)
    assert panel.auto_status.text() == STRINGS["auto.inactive"]


def test_finishing_automatic_time_that_cannot_be_saved_only_shows_the_error(
    panel, controller, store, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 4)
    user.drawing = False
    run(controller, clock, 1)
    store.problem = "before"
    panel.auto_finish_button.click()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text().startswith(
        STRINGS["auto.save_failed"].format(reason="")
    )
    store.problem = None
    run(controller, clock, 1)
    assert panel.auto_status.text() == STRINGS["auto.inactive"]
    assert automatic(path) == 5 * SECOND


def test_double_clicking_reset_of_automatic_time_does_not_undo(
    window, panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 5)
    user.drawing = False
    run(controller, clock, 1)
    double_click(window, panel.auto_reset_button)
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["timer.reset_done"]
    assert auto_buttons(panel) == ["undo", "reset"]
    assert automatic(path) == 0


def test_no_word_about_automatic_time_while_its_card_is_hidden(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    controller.set_timing(True, False, 5)
    panel.start_button.click()
    # It was still saved.
    assert automatic(path) == 30 * SECOND
    assert panel.status.text() == STRINGS["timer.running"]
    run(controller, clock, 5)
    panel.start_button.click()
    assert panel.status.text() == STRINGS["timer.paused"]
    panel.finish_button.click()
    assert panel.status.text() == STRINGS["timer.saved"].format(time="0:00:05")
    controller.set_timing(False, False, 5)
    assert panel.timing_off.text() == STRINGS["timing.off"]


def test_finishing_while_too_many_sessions_wait_keeps_the_time(
    panel, controller, store, clock, user
):
    store.problem = "before"
    user.drawing = True
    controller.tick()
    run(controller, clock, 2)
    for _ in range(MAX_UNSAVED - 1):
        clock.run(60 * MINUTE)
        controller.tick()
        run(controller, clock, 2)
    user.drawing = False
    run(controller, clock, 1)
    time = panel.auto_time.text()
    assert time != "0:00:00"
    panel.auto_finish_button.click()
    assert panel.auto_time.text() == time
    # Only the error explains it.
    assert panel.auto_status.text().startswith(
        STRINGS["auto.save_failed"].format(reason="")
    )
    assert "\n" not in panel.auto_status.text()


def test_undoing_both_resets_brings_back_the_options(panel, controller, clock, user):
    select(panel)
    panel.start_button.click()
    run(controller, clock, 10)
    panel.start_button.click()
    user.drawing = True
    controller.tick()
    run(controller, clock, 10)
    user.drawing = False
    run(controller, clock, 1)
    # In the other order, the options stay deselected, because undoing the
    # manual reset restores what it removed, which was nothing.
    resets = [panel.reset_button, panel.auto_reset_button]
    undos = [panel.undo_button, panel.auto_undo_button]
    for button in resets:
        button.click()
        assert selected(panel) == [[], []]
    for button in undos:
        button.click()
    assert selected(panel) == SELECTED
    assert panel.time.text() == "0:00:10"
    assert panel.auto_time.text() == "0:00:11"


def test_undo_of_automatic_time_also_brings_back_only_a_category(
    panel, controller, clock, user
):
    pick(panel, CATEGORIES[2])
    user.drawing = True
    controller.tick()
    run(controller, clock, 5)
    user.drawing = False
    run(controller, clock, 1)
    panel.auto_reset_button.click()
    assert selected(panel) == [[], []]
    panel.auto_undo_button.click()
    assert selected(panel) == [[CATEGORIES[2]], []]


def bar(window):
    return window.bar.time.text(), window.bar.today.text()


def whole_bar(window):
    """Return the same with the text of the user between them, if it has one."""
    status = window.bar.status
    assert status.isHidden() == (status.text() == "")
    return window.bar.time.text(), status.text(), window.bar.today.text()


@pytest.mark.parametrize("state", ["expanded", "collapsed", "hidden"])
def test_bar_shows_the_running_timer_or_the_one_that_ran_last(
    window, panel, controller, clock, user, state
):
    if state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.hide()
    assert bar(window) == ("0:00:00", TODAY)
    panel.start_button.click()
    run(controller, clock, 5)
    assert bar(window) == ("0:00:05", MANUAL_TODAY)
    panel.start_button.click()
    # At once, without waiting for the next tick.
    assert bar(window) == ("0:00:05", TODAY)
    user.drawing = True
    controller.tick()
    assert bar(window) == ("0:00:00", AUTO_TODAY)
    run(controller, clock, 2)
    assert bar(window) == ("0:00:02", AUTO_TODAY)
    user.drawing = False
    run(controller, clock, 1)
    # Even though the manual time is longer.
    assert bar(window) == ("0:00:03", TODAY)
    run(controller, clock, 5 * 60 + 1)
    assert bar(window) == ("0:00:03", TODAY)
    panel.start_button.click()
    assert bar(window) == ("0:00:05", MANUAL_TODAY)
    run(controller, clock, 1)
    panel.finish_button.click()
    assert bar(window) == ("0:00:00", TODAY)
    assert panel.auto_time.text() == "0:00:00"


def test_bar_shows_the_running_time_while_saving_fails(
    window, panel, controller, store, clock, user
):
    # Not a text of the user either.
    controller.set_texts(texts(running=["R"], active=["A"]))
    user.drawing = True
    controller.tick()
    store.problem = "before"
    run(controller, clock, SAVE_EVERY + 1)
    time = format_time((SAVE_EVERY + 1) * SECOND)
    assert whole_bar(window) == (time, "", STRINGS["bar.save_failed"])
    panel.start_button.click()
    run(controller, clock, 2)
    assert bar(window) == ("0:00:02", STRINGS["bar.save_failed"])
    store.problem = None
    controller.tick()
    assert whole_bar(window) == ("0:00:02", "R", TODAY)


def test_resets_do_not_change_which_time_the_bar_shows(
    window, panel, controller, clock, user
):
    panel.start_button.click()
    run(controller, clock, 5)
    panel.start_button.click()
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    user.drawing = False
    run(controller, clock, 1)
    assert bar(window) == ("0:00:04", TODAY)
    panel.reset_button.click()
    assert bar(window) == ("0:00:04", TODAY)
    run(controller, clock, UNDO_MS // SECOND - 1)
    panel.undo_button.click()
    assert bar(window) == ("0:00:04", TODAY)
    assert panel.time.text() == "0:00:05"
    panel.auto_reset_button.click()
    assert bar(window) == ("0:00:00", TODAY)
    panel.auto_undo_button.click()
    assert bar(window) == ("0:00:04", TODAY)

    # The same while manual timing ran last.
    panel.start_button.click()
    run(controller, clock, 1)
    panel.start_button.click()
    assert bar(window) == ("0:00:06", TODAY)
    panel.reset_button.click()
    assert bar(window) == ("0:00:00", TODAY)
    run(controller, clock, UNDO_MS // SECOND)
    assert panel.undo_button.isHidden()
    assert bar(window) == ("0:00:00", TODAY)


def test_bar_shows_the_only_timer_that_is_on(window, panel, controller, clock, user):
    panel.start_button.click()
    run(controller, clock, 2)
    panel.start_button.click()
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    user.drawing = False
    run(controller, clock, 1)
    assert bar(window) == ("0:00:04", TODAY)
    controller.set_timing(True, False, 5)
    assert bar(window) == ("0:00:02", TODAY)
    # With both off, the one that ran last.
    controller.set_timing(False, False, 5)
    assert bar(window) == ("0:00:04", TODAY)
    controller.set_timing(True, True, 5)
    assert bar(window) == ("0:00:04", TODAY)

    panel.start_button.click()
    run(controller, clock, 1)
    assert bar(window) == ("0:00:03", MANUAL_TODAY)
    # Turning manual timing off pauses it.
    controller.set_timing(False, True, 5)
    assert bar(window) == ("0:00:00", TODAY)
    controller.set_timing(False, False, 5)
    assert bar(window) == ("0:00:03", TODAY)
    controller.set_timing(True, True, 5)
    assert bar(window) == ("0:00:03", TODAY)


@pytest.mark.parametrize("state", ["expanded", "collapsed"])
@pytest.mark.parametrize(
    ("width", "form"),
    # It is never this narrow, but then it would only show the total.
    [(150, None), (BAR_SIZE.width(), ""), (260, "_full")],
)
def test_bar_says_as_much_about_the_running_timer_as_fits(
    window, panel, controller, clock, user, state, width, form
):
    window._bar_size = QSize(width, BAR_SIZE.height())
    window.toggle()
    if state == "expanded":
        window.toggle()
    auto, manual = (
        STRINGS["bar.today" if form is None else f"bar.{kind}{form}"].format(
            time=NO_MINUTES
        )
        for kind in ("auto", "manual")
    )
    user.drawing = True
    controller.tick()
    assert bar(window) == ("0:00:00", auto)
    panel.start_button.click()
    run(controller, clock, 1)
    assert bar(window) == ("0:00:01", manual)
    panel.start_button.click()
    assert bar(window) == ("0:00:01", TODAY)


def said(key, selected, time=NO_MINUTES):
    """Return what the bar says with this about the selected options."""
    return STRINGS[f"{key}_selected"].format(selected=selected, time=time)


def both(category, step):
    return STRINGS["bar.both"].format(category=category, step=step)


@pytest.mark.parametrize(
    "key", ["today", "auto", "manual", "auto_full", "manual_full"]
)
def test_texts_of_the_bar_only_add_what_is_selected_before_the_total(key):
    total = STRINGS["bar.today"]
    added = "{selected}" + GAP + total
    assert STRINGS[f"bar.{key}_selected"] == STRINGS[f"bar.{key}"].replace(total, added)
    assert STRINGS[f"bar.{key}_selected"].endswith(added)
    # The name of the timing is a part of its own too.
    assert key == "today" or STRINGS[f"bar.{key}"].endswith(GAP + total)
    assert STRINGS[f"bar.{key}"].count(GAP) == (key != "today")
    # A dot is only between the names. The category comes first, like in the
    # panel.
    assert "\N{MIDDLE DOT}" not in STRINGS[f"bar.{key}"]
    assert STRINGS["bar.both"] == "{category} \N{MIDDLE DOT} {step}"


# What the bar says at each width while no time is running, and while some
# is: with which text about the timing, and which of the selected names.
ONLY_TOTAL = (150, None, None, None, None)
SAID = [
    # It is never this narrow, but then it would only show the total.
    ONLY_TOTAL,
    # At first, there is room for one name, or for the kind of timing.
    (BAR_SIZE.width(), "step", ("today", "step"), "one", ("today", "one")),
    (230, "both", ("today", "both"), "one", ("{kind}", "one")),
    # Without the last character that it had, the long one fits earlier.
    (260, "both", ("{kind}", "both"), "one", ("{kind}_full", "one")),
    (270, "both", ("{kind}", "both"), "one", ("{kind}_full", "one")),
    (300, "both", ("{kind}_full", "both"), "one", ("{kind}_full", "one")),
]


@pytest.mark.parametrize("state", ["expanded", "collapsed"])
@pytest.mark.parametrize("selection", ["both", "step", "category"])
@pytest.mark.parametrize("case", SAID, ids=lambda case: str(case[0]))
def test_bar_says_what_is_selected_rather_than_the_kind_of_timing(
    window, panel, controller, clock, user, state, selection, case
):
    width = case[0]
    idle, running = case[1:3] if selection == "both" else case[3:5]
    window._bar_size = QSize(width, BAR_SIZE.height())
    window.toggle()
    if state == "expanded":
        window.toggle()
    assert bar(window) == ("0:00:00", TODAY)
    category = CATEGORIES[0] if selection != "step" else ""
    step = STEPS[1] if selection != "category" else ""
    names = {"both": both(category, step), "step": step, "one": step or category}

    def text(expected, kind=None):
        if case is ONLY_TOTAL:
            return TODAY
        key, shown = expected
        return said(f"bar.{key}".format(kind=kind), names[shown])

    pick(panel, category, step)
    assert selected(panel) == [[category] * bool(category), [step] * bool(step)]
    # Also while no time is running, because it says what time will be.
    assert bar(window) == ("0:00:00", text(("today", idle)))
    user.drawing = True
    controller.tick()
    assert bar(window) == ("0:00:00", text(running, "auto"))
    panel.start_button.click()
    run(controller, clock, 1)
    assert bar(window) == ("0:00:01", text(running, "manual"))
    panel.start_button.click()
    assert bar(window) == ("0:00:01", text(("today", idle)))
    # Without any, it is as it was.
    pick(panel, category, step)
    assert selected(panel) == [[], []]
    assert bar(window) == ("0:00:01", TODAY)


def test_bar_says_another_option_as_soon_as_it_is_selected(window, panel):
    window._bar_size = QSize(230, BAR_SIZE.height())
    window.toggle()
    select(panel)
    assert bar(window) == ("0:00:00", said("bar.today", both(CATEGORIES[0], STEPS[1])))
    panel.step_buttons[2].click()
    assert bar(window) == ("0:00:00", said("bar.today", both(CATEGORIES[0], STEPS[2])))
    panel.category_buttons[3].click()
    assert bar(window) == ("0:00:00", said("bar.today", both(CATEGORIES[3], STEPS[2])))
    panel.step_buttons[2].click()
    assert bar(window) == ("0:00:00", said("bar.today", CATEGORIES[3]))


LONG = "name with 20 letters"


@pytest.mark.parametrize("row", [0, 1], ids=["category", "step"])
@pytest.mark.parametrize(
    ("name", "shown"),
    [
        # Braces are not places for something else.
        ("{time}", "{time}"),
        ("{step}", "{step}"),
        ("{}", "{}"),
        ("{0}", "{0}"),
        ("a{b", "a{b"),
        ("a}b", "a}b"),
        ("{{x}}", "{{x}}"),
        ("%s", "%s"),
        # Too long for the bar as it is at first: then the kind of timing.
        (LONG, None),
        ("x" * 20, None),
    ],
)
def test_bar_says_options_with_any_name_if_they_fit(
    window, panel, controller, user, row, name, shown
):
    assert len(LONG) == 20
    controller.set_options(Options({"A": None, name: None}, ["x", name]))
    window.toggle()
    rows(panel)[row][1].click()
    assert selected(panel)[row] == [name]
    expected = TODAY if shown is None else f"{shown}{GAP}{TODAY}"
    assert bar(window) == ("0:00:00", expected)
    user.drawing = True
    controller.tick()
    assert bar(window) == ("0:00:00", AUTO_TODAY if shown is None else expected)


@pytest.mark.parametrize(
    ("category", "step"),
    [("{time}", "{b}}"), ("{selected}", "{category}"), ("{step}", "{{time}}")],
)
def test_bar_says_both_names_as_they_are(window, panel, controller, category, step):
    controller.set_options(Options({"A": None, category: None}, ["x", step]))
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    pick(panel, category, step)
    dot = "\N{MIDDLE DOT}"
    assert bar(window) == ("0:00:00", f"{category} {dot} {step}{GAP}{TODAY}")


@pytest.mark.parametrize(
    ("category", "step", "shown"),
    [
        # If both do not fit, then the step, or else the category.
        (CATEGORIES[0], STEPS[1], STEPS[1]),
        (CATEGORIES[0], LONG, CATEGORIES[0]),
        (LONG, STEPS[1], STEPS[1]),
        (LONG, LONG, None),
    ],
    ids=["short", "long step", "long category", "long"],
)
def test_bar_says_the_step_or_else_the_category_if_both_do_not_fit(
    window, panel, controller, user, category, step, shown
):
    controller.set_options(Options({"B": None, category: None}, ["y", step]))
    assert window.bar.width() < 200
    window.toggle()
    pick(panel, category, step)
    assert selected(panel) == [[category], [step]]
    expected = TODAY if shown is None else said("bar.today", shown)
    assert bar(window) == ("0:00:00", expected)
    user.drawing = True
    controller.tick()
    assert bar(window) == ("0:00:00", AUTO_TODAY if shown is None else expected)


def test_bar_says_that_saving_failed_rather_than_what_is_selected(
    window, panel, controller, store, clock, user, monkeypatch
):
    window.toggle()
    select(panel)
    user.drawing = True
    controller.tick()
    assert bar(window) == ("0:00:00", said("bar.today", STEPS[1]))
    fail_to_save(monkeypatch, store, False, True)
    run(controller, clock, 2 * SAVE_EVERY)
    assert window.bar.today.text() == STRINGS["bar.save_failed"]


def test_bar_does_not_say_what_is_not_selected_any_more(
    window, panel, controller, clock
):
    window._bar_size = QSize(230, BAR_SIZE.height())
    window.toggle()
    select(panel)
    panel.start_button.click()
    run(controller, clock, 3)
    chosen = both(CATEGORIES[0], STEPS[1])
    assert bar(window) == ("0:00:03", said("bar.today", chosen))
    # Finishing deselects them.
    panel.finish_button.click()
    assert selected(panel) == [[], []]
    assert bar(window) == ("0:00:00", TODAY)
    # And so does removing them from the options.
    select(panel)
    assert bar(window) == ("0:00:00", said("bar.today", chosen))
    controller.set_options(Options(DEFAULT.categories, [STEPS[0], *STEPS[2:]]))
    assert bar(window) == ("0:00:00", said("bar.today", CATEGORIES[0]))
    categories = {name: None for name in CATEGORIES[1:]}
    controller.set_options(Options(categories, [STEPS[0], *STEPS[2:]]))
    assert bar(window) == ("0:00:00", TODAY)


# Changing saved records, for the page of records.


def test_changing_a_record_of_automatic_time_that_is_going_on_says_it_was_saved(
    panel, controller, clock, user, path
):
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    controller.edit_record(record, "B", "", None, None)
    assert recorded(path) == {("B", ""): 30 * SECOND}
    # The window follows with the next tick, which is not drawing yet.
    controller.tick()
    saved = STRINGS["auto.saved"].format(time="0:00:30")
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == saved
    assert selected(panel) == [[], []]
    assert [card[0] for card in cards(panel)] == ["B"]
    # Like after the button, it stays until there is drawing again.
    user.drawing = False
    run(controller, clock, 3)
    assert panel.auto_status.text() == saved
    user.drawing = True
    run(controller, clock, 2)
    assert panel.auto_status.text() == STRINGS["auto.active"]


def test_changing_another_record_says_nothing_and_leaves_the_timing(
    panel, controller, clock, user, path
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    (manual,) = controller._session.load_records(5)
    # Without automatic time.
    controller.edit_record(manual, "A", "", None, None)
    controller.tick()
    assert panel.auto_status.text() == STRINGS["auto.inactive"]
    assert recorded(path) == {("A", ""): MINUTE}
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 12)
    manual = controller._session.load_records(5)[-1]
    assert manual.source == Source.MANUAL
    controller.edit_record(manual, "B", "y", None, None)
    assert recorded(path)["B", "y"] == MINUTE
    controller.tick()
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert panel.auto_time.text() == "0:00:12"
    assert selected(panel) == SELECTED
    assert [card[0] for card in cards(panel)][-1] == "B · y"


def test_automatic_time_that_was_finished_for_a_change_is_said_if_that_fails(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    # Not what is saved, but of the session that is going on.
    with pytest.raises(RecordChangedError):
        controller.edit_record(record._replace(step="other"), "B", "", None, None)
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:30")
    assert recorded(path) == {("", ""): 30 * SECOND}


def test_changing_a_record_passes_on_what_is_wrong(
    panel, controller, store, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    (record,) = controller._session.load_records(5)
    # It cannot be finished now, so it can still be saved again.
    store.problem = "before"
    with pytest.raises(UnsavedSessionError):
        controller.edit_record(record, "B", "", None, None)
    controller.tick()
    # Only what is wrong with saving, not that it was saved.
    failed = STRINGS["auto.save_failed"].format(reason="")
    assert panel.auto_status.text().startswith(failed)
    store.problem = None
    controller.tick()
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert ("B", "") not in recorded(path)
    with pytest.raises(RecordChangedError):
        controller.edit_record(record._replace(category="other"), "B", "", None, None)


def test_page_of_records_changes_what_automatic_timing_is_recording(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    page = RecordsPage(
        controller._session.load_records, settings, controller.edit_record
    )
    # Like in the app.
    controller.records_changed.connect(page.changed)
    page.resize(580, 520)
    page.show()
    user.drawing = True
    controller.tick()
    # Two records of one session, and not all of its time is saved yet.
    pick(panel, "A", "x")
    run(controller, clock, SAVE_EVERY + 2)
    pick(panel, "B", "")
    run(controller, clock, SAVE_EVERY + 2)

    def shown():
        return [(row.title.text(), row.record.duration_ms) for row in page.rows]

    nothing = STRINGS["records.nothing"]
    assert shown() == [
        ("B · x", 6 * SECOND),
        ("A · x", 12 * SECOND),
        (nothing, SECOND),
    ]
    page.rows[0].edit.click()
    editor = page.editor
    names = [button.text() for button in editor.category_buttons]
    editor.category_buttons[names.index("C")].click()
    editor.save_button.click()
    QApplication.processEvents()
    # The page shows it at once, with all of the time.
    changed = [("C · x", 11 * SECOND), ("A · x", 12 * SECOND), (nothing, SECOND)]
    assert shown() == changed
    assert page.editor is None
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert recorded(path) == {
        ("C", "x"): 11 * SECOND,
        ("A", "x"): 12 * SECOND,
        ("", ""): SECOND,
    }
    # The other window follows with its next tick.
    assert panel.auto_time.text() == "0:00:24"
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:24")
    assert selected(panel) == [[], []]
    assert [card[0] for card in cards(panel)] == ["C · x", "A · x", nothing]
    # More drawing is another session, and the change stays.
    run(controller, clock, SAVE_EVERY + 2)
    assert [title for title, _ in shown()] == [nothing, "C · x", "A · x", nothing]
    assert shown()[1:] == changed
    page.close()
    page.deleteLater()


def test_page_of_records_finds_a_record_whose_number_changed_when_it_was_finished(
    panel, controller, store, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    numbers = []

    def edit(record, *given):
        numbers.append(record.id)
        controller.edit_record(record, *given)

    page = RecordsPage(controller._session.load_records, settings, edit)
    controller.records_changed.connect(page.changed)
    page.resize(580, 520)
    page.show()
    page.activateWindow()
    # Two sessions that cannot be saved at first. When they can, the later
    # one is saved first, and so has the lower number.
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    store.problem = "before"
    run(controller, clock, SAVE_EVERY + 2)
    user.drawing = False
    clock.run(60 * MINUTE)
    controller.tick()
    user.drawing = True
    controller.tick()
    run(controller, clock, 3)
    store.problem = None
    # The second tick is time of the later session that is not saved yet.
    run(controller, clock, 2)

    def shown():
        return [
            (row.record.id, row.title.text(), row.record.duration_ms)
            for row in page.rows
        ]

    nothing = STRINGS["records.nothing"]
    assert shown() == [(1, nothing, 4 * SECOND), (2, nothing, 15 * SECOND)]
    earlier = page.rows[1].record
    page.rows[0].edit.click()
    editor = page.editor
    names = [button.text() for button in editor.category_buttons]
    editor.category_buttons[names.index("C")].click()
    editor.save_button.click()
    QApplication.processEvents()
    # Finishing its session saved it again, after the other one. So it was
    # not what the page had read, and was found again.
    assert numbers == [1, 3]
    assert shown() == [(3, "C", 5 * SECOND), (2, nothing, 15 * SECOND)]
    assert page.rows[1].record == earlier
    assert recorded(path) == {("C", ""): 5 * SECOND, ("", ""): 15 * SECOND}
    assert page.editor is None
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert QApplication.focusWidget() is page.rows[0].edit
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:05")
    page.close()
    page.deleteLater()


def test_page_of_records_keeps_the_time_drawn_while_its_editor_was_open(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    page = RecordsPage(
        controller._session.load_records, settings, controller.edit_record
    )
    controller.records_changed.connect(page.changed)
    page.resize(580, 620)
    page.show()
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    page.rows[0].edit.click()
    editor = page.editor
    read = editor.record
    assert read.duration_ms < (SAVE_EVERY + 2) * SECOND
    # The user goes on drawing, and then only changes the start.
    run(controller, clock, 20)
    assert page.editor is editor
    editor.start_field.setTime(QTime(9, 0))
    editor.save_button.click()
    QApplication.processEvents()
    (saved,) = controller._session.load_records(5)
    start = at_time_of_day(read.started_at, 9, 0)
    duration = (SAVE_EVERY + 22) * SECOND
    assert saved[5:] == (read.day, start, start + duration, duration)
    assert page.editor is None
    assert not any(bar.isVisible() for bar in page.problems.values())
    page.close()
    page.deleteLater()


def test_page_of_records_saves_a_time_that_ends_after_midnight_as_two_records(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    page = RecordsPage(
        controller._session.load_records, settings, controller.edit_record
    )
    controller.records_changed.connect(page.changed)
    page.resize(580, 620)
    page.show()
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    page.rows[0].edit.click()
    editor = page.editor
    read = editor.record
    editor.start_field.setTime(QTime(23, 50))
    editor.duration_field.setTime(QTime(0, 30))
    assert editor.end.text() == "结束 次日 00:20，将拆成两条记录"
    editor.save_button.click()
    QApplication.processEvents()
    first, second = sorted(controller._session.load_records(5), key=lambda r: r[6])
    start = at_time_of_day(read.started_at, 23, 50)
    midnight = start + 10 * MINUTE
    assert first[:2] == read[:2] and second[1:5] == first[1:5]
    assert first[5:] == (read.day, start, midnight, 10 * MINUTE)
    next_day = datetime.fromtimestamp(midnight / 1000).date().isoformat()
    assert second[5:] == (next_day, midnight, midnight + 20 * MINUTE, 20 * MINUTE)
    assert page.editor is None
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert sorted(row.record for row in page.rows) == sorted([first, second])
    assert recorded(path) == {("", ""): 30 * MINUTE}
    page.close()
    page.deleteLater()


def at_time_of_day(ms, hours, minutes):
    """Return a time of the local day of another one."""
    day = datetime.fromtimestamp(ms / 1000).date()
    moment = datetime.combine(day, datetime.min.time())
    moment += timedelta(hours=hours, minutes=minutes)
    return round(moment.timestamp() * 1000)


def test_other_times_of_automatic_time_that_is_going_on_are_saved_after_it(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    start = at_time_of_day(record.started_at, 9, 0)
    controller.edit_record(record, "B", "", start, 20 * MINUTE)
    (edited,) = controller._session.load_records(5)
    assert edited[3:] == ("B", "", record.day, start, start + 20 * MINUTE, 20 * MINUTE)
    assert recorded(path) == {("B", ""): 20 * MINUTE}
    # Its time was saved first, like with the button, and then changed.
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:30")
    assert selected(panel) == [[], []]
    assert [card[0] for card in cards(panel)] == ["B"]


def test_automatic_time_that_was_finished_for_a_time_that_is_not_valid_is_said(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    with pytest.raises(ValueError, match="not valid"):
        controller.edit_record(record, "B", "", record.started_at, 0)
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:30")
    assert recorded(path) == {("", ""): 30 * SECOND}


def test_page_of_records_adds_a_record_that_the_panel_shows(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    session = controller._session
    page = RecordsPage(
        session.load_records, settings, controller.edit_record, add=session.add_record
    )
    controller.records_changed.connect(page.changed)
    page.resize(580, 620)
    page.show()
    page.add_button.click()
    editor = page.editor
    names = [button.text() for button in editor.category_buttons]
    editor.category_buttons[names.index("C")].click()
    editor.start_field.setTime(QTime(9, 0))
    editor.duration_field.setTime(QTime(0, 45))
    editor.save_button.click()
    QApplication.processEvents()
    (new,) = session.load_records(5)
    assert new[2:5] == (Source.MANUAL, "C", "")
    assert new.duration_ms == new.ended_at - new.started_at == 45 * MINUTE
    assert datetime.fromtimestamp(new.started_at / 1000).strftime("%H:%M:%S") == "09:00:00"
    assert [(row.title.text(), row.record) for row in page.rows] == [("C", new)]
    assert page.editor is None
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert recorded(path) == {("C", ""): 45 * MINUTE}
    # The other window follows with its next tick.
    controller.tick()
    assert [card[0] for card in cards(panel)] == ["C"]
    page.close()
    page.deleteLater()


def test_page_of_records_changes_selected_records_together(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    page = RecordsPage(
        controller._session.load_records,
        settings,
        controller.edit_record,
        change_all=controller.change_records,
    )
    # Like in the app.
    controller.records_changed.connect(page.changed)
    page.resize(580, 520)
    page.show()
    user.drawing = True
    controller.tick()
    # Three records of one session, and not all of its time is saved yet.
    pick(panel, "A", "x")
    run(controller, clock, SAVE_EVERY + 2)
    pick(panel, "B", "")
    run(controller, clock, SAVE_EVERY + 2)

    def shown():
        return [(row.title.text(), row.record.duration_ms) for row in page.rows]

    nothing = STRINGS["records.nothing"]
    assert shown() == [
        ("B · x", 6 * SECOND),
        ("A · x", 12 * SECOND),
        (nothing, SECOND),
    ]
    page.start_selecting()
    # The one that is being recorded, and the first one.
    page.rows[0].check.click()
    page.rows[2].check.click()
    page.change_selected_button.click()
    editor = page.editor
    assert editor.count == 2
    # Both get no category and no step.
    editor.clear_button.click()
    editor.save_button.click()
    QApplication.processEvents()
    # Both have the same texts now, so they are one record of their session,
    # with all of the time. The page shows it at once.
    assert shown() == [("A · x", 12 * SECOND), (nothing, 12 * SECOND)]
    assert page.editor is None
    assert not page.selecting
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert recorded(path) == {("A", "x"): 12 * SECOND, ("", ""): 12 * SECOND}
    # The other window follows with its next tick.
    assert panel.auto_time.text() == "0:00:24"
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:24")
    assert selected(panel) == [[], []]
    assert [card[0] for card in cards(panel)] == ["A · x", nothing]
    page.close()
    page.deleteLater()


def test_page_of_records_keeps_the_categories_of_selected_records(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    page = RecordsPage(
        controller._session.load_records,
        settings,
        controller.edit_record,
        change_all=controller.change_records,
    )
    controller.records_changed.connect(page.changed)
    page.resize(580, 520)
    page.show()
    user.drawing = True
    controller.tick()
    pick(panel, "A", "x")
    run(controller, clock, SAVE_EVERY + 2)
    pick(panel, "B", "")
    run(controller, clock, SAVE_EVERY + 2)

    def shown():
        return [(row.title.text(), row.record.duration_ms) for row in page.rows]

    nothing = STRINGS["records.nothing"]
    assert shown() == [
        ("B · x", 6 * SECOND),
        ("A · x", 12 * SECOND),
        (nothing, SECOND),
    ]
    page.start_selecting()
    # The one that is being recorded, and the one before it.
    page.rows[0].check.click()
    page.rows[1].check.click()
    page.change_selected_button.click()
    editor = page.editor
    # Only the step.
    steps = [button.text() for button in editor.step_buttons]
    assert steps == ["x", "y"]
    editor.step_buttons[steps.index("y")].click()
    editor.save_button.click()
    QApplication.processEvents()
    # Each kept its own category, with all of its time.
    assert shown() == [("B · y", 11 * SECOND), ("A · y", 12 * SECOND), (nothing, SECOND)]
    assert page.editor is None
    assert not page.selecting
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert recorded(path) == {
        ("B", "y"): 11 * SECOND,
        ("A", "y"): 12 * SECOND,
        ("", ""): SECOND,
    }
    page.close()
    page.deleteLater()


# Deleting saved records, for the page of records.


def test_deleting_a_record_of_automatic_time_that_is_going_on_finishes_it(
    panel, controller, clock, user, path
):
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    assert controller.ends_timing(record)
    controller.delete_record(record)
    assert recorded(path) == {}
    assert not controller.ends_timing(record)
    # The window follows with the next tick, which is not drawing yet.
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    # Unlike after the button, it does not say that the time was saved,
    # which was just deleted, but only what is going on.
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert selected(panel) == [[], []]
    assert cards(panel) == []
    user.drawing = False
    run(controller, clock, 3)
    assert panel.auto_status.text() == STRINGS["auto.inactive"]
    user.drawing = True
    run(controller, clock, 2)
    assert panel.auto_status.text() == STRINGS["auto.active"]


def test_changing_records_of_automatic_time_that_is_going_on_says_it_was_saved(
    panel, controller, clock, user, path
):
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    controller.change_records([record], "B", "")
    assert recorded(path) == {("B", ""): 30 * SECOND}
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:30")
    assert selected(panel) == [[], []]


def test_deleting_records_of_automatic_time_that_is_going_on_finishes_it(
    panel, controller, clock, user, path
):
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    controller.delete_records([record])
    assert recorded(path) == {}
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    # Like for one record, not that the time was saved.
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert selected(panel) == [[], []]


def test_deleting_another_record_says_nothing_and_leaves_the_timing(
    panel, controller, clock, user, path
):
    panel.start_button.click()
    clock.run(MINUTE)
    panel.finish_button.click()
    user.drawing = True
    select(panel)
    controller.tick()
    run(controller, clock, 12)
    manual = controller._session.load_records(5)[-1]
    assert manual.source == Source.MANUAL
    assert not controller.ends_timing(manual)
    controller.delete_record(manual)
    sources = [r.source for r in controller._session.load_records(5)]
    assert sources and Source.MANUAL not in sources
    controller.tick()
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert panel.auto_time.text() == "0:00:12"
    assert selected(panel) == SELECTED
    assert len(cards(panel)) == len(sources)


def test_only_records_of_automatic_time_that_is_going_on_finish_it(
    panel, controller, clock, user
):
    session = controller._session
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    (first,) = session.load_records(5)
    assert controller.ends_timing(first)
    # After a long break, drawing is another session.
    user.drawing = False
    controller.tick()
    clock.run(60 * MINUTE)
    controller.tick()
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    latest, earlier = session.load_records(5)
    assert earlier[1:6] == first[1:6]
    assert controller.ends_timing(latest)
    assert not controller.ends_timing(earlier)
    # Not once it was finished.
    panel.auto_finish_button.click()
    assert not controller.ends_timing(latest)
    controller.tick()
    # Nor before there is time again.
    assert not any(controller.ends_timing(r) for r in session.load_records(5))


def test_automatic_time_that_was_finished_for_deleting_is_said_if_that_fails(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    # Not what is saved, but of the session that is going on.
    with pytest.raises(RecordChangedError):
        controller.delete_record(record._replace(step="other"))
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:30")
    assert recorded(path) == {("", ""): 30 * SECOND}


def test_automatic_time_that_was_finished_for_deleting_records_is_said_if_that_fails(
    panel, controller, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, 30)
    (record,) = controller._session.load_records(5)
    # Not what is saved, but of the session that is going on.
    with pytest.raises(RecordChangedError):
        controller.delete_records([record._replace(step="other")])
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time="0:00:30")
    assert recorded(path) == {("", ""): 30 * SECOND}


def test_deleting_a_record_passes_on_what_is_wrong(
    panel, controller, store, clock, user, path
):
    user.drawing = True
    controller.tick()
    run(controller, clock, SAVE_EVERY + 2)
    (record,) = controller._session.load_records(5)
    # It cannot be finished now, so it can still be saved again.
    store.problem = "before"
    with pytest.raises(UnsavedSessionError):
        controller.delete_record(record)
    controller.tick()
    # Only what is wrong with saving, not that it was saved.
    failed = STRINGS["auto.save_failed"].format(reason="")
    assert panel.auto_status.text().startswith(failed)
    store.problem = None
    controller.tick()
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert ("", "") in recorded(path)
    with pytest.raises(RecordChangedError):
        controller.delete_record(record._replace(category="other"))


def test_page_of_records_deletes_what_automatic_timing_is_recording(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    page = RecordsPage(
        controller._session.load_records,
        settings,
        controller.edit_record,
        delete=controller.delete_record,
        ends_timing=controller.ends_timing,
    )
    # Like in the app.
    controller.records_changed.connect(page.changed)
    page.resize(580, 520)
    page.show()
    user.drawing = True
    controller.tick()
    # Two records of one session, and not all of its time is saved yet.
    pick(panel, "A", "x")
    run(controller, clock, SAVE_EVERY + 2)
    pick(panel, "B", "")
    run(controller, clock, SAVE_EVERY + 2)

    def shown():
        return [(row.title.text(), row.record.duration_ms) for row in page.rows]

    nothing = STRINGS["records.nothing"]
    assert shown() == [
        ("B · x", 6 * SECOND),
        ("A · x", 12 * SECOND),
        (nothing, SECOND),
    ]
    page.rows[0].edit.click()
    page.editor.delete_button.click()
    QApplication.processEvents()
    (box,) = page.findChildren(QMessageBox)
    assert box.informativeText().endswith(
        "该记录为进行中的自动计时，计时将被截断。删除后无法撤销。"
    )
    # Nothing changes before it is confirmed.
    assert panel.auto_time.text() == "0:00:24"
    assert len(page.rows) == 3
    (confirm,) = [b for b in box.buttons() if b is not box.escapeButton()]
    confirm.click()
    QApplication.processEvents()
    # The page shows it at once. All of its time is gone, also what was not
    # saved before.
    kept = [("A · x", 12 * SECOND), (nothing, SECOND)]
    assert shown() == kept
    assert page.editor is None
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert recorded(path) == {("A", "x"): 12 * SECOND, ("", ""): SECOND}
    # The other window follows with its next tick.
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    # Not that its time was saved, which was partly deleted, but only what
    # is going on.
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert selected(panel) == [[], []]
    assert [card[0] for card in cards(panel)] == ["A · x", nothing]
    # More drawing is another session.
    run(controller, clock, SAVE_EVERY + 2)
    assert [title for title, _ in shown()] == [nothing, "A · x", nothing]
    page.close()
    page.deleteLater()


def test_page_of_records_deletes_selected_records_together(
    panel, controller, clock, user, path, tmp_path
):
    settings = Settings(tmp_path / "settings.ini")
    settings.options = CUSTOM
    controller.set_options(CUSTOM)
    page = RecordsPage(
        controller._session.load_records,
        settings,
        controller.edit_record,
        ends_timing=controller.ends_timing,
        delete_all=controller.delete_records,
    )
    # Like in the app.
    controller.records_changed.connect(page.changed)
    page.resize(580, 520)
    page.show()
    user.drawing = True
    controller.tick()
    # Three records of one session, and not all of its time is saved yet.
    pick(panel, "A", "x")
    run(controller, clock, SAVE_EVERY + 2)
    pick(panel, "B", "")
    run(controller, clock, SAVE_EVERY + 2)

    def shown():
        return [(row.title.text(), row.record.duration_ms) for row in page.rows]

    nothing = STRINGS["records.nothing"]
    assert shown() == [
        ("B · x", 6 * SECOND),
        ("A · x", 12 * SECOND),
        (nothing, SECOND),
    ]
    page.start_selecting()
    # The one that is being recorded, and the first one.
    page.rows[0].check.click()
    page.rows[2].check.click()
    page.delete_selected_button.click()
    QApplication.processEvents()
    (box,) = page.findChildren(QMessageBox)
    # With the time that they have in the list.
    assert box.informativeText() == (
        "共 0:00:07\n\n"
        "存在进行中的自动计时的记录，计时将被截断。删除后无法撤销。"
    )
    # Nothing changes before it is confirmed.
    assert panel.auto_time.text() == "0:00:24"
    assert len(page.rows) == 3
    (confirm,) = [b for b in box.buttons() if b is not box.escapeButton()]
    confirm.click()
    QApplication.processEvents()
    # The page shows it at once. All of their time is gone, also what was
    # not saved before.
    assert shown() == [("A · x", 12 * SECOND)]
    assert not page.selecting
    assert not any(bar.isVisible() for bar in page.problems.values())
    assert recorded(path) == {("A", "x"): 12 * SECOND}
    # The other window follows with its next tick.
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    # Not that its time was saved, which was partly deleted, but only what
    # is going on.
    assert panel.auto_status.text() == STRINGS["auto.active"]
    assert selected(panel) == [[], []]
    assert [card[0] for card in cards(panel)] == ["A · x"]
    # More drawing is another session.
    run(controller, clock, SAVE_EVERY + 2)
    assert [title for title, _ in shown()] == [nothing, "A · x"]
    page.close()
    page.deleteLater()


def texts(random=False, interval=10, **states):
    """Return texts of the user where only these states have any."""
    return Texts({state: states.get(state, []) for state in STATES}, random, interval)


@pytest.fixture
def seconds(controller):
    """The time for replacing texts, which only passes when told to."""
    seconds = [0.0]
    controller.rotation = Rotation(lambda: seconds[0], lambda count: count - 1)
    return seconds


def statuses(panel):
    return panel.status.text(), panel.auto_status.text()


def test_states_show_what_the_user_wrote_for_them(
    window, panel, controller, clock, user, seconds
):
    default = "", STRINGS["auto.inactive"]
    assert statuses(panel) == default
    written = texts(idle=["I"], running=["R"], paused=["P"], active=["A"], inactive=["N"])
    controller.set_texts(written)
    # At once.
    assert statuses(panel) == ("I", "N")
    user.drawing = True
    controller.tick()
    assert statuses(panel) == ("I", "A")
    panel.start_button.click()
    assert statuses(panel) == ("R", "N")
    run(controller, clock, 2)
    panel.start_button.click()
    assert statuses(panel) == ("P", "N")
    run(controller, clock, 1)
    assert statuses(panel) == ("P", "A")
    # The bar says it too, instead of which timing is running.
    assert whole_bar(window)[1:] == ("A", TODAY)
    controller.set_texts(texts())
    assert statuses(panel) == (STRINGS["timer.paused"], STRINGS["auto.active"])


def test_automatic_time_of_zero_has_texts_of_its_own(
    panel, controller, clock, user, seconds
):
    controller.set_texts(texts(waiting=["W"], active=["A"], inactive=["N"]))
    # Nothing was timed yet.
    assert panel.auto_time.text() == "0:00:00"
    assert statuses(panel)[1] == "W"
    user.drawing = True
    controller.tick()
    assert statuses(panel)[1] == "A"
    run(controller, clock, 3)
    # After drawing, the time stays for a while.
    user.drawing = False
    run(controller, clock, 1)
    assert panel.auto_time.text() == "0:00:04"
    assert statuses(panel)[1] == "N"
    # Once it was reset, and that cannot be undone any more, there is none
    # again.
    panel.auto_reset_button.click()
    assert statuses(panel)[1] == STRINGS["timer.reset_done"]
    run(controller, clock, UNDO_MS // SECOND)
    assert panel.auto_time.text() == "0:00:00"
    assert statuses(panel)[1] == "W"
    # Without texts of the user, GoDraw says the same as with time.
    controller.set_texts(texts(inactive=["N"]))
    assert statuses(panel)[1] == "N"
    controller.set_texts(texts())
    assert statuses(panel)[1] == STRINGS["auto.inactive"]
    # They are only for when it is not timing.
    controller.set_texts(texts(waiting=["W"]))
    assert statuses(panel)[1] == "W"
    panel.start_button.click()
    panel.finish_button.click()
    user.drawing = True
    controller.tick()
    assert panel.auto_time.text() == "0:00:00"
    assert statuses(panel)[1] == STRINGS["auto.active"]


def test_texts_for_a_time_of_zero_have_their_own_turns(
    panel, controller, clock, user, seconds
):
    controller.set_texts(texts(waiting=["W1", "W2"], inactive=["N1", "N2"]))
    assert statuses(panel)[1] == "W1"
    seconds[0] += 10
    controller.tick()
    assert statuses(panel)[1] == "W2"
    user.drawing = True
    run(controller, clock, 2)
    user.drawing = False
    run(controller, clock, 1)
    # The first of the others, not the one after the second.
    assert statuses(panel)[1] == "N1"


@pytest.mark.parametrize("state", ["idle", "running", "paused", "active", "inactive"])
def test_states_without_texts_show_those_of_godraw(
    panel, controller, clock, user, seconds, state
):
    controller.set_texts(texts(**{state: ["mine"]}))
    shown = []
    shown.append(statuses(panel))
    user.drawing = True
    controller.tick()
    shown.append(statuses(panel))
    panel.start_button.click()
    shown.append(statuses(panel))
    clock.run(2 * SECOND)
    panel.start_button.click()
    shown.append(statuses(panel))
    names = {
        "idle": "",
        "running": STRINGS["timer.running"],
        "paused": STRINGS["timer.paused"],
        "active": STRINGS["auto.active"],
        "inactive": STRINGS["auto.inactive"],
    }
    names[state] = "mine"
    assert shown == [
        (names["idle"], names["inactive"]),
        (names["idle"], names["active"]),
        (names["running"], names["inactive"]),
        (names["paused"], names["inactive"]),
    ]


def test_bar_says_what_the_user_wrote_for_the_time_that_it_shows(
    window, panel, controller, clock, user, seconds
):
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    written = texts(
        idle=["I"],
        running=["R1", "R2"],
        paused=["P"],
        waiting=["W"],
        active=["A"],
        inactive=["N"],
    )
    controller.set_texts(written)
    # The manual time, which has not started.
    assert whole_bar(window) == ("0:00:00", "I", TODAY)
    user.drawing = True
    controller.tick()
    assert whole_bar(window) == ("0:00:00", "A", TODAY)
    panel.start_button.click()
    assert panel.status.text() == "R1"
    assert whole_bar(window) == ("0:00:00", "R1", TODAY)
    # It changes together with the card.
    seconds[0] += 10
    user.drawing = False
    run(controller, clock, 1)
    assert panel.status.text() == "R2"
    assert whole_bar(window) == ("0:00:01", "R2", TODAY)
    panel.start_button.click()
    assert panel.status.text() == "P"
    assert whole_bar(window) == ("0:00:01", "P", TODAY)
    # Without texts of the user for that, it says which timing is running.
    controller.set_texts(texts(idle=["I"], paused=["P"], inactive=["N"]))
    panel.start_button.click()
    full = STRINGS["bar.manual_full"].format(time=NO_MINUTES)
    assert whole_bar(window) == ("0:00:01", "", full)
    # Not either with a text that is longer than the bar.
    controller.set_texts(texts(running=[chr(0x753B) * 40]))
    assert whole_bar(window) == ("0:00:01", chr(0x753B) * 40, TODAY)


def test_bar_says_what_the_user_wrote_for_automatic_time_that_does_not_run(
    window, panel, controller, clock, user, seconds
):
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    controller.set_texts(texts(idle=["I"], waiting=["W"], active=["A"], inactive=["N"]))
    user.drawing = True
    controller.tick()
    run(controller, clock, 2)
    assert whole_bar(window) == ("0:00:02", "A", TODAY)
    user.drawing = False
    run(controller, clock, 1)
    # It ran last, so the bar still shows it.
    assert panel.auto_status.text() == "N"
    assert whole_bar(window) == ("0:00:03", "N", TODAY)
    panel.auto_finish_button.click()
    # The card says that it was saved, but the time is zero.
    assert whole_bar(window) == ("0:00:00", "W", TODAY)
    # Without a text for that, it is like any time that does not run.
    controller.set_texts(texts(idle=["I"], inactive=["N"]))
    assert whole_bar(window) == ("0:00:00", "N", TODAY)
    controller.set_texts(texts(idle=["I"]))
    assert whole_bar(window) == ("0:00:00", "", TODAY)


@pytest.mark.parametrize("last", ["manual", "automatic"])
def test_bar_says_no_text_of_the_user_for_timing_that_is_off(
    window, panel, controller, user, seconds, last
):
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    controller.set_texts(texts(idle=["I"], waiting=["W"], inactive=["N"]))
    assert whole_bar(window) == ("0:00:00", "I", TODAY)
    if last == "automatic":
        # Then the bar shows that time, even when it is off.
        user.drawing = True
        controller.tick()
        user.drawing = False
    controller.set_timing(False, False, 5)
    assert whole_bar(window) == ("0:00:00", "", TODAY)
    # The bar shows the time of the only kind that is on.
    controller.set_timing(False, True, 5)
    assert whole_bar(window) == ("0:00:00", "W", TODAY)
    controller.set_timing(True, False, 5)
    assert whole_bar(window) == ("0:00:00", "I", TODAY)


def test_texts_of_the_user_with_tags_are_shown_as_they_are(
    window, panel, controller, seconds
):
    # Otherwise, Qt would read them as formatting.
    tags = "<b>a</b><br>b"
    controller.set_texts(texts(idle=[tags], inactive=[tags]))
    for label in (panel.status, panel.auto_status):
        assert seen(label) == tags
        assert label.textFormat() == Qt.TextFormat.PlainText
    # What went wrong can be said there, like the path of a file.
    assert panel.timing_off.textFormat() == Qt.TextFormat.PlainText
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    assert whole_bar(window) == ("0:00:00", tags, TODAY)
    assert window.bar.status.label.textFormat() == Qt.TextFormat.PlainText


def test_bar_says_names_with_tags_as_they_are(window, panel, controller):
    category, step = "<b>A</b>", "<i>x</i>"
    controller.set_options(Options({"A": None, category: None}, ["x", step]))
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    pick(panel, category, step)
    assert bar(window) == ("0:00:00", f"{both(category, step)}{GAP}{TODAY}")
    assert window.bar.today.textFormat() == Qt.TextFormat.PlainText


@pytest.mark.parametrize("state", ["idle", "waiting", "inactive"])
def test_long_text_is_not_replaced_before_all_of_it_moved_through_the_bar(
    window, panel, controller, seconds, monkeypatch, state
):
    monkeypatch.setattr("godraw.floating_window.wants_animations", lambda: True)
    card = panel.status
    if state != "idle":
        # The bar shows the automatic time, which is zero.
        controller.set_timing(False, True, 5)
        card = panel.auto_status
    window.toggle()
    QApplication.processEvents()
    status = window.bar.status
    moved = [0.0]
    monkeypatch.setattr(status, "_clock", lambda: moved[0])
    long = chr(0x753B) * 40
    controller.set_texts(texts(interval=3, **{state: [long, "short", "other"]}))
    QApplication.processEvents()
    assert status.text() == long and status.moves() and not status.finished()
    # Much longer than the interval.
    seconds[0] += 10
    controller.tick()
    assert (card.text(), status.text()) == (long, long)
    # Until its start is back.
    moved[0] += 3600
    assert status.finished()
    controller.tick()
    assert (card.text(), status.text()) == ("short", "short")
    # A text that fits is replaced after the interval, like the next one
    # after the long one.
    seconds[0] += 2.5
    controller.tick()
    assert status.text() == "short"
    seconds[0] += 0.5
    controller.tick()
    assert (card.text(), status.text()) == ("other", "other")
    seconds[0] += 3
    controller.tick()
    QApplication.processEvents()
    assert status.text() == long and not status.finished()
    # While the panel is shown, nothing moves, so only the interval counts.
    window.toggle()
    QApplication.processEvents()
    seconds[0] += 3
    controller.tick()
    assert card.text() == "short"


def test_long_text_in_a_random_order_stays_until_all_of_it_was_seen_too(
    window, panel, controller, seconds, monkeypatch
):
    monkeypatch.setattr("godraw.floating_window.wants_animations", lambda: True)
    window.toggle()
    QApplication.processEvents()
    status = window.bar.status
    moved = [0.0]
    monkeypatch.setattr(status, "_clock", lambda: moved[0])
    long = chr(0x753B) * 40
    # The last one is drawn first here, and then the one before it.
    written = texts(random=True, interval=3, idle=["short", "other", long])
    controller.set_texts(written)
    QApplication.processEvents()
    assert (panel.status.text(), status.text()) == (long, long)
    for _ in range(3):
        seconds[0] += 3
        controller.tick()
        assert (panel.status.text(), status.text()) == (long, long)
    moved[0] += 3600
    controller.tick()
    assert (panel.status.text(), status.text()) == ("other", "other")


def test_bar_says_texts_of_the_user_as_they_are(window, panel, controller, user):
    window._bar_size = QSize(400, BAR_SIZE.height())
    window.toggle()
    controller.set_texts(texts(active=["a {time} {b}"]))
    user.drawing = True
    controller.tick()
    assert whole_bar(window) == ("0:00:00", "a {time} {b}", TODAY)


def test_bar_prefers_what_is_selected_to_the_text_of_the_user(
    window, panel, controller, user, monkeypatch
):
    offered = []
    set_today = window.bar.set_today

    def spy(lines, total, status):
        offered[:] = [status, *(line.format(time="T") for line in lines)]
        set_today(lines, total, status)

    monkeypatch.setattr(window.bar, "set_today", spy)
    category, step = CATEGORIES[0], STEPS[1]
    pick(panel, category, step)
    controller.set_texts(texts(active=["A"]))
    user.drawing = True
    controller.tick()
    # Beside the text of the user, it does not say which timing is running.
    assert offered == [
        "A",
        *(said("bar.today", names, "T") for names in (both(category, step), step, category)),
        STRINGS["bar.today"].format(time="T"),
    ]
    # Without one, it does.
    controller.set_texts(texts())
    expected = [""]
    for names in (both(category, step), step, category):
        expected += [
            said(f"bar.{key}", names, "T") for key in ("auto_full", "auto", "today")
        ]
    expected += [
        STRINGS[f"bar.{key}"].format(time="T") for key in ("auto_full", "auto", "today")
    ]
    assert offered == expected


def test_bar_leaves_out_a_text_of_the_user_that_has_no_room(
    window, panel, controller, user, seconds
):
    window._bar_size = QSize(300, BAR_SIZE.height())
    window.toggle()
    names = both(CATEGORIES[0], STEPS[1])
    pick(panel, CATEGORIES[0], STEPS[1])
    long = "long " * 7 + "text"
    controller.set_texts(texts(active=["A", long]))
    user.drawing = True
    controller.tick()
    assert whole_bar(window) == ("0:00:00", "A", said("bar.today", names))
    seconds[0] += 10
    controller.tick()
    assert panel.auto_status.text().replace(ZERO_WIDTH_SPACE, "") == long
    # It has room for some of the long one.
    assert whole_bar(window) == ("0:00:00", long, said("bar.today", names))
    # Without any, the bar still does not say the name of the timing, which
    # the text is instead of.
    window.resize(BAR_SIZE)
    QApplication.processEvents()
    assert whole_bar(window) == ("0:00:00", "", said("bar.today", STEPS[1]))


def test_what_happened_is_said_instead_of_the_texts_of_the_user(
    panel, controller, clock, user, seconds
):
    written = texts(idle=["I"], running=["R"], active=["A"], inactive=["N"])
    controller.set_texts(written)
    panel.finish_button.click()
    assert statuses(panel) == (STRINGS["timer.nothing"], "N")
    panel.start_button.click()
    assert statuses(panel) == ("R", "N")
    clock.run(MINUTE)
    panel.finish_button.click()
    saved = STRINGS["timer.saved"].format(time="0:01:00")
    assert statuses(panel) == (saved, "N")
    panel.start_button.click()
    clock.run(MINUTE)
    panel.reset_button.click()
    assert statuses(panel) == (STRINGS["timer.reset_done"], "N")
    run(controller, clock, UNDO_MS // SECOND)
    assert statuses(panel) == ("I", "N")
    # The same for the automatic time.
    user.drawing = True
    run(controller, clock, 3)
    assert statuses(panel) == ("I", "A")
    panel.auto_reset_button.click()
    assert statuses(panel) == ("I", STRINGS["timer.reset_done"])
    run(controller, clock, UNDO_MS // SECOND)
    assert statuses(panel) == ("I", "A")
    run(controller, clock, 2)
    panel.auto_finish_button.click()
    assert panel.auto_status.text().startswith(STRINGS["auto.saved"].split("{")[0])


def test_problems_are_said_instead_of_the_texts_of_the_user(
    panel, controller, clock, store, seconds
):
    controller.set_texts(texts(idle=["I"], running=["R"], inactive=["N"]))
    panel.start_button.click()
    clock.run(MINUTE)
    store.problem = "before"
    panel.finish_button.click()
    assert "R" not in statuses(panel)
    assert "disk problem" in panel.status.text()
    store.problem = None
    panel.finish_button.click()
    saved = STRINGS["timer.saved"].format(time="0:01:00")
    assert statuses(panel) == (saved, "N")


@pytest.mark.parametrize("random", [False, True])
def test_texts_are_replaced_with_the_ticks(panel, controller, seconds, random):
    controller.set_texts(texts(random, 5, idle=["a", "b", "c"], inactive=["x", "y"]))
    shown = []
    for _ in range(4):
        shown.append(statuses(panel))
        seconds[0] += 4.5
        controller.tick()
        shown.append(statuses(panel))
        seconds[0] += 0.5
        controller.tick()
    if random:
        # It is always told to choose the last one it can.
        expected = [("c", "y"), ("b", "x"), ("a", "y"), ("c", "x")]
    else:
        expected = [("a", "x"), ("b", "y"), ("c", "x"), ("a", "y")]
    assert shown == [pair for pair in expected for _ in range(2)]


def test_controller_replaces_texts_by_the_time_of_the_computer(controller):
    import random
    import time

    assert controller.rotation._clock is time.monotonic
    assert controller.rotation._choose is random.randrange


@pytest.mark.parametrize(
    "states", [("idle", "inactive"), ("idle",), ("inactive",)], ids="+".join
)
def test_longest_texts_of_the_user_are_shown_completely(
    window, panel, controller, seconds, states
):
    # Wide characters, and as many as a text can have.
    long = chr(0x753B) * 40
    controller.set_texts(texts(**{state: [long] for state in states}))
    labels = {"idle": panel.status, "inactive": panel.auto_status}
    # At once: Qt would paint them cut off in the rounds that it needs for
    # a text with another line.
    for label in (labels[state] for state in states):
        assert label.text() == long
        assert label.isVisible()
        assert label.height() >= label.heightForWidth(label.width())
        place = QRect(label.mapTo(window, QPoint()), label.size())
        assert window.rect().contains(place)


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE], ids=["smallest", "default"])
@pytest.mark.parametrize(
    "long",
    [
        "1234567890" * 4,
        "x" * 40,
        "W" * 40,
        chr(0x753B) * 8 + "drawingeverydaykeepgoing!!",
        "ab " + "W" * 37,
        chr(0x430) * 40,
        ("e" + chr(0x301)) * 20,
    ],
    ids=ascii,
)
def test_texts_without_spaces_do_not_make_the_panel_wider(
    window, panel, controller, user, seconds, size, long
):
    window.hide()
    window.set_sizes(None, QSize(size))
    window.show()
    # Both cards, and the buttons next to the automatic status.
    user.drawing = True
    controller.tick()

    def measure():
        for _ in range(3):
            QApplication.processEvents()
        viewport = panel.scroll.viewport()
        buttons = panel.auto_finish_button, panel.auto_reset_button
        assert all(button.isVisible() for button in buttons)
        places = [
            (button.mapTo(viewport, QPoint()).x(), button.width()) for button in buttons
        ]
        return window.size(), viewport.width(), panel.scroll.widget().width(), places

    before = measure()
    assert before[0] == size
    controller.set_texts(texts(**{state: [long] for state in STATES}))
    assert measure() == before
    for label in (panel.status, panel.auto_status):
        assert label.isVisible()
        # Only places to end a line were added, which cannot be seen.
        assert label.text() != long
        assert label.text().replace(ZERO_WIDTH_SPACE, "") == long
        assert label.width() >= label.minimumSizeHint().width()
        assert label.height() >= label.heightForWidth(label.width())
    controller.set_texts(texts())
    assert measure() == before


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE], ids=["smallest", "default"])
@pytest.mark.parametrize(
    "words",
    [
        "automatically overwritten",
        "Couldn't save automatic timing. Retrying: unfinished",
        "characters i" + "i" * 20,
    ],
)
def test_words_that_fit_are_not_given_places_to_end_a_line(
    window, panel, controller, user, size, words
):
    window.hide()
    window.set_sizes(None, QSize(size))
    window.show()
    user.drawing = True
    controller.tick()
    for _ in range(3):
        QApplication.processEvents()
    width = panel.scroll.widget().width()

    controller.set_texts(texts(**{state: [words] for state in STATES}))
    for _ in range(3):
        QApplication.processEvents()

    assert max(len(word) for word in words.split()) > 8
    for label in (panel.status, panel.auto_status):
        assert label.isVisible()
        # Lines only end between the words.
        assert label.text() == words
        assert label.width() >= label.minimumSizeHint().width()
        assert label.height() >= label.heightForWidth(label.width())
    assert panel.scroll.widget().width() == width


def test_word_as_wide_as_what_always_fits_is_left_whole_and_a_wider_one_is_not(
    panel, controller
):
    metrics = panel.status.fontMetrics()
    limit = metrics.horizontalAdvance("W" * 8)
    fitting = "i"
    while metrics.horizontalAdvance(fitting + "i") <= limit:
        fitting += "i"
    assert len(fitting) > 8

    controller.set_texts(texts(idle=[fitting]))
    assert panel.status.text() == fitting
    controller.set_texts(texts(idle=[fitting + "i"]))
    assert panel.status.text() == breakable(fitting + "i")
    assert ZERO_WIDTH_SPACE in panel.status.text()


# Like the path of a file that cannot be written.
LONG_PROBLEM = "C:" + "".join(chr(92) + "folderwithalongname" for _ in range(5))


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE], ids=["smallest", "default"])
def test_errors_without_spaces_do_not_make_the_panel_wider(
    window, panel, controller, store, clock, user, monkeypatch, size
):
    window.hide()
    window.set_sizes(None, QSize(size))
    window.show()
    user.drawing = True
    run(controller, clock, 5)

    def measure():
        for _ in range(3):
            QApplication.processEvents()
        return window.size(), panel.scroll.viewport().width(), panel.scroll.widget().width()

    before = measure()
    assert before[0] == size
    problems = LONG_PROBLEM + "manual", LONG_PROBLEM + "automatic"
    fail_to_save(monkeypatch, store, True, True, problems)
    # This tries to save the automatic time.
    panel.start_button.click()
    run(controller, clock, 2 * SAVE_EVERY)
    statuses = panel.status, panel.auto_status, panel.timing_off
    # Each card says its own error. A card that is hidden says it in the
    # other one, or both say it instead of the cards.
    for manual, automatic, label in (
        (True, True, None),
        (True, False, panel.status),
        (False, True, panel.auto_status),
        (False, False, panel.timing_off),
    ):
        controller.set_timing(manual, automatic, 5)
        run(controller, clock, 1)
        # At once: Qt would paint them cut off in the rounds that it needs.
        for status in statuses:
            if status.isVisible():
                assert status.height() >= status.heightForWidth(status.width())
        assert measure() == before
        expected = {label: problems} if label else dict(zip(statuses, zip(problems)))
        assert [status for status in statuses if status.isVisible()] == list(expected)
        for status, said in expected.items():
            # Only places to end a line were added.
            assert all(problem not in status.text() for problem in said)
            assert all(problem in seen(status) for problem in said)
            assert status.width() >= status.minimumSizeHint().width()
            assert status.height() >= status.heightForWidth(status.width())


def test_words_in_errors_are_left_whole_in_every_place_that_says_them(
    window, panel, controller, store, clock, user, monkeypatch
):
    window.show()
    user.drawing = True
    run(controller, clock, 5)
    problems = "manually overwritten", "automatically overwritten"
    fail_to_save(monkeypatch, store, True, True, problems)
    panel.start_button.click()
    run(controller, clock, 2 * SAVE_EVERY)
    statuses = panel.status, panel.auto_status, panel.timing_off
    for manual, automatic, shown in (
        (True, True, (panel.status, panel.auto_status)),
        (True, False, (panel.status,)),
        (False, True, (panel.auto_status,)),
        (False, False, (panel.timing_off,)),
    ):
        controller.set_timing(manual, automatic, 5)
        run(controller, clock, 1)
        assert [status for status in statuses if status.isVisible()] == list(shown)
        for status in shown:
            assert "overwritten" in status.text()
            assert ZERO_WIDTH_SPACE not in status.text()
        said = "".join(status.text() for status in shown)
        assert problems[0] in said and problems[1] in said


# The sections of the panel, which can be hidden or put in another order.


def test_hidden_options_stay_selected_and_time_is_saved_with_them(
    window, panel, controller, clock, path
):
    select(panel)
    options = panel.category_buttons + panel.step_buttons
    panel.set_sections(Sections(hidden=frozenset({"picker"})))
    assert not any(button.isVisible() for button in options)
    assert selected(panel) == SELECTED
    panel.start_button.click()
    run(controller, clock, 3)
    # Refreshing does not show them again, and neither do other options.
    assert not any(button.isVisible() for button in options)
    assert selected(panel) == SELECTED
    assert bar(window) == ("0:00:03", said("bar.today", STEPS[1]))
    controller.set_options(MORE)
    run(controller, clock, 1)
    options = panel.category_buttons + panel.step_buttons
    assert not any(button.isVisible() for button in options)
    assert selected(panel) == SELECTED
    panel.finish_button.click()
    assert recorded(path) == {(CATEGORIES[0], STEPS[1]): 4 * SECOND}
    # Finishing still deselects them.
    assert selected(panel) == [[], []]
    panel.set_sections(Sections())
    assert all(button.isVisible() for button in options)


@pytest.mark.parametrize("order", [SECTIONS, tuple(reversed(SECTIONS))])
def test_cards_of_the_timing_are_shown_with_it_in_any_order(
    panel, controller, clock, order
):
    panel.set_sections(Sections(order))
    cards = panel.manual_card, panel.auto_card, panel.timing_off
    for manual, automatic in ((True, True), (True, False), (False, True), (False, False)):
        controller.set_timing(manual, automatic, 5)
        run(controller, clock, 1)
        expected = manual, automatic, not manual and not automatic
        assert tuple(card.isVisible() for card in cards) == expected
        # Putting them in an order shows none of them.
        panel.set_sections(Sections(order, frozenset({"records"})))
        assert tuple(card.isVisible() for card in cards) == expected
        panel.set_sections(Sections(order))
        assert tuple(card.isVisible() for card in cards) == expected


# What the controller writes into the window, in another language (F19).


def in_english(window, controller, use_language):
    """Change the language as the app does."""
    use_language("en")
    window.retranslate()
    controller.retranslate()
    QApplication.processEvents()


def test_controller_writes_what_it_gave_the_window_again(
    window, panel, controller, use_language
):
    assert panel.start_button.text() == STRINGS["timer.start"]

    in_english(window, controller, use_language)

    assert panel.start_button.text() == "Start"
    assert panel.status.text() == ""
    assert panel.auto_status.text() == "Not timing"
    assert panel.week_count.text() == "Records: 0"
    assert whole_bar(window) == ("0:00:00", "", "Today 0m")


def test_controller_writes_the_running_times_again(
    window, panel, controller, clock, user, use_language
):
    user.drawing = True
    run(controller, clock, 5)
    assert panel.auto_status.text() == STRINGS["auto.active"]
    time = panel.auto_time.text()
    assert time != "0:00:00"

    in_english(window, controller, use_language)

    assert panel.auto_status.text() == "Timing"
    assert panel.auto_time.text() == time
    assert whole_bar(window)[2] in ("Automatic timing   Today 0m", "Auto   Today 0m", "Today 0m")
    panel.start_button.click()
    assert panel.start_button.text() == "Pause"
    assert panel.status.text() == "Timing"


def test_text_for_no_timing_is_written_again(window, panel, controller, use_language):
    controller.set_timing(False, False, 5)
    assert panel.timing_off.text() == STRINGS["timing.off"]

    in_english(window, controller, use_language)

    assert panel.timing_off.isVisible()
    assert panel.timing_off.text() == "All timing is off"


def test_what_happened_last_is_not_said_in_the_language_of_before(
    window, panel, controller, clock, user, use_language
):
    panel.finish_button.click()
    assert panel.status.text() == STRINGS["timer.nothing"]
    user.drawing = True
    run(controller, clock, 5)
    user.drawing = False
    time = panel.auto_time.text()
    panel.auto_finish_button.click()
    assert time != "0:00:00"
    assert panel.auto_status.text() == STRINGS["auto.saved"].format(time=time)

    in_english(window, controller, use_language)

    assert panel.status.text() == ""
    assert panel.auto_status.text() == "Not timing"
    # The next one is said in the language of now.
    panel.finish_button.click()
    assert panel.status.text() == "Nothing to save"


def test_damaged_time_is_reported_in_the_language_of_now(
    window, store, make_controller, use_language
):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    controller = make_controller()
    panel = window.panel
    assert panel.status.text() == STRINGS["timer.damaged"]

    in_english(window, controller, use_language)

    assert panel.status.text().replace(ZERO_WIDTH_SPACE, "") == STRINGS["timer.damaged"]
    assert panel.status.text().startswith("The unfinished time was damaged")
    # Until something is done, like before.
    controller.set_timing(False, True, 5)
    controller.set_timing(True, True, 5)
    assert panel.status.text().startswith("The unfinished time was damaged")
    panel.start_button.click()
    assert "damaged" not in panel.status.text()


def test_latest_records_are_written_again(window, panel, controller, clock, use_language):
    start = clock.wall
    finish_records(panel, clock, 2)
    nothing = STRINGS["records.nothing"]
    assert [card[0] for card in cards(panel)] == [nothing, nothing]
    assert STRINGS["records.manual"] in cards(panel)[0][1]
    before = cards(panel)

    in_english(window, controller, use_language)

    after = cards(panel)
    assert [card[0] for card in after] == ["Practice", "Practice"]
    first = datetime.fromtimestamp(start / 1000)
    assert all(card[1].startswith(f"{first:%b} {first.day} ") for card in after)
    assert all(card[1].endswith(" · Manual") for card in after)
    assert [card[2] for card in after] == [card[2] for card in before]
    assert not panel.empty_state.isVisible()


def test_latest_records_are_written_again_once_they_can_be_read(
    window, panel, controller, clock, monkeypatch, use_language
):
    finish_records(panel, clock, 2)
    before = cards(panel)
    session = controller._session
    load, failed = session.load_records, []

    def fail_once(limit):
        if not failed:
            failed.append(limit)
            raise OSError("busy")
        return load(limit)

    monkeypatch.setattr(session, "load_records", fail_once)

    in_english(window, controller, use_language)

    # The other texts are in the language of now, and these as they were.
    assert failed and panel.start_button.text() == "Start"
    assert cards(panel) == before
    clock.run(SECOND)
    controller.tick()
    assert [card[0] for card in cards(panel)] == ["Practice", "Practice"]
    assert all(card[1].endswith(" · Manual") for card in cards(panel))


@pytest.mark.parametrize("button", ["auto_finish_button", "auto_reset_button"])
def test_damaged_time_stays_reported_after_what_is_done_to_automatic_time(
    window, store, clock, user, make_controller, button
):
    store.save_unfinished("a", [(0, 2**60, "", "")])
    controller = make_controller()
    panel = window.panel
    user.drawing = True
    run(controller, clock, 5)
    user.drawing = False
    assert panel.status.text() == STRINGS["timer.damaged"]

    getattr(panel, button).click()

    assert panel.status.text() == STRINGS["timer.damaged"]
    run(controller, clock, 2)
    assert panel.status.text() == STRINGS["timer.damaged"]
    # Only what is done to manual time ends it.
    panel.start_button.click()
    assert panel.status.text() != STRINGS["timer.damaged"]


def test_editor_of_a_record_closes_when_the_language_changes(
    window, panel, controller, clock, use_language
):
    finish_records(panel, clock, 1)
    panel.record_cards[0].click()
    popup = controller.popup
    assert shown_popups() == [popup]

    in_english(window, controller, use_language)

    assert shown_popups() == []
    assert controller.popup is None
    # The next one is in the language of now.
    panel.record_cards[0].click()
    assert controller.popup is not popup
    assert controller.popup.windowTitle() == "Edit record"


def test_editor_of_a_record_closes_when_the_look_changes(window, panel, controller, clock):
    finish_records(panel, clock, 1)
    panel.record_cards[0].click()
    popup = controller.popup
    assert shown_popups() == [popup]
    usual = popup.editor.save_button.styleSheet()
    try:
        # As the app does.
        use_style("godraw")
        window.restyle()
        controller.restyle()
        QApplication.processEvents()
        # Its buttons would have kept the rules that they were given
        # for the look of before.
        assert shown_popups() == []
        assert controller.popup is None
        # The next one is in the look of now.
        panel.record_cards[0].click()
        assert controller.popup is not popup
        assert shown_popups() == [controller.popup]
        assert controller.popup.editor.save_button.styleSheet() != usual
    finally:
        use_style("windows")
        window.restyle()


def test_texts_of_the_user_stay_as_they_wrote_them(window, panel, controller, use_language):
    controller.set_texts(texts(idle=["ready"], inactive=["waiting for you"]))
    assert (panel.status.text(), panel.auto_status.text()) == ("ready", "waiting for you")

    in_english(window, controller, use_language)

    assert (panel.status.text(), panel.auto_status.text()) == ("ready", "waiting for you")


def test_selected_options_stay_selected_when_the_language_changes(
    window, panel, controller, use_language
):
    panel.category_buttons[1].click()
    panel.step_buttons[0].click()
    names = [button.text() for button in panel.category_buttons + panel.step_buttons]

    in_english(window, controller, use_language)

    assert panel.category_buttons[1].isChecked() and panel.step_buttons[0].isChecked()
    # They are of the user, even those that GoDraw came with.
    assert [button.text() for button in panel.category_buttons + panel.step_buttons] == names


def test_editor_of_a_recent_record_has_the_accent_of_the_look(
    window, panel, controller, clock
):
    from godraw.theme import use_style

    finish_records(panel, clock, 1)
    try:
        use_style("godraw")
        panel.record_clicked.emit(0)
        assert controller.popup.editor._accent.name() == "#557a60"
    finally:
        use_style("windows")
        # A place without a card closes it.
        panel.record_clicked.emit(1)
    assert controller.popup is None
