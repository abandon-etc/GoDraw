"""The floating window, the tray and the reminder in another language (F19)."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QSize
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel

from godraw.floating_window import PANEL_SIZE, FloatingWindow
from godraw.main_window import MainWindow
from godraw.reminder_window import ReminderWindow
from godraw.settings import Settings
from godraw.strings import LANGUAGES, STRINGS
from godraw.tray import Tray
from godraw.views import DEFAULT_GOAL_MINUTES, format_minutes

FIRST = LANGUAGES[0]
CHANGES = [(FIRST, "en"), (FIRST, "ja"), ("en", FIRST), ("ja", "en")]


@pytest.fixture
def make(app):
    """Make floating windows as the app does, and delete them afterwards."""
    windows = []

    def make():
        window = FloatingWindow()
        for row, key in enumerate(("picker.categories", "picker.steps")):
            window.panel.set_options(row, ["one", "two"])
        window.set_sizes(None, QSize(PANEL_SIZE))
        window.move(200, 200)
        window.show()
        windows.append(window)
        return window

    yield make
    for window in windows:
        window.close()
        window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def update():
    for _ in range(3):
        QApplication.processEvents()


def written(window):
    """Return every text of the window that only changes with the language,
    and where what is next to such a text is."""
    panel = window.panel
    # The controller writes these, whenever something changes.
    given = {
        panel.status,
        panel.auto_status,
        panel.timing_off,
        panel.week_count,
        panel.start_button,
    }
    update()
    labels = [label.text() for label in panel.findChildren(QLabel) if label not in given]
    buttons = [
        (button.text(), button.toolTip(), button.accessibleName())
        for button in panel.findChildren(QAbstractButton)
        if button not in given
    ]
    grips = [(grip.accessibleName(), grip.toolTip()) for grip in panel.grips.values()]
    menu = [action.text() for action in window.menu.actions()]
    places = [
        (widget.mapTo(window, QPoint()), widget.size())
        for widget in (panel.auto_time, panel.time, panel.today, panel.week)
    ]
    return labels, buttons, grips, menu, places


@pytest.mark.parametrize(("before", "after"), CHANGES)
def test_window_written_again_is_like_one_made_in_that_language(
    make, use_language, before, after
):
    use_language(before)
    window, old = make(), make()
    use_language(after)

    window.retranslate()

    assert written(window) == written(make())
    # Without it, all of this would be in the language of before.
    for mine, others in zip(written(window)[:4], written(old)[:4]):
        assert mine != others


def test_window_written_again_says_these_texts_in_english(make, use_language):
    window = make()
    panel = window.panel
    use_language("en")

    window.retranslate()

    labels, buttons, grips, menu, _ = written(window)
    for text in (
        "Automatic timing",
        "Manual timing",
        "Category",
        "Stage",
        f"Today · Goal {format_minutes(DEFAULT_GOAL_MINUTES * 60_000)}",
        "This week",
        "Recent records",
        "No records",
    ):
        assert labels.count(text) == 1, text
    assert panel.finish_button.text() == "Finish"
    assert panel.undo_button.text() == "Undo"
    named = {
        panel.auto_finish_button: "Finish",
        panel.auto_undo_button: "Undo",
        panel.auto_reset_button: "Reset",
        panel.reset_button: "Reset",
        panel.pin_button: "Collapse",
    }
    for button, name in named.items():
        assert (button.toolTip(), button.accessibleName()) == (name, name)
    assert grips[0] == ("Move “Automatic timing”", "Drag to move")
    assert [name for name, _ in grips] == [
        "Move “Automatic timing”",
        "Move “Manual timing”",
        "Move “Category and stage”",
        "Move “Today and this week”",
        "Move “Recent records”",
    ]
    assert [text.strip() for text in menu] == ["Settings...", "Hide mini window", "Exit"]


@pytest.mark.parametrize("pinned", [True, False])
def test_pin_says_what_it_does_now_and_stays_as_it_is(make, use_language, pinned):
    window = make()
    button = window.panel.pin_button
    window.panel.set_pinned(pinned)
    use_language("en")

    window.retranslate()

    name = "Collapse" if pinned else "Pin"
    assert (button.toolTip(), button.accessibleName()) == (name, name)
    assert button.isChecked() == pinned


def test_window_written_again_is_as_large_and_where_it_was(make, use_language):
    window = make()
    update()
    geometry = window.geometry()
    use_language("ja")

    window.retranslate()
    update()

    assert window.geometry() == geometry
    assert window.isVisible() and window.panel.isVisible()


def test_writing_a_window_again_twice_changes_nothing_more(make, use_language):
    window = make()
    use_language("en")
    window.retranslate()
    once = written(window)

    window.retranslate()

    assert written(window) == once


def test_menu_is_as_wide_as_its_texts_need_also_after_longer_ones(make, use_language):
    window = make()
    menu = window.menu

    def opened():
        menu.exec(QPoint(100, 100), animate=False)
        sizes = menu.view.width(), menu.width()
        menu.close()
        return sizes

    first = opened()
    use_language("ja")
    window.retranslate()
    longer = opened()
    assert longer[0] > first[0] and longer[1] > first[1]
    use_language(FIRST)

    window.retranslate()

    assert opened() == first
    use_language("en")
    window.retranslate()
    between = opened()
    assert first[0] < between[0] < longer[0]
    assert between[1] - between[0] == first[1] - first[0]


@pytest.fixture
def tray(app, make, tmp_path):
    settings = Settings(tmp_path / "settings.ini")
    main_window = MainWindow(settings, lambda limit: [])
    icon = Tray(make(), main_window, settings)
    yield icon
    icon.hide()
    main_window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def menu_of(tray):
    menu = tray.contextMenu()
    menu.aboutToShow.emit()
    return [action.text() for action in menu.actions()]


def test_tray_says_its_texts_in_the_language_of_the_texts(tray, use_language):
    before = menu_of(tray)
    assert before == [
        STRINGS[f"menu.{name}"] if "." not in name else STRINGS[name]
        for name in ("main_window", "hide", "timing.focus", "exit")
    ]
    tray.set_state(True, False)
    use_language("en")

    tray.retranslate()

    assert menu_of(tray) == ["Settings...", "Hide mini window", "Focus mode", "Exit"]
    assert tray.toolTip() == "GoDraw: timing automatically"


@pytest.mark.parametrize(
    ("state", "tooltip"),
    [
        ((False, False), "GoDraw"),
        ((True, False), "GoDraw: timing automatically"),
        ((False, True), "GoDraw: couldn't save"),
        ((True, True), "GoDraw: timing automatically, couldn't save"),
    ],
)
def test_tray_keeps_saying_what_happens_now(tray, use_language, state, tooltip):
    tray.set_state(*state)
    use_language("en")

    tray.retranslate()

    assert tray.toolTip() == tooltip


@pytest.fixture
def reminder(app):
    widget = ReminderWindow()
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_reminder_says_its_texts_in_the_language_of_the_texts(reminder, use_language):
    reminder.set_title("")
    reminder.set_minutes(5)
    use_language("en")

    reminder.retranslate()

    assert reminder.title.text() == "Time to draw!"
    assert reminder.text.text() == "No drawing for 5 min"
    assert reminder.button.text() == "Got it"


def test_reminder_keeps_the_title_of_the_user(reminder, use_language):
    reminder.set_title("mine")
    reminder.set_minutes(7)
    use_language("ja")

    reminder.retranslate()

    assert reminder.title.text() == "mine"
    assert "7" in reminder.text.text() and reminder.text.text() != "7"
    reminder.set_title("")
    assert reminder.title.text() == STRINGS["reminder.title"]


def test_reminder_that_never_said_how_long_still_says_nothing(reminder, use_language):
    use_language("en")

    reminder.retranslate()

    assert reminder.text.text() == ""
    assert reminder.title.text() == "Time to draw!"
