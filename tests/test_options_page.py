import json
import subprocess
import sys

import pytest
from helpers import click_at, contrast, wait_for_new_click
from PySide6.QtCore import QEvent, QMargins, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QRegion, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QLabel,
    QMessageBox,
    QWidget,
)
from shiboken6 import isValid

from godraw.controls import SwitchText
from godraw.main_window import MainWindow
from godraw.options import MAX_LENGTH, Options, load_options
from godraw.options_page import Card, NameEditor, OptionsPage
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.theme import BACKGROUND, use_dark

MANY = [f"name {number}" for number in range(60)]
WIDE = [char * MAX_LENGTH for char in ("W", chr(0x6F2B), chr(0x1F600), "&")]
FACE = chr(0x1F600)
# Within a process, QSettings remembers the values it wrote to a file.
READ = """
import json, sys
from pathlib import Path
from godraw.settings import Settings

options = Settings(Path(sys.argv[1])).options
print(json.dumps([list(options.categories.items()), options.steps]))
"""


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


def delete(widget):
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def page(app, settings):
    page = OptionsPage(settings)
    page.resize(500, 400)
    page.show()
    yield page
    delete(page)


def lists(page):
    return page.categories, page.steps


def place(widget, page):
    content = page.widget()
    return QRect(widget.mapTo(content, QPoint()), widget.size())


def shown(page):
    """Return the names in both lists, from top to bottom."""
    QApplication.processEvents()
    for names in lists(page):
        assert all(row.isVisible() for row in names.rows)
    return [
        [
            row.label.text()
            for row in sorted(names.rows, key=lambda r: place(r, page).top())
        ]
        for names in lists(page)
    ]


def test_options_are_listed_in_order(page, settings):
    default = load_options(None)
    assert shown(page) == [list(default.categories), default.steps]
    for options in (
        Options({"B": None, "A": None}, ["y", "x"]),
        # Options with another order of categories are still equal.
        Options({"A": None, "B": None}, ["y", "x"]),
        Options({"A": None, "B": None}, ["x", "y"]),
        # Only the common steps are listed here.
        Options({"A": ["z"], "B": [], "C": None}, ["x", "y"]),
        Options({"A": ["z"]}, []),
        Options({}, []),
        Options({}, ["x"]),
        default,
    ):
        settings.options = options
        assert shown(page) == [list(options.categories), options.steps]


def test_lists_are_only_replaced_if_their_names_change(page, settings):
    categories, steps = ([*names.rows] for names in lists(page))
    settings.transparency = 20
    settings.blur = True
    settings.options = load_options(None)
    assert [names.rows for names in lists(page)] == [categories, steps]

    options = settings.options
    settings.options = options._replace(steps=["x"])
    assert page.categories.rows == categories
    assert not any(row.isVisible() for row in steps)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not any(isValid(row) for row in steps)
    assert all(isValid(row) for row in categories)


def test_changed_lists_are_never_painted_in_the_wrong_place(page, settings):
    def places():
        widgets = [*lists(page), *page.findChildren(Card)]
        return {w: place(w, page) for w in widgets if w.isVisible()}

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                painted.append(places())
            return False

    painted = []
    event_filter = Filter()
    for widget in (page.viewport(), page.widget(), *lists(page)):
        widget.installEventFilter(event_filter)
    for names in (
        (["A"], ["x"]),
        ([], []),
        # A list that was empty has to show its names and hide the hint.
        (["A", "B"], []),
        (["A", "B"], ["x", "y", "z"]),
        (["B", "A"], ["x", "z"]),
        (MANY, []),
        ([], MANY),
        (["A"], []),
        ([], ["x"]),
    ):
        painted.clear()
        settings.options = Options(dict.fromkeys(names[0]), names[1])
        for _ in range(5):
            QApplication.processEvents()
        assert painted
        assert painted == [places()] * len(painted)


def test_lists_have_titles_and_say_if_they_are_empty(page, settings):
    def visible():
        QApplication.processEvents()
        labels = [w for w in page.findChildren(QLabel) if w.isVisible()]
        labels.sort(key=lambda label: place(label, page).top())
        return [label.text() for label in labels]

    titles = [STRINGS["options.categories"], STRINGS["options.steps"]]
    empty = STRINGS["options.empty"]
    for options, expected in (
        (Options({"A": None}, ["x"]), [titles[0], "A", titles[1], "x"]),
        (Options({}, ["x"]), [titles[0], empty, titles[1], "x"]),
        (Options({"A": None}, []), [titles[0], "A", titles[1], empty]),
        (Options({}, []), [titles[0], empty, titles[1], empty]),
        (Options({"A": None}, ["x"]), [titles[0], "A", titles[1], "x"]),
    ):
        settings.options = options
        assert visible() == expected


def test_page_looks_like_the_settings_of_windows(page, settings):
    settings.options = Options({"A": None, "B": None}, [])
    QApplication.processEvents()
    labels = {w.text(): w for w in page.findChildren(QLabel) if w.isVisible()}
    cards = []
    for text in ("A", "B", STRINGS["options.empty"]):
        label = labels.pop(text)
        card = label.parentWidget()
        assert card.height() == 68
        assert card.borderRadius == 4
        assert label.geometry().left() == 16
        visible = [w for w in card.findChildren(QAbstractButton) if w.isVisible()]
        visible.sort(key=QWidget.x)
        last = max([label, *visible], key=lambda w: w.geometry().right())
        assert last.geometry().right() == card.width() - 1 - 16
        for widget, following in zip([label, *visible], visible):
            assert following.x() - widget.geometry().right() - 1 == 8
        assert [w.text() for w in visible] == [
            STRINGS[f"options.{key}"]
            for key in ("category_steps", "rename", "delete")
            if text != STRINGS["options.empty"]
        ]
        # In the middle of the card.
        assert abs(label.geometry().center().y() - card.rect().center().y()) <= 1
        cards.append(place(card, page))
    # The last one says that there are no steps. It is less noticeable.
    assert label.lightColor == QColor("#9e000000")
    assert label.darkColor == QColor("#c5ffffff")
    assert cards[1].top() - cards[0].bottom() - 1 == 4

    titles = [labels.pop(STRINGS[f"options.{k}"]) for k in ("categories", "steps")]
    assert labels == {}
    for title, card in zip(titles, (cards[0], cards[2])):
        assert title.font().weight() == QFont.Weight.DemiBold
        assert title.height() >= title.fontMetrics().height()
    for names, card in zip(lists(page), (cards[0], cards[2])):
        button = place(names.add_button, page)
        assert names.add_button.text() == STRINGS["options.add"]
        assert button.right() == card.right()
        assert card.top() - button.bottom() - 1 == 10
    # Much more space than in a group.
    assert button.top() - cards[1].bottom() - 1 == 34


def test_long_names_are_shortened_and_always_plain_text(page, settings):
    long = '<b>&"' + chr(0x6F2B) * (MAX_LENGTH - 5)
    settings.options = Options({long: None}, ["<b>", "a & b", long])
    for width, shortened in ((600, False), (300, True)):
        page.resize(width, 400)
        texts = shown(page)
        assert texts[1][:2] == ["<b>", "a & b"]
        for names in texts:
            assert (names[-1] != long) == shortened
            assert long.startswith(names[-1].rstrip(chr(0x2026)))
    for names in lists(page):
        document = QTextDocument()
        document.setHtml(names.rows[-1].label.toolTip())
        assert document.toPlainText() == long


# The button for the steps of a category needs 313 with its longer name.
@pytest.mark.parametrize("size", [QSize(320, 150), QSize(500, 400), QSize(1200, 900)])
@pytest.mark.parametrize(
    "names", [([], []), (["a"], []), (MANY, WIDE), (WIDE, MANY)]
)
def test_everything_fits_and_can_be_reached(page, settings, size, names):
    page.resize(size)
    settings.options = Options(dict.fromkeys(names[0]), names[1])
    for _ in range(3):
        QApplication.processEvents()
    content = page.widget()
    assert content.width() == page.viewport().width()
    labels = [label for label in page.findChildren(QLabel) if label.isVisible()]
    assert len(labels) == 2 + sum(max(1, len(group)) for group in names)
    places = sorted((place(label, page) for label in labels), key=QRect.top)
    for rect, below in zip(places, places[1:]):
        assert rect.bottom() < below.top()
    for label, rect in ((label, place(label, page)) for label in labels):
        assert content.rect().contains(rect)
        assert rect.height() >= label.sizeHint().height()
    # They do not fill the rest of the page.
    for group in lists(page):
        assert group.height() == group.sizeHint().height()
    scroll_bar = page.verticalScrollBar()
    assert (scroll_bar.maximum() > 0) == (content.height() > page.viewport().height())
    assert scroll_bar.maximum() == max(0, content.height() - page.viewport().height())


