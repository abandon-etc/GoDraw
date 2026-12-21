import os
import subprocess
import sys

import pytest
from helpers import click_at, wait_for_new_click
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

import guard
from godraw.labels import BodyLabel, CaptionLabel
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.texts import INTERVALS, MAX_LENGTH, MAX_TEXTS, STATES, Texts
from godraw.texts_page import TextsPage

WIDE = chr(0x753B) * MAX_LENGTH


def texts(random=False, interval=10, **states):
    """Return texts where only these states have any."""
    return Texts({state: states.get(state, []) for state in STATES}, random, interval)


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


@pytest.fixture
def collapsed(app, settings):
    """The page as it is at first, which shows the texts of no state."""
    page = TextsPage(settings)
    # As wide as in the smallest main window.
    page.resize(496, 400)
    page.show()
    QApplication.processEvents()
    yield page
    page.close()
    page.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert guard.blocked == []


@pytest.fixture
def page(collapsed):
    """The page with the texts of every state shown."""
    for card in collapsed.cards.values():
        card.button.click()
    QApplication.processEvents()
    return collapsed


@pytest.fixture
def changes(settings):
    changes = []
    settings.changed.connect(lambda: changes.append(settings.texts))
    return changes


def place(widget, page):
    return QRect(widget.mapTo(page.widget(), QPoint()), widget.size())


def shown(page):
    """Return the texts that each list shows, from top to bottom."""
    QApplication.processEvents()
    result = {}
    for state, names in page.lists.items():
        assert all(row.isVisible() for row in names.rows)
        rows = sorted(names.rows, key=lambda row: place(row, page).top())
        assert [row.name for row in rows] == [row.name for row in names.rows]
        result[state] = [row.name for row in rows]
    return result


def open_editor(names, row=None):
    (row.rename_button if row else names.add_button).click()
    QApplication.processEvents()
    return (row or names.new_row).editor


def save(editor, by_key=True):
    if by_key:
        QTest.keyClick(editor.edit, Qt.Key.Key_Return)
    else:
        editor.save_button.setFocus()
        editor.save_button.click()
    QApplication.processEvents()


def add(names, text):
    editor = open_editor(names)
    editor.edit.setText(text)
    save(editor)


def test_page_has_the_settings_and_a_list_for_each_state(page, settings):
    assert list(page.lists) == [
        "idle",
        "running",
        "paused",
        "waiting",
        "active",
        "inactive",
    ]
    assert not page.random.isChecked()
    assert page.interval.value() == 10
    assert (page.interval.minimum(), page.interval.maximum()) == (3, 600)
    assert page.random.indicator.accessibleName() == STRINGS["texts.random"]
    assert page.interval.accessibleName() == STRINGS["texts.interval"]
    # Seconds, and not minutes like the times of the timing.
    unit = page.interval.parentWidget().findChild(BodyLabel)
    assert unit.text() == STRINGS["texts.seconds"] != STRINGS["timing.minutes"]
    assert unit.isVisible()
    assert place(unit, page).left() > place(page.interval, page).right()
    tops = []
    for state, names in page.lists.items():
        card = page.cards[state]
        assert card.label.text() == STRINGS[f"texts.{state}"]
        assert card.label.isVisible()
        assert card.isAncestorOf(names)
        # It says that there is none.
        assert names.empty.isVisible()
        assert names.empty.label.text() == "未填写"
        assert names.add_button.isEnabled()
        tops.append(place(card, page).top())
    # The settings, and then the states in their order.
    assert place(page.random, page).bottom() < place(page.interval, page).top()
    assert place(page.interval, page).bottom() < tops[0]
    assert tops == sorted(tops)
    # Nothing explains the limits before one is reached. The cards of the
    # settings have a hint, which is empty here.
    assert not [label.text() for label in page.findChildren(CaptionLabel) if label.text()]
    assert f" {MAX_LENGTH} " in STRINGS["texts.error.long"]
    assert settings.texts == texts()


