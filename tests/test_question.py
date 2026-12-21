"""The questions before something is deleted, and the messages, in the own
look of GoDraw: blocks like the window for a record, instead of the boxes of
Windows."""

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget
from shiboken6 import isValid

from godraw.buttons import AccentButton
from godraw.clicks import ClickFilter
from godraw.controls import LookCheckBox
from godraw.labels import BodyLabel
from godraw.options import Options
from godraw.question import Question, ask, delete_style, tell
from godraw.record_popup import RecordPopup
from godraw.records import Record, Source
from godraw.strings import STRINGS
from godraw.theme import (
    OWN_ACCENT,
    OWN_ERROR,
    OWN_INK,
    OWN_POPUP_RADIUS,
    OWN_SECONDARY,
    block,
    ink,
    on_accent,
    use_dark,
)
from test_focus import around, frame_rect, press
from test_own_buttons import faded, looks, point_at  # noqa: F401
from test_own_look import furthest, near, over, shot

LEFT = Qt.MouseButton.LeftButton


def update():
    for _ in range(3):
        QApplication.processEvents()


@pytest.fixture
def window(app):
    window = QWidget()
    window.setGeometry(100, 100, 600, 500)
    window.show()
    window.activateWindow()
    yield window
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def asked(window, looks):  # noqa: F811
    """Ask something in the own look, and return the question, its buttons
    from left to right, and how often it was confirmed."""

    def ask_it(title="Title?", text="Text", parent=window, confirmed=None, **more):
        looks("godraw")
        times = []
        ask(
            parent,
            ClickFilter(parent),
            title,
            text,
            "Remove",
            confirmed or (lambda: times.append(True)),
            **more,
        )
        update()
        (box,) = parent.findChildren(Question)
        return box, buttons_of(box), times

    return ask_it


def buttons_of(box):
    return sorted(box.findChildren(QPushButton), key=lambda button: button.x())


def is_gone(box):
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return not isValid(box)


def test_question_is_one_of_the_look_that_is_used(window, looks):  # noqa: F811
    for style, kind, other in (
        ("windows", QMessageBox, Question),
        ("godraw", Question, QMessageBox),
        ("windows", QMessageBox, Question),
    ):
        looks(style)
        for show in (
            lambda: ask(window, ClickFilter(window), "A", "B", "C", lambda: None),
            lambda: tell(window, ClickFilter(window), "A", "B"),
        ):
            show()
            (box,) = window.findChildren(kind)
            assert window.findChildren(other) == []
            assert box.isVisible() and box.windowTitle() == STRINGS["app.name"]
            # The floating window can still be used.
            assert box.windowModality() == Qt.WindowModality.WindowModal
            assert box.close()
            assert is_gone(box)


@pytest.mark.parametrize("answer", ["confirm", "cancel", "escape", "close"])
def test_only_its_button_confirms_a_question(asked, answer):
    box, (confirm, cancel), times = asked()
    assert (confirm.text(), cancel.text()) == ("Remove", STRINGS["options.cancel"])
    assert times == []
    if answer == "confirm":
        QTest.mouseClick(confirm, LEFT)
    elif answer == "cancel":
        QTest.mouseClick(cancel, LEFT)
    elif answer == "escape":
        QTest.keyClick(box, Qt.Key.Key_Escape)
    else:
        # Otherwise, the app could not exit.
        assert box.close()
    assert times == [True] * (answer == "confirm")
    assert is_gone(box)


def test_question_is_closed_before_what_was_confirmed_is_done(asked, window):
    seen = []
    box, (confirm, _), _ = asked(
        confirmed=lambda: seen.append(box.isVisible() or window.isHidden())
    )
    confirm.click()
    assert seen == [False]


def test_keyboard_begins_at_the_safe_button(asked):
    box, (confirm, cancel), times = asked()
    box.activateWindow()
    update()
    assert box.focusWidget() is cancel and cancel.isDefault()
    # There is no frame before the keyboard is used.
    assert frame_rect(box) is None
    press(box, Qt.Key.Key_Tab)
    assert box.focusWidget() is confirm
    assert frame_rect(box) == around(confirm, box)
    press(box, Qt.Key.Key_Tab)
    assert box.focusWidget() is cancel
    press(box, Qt.Key.Key_Return)
    assert times == [] and is_gone(box)
    box, (confirm, _), times = asked()
    box.activateWindow()
    update()
    press(box, Qt.Key.Key_Tab)
    press(box, Qt.Key.Key_Return)
    assert times == [True] and is_gone(box)


