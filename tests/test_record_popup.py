from datetime import datetime

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
from shiboken6 import isValid

from godraw.clicks import ClickFilter
from godraw.question import ask
from godraw.options import Options
from godraw.record_popup import GAP, RecordPopup, place_beside
from godraw.records import Record, Source
from helpers import send_mouse

ACCENT = QColor("#c04060")
# B has so many steps that choosing it makes the editor higher.
OPTIONS = Options({"A": None, "B": [f"step {n}" for n in range(80)]}, ["x", "y"])
MINUTE = 60_000
SIZE = QSize(330, 400)
AREA = QRect(0, 0, 1920, 1040)


def record(category="A", step="x"):
    start = round(datetime(2026, 12, 3, 9, 2).timestamp() * 1000)
    end = start + 29 * MINUTE
    return Record(
        7, "session", Source.MANUAL, category, step, "2026-12-03", start, end, end - start
    )


@pytest.mark.parametrize(
    "window, card, size, area, expected",
    [
        pytest.param(
            QRect(100, 200, 384, 640), QRect(110, 500, 364, 60), SIZE, AREA,
            QPoint(100 + 384 + 8, 500), id="more room on the right",
        ),
        pytest.param(
            QRect(1400, 200, 384, 640), QRect(1410, 500, 364, 60), SIZE, AREA,
            QPoint(1400 - 8 - 330, 500), id="more room on the left",
        ),
        pytest.param(
            # 768 pixels on each side.
            QRect(768, 200, 384, 640), QRect(778, 500, 364, 60), SIZE, AREA,
            QPoint(768 + 384 + 8, 500), id="as much room on both sides",
        ),
        pytest.param(
            QRect(100, 380, 384, 640), QRect(110, 900, 364, 60), SIZE, AREA,
            QPoint(492, 1040 - 400), id="card near the bottom",
        ),
        pytest.param(
            # The card is scrolled partly out of the panel at the top.
            QRect(100, 0, 384, 640), QRect(110, -30, 364, 60), SIZE, AREA,
            QPoint(492, 0), id="card near the top",
        ),
        pytest.param(
            QRect(100, 200, 384, 640), QRect(110, 500, 364, 60), QSize(330, 1200),
            AREA, QPoint(492, 0), id="higher than the area",
        ),
        pytest.param(
            QRect(250, 50, 384, 500), QRect(260, 100, 364, 60), SIZE,
            QRect(0, 0, 800, 600), QPoint(0, 100), id="no room, more on the left",
        ),
        pytest.param(
            QRect(166, 50, 384, 500), QRect(176, 100, 364, 60), SIZE,
            QRect(0, 0, 800, 600), QPoint(800 - 330, 100),
            id="no room, more on the right",
        ),
        pytest.param(
            QRect(-500, 100, 384, 640), QRect(-490, 700, 364, 60), SIZE,
            QRect(-1920, -200, 1920, 1080), QPoint(-500 - 8 - 330, 880 - 400),
            id="second screen with negative coordinates",
        ),
    ],
)
def test_popup_is_placed_beside_the_window(window, card, size, area, expected):
    assert GAP == 8
    assert place_beside(window, card, size, area) == expected


@pytest.fixture
def make_popup(app):
    """Make popups, each with the list of what it emitted."""
    made = []
    owner = QObject()

    def make(shown=None, options=OPTIONS):
        shown = shown or record()
        popup = RecordPopup(shown, options, ACCENT, ClickFilter(owner))
        events = []
        popup.saved.connect(lambda *values: events.append(("saved", *values)))
        popup.delete_requested.connect(lambda r: events.append(("delete", r)))
        popup.closed.connect(lambda: events.append(("closed",)))
        made.append(popup)
        return popup, events

    yield make
    for popup in made:
        if isValid(popup):
            popup.close()
            popup.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def show(popup, window, top=300):
    """Show the popup beside the floating window, for a card this far down
    in it, and return where the card is on the screen."""
    geometry = window.geometry()
    card = QRect(geometry.topLeft() + QPoint(10, top), QSize(364, 60))
    popup.show_beside(geometry, card)
    QApplication.processEvents()
    return card