def options_window(settings):
    """Return the main window with this page, which is not its first one."""
    window = MainWindow(settings, lambda limit: [])
    window.pages.setCurrentWidget(window.options)
    return window


def test_names_are_readable(app, settings, dark):
    window = options_window(settings)
    window.show()
    QApplication.processEvents()
    settings.options = Options({"MMM": None}, [])
    page = window.options
    QApplication.processEvents()
    labels = [label for label in page.findChildren(QLabel) if label.isVisible()]
    assert len(labels) == 4
    for label in labels:
        area = QRect(label.mapTo(window, QPoint()), label.size())
        image = window.grab(area).toImage()
        behind = image.pixelColor(image.width() - 1, 0)
        best = max(
            contrast(image.pixelColor(x, y), behind)
            for x in range(min(image.width(), 80))
            for y in range(image.height())
        )
        assert best >= 4.5, label.text()
    delete(window)


def open_editor(names, row=None):
    """Start to change a row, or to add a name."""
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


def current(settings):
    return [list(settings.options.categories), settings.options.steps]


def center(page, widget):
    QApplication.processEvents()
    return widget.mapTo(page, widget.rect().center())


def in_view(page, widget):
    """Return where it is in the visible part of the page."""
    return QRect(widget.mapTo(page.viewport(), QPoint()), widget.size())


@pytest.fixture
def changes(settings):
    changes = []
    settings.changed.connect(lambda: changes.append(settings.options))
    return changes


@pytest.mark.parametrize("by_key", [True, False])
@pytest.mark.parametrize("index", [0, 1])
def test_names_can_be_added(page, settings, changes, index, by_key):
    names = lists(page)[index]
    expected = current(settings)
    for number, (text, name) in enumerate([("new", "new"), ("  a   b ", "a b")], 1):
        editor = open_editor(names)
        assert page.focusWidget() is editor.edit
        assert editor.edit.text() == ""
        QTest.keyClicks(editor.edit, text)
        assert changes == changes[: number - 1]
        save(editor, by_key)
        expected[index].append(name)
        assert shown(page) == current(settings) == expected
        assert len(changes) == number
        assert names.new_row is None
        assert page.focusWidget() is names.add_button
        assert names.rows[-1].editor is None


def test_names_can_be_added_to_empty_lists(page, settings):
    settings.options = Options({}, [])
    for names in lists(page):
        editor = open_editor(names)
        empty = [w for w in names.findChildren(Card) if w not in names.rows]
        # Only the field is left.
        assert [w for w in empty if w.isVisible()] == [names.new_row]
        editor.cancel_button.click()
        QApplication.processEvents()
        assert [w.isVisible() for w in names.findChildren(Card)].count(True) == 1
        editor = open_editor(names)
        QTest.keyClicks(editor.edit, "x")
        save(editor)
    assert shown(page) == current(settings) == [["x"], ["x"]]


@pytest.mark.parametrize("by_key", [True, False])
def test_renamed_categories_keep_their_position_and_steps(
    page, settings, changes, by_key
):
    settings.options = Options({"A": None, "B": ["x"], "C": []}, ["x", "y"])
    rows = list(page.categories.rows)
    for index, (old, new) in enumerate([("A", "a"), ("B", "D"), ("C", "E")]):
        changes.clear()
        editor = open_editor(page.categories, rows[index])
        assert page.focusWidget() is editor.edit
        assert editor.edit.selectedText() == editor.edit.text() == old
        assert not rows[index].label.isVisible()
        # This replaces the old name, because it is selected.
        QTest.keyClicks(editor.edit, new)
        save(editor, by_key)
        assert len(changes) == 1
        assert page.focusWidget() is rows[index].rename_button
        assert rows[index].label.toolTip() and new in rows[index].label.toolTip()
    assert page.categories.rows == rows
    assert shown(page) == [["a", "D", "E"], ["x", "y"]]
    assert list(settings.options.categories.items()) == [
        ("a", None),
        ("D", ["x"]),
        ("E", []),
    ]


def test_renamed_names_are_shortened_again(page, settings):
    long = chr(0x6F2B) * MAX_LENGTH
    page.resize(400, 400)
    settings.options = Options({"A": None}, [long])
    for names, name, shortened in (
        (page.categories, long, True),
        (page.steps, "A", False),
    ):
        editor = open_editor(names, names.rows[0])
        editor.edit.setText(name)
        save(editor)
        label = names.rows[0].label
        assert (label.text() != name) == shortened
        assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
        assert name in label.toolTip()


def test_renaming_a_common_step_does_not_change_other_steps(page, settings):
    settings.options = Options({"A": ["x", "y"], "B": None}, ["x", "y", "z"])
    editor = open_editor(page.steps, page.steps.rows[1])
    QTest.keyClicks(editor.edit, "new")
    save(editor)
    assert settings.options == Options({"A": ["x", "y"], "B": None}, ["x", "new", "z"])
    assert shown(page)[1] == ["x", "new", "z"]


@pytest.mark.parametrize("finish", ["cancel", "escape", "same", "spaces"])
@pytest.mark.parametrize("index", [0, 1])
def test_without_a_new_name_nothing_changes(page, changes, index, finish):
    names = lists(page)[index]
    row, before = names.rows[1], shown(page)
    editor = open_editor(names, row)
    if finish == "cancel":
        editor.edit.setText("new")
        editor.cancel_button.click()
    elif finish == "escape":
        editor.edit.setText("new")
        QTest.keyClick(editor.edit, Qt.Key.Key_Escape)
    else:
        if finish == "spaces":
            editor.edit.setText(f"  {row.name} ")
        save(editor)
    assert shown(page) == before and changes == []
    assert row.editor is None and not editor.isVisible()
    assert page.focusWidget() is row.rename_button
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(editor)
    # The next time, it starts with the name again.
    assert open_editor(names, row).edit.text() == row.name


@pytest.mark.parametrize("by_key", [True, False])
def test_adding_can_be_cancelled(page, changes, by_key):
    before = shown(page)
    for names in lists(page):
        editor = open_editor(names)
        editor.edit.setText("new")
        row = names.new_row
        if by_key:
            # Also from the buttons next to the field.
            QTest.keyClick(editor.save_button, Qt.Key.Key_Escape)
        else:
            editor.cancel_button.click()
        assert names.new_row is None and not row.isVisible()
        assert page.focusWidget() is names.add_button
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(row)
        assert open_editor(names).edit.text() == ""
        QTest.keyClick(names.new_row.editor.edit, Qt.Key.Key_Escape)
    assert shown(page) == before and changes == []


@pytest.mark.parametrize("adding", [True, False])
@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("x" * (MAX_LENGTH + 1), "long"),
        (FACE * (MAX_LENGTH + 1), "long"),
        ("a" + chr(1) + "b", "characters"),
        ("B", "duplicate"),
        (" b ", "duplicate"),
    ],
)
def test_invalid_names_are_explained_and_kept(
    page, settings, changes, adding, text, reason
):
    settings.options = Options({"B": None}, ["A", "B", "C"])
    changes.clear()
    names = page.steps
    row = None if adding else names.rows[0]
    editor = open_editor(names, row)
    assert not editor.error.isVisible()
    for by_key in (True, False, True):
        editor.edit.setText("other")
        editor.edit.setText(text)
        assert not editor.error.isVisible() and not editor.edit.isError()
        save(editor, by_key)
        assert editor.error.isVisible() and editor.edit.isError()
        assert editor.error.text() == STRINGS[f"options.error.{reason}"]
        assert editor.edit.text() == text
        # To correct it right away.
        assert page.focusWidget() is editor.edit
        assert changes == [] and (row or names.new_row).editor is editor
    assert [r.name for r in names.rows] == ["A", "B", "C"]
    # Only changing the case is allowed, unlike for a new name.
    editor.edit.setText("a" if row else "D")
    save(editor)
    assert len(changes) == 1
    assert settings.options.steps == (["a", "B", "C"] if row else ["A", "B", "C", "D"])