def test_quick_clicks_do_not_answer_a_question(window, looks):  # noqa: F811
    looks("godraw")
    times = []
    for action in (
        lambda clicks: ask(window, clicks, "A", "B", "C", lambda: times.append(True)),
        lambda clicks: tell(window, clicks, "A", "B"),
    ):
        clicks = ClickFilter(window)
        action(clicks)
        update()
        (box,) = window.findChildren(Question)
        # Like a click on what opened it, right before.
        clicks.block()
        for button in buttons_of(box):
            QTest.mouseClick(button, LEFT)
            assert box.isVisible() and times == []
        box.close()
        assert is_gone(box)


def test_message_has_one_button_that_closes_it(window, looks):  # noqa: F811
    looks("godraw")
    tell(window, ClickFilter(window), "Title", "Text")
    (box,) = window.findChildren(Question)
    (button,) = buttons_of(box)
    assert button.text() == STRINGS["options.ok"]
    assert box.text.isVisible()
    box.activateWindow()
    update()
    assert box.focusWidget() is button and button.isDefault()
    press(box, Qt.Key.Key_Return)
    assert is_gone(box)
    # Some titles say it all. Then there is no room for a text either.
    heights = []
    for text in ("Text", ""):
        tell(window, ClickFilter(window), "Title", text)
        update()
        (box,) = window.findChildren(Question)
        assert box.text.isHidden() == (not text)
        heights.append((box.height(), box.text.height()))
        box.close()
        assert is_gone(box)
    (with_text, text), (without, _) = heights
    assert with_text - without == text + 8