def test_popup_stays_above_like_the_floating_window(window, make_popup):
    popup, _ = make_popup()
    assert popup.windowType() == Qt.WindowType.Tool
    assert popup.windowFlags() == window.windowFlags()
    for flag in (Qt.WindowType.FramelessWindowHint, Qt.WindowType.WindowStaysOnTopHint):
        assert popup.windowFlags() & flag
    # It takes the keyboard, for the fields.
    assert not popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert not popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    # The rounded corners of the editor show.
    assert popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert popup.parent() is None


def test_popup_is_shown_beside_the_window_and_takes_the_keyboard(
    window, make_popup, monkeypatch
):
    activated = []
    activate = RecordPopup.activateWindow

    def spy(self):
        activated.append(self)
        activate(self)

    monkeypatch.setattr(RecordPopup, "activateWindow", spy)
    popup, events = make_popup(record("A", "x"))
    card = show(popup, window)
    area = window.screen().availableGeometry()
    assert popup.isVisible()
    assert popup.size() == popup.editor.size()
    assert popup.pos() == place_beside(window.geometry(), card, popup.size(), area)
    # Windows shows tool windows without activating them.
    assert activated == [popup]
    assert popup.isActiveWindow()
    assert QApplication.focusWidget() is popup.editor.category_buttons[0]
    # Like in the main window, the Enter key clicks the button with the focus.
    popup.editor.cancel_button.setFocus()
    QTest.keyClick(popup.windowHandle(), Qt.Key.Key_Return)
    assert events == [("closed",)]
    assert popup.isHidden()


# Qt does what the last case does when Windows says that the app is not
# active any more, but the function is deprecated for apps.
@pytest.mark.filterwarnings("ignore:.*setActiveWindow:DeprecationWarning")
@pytest.mark.parametrize(
    "how", ["escape", "cancel", "floating window", "another app"]
)
def test_popup_closes_on_escape_cancel_and_click_outside(
    window, make_popup, monkeypatch, how
):
    popup, events = make_popup()
    card = show(popup, window)
    # Elsewhere on the floating window, or for another app even on the card.
    on_title = window.geometry().topLeft() + QPoint(20, 20)
    pointer = card.center() if how == "another app" else on_title
    monkeypatch.setattr(popup, "cursor_position", lambda: pointer)
    assert popup.isActiveWindow()
    if how == "escape":
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    elif how == "cancel":
        popup.editor.cancel_button.click()
    elif how == "floating window":
        # Clicking it activates it, like any window that takes the focus.
        window.activateWindow()
    else:
        QApplication.setActiveWindow(None)
    QApplication.processEvents()
    assert popup.isHidden()
    assert events == [("closed",)]
    # Also once it lost the activation, or is closed again.
    window.activateWindow()
    QApplication.processEvents()
    popup.close()
    assert events == [("closed",)]


# Like the last case above, but Qt activates the popup right after.
@pytest.mark.filterwarnings("ignore:.*setActiveWindow:DeprecationWarning")
def test_popup_stays_open_if_qt_activates_it_right_after_no_window(
    window, make_popup, monkeypatch
):
    popup, events = make_popup()
    show(popup, window)
    # Not on the card, so losing the activation would close it.
    on_title = window.geometry().topLeft() + QPoint(20, 20)
    monkeypatch.setattr(popup, "cursor_position", lambda: on_title)
    # What Qt does just after the popup was shown, though Windows has already
    # activated it.
    QApplication.setActiveWindow(None)
    assert popup.isVisible()
    QApplication.setActiveWindow(popup)
    QApplication.processEvents()
    assert popup.isVisible() and popup.isActiveWindow()
    assert events == []
    # Afterwards, a click elsewhere closes it at once, like before.
    QApplication.setActiveWindow(window)
    assert popup.isHidden()
    assert events == [("closed",)]