def test_the_same_name_can_be_used_in_different_rows(page, settings):
    settings.options = Options({"A": None}, ["B"])
    for names, name in zip(lists(page), "BA"):
        editor = open_editor(names)
        QTest.keyClicks(editor.edit, name)
        save(editor)
    assert shown(page) == current(settings) == [["A", "B"], ["B", "A"]]


def test_first_changes_of_the_defaults_survive_a_restart(page, settings, tmp_path):
    categories, steps = (list(names) for names in current(settings))
    editor = open_editor(page.categories)
    # Each of these counts as two characters for a text field.
    editor.edit.insert(FACE * MAX_LENGTH)
    save(editor)
    # This only changes the order.
    page.categories.rows[0].delete_button.click()
    editor = open_editor(page.categories)
    editor.edit.setText(categories[0])
    save(editor)
    page.steps.rows[0].delete_button.click()
    # The file is saved by itself.
    QTest.qWait(50)
    command = [sys.executable, "-c", READ, tmp_path / "settings.ini"]
    output = subprocess.run(command, capture_output=True, check=True).stdout
    expected = [*categories[1:], FACE * MAX_LENGTH, categories[0]]
    assert json.loads(output) == [[[name, None] for name in expected], steps[1:]]
    page.resize(800, 400)
    assert shown(page) == [expected, steps[1:]]


def test_only_changing_the_order_is_saved(page, settings, tmp_path):
    settings.options = before = Options({"A": None, "B": None}, ["x"])
    page.categories.rows[0].delete_button.click()
    editor = open_editor(page.categories)
    editor.edit.setText("A")
    save(editor)
    # Options with another order are still equal.
    assert settings.options == before
    QTest.qWait(50)
    command = [sys.executable, "-c", READ, tmp_path / "settings.ini"]
    output = subprocess.run(command, capture_output=True, check=True).stdout
    assert json.loads(output) == [[["B", None], ["A", None]], ["x"]]


def test_unsaved_text_stays_until_it_is_saved_or_cancelled(app, settings):
    window = options_window(settings)
    window.open()
    settings.options = Options({"A": None, "B": None, "C": None}, ["x", "y"])
    page = window.options
    categories, steps = lists(page)
    editors = [
        open_editor(categories),
        open_editor(categories, categories.rows[0]),
        open_editor(categories, categories.rows[2]),
        open_editor(steps, steps.rows[1]),
        open_editor(steps),
    ]
    texts = ["new", "", "x" * (MAX_LENGTH + 5), "  z", FACE]
    for editor, text in zip(editors, texts):
        editor.edit.setText(text)
    # It stays there, even with an error.
    save(editors[2])

    def change_pages():
        window.pages.setCurrentWidget(window.floating)
        QApplication.processEvents()
        window.pages.setCurrentWidget(page)

    def close_and_open():
        assert window.close()
        QApplication.processEvents()
        window.open()

    def change_theme():
        use_dark(True)
        QApplication.processEvents()
        use_dark(False)

    for action in (
        lambda: setattr(settings, "transparency", 5),
        lambda: setattr(settings, "blur", True),
        change_pages,
        close_and_open,
        change_theme,
        categories.rows[1].delete_button.click,
        steps.rows[0].delete_button.click,
        # Clicking it again only continues.
        categories.add_button.click,
        # As if something else had changed them.
        lambda: setattr(
            settings, "options", Options({"C": None, "D": ["x"], "A": None}, ["w", "y"])
        ),
    ):
        action()
        QApplication.processEvents()
        for editor, text in zip(editors, texts):
            assert isValid(editor) and editor.isVisible()
            assert editor.edit.text() == text
    for number in (0, 3, 4):
        save(editors[number])
    assert current(settings) == [["C", "D", "A", "new"], ["w", "z", FACE]]
    assert [editor.edit.text() for editor in editors[1:3]] == texts[1:3]
    delete(window)


def test_names_can_be_deleted(page, settings, changes):
    settings.options = Options({"A": None, "B": None, "C": None}, ["x"])
    names = page.categories
    for index, remaining in ((1, ["A", "C"]), (1, ["A"]), (0, [])):
        changes.clear()
        row = names.rows[index]
        row.delete_button.setFocus()
        row.delete_button.click()
        assert len(changes) == 1
        assert shown(page) == current(settings) == [remaining, ["x"]]
        # Pressing the key again must not also delete the next one.
        following = [*names.rows[index:], *names.rows[::-1]]
        expected = following[0].steps_button if following else names.add_button
        assert page.focusWidget() is expected
        assert not row.isVisible()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(row)


def test_deleting_moves_the_focus_into_a_field_that_is_open(page, settings):
    settings.options = Options({"A": None, "B": None}, [])
    names = page.categories
    editor = open_editor(names, names.rows[1])
    names.rows[0].delete_button.setFocus()
    names.rows[0].delete_button.click()
    assert page.focusWidget() is editor.edit
    # The focus only moves if it was there.
    page.steps.add_button.setFocus()
    settings.options = Options({}, [])
    assert page.focusWidget() is page.steps.add_button


def find_question(page):
    (box,) = page.findChildren(QMessageBox)
    assert box.isVisible()
    # The floating window can still be used, for example to pause the timer.
    assert box.windowModality() == Qt.WindowModality.WindowModal
    return box


def answer_question(page, question, name, answer):
    QApplication.processEvents()
    box = find_question(page.window())
    assert box.textFormat() == Qt.TextFormat.PlainText
    assert box.text() == STRINGS[f"options.{question}_title"].format(name=name)
    assert box.informativeText() == STRINGS["options.question_text"]
    # The safe one is last, and is used by default.
    buttons = sorted(box.buttons(), key=lambda b: b.mapTo(box, QPoint()).x())
    assert [button.text() for button in buttons] == [
        STRINGS[f"options.{question}"],
        STRINGS["options.cancel"],
    ]
    assert box.defaultButton() is box.escapeButton() is buttons[1]
    if answer == question:
        buttons[0].click()
    elif answer == "cancel":
        buttons[1].click()
    elif answer == "escape":
        QTest.keyClick(box, Qt.Key.Key_Escape)
    else:
        # Otherwise, the app could not exit.
        assert box.close()
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert page.window().findChildren(QMessageBox) == []


# Even if it has none of its own steps left.
@pytest.mark.parametrize("own", [["x"], []])
@pytest.mark.parametrize("answer", ["delete", "cancel", "escape", "close"])
def test_deleting_own_steps_has_to_be_confirmed(page, settings, changes, own, answer):
    name = "<b>&amp;"
    options = Options({"A": None, name: own, "C": None}, ["y"])
    settings.options = options
    changes.clear()
    row = page.categories.rows[1]
    row.delete_button.setFocus()
    row.delete_button.click()
    assert changes == [] and shown(page)[0] == list(options.categories)
    answer_question(page, "delete", name, answer)
    if answer == "delete":
        assert changes == [Options({"A": None, "C": None}, ["y"])]
        assert shown(page)[0] == ["A", "C"]
        assert page.focusWidget() is page.categories.rows[1].steps_button
    else:
        assert changes == [] and settings.options == options
        assert page.categories.rows[1] is row
        assert page.focusWidget() is row.delete_button


@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
@pytest.mark.parametrize(
    ("index", "row"), [(0, 0), (0, 1), (0, -1), (1, 0), (1, -1), (0, None)]
)
@pytest.mark.parametrize("many", [False, True])
def test_quick_clicks_only_delete_one_name(page, settings, send, index, row, many):
    single = row is None
    names = [list(MANY if many else "ABC"), list(MANY if many else "xyz")]
    if single:
        names[index], row = ["A"], 0
    settings.options = Options(dict.fromkeys(names[0]), names[1])
    QApplication.processEvents()
    button = lists(page)[index].rows[row].delete_button
    page.ensureWidgetVisible(button)
    if row == -1 and index == 1:
        # Then the page becomes shorter and scrolls.
        scroll_bar = page.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.maximum())
    position = center(page, button)
    del names[index][row]
    for _ in range(3):
        click_at(page, position, send)
        assert shown(page) == current(settings) == names
        assert not any(group.new_row for group in lists(page))
        assert not any(r.editor for group in lists(page) for r in group.rows)
    if many and row != -1 and not single:
        # Later, the next one can be deleted in the same place.
        wait_for_new_click()
        click_at(page, position)
        del names[index][row]
        assert shown(page) == names


