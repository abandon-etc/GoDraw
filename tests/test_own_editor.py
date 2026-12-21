"""The window for a record in the own look of GoDraw: a block with a faint
line around it and round corners, whose button in the accent has no line,
and whose categories and steps are only their names, like in the panel."""

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from godraw.clicks import ClickFilter
from godraw.options import Options
from godraw.record_editor import BACKGROUND, BORDER, RADIUS, RecordEditor
from godraw.records import Record, Source
from godraw.theme import (
    OWN_INK,
    OWN_POPUP_RADIUS,
    OWN_SECONDARY,
    background,
    block,
    ink,
    use_style,
)
from godraw.views import MAX_OPTION_WIDTH, OptionButton
from test_own_buttons import between, faded, looks, point_at  # noqa: F401
from test_own_look import edge, furthest, near, needed_width, over, seen

ACCENT = QColor("#c04060")
OPTIONS = Options({"A": None, "B": None}, ["x", "y"])
RECORD = Record(7, "s", Source.MANUAL, "A", "x", "2026-12-03", 0, 60_000, 60_000)


@pytest.fixture
def shown(app):
    """Show an editor on what has the color of a page of the look that is
    used now, until the test ends."""
    holders = []

    def show(dark, record=RECORD, options=OPTIONS):
        holder = QWidget()
        palette = holder.palette()
        palette.setColor(QPalette.ColorRole.Window, background(dark, 0))
        holder.setPalette(palette)
        holder.setAutoFillBackground(True)
        holder.resize(400, 500)
        editor = RecordEditor(record, options, ACCENT, ClickFilter(holder), holder, True)
        editor.move(20, 20)
        holder.show()
        for _ in range(3):
            QApplication.processEvents()
        holders.append(holder)
        return editor, holder

    yield show
    for holder in holders:
        holder.close()
        holder.deleteLater()
    use_style("windows")


def corners(image, inset):
    right, bottom = image.width() - 1 - inset, image.height() - 1 - inset
    return [(inset, inset), (right, inset), (inset, bottom), (right, bottom)]