def test_texts_of_a_state_are_only_shown_after_a_click(collapsed, settings):
    page = collapsed
    settings.texts = texts(idle=["a", "b"], active=["x"])
    QApplication.processEvents()
    assert list(page.cards) == list(page.lists) == list(STATES)
    for state, card in page.cards.items():
        assert card.label.text() == STRINGS[f"texts.{state}"]
        assert card.isVisible() and not page.lists[state].isVisible()
        assert not card.button.isChecked()
        assert place(card.button, page).right() < place(card, page).right()
    # Each says how many it has.
    said = [card.button.text() for card in page.cards.values()]
    assert said == ["2 句", "未填写", "未填写", "未填写", "1 句", "未填写"]
    assert STRINGS["texts.count"] == "{count} 句"
    card, below = page.cards["idle"], page.cards["running"]
    height, top = card.height(), place(below, page).top()
    QTest.mouseClick(card.button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert card.button.isChecked()
    assert [names.isVisible() for names in page.lists.values()] == [True] + [False] * 5
    assert [row.name for row in page.lists["idle"].rows] == ["a", "b"]
    assert all(row.isVisible() for row in page.lists["idle"].rows)
    # Inside of its card, which moved the others down.
    assert card.height() > height
    assert place(below, page).top() - top == card.height() - height
    card.button.click()
    QApplication.processEvents()
    assert not page.lists["idle"].isVisible()
    assert (card.height(), place(below, page).top()) == (height, top)


def test_number_of_texts_is_always_the_one_of_the_settings(page, settings):
    button = page.cards["paused"].button
    assert button.text() == "未填写"
    add(page.lists["paused"], "a")
    assert button.text() == "1 句"
    settings.texts = texts(paused=["a", "b", "c"])
    assert button.text() == "3 句"
    settings.texts = texts()
    assert button.text() == "未填写"


def test_page_that_is_made_again_shows_no_texts(page, settings):
    again = TextsPage(settings)
    assert not any(card.button.isChecked() for card in again.cards.values())
    assert all(names.isHidden() for names in again.lists.values())
    again.deleteLater()


def test_tab_skips_the_texts_that_are_not_shown(collapsed, settings):
    page = collapsed
    settings.texts = texts(idle=["a"], active=["x", "y"])
    page.cards["active"].button.click()
    QApplication.processEvents()
    names = page.lists["active"]
    expected = [page.random.indicator, page.interval]
    for state, card in page.cards.items():
        expected.append(card.button)
        if state == "active":
            for row in names.rows:
                expected += [row.rename_button, row.delete_button]
            expected.append(names.add_button)
    assert len(expected) == 2 + 6 + 2 * 2 + 1
    page.random.indicator.setFocus()
    order = []
    for _ in expected:
        widget = page.focusWidget()
        order.append(next(e for e in expected if e is widget or e.isAncestorOf(widget)))
        QTest.keyClick(widget, Qt.Key.Key_Tab)
        QApplication.processEvents()
    assert order == expected


def test_texts_and_settings_of_the_file_are_shown(page, settings, changes):
    written = texts(True, 45, idle=["b", "a"], inactive=["z"], paused=[WIDE])
    settings.texts = written
    assert shown(page) == written.states
    assert page.random.isChecked()
    assert page.interval.value() == 45
    for state, names in page.lists.items():
        assert names.empty.isVisible() == (not written.states[state])
    settings.texts = texts(False, 600, idle=["a", "b"])
    assert shown(page) == texts(idle=["a", "b"]).states
    assert not page.random.isChecked()
    assert page.interval.value() == 600
    # Showing them changed nothing.
    assert changes == [written, texts(False, 600, idle=["a", "b"])]
    settings.transparency = 30
    assert settings.texts == texts(False, 600, idle=["a", "b"])


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("by_key", [True, False])
def test_texts_can_be_added_changed_and_deleted(page, settings, changes, state, by_key):
    names = page.lists[state]
    editor = open_editor(names)
    assert page.focusWidget() is editor.edit
    QTest.keyClicks(editor.edit, "  first   one ")
    assert changes == []
    save(editor, by_key)
    assert settings.texts == texts(**{state: ["first one"]})
    assert len(changes) == 1
    assert page.focusWidget() is names.add_button
    add(names, "second")
    assert shown(page) == texts(**{state: ["first one", "second"]}).states
    row = names.rows[0]
    # A text is not a name.
    assert row.rename_button.text() == STRINGS["texts.change"]
    assert row.delete_button.text() == STRINGS["options.delete"]
    editor = open_editor(names, row)
    assert editor.edit.text() == "first one"
    editor.edit.setText("other")
    save(editor, by_key)
    assert shown(page) == texts(**{state: ["other", "second"]}).states
    assert settings.texts == texts(**{state: ["other", "second"]})
    assert names.rows[0] is row
    row.delete_button.click()
    assert shown(page) == settings.texts.states == texts(**{state: ["second"]}).states
    assert len(changes) == 4
    wait_for_new_click()
    names.rows[0].delete_button.click()
    assert settings.texts == texts()
    assert names.empty.isVisible()
    # The other settings were never changed.
    assert all(change[1:] == (False, 10) for change in changes)


@pytest.mark.parametrize("adding", [True, False])
@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("x" * (MAX_LENGTH + 1), "long"),
        (chr(0x1F600) * (MAX_LENGTH + 1), "long"),
        ("a" + chr(1) + "b", "characters"),
        ("B", "duplicate"),
        (" b ", "duplicate"),
    ],
)
def test_invalid_texts_are_explained_and_kept(
    page, settings, changes, adding, text, reason
):
    settings.texts = texts(paused=["A", "B", "C"], idle=["x"])
    changes.clear()
    names = page.lists["paused"]
    row = None if adding else names.rows[0]
    editor = open_editor(names, row)
    editor.edit.setText(text)
    save(editor)
    assert editor.error.isVisible() and editor.edit.isError()
    assert editor.error.text() == STRINGS[f"texts.error.{reason}"]
    assert editor.edit.text() == text
    assert changes == []
    # Longer than a name can be, and the same as in another state.
    for valid in ("x" * 21, WIDE, "x"):
        editor = (row or names.new_row).editor or open_editor(names, row)
        editor.edit.setText(valid)
        save(editor)
        assert valid in settings.texts.states["paused"]
        if adding:
            editor = open_editor(names)
    assert settings.texts.states["idle"] == ["x"]


