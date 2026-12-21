from datetime import date, datetime, time

import pytest
from PySide6.QtCore import QDate, QEvent, QPoint, QRect, QSize, Qt, QTime
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDateTimeEdit,
    QPushButton,
    QStyleFactory,
    QWidget,
)
from shiboken6 import isValid

from godraw import record_editor
from godraw.clicks import ClickFilter
from godraw.days import use_day_start
from godraw.labels import CaptionLabel, StrongBodyLabel
from godraw.options import Options
from godraw.record_editor import BACKGROUND, BORDER, PADDING, WIDTH, RecordEditor
from godraw.records import Record, Source, local_ms
from godraw.strings import STRINGS
from godraw.theme import ERROR_TEXT, HINT_TEXT, is_dark
from godraw.views import MAX_OPTION_WIDTH, OptionButton
from helpers import contrast, send_mouse

LEFT = Qt.MouseButton.LeftButton
ACCENT = QColor("#c04060")
# B has its own steps, and D has none at all.
OPTIONS = Options(
    {"A": None, "B": ["x", "own"], "C": None, "D": []}, ["x", "y", "z"]
)
MINUTE = 60_000
HOUR = 60 * MINUTE
# What is saved when the times of the record stay as they are.
KEPT = None, None
DAY = "2026年12月3日"


def at(clock, day="2026-12-03"):
    return round(datetime.fromisoformat(f"{day} {clock}").timestamp() * 1000)


def record(category="", step="", source=Source.AUTO):
    start, end = at("09:02"), at("09:31")
    return Record(7, "session", source, category, step, "2026-12-03", start, end, 1745000)


def several(*labels):
    """Return records with these categories and steps, for a batch editor."""
    return [
        record(*label)._replace(id=number, session_id=f"s{number}")
        for number, label in enumerate(labels, 1)
    ]


# Records whose categories have the common steps.
TWO = several(("A", "x"), ("", "y"))


@pytest.fixture
def window(app):
    """A window for the editors, so that they are shown like in a page."""
    window = QWidget()
    window.resize(600, 700)
    window.show()
    yield window
    window.close()


@pytest.fixture
def create(window):
    """Make an editor, with the lists of what it saved, how often it closed,
    and how often it asked for deleting."""

    def create(record, options=OPTIONS, deletable=False, now=None, selected=None):
        clicks = ClickFilter(window)
        editor = RecordEditor(
            record, options, ACCENT, clicks, window, deletable, now, selected
        )
        editor.saves, editor.closes, editor.deletes = [], [], []
        editor.saved.connect(lambda *choice: editor.saves.append(choice))
        editor.closed.connect(lambda: editor.closes.append(len(editor.saves)))
        editor.delete_requested.connect(lambda: editor.deletes.append(len(editor.saves)))
        editor.move(20, 20)
        editor.show()
        QApplication.processEvents()
        return editor

    return create


def place(widget, editor):
    """Return where the widget is in the editor."""
    return QRect(widget.mapTo(editor, QPoint()), widget.size())


def inside(editor):
    """Return the part of the editor within its padding."""
    return editor.rect().adjusted(PADDING[0], PADDING[1], -PADDING[2], -PADDING[3])


def names(buttons):
    return [button.text() for button in buttons]


def selected(editor):
    """Return the names of the selected buttons of each row."""
    return tuple(
        [button.text() for button in buttons if button.isChecked()]
        for buttons in (editor.category_buttons, editor.step_buttons)
    )


def click(editor, name, row=0):
    buttons = (editor.category_buttons, editor.step_buttons)[row]
    (button,) = [button for button in buttons if button.text() == name]
    QTest.mouseClick(button, LEFT)
    # Later clicks are not quick ones after this.
    QTest.qWait(QApplication.doubleClickInterval() + 50)


def double_click(widget):
    position = widget.mapToGlobal(widget.rect().center())
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
        send_mouse(widget, kind, position)
        send_mouse(widget, QEvent.Type.MouseButtonRelease, position)


def texts(editor, kind):
    return [label.text() for label in editor.findChildren(kind) if label.isVisible()]


# The titles of the fields for the time, and when the record ends.
TIMES = ["日期", "开始", "时长", "结束 09:31"]


def test_options_are_offered_with_those_of_the_record_selected(create):
    editor = create(record("A", "y"))
    assert names(editor.category_buttons) == ["A", "B", "C", "D"]
    assert names(editor.step_buttons) == ["x", "y", "z"]
    assert selected(editor) == (["A"], ["y"])
    assert texts(editor, StrongBodyLabel) == [STRINGS["records.edit"]]
    assert STRINGS["records.edit"] == "修改记录"
    assert texts(editor, CaptionLabel) == [
        "09:02 – 09:31 · 自动 · 0:29:05",
        *TIMES,
        STRINGS["picker.category"],
        STRINGS["picker.step"],
    ]
    assert editor.save_button.text() == STRINGS["options.save"]
    assert editor.cancel_button.text() == STRINGS["options.cancel"]
    assert editor.saves == editor.closes == []


def test_details_are_those_of_the_record(create):
    editor = create(record(source=Source.MANUAL)._replace(duration_ms=3_723_000))
    assert texts(editor, CaptionLabel)[0] == "09:02 – 09:31 · 手动 · 1:02:03"


def test_nothing_is_selected_for_a_record_without_category_and_step(create):
    editor = create(record())
    assert names(editor.category_buttons) == ["A", "B", "C", "D"]
    assert names(editor.step_buttons) == ["x", "y", "z"]
    assert selected(editor) == ([], [])


def test_category_with_its_own_steps_offers_only_those(create):
    editor = create(record("B", "own"))
    assert names(editor.step_buttons) == ["x", "own"]
    assert selected(editor) == (["B"], ["own"])


@pytest.mark.parametrize(
    ("category", "step", "categories", "steps"),
    [
        # Options that were renamed or removed since.
        ("old", "y", ["A", "B", "C", "D", "old"], ["x", "y", "z"]),
        ("A", "gone", ["A", "B", "C", "D"], ["x", "y", "z", "gone"]),
        ("old", "gone", ["A", "B", "C", "D", "old"], ["x", "y", "z", "gone"]),
        # A step of the common ones, for a category with its own.
        ("B", "z", ["A", "B", "C", "D"], ["x", "own", "z"]),
        ("D", "y", ["A", "B", "C", "D"], ["y"]),
        ("", "own", ["A", "B", "C", "D"], ["x", "y", "z", "own"]),
    ],
)
def test_category_and_step_of_the_record_are_always_offered(
    create, category, step, categories, steps
):
    editor = create(record(category, step))
    assert names(editor.category_buttons) == categories
    assert names(editor.step_buttons) == steps
    assert selected(editor) == ([category] if category else [], [step])
    # Saving at once keeps them.
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [(category, step, *KEPT)]


def test_another_category_shows_its_steps_and_keeps_the_step_if_it_has_it(create):
    editor = create(record("A", "x"))
    click(editor, "B")
    assert names(editor.step_buttons) == ["x", "own"]
    assert selected(editor) == (["B"], ["x"])
    click(editor, "own", row=1)
    assert selected(editor) == (["B"], ["own"])
    # The common steps do not have it.
    click(editor, "C")
    assert names(editor.step_buttons) == ["x", "y", "z"]
    assert selected(editor) == (["C"], [])
    assert editor.choice == ["C", ""]
    click(editor, "y", row=1)
    # This category has no steps.
    click(editor, "D")
    assert editor.step_buttons == []
    assert selected(editor) == (["D"], [])
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [("D", "", *KEPT)]


def test_category_of_the_record_stays_offered_whatever_is_selected(create):
    editor = create(record("old", "y"))
    everything = ["A", "B", "C", "D", "old"]
    for category in ("A", "B", "old", "old"):
        click(editor, category)
        assert names(editor.category_buttons) == everything
    # Nothing is selected now: B does not have the step. Both can be
    # selected again.
    assert selected(editor) == ([], [])
    click(editor, "old")
    click(editor, "y", row=1)
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [("old", "y", *KEPT)]