# Like the dragged case below, after a moment without an active window.
@pytest.mark.filterwarnings("ignore:.*setActiveWindow:DeprecationWarning")
def test_a_press_on_its_card_after_no_window_still_waits(
    window, make_popup, monkeypatch
):
    popup, events = make_popup()
    card = show(popup, window)
    monkeypatch.setattr(popup, "cursor_position", lambda: card.center())
    # On the screen, the press activates the floating window, but Qt can say
    # first that no window is active.
    QApplication.setActiveWindow(None)
    QApplication.setActiveWindow(window)
    QApplication.processEvents()
    assert popup.isVisible()
    assert events == []
    send_mouse(window, QEvent.Type.MouseButtonRelease, card.center())
    QApplication.processEvents()
    assert popup.isHidden()
    assert events == [("closed",)]


@pytest.mark.parametrize("clicked", [True, False], ids=["clicked", "dragged"])
def test_a_press_on_its_own_card_waits_for_what_it_becomes(
    window, make_popup, monkeypatch, clicked
):
    popup, events = make_popup()
    card = show(popup, window)
    monkeypatch.setattr(popup, "cursor_position", lambda: card.center())
    # On the screen, the press activates the floating window first.
    window.activateWindow()
    QApplication.processEvents()
    assert popup.isVisible()
    assert events == []
    # A window that hides meanwhile, like a tooltip, is not its question.
    other = QWidget()
    other.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    other.show()
    other.hide()
    other.deleteLater()
    QApplication.processEvents()
    assert not popup.isActiveWindow()
    assert not popup.has_keyboard()
    window.activateWindow()
    QApplication.processEvents()
    send_mouse(window, QEvent.Type.MouseButtonRelease, card.center())
    if clicked:
        # What the controller does for the click on the card, which comes
        # with the release.
        popup.show_again()
    QApplication.processEvents()
    assert popup.isVisible() == clicked
    assert popup.isActiveWindow() == clicked
    assert events == ([] if clicked else [("closed",)])


def test_question_that_closes_after_its_popup_leaves_it_closed(
    window, make_popup, monkeypatch
):
    popup, events = make_popup()
    show(popup, window)
    ask(popup, ClickFilter(popup), "title", "text", "delete", lambda: None)
    QApplication.processEvents()
    (box,) = popup.findChildren(QMessageBox)
    activated = []
    monkeypatch.setattr(popup, "activateWindow", lambda: activated.append(True))
    # Like when the panel collapses meanwhile.
    popup.close()
    assert events == [("closed",)]
    if isValid(box) and box.isVisible():
        box.escapeButton().click()
    QApplication.processEvents()
    assert not isValid(box) or box.isHidden()
    assert activated == []
    assert popup.isHidden()


def test_popup_emits_saved_and_delete_requested_with_its_record(window, make_popup):
    shown = record("A", "x")
    popup, events = make_popup(shown)
    show(popup, window)
    popup.editor.delete_button.click()
    assert events == [("delete", shown)]
    assert events[0][1] is shown
    # The editor stays open meanwhile, and so does the popup.
    assert popup.isVisible()
    popup.editor.category_buttons[1].click()
    popup.editor.save_button.click()
    assert events[1:] == [("saved", shown, "B", "", None, None), ("closed",)]
    assert events[1][1] is shown
    assert popup.isHidden()


def test_popup_is_never_higher_than_the_screen(window, make_popup):
    many = Options({f"category {n}": None for n in range(200)}, ["x"])
    popup, _ = make_popup(record("category 0", "x"), many)
    show(popup, window)
    area = window.screen().availableGeometry()
    assert popup.height() == area.height()
    assert popup.size() == popup.editor.size()
    assert area.contains(popup.geometry())


def test_popup_grows_with_the_editor_and_stays_on_the_screen(window, make_popup):
    popup, _ = make_popup(record("A", "x"))
    card = show(popup, window, top=50)
    area = window.screen().availableGeometry()
    before = popup.geometry()
    assert before.top() == card.top()
    popup.editor.category_buttons[1].click()
    QApplication.processEvents()
    assert popup.height() > before.height()
    assert popup.size() == popup.editor.size()
    assert area.contains(popup.geometry())
    assert popup.geometry().bottom() == area.bottom()
    assert popup.x() == before.x()


# Saving and deleting that failed (F18).