def test_quick_clicks_on_other_buttons_do_not_delete_names(page, settings):
    row = page.categories.rows[1]
    before = shown(page)
    for name in ("cancel_button", "save_button"):
        editor = open_editor(page.categories, row)
        wait_for_new_click()
        position = center(page, getattr(editor, name))
        for _ in range(3):
            click_at(page, position)
            assert row.editor is None
            assert shown(page) == current(settings) == before
        # Otherwise, this would not test anything.
        buttons = {"cancel_button": row.delete_button, "save_button": row.rename_button}
        place_ = QRect(buttons[name].mapTo(page, QPoint()), buttons[name].size())
        assert place_.contains(position)


def move_question(page, text, position):
    """Move the question, like a user, until this button is there."""
    box = find_question(page)
    (button,) = [b for b in box.buttons() if b.text() == text]
    box.move(box.pos() + position - button.mapToGlobal(button.rect().center()))
    QApplication.processEvents()
    assert button.mapToGlobal(button.rect().center()) == position
    return box


@pytest.mark.parametrize("confirmed", [True, False])
@pytest.mark.parametrize("question", ["delete", "common"])
def test_quick_clicks_do_not_answer_the_question(page, settings, question, confirmed):
    # The question must fit on the screen above the category.
    page.move(200, 200)
    options = Options({"A": None, "B": ["x"]}, ["y"])
    settings.options = options
    row = page.categories.rows[1]
    target = row.delete_button if question == "delete" else expand(row).own_switch.indicator
    QApplication.processEvents()
    position = target.mapToGlobal(target.rect().center())
    click_at(page, page.mapFromGlobal(position))
    text = STRINGS[f"options.{question if confirmed else 'cancel'}"]
    box = move_question(page, text, position)
    for _ in range(2):
        click_at(box, box.mapFromGlobal(position))
        assert page.findChildren(QMessageBox) == [box] and box.isVisible()
        assert settings.options == options

    wait_for_new_click()
    click_at(box, box.mapFromGlobal(position))
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert page.findChildren(QMessageBox) == []
    if confirmed:
        options.categories.pop("B")
        if question == "common":
            options.categories["B"] = None
    assert settings.options == options


@pytest.mark.parametrize("below", ["steps_button", "rename_button", "delete_button"])
@pytest.mark.parametrize("confirmed", [True, False])
@pytest.mark.parametrize("question", ["delete", "common"])
def test_quick_clicks_on_the_question_do_not_reach_the_page(
    page, settings, question, confirmed, below
):
    # The question must fit on the screen above the first row.
    page.move(200, 200)
    settings.options = Options({"A": None, "B": None, "C": ["x"]}, ["y"])
    QApplication.processEvents()
    first, _, last = page.categories.rows
    if question == "delete":
        last.delete_button.click()
    else:
        expand(last).own_switch.indicator.click()
    QApplication.processEvents()
    target = getattr(first, below)
    position = target.mapToGlobal(target.rect().center())
    text = STRINGS[f"options.{question if confirmed else 'cancel'}"]
    box = move_question(page, text, position)
    click_at(box, box.mapFromGlobal(position))
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert page.findChildren(QMessageBox) == []
    remaining = list("AB" if confirmed and question == "delete" else "ABC")
    for _ in range(2):
        click_at(page, page.mapFromGlobal(position))
        assert shown(page) == current(settings) == [remaining, ["y"]]
        assert first.editor is None and first.section is None

    # Later, the same place can be clicked.
    wait_for_new_click()
    click_at(page, page.mapFromGlobal(position))
    if below == "rename_button":
        assert first.editor
    elif below == "steps_button":
        assert first.section.isVisible()
    else:
        assert shown(page)[0] == remaining[1:]


@pytest.mark.parametrize("below", ["own_switch", "delete_button"])
@pytest.mark.parametrize("confirmed", [True, False])
def test_quick_clicks_on_the_question_do_not_change_other_steps(
    page, settings, confirmed, below
):
    # The question must fit on the screen above the first row.
    page.move(200, 200)
    settings.options = Options({"A": None, "B": ["x"], "C": ["z"]}, ["y"])
    first, second, last = page.categories.rows
    if below == "own_switch":
        target = expand(first).own_switch.indicator
    else:
        target = expand(second).own.rows[0].delete_button
    QApplication.processEvents()
    position = target.mapToGlobal(target.rect().center())
    last.delete_button.click()
    text = STRINGS[f"options.{'delete' if confirmed else 'cancel'}"]
    box = move_question(page, text, position)
    click_at(box, box.mapFromGlobal(position))
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert page.findChildren(QMessageBox) == []
    options = settings.options
    assert ("C" in options.categories) != confirmed
    for _ in range(2):
        click_at(page, page.mapFromGlobal(position))
        assert settings.options == options

    # Later, the same place can be clicked.
    wait_for_new_click()
    click_at(page, page.mapFromGlobal(position))
    changed = {"A": ["y"]} if below == "own_switch" else {"B": []}
    assert settings.options.categories == {**options.categories, **changed}


def test_double_clicking_rename_or_add_only_opens_the_field(page, settings):
    before = shown(page)
    row = page.categories.rows[1]
    click_at(page, center(page, row.rename_button), QTest.mouseDClick)
    assert row.editor.edit.text() == row.name
    wait_for_new_click()
    click_at(page, center(page, page.categories.add_button), QTest.mouseDClick)
    assert page.categories.new_row.editor.isVisible()
    assert not page.categories.new_row.editor.error.isVisible()
    assert current(settings) == before


def test_quick_clicks_on_different_names_all_count(page, settings):
    settings.options = Options(dict.fromkeys("ABCD"), [])
    rows = page.categories.rows
    for row in (rows[3], rows[0]):
        click_at(page, center(page, row.delete_button))
    assert shown(page)[0] == ["B", "C"]


def test_opened_fields_and_errors_can_be_seen(page, settings):
    settings.options = Options(dict.fromkeys(MANY), list(MANY))
    for names in lists(page):
        for row in (None, names.rows[0], names.rows[-1], names.rows[30]):
            page.verticalScrollBar().setValue(0)
            if row:
                page.ensureWidgetVisible(row.rename_button)
            editor = open_editor(names, row)
            card = row or names.new_row
            view = page.viewport().rect()
            assert view.contains(in_view(page, card))
            editor.edit.setText("")
            save(editor)
            assert editor.error.isVisible()
            assert view.contains(in_view(page, card))
            assert card.rect().contains(
                QRect(editor.error.mapTo(card, QPoint()), editor.error.size())
            )
            editor.cancel_button.click()
            QApplication.processEvents()


def test_add_only_continues_if_the_field_is_already_open(page, settings):
    settings.options = Options(dict.fromkeys(MANY), list(MANY))
    for names in lists(page):
        editor = open_editor(names)
        row = names.new_row
        editor.edit.setText("new")
        page.verticalScrollBar().setValue(0)
        names.add_button.setFocus()
        assert not page.viewport().rect().intersects(in_view(page, row))
        names.add_button.click()
        QApplication.processEvents()
        assert names.new_row is row and row.editor is editor
        assert names.findChildren(NameEditor) == [editor]
        assert editor.edit.text() == "new"
        assert page.focusWidget() is editor.edit
        assert page.viewport().rect().contains(in_view(page, row))


def test_page_does_not_scroll_while_names_are_changed(page, settings):
    settings.options = Options(dict.fromkeys(MANY), [])
    QApplication.processEvents()
    page.verticalScrollBar().setValue(1500)
    names = page.categories
    view = page.viewport().rect()
    row = next(r for r in names.rows if view.contains(in_view(page, r)))
    index, before = names.rows.index(row), in_view(page, row)
    row.rename_button.setFocus()

    editor = open_editor(names, row)
    assert in_view(page, row) == before
    QTest.keyClicks(editor.edit, "new")
    save(editor)
    assert in_view(page, row) == before
    editor = open_editor(names, row)
    QTest.keyClick(editor.edit, Qt.Key.Key_Escape)
    assert in_view(page, row) == before
    row.delete_button.setFocus()
    row.delete_button.click()
    QApplication.processEvents()
    assert in_view(page, names.rows[index]) == before
    settings.options = Options({"first": None, **settings.options.categories}, [])
    QApplication.processEvents()
    assert page.verticalScrollBar().value() == 1500

    # Even at the edges.
    row = names.rows[30]
    for y in (4, view.height() - row.height() - 4):
        page.verticalScrollBar().setValue(place(row, page).top() - y)
        assert in_view(page, row).top() == y
        editor = open_editor(names, row)
        assert in_view(page, row).top() == y
        editor.cancel_button.click()