def test_step_of_the_record_is_only_offered_for_its_category(create):
    editor = create(record("A", "gone"))
    assert names(editor.step_buttons) == ["x", "y", "z", "gone"]
    # No other category ever had it, so it could not be selected for them
    # in the floating window either.
    for category, steps in (("B", ["x", "own"]), ("C", ["x", "y", "z"]), ("D", [])):
        click(editor, category)
        assert names(editor.step_buttons) == steps
        assert selected(editor) == ([category], [])
        assert editor.choice == [category, ""]
    # Nor without a category, which has the common steps.
    click(editor, "D")
    assert names(editor.step_buttons) == ["x", "y", "z"]
    assert selected(editor) == ([], [])
    # It is back with its category, to be selected again.
    click(editor, "A")
    assert names(editor.step_buttons) == ["x", "y", "z", "gone"]
    assert selected(editor) == (["A"], [])
    click(editor, "gone", row=1)
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [("A", "gone", *KEPT)]


@pytest.mark.parametrize(
    ("category", "step", "other", "steps"),
    [
        # A step of its own, which the common ones do not have.
        ("B", "own", "A", ["x", "y", "z"]),
        # A common step, which a category with its own steps does not have.
        ("A", "y", "B", ["x", "own"]),
        ("", "y", "B", ["x", "own"]),
        ("", "own", "A", ["x", "y", "z"]),
    ],
)
def test_step_that_another_category_does_not_have_cannot_be_saved_with_it(
    create, category, step, other, steps
):
    editor = create(record(category, step))
    click(editor, other)
    assert names(editor.step_buttons) == steps
    assert selected(editor) == ([other], [])
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [(other, "", *KEPT)]


def test_only_one_of_each_row_is_selected_and_another_click_deselects_it(create):
    editor = create(record("A", "x"))
    click(editor, "C")
    click(editor, "z", row=1)
    assert selected(editor) == (["C"], ["z"])
    click(editor, "z", row=1)
    assert selected(editor) == (["C"], [])
    click(editor, "C")
    assert selected(editor) == ([], [])
    assert editor.choice == ["", ""]
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [("", "", *KEPT)]
    assert editor.closes == [1]


def test_saving_tells_what_is_selected_and_then_that_it_closed(create):
    editor = create(record("A", "x"))
    click(editor, "B")
    click(editor, "own", row=1)
    assert editor.saves == editor.closes == []
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [("B", "own", *KEPT)]
    # Closed after it was saved.
    assert editor.closes == [1]


def test_cancelling_only_tells_that_it_closed(create):
    editor = create(record("A", "x"))
    click(editor, "B")
    QTest.mouseClick(editor.cancel_button, LEFT)
    assert editor.saves == []
    assert editor.closes == [0]


@pytest.mark.parametrize("focus", ["category", "save", "editor"])
def test_escape_key_cancels(window, create, focus):
    editor = create(record("A", "x"))
    window.activateWindow()
    widget = {
        "category": editor.category_buttons[1],
        "save": editor.save_button,
        "editor": editor,
    }[focus]
    widget.setFocus()
    QTest.keyClick(widget, Qt.Key.Key_Escape)
    assert editor.saves == []
    assert editor.closes == [0]
    # Other keys do not.
    QTest.keyClick(widget, Qt.Key.Key_A)
    assert editor.closes == [0]


def test_quick_clicks_on_a_button_count_once(create):
    editor = create(record("A", "x"))
    button = editor.category_buttons[1]
    double_click(button)
    assert selected(editor) == (["B"], ["x"])
    double_click(button)
    assert selected(editor) == (["B"], ["x"])
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    # Not twice, which would save and close it twice.
    double_click(editor.save_button)
    assert editor.saves == [("B", "x", *KEPT)]
    assert editor.closes == [1]
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    double_click(editor.cancel_button)
    assert editor.closes == [1, 1]


def test_buttons_stay_if_the_names_of_their_row_do_not_change(window, create):
    editor = create(record("A", "x"))
    categories = list(editor.category_buttons)
    steps = list(editor.step_buttons)
    window.activateWindow()
    steps[1].setFocus()
    # Both have the common steps.
    click(editor, "C")
    click(editor, "y", row=1)
    assert editor.category_buttons == categories
    assert editor.step_buttons == steps
    assert QApplication.focusWidget() is steps[1]
    # Other steps are other buttons, but the categories stay.
    click(editor, "B")
    assert editor.category_buttons == categories
    assert not set(editor.step_buttons) & set(steps)
    # The old ones are not shown any more, if they still exist.
    assert not any(isValid(button) and button.isVisible() for button in steps)


def test_row_without_names_has_no_title(create):
    none = Options({}, [])
    editor = create(record(), none)
    assert texts(editor, CaptionLabel) == ["09:02 – 09:31 · 自动 · 0:29:05", *TIMES]
    assert editor.category_buttons == editor.step_buttons == []
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [("", "", *KEPT)]

    only_steps = create(record("", "y"), Options({}, ["x", "y"]))
    assert texts(only_steps, CaptionLabel)[5:] == [STRINGS["picker.step"]]
    only_categories = create(record("A", ""), Options({"A": []}, []))
    assert texts(only_categories, CaptionLabel)[5:] == [STRINGS["picker.category"]]
    # The step of the record is offered even then.
    kept = create(record("A", "gone"), Options({"A": []}, []))
    assert texts(kept, CaptionLabel)[5:] == [
        STRINGS["picker.category"],
        STRINGS["picker.step"],
    ]
    assert names(kept.step_buttons) == ["gone"]


def test_names_are_plain_text_and_long_ones_are_shortened(create):
    long = "<b>long</b> &amp; " + "W" * 80
    editor = create(record(long, "a&b"))
    button = editor.category_buttons[-1]
    assert button.isChecked()
    assert button.text().startswith("<b>long</b> &&amp; ")
    assert button.text().endswith("…")
    assert button.width() <= MAX_OPTION_WIDTH + 30
    # The whole name, without anything being interpreted.
    assert "&lt;b&gt;long&lt;/b&gt; &amp;amp; WWW" in button.toolTip()
    step = editor.step_buttons[-1]
    assert step.text() == "a&&b"
    assert step.toolTip() == ""
    # They are saved as they are.
    QTest.mouseClick(editor.save_button, LEFT)
    assert editor.saves == [(long, "a&b", *KEPT)]
    # Nothing is wider than the editor.
    assert editor.width() == WIDTH
    for child in editor.findChildren(QWidget):
        if child.isVisible():
            assert place(child, editor).right() < WIDTH - PADDING[2], child


def scrolls(editor):
    """Return whether the editor has to scroll to show all of it."""
    return editor.scroll.verticalScrollBar().maximum() > 0


def test_editor_is_as_wide_as_always_and_as_high_as_its_rows_need(create):
    few = create(record("A", "x"))
    many_names = [f"category {number}" for number in range(12)]
    many = create(record("A", "x"), Options(dict.fromkeys(["A", *many_names]), ["x"]))
    assert few.width() == many.width() == WIDTH
    assert many.height() > few.height() + 28
    for editor in (few, many):
        assert not scrolls(editor)
        for widget in (
            editor.date_field,
            editor.start_field,
            editor.duration_field,
            editor.end,
            *editor.category_buttons,
            *editor.step_buttons,
            editor.save_button,
            editor.cancel_button,
        ):
            assert inside(editor).contains(place(widget, editor)), widget
        # Not more than it needs below them.
        last = place(editor.cancel_button, editor)
        assert last.bottom() == editor.height() - PADDING[3] - 1
        rows = place(editor.step_buttons[-1], editor)
        assert last.top() - rows.bottom() - 1 == 16
    # The buttons below the rows end at the right, and are not stretched.
    assert few.cancel_button.geometry().right() == WIDTH - PADDING[2] - 1
    assert few.save_button.geometry().right() < few.cancel_button.geometry().left()
    for button in (few.save_button, few.cancel_button):
        assert button.width() == button.sizeHint().width()