def test_popup_stays_open_after_saving_if_it_says_why_that_failed(window, make_popup):
    shown = record("A", "x")
    popup, events = make_popup(shown)
    show(popup, window)
    problem = popup.editor.problem
    # Like the controller, while saved is emitted.
    popup.saved.connect(lambda *values: popup.show_problem("title", "hint"))
    popup.editor.category_buttons[1].click()
    popup.editor.save_button.click()
    QApplication.processEvents()
    # The editor closed, but not the popup.
    assert events == [("saved", shown, "B", "", None, None)]
    assert popup.isVisible() and popup.isActiveWindow()
    assert problem.isVisible()
    assert problem.text() == "title\nhint"
    # It grew with the editor, and what was chosen stays for another try.
    assert popup.size() == popup.editor.size()
    assert popup.editor.choice == ["B", ""]
    # Cancelling still closes it at once.
    popup.editor.cancel_button.click()
    assert popup.isHidden()
    assert events[1:] == [("closed",)]


def test_popup_tries_again_with_its_record_as_it_is_then(window, make_popup):
    shown = record("A", "x")
    popup, events = make_popup(shown)
    show(popup, window)
    problem = popup.editor.problem
    # Whether it still said why when the next try came.
    said = []

    def fail_first(*values):
        said.append(problem.isVisible())
        if len(said) == 1:
            popup.show_problem("title", "hint")

    popup.saved.connect(fail_first)
    popup.editor.save_button.click()
    assert problem.isVisible()
    # The controller found it again, with another number.
    again = shown._replace(id=9)
    popup.record = again
    popup.editor.delete_button.click()
    # Asking is not trying again yet.
    assert problem.isVisible()
    popup.editor.save_button.click()
    assert said == [False, False]
    assert events == [
        ("saved", shown, "A", "x", None, None),
        ("delete", again),
        ("saved", again, "A", "x", None, None),
        ("closed",),
    ]
    assert popup.isHidden()


def test_problem_of_deleting_leaves_cancelling_as_it_is(window, make_popup):
    popup, events = make_popup()
    show(popup, window)
    popup.editor.delete_button.click()
    # Like the controller, after the question.
    popup.show_problem("title", "hint")
    assert popup.isVisible()
    assert popup.editor.problem.isVisible()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    assert popup.isHidden()
    assert events == [("delete", record()), ("closed",)]


def test_popup_stays_open_while_its_own_question_is_active(
    window, make_popup, monkeypatch
):
    popup, events = make_popup()
    show(popup, window)
    # Not on the card, so losing the activation would close it.
    on_title = window.geometry().topLeft() + QPoint(20, 20)
    monkeypatch.setattr(popup, "cursor_position", lambda: on_title)
    answered = []
    ask(popup, ClickFilter(popup), "title", "text", "delete", lambda: answered.append(1))
    QApplication.processEvents()
    (box,) = popup.findChildren(QMessageBox)
    assert box.isVisible()
    assert QApplication.activeWindow() is box
    assert popup.isVisible()
    assert events == []
    # Also while another window is active meanwhile.
    window.activateWindow()
    QApplication.processEvents()
    assert popup.isVisible()
    box.activateWindow()
    QApplication.processEvents()
    box.escapeButton().click()
    QApplication.processEvents()
    # It takes the keyboard back, which Windows does not give it after its
    # question.
    assert popup.isVisible() and popup.isActiveWindow()
    assert popup.isAncestorOf(QApplication.focusWidget())
    assert events == [] and answered == []
    # What the answer does can tell that it still has the keyboard, before it
    # is activated again.
    ask(
        popup,
        ClickFilter(popup),
        "title",
        "text",
        "delete",
        lambda: answered.append((popup.isActiveWindow(), popup.has_keyboard())),
    )
    QApplication.processEvents()
    (box,) = [box for box in popup.findChildren(QMessageBox) if box.isVisible()]
    (button,) = [button for button in box.buttons() if button is not box.escapeButton()]
    button.click()
    assert answered == [(False, True)]
    QApplication.processEvents()
    assert popup.isActiveWindow()
    # Afterwards, a click elsewhere closes it, like before.
    window.activateWindow()
    QApplication.processEvents()
    assert popup.isHidden()
    assert not popup.has_keyboard()
    assert events == [("closed",)]