def test_question_is_a_block_with_a_faint_line(dark, asked):
    box, (confirm, cancel), _ = asked()
    image = shot(box)
    wide, high = image.width(), image.height()
    fill = block(dark, 0)
    assert wide == 360
    # Its corners are round, and nothing is drawn outside of them.
    assert OWN_POPUP_RADIUS == 18
    for x, y in ((0, 0), (wide - 1, 0), (0, high - 1), (wide - 1, high - 1), (4, 4)):
        assert image.pixelColor(x, y).alpha() < 10, (x, y)
    for x, y in ((6, 6), (1, high // 2), (wide - 2, high // 2), (wide // 2, 1)):
        assert near(image.pixelColor(x, y), fill, 2), (x, y)
    for x, y in ((0, high // 2), (wide - 1, high // 2), (wide // 2, 0)):
        # Half of the line is outside of the block, so it lets something
        # through there.
        line = QColor(image.pixelColor(x, y).rgb())
        assert not near(line, fill, 8), (x, y)
    # The texts, in their colors.
    assert box.title.geometry().topLeft() == QPoint(24, 24)
    assert (box.title.width(), box.text.width()) == (312, 312)
    assert box.text.y() == box.title.geometry().bottom() + 1 + 8
    assert (box.title.font().pixelSize(), box.text.font().pixelSize()) == (16, 13)
    title = furthest(image.copy(box.title.geometry()), fill)
    text = furthest(image.copy(box.text.geometry()), fill)
    assert near(title, QColor(OWN_INK[dark]), 30)
    assert near(text, QColor(OWN_SECONDARY[dark]), 30)
    # The buttons are 24 below them, on the right, with 8 between them.
    assert cancel.geometry().bottomRight() == QPoint(wide - 25, high - 25)
    assert confirm.y() == cancel.y() == box.text.geometry().bottom() + 1 + 24
    assert cancel.x() - confirm.geometry().right() - 1 == 8
    # They are only as wide as they need.
    assert [button.width() for button in (confirm, cancel)] == [
        button.sizeHint().width() for button in (confirm, cancel)
    ]


def test_question_that_is_open_is_drawn_again_with_another_theme(dark, asked):
    box, _, _ = asked()
    drawn = []

    class Watch(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                drawn.append(event.region().contains(QPoint(180, 5)))
            return False

    watch = Watch()
    box.installEventFilter(watch)
    update()
    drawn.clear()
    use_dark(not dark)
    update()
    # Not only where its texts and buttons are.
    assert any(drawn)
    assert near(shot(box).pixelColor(180, 5), block(not dark, 0), 2)


def test_button_that_deletes_is_in_the_color_for_errors(dark, asked):
    box, (confirm, cancel), _ = asked()
    fill = block(dark, 0)

    def color(button):
        button.update()
        update()
        return shot(box).pixelColor(button.x() + button.width() // 2, button.y() + 2)

    red = QColor(OWN_ERROR[dark])
    assert near(color(confirm), red, 2)
    assert near(color(cancel), over(ink(dark, 6), fill), 2)
    written = shot(box).copy(confirm.geometry().adjusted(12, 6, -12, -6))
    assert near(furthest(written, red), on_accent(dark), 40)
    # It keeps the round ends of the other buttons.
    corner = shot(box).pixelColor(confirm.geometry().topLeft() + QPoint(1, 1))
    assert near(corner, fill, 2)
    assert confirm.height() == cancel.height()
    point_at(confirm, True)
    assert near(color(confirm), faded(red, 0.9, fill), 2)
    confirm.setDown(True)
    assert near(color(confirm), faded(red, 0.8, fill), 2)
    assert not near(red, QColor(OWN_ACCENT[dark]), 40)


def test_names_in_a_question_are_shown_as_they_are(asked):
    name = "<b>&amp; " + "W" * 60
    box, _, _ = asked(name, name)
    for label in (box.title, box.text):
        assert label.textFormat() == Qt.TextFormat.PlainText
        assert label.text().replace(chr(0x200B), "") == name
        # Nothing is cut off: the long word goes on in the next line.
        assert label.width() == 312
        assert label.height() >= label.heightForWidth(312)
        assert label.height() >= 3 * label.fontMetrics().height()
    assert box.width() == 360
    # What is read out has nothing in between.
    assert (box.accessibleName(), box.accessibleDescription()) == (name, name)


def test_question_is_in_the_middle_of_its_window_but_on_the_screen(asked, window):
    box, _, _ = asked()
    distance = box.geometry().center() - window.geometry().center()
    assert distance.manhattanLength() <= 1
    box.close()
    assert is_gone(box)
    area = window.screen().availableGeometry()
    window.resize(100, 100)
    for corner in (area.topLeft(), area.bottomRight() - QPoint(99, 99)):
        window.move(corner)
        box, _, _ = asked()
        assert area.contains(box.geometry())
        # Against both edges of the screen.
        expected = QRect(QPoint(), box.size())
        if corner == area.topLeft():
            expected.moveTopLeft(area.topLeft())
        else:
            expected.moveBottomRight(area.bottomRight())
        assert box.geometry() == expected
        box.close()
        assert is_gone(box)


def test_question_about_something_in_a_window_is_in_the_middle_of_it(asked, window):
    inside = QWidget(window)
    inside.setGeometry(400, 300, 50, 30)
    inside.show()
    box, _, _ = asked(parent=inside)
    distance = box.geometry().center() - window.geometry().center()
    assert distance.manhattanLength() <= 1
    box.close()
    assert is_gone(box)


@pytest.mark.parametrize("style", ["windows", "godraw"])
@pytest.mark.parametrize("kind", [Qt.WindowType.Window, Qt.WindowType.Tool])
def test_window_cannot_be_used_until_its_box_closes(looks, app, style, kind):  # noqa: F811
    looks(style)
    # A tool window is like the one for a record.
    window = QWidget(None, kind)
    window.resize(300, 200)
    button = QPushButton("A", window)
    clicks = []
    button.clicked.connect(lambda: clicks.append(True))
    window.show()
    window.activateWindow()
    update()

    def click():
        # As Windows sends it, so that Qt can keep it from the window.
        place = button.mapTo(window, button.rect().center())
        QTest.mouseClick(window.windowHandle(), LEFT, pos=place)

    try:
        for show in (
            lambda: ask(window, ClickFilter(window), "A", "B", "C", lambda: None),
            lambda: tell(window, ClickFilter(window), "A", "B"),
            # Also for something in the window, not only the window itself.
            lambda: tell(button, ClickFilter(window), "A", "B"),
        ):
            clicks.clear()
            click()
            assert clicks == [True]
            show()
            update()
            box = QApplication.activeModalWidget()
            assert isinstance(box, Question if style == "godraw" else QMessageBox)
            # Nothing in the window became a native window of its own, which
            # would take the keyboard and clicks from what is in it.
            native = [
                widget
                for widget in window.findChildren(QWidget)
                if not widget.isWindow() and widget.windowHandle() is not None
            ]
            assert native == []
            click()
            assert clicks == [True]
            box.close()
            assert is_gone(box)
            click()
            assert clicks == [True, True]
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("style", ["windows", "godraw"])
@pytest.mark.parametrize("on_top", [False, True])
def test_box_is_above_all_windows_if_its_window_is(looks, app, style, on_top):  # noqa: F811
    looks(style)
    # Like the window for a record, which would otherwise cover it.
    if on_top:
        kind = Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
    else:
        kind = Qt.WindowType.Window
    window = QWidget(None, kind)
    button = QPushButton("A", window)
    window.show()
    update()
    try:
        for show in (
            lambda: ask(window, ClickFilter(window), "A", "B", "C", lambda: None),
            lambda: tell(window, ClickFilter(window), "A", "B"),
            # Also for something in the window.
            lambda: tell(button, ClickFilter(window), "A", "B"),
        ):
            show()
            update()
            box = QApplication.activeModalWidget()
            hint = box.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
            assert bool(hint) is on_top
            box.close()
            assert is_gone(box)
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_popup_of_a_record_stays_open_while_it_asks(asked, window):
    record = Record(7, "s", Source.MANUAL, "A", "x", "2026-12-03", 0, 60_000, 60_000)
    clicks = ClickFilter(window)
    popup = RecordPopup(record, Options({"A": None}, ["x"]), QColor("red"), clicks)
    closed = []
    popup.closed.connect(lambda: closed.append(True))
    try:
        popup.show_beside(window.geometry(), QRect(window.pos(), window.size()))
        update()
        for answer in (1, 0):
            box, buttons, times = asked(parent=popup)
            box.activateWindow()
            update()
            assert popup.isVisible() and not popup.isActiveWindow()
            # What the answer does finds the popup with the keyboard again.
            buttons[answer].click()
            update()
            assert popup.isVisible() and popup.has_keyboard()
            assert times == [True] * (answer == 0)
            assert is_gone(box)
        assert closed == []
        # A question that closes after its popup leaves that closed.
        box, (_, cancel), times = asked(parent=popup)
        popup.close()
        cancel.click()
        update()
        assert popup.isHidden() and times == [] and closed == [True]
    finally:
        popup.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"], indirect=True)
def test_question_can_have_a_choice_with_its_text_beside_it(dark, asked):
    answers = []
    text = "Move the records, the settings and the copies to the bin too"
    box, (confirm, cancel), _ = asked(confirmed=answers.append, choice=text)
    (check,) = box.findChildren(LookCheckBox)
    label = check.parentWidget().findChild(BodyLabel)
    assert label.text().replace("\u200b", "") == text == check.accessibleName()
    assert label.textFormat() == Qt.TextFormat.PlainText
    assert not check.isChecked()
    # Below the texts and above the buttons, with its first line.
    place = QRect(check.mapTo(box, QPoint()), check.size())
    beside = QRect(label.mapTo(box, QPoint()), label.size())
    assert place.top() == beside.top() >= box.text.geometry().bottom()
    assert place.left() == box.text.x() and beside.left() == place.right() + 1 + 8
    assert beside.right() == box.text.geometry().right()
    assert confirm.y() > beside.bottom()
    # All of the text is there.
    assert label.height() >= label.heightForWidth(label.width())
    # A click on the text, or with the keyboard, is one on the box.
    QTest.mouseClick(label, LEFT)
    assert check.isChecked()
    QTest.mouseClick(check, LEFT)
    assert not check.isChecked()
    QTest.mouseClick(label, Qt.MouseButton.RightButton)
    assert not check.isChecked()
    # The user can still go away before letting go.
    QTest.mousePress(label, LEFT)
    QTest.mouseRelease(label, LEFT, pos=label.rect().center() + QPoint(0, 60))
    assert not check.isChecked()
    check.setFocus()
    QTest.keyClick(check, Qt.Key.Key_Space)
    assert check.isChecked()
    confirm.click()
    assert answers == [True]
    assert is_gone(box)


def test_choice_is_not_made_until_it_is(asked):
    answers = []
    box, (confirm, cancel), _ = asked(confirmed=answers.append, choice="Too")
    box.activateWindow()
    update()
    # The keyboard still begins at the safe button.
    assert box.focusWidget() is cancel and cancel.isDefault()
    confirm.click()
    assert answers == [False]


# A question before something that deletes nothing, such as an update.


def test_question_that_deletes_nothing_begins_at_its_button(asked):
    box, (confirm, cancel), times = asked(deletes=False)
    assert (confirm.text(), cancel.text()) == ("Remove", STRINGS["options.cancel"])
    # The button of the most important thing to do, not one that warns.
    assert type(confirm) is AccentButton and confirm.styleSheet() != ""
    assert delete_style(False) not in confirm.styleSheet()
    box.activateWindow()
    update()
    # What the user asked for is what the Enter key does.
    assert box.focusWidget() is confirm and confirm.isDefault()
    assert not cancel.isDefault()
    press(box, Qt.Key.Key_Return)
    assert times == [True] and is_gone(box)
    # The Escape key still only closes it.
    box, _, times = asked(deletes=False)
    QTest.keyClick(box, Qt.Key.Key_Escape)
    assert times == [] and is_gone(box)
    box, (_, cancel), times = asked(deletes=False)
    QTest.mouseClick(cancel, LEFT)
    assert times == [] and is_gone(box)


def test_box_of_windows_asks_without_a_warning_if_nothing_is_deleted(window, looks):  # noqa: F811
    looks("windows")
    times = []
    for deletes, icon in ((True, QMessageBox.Icon.Warning), (False, QMessageBox.Icon.Question)):
        ask(window, ClickFilter(window), "A", "B", "C", lambda: times.append(True), deletes=deletes)
        update()
        (box,) = window.findChildren(QMessageBox)
        assert box.icon() == icon
        confirm, cancel = box.buttons()
        assert (confirm.text(), cancel.text()) == ("C", STRINGS["options.cancel"])
        assert box.escapeButton() is cancel
        assert box.defaultButton() is (cancel if deletes else confirm)
        box.close()
        assert is_gone(box) and times == []
