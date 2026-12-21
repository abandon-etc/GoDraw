import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from registry import FakeRegistry
from sessions import Clock

from godraw import strings
from godraw.autostart import RUN_KEY, Autostart
from godraw.backup import Backups
from godraw.main_window import MainWindow
from godraw.records import RecordStore
from godraw.session import Session
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.tray import Tray


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.ini")


@pytest.fixture
def main_window(app, settings):
    window = MainWindow(settings, lambda limit: [])
    yield window
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def tray(window, main_window, settings):
    # Nothing is shown offscreen, where there is no taskbar.
    tray = Tray(window, main_window, settings)
    yield tray
    tray.hide()


def texts(tray):
    """Open the menu, which updates it, and return its texts."""
    tray.contextMenu().popup(tray.contextMenu().pos())
    tray.contextMenu().close()
    return [action.text() for action in tray.contextMenu().actions()]


def test_tray_has_the_icon_and_name_of_the_app(tray, main_window):
    assert not tray.icon().isNull()
    assert tray.icon().cacheKey() == main_window.windowIcon().cacheKey()
    assert tray.toolTip() == STRINGS["app.name"]


def test_tooltip_shows_automatic_timing_and_failed_saves(tray):
    name, failed = STRINGS["app.name"], STRINGS["bar.save_failed"]
    auto = "自动计时中"
    expected = (
        ((False, False), name),
        ((True, False), f"{name}\uff1a{auto}"),
        ((True, True), f"{name}\uff1a{auto}\uff0c{failed}"),
        ((False, True), f"{name}\uff1a{failed}"),
        ((False, False), name),
    )
    for state, text in expected:
        tray.set_state(*state)
        assert tray.toolTip() == text


def test_menu_hides_and_shows_the_floating_window(tray, window, main_window):
    toggle = tray.contextMenu().actions()[1]
    geometry, window_id = window.geometry(), window.winId()
    for _ in range(2):
        assert texts(tray) == [
            STRINGS["menu.main_window"],
            STRINGS["menu.hide"],
            STRINGS["timing.focus"],
            STRINGS["menu.exit"],
        ]
        toggle.trigger()
        assert not window.isVisible()
        assert texts(tray)[1] == STRINGS["menu.show"]
        toggle.trigger()
        assert window.isVisible()
        assert window.geometry() == geometry
        # A new window would not be blurred.
        assert window.winId() == window_id
    assert not main_window.isVisible()


def test_menu_follows_the_window_if_it_is_hidden_elsewhere(tray, window):
    assert texts(tray)[1] == STRINGS["menu.hide"]
    window.hide()
    assert texts(tray)[1] == STRINGS["menu.show"]
    window.show()
    assert texts(tray)[1] == STRINGS["menu.hide"]


def test_menu_opens_the_main_window_or_exits(tray, window, main_window):
    requests = []
    window.exit_requested.connect(lambda: requests.append("exit"))
    open_action, _, _, exit_action = tray.contextMenu().actions()
    main_window.showMinimized()
    open_action.trigger()
    assert main_window.isVisible()
    assert not main_window.isMinimized()
    assert requests == []
    exit_action.trigger()
    assert requests == ["exit"]


def test_only_a_left_click_opens_the_main_window(tray, window, main_window):
    reasons = QSystemTrayIcon.ActivationReason
    # A right click opens the menu.
    for reason in (reasons.Context, reasons.MiddleClick, reasons.Unknown):
        tray.activated.emit(reason)
        assert not main_window.isVisible()
    main_window.showMinimized()
    tray.activated.emit(reasons.Trigger)
    assert main_window.isVisible()
    assert not main_window.isMinimized()
    assert window.isVisible()


def test_menu_turns_the_focus_mode_on_and_off(tray, window, main_window, settings):
    focus = tray.contextMenu().actions()[2]
    others = [a for a in tray.contextMenu().actions() if a is not focus]
    assert focus.isCheckable() and not any(a.isCheckable() for a in others)
    texts(tray)
    assert not focus.isChecked() and not settings.focus_mode
    before = settings.manual_timing, settings.automatic_timing, settings.remind_minutes
    changes = []
    settings.changed.connect(lambda: changes.append(settings.focus_mode))
    for expected in (True, False, True):
        # Like a click on it, which also changes the check mark.
        focus.trigger()
        assert focus.isChecked() == settings.focus_mode == expected
        # The page shows the same.
        assert main_window.timing.focus.isChecked() == expected
        texts(tray)
        assert focus.isChecked() == expected
    assert changes == [True, False, True]
    now = settings.manual_timing, settings.automatic_timing, settings.remind_minutes
    assert now == before
    # Nothing else happens.
    assert window.isVisible() and not main_window.isVisible()


def test_menu_shows_the_focus_mode_that_was_changed_elsewhere(tray, settings):
    focus = tray.contextMenu().actions()[2]
    changes = []
    settings.changed.connect(lambda: changes.append(settings.focus_mode))
    for expected in (True, False):
        settings.focus_mode = expected
        texts(tray)
        assert focus.isChecked() == expected
    # Opening the menu changes nothing.
    assert changes == [True, False]


# What it tells the user, which is not shown offscreen.


@pytest.fixture
def told(tray, monkeypatch):
    """The messages that it would show."""
    messages = []
    monkeypatch.setattr(tray, "showMessage", lambda *message: messages.append(message))
    return messages


@pytest.mark.parametrize(
    "language, text",
    [
        ("zh_CN", "有新版本 1.3.0，详情见“通用”页"),
        ("en", "Version 1.3.0 is available. See the General page"),
        ("ja", "新しいバージョン 1.3.0 があります。詳しくは「一般」ページをご覧ください"),
    ],
)
def test_newer_version_is_told_in_a_message(tray, told, use_language, language, text):
    use_language(language)
    tray.tell_update("1.3.0")
    assert told == [(STRINGS["app.name"], text, QSystemTrayIcon.MessageIcon.Information)]
    assert text == strings.load(language)["tray.update"].format(version="1.3.0")


def test_click_on_a_message_opens_the_page_that_says_more(
    app, window, settings, tmp_path
):
    # Both the newer version and a copy that failed are on that page.
    store = RecordStore(tmp_path / "records.db")
    main_window = MainWindow(
        settings,
        lambda limit: [],
        None,
        Autostart("GoDraw.exe", FakeRegistry({RUN_KEY: {}})),
        backups=Backups(Session(store, Clock()), settings, tmp_path),
    )
    tray = Tray(window, main_window, settings)
    try:
        assert not main_window.isVisible()
        assert main_window.pages.currentWidget() is main_window.records
        tray.messageClicked.emit()
        assert main_window.isVisible()
        assert main_window.pages.currentWidget() is main_window.general
        assert main_window.navigation.current == "general"
    finally:
        tray.hide()
        main_window.close()
        main_window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        store.close()


def test_click_on_a_message_opens_a_main_window_without_that_page(tray, main_window):
    main_window.showMinimized()
    tray.messageClicked.emit()
    assert main_window.isVisible() and not main_window.isMinimized()
    assert main_window.pages.currentWidget() is main_window.records