def test_tab_goes_from_top_to_bottom(page, settings):
    def in_rows(names):
        expected = []
        for row in [*names.rows, *([names.new_row] if names.new_row else [])]:
            if row.editor:
                editor = row.editor
                expected += [editor.edit, editor.save_button, editor.cancel_button]
            else:
                expected += [row.rename_button, row.delete_button]
                if names is categories:
                    expected.insert(-2, row.steps_button)
            section = names is categories and row.section
            if section and section.isVisible():
                expected.append(section.own_switch.indicator)
                if section.own:
                    expected += [*in_rows(section.own), section.own.add_button]
        return expected

    def check():
        expected = []
        for names in lists(page):
            expected += [names.add_button, *in_rows(names)]
        expected[0].setFocus()
        order = []
        for _ in range(len(expected) + 5):
            widget = page.focusWidget()
            assert widget
            if page.widget().isAncestorOf(widget):
                order.append(widget)
            QTest.keyClick(widget, Qt.Key.Key_Tab)
        assert order[: len(expected)] == expected

    settings.options = Options(dict.fromkeys("ABC"), ["x"])
    categories, steps = lists(page)
    check()
    for names, row in ((categories, 1), (categories, None), (steps, None), (steps, 0)):
        open_editor(names, None if row is None else names.rows[row])
        check()
    categories.new_row.editor.edit.setText("D")
    save(categories.new_row.editor)
    check()
    QTest.keyClick(categories.rows[1].editor.edit, Qt.Key.Key_Escape)
    check()
    categories.rows[0].delete_button.click()
    check()
    settings.options = Options(dict.fromkeys("EDCB"), ["y", "x"])
    check()

    settings.options = Options({"A": ["z", "x"], "B": None, "C": []}, ["y"])
    check()
    first, second, third = (expand(row) for row in categories.rows)
    check()
    open_editor(first.own, first.own.rows[0])
    open_editor(first.own)
    check()
    second.own_switch.indicator.click()
    check()
    third.own_switch.indicator.click()
    answer_question(page, "common", "C", "common")
    check()
    open_editor(categories, categories.rows[0])
    check()
    collapse(categories.rows[0])
    check()


@pytest.fixture
def do(page):
    """Call a function. Until it ends, everything must be painted in its place."""
    content = page.widget()

    def places():
        return {
            widget: in_view(page, widget)
            for widget in content.findChildren(QWidget)
            if widget.isVisible()
        }

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint and (
                watched is page.viewport()
                or (isinstance(watched, QWidget) and page.isAncestorOf(watched))
            ):
                painted.append(places())
            return False

    def do(action, *arguments):
        QTest.qWait(20)
        painted.clear()
        result = action(*arguments)
        for _ in range(5):
            QApplication.processEvents()
        assert painted
        final = places()
        for number, earlier in enumerate(painted):
            assert earlier == final, (action, number, len(painted))
        return result

    painted = []
    event_filter = Filter()
    QApplication.instance().installEventFilter(event_filter)
    yield do
    QApplication.instance().removeEventFilter(event_filter)


@pytest.mark.parametrize(
    "options",
    [
        Options({}, []),
        Options({"A": None}, ["x", "y"]),
        Options(dict.fromkeys(MANY), list(MANY[:9])),
    ],
)
def test_editing_never_paints_anything_in_the_wrong_place(page, settings, do, options):
    settings.options = options
    for names in lists(page):
        scroll_bar = page.verticalScrollBar()
        QTest.qWait(20)
        scroll_bar.setValue(scroll_bar.maximum() - 100)
        editor = do(open_editor, names)
        for text in ("x" * 30, "new"):
            # An error appears, and disappears again.
            do(save, editor)
            do(editor.edit.setText, text)
        do(save, editor)
        do(open_editor, names)
        do(names.new_row.editor.cancel_button.click)
        for index in (-1, 0, 0):
            if not names.rows:
                continue
            row = names.rows[index]
            editor = do(open_editor, names, row)
            do(editor.edit.setText, "")
            do(save, editor)
            do(editor.edit.setText, "renamed")
            do(save, editor)
            editor = do(open_editor, names, row)
            do(editor.cancel_button.click)
            do(row.delete_button.click)
        # Fields stay open while the names around them change.
        do(open_editor, names)
        if names.rows:
            do(open_editor, names, names.rows[0])
            do(names.rows[-1].delete_button.click)


@pytest.mark.parametrize("inner", [False, True])
@pytest.mark.parametrize("width", [494, 1200])
def test_fields_fit_even_with_errors(page, settings, dark, width, inner):
    page.resize(width, 400)
    settings.options = Options(dict.fromkeys(WIDE, WIDE), [])
    names = page.categories
    margins = QMargins(16, 16, 16, 16)
    if inner:
        names = expand(names.rows[0]).own
        margins = QMargins(58, 8, 16, 8)
    for row in (None, names.rows[0]):
        for text in ("", "W" * 30, "a" + chr(1), WIDE[1]):
            editor = open_editor(names, row)
            editor.edit.setText(text)
            save(editor)
            assert editor.error.isVisible()
            for _ in range(3):
                QApplication.processEvents()
            card = row or names.new_row
            area = card.rect().marginsRemoved(margins)
            widgets = [editor.edit, editor.save_button, editor.cancel_button]
            places = [QRect(w.mapTo(card, QPoint()), w.size()) for w in widgets]
            for widget, rect, following in zip(widgets, places, [*places[1:], None]):
                assert area.contains(rect)
                assert widget.height() >= 32
                if following:
                    assert following.left() - rect.right() - 1 == 8
            for button in widgets[1:]:
                assert button.width() >= button.sizeHint().width()
            # All or most of a name of the longest length is still visible.
            assert editor.edit.width() >= (16 if inner else 20) * 14
            error = QRect(editor.error.mapTo(card, QPoint()), editor.error.size())
            assert area.contains(error)
            assert error.top() > places[0].bottom()
            text = editor.error.fontMetrics().size(0, editor.error.text())
            assert error.width() >= text.width()
            assert error.height() >= text.height()
            assert editor.error.font().pixelSize() == 12
            # SystemFillColorCritical of WinUI.
            assert editor.error.lightColor == QColor("#c42b1c")
            assert editor.error.darkColor == QColor("#ff99a4")
            editor.cancel_button.click()


def test_errors_are_readable(app, settings, dark):
    window = options_window(settings)
    window.open()
    editor = open_editor(window.options.steps)
    save(editor)
    for _ in range(3):
        QApplication.processEvents()
    area = QRect(editor.error.mapTo(window, QPoint()), editor.error.size())
    image = window.grab(area).toImage()
    behind = image.pixelColor(image.width() - 1, 0)
    best = max(
        contrast(image.pixelColor(x, y), behind)
        for x in range(min(image.width(), 80))
        for y in range(image.height())
    )
    assert best >= 4.5
    delete(window)