def test_random_order_and_interval_are_saved_at_once(page, settings, changes):
    settings.texts = texts(idle=["a"])
    changes.clear()
    QTest.mouseClick(page.random.indicator, Qt.MouseButton.LeftButton)
    assert settings.texts == texts(True, 10, idle=["a"])
    wait_for_new_click()
    page.random.indicator.setFocus()
    QTest.keyClick(page.random.indicator, Qt.Key.Key_Space)
    assert settings.texts == texts(False, 10, idle=["a"])
    assert len(changes) == 2
    field = page.interval.lineEdit()
    count = 2
    # Too short, too long or nothing: it stays what it was.
    for typed, saved, new in (
        ("30", 30, True),
        ("3", 3, True),
        ("600", 600, True),
        ("2", 600, False),
        ("601", 600, False),
        ("", 600, False),
        ("45", 45, True),
    ):
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, typed) if typed else QTest.keyClick(field, Qt.Key.Key_Delete)
        # Not while it is typed.
        assert len(changes) == count
        QTest.keyClick(field, Qt.Key.Key_Return)
        count += new
        assert len(changes) == count
        assert settings.texts == texts(False, saved, idle=["a"])
        assert page.interval.value() == saved


def test_typing_an_interval_does_not_change_it_before_enter(page, settings, changes):
    field = page.interval.lineEdit()
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "45")
    assert changes == []
    # Something else changes meanwhile.
    settings.texts = texts(idle=["a"])
    assert field.text().startswith("45")
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert settings.texts == texts(False, 45, idle=["a"])