def test_editor_is_a_block_with_a_faint_line_in_the_own_look(dark, looks, shown):
    looks("godraw")
    editor, holder = shown(dark)
    image = seen(holder, editor)
    behind, fill = background(dark, 0), block(dark, 0)
    # The line is over half of the block there, and over the page.
    line = over(edge(ink(dark, 12), fill), behind)
    assert OWN_POPUP_RADIUS == 18
    assert not near(line, fill, 8) and not near(line, behind, 8)
    wide, high = image.width(), image.height()
    # The line is 1 wide, on the outermost points.
    for x, y in ((0, high // 2), (wide - 1, high // 2), (wide // 2, 0), (wide // 2, high - 1)):
        assert near(image.pixelColor(x, y), line, 2), (x, y)
    for x, y in ((1, high // 2), (wide - 2, high // 2), (wide // 2, 1), (wide // 2, high - 2)):
        assert near(image.pixelColor(x, y), fill, 2), (x, y)
    # Its corners are round by 18: next to each other, a point that is
    # outside and one that is inside.
    for point in corners(image, 0) + corners(image, 4):
        assert near(image.pixelColor(*point), behind, 2), point
    for point in corners(image, 7):
        assert near(image.pixelColor(*point), fill, 2), point


def test_editor_is_a_flyout_in_the_look_of_windows(dark, looks, shown):
    looks("windows")
    editor, holder = shown(dark)
    image = seen(holder, editor)
    behind, fill = background(dark, 0), BACKGROUND[dark]
    assert RADIUS == 8
    wide, high = image.width(), image.height()
    assert near(image.pixelColor(0, high // 2), over(edge(BORDER[dark], fill), behind), 2)
    assert near(image.pixelColor(1, high // 2), fill, 2)
    assert near(image.pixelColor(0, 0), behind, 2)
    # Where the corners of the own look have not begun yet.
    for point in corners(image, 4):
        assert near(image.pixelColor(*point), fill, 2), point
    before = seen(holder, editor)
    use_style("godraw")
    editor.update()
    QApplication.processEvents()
    assert seen(holder, editor) != before
    use_style("windows")
    editor.update()
    QApplication.processEvents()
    assert seen(holder, editor) == before


def accented(editor):
    """The buttons of an editor that are in the accent in the look of
    Windows: for saving, and what is chosen."""
    chosen = [button for button in editor.category_buttons if button.isChecked()]
    assert len(chosen) == 1
    return editor.save_button, chosen[0]


@pytest.mark.parametrize("state", ["hover", "pressed"])
def test_button_in_the_accent_has_no_line_in_the_own_look(dark, looks, shown, state):
    looks("godraw")
    editor, holder = shown(dark)
    behind = block(dark, 0)
    for button in (editor.save_button,):
        point_at(button, True)
        button.setDown(state == "pressed")
        button.update()
        for _ in range(3):
            QApplication.processEvents()
        image = seen(holder, button)
        fill = faded(ACCENT, 0.8 if state == "pressed" else 0.9, behind)
        middle = image.width() // 2
        assert near(image.pixelColor(middle, 2), fill, 2)
        # A line in the same color, over it, would be nearer to the accent
        # than what is inside.
        for y in (0, image.height() - 1):
            assert between(image.pixelColor(middle, y), behind, fill), (button.text(), y)
        button.setDown(False)
        point_at(button, False)


def test_buttons_in_the_accent_keep_their_line_in_the_look_of_windows(looks, shown):
    looks("windows")
    editor, holder = shown(False)
    for button in accented(editor):
        assert "border:1px solid rgba(192,64,96,0.9)" in button.styleSheet()
    looks("godraw")
    editor, holder = shown(False)
    sheet = editor.save_button.styleSheet()
    assert "background-color:rgba(192,64,96,0.9);border:1px solid transparent" in sheet
    assert "solid rgba(192,64,96" not in sheet


def rows(editor):
    """The title and the buttons of the categories, and of the steps."""
    titles = [title for title, _, _ in editor._rows]
    return list(zip(titles, (editor.category_buttons, editor.step_buttons)))


def all_near(image, color):
    points = ((x, y) for x in range(image.width()) for y in range(image.height()))
    return all(near(image.pixelColor(x, y), color, 2) for x, y in points)


def test_options_of_a_record_are_only_their_names_in_the_own_look(dark, looks, shown):
    looks("godraw")
    editor, holder = shown(dark)
    behind = block(dark, 0)
    chosen, other = editor.category_buttons
    assert chosen.isChecked() and not other.isChecked()
    for button in editor.category_buttons + editor.step_buttons:
        assert isinstance(button, OptionButton)
        assert button.font().pixelSize() == 13
        # The room of the dot, the name, and 2 for strokes that reach past it.
        name = button.fontMetrics().horizontalAdvance(button.text())
        assert button.size() == QSize(11 + name + 2, 28)
        assert "ToggleButton[hasIcon=false]" not in button.styleSheet()
    # What is chosen has a dot of 5 in the accent that the editor was given,
    # 6 before its name, which is in the color of the text.
    image = seen(holder, chosen)
    assert near(image.pixelColor(2, 14), ACCENT, 2)
    for x, y in ((2, 9), (2, 18), (6, 14), (8, 14)):
        assert near(image.pixelColor(x, y), behind, 2), (x, y)
    text = image.copy(11, 0, chosen.width() - 11, 28)
    assert near(furthest(text, behind), QColor(OWN_INK[dark]), 30)
    # Not a shape in the accent any more.
    assert not near(image.pixelColor(chosen.width() - 2, 3), ACCENT, 60)
    # Another one is nothing but its name, in the color for what is less
    # important, with the room of the dot.
    image = seen(holder, other)
    assert all_near(image.copy(0, 0, 9, 28), behind)
    assert all_near(image.copy(other.width() - 2, 0, 2, 28), behind)
    assert near(furthest(image, behind), QColor(OWN_SECONDARY[dark]), 30)


def test_titles_of_the_options_of_a_record_are_before_them_in_the_own_look(
    looks, shown
):
    looks("godraw")
    editor, _ = shown(False)
    titles = [title for title, _ in rows(editor)]
    # Both are as wide as the wider one needs, so that the names of both
    # rows begin at the same place.
    wide = max(needed_width(title) for title in titles)
    assert [title.width() for title in titles] == [wide, wide]
    for title, buttons in rows(editor):
        first = buttons[0]
        assert title.x() == 0
        # Beside the first line of names, in the middle of its height.
        assert (title.y(), title.height()) == (first.y(), 28)
        middle = title.y() + title.contentsRect().center().y()
        assert middle == first.geometry().center().y()
        assert title.contentsRect().height() < 28
        # Its names begin 14 after it, with the room of the dot of the first.
        assert first.x() == wide + 14
        assert buttons[1].y() == first.y()
        # With the room that each has, the names are 18 from each other.
        assert buttons[1].x() - first.geometry().right() - 1 == 18 - 11 - 2
    (_, categories), (_, steps) = rows(editor)
    # The rows are as far from each other as the other lines of the editor.
    assert steps[0].y() == categories[0].y() + 28 + 6


def test_titles_of_the_options_of_a_record_are_above_them_in_the_look_of_windows(
    looks, shown
):
    looks("windows")
    editor, _ = shown(False)
    for title, buttons in rows(editor):
        first = buttons[0]
        assert title.x() == first.x() == 0
        assert title.contentsMargins().isNull() and title.height() < 28
        assert first.y() - title.geometry().bottom() - 1 == 6
        assert buttons[1].x() - first.geometry().right() - 1 == 4
        assert first.height() == 28 and first.font().pixelSize() == 12
        # Less room around their names than around other texts.
        assert "padding:3px 10px 4px 10px" in first.styleSheet()
    (_, categories), (title, _) = rows(editor)
    assert title.y() - categories[0].geometry().bottom() - 1 == 6


@pytest.mark.parametrize("style, apart", [("windows", (32, 4)), ("godraw", (28, 5))])
def test_lines_of_names_of_a_record_are_as_far_apart_as_in_the_panel(
    looks, shown, style, apart
):
    looks(style)
    names = [f"option {number}" for number in range(12)]
    record = RECORD._replace(category=names[3])
    editor, _ = shown(False, record, Options(dict.fromkeys(names), ["x", "y"]))
    title, buttons = rows(editor)[0]
    tops = sorted({button.y() for button in buttons})
    assert len(tops) > 2
    between = buttons[1].x() - buttons[0].geometry().right() - 1
    assert (tops[1] - tops[0], between) == apart
    # Every line begins where the first name does, and ends in the editor.
    for top in tops:
        line = [button for button in buttons if button.y() == top]
        assert min(button.x() for button in line) == buttons[0].x()
        assert max(button.geometry().right() for button in line) < 298
    if style == "godraw":
        # The title stays beside the first line.
        assert (title.y(), title.height()) == (tops[0], 28)
        assert buttons[0].x() == title.width() + 14
    # The editor is as high as all lines need: nothing scrolls.
    steps = editor.step_buttons[0]
    assert steps.y() >= tops[-1] + 28
    assert editor.scroll.verticalScrollBar().maximum() == 0
    assert editor.scroll.widget().height() == editor.scroll.height()
    assert steps.geometry().bottom() < editor.scroll.height()


def test_choosing_a_name_of_a_record_moves_nothing_in_the_own_look(looks, shown):
    looks("godraw")
    editor, _ = shown(False)
    buttons = editor.category_buttons + editor.step_buttons

    def places():
        QApplication.processEvents()
        return [button.geometry() for button in buttons], editor.size()

    before = places()
    # Another category with the same steps, and then no step.
    for button in (editor.category_buttons[1], editor.step_buttons[0]):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTest.qWait(450)
        assert places() == before
    assert editor.choice == ["B", ""]
    assert buttons == editor.category_buttons + editor.step_buttons


def test_long_name_of_a_record_is_shortened_to_the_room_after_its_title(looks, shown):
    long = "w" * 60
    options = Options({long: None, "B": None}, ["x"])
    looks("godraw")
    editor, _ = shown(False, RECORD._replace(category=long), options)
    title, (button, _) = rows(editor)[0]
    assert button.text().endswith("\u2026") and long in button.toolTip()
    room = MAX_OPTION_WIDTH - (title.width() + 14) - 11 - 2
    metrics = button.fontMetrics()
    letters = len(button.text()) - 1
    assert metrics.horizontalAdvance(button.text()) <= room
    assert metrics.horizontalAdvance("w" * (letters + 1) + "\u2026") > room
    looks("windows")
    editor, _ = shown(False, RECORD._replace(category=long), options)
    button = editor.category_buttons[0]
    assert button.fontMetrics().horizontalAdvance(button.text()) <= MAX_OPTION_WIDTH
    assert len(button.text()) - 1 > letters


def test_title_of_a_row_without_names_counts_for_nothing(looks, shown, use_language):
    # The title of the categories is the wider one in this language.
    use_language("en")
    looks("godraw", "en")
    record = RECORD._replace(category="", step="")
    editor, _ = shown(False, record, Options({}, ["x", "y"]))
    (categories, none), (steps, names) = rows(editor)
    assert none == [] and categories.isHidden()
    assert needed_width(categories) > needed_width(steps)
    assert steps.width() == needed_width(steps)
    assert names[0].x() == steps.width() + 14
    # With categories, both titles are as wide as that of the categories.
    editor, _ = shown(False, RECORD, OPTIONS)
    (categories, _), (steps, names) = rows(editor)
    assert steps.width() == categories.width() == needed_width(categories)
    assert names[0].x() == categories.width() + 14


def test_names_of_a_record_take_the_keyboard_in_the_own_look(looks, shown):
    looks("godraw")
    editor, holder = shown(False)
    holder.activateWindow()
    editor.focus_start()
    first, second = editor.category_buttons
    assert QApplication.focusWidget() is first
    QTest.keyClick(first, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is second
    QTest.keyClick(second, Qt.Key.Key_Space)
    assert editor.choice == ["B", "x"] and second.isChecked() and not first.isChecked()