def test_editor_gets_higher_at_once_if_another_category_has_more_steps(create):
    steps = [f"step {number}" for number in range(12)]
    editor = create(record("A", "x"), Options({"A": None, "B": steps}, ["x"]))
    before = editor.height()
    where = place(editor.cancel_button, editor)
    # Before anything else can happen, like painting.
    editor.category_buttons[1].click()
    assert editor.height() > before + 28
    assert not scrolls(editor)
    assert place(editor.cancel_button, editor).top() > where.top() + 28
    for button in (*editor.step_buttons, editor.save_button, editor.cancel_button):
        assert button.isVisible()
        assert inside(editor).contains(place(button, editor)), button.text()
    places = {button.geometry().topLeft() for button in editor.step_buttons}
    assert len(places) == len(editor.step_buttons) == 12
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    click(editor, "A")
    assert editor.height() == before


def test_editor_has_its_own_background_and_border(window, create, dark):
    editor = create(record("A", "x"))
    image = window.grab().toImage()
    around = image.pixelColor(5, 5)
    left, top = editor.x(), editor.y()
    middle = image.pixelColor(left + WIDTH // 2, top + 4)
    assert middle.name() == BACKGROUND[dark].name()
    assert middle != around
    # The line at the edge is only a little different.
    edge = image.pixelColor(left + WIDTH // 2, top)
    assert edge not in (middle, around)
    assert abs(edge.lightness() - middle.lightness()) < 80
    assert BORDER[dark].alpha() > 0
    # The corners are round: nothing is painted at their ends.
    bottom, right = top + editor.height() - 1, left + WIDTH - 1
    for corner in ((left, top), (right, top), (left, bottom), (right, bottom)):
        assert image.pixelColor(*corner) == around
    assert image.pixelColor(left + 20, top) == edge


def test_save_and_selected_buttons_use_the_accent(create):
    editor = create(record("A", "x"))
    for button in (editor.save_button, editor.category_buttons[0], editor.step_buttons[0]):
        image = button.grab().toImage()
        assert image.pixelColor(6, image.height() // 2).name() == ACCENT.name()
    # Not the others.
    for button in (editor.cancel_button, editor.category_buttons[1]):
        image = button.grab().toImage()
        assert image.pixelColor(6, image.height() // 2).name() != ACCENT.name()
    # Also buttons that are made later.
    click(editor, "B")
    image = editor.step_buttons[0].grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == ACCENT.name()


def fields(editor):
    return [editor.date_field, editor.start_field, editor.duration_field]


def test_tab_key_goes_through_the_rows_and_then_to_the_buttons(window, create):
    # Something else in the window, so that the order has a start and an end.
    before = QPushButton("before", window)
    before.show()
    editor = create(record("A", "x"))
    click(editor, "B")
    window.activateWindow()
    order = [
        *fields(editor),
        *editor.category_buttons,
        *editor.step_buttons,
        editor.save_button,
        editor.cancel_button,
    ]
    order[0].setFocus()
    # Around: the keyboard does not leave the editor.
    for expected in (*order[1:], *order):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is expected, expected.text()


def test_clicks_beside_the_buttons_change_nothing(create):
    editor = create(record("A", "x"))
    QTest.mouseClick(editor, LEFT, pos=QPoint(WIDTH // 2, 8))
    QTest.mouseClick(editor, LEFT, pos=QPoint(4, editor.height() - 4))
    assert selected(editor) == (["A"], ["x"])
    assert editor.saves == editor.closes == []


def test_buttons_of_names_belong_to_what_they_are_made_for(window):
    # Without it, Qt could show one as a window for a moment.
    button = OptionButton("A", ACCENT, window)
    assert button.parentWidget() is window
    assert not button.isWindow()
    assert button not in QApplication.topLevelWidgets()


def test_new_buttons_are_in_their_places_at_once_even_if_the_height_stays(create):
    options = Options({"A": ["a1", "a2"], "B": ["b1", "b2"]}, [])
    editor = create(record("A", "a1"), options)
    height = editor.height()
    # Before anything else can happen, like painting.
    editor.category_buttons[1].click()
    assert names(editor.step_buttons) == ["b1", "b2"]
    assert editor.height() == height
    for button in editor.step_buttons:
        assert button.isVisible()
        assert inside(editor).contains(place(button, editor)), button.text()
    places = [button.geometry().left() for button in editor.step_buttons]
    assert places == sorted(set(places))
    assert len({button.geometry().top() for button in editor.step_buttons}) == 1


def strength(label):
    """Return the highest contrast of the text of a label with the editor."""
    editor = label.window().findChild(RecordEditor)
    image = editor.grab(place(label, editor)).toImage()
    background = BACKGROUND[is_dark()]
    assert image.pixelColor(0, 0) == background
    return max(
        contrast(image.pixelColor(x, y), background)
        for x in range(image.width())
        for y in range(image.height())
    )


def test_small_texts_can_be_read_but_are_weaker_than_the_title(create, dark):
    editor = create(record("A", "x"))
    (title,) = editor.findChildren(StrongBodyLabel)
    # Not why it was not saved, which is hidden, and no hint.
    small = [x for x in editor.findChildren(CaptionLabel) if x is not editor.problem]
    assert [label.text() for label in small] == texts(editor, CaptionLabel)
    assert len(small) == 7
    strongest = strength(title)
    # The color of hints, over the background.
    hint, background = HINT_TEXT[dark], BACKGROUND[dark]
    share = hint.alphaF()
    mixed = QColor.fromRgbF(
        *(
            share * text + (1 - share) * back
            for text, back in zip(hint.getRgbF()[:3], background.getRgbF()[:3])
        )
    )
    limit = contrast(mixed, background)
    assert 4.5 < limit < strongest - 1
    for label in small:
        assert (label.lightColor, label.darkColor) == HINT_TEXT
        # Not more than that, and thin lines are a little fainter, most of
        # all in a short word like the title of the day or of the categories.
        floor = {TIMES[0]: 4.4, STRINGS["picker.category"]: 4.0}.get(label.text(), 4.5)
        assert floor <= strength(label) <= limit + 0.1, label.text()
    # Why it was not saved can be read too, in its own color.
    editor.show_problem(STRINGS["records.not_saved"], STRINGS["records.not_saved_hint"])
    assert strength(editor.problem) >= 4.5


def test_shift_and_tab_go_back_and_around(window, create):
    before = QPushButton("before", window)
    before.show()
    editor = create(record("A", "x"))
    window.activateWindow()
    order = [
        *fields(editor),
        *editor.category_buttons,
        *editor.step_buttons,
        editor.save_button,
        editor.cancel_button,
    ]
    order[0].setFocus()
    for expected in (*reversed(order), *reversed(order)):
        focused = QApplication.focusWidget()
        QTest.keyClick(focused, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.focusWidget() is expected, expected.text()
    # From outside, the keys go into it at its start or end.
    before.setFocus()
    editor.focusNextPrevChild(True)
    assert QApplication.focusWidget() is order[0]
    before.setFocus()
    editor.focusNextPrevChild(False)
    assert QApplication.focusWidget() is order[-1]


# Deleting the record.


def test_editor_offers_no_deleting_unless_it_is_told_to(create):
    editor = create(record("A", "x"))
    assert editor.delete_button is None
    texts = [button.text() for button in editor.findChildren(QPushButton)]
    assert STRINGS["options.delete"] not in texts


def test_button_for_deleting_is_at_the_start_of_the_line_of_buttons(create):
    plain = create(record("A", "x"))
    editor = create(record("A", "x"), deletable=True)
    button = editor.delete_button
    assert button.text() == STRINGS["options.delete"] == "删除"
    assert button.isVisible()
    # On the line of the others, which stay where they were, and further
    # away from them than they are from each other.
    assert editor.height() == plain.height()
    save, cancel = editor.save_button.geometry(), editor.cancel_button.geometry()
    assert save == plain.save_button.geometry()
    assert cancel == plain.cancel_button.geometry()
    place = button.geometry()
    assert place.left() == PADDING[0]
    assert place.center().y() == save.center().y()
    assert save.left() - place.right() > cancel.left() - save.right()
    assert button.width() == button.sizeHint().width()
    assert inside(editor).contains(place)
    # Not with the accent, like cancelling.
    image = button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() != ACCENT.name()


def test_deleting_only_asks_and_leaves_the_editor_as_it_is(create):
    editor = create(record("A", "x"), deletable=True)
    click(editor, "B")
    QTest.mouseClick(editor.delete_button, LEFT)
    assert editor.deletes == [0]
    assert editor.saves == editor.closes == []
    assert selected(editor) == (["B"], ["x"])
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    # Quick clicks ask once.
    double_click(editor.delete_button)
    assert editor.deletes == [0, 0]
    assert editor.saves == editor.closes == []


def test_tab_key_reaches_the_button_for_deleting_in_the_order_of_the_line(
    window, create
):
    before = QPushButton("before", window)
    before.show()
    editor = create(record("A", "x"), deletable=True)
    # Also after the steps were made again.
    click(editor, "B")
    window.activateWindow()
    order = [
        *fields(editor),
        *editor.category_buttons,
        *editor.step_buttons,
        editor.delete_button,
        editor.save_button,
        editor.cancel_button,
    ]
    order[0].setFocus()
    for expected in (*order[1:], *order):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is expected, expected.text()
    # From the last one back, and around.
    for expected in (*reversed(order[:-1]), *reversed(order)):
        focused = QApplication.focusWidget()
        QTest.keyClick(focused, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.focusWidget() is expected, expected.text()
    # The Escape key still cancels there, without asking for deleting.
    editor.delete_button.setFocus()
    QTest.keyClick(editor.delete_button, Qt.Key.Key_Escape)
    assert editor.closes == [0]
    assert editor.deletes == []


# The day, start and duration (F16).


def shown(editor):
    """Return what the fields for the time show."""
    return tuple(field.text() for field in fields(editor))


def end(editor):
    """Return the text below the fields, and whether it says what is wrong."""
    label = editor.end
    colors = label.lightColor, label.darkColor
    assert colors in (HINT_TEXT, ERROR_TEXT)
    return label.text(), colors == ERROR_TEXT


def save(editor):
    QTest.mouseClick(editor.save_button, LEFT)
    # The next click is not a quick one after this, also if the button was
    # disabled.
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    return editor.saves


def test_fields_show_the_day_start_and_duration_of_the_record(create):
    editor = create(record("A", "x"))
    assert shown(editor) == (DAY, "09:02", "0:29")
    assert end(editor) == ("结束 09:31", False)
    titles = [STRINGS[f"records.{name}"] for name in ("date", "start", "duration")]
    assert titles == TIMES[:3]
    assert [field.accessibleName() for field in fields(editor)] == titles
    assert STRINGS["records.end"] == "结束 {time}"
    # Seconds are not shown, but they are kept while the field stays.
    seconds = record()._replace(started_at=at("09:02:59"), duration_ms=HOUR + 59_999)
    editor = create(seconds)
    assert shown(editor) == (DAY, "09:02", "1:00")
    assert save(editor) == [("", "", *KEPT)]


def test_fields_are_below_the_details_one_by_one_and_two_on_a_line(create):
    editor = create(record("A", "x"))
    date, start, duration = (place(field, editor) for field in fields(editor))
    details = place(editor.findChildren(CaptionLabel)[0], editor)
    category = place(editor.category_buttons[0], editor)
    assert details.bottom() < date.top()
    # The day uses the whole width, the start and the duration half of it.
    assert (date.left(), date.right()) == (PADDING[0], WIDTH - PADDING[2] - 1)
    assert start.left() == date.left() and duration.right() == date.right()
    assert start.top() == duration.top() > date.bottom()
    assert start.width() == duration.width()
    assert duration.left() - start.right() - 1 == 8
    assert place(editor.end, editor).top() > start.bottom()
    assert place(editor.end, editor).bottom() < category.top()
    # Each with its title above it.
    for field, title in zip(fields(editor), TIMES[:3]):
        (label,) = [x for x in editor.findChildren(CaptionLabel) if x.text() == title]
        assert place(label, editor).left() == place(field, editor).left()
        assert place(field, editor).top() - place(label, editor).bottom() - 1 <= 6
    # All of the text can be seen.
    for field in fields(editor):
        text = field.lineEdit()
        assert text.width() >= text.fontMetrics().horizontalAdvance(text.text())


def test_category_and_step_alone_keep_the_times_of_the_record(create):
    editor = create(record("A", "x"))
    click(editor, "B")
    assert save(editor) == [("B", "x", *KEPT)]


def test_other_start_is_saved_with_the_day_and_time_of_the_fields(create):
    editor = create(record("A", "x"))
    editor.start_field.setTime(QTime(10, 30))
    assert end(editor) == ("结束 10:59", False)
    assert save(editor) == [("A", "x", at("10:30"), None)]
    assert at("10:30") == local_ms(date(2026, 12, 3), time(10, 30))


def test_other_day_moves_the_start_there(create):
    editor = create(record("A", "x")._replace(started_at=at("09:02:30")))
    editor.date_field.setDate(QDate(2026, 11, 30))
    assert shown(editor) == ("2026年11月30日", "09:02", "0:29")
    assert end(editor) == ("结束 09:31", False)
    assert save(editor) == [("A", "x", at("09:02", "2026-11-30"), None)]


def test_other_duration_is_saved_in_milliseconds(create):
    editor = create(record("A", "x"))
    editor.duration_field.setTime(QTime(1, 15))
    assert end(editor) == ("结束 10:17", False)
    assert save(editor) == [("A", "x", None, 75 * MINUTE)]


def test_times_that_were_changed_back_are_kept(create):
    editor = create(record("A", "x"))
    for field, other, first in (
        (editor.start_field, QTime(10, 30), QTime(9, 2)),
        (editor.duration_field, QTime(2, 0), QTime(0, 29)),
    ):
        field.setTime(other)
        field.setTime(first)
    editor.date_field.setDate(QDate(2026, 12, 4))
    editor.date_field.setDate(QDate(2026, 12, 3))
    assert end(editor) == ("结束 09:31", False)
    assert save(editor) == [("A", "x", *KEPT)]


def test_end_of_a_record_with_pauses_is_its_own_until_a_time_changes(create):
    # Less than an hour of drawing in more than that.
    paused = record()._replace(ended_at=at("10:40"))
    editor = create(paused)
    assert end(editor) == ("结束 10:40", False)
    editor.duration_field.setTime(QTime(0, 30))
    assert end(editor) == ("结束 09:32", False)
    editor.duration_field.setTime(QTime(0, 29))
    assert end(editor) == ("结束 10:40", False)
    editor.start_field.setTime(QTime(9, 0))
    assert end(editor) == ("结束 09:29", False)


def test_typing_a_time_shows_the_end_at_once(window, create):
    editor = create(record("A", "x"))
    window.activateWindow()
    editor.start_field.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClicks(editor.start_field, "1045")
    assert shown(editor)[1] == "10:45"
    assert end(editor) == ("结束 11:14", False)
    editor.duration_field.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClicks(editor.duration_field, "2")
    assert end(editor) == ("结束 13:14", False)
    assert save(editor) == [("A", "x", at("10:45"), 2 * HOUR + 29 * MINUTE)]


def test_time_that_ends_after_midnight_is_said_to_become_two_records(create):
    editor = create(record("A", "x"))
    editor.start_field.setTime(QTime(23, 50))
    assert editor.save_button.isEnabled()
    assert end(editor) == ("结束 次日 00:19，将拆成两条记录", False)
    assert STRINGS["records.end_next_day"] == "结束 次日 {time}，将拆成两条记录"
    # The longest that the fields can show.
    editor.start_field.setTime(QTime(23, 59))
    editor.duration_field.setTime(QTime(23, 59))
    assert end(editor) == ("结束 次日 23:58，将拆成两条记录", False)
    # Up to midnight is the end of the day.
    editor.start_field.setTime(QTime(23, 50))
    editor.duration_field.setTime(QTime(0, 10))
    assert editor.save_button.isEnabled()
    assert end(editor) == ("结束 24:00", False)
    editor.duration_field.setTime(QTime(0, 11))
    assert end(editor) == ("结束 次日 00:01，将拆成两条记录", False)
    assert save(editor) == [("A", "x", at("23:50"), 11 * MINUTE)]
    assert editor.closes == [1]


@pytest.mark.parametrize(
    ("start", "duration", "text"),
    [
        # Split where the day begins, on the date that it began.
        ((3, 30), (1, 0), "结束 04:30，将拆成两条记录"),
        ((3, 0), (21, 0), "结束 24:00，将拆成两条记录"),
        # On the next date, but one day.
        ((23, 30), (1, 0), "结束 次日 00:30"),
        # Both.
        ((23, 30), (5, 0), "结束 次日 04:30，将拆成两条记录"),
        ((5, 0), (1, 0), "结束 06:00"),
        ((5, 0), (19, 0), "结束 24:00"),
    ],
)
def test_end_says_both_the_next_date_and_whether_it_is_split(
    create, start, duration, text
):
    use_day_start(4)
    editor = create(record("A", "x"))
    editor.start_field.setTime(QTime(*start))
    editor.duration_field.setTime(QTime(*duration))
    assert end(editor) == (text, False)
    assert editor.save_button.isEnabled()


def test_record_whose_time_is_kept_says_that_it_ends_on_the_next_date(create):
    use_day_start(4)
    start, end_at = at("23:30", "2026-12-02"), at("00:30", "2026-12-03")
    late = Record(7, "session", Source.AUTO, "A", "x", "2026-12-02", start, end_at, HOUR)
    editor = create(late)
    assert end(editor) == ("结束 次日 00:30", False)
    editor.duration_field.setTime(QTime(1, 1))
    assert end(editor) == ("结束 次日 00:31", False)


def test_record_that_ends_at_midnight_ends_at_24_whether_its_time_is_kept(create):
    start, end_at = at("23:00", "2026-12-02"), at("00:00", "2026-12-03")
    editor = create(
        Record(7, "session", Source.AUTO, "A", "x", "2026-12-02", start, end_at, HOUR)
    )
    assert end(editor) == ("结束 24:00", False)
    editor.duration_field.setTime(QTime(0, 59))
    assert end(editor) == ("结束 23:59", False)
    editor.duration_field.setTime(QTime(1, 0))
    assert end(editor) == ("结束 24:00", False)


def test_texts_of_the_end_with_another_hour_for_the_day():
    assert STRINGS["records.end_split"] == "结束 {time}，将拆成两条记录"
    assert STRINGS["records.end_next_date"] == "结束 次日 {time}"


def test_time_without_a_duration_cannot_be_saved(create):
    editor = create(record("A", "x"))
    editor.duration_field.setTime(QTime(0, 0))
    assert not editor.save_button.isEnabled()
    assert end(editor) == (STRINGS["records.end_zero"], True)
    assert STRINGS["records.end_zero"] == "时长不能为 0"
    assert save(editor) == []
    editor.duration_field.setTime(QTime(0, 1))
    assert end(editor) == ("结束 09:03", False)
    assert save(editor) == [("A", "x", None, MINUTE)]


def test_time_that_ends_after_the_last_one_cannot_be_saved(create, monkeypatch):
    # West of UTC, the last day of the field ends after the last time that
    # can be saved.
    def refuse(start, duration):
        raise ValueError("The time is not valid.")

    editor = create(record("A", "x"))
    monkeypatch.setattr(record_editor, "days_of_time", refuse)
    editor.start_field.setTime(QTime(23, 50))
    assert not editor.save_button.isEnabled()
    assert end(editor) == (STRINGS["records.end_invalid"], True)
    assert save(editor) == []
    assert editor.closes == []


def test_time_that_the_day_does_not_have_cannot_be_saved(create, monkeypatch):
    editor = create(record("A", "x"))

    def skipped(day, at):
        # Like a time that daylight saving skips.
        raise ValueError("The day does not have this time.")

    monkeypatch.setattr(record_editor, "local_ms", skipped)
    editor.start_field.setTime(QTime(2, 30))
    assert not editor.save_button.isEnabled()
    assert end(editor) == (STRINGS["records.end_invalid"], True)
    assert STRINGS["records.end_invalid"] == "时间无效"
    assert save(editor) == []
    # With the time of the record, it is not needed.
    editor.start_field.setTime(QTime(9, 2))
    assert save(editor) == [("A", "x", *KEPT)]


def test_time_is_checked_again_when_it_is_saved(create, monkeypatch):
    editor = create(record("A", "x"))
    editor.start_field.setTime(QTime(10, 0))
    assert editor.save_button.isEnabled()

    def skipped(day, at):
        raise ValueError("The day does not have this time.")

    # Like another time zone, since the fields changed.
    monkeypatch.setattr(record_editor, "local_ms", skipped)
    editor.save_button.click()
    assert editor.saves == editor.closes == []
    assert not editor.save_button.isEnabled()
    assert end(editor) == (STRINGS["records.end_invalid"], True)


def test_record_shorter_than_a_minute_keeps_its_duration(create):
    short = record()._replace(duration_ms=30_000, ended_at=at("09:02:30"))
    editor = create(short)
    assert shown(editor)[2] == "0:00"
    assert end(editor) == ("结束 09:02", False)
    editor.start_field.setTime(QTime(9, 10))
    assert editor.save_button.isEnabled()
    assert end(editor) == ("结束 09:10", False)
    assert save(editor) == [("", "", at("09:10"), None)]


def test_longest_duration_is_shown_for_longer_records_and_they_keep_theirs(create):
    long = record()._replace(started_at=at("00:00"), duration_ms=24 * HOUR)
    editor = create(long)
    assert shown(editor) == (DAY, "00:00", "23:59")
    assert save(editor) == [("", "", *KEPT)]


@pytest.mark.parametrize(
    ("start", "duration", "problem"),
    [
        # Records of a damaged file.
        (-HOUR, 30 * MINUTE, "invalid"),
        (at("09:02"), -MINUTE, "zero"),
    ],
)
def test_damaged_times_of_a_record_cannot_be_saved_once_changed(
    create, start, duration, problem
):
    editor = create(record()._replace(started_at=start, duration_ms=duration))
    assert editor.save_button.isEnabled()
    assert save(editor) == [("", "", *KEPT)]
    field = editor.start_field if duration < 0 else editor.duration_field
    field.setTime(field.time().addSecs(60))
    assert not editor.save_button.isEnabled()
    assert end(editor) == (STRINGS[f"records.end_{problem}"], True)


def test_days_are_limited_to_those_that_can_be_saved(create):
    editor = create(record("A", "x"))
    field = editor.date_field
    assert (field.minimumDate(), field.maximumDate()) == (
        QDate(1970, 1, 2),
        QDate(2999, 12, 30),
    )
    field.setDate(QDate(2999, 12, 30))
    editor.start_field.setTime(QTime(23, 0))
    editor.duration_field.setTime(QTime(1, 0))
    assert save(editor) == [("A", "x", at("23:00", "2999-12-30"), HOUR)]


def test_fields_use_the_accent_color(create, set_accent):
    set_accent("#0063b1")
    editor = create(record("A", "x"))
    for field in fields(editor):
        assert field.focusedBorderColor() == QColor("#0063b1")
        # Like in Windows, only the field gets the keyboard.
        assert field.upButton.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert field.downButton.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_tab_key_goes_to_the_next_field_and_not_to_the_minutes(window, create):
    editor = create(record("A", "x"))
    window.activateWindow()
    editor.date_field.setFocus(Qt.FocusReason.TabFocusReason)
    for expected in (editor.start_field, editor.duration_field):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is expected
    QTest.keyClick(editor.duration_field, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is editor.start_field


def test_tab_key_skips_saving_while_it_cannot_be_done(window, create):
    editor = create(record("A", "x"))
    window.activateWindow()
    editor.duration_field.setTime(QTime(0, 0))
    editor.step_buttons[-1].setFocus()
    QTest.keyClick(editor.step_buttons[-1], Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is editor.cancel_button
    QTest.keyClick(editor.cancel_button, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is editor.step_buttons[-1]


def test_escape_key_in_a_field_cancels(window, create):
    editor = create(record("A", "x"))
    window.activateWindow()
    editor.start_field.setFocus()
    editor.start_field.setTime(QTime(10, 0))
    QTest.keyClick(editor.start_field, Qt.Key.Key_Escape)
    assert editor.saves == []
    assert editor.closes == [0]


# A new record.

# 15:47:25 on the day of the records.
NOW = at("15:47:25")


def test_new_record_has_its_own_title_and_nothing_selected(create):
    editor = create(None, deletable=True, now=NOW)
    assert editor.record is None
    assert texts(editor, StrongBodyLabel) == [STRINGS["records.new_title"]]
    assert STRINGS["records.new_title"] == "新建记录"
    assert texts(editor, CaptionLabel) == [
        STRINGS["records.new_details"],
        *TIMES[:3],
        "结束 15:47",
        STRINGS["picker.category"],
        STRINGS["picker.step"],
    ]
    assert STRINGS["records.new_details"] == "算作手动计时"
    assert names(editor.category_buttons) == ["A", "B", "C", "D"]
    assert names(editor.step_buttons) == ["x", "y", "z"]
    assert selected(editor) == ([], [])
    # There is nothing to delete yet.
    assert editor.delete_button is None
    assert STRINGS["options.delete"] not in names(editor.findChildren(QPushButton))


@pytest.mark.parametrize(
    ("now", "start", "duration"),
    [
        # The hour until now, in whole minutes.
        ("15:47:25", "14:47", "1:00"),
        ("23:59:59", "22:59", "1:00"),
        ("01:00:00", "00:00", "1:00"),
        # Not before the day began.
        ("00:30:10", "00:00", "0:30"),
        ("00:00:05", "00:00", "1:00"),
    ],
)
def test_new_record_is_the_hour_until_now_on_this_day(create, now, start, duration):
    editor = create(None, now=at(now))
    assert shown(editor) == (DAY, start, duration)
    assert editor.save_button.isEnabled()


@pytest.mark.parametrize(
    ("now", "day", "start", "duration"),
    [
        ("04:30:10", DAY, "04:00", "0:30"),
        ("04:00:05", DAY, "04:00", "1:00"),
        ("05:00:00", DAY, "04:00", "1:00"),
        # Still the day before, as the fields show it: across midnight.
        ("02:00:00", DAY, "01:00", "1:00"),
        ("00:30:00", "2026年12月2日", "23:30", "1:00"),
    ],
)
def test_new_record_begins_no_earlier_than_the_hour_the_day_began(
    create, now, day, start, duration
):
    use_day_start(4)
    editor = create(None, now=at(now))
    assert shown(editor) == (day, start, duration)


def test_new_record_is_saved_with_all_of_its_times(create):
    editor = create(None, now=NOW)
    assert save(editor) == [("", "", at("14:47"), HOUR)]
    assert editor.closes == [1]
    editor = create(None, now=NOW)
    click(editor, "B")
    click(editor, "own", row=1)
    editor.date_field.setDate(QDate(2026, 12, 1))
    editor.duration_field.setTime(QTime(0, 45))
    assert end(editor) == ("结束 15:32", False)
    assert save(editor) == [("B", "own", at("14:47", "2026-12-01"), 45 * MINUTE)]


def test_new_record_can_end_after_midnight(create):
    editor = create(None, now=NOW)
    editor.start_field.setTime(QTime(23, 30))
    assert editor.save_button.isEnabled()
    assert end(editor) == ("结束 次日 00:30，将拆成两条记录", False)
    assert save(editor) == [("", "", at("23:30"), HOUR)]


def test_new_record_starts_now_without_being_told_when(create):
    before = QDate.currentDate()
    editor = create(None)
    assert editor.date_field.date() in (before, QDate.currentDate())
    assert editor.save_button.isEnabled()


# Less room than it needs.


def visible(widget, editor):
    """Return whether all of the widget can be seen in the editor."""
    area = editor.scroll.viewport()
    seen = QRect(area.mapTo(editor, QPoint()), area.size())
    if not editor.scroll.isAncestorOf(widget):
        seen = editor.rect()
    return seen.contains(place(widget, editor))


def test_editor_scrolls_if_it_may_not_be_as_high_as_it_needs(window, create):
    editor = create(record("A", "x"), deletable=True)
    natural = editor.height()
    editor.limit_height(natural + 50)
    assert editor.height() == natural
    assert not scrolls(editor)
    editor.limit_height(260)
    assert editor.height() == 260
    assert scrolls(editor)
    # The buttons at the bottom can always be seen, and the fields at first.
    for widget in (editor.delete_button, editor.save_button, editor.cancel_button):
        assert visible(widget, editor)
    assert place(editor.cancel_button, editor).bottom() == 260 - PADDING[3] - 1
    for widget in fields(editor):
        assert visible(widget, editor)
    assert not visible(editor.step_buttons[-1], editor)
    # The keyboard scrolls to what it goes to.
    window.activateWindow()
    editor.duration_field.setFocus()
    for _ in range(len(editor.category_buttons) + len(editor.step_buttons)):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert visible(QApplication.focusWidget(), editor)
    assert QApplication.focusWidget() is editor.step_buttons[-1]
    # Back at the start, it is at the top again.
    for _ in range(4):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is editor.date_field
    assert visible(editor.date_field, editor)
    # Other steps do not change its height.
    click(editor, "B")
    assert editor.height() == 260
    editor.limit_height(10_000)
    assert editor.height() == natural
    assert not scrolls(editor)


@pytest.mark.parametrize("limit", [None, 200])
def test_fields_fit_in_the_width_of_the_editor(create, limit):
    for editor in (create(record("A", "x"), deletable=True), create(None, now=NOW)):
        for field in fields(editor):
            # The style of Qt on Windows 11, whose fields want to be wider
            # than with the style of the tests. Each field owns its own. For
            # the app, it can crash.
            field.setStyle(QStyleFactory.create("windows11"))
        if limit:
            editor.limit_height(limit)
            assert scrolls(editor)
        # The longest texts that they can show.
        editor.date_field.setDate(QDate(2999, 12, 30))
        editor.start_field.setTime(QTime(23, 58))
        editor.duration_field.setTime(QTime(23, 58))
        QApplication.processEvents()
        area = editor.scroll.viewport()
        content = editor.scroll.widget()
        assert content.minimumSizeHint().width() <= area.width() == content.width()
        for field in fields(editor):
            left = field.mapTo(area, QPoint()).x()
            assert 0 <= left and left + field.width() <= area.width()
            line = field.lineEdit()
            assert line.width() >= line.fontMetrics().horizontalAdvance(field.text()) + 4
        start, duration = editor.start_field, editor.duration_field
        assert start.width() == duration.width()
        assert editor.date_field.width() == area.width()


def test_editor_starts_where_the_keyboard_is_and_shows_it(window, create):
    editor = create(record("", "z"), deletable=True)
    editor.limit_height(200)
    window.activateWindow()
    editor.focus_start()
    assert QApplication.focusWidget() is editor.step_buttons[2]
    assert visible(editor.step_buttons[2], editor)
    new = create(None, now=NOW)
    new.limit_height(200)
    new.focus_start()
    assert QApplication.focusWidget() is new.date_field
    assert visible(new.date_field, new)


def test_keyboard_on_the_buttons_at_the_bottom_does_not_scroll(window, create):
    """They are not in what scrolls."""
    editor = create(record("A", "x"), deletable=True)
    editor.limit_height(200)
    bar = editor.scroll.verticalScrollBar()
    assert bar.maximum() > 60
    bar.setValue(31)
    window.activateWindow()
    buttons = [editor.delete_button, editor.save_button, editor.cancel_button]
    buttons[0].setFocus()
    for button in buttons[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is button
        assert bar.value() == 31
    for button in reversed(buttons[:-1]):
        focused = QApplication.focusWidget()
        QTest.keyClick(focused, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.focusWidget() is button
        assert bar.value() == 31


def test_keyboard_going_back_up_also_shows_the_title_of_a_field(window, create):
    editor = create(record("A", "x"))
    editor.limit_height(200)
    bar = editor.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    window.activateWindow()
    first = editor.category_buttons[0]
    first.setFocus()
    (title,) = [
        label
        for label in editor.findChildren(CaptionLabel)
        if label.text() == STRINGS["records.duration"]
    ]
    assert not visible(title, editor)
    QTest.keyClick(first, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is editor.duration_field
    assert visible(editor.duration_field, editor)
    assert visible(title, editor)


@pytest.mark.parametrize(
    ("edge", "hidden"), [("top", 1), ("top", 5), ("top", 10), ("bottom", 1), ("bottom", 5)]
)
def test_keyboard_shows_all_of_a_field_whose_text_could_be_seen(
    window, create, edge, hidden
):
    """Qt only scrolls to where the text of a field is, unless that is at its
    left edge."""
    editor = create(record("A", "x"))
    editor.limit_height(200)
    window.activateWindow()
    editor.start_field.setFocus()
    field = editor.duration_field
    top = field.mapTo(editor.scroll.widget(), QPoint()).y()
    seen = editor.scroll.viewport().height()
    # This edge cannot be seen, but its text can.
    if edge == "top":
        editor.scroll.verticalScrollBar().setValue(top + hidden)
    else:
        editor.scroll.verticalScrollBar().setValue(top + field.height() - hidden - seen)
    assert not visible(field, editor)
    QTest.keyClick(editor.start_field, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is field
    assert visible(field, editor)


# Several records at once (F17).

CLEARED = "保存后全部记为练习"


def clear(editor):
    QTest.mouseClick(editor.clear_button, LEFT)
    # Later clicks are not quick ones after this.
    QTest.qWait(QApplication.doubleClickInterval() + 50)


def test_batch_editor_has_only_categories_and_steps(create):
    three = several(("A", "x"), ("", ""), ("C", "z"))
    editor = create(None, deletable=True, selected=three)
    assert editor.record is None
    assert editor.count == 3
    assert texts(editor, StrongBodyLabel) == ["修改 3 条记录"]
    assert STRINGS["records.change_all_title"] == "修改 {count} 条记录"
    # Nothing explains it below the title.
    assert texts(editor, CaptionLabel) == [
        STRINGS["picker.category"],
        STRINGS["picker.step"],
    ]
    # Each record keeps its own times, so there are no fields for them and
    # no end below them.
    assert editor.findChildren(QDateTimeEdit) == []
    assert editor.date_field is editor.start_field is editor.duration_field is None
    assert editor.end is None
    # Nor anything to delete, but a button for clearing.
    assert editor.delete_button is None
    assert STRINGS["options.delete"] not in names(editor.findChildren(QPushButton))
    assert editor.clear_button.text() == STRINGS["records.clear"] == "清空"
    # Only the options, without anything selected, so nothing would change.
    assert names(editor.category_buttons) == ["A", "B", "C", "D"]
    assert names(editor.step_buttons) == ["x", "y", "z"]
    assert selected(editor) == ([], [])
    assert editor.choice == [None, None]
    assert not editor.save_button.isEnabled()
    assert editor.saves == editor.closes == []


def test_batch_editor_saves_without_times(create):
    editor = create(None, selected=TWO)
    click(editor, "B")
    assert names(editor.step_buttons) == ["x", "own"]
    click(editor, "own", row=1)
    assert save(editor) == [("B", "own", None, None)]
    assert editor.closes == [1]
    # Like for one record, another category deselects a step that it does
    # not have. Then the records keep their own steps.
    editor = create(None, selected=TWO)
    click(editor, "B")
    click(editor, "own", row=1)
    click(editor, "C")
    assert selected(editor) == (["C"], [])
    assert save(editor) == [("C", None, None, None)]
    # Cancelling saves nothing.
    editor = create(None, selected=TWO)
    click(editor, "A")
    QTest.mouseClick(editor.cancel_button, LEFT)
    assert editor.saves == []
    assert editor.closes == [0]


def test_batch_editor_can_only_be_saved_while_a_row_changes_something(create):
    editor = create(None, selected=TWO)
    assert not editor.save_button.isEnabled()
    assert save(editor) == []
    assert editor.closes == []
    for name, row in (("A", 0), ("x", 1)):
        click(editor, name, row)
        assert editor.save_button.isEnabled()
        # Another click deselects it, and then the row changes nothing.
        click(editor, name, row)
        assert selected(editor) == ([], [])
        assert editor.choice == [None, None]
        assert not editor.save_button.isEnabled()
        assert save(editor) == []
    assert editor.closes == []


def test_row_that_was_not_clicked_keeps_what_each_record_has(create):
    # Only a step.
    editor = create(None, selected=TWO)
    click(editor, "y", row=1)
    assert editor.choice == [None, "y"]
    assert save(editor) == [(None, "y", None, None)]
    # Only a category.
    editor = create(None, selected=TWO)
    click(editor, "C")
    assert editor.choice == ["C", None]
    assert save(editor) == [("C", None, None, None)]
    # A step stays selected while categories that have it are clicked, also
    # when the category is deselected again.
    editor = create(None, selected=TWO)
    click(editor, "x", row=1)
    click(editor, "B")
    assert selected(editor) == (["B"], ["x"])
    click(editor, "B")
    assert selected(editor) == ([], ["x"])
    assert editor.choice == [None, "x"]
    assert save(editor) == [(None, "x", None, None)]


def test_clearing_makes_all_records_slack_off(create):
    editor = create(None, selected=TWO)
    natural = editor.height()
    click(editor, "B")
    click(editor, "own", row=1)
    clear(editor)
    assert selected(editor) == ([], [])
    assert editor.choice == ["", ""]
    assert editor.save_button.isEnabled()
    # The common steps, like for records without a category.
    assert names(editor.step_buttons) == ["x", "y", "z"]
    # A text below the rows says what saving does then.
    assert STRINGS["records.change_all_cleared"] == CLEARED
    assert texts(editor, CaptionLabel) == [
        STRINGS["picker.category"],
        STRINGS["picker.step"],
        CLEARED,
    ]
    (hint,) = [
        label for label in editor.findChildren(CaptionLabel) if label.text() == CLEARED
    ]
    assert (hint.lightColor, hint.darkColor) == HINT_TEXT
    assert place(hint, editor).top() > place(editor.step_buttons[-1], editor).bottom()
    assert place(hint, editor).bottom() < place(editor.save_button, editor).top()
    assert inside(editor).contains(place(hint, editor))
    # The editor got higher for it at once.
    assert editor.height() > natural
    assert not scrolls(editor)
    assert save(editor) == [("", "", None, None)]
    assert editor.closes == [1]


def test_after_clearing_a_click_sets_only_its_row(create):
    editor = create(None, selected=TWO)
    natural = editor.height()
    clear(editor)
    click(editor, "y", row=1)
    # The other row looks like one that was not clicked, so it changes
    # nothing either.
    assert editor.choice == [None, "y"]
    assert selected(editor) == ([], ["y"])
    # Then they do not all become 练习, and the text is gone again.
    assert CLEARED not in texts(editor, CaptionLabel)
    assert editor.height() == natural
    assert save(editor) == [(None, "y", None, None)]
    # Another click on it changes nothing at all, like at first.
    editor = create(None, selected=TWO)
    clear(editor)
    click(editor, "y", row=1)
    click(editor, "y", row=1)
    assert editor.choice == [None, None]
    assert selected(editor) == ([], [])
    assert not editor.save_button.isEnabled()
    assert CLEARED not in texts(editor, CaptionLabel)
    # Also after a category.
    editor = create(None, selected=TWO)
    clear(editor)
    click(editor, "B")
    assert editor.choice == ["B", None]
    assert names(editor.step_buttons) == ["x", "own"]
    assert selected(editor) == (["B"], [])
    assert save(editor) == [("B", None, None, None)]


def test_cleared_rows_offer_the_steps_that_a_click_can_then_choose(create):
    # "B" only has x of the common steps.
    editor = create(None, selected=several(("B", "own"), ("", "")))
    clear(editor)
    # A click on a step sets the category back to the own ones of each.
    assert names(editor.step_buttons) == ["x"]
    click(editor, "x", row=1)
    assert editor.choice == [None, "x"]
    assert names(editor.step_buttons) == ["x"]
    assert selected(editor) == ([], ["x"])
    assert save(editor) == [(None, "x", None, None)]


@pytest.mark.parametrize(
    ("labels", "steps"),
    [
        # One category, with its own steps.
        ([("B", "x"), ("B", "own")], ["x", "own"]),
        # The others have the common steps, and B only has one of them.
        ([("A", "y"), ("B", "own")], ["x"]),
        ([("B", "own"), ("", "")], ["x"]),
        # Without a category, or with one that is no option any more.
        ([("", "y"), ("A", "x"), ("gone", "q")], ["x", "y", "z"]),
        # D has no steps at all.
        ([("B", "x"), ("D", "")], []),
    ],
)
def test_step_row_offers_the_steps_that_all_categories_of_the_records_have(
    create, labels, steps
):
    editor = create(None, selected=several(*labels))
    assert names(editor.step_buttons) == steps
    # Without any, the row has no title, like for one record.
    assert (STRINGS["picker.step"] in texts(editor, CaptionLabel)) == bool(steps)
    # A category offers its own steps, and the records keep their own
    # categories again once it is deselected.
    click(editor, "B")
    assert names(editor.step_buttons) == ["x", "own"]
    assert STRINGS["picker.step"] in texts(editor, CaptionLabel)
    click(editor, "B")
    assert names(editor.step_buttons) == steps


def test_steps_that_all_categories_have_are_in_the_order_of_the_first(create):
    options = Options({"P": ["b", "a", "c"], "Q": ["c", "a", "d", "b"]}, ["z"])
    editor = create(None, options, selected=several(("P", ""), ("Q", "")))
    assert names(editor.step_buttons) == ["b", "a", "c"]
    editor = create(None, options, selected=several(("Q", ""), ("P", "b")))
    assert names(editor.step_buttons) == ["c", "a", "b"]


def test_button_for_clearing_is_at_the_start_of_the_line_of_buttons(create):
    editor = create(None, selected=TWO)
    button = editor.clear_button
    assert button.isVisible()
    save, cancel = editor.save_button.geometry(), editor.cancel_button.geometry()
    where = button.geometry()
    assert where.left() == PADDING[0]
    assert where.center().y() == save.center().y()
    assert save.left() - where.right() > cancel.left() - save.right()
    assert button.width() == button.sizeHint().width()
    assert inside(editor).contains(where)
    # Not with the accent, like cancelling.
    image = button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() != ACCENT.name()
    # Only for several records, also if the editor could delete.
    for other in (
        create(record("A", "x"), deletable=True),
        create(None, deletable=True),
    ):
        assert other.clear_button is None
        assert STRINGS["records.clear"] not in names(other.findChildren(QPushButton))


def test_tab_key_goes_through_the_buttons_of_the_batch_editor(window, create):
    before = QPushButton("before", window)
    before.show()
    editor = create(None, selected=TWO)
    window.activateWindow()
    # The keyboard starts at the first category.
    editor.focus_start()
    assert QApplication.focusWidget() is editor.category_buttons[0]
    # Saving is skipped while it cannot be done.
    order = [
        *editor.category_buttons,
        *editor.step_buttons,
        editor.clear_button,
        editor.cancel_button,
    ]
    for expected in (*order[1:], order[0]):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is expected, expected.text()
    # Also after the steps were made again.
    click(editor, "B")
    order = [
        *editor.category_buttons,
        *editor.step_buttons,
        editor.clear_button,
        editor.save_button,
        editor.cancel_button,
    ]
    order[0].setFocus()
    for expected in (*order[1:], *order):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is expected, expected.text()
    for expected in (*reversed(order[:-1]), *reversed(order)):
        focused = QApplication.focusWidget()
        QTest.keyClick(focused, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.focusWidget() is expected, expected.text()
    # The space key clears, like a click.
    editor.clear_button.setFocus()
    QTest.keyClick(editor.clear_button, Qt.Key.Key_Space)
    assert editor.choice == ["", ""]
    assert QApplication.focusWidget() is editor.clear_button
    # The Escape key cancels, also there.
    QTest.keyClick(editor.clear_button, Qt.Key.Key_Escape)
    assert editor.saves == []
    assert editor.closes == [0]
    # Without any options, it starts at clearing, which is all it can do.
    empty = create(None, Options({}, []), selected=TWO)
    window.activateWindow()
    empty.focus_start()
    assert QApplication.focusWidget() is empty.clear_button
    assert texts(empty, CaptionLabel) == []


def test_batch_editor_is_as_high_as_its_rows_need_or_scrolls(window, create):
    many = Options(dict.fromkeys(f"category {n}" for n in range(12)), ["x", "y"])
    editor = create(None, many, selected=TWO)
    natural = editor.height()
    assert editor.width() == WIDTH
    assert not scrolls(editor)
    # Less high than for one record, which also has the times.
    assert natural < create(record(), many).height() - 80
    rows = place(editor.step_buttons[-1], editor)
    last = place(editor.cancel_button, editor)
    assert last.top() - rows.bottom() - 1 == 16
    assert last.bottom() == natural - PADDING[3] - 1
    for widget in (*editor.category_buttons, *editor.step_buttons):
        assert inside(editor).contains(place(widget, editor)), widget.text()
    # With less room, what does not fit scrolls, and the keyboard goes there.
    editor.limit_height(150)
    assert editor.height() == 150
    assert scrolls(editor)
    for button in (editor.clear_button, editor.save_button, editor.cancel_button):
        assert visible(button, editor)
    window.activateWindow()
    editor.focus_start()
    assert visible(editor.category_buttons[0], editor)
    buttons = editor.category_buttons + editor.step_buttons
    for _ in buttons[1:]:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        assert visible(QApplication.focusWidget(), editor)
    assert QApplication.focusWidget() is buttons[-1]
    editor.limit_height(10_000)
    assert editor.height() == natural
    assert not scrolls(editor)


def test_editor_fits_a_text_that_it_got_while_it_was_hidden(create, monkeypatch):
    """Like at 150% scale, where a caption with a text is a pixel higher than
    an empty one. The editor gives the end its text after Qt looked at it
    while it was empty, before the editor is shown."""

    class Caption(CaptionLabel):
        def sizeHint(self):
            hint = super().sizeHint()
            return hint + QSize(0, 1) if self.text() else hint

    def caption(text=""):
        label = Caption(text)
        label.setTextColor(*HINT_TEXT)
        return label

    monkeypatch.setattr(record_editor, "_caption", caption)
    editor = create(record("A", "x"), deletable=True)
    assert editor.end.text()
    assert not scrolls(editor)
    assert editor.scroll.viewport().height() == editor.scroll.widget().height()
    last = place(editor.cancel_button, editor)
    assert last.bottom() == editor.height() - PADDING[3] - 1


# Why the record was not saved or deleted (F18).


def test_editor_says_why_it_was_not_saved_above_its_buttons(window, create):
    editor = create(record("A", "x"), deletable=True)
    natural = editor.height()
    rows = place(editor.step_buttons[-1], editor)
    problem = editor.problem
    assert problem.isHidden()
    title, hint = STRINGS["records.conflict"], STRINGS["records.conflict_hint"]
    editor.show_problem(title, hint)
    assert problem.isVisible()
    assert problem.text() == f"{title}\n{hint}"
    assert (problem.lightColor, problem.darkColor) == ERROR_TEXT
    # Between the rows and the buttons, which are as far below it as they
    # were below the rows. The editor got higher for it, and does not scroll.
    assert not scrolls(editor)
    assert inside(editor).contains(place(problem, editor))
    assert place(problem, editor).top() - rows.bottom() - 1 == 6
    last = place(editor.cancel_button, editor)
    assert last.top() - place(problem, editor).bottom() - 1 == 16
    assert last.bottom() == editor.height() - PADDING[3] - 1
    assert editor.height() == natural + 6 + problem.height()
    # A long text is broken into lines, and all of it can be read.
    editor.show_problem(title, " ".join(["long"] * 40))
    assert problem.height() > 3 * problem.fontMetrics().height()
    assert inside(editor).contains(place(problem, editor))
    assert editor.height() == natural + 6 + problem.height()
    # Without a title, it says nothing, and is as high as before.
    editor.show_problem("", "")
    assert problem.isHidden()
    assert editor.height() == natural
    # With less room, it is above the buttons too, and the rows scroll.
    editor.limit_height(260)
    editor.show_problem(title, hint)
    assert editor.height() == 260
    assert scrolls(editor)
    for widget in (problem, editor.delete_button, editor.save_button):
        assert visible(widget, editor)
    assert place(editor.cancel_button, editor).bottom() == 260 - PADDING[3] - 1