def test_fields_have_the_system_accent(page, settings, dark, set_accent):
    set_accent("#c04060")
    page.activateWindow()
    row = page.categories.rows[0]
    editor = open_editor(page.categories, row)
    for accent in ("#c04060", "#40a060"):
        set_accent(accent)
        assert editor.edit.hasFocus()
        image = editor.edit.grab().toImage()
        assert image.pixelColor(image.width() // 2, image.height() - 1).name() == accent
        # Behind the selected name, at least if it was opened after the change.
        editor.cancel_button.click()
        editor = open_editor(page.categories, row)
        image = editor.edit.grab().toImage()
        colors = {
            image.pixelColor(x, y).name()
            for x in range(8, 40)
            for y in range(8, image.height() - 8)
        }
        assert accent in colors
    editor.edit.clear()
    save(editor)
    image = editor.edit.grab().toImage()
    color = image.pixelColor(image.width() // 2, image.height() - 1)
    assert color == (editor.error.darkColor if dark else editor.error.lightColor)


def test_question_closes_if_the_app_exits(page, settings):
    settings.options = Options({"A": ["x"]}, [])
    page.categories.rows[0].delete_button.click()
    QApplication.processEvents()
    find_question(page)
    QApplication.closeAllWindows()
    assert not page.isVisible()
    assert list(settings.options.categories) == ["A"]


def expand(row):
    """Show which steps a category uses."""
    if not row.steps_button.isChecked():
        row.steps_button.click()
    QApplication.processEvents()
    return row.section


def collapse(row):
    if row.steps_button.isChecked():
        row.steps_button.click()
    QApplication.processEvents()


def own_steps(section):
    """Return the names that are shown, or None for the common steps."""
    QApplication.processEvents()
    own = section.own
    switch = section.own_switch
    assert switch.isChecked() == bool(own)
    assert switch.label.text() == STRINGS["settings.on" if own else "settings.off"]
    if not own:
        return None
    assert all(row.isVisible() for row in own.rows)
    rows = sorted(own.rows, key=lambda row: row.mapTo(section, QPoint()).y())
    return [row.label.text() for row in rows]


@pytest.mark.parametrize("own", [None, [], ["x", "y"]])
def test_steps_of_a_category_are_shown_below_it(page, settings, changes, own):
    settings.options = Options({"A": None, "B": own, "C": None}, ["z"])
    changes.clear()
    QApplication.processEvents()
    first, row, last = page.categories.rows
    assert row.steps_button.text() == STRINGS["options.category_steps"]
    for _ in range(2):
        section = expand(row)
        assert section.isVisible()
        name = STRINGS["options.own_steps"]
        labels = [w for w in section.findChildren(QLabel) if w.text() == name]
        assert len(labels) == 1 and labels[0].isVisible()
        # Also for screen readers, like the switches of the timing page.
        assert section.own_switch.indicator.accessibleName() == name
        assert own_steps(section) == own
        area = place(section, page)
        assert place(row.label, page).bottom() < area.top()
        assert area.bottom() < place(last, page).top()
        assert first.height() == last.height() == 68
        collapse(row)
        assert not section.isVisible()
        assert row.height() == 68
    assert changes == []


def test_switch_does_not_move_when_the_steps_are_shown(page, settings):
    settings.options = Options({"A": ["x"], "B": None}, ["y"])
    rows = page.categories.rows
    on, off = expand(rows[0]).own_switch, expand(rows[1]).own_switch
    # Where the knob is, on the right or on the left.
    assert (on.indicator.sliderX, off.indicator.sliderX) == (25, 5)
    # Also if they changed while they were hidden.
    collapse(rows[0])
    collapse(rows[1])
    settings.options = Options({"A": None, "B": ["y"]}, ["y"])
    on, off = expand(rows[1]).own_switch, expand(rows[0]).own_switch
    assert (on.indicator.sliderX, off.indicator.sliderX) == (25, 5)
    # When it is clicked, it moves like other switches.
    off.indicator.click()
    assert off.isChecked() and off.indicator.sliderX < 25
    QTest.qWait(300)
    assert off.indicator.sliderX == 25


def test_all_categories_can_be_expanded_at_once(page, settings):
    settings.options = Options({"A": None, "B": [], "C": ["x"]}, ["z"])
    sections = [expand(row) for row in page.categories.rows]
    for _ in range(2):
        assert all(section.isVisible() for section in sections)
        assert [own_steps(section) for section in sections] == [None, [], ["x"]]
        # They move together with their categories.
        settings.options = Options({"C": ["x"], "A": None, "B": []}, ["z"])
        rows = page.categories.rows
        assert [row.section for row in rows] == [sections[2], *sections[:2]]
        for row in rows:
            assert row.isAncestorOf(row.section)


def test_new_categories_can_have_own_steps(page, settings):
    settings.options = Options({}, ["x"])
    editor = open_editor(page.categories)
    row = page.categories.new_row
    assert not row.steps_button.isVisible()
    editor.edit.setText("A")
    save(editor)
    (row,) = page.categories.rows
    assert row.steps_button.isVisible()
    section = expand(row)
    assert own_steps(section) is None
    section.own_switch.indicator.click()
    assert settings.options == Options({"A": ["x"]}, ["x"])
    assert own_steps(section) == ["x"]


def test_own_steps_start_as_a_copy_of_the_common_steps(
    page, settings, changes, tmp_path
):
    settings.options = Options({"A": None, "B": None}, ["x", "y"])
    changes.clear()
    section, other = (expand(row) for row in page.categories.rows)
    section.own_switch.indicator.click()
    assert changes == [Options({"A": ["x", "y"], "B": None}, ["x", "y"])]
    assert own_steps(section) == ["x", "y"]
    assert own_steps(other) is None

    # From now on, they are independent.
    page.steps.rows[0].delete_button.click()
    editor = open_editor(page.steps)
    editor.edit.setText("z")
    save(editor)
    assert settings.options == Options({"A": ["x", "y"], "B": None}, ["y", "z"])
    section.own.rows[1].delete_button.click()
    assert settings.options == Options({"A": ["x"], "B": None}, ["y", "z"])
    assert own_steps(section) == ["x"] and shown(page)[1] == ["y", "z"]
    assert settings.options.steps_for("B") == ["y", "z"]
    # The other one starts with the current common steps.
    other.own_switch.indicator.click()
    assert own_steps(other) == settings.options.categories["B"] == ["y", "z"]

    command = [sys.executable, "-c", READ, tmp_path / "settings.ini"]
    output = subprocess.run(command, capture_output=True, check=True).stdout
    assert json.loads(output) == [[["A", ["x"]], ["B", ["y", "z"]]], ["y", "z"]]


def test_own_steps_can_be_changed(page, settings, changes):
    settings.options = Options({"A": ["x", "y"], "B": ["x"]}, ["x"])
    section, other = (expand(row) for row in page.categories.rows)
    names = section.own

    def check(*expected):
        assert settings.options == Options({"A": [*expected], "B": ["x"]}, ["x"])
        assert own_steps(section) == [*expected]
        assert own_steps(other) == shown(page)[1] == ["x"]

    editor = open_editor(names, names.rows[0])
    assert editor.edit.text() == "x"
    editor.edit.setText(" z  1 ")
    save(editor)
    check("z 1", "y")
    # Only names in the same list have to be different.
    for text, error in (("Y", "duplicate"), ("", "empty"), ("w" * 21, "long")):
        editor = open_editor(names)
        editor.edit.setText(text)
        save(editor)
        assert editor.error.text() == STRINGS[f"options.error.{error}"]
        check("z 1", "y")
    editor.edit.setText("x")
    save(editor)
    assert page.focusWidget() is names.add_button
    check("z 1", "y", "x")
    for remaining in (["z 1", "x"], ["z 1"], []):
        names.rows[min(1, len(names.rows) - 1)].delete_button.click()
        check(*remaining)
    # It still has its own steps, but none are left.
    empty = [w for w in names.findChildren(QLabel) if w.isVisible() and w.text()]
    assert [label.text() for label in empty] == [STRINGS["options.empty"]]
    editor = open_editor(names)
    editor.edit.setText("new")
    save(editor)
    check("new")
    assert not empty[0].isVisible()
    assert page.findChildren(QMessageBox) == []


def test_deleting_own_steps_moves_the_focus_to_the_next_one(page, settings):
    settings.options = Options({"A": ["x", "y"]}, [])
    names = expand(page.categories.rows[0]).own
    for remaining in (1, 0):
        names.rows[0].delete_button.setFocus()
        names.rows[0].delete_button.click()
        assert len(names.rows) == remaining
        following = names.rows[0].rename_button if remaining else names.add_button
        assert page.focusWidget() is following


# Even if there are none left.
@pytest.mark.parametrize("own", [["x"], []])
@pytest.mark.parametrize("answer", ["common", "cancel", "escape", "close"])
def test_using_the_common_steps_again_has_to_be_confirmed(
    page, settings, changes, own, answer
):
    name = "<b>&amp;"
    options = Options({"A": ["z"], name: own, "C": None}, ["y"])
    settings.options = options
    changes.clear()
    row = page.categories.rows[1]
    section, other = expand(row), expand(page.categories.rows[0])
    names = section.own
    section.own_switch.indicator.setFocus()
    section.own_switch.indicator.click()
    # Until then, nothing looks different.
    assert section.own is names and own_steps(section) == own
    assert changes == []
    answer_question(page, "common", name, answer)
    if answer == "common":
        assert changes == [Options({"A": ["z"], name: None, "C": None}, ["y"])]
        assert own_steps(section) is None
        assert not isValid(names)
        # Nothing of the old ones is left.
        section.own_switch.indicator.click()
        assert own_steps(section) == settings.options.categories[name] == ["y"]
    else:
        assert changes == [] and settings.options == options
        assert section.own is names and own_steps(section) == own
    assert page.categories.rows[1] is row and row.section is section
    assert own_steps(other) == ["z"]


def test_space_turns_own_steps_on_and_off(page, settings):
    page.activateWindow()
    settings.options = Options({"A": None}, ["x"])
    section = expand(page.categories.rows[0])
    switch = section.own_switch.indicator
    switch.setFocus()
    QTest.keyClick(switch, Qt.Key.Key_Space)
    assert settings.options.categories == {"A": ["x"]}
    assert own_steps(section) == ["x"]
    for answer, own in (("cancel", ["x"]), ("common", None)):
        # Offscreen, closing the question does not do this.
        page.activateWindow()
        QApplication.processEvents()
        assert page.isActiveWindow()
        switch.setFocus()
        QTest.keyClick(switch, Qt.Key.Key_Space)
        assert own_steps(section) == ["x"]
        answer_question(page, "common", "A", answer)
        assert own_steps(section) == settings.options.categories["A"] == own


def test_own_steps_can_be_turned_off_while_one_of_them_is_changed(page, settings):
    page.activateWindow()
    settings.options = Options({"A": ["x"]}, ["y"])
    section = expand(page.categories.rows[0])
    editor = open_editor(section.own, section.own.rows[0])
    assert page.focusWidget() is editor.edit
    click_at(page, center(page, section.own_switch.indicator))
    answer_question(page, "common", "A", "common")
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(editor)
    assert own_steps(section) is None
    focused = page.focusWidget()
    assert isValid(focused) and focused.isVisible()


def test_unsaved_own_steps_stay_until_they_are_deleted(app, settings):
    window = options_window(settings)
    window.open()
    settings.options = Options({"A": ["x"], "B": None, "C": ["z"]}, ["y"])
    page = window.options
    row = page.categories.rows[0]
    section = expand(row)
    editors = [open_editor(section.own, section.own.rows[0]), open_editor(section.own)]
    texts = ["  w", "x" * (MAX_LENGTH + 5)]
    for editor, text in zip(editors, texts):
        editor.edit.setText(text)
    # It stays there, even with an error.
    save(editors[1])

    def collapse_and_expand():
        collapse(row)
        assert not editors[0].isVisible()
        assert expand(row) is section

    def change_pages():
        window.pages.setCurrentWidget(window.floating)
        QApplication.processEvents()
        window.pages.setCurrentWidget(page)

    def close_and_open():
        assert window.close()
        QApplication.processEvents()
        window.open()

    def rename():
        editor = open_editor(page.categories, row)
        # They can even be changed at the same time.
        assert section.isVisible()
        editor.edit.setText("renamed")
        save(editor)

    def ask(action, question, name):
        action()
        answer_question(page, question, name, "cancel")

    for action in (
        collapse_and_expand,
        change_pages,
        close_and_open,
        rename,
        page.categories.rows[1].delete_button.click,
        page.steps.rows[0].delete_button.click,
        lambda: ask(section.own_switch.indicator.click, "common", "renamed"),
        lambda: ask(row.delete_button.click, "delete", "renamed"),
        section.own.add_button.click,
        lambda: save(open_editor(page.categories)),
        # As if something else had changed them.
        lambda: setattr(
            settings,
            "options",
            Options({"C": None, "renamed": ["v", "x"], "D": []}, ["w"]),
        ),
        collapse_and_expand,
    ):
        action()
        QApplication.processEvents()
        assert row.section is section
        for editor, text in zip(editors, texts):
            assert isValid(editor) and editor.isVisible()
            assert editor.edit.text() == text
    save(editors[0])
    assert settings.options.categories == {"C": None, "renamed": ["v", "w"], "D": []}
    assert editors[1].edit.text() == texts[1]

    # Once confirmed, nothing of it comes back.
    section.own_switch.indicator.click()
    answer_question(page, "common", "renamed", "common")
    assert not isValid(editors[1])
    section.own_switch.indicator.click()
    assert own_steps(section) == ["w"]
    assert section.own.new_row is None
    delete(window)


@pytest.mark.parametrize("own", [["x"], None])
def test_category_can_be_deleted_while_its_steps_are_shown(page, settings, own):
    settings.options = Options({"A": ["z"], "B": own, "C": None}, ["y"])
    rows = page.categories.rows
    others = [expand(rows[0]), expand(rows[2])]
    section = expand(rows[1])
    if own:
        open_editor(section.own, section.own.rows[0]).edit.setText("new")
        open_editor(section.own)
    rows[1].delete_button.setFocus()
    rows[1].delete_button.click()
    if own:
        answer_question(page, "delete", "B", "delete")
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(section)
    assert settings.options == Options({"A": ["z"], "C": None}, ["y"])
    assert shown(page) == [["A", "C"], ["y"]]
    assert page.focusWidget() is page.categories.rows[1].steps_button
    assert [own_steps(other) for other in others] == [["z"], None]
    # All of them still work.
    others[1].own_switch.indicator.click()
    others[0].own.rows[0].delete_button.click()
    assert settings.options == Options({"A": [], "C": ["y"]}, ["y"])


@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
def test_quick_clicks_only_expand_a_category_once(page, settings, send):
    settings.options = Options({"A": None, "B": ["x"]}, [])
    for row in page.categories.rows:
        position = center(page, row.steps_button)
        for _ in range(3):
            click_at(page, position, send)
            assert row.section.isVisible()
        wait_for_new_click()


@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
def test_quick_clicks_only_collapse_one_category(page, settings, send):
    settings.options = Options({**dict.fromkeys(MANY), "last": list("abcdefgh")}, [])
    QApplication.processEvents()
    *_, previous, row = page.categories.rows
    rest = page.widget().height() - place(row, page).top()
    expand(row)
    # When it collapses, the page becomes shorter and scrolls. Then, the button
    # of the previous category is in the same place.
    distance = place(row, page).top() - place(previous, page).top()
    y = page.viewport().height() - rest - distance
    page.verticalScrollBar().setValue(place(row, page).top() - y)
    position = center(page, row.steps_button)
    for _ in range(3):
        click_at(page, position, send)
        assert not row.section.isVisible()
        assert previous.section is None
    assert center(page, previous.steps_button) == position
    wait_for_new_click()
    click_at(page, position)
    assert previous.section.isVisible()


# Its text also changes it.
@pytest.mark.parametrize("part", ["indicator", "label"])
@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
def test_quick_clicks_on_the_switch_only_change_it_once(page, settings, send, part):
    settings.options = Options({"A": None, "B": None}, ["x", "y"])
    section = expand(page.categories.rows[0])
    position = center(page, getattr(section.own_switch, part))
    for _ in range(3):
        click_at(page, position, send)
        assert settings.options == Options({"A": ["x", "y"], "B": None}, ["x", "y"])
        assert own_steps(section) == ["x", "y"]
        assert page.findChildren(QMessageBox) == []


def test_quick_clicks_only_delete_one_of_the_own_steps(page, settings):
    settings.options = Options({"A": list("vwxyz")}, [])
    names = expand(page.categories.rows[0]).own
    position = center(page, names.rows[1].delete_button)
    for _ in range(3):
        click_at(page, position)
        assert settings.options.categories == {"A": list("vxyz")}
    wait_for_new_click()
    click_at(page, position)
    assert settings.options.categories == {"A": list("vyz")}
    # The same for adding and cancelling.
    editor = open_editor(names)
    wait_for_new_click()
    position = center(page, editor.cancel_button)
    for _ in range(3):
        click_at(page, position)
        assert names.new_row is None
        assert settings.options.categories == {"A": list("vyz")}


@pytest.mark.parametrize("many", [False, True])
def test_expanding_does_not_move_the_category(page, settings, many):
    names = MANY if many else ["A", "B", "C"]
    settings.options = Options(dict.fromkeys(names), list("xyz"))
    QApplication.processEvents()
    page.verticalScrollBar().setValue(1500 if many else 0)
    view = page.viewport().rect()
    row = next(
        r for r in page.categories.rows[1:] if view.contains(in_view(page, r))
    )
    top = in_view(page, row).top()
    section = expand(row)
    assert in_view(page, row).top() == top
    section.own_switch.indicator.click()
    QApplication.processEvents()
    assert in_view(page, row).top() == top
    collapse(row)
    assert in_view(page, row).top() == top
    expand(row)
    section.own_switch.indicator.click()
    answer_question(page, "common", row.name, "common")
    assert in_view(page, row).top() == top


def test_opened_fields_of_own_steps_can_be_seen(page, settings):
    settings.options = Options({"A": list(MANY), "B": None}, [])
    names = expand(page.categories.rows[0]).own
    view = page.viewport().rect()
    for row in (None, names.rows[0], names.rows[-1], names.rows[30]):
        page.verticalScrollBar().setValue(0)
        if row:
            page.ensureWidgetVisible(row.rename_button)
        editor = open_editor(names, row)
        card = row or names.new_row
        assert view.contains(in_view(page, card))
        editor.edit.setText("")
        save(editor)
        assert editor.error.isVisible()
        assert view.contains(in_view(page, card))
        editor.cancel_button.click()
        QApplication.processEvents()


@pytest.mark.parametrize("width", [494, 1200])
def test_section_looks_like_an_expander_of_windows(page, settings, dark, width):
    page.resize(width, 600)
    long = chr(0x6F2B) * MAX_LENGTH
    settings.options = Options({long: ["x", long], "B": []}, [])
    row, following = page.categories.rows
    section = expand(row)
    for _ in range(3):
        QApplication.processEvents()
    items = [card for card in section.findChildren(Card) if card.isVisible()]
    items.sort(key=lambda card: place(card, page).top())
    # The choice, both steps, and a place to add another one.
    assert len(items) == 4
    top = place(row, page).top() + 68
    for item in items:
        area = place(item, page)
        assert area == QRect(place(row, page).left(), top, row.width(), 52)
        top += 52
        # Only a line above it, with CardStrokeColorDefault of WinUI.
        image = QImage(item.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        flags = QWidget.RenderFlag(0)
        item.render(image, QPoint(), QRegion(), flags)
        line, below = (image.pixelColor(item.width() // 2, y) for y in (0, 1))
        assert line == QColor(0, 0, 0, 0x19 if dark else 0x0F)
        assert below.alpha() == 0
    assert place(row, page).bottom() + 1 == top
    assert place(following, page).top() == top + 4

    for widget in (items[0].label, section.own.rows[0].label):
        assert widget.mapTo(row, QPoint()).x() == 58
    # The buttons are below each other.
    for step in section.own.rows:
        for name in ("rename_button", "delete_button"):
            inner = place(getattr(step, name), page)
            outer = place(getattr(row, name), page)
            assert (inner.left(), inner.right()) == (outer.left(), outer.right())
    add, last = section.own.add_button, row.delete_button
    assert add.text() == STRINGS["options.add"]
    assert place(add, page).right() == place(last, page).right()
    assert place(add, page).top() > place(section.own.rows[-1], page).bottom()
    for label in (row.label, section.own.rows[1].label):
        shortened = label.text()
        assert (shortened != long) == (width == 494)
        assert label.fontMetrics().horizontalAdvance(shortened) <= label.width()

    # The switch is on the right, like the buttons, and in the middle.
    assert items[0].label.text() == STRINGS["options.own_steps"]
    switch = place(section.own_switch, page)
    assert switch.right() == place(row.delete_button, page).right()
    assert abs(switch.center().y() - place(items[0], page).center().y()) <= 1
    assert switch.left() > place(items[0].label, page).left()

    # If there are no names, that is also one of the items.
    section = expand(following)
    for _ in range(3):
        QApplication.processEvents()
    items = [card for card in section.findChildren(Card) if card.isVisible()]
    assert [card.height() for card in items] == [52] * 3
    # With the text of the switch, which draws it itself.
    texts_shown = section.findChildren(QLabel) + section.findChildren(SwitchText)
    labels = [w for w in texts_shown if w.isVisible() and w.text()]
    # The name of the switch, its state, and that there are no names.
    texts = [STRINGS[key] for key in ("options.own_steps", "settings.on", "options.empty")]
    assert sorted(w.text() for w in labels) == sorted(texts)
    (label,) = [w for w in labels if w.text() == STRINGS["options.empty"]]
    assert label.mapTo(following, QPoint()).x() == 58


def test_arrow_shows_if_the_steps_are_shown(page, settings, dark):
    button = page.categories.rows[0].steps_button
    spaces = []
    for _ in range(2):
        QApplication.processEvents()
        image = QImage(button.size(), QImage.Format.Format_RGB32)
        image.fill(BACKGROUND[dark])
        flags = QWidget.RenderFlag.DrawChildren
        button.render(image, QPoint(), QRegion(), flags)
        behind = image.pixelColor(button.width() - 28, button.height() // 2)
        # The arrow has a size of 12, and is 12 from the edge.
        lines = {}
        for x in range(button.width() - 26, button.width() - 10):
            for y in range(6, button.height() - 6):
                # Without the weak pixels at its edges.
                if contrast(image.pixelColor(x, y), behind) > 3:
                    lines.setdefault(y, []).append(x)
        assert 4 <= len(lines) <= 8
        columns = [x for line in lines.values() for x in line]
        assert button.width() - 24 <= min(columns) <= max(columns) < button.width() - 12
        assert abs((min(lines) + max(lines)) / 2 - button.height() / 2) <= 1.5
        # How far both sides are from each other.
        widths = [max(lines[y]) - min(lines[y]) for y in sorted(lines)]
        spaces.append(widths[0] - widths[-1])
        button.click()
    # First down, then up.
    assert spaces[0] >= 4 and spaces[1] <= -4
    text = button.fontMetrics().horizontalAdvance(button.text())
    assert button.width() >= 12 + text + 31


def test_switches_of_own_steps_have_the_system_accent(app, settings, set_accent):
    settings.options = Options(dict.fromkeys("AB"), ["x"])
    set_accent("#c04060")
    window = options_window(settings)
    first, second = window.options.categories.rows
    sections = [expand(first)]
    for name in ("#c04060", "#40a060"):
        set_accent(name)
        if name == "#40a060":
            # Also one that is shown after it changed.
            sections.append(expand(second))
        for section in sections:
            indicator = section.own_switch.indicator
            assert indicator.lightCheckedColor.name() == name
            assert indicator.darkCheckedColor.name() == name
    delete(window)


@pytest.mark.parametrize("many", [False, True])
def test_changing_own_steps_never_paints_anything_in_the_wrong_place(
    page, settings, do, many
):
    categories = MANY[:20] if many else ["A"]
    settings.options = Options(dict.fromkeys(categories), list("xyz"))
    for index in (-1, 0) if many else (0,):
        row = page.categories.rows[index]
        scroll_bar = page.verticalScrollBar()
        QTest.qWait(20)
        page.ensureWidgetVisible(row)
        section = do(expand, row)
        do(section.own_switch.indicator.click)
        do(collapse, row)
        do(expand, row)
        names = section.own
        editor = do(open_editor, names)
        do(save, editor)
        do(editor.edit.setText, "new")
        do(save, editor)
        do(open_editor, names)
        editor = do(open_editor, names, names.rows[0])
        do(editor.edit.setText, "")
        do(save, editor)
        # Also while the category is renamed.
        editor = do(open_editor, page.categories, row)
        do(save, editor)
        do(scroll_bar.setValue, scroll_bar.maximum())
        do(collapse, row)
        do(expand, row)
        do(names.new_row.editor.cancel_button.click)
        for _ in range(4):
            do(names.rows[-1].delete_button.click)
        section.own_switch.indicator.click()
        box = find_question(page)
        QTest.qWait(20)
        do(next(b for b in box.buttons() if b is not box.defaultButton()).click)
        assert own_steps(section) is None
        do(collapse, row)
        do(expand, row)
        if many:
            do(row.delete_button.click)