def test_a_state_can_have_20_texts_and_no_more(page, settings, changes):
    full = [str(number) for number in range(MAX_TEXTS)]
    settings.texts = texts(running=full[:-1], paused=["p"])
    names = page.lists["running"]
    assert names.add_button.isEnabled()
    add(names, "last")
    assert len(settings.texts.states["running"]) == 20
    assert not names.add_button.isEnabled()
    # Only this one.
    assert all(
        other.add_button.isEnabled() for other in page.lists.values() if other is not names
    )
    assert names.new_row is None
    # They can still be changed and deleted.
    editor = open_editor(names, names.rows[0])
    editor.edit.setText("changed")
    save(editor)
    assert settings.texts.states["running"][0] == "changed"
    assert not names.add_button.isEnabled()
    wait_for_new_click()
    names.rows[0].delete_button.click()
    QApplication.processEvents()
    assert len(settings.texts.states["running"]) == 19
    assert names.add_button.isEnabled()


def test_a_text_typed_while_the_last_one_came_from_elsewhere_is_not_added(
    page, settings, changes, capfd
):
    full = [str(number) for number in range(MAX_TEXTS)]
    settings.texts = texts(active=full[:-1])
    names = page.lists["active"]
    editor = open_editor(names)
    editor.edit.setText("mine")
    settings.texts = texts(active=full)
    changes.clear()
    save(editor)
    assert changes == []
    assert settings.texts == texts(active=full)
    assert shown(page) == texts(active=full).states
    assert not names.add_button.isEnabled()
    assert names.new_row is None
    # Qt only prints errors of what a click does.
    assert "Error" not in capfd.readouterr().err


def test_quick_clicks_only_delete_one_text(page, settings):
    settings.texts = texts(idle=["a", "b", "c"])
    QApplication.processEvents()
    button = page.lists["idle"].rows[0].delete_button
    page.ensureWidgetVisible(button)
    QApplication.processEvents()
    position = button.mapTo(page, button.rect().center())
    for _ in range(3):
        click_at(page, position, QTest.mouseDClick)
        assert settings.texts == texts(idle=["b", "c"])
    wait_for_new_click()
    click_at(page, position)
    assert settings.texts == texts(idle=["c"])


@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
def test_quick_clicks_only_show_the_texts_of_a_state_once(collapsed, settings, send):
    page = collapsed
    settings.texts = texts(idle=["a"])
    # One that has texts, and one that has none.
    for state in ("idle", "running"):
        button = page.cards[state].button
        page.ensureWidgetVisible(button)
        QApplication.processEvents()
        position = button.mapTo(page, button.rect().center())
        for _ in range(3):
            click_at(page, position, send)
            assert page.lists[state].isVisible()
        wait_for_new_click()


@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
def test_quick_clicks_only_hide_the_texts_of_one_state(collapsed, settings, send):
    page = collapsed
    *_, before, last = STATES
    settings.texts = texts(**{last: list("abcdefgh")})
    QApplication.processEvents()
    previous, card = page.cards[before], page.cards[last]
    rest = page.widget().height() - place(card, page).top()
    card.button.click()
    QApplication.processEvents()
    # When they are hidden, the page becomes shorter and scrolls. Then, the
    # button of the previous state is in the same place.
    distance = place(card, page).top() - place(previous, page).top()
    y = page.viewport().height() - rest - distance
    page.verticalScrollBar().setValue(place(card, page).top() - y)
    QApplication.processEvents()
    position = card.button.mapTo(page, card.button.rect().center())
    for _ in range(3):
        click_at(page, position, send)
        assert page.lists[last].isHidden()
        assert page.lists[before].isHidden()
    # Its text is another one, so it is not as wide.
    button = previous.button
    assert QRect(button.mapTo(page, QPoint()), button.size()).contains(position)
    wait_for_new_click()
    click_at(page, position)
    assert page.lists[before].isVisible()


def test_switch_follows_the_accent_of_the_system(page):
    accent = QColor("#c04060")
    page.set_accent(accent)
    indicator = page.random.indicator
    assert indicator.lightCheckedColor == indicator.darkCheckedColor == accent


def test_tab_goes_from_top_to_bottom(page, settings):
    settings.texts = texts(idle=["a"], active=["x", "y"])
    names = page.lists["paused"]
    open_editor(names)
    expected = [page.random.indicator, page.interval]
    for state, group in page.lists.items():
        expected.append(page.cards[state].button)
        for row in group.rows:
            expected += [row.rename_button, row.delete_button]
        if group.new_row:
            editor = group.new_row.editor
            expected += [editor.edit, editor.save_button, editor.cancel_button]
        # Below its texts, like the one for the steps of a category.
        expected.append(group.add_button)
    assert len(expected) == 2 + 6 + 6 + 2 * 3 + 3
    page.random.indicator.setFocus()
    order = []
    for _ in expected:
        widget = page.focusWidget()
        order.append(
            next(e for e in expected if e is widget or e.isAncestorOf(widget))
        )
        QTest.keyClick(widget, Qt.Key.Key_Tab)
        QApplication.processEvents()
    assert order == expected


# Nothing is shown here. It only asks for sizes, which depend on the fonts.
NEEDED = guard.GUARD + """
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication

app = QApplication([])
from godraw.main_window import NAVIGATION_WIDTH, MainWindow
from godraw.settings import Settings
from godraw.texts_page import TextsPage

settings = Settings(Path(sys.argv[1]))
window = MainWindow(settings, lambda limit: [])
page = TextsPage(settings)
print("platform", app.platformName())
print("sizes", window.minimumSizeHint().width() - NAVIGATION_WIDTH,
      page.widget().minimumSizeHint().width())
"""


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
def test_page_fits_into_the_smallest_main_window(tmp_path, platform):
    # With real windows, controls are a little wider than in the other tests.
    command = [sys.executable, "-c", NEEDED, str(tmp_path / "settings.ini")]
    environment = {**os.environ, "QT_QPA_PLATFORM": platform}
    result = subprocess.run(
        command, env=environment, capture_output=True, text=True, check=True
    )
    lines = result.stdout.splitlines()
    assert f"platform {platform}" in lines
    (sizes,) = [line.split()[1:] for line in lines if line.startswith("sizes")]
    available, needed = map(int, sizes)
    assert 300 < needed <= available


@pytest.mark.parametrize("width", [496, 900])
def test_everything_fits_and_long_texts_are_shortened(page, settings, width):
    page.resize(width, 400)
    settings.texts = texts(idle=[WIDE, "W" * MAX_LENGTH], inactive=["a"])
    for _ in range(3):
        QApplication.processEvents()
    content = page.widget()
    assert content.width() == page.viewport().width()
    labels = [label for label in page.findChildren(QLabel) if label.isVisible()]
    assert len(labels) >= 2 * 2 + 1 + 5 + 3 + 3
    for label in labels:
        assert content.rect().contains(place(label, page)), label.text()
    for card in (page.random, page.interval, *page.lists.values()):
        assert content.rect().contains(place(card, page))
    row = page.lists["idle"].rows[0]
    assert row.name == WIDE
    if width == 496:
        assert row.label.text() != WIDE and row.label.text().endswith(chr(0x2026))
    scroll_bar = page.verticalScrollBar()
    assert scroll_bar.maximum() == content.height() - page.viewport().height() > 0
