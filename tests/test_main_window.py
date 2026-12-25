import ctypes
import time
from ctypes import wintypes
from types import SimpleNamespace

import pytest
from helpers import contrast, send_mouse
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QHideEvent, QImage, QPalette
from qframelesswindow.windows import WindowsWindowEffect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QLabel,
    QMenu,
    QMessageBox,
    QWidget,
)
from registry import REG_BINARY, REG_SZ, FakeRegistry
from shiboken6 import isValid
from sessions import Clock

import godraw.main_window
from fake_github import Fetch
from godraw import strings, updates
from godraw.controls import BlockCard, LookSlider, SettingBlock, Switch
from godraw.autostart import APPROVED_KEY, NAME, RUN_KEY, Autostart
from godraw.backup import Backups
from godraw.question import ask
from godraw.scrolling import ScrollBar
from godraw.general_page import GeneralPage
from godraw.main_window import MainWindow
from godraw.navigation import ITEM_SIDE
from godraw.records import Record, RecordStore, Source
from godraw.sections import HIDEABLE, SECTIONS, Sections
from godraw.session import Session
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.theme import BACKGROUND, look_events, use_dark
from godraw.updates import Updates

# Two of the same day, and one of another.
RECORDS = [
    Record(3, "c", Source.AUTO, "A", "x", "2026-12-03", 7_200_000, 7_500_000, 300_000),
    Record(2, "b", Source.MANUAL, "", "", "2026-12-03", 3_600_000, 3_660_000, 60_000),
    Record(1, "a", Source.MANUAL, "A", "", "2026-12-01", 0, 60_000, 1_000),
]
PAGES = ["records", "options", "timing", "floating", "texts", "general"]


@pytest.fixture
def settings(tmp_path):
    """With the look of Windows, which these tests are about. The own look
    is the one of settings that were never told another."""
    settings = Settings(tmp_path / "settings.ini")
    settings.style = "windows"
    return settings


def click(main_window, name):
    """Click the name of a page."""
    item = main_window.navigation.widget(name)
    QTest.mouseClick(item, Qt.MouseButton.LeftButton)


def select(main_window, name):
    """Click the name of a page, and wait until the indicator is there."""
    click(main_window, name)
    QTest.qWait(700)
    assert not main_window.navigation.indicator.isVisible()


@pytest.fixture
def registry():
    return FakeRegistry({RUN_KEY: {}})


@pytest.fixture
def backups(settings, tmp_path):
    """Copies of records in a new folder, which the app would be in."""
    store = RecordStore(tmp_path / "data" / "records.db")
    yield Backups(Session(store, Clock()), settings, tmp_path / "data")
    store.close()


@pytest.fixture
def uninstalls():
    """What the main window was told when the user uninstalled GoDraw."""
    return []


@pytest.fixture
def main_window(app, settings, registry, backups, uninstalls):
    autostart = Autostart("GoDraw.exe", registry)
    window = MainWindow(
        settings,
        lambda limit: RECORDS[:limit],
        None,
        autostart,
        backups=backups,
        uninstall=uninstalls.append,
    )
    yield window
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize(
    ("area", "size"),
    [
        (QRect(0, 0, 1920, 1032), QSize(1000, 680)),
        (QRect(0, 0, 1016, 719), QSize(1000, 680)),
        # A screen of 1920 x 1080 at 150 percent, with the taskbar.
        (QRect(0, 0, 1280, 672), QSize(1000, 672)),
        (QRect(100, 50, 900, 700), QSize(900, 680)),
    ],
)
def test_main_window_is_large_at_first_and_fits_on_the_screen(
    app, settings, monkeypatch, area, size
):
    monkeypatch.setattr(MainWindow, "available_area", lambda self: area)
    window = MainWindow(settings, lambda limit: [])
    try:
        assert window.size() == size
        window.open()
        QApplication.processEvents()
        assert window.size() == size
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_main_window_uses_what_is_free_of_its_screen(app, settings, main_window):
    class Screen:
        def geometry(self):
            return QRect(0, 0, 1280, 720)

        def availableGeometry(self):
            return QRect(0, 0, 1280, 672)

    # The screen of the tests is 800 wide.
    assert main_window.size() == QSize(800, 680)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MainWindow, "screen", lambda self: Screen())
        assert main_window.available_area() == QRect(0, 0, 1280, 672)
        window = MainWindow(settings, lambda limit: [])
    try:
        assert window.size() == QSize(1000, 672)
    finally:
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


LARGE = QRect(0, 0, 1920, 1032)


def made(settings):
    return MainWindow(settings, lambda limit: [])


def delete(window):
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize(
    ("area", "kept", "size"),
    [
        (LARGE, QSize(1400, 900), QSize(1400, 900)),
        (LARGE, QSize(700, 480), QSize(700, 480)),
        # Not larger than the screen that it is on now.
        (QRect(0, 0, 1280, 672), QSize(1400, 900), QSize(1280, 672)),
    ],
)
def test_main_window_has_the_size_that_was_kept(
    app, settings, monkeypatch, area, kept, size
):
    monkeypatch.setattr(MainWindow, "available_area", lambda self: area)
    settings.main_size = kept
    window = made(settings)
    try:
        assert window.size() == size
        window.open()
        QApplication.processEvents()
        assert window.size() == size
        window.close()
        # It was not changed, so the settings are not either.
        assert settings.main_size == kept
    finally:
        delete(window)


def test_closing_the_main_window_keeps_its_new_size(main_window, settings):
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    assert settings.main_size is None
    main_window.close()
    assert settings.main_size == QSize(740, 610)
    # Also the next one, and the one before.
    for size in (QSize(700, 600), QSize(740, 610), QSize(800, 680)):
        main_window.open()
        main_window.resize(size)
        QApplication.processEvents()
        main_window.close()
        assert settings.main_size == size


def test_size_that_was_not_changed_is_not_kept(main_window, settings):
    main_window.open()
    QApplication.processEvents()
    main_window.close()
    main_window.keep_size()
    assert settings.main_size is None
    assert not settings._file.contains("main_width")


def test_size_is_kept_without_closing_the_main_window(main_window, settings):
    # A window that was never shown has nothing to keep.
    main_window.keep_size()
    assert settings.main_size is None
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.keep_size()
    assert settings.main_size == QSize(740, 610)
    assert main_window.isVisible()


@pytest.mark.parametrize("state", ["showMaximized", "showMinimized"])
def test_size_of_a_maximized_or_minimized_window_is_the_one_to_restore(
    main_window, settings, state
):
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    getattr(main_window, state)()
    QApplication.processEvents()
    assert main_window.isMaximized() or main_window.isMinimized()
    main_window.keep_size()
    assert settings.main_size == QSize(740, 610)
    main_window.close()
    assert settings.main_size == QSize(740, 610)


@pytest.fixture
def restored(monkeypatch):
    """What Windows is asked about the window, and answers, in its pixels."""

    class Restored:
        asked = []
        size = (1500, 1240)

    def restored_size(window):
        Restored.asked.append(window)
        return Restored.size

    monkeypatch.setattr(godraw.main_window, "restored_size", restored_size)
    monkeypatch.setattr(
        godraw.main_window.QGuiApplication, "platformName", lambda: "windows"
    )
    monkeypatch.setattr(MainWindow, "devicePixelRatioF", lambda self: 2.0)
    return Restored


def test_size_of_a_maximized_window_is_the_one_that_windows_restores(
    main_window, settings, restored
):
    """Qt has a smaller one, because only the maximized window has a frame."""
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.keep_size()
    assert settings.main_size == QSize(740, 610)
    # Windows is only asked while the window is maximized.
    assert restored.asked == []
    main_window.showMaximized()
    QApplication.processEvents()
    assert main_window.isMaximized()
    main_window.keep_size()
    window = int(main_window.winId())
    assert restored.asked == [window]
    assert settings.main_size == QSize(750, 620)
    main_window.showNormal()
    QApplication.processEvents()
    main_window.keep_size()
    assert restored.asked == [window]
    assert settings.main_size == QSize(740, 610)


def test_closed_maximized_window_keeps_what_windows_restores(
    main_window, settings, restored, monkeypatch
):
    main_window.open()
    main_window.resize(740, 610)
    main_window.move(60, 50)
    QApplication.processEvents()
    # Qt takes the frame of the maximized window off the place to restore.
    monkeypatch.setattr(
        MainWindow, "frameGeometry", lambda self: self.geometry().adjusted(-7, -6, 7, 7)
    )
    main_window.showMaximized()
    QApplication.processEvents()
    window = int(main_window.winId())
    # Asked once, when the window was maximized.
    assert restored.asked == [window]
    # Windows has something else for a window that is hidden.
    restored.size = (3840, 2064)
    main_window.close()
    assert settings.main_size == QSize(750, 620)
    main_window.keep_size()
    assert settings.main_size == QSize(750, 620)
    # The next window of Windows is made with what the last one had, so that
    # restoring it gives that.
    made_with = []
    monkeypatch.setattr(main_window, "setGeometry", made_with.append)
    main_window.open()
    QApplication.processEvents()
    assert main_window.isMaximized()
    assert made_with == [QRect(60 - 7, 50 - 6, 750, 620)]
    assert int(main_window.winId()) != window
    main_window.keep_size()
    main_window.close()
    assert settings.main_size == QSize(750, 620)
    assert restored.asked == [window]


def test_window_that_is_maximized_again_has_its_new_size_to_restore(
    main_window, settings, restored
):
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.showMaximized()
    QApplication.processEvents()
    main_window.showNormal()
    QApplication.processEvents()
    main_window.resize(700, 500)
    QApplication.processEvents()
    restored.size = (1420, 1020)
    main_window.showMaximized()
    QApplication.processEvents()
    window = int(main_window.winId())
    assert restored.asked == [window, window]
    main_window.keep_size()
    assert settings.main_size == QSize(710, 510)


@pytest.mark.parametrize("leave", ["close", "hide", "keep_size"])
def test_size_to_restore_of_a_maximized_window_that_is_minimized_is_kept(
    main_window, settings, restored, leave
):
    """Windows has the size of the maximized window for it when it is hidden."""
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.showMaximized()
    QApplication.processEvents()
    main_window.showMinimized()
    QApplication.processEvents()
    assert main_window.isMaximized() and main_window.isMinimized()
    asked = list(restored.asked)
    assert len(asked) == 1
    restored.size = (3840, 2064)
    getattr(main_window, leave)()
    assert settings.main_size == QSize(750, 620)
    # Qt tells again that the window is hidden, when Windows has hidden or
    # deleted its window.
    for _ in range(2):
        QApplication.sendEvent(main_window, QHideEvent())
    main_window.keep_size()
    assert settings.main_size == QSize(750, 620)
    assert restored.asked == asked


def test_windows_is_not_asked_about_a_window_that_was_not_maximized(
    main_window, settings, restored
):
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.showMinimized()
    QApplication.processEvents()
    assert main_window.isMinimized()
    main_window.open()
    QApplication.processEvents()
    main_window.close()
    assert restored.asked == []
    assert settings.main_size == QSize(740, 610)


def test_size_of_qt_is_used_if_it_is_already_what_windows_has(
    main_window, settings, restored, monkeypatch
):
    """Then Qt has not taken a frame off the place either."""
    main_window.open()
    main_window.setGeometry(60, 50, 750, 620)
    QApplication.processEvents()
    monkeypatch.setattr(
        MainWindow, "frameGeometry", lambda self: self.geometry().adjusted(-7, -6, 7, 7)
    )
    main_window.showMaximized()
    QApplication.processEvents()
    assert restored.asked
    assert main_window.restored() == QRect(60, 50, 750, 620)


def test_hidden_window_that_is_not_maximized_is_where_qt_has_it(
    main_window, settings, restored
):
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.showMaximized()
    QApplication.processEvents()
    main_window.close()
    count = len(restored.asked)
    # Not what the maximized window had, which is only for restoring it.
    main_window.setWindowState(Qt.WindowState.WindowNoState)
    main_window.setGeometry(30, 20, 700, 500)
    assert main_window.restored() == QRect(30, 20, 700, 500)
    main_window.keep_size()
    assert settings.main_size == QSize(700, 500)
    assert len(restored.asked) == count


def test_maximized_window_that_windows_does_not_know_has_the_size_of_qt(
    main_window, settings, restored
):
    restored.size = None
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.showMaximized()
    QApplication.processEvents()
    main_window.close()
    assert restored.asked
    assert settings.main_size == QSize(740, 610)


def test_windows_is_only_asked_for_the_size_of_real_windows(
    main_window, settings, monkeypatch
):
    asked = []
    monkeypatch.setattr(godraw.main_window, "restored_size", asked.append)
    main_window.open()
    main_window.resize(740, 610)
    QApplication.processEvents()
    main_window.showMaximized()
    QApplication.processEvents()
    main_window.keep_size()
    main_window.close()
    assert asked == []
    assert settings.main_size == QSize(740, 610)


def test_size_of_a_smaller_screen_is_not_kept(app, settings, monkeypatch):
    settings.main_size = QSize(1400, 900)
    with monkeypatch.context() as patch:
        patch.setattr(MainWindow, "available_area", lambda self: QRect(0, 0, 1280, 672))
        window = made(settings)
    try:
        window.open()
        QApplication.processEvents()
        assert window.size() == QSize(1280, 672)
        window.close()
        assert settings.main_size == QSize(1400, 900)
        # Unless the user changed it there.
        window.open()
        window.resize(760, 600)
        QApplication.processEvents()
        window.close()
        assert settings.main_size == QSize(760, 600)
    finally:
        delete(window)


@pytest.mark.parametrize("kept", [QSize(1400, 900), None])
@pytest.mark.parametrize(
    ("area", "narrow", "low"),
    [
        (QRect(0, 0, 500, 400), True, False),
        (QRect(0, 0, 1280, 240), False, True),
        (QRect(0, 0, 500, 240), True, True),
    ],
)
def test_size_on_a_screen_that_is_too_small_for_the_window_is_not_kept(
    app, settings, monkeypatch, area, narrow, low, kept
):
    if kept:
        settings.main_size = kept
    with monkeypatch.context() as patch:
        patch.setattr(MainWindow, "available_area", lambda self: area)
        window = made(settings)
    try:
        window.open()
        QApplication.processEvents()
        fits = (kept or QSize(1000, 680)).boundedTo(area.size())
        # The window can not be as small as what fits there.
        least = window.minimumSize()
        assert least.width() > fits.width() if narrow else least.width() < fits.width()
        assert least.height() > fits.height() if low else least.height() < fits.height()
        assert window.size() == fits.expandedTo(least)
        window.keep_size()
        assert settings.main_size == kept
        window.showMaximized()
        QApplication.processEvents()
        window.close()
        assert settings.main_size == kept
        # Unless the user changed it there.
        window.open()
        window.showNormal()
        larger = fits.expandedTo(least) + QSize(20, 30)
        window.resize(larger)
        QApplication.processEvents()
        window.close()
        assert settings.main_size == larger
        # Also back to the least that it can have.
        window.open()
        window.resize(least)
        QApplication.processEvents()
        window.close()
        assert settings.main_size == least
    finally:
        delete(window)


def test_floating_page_shows_and_changes_the_settings(app, settings):
    settings.transparency = 30
    settings.blur = True
    window = MainWindow(settings, lambda limit: [])
    page = window.floating
    assert page.transparency.value() == 30
    assert (page.transparency.minimum(), page.transparency.maximum()) == (0, 100)
    assert page.percent.text() == "30%"
    assert page.blur.isChecked()
    assert page.blur.label.text() == STRINGS["settings.on"]

    page.transparency.setValue(90)
    assert settings.transparency == 90
    assert page.percent.text() == "90%"
    page.blur.setChecked(False)
    assert settings.blur is False
    assert page.blur.label.text() == STRINGS["settings.off"]
    window.deleteLater()


def test_floating_page_follows_settings_that_are_changed_elsewhere(app, settings):
    window = made(settings)
    page = window.floating
    try:
        changes = []
        settings.changed.connect(lambda: changes.append(None))
        places = []
        for value, blur in ((20, True), (90, True), (90, False), (0, False)):
            settings.transparency = value
            settings.blur = blur
            assert (page.transparency.value(), page.blur.isChecked()) == (value, blur)
            assert page.percent.text() == f"{value}%"
            name = "settings.on" if blur else "settings.off"
            assert page.blur.label.text() == STRINGS[name]
            places.append(page.transparency.knobRect().x())
        # The knob of the slider is where its value is.
        assert places[0] < places[1] == places[2] > places[3]
        # Showing them does not save them again.
        assert len(changes) == 8
        # The user still changes them here.
        page.transparency.setValue(35)
        page.blur.setChecked(True)
        assert (settings.transparency, settings.blur) == (35, True)
        assert len(changes) == 10
    finally:
        delete(window)


def test_floating_page_follows_what_the_file_changed_when_the_window_closes(
    app, tmp_path
):
    path = tmp_path / "settings.ini"
    path.write_text("[General]\ntransparency=30\nblur=false\n")
    settings = Settings(path)
    window = made(settings)
    page = window.floating
    try:
        window.open()
        assert (page.transparency.value(), page.blur.isChecked()) == (30, False)
        window.resize(window.size() + QSize(20, 30))
        QApplication.processEvents()
        # For example, the user changes it by hand, or an old copy is restored.
        path.write_text("[General]\ntransparency=55\nblur=true\n")
        window.close()
        assert (settings.transparency, settings.blur) == (55, True)
        # Already while it is hidden.
        assert (page.transparency.value(), page.blur.isChecked()) == (55, True)
        assert page.percent.text() == "55%"
        assert page.blur.label.text() == STRINGS["settings.on"]
    finally:
        delete(window)


def test_floating_page_has_a_switch_for_expanding_by_hovering(main_window, settings):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    switch = page.hover_expand
    # It is on unless the user turned it off.
    assert settings.hover_expand and switch.isChecked()
    assert switch.label.text() == STRINGS["settings.on"]
    assert switch.indicator.accessibleName() == STRINGS["settings.hover_expand"]
    texts = [label.text() for label in page.findChildren(QLabel) if label.isVisible()]
    assert STRINGS["settings.hover_expand"] in texts
    assert STRINGS["settings.hover_expand"] == "悬停展开"
    # Nothing explains it.
    assert not switch.parentWidget().contentLabel.isVisible()
    # Just below the one of the blur.
    card, above = switch.parentWidget(), page.blur.parentWidget()
    assert isinstance(card, SettingBlock)
    assert card.y() - (above.y() + above.height()) == 4
    assert card.size() == above.size()
    # The user changes it here, and it is kept at once.
    changes = []
    settings.changed.connect(lambda: changes.append(settings.hover_expand))
    switch.indicator.click()
    assert changes == [False]
    assert switch.label.text() == STRINGS["settings.off"]
    # Changed elsewhere, it is shown, and not saved again.
    settings.hover_expand = True
    assert switch.isChecked() and changes == [False, True]
    assert switch.label.text() == STRINGS["settings.on"]


def test_floating_page_shows_that_hovering_was_turned_off_before(app, settings):
    settings.hover_expand = False
    changes = []
    settings.changed.connect(lambda: changes.append(True))
    window = MainWindow(settings, lambda limit: [])
    try:
        switch = window.floating.hover_expand
        assert not switch.isChecked()
        assert switch.label.text() == STRINGS["settings.off"]
        window.show()
        click(window, "floating")
        QApplication.processEvents()
        assert not switch.isChecked()
        # Showing it changed nothing.
        assert changes == [] and not settings.hover_expand
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


TOP_WHEN_DRAWING = [0x53ea, 0x5728, 0x7528, 0x7ed8, 0x753b, 0x8f6f, 0x4ef6, 0x65f6, 0x7f6e, 0x9876]


def test_floating_page_has_a_switch_for_staying_on_top_only_while_drawing(
    main_window, settings
):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    switch = page.top_when_drawing
    # It is off unless the user turned it on.
    assert not settings.top_when_drawing and not switch.isChecked()
    assert switch.label.text() == STRINGS["settings.off"]
    name = STRINGS["settings.top_when_drawing"]
    assert switch.indicator.accessibleName() == name
    texts = [label.text() for label in page.findChildren(QLabel) if label.isVisible()]
    assert name in texts
    assert name == "".join(map(chr, TOP_WHEN_DRAWING))
    # Nothing explains it.
    assert not switch.parentWidget().contentLabel.isVisible()
    # The last card, just below the one for hovering.
    card, above = switch.parentWidget(), page.hover_expand.parentWidget()
    assert isinstance(card, SettingBlock)
    assert card.y() - (above.y() + above.height()) == 4
    assert card.size() == above.size()
    place = QRect(page.sections.mapTo(page, QPoint()), page.sections.size())
    assert place.top() > card.mapTo(page, QPoint()).y() + card.height()
    # The user changes it here, and it is kept at once.
    changes = []
    settings.changed.connect(lambda: changes.append(settings.top_when_drawing))
    switch.indicator.click()
    assert changes == [True]
    assert switch.label.text() == STRINGS["settings.on"]
    # Changed elsewhere, it is shown, and not saved again.
    settings.top_when_drawing = False
    assert not switch.isChecked() and changes == [True, False]
    assert switch.label.text() == STRINGS["settings.off"]


def test_floating_page_shows_that_it_only_stays_on_top_while_drawing(app, settings):
    settings.top_when_drawing = True
    changes = []
    settings.changed.connect(lambda: changes.append(True))
    window = MainWindow(settings, lambda limit: [])
    try:
        switch = window.floating.top_when_drawing
        assert switch.isChecked()
        assert switch.label.text() == STRINGS["settings.on"]
        window.show()
        click(window, "floating")
        QApplication.processEvents()
        assert switch.isChecked()
        # Showing it changed nothing.
        assert changes == [] and settings.top_when_drawing
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def listed(page):
    """Return the names of the sections from the top, and which are shown."""
    QApplication.processEvents()
    rows = sorted(page.sections.rows.values(), key=lambda row: row.y())
    assert all(row.isVisible() for row in rows)
    shown = {row.name for row in rows if row.switch and row.switch.isChecked()}
    return tuple(row.name for row in rows), shown


def test_floating_page_lists_the_sections_of_the_panel(main_window, settings):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    assert STRINGS["sections.title"] == "小窗板块"
    texts = [label.text() for label in page.findChildren(QLabel) if label.isVisible()]
    assert STRINGS["sections.title"] in texts
    # The keys are only in the hint of each handle.
    assert not any("Alt+Shift" in text for text in texts)
    assert "Alt+Shift" in STRINGS["sections.move_hint"]
    assert listed(page) == (SECTIONS, set(HIDEABLE))
    # Below the cards, and as wide as them.
    card = page.hover_expand.parentWidget()
    place = QRect(page.sections.mapTo(page, QPoint()), page.sections.size())
    assert place.top() > card.mapTo(page, QPoint()).y() + card.height()
    assert place.width() == card.width()


def test_row_dragged_on_the_page_is_kept_when_it_is_dropped(main_window, settings):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    assert listed(page) == (SECTIONS, set(HIDEABLE))
    changes = []
    settings.changed.connect(lambda: changes.append(settings.sections))
    rows = page.sections.rows
    row, first = rows["records"], rows["auto"]
    target = first.mapToGlobal(first.rect().center()) - QPoint(0, 1)
    send_mouse(row, QEvent.Type.MouseButtonPress, row.mapToGlobal(row.rect().center()))
    send_mouse(row, QEvent.Type.MouseMove, target)
    QApplication.processEvents()
    # Only marked, in the color of the system.
    mark = page.sections.drop_mark
    assert mark.isVisible() and mark.geometry() == first.geometry()
    assert mark.color == QApplication.palette().color(QPalette.ColorRole.Accent)
    assert settings.sections == Sections() and changes == []
    assert listed(page) == (SECTIONS, set(HIDEABLE))
    send_mouse(row, QEvent.Type.MouseButtonRelease, target)
    moved = ("records", "auto", "manual", "picker", "totals")
    assert settings.sections == Sections(moved)
    assert changes == [Sections(moved)]
    assert listed(page) == (moved, set(HIDEABLE))
    assert not mark.isVisible()


def test_leaving_the_page_ends_the_drag_of_a_row(main_window, settings):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    rows = page.sections.rows
    row, first = rows["records"], rows["auto"]
    target = first.mapToGlobal(first.rect().center())
    send_mouse(row, QEvent.Type.MouseButtonPress, row.mapToGlobal(row.rect().center()))
    send_mouse(row, QEvent.Type.MouseMove, target)
    assert page.sections.drop_mark.isVisible()
    assert row.graphicsEffect() is not None
    # With the keyboard, for example.
    main_window.pages.setCurrentWidget(main_window.options)
    QApplication.processEvents()
    assert not page.sections.drop_mark.isVisible()
    assert row.graphicsEffect() is None
    send_mouse(row, QEvent.Type.MouseButtonRelease, target)
    assert settings.sections == Sections()


def test_floating_page_starts_with_the_sections_that_were_chosen(app, settings):
    chosen = Sections(tuple(reversed(SECTIONS)), frozenset({"totals"}))
    settings.sections = chosen
    window = MainWindow(settings, lambda limit: [])
    window.show()
    click(window, "floating")
    assert window.floating.sections.sections() == chosen
    assert listed(window.floating) == (chosen.order, {"picker", "records"})
    window.close()
    window.deleteLater()


def test_sections_are_kept_as_soon_as_they_are_arranged_on_the_page(
    main_window, settings, tmp_path
):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    changes = []
    settings.changed.connect(lambda: changes.append(settings.sections))
    keys = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier
    grip = page.sections.rows["records"].grip
    grip.setFocus()
    QTest.keyClick(grip, Qt.Key.Key_Up, keys)
    moved = ("auto", "manual", "picker", "records", "totals")
    assert settings.sections == Sections(moved)
    page.sections.rows["picker"].switch.indicator.click()
    assert settings.sections == Sections(moved, frozenset({"picker"}))
    assert changes == [Sections(moved), Sections(moved, frozenset({"picker"}))]
    assert listed(page) == (moved, {"totals", "records"})
    # It still has the focus, so the row can be moved on.
    assert QApplication.focusWidget() is grip
    # Written, so another start has them.
    settings.save()
    again = Settings(tmp_path / "settings.ini")
    assert again.sections == Sections(moved, frozenset({"picker"}))


def test_floating_page_follows_sections_that_are_arranged_elsewhere(main_window, settings):
    main_window.show()
    click(main_window, "floating")
    page = main_window.floating
    reported = []
    page.sections.changed.connect(reported.append)
    # For example by dragging them in the panel.
    chosen = Sections(tuple(reversed(SECTIONS)), frozenset({"records"}))
    settings.sections = chosen
    assert listed(page) == (chosen.order, {"picker", "totals"})
    # Not a change of the user, which would be saved again.
    assert reported == []
    assert settings.sections == chosen


def test_switches_of_the_sections_follow_the_system_accent(main_window, set_accent):
    rows = main_window.floating.sections.rows.values()
    switches = [row.switch for row in rows if row.switch]
    assert len(switches) == 3
    for name in ("#c04060", "#40a060"):
        set_accent(name)
        for switch in switches:
            assert switch.indicator.lightCheckedColor.name() == name
            assert switch.indicator.darkCheckedColor.name() == name


@pytest.mark.parametrize("visible", [False, True])
def test_window_follows_the_system_accent(main_window, set_accent, visible):
    main_window.setVisible(visible)
    page = main_window.floating
    # The page that is shown first.
    item = main_window.navigation.widget("records")
    for name in ("#c04060", "#40a060"):
        set_accent(name)
        assert page.transparency.lightGrooveColor.name() == name
        assert page.transparency.darkGrooveColor.name() == name
        assert page.blur.indicator.lightCheckedColor.name() == name
        assert page.blur.indicator.darkCheckedColor.name() == name
        assert page.hover_expand.indicator.lightCheckedColor.name() == name
        assert page.hover_expand.indicator.darkCheckedColor.name() == name
        assert page.top_when_drawing.indicator.lightCheckedColor.name() == name
        assert page.top_when_drawing.indicator.darkCheckedColor.name() == name
        timing = main_window.timing
        switches = timing.manual, timing.automatic, timing.follow, timing.focus
        switches += (timing.centered,)
        others = main_window.texts.random, main_window.general.autostart
        for switch in (*switches, *others):
            assert switch.indicator.lightCheckedColor.name() == name
            assert switch.indicator.darkCheckedColor.name() == name
        # In the middle of the indicator.
        assert item.grab().toImage().pixelColor(1, 18).name() == name


def test_accent_is_also_used_without_changing_it(main_window):
    accent = QApplication.palette().color(QPalette.ColorRole.Accent)
    assert main_window.floating.transparency.darkGrooveColor == accent
    assert main_window.floating.blur.indicator.darkCheckedColor == accent
    assert main_window.floating.hover_expand.indicator.darkCheckedColor == accent
    assert main_window.floating.sections.drop_mark.color == accent
    item = main_window.navigation.widget("records")
    assert item.grab().toImage().pixelColor(1, 18) == accent


# The theme changes after the window has been created.
@pytest.mark.parametrize("name", PAGES)
def test_background_is_the_same_everywhere_and_follows_the_theme(
    main_window, dark, name
):
    main_window.pages.setCurrentWidget(getattr(main_window, name))
    image = main_window.grab().toImage()
    right, bottom = image.width() - 10, image.height() - 10
    points = {"corner": (2, 2), "navigation": (30, bottom), "page": (right, bottom)}
    colors = {name: image.pixelColor(*point) for name, point in points.items()}
    assert colors == dict.fromkeys(points, BACKGROUND[dark])


def test_window_is_redrawn_if_the_theme_changes(main_window):
    painted = []

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                painted.append((watched, event.rect()))
            return False

    main_window.show()
    # The icon of the selected page moves for a moment.
    QTest.qWait(300)
    event_filter = Filter()
    main_window.installEventFilter(event_filter)
    QApplication.processEvents()
    assert painted == []
    look_events.dark_changed.emit()
    QApplication.processEvents()
    # All of it, once: also the buttons at the top, in their new colors.
    assert painted == [(main_window, main_window.rect())]


BAR = QSize(3 * 46, 32)


def test_main_window_has_no_title_bar_of_windows(main_window):
    assert main_window.windowFlags() & Qt.WindowType.FramelessWindowHint
    # The taskbar still has these.
    assert main_window.windowTitle() == STRINGS["app.name"]
    assert not main_window.windowIcon().isNull()


@pytest.fixture
def frames(main_window, monkeypatch):
    """What Windows was asked to give the window that has no title bar."""
    calls = []
    effect = main_window.windowEffect
    monkeypatch.setattr(
        effect, "addWindowAnimation", lambda window: calls.append(("styles", window))
    )
    monkeypatch.setattr(
        effect, "addShadowEffect", lambda window: calls.append(("shadow", window))
    )
    monkeypatch.setattr(
        godraw.main_window.QGuiApplication, "platformName", lambda: "windows"
    )
    return calls


def test_window_of_windows_gets_its_frame_when_it_is_shown(main_window, frames):
    assert frames == []
    main_window.open()
    QApplication.processEvents()
    first = int(main_window.winId())
    assert frames == [("styles", first), ("shadow", first)]
    # Closing deletes the window of Windows, so the next one needs them too.
    main_window.close()
    assert len(frames) == 2
    main_window.open()
    QApplication.processEvents()
    second = int(main_window.winId())
    assert second != first
    assert frames[2:] == [("styles", second), ("shadow", second)]


def test_frame_is_only_asked_of_real_windows(app, settings, monkeypatch):
    calls = []
    for name in ("addWindowAnimation", "addShadowEffect"):
        monkeypatch.setattr(
            WindowsWindowEffect, name, lambda *args, name=name: calls.append(name)
        )
    window = made(settings)
    try:
        window.open()
        QApplication.processEvents()
        window.close()
        assert calls == []
        # Not before the window is shown either.
        monkeypatch.setattr(
            godraw.main_window.QGuiApplication, "platformName", lambda: "windows"
        )
        other = made(settings)
        assert calls == []
        other.deleteLater()
    finally:
        delete(window)


def test_buttons_of_the_window_are_in_its_corner(main_window):
    main_window.open()
    QApplication.processEvents()
    bar = main_window.titleBar
    buttons = [bar.minBtn, bar.maxBtn, bar.closeBtn]
    for width in (main_window.width(), 700, 760):
        main_window.resize(width, 600)
        QApplication.processEvents()
        assert bar.geometry() == QRect(QPoint(width - BAR.width(), 0), BAR)
        corners = [button.mapTo(main_window, QPoint(0, 0)) for button in buttons]
        assert corners == [QPoint(width - 138 + 46 * index, 0) for index in range(3)]
        assert all(button.size() == QSize(46, 32) for button in buttons)
    # The pages are below their row, down to the bottom of the window.
    assert main_window.pages.geometry().top() == BAR.height()
    for widget in (main_window.navigation, main_window.pages):
        assert widget.geometry().bottom() == main_window.height() - 1
    for button in buttons:
        point = button.mapTo(main_window, button.rect().center())
        assert main_window.childAt(point) is button


def test_logo_is_in_the_corner_above_the_navigation(main_window):
    main_window.open()
    QApplication.processEvents()
    logo = main_window.logo
    # Twice as large as the icon that Windows had in its title bar.
    assert logo.mapTo(main_window, QPoint(0, 0)) == QPoint(16, 16)
    assert logo.size() == QSize(32, 32)
    assert logo.image == QImage(godraw.main_window.LOGO)
    assert not logo.image.isNull()
    picture = main_window.grab().toImage()
    assert picture.pixelColor(32, 32) != BACKGROUND[False]
    assert picture.pixelColor(22, 16) != BACKGROUND[False]
    # Its corners are round.
    for corner in ((16, 16), (47, 16), (16, 47), (47, 47)):
        assert picture.pixelColor(*corner) == BACKGROUND[False]
    # The navigation starts below it, at the left edge as before.
    navigation = main_window.navigation.geometry()
    assert navigation.topLeft() == QPoint(0, 56)
    assert navigation.width() == 140
    assert main_window.pages.geometry().left() == 140
    for width in (700, 900):
        main_window.resize(width, 600)
        QApplication.processEvents()
        assert logo.mapTo(main_window, QPoint(0, 0)) == QPoint(16, 16)
        assert main_window.navigation.geometry() == QRect(0, 56, 140, 600 - 56)
        assert main_window.pages.geometry() == QRect(140, 32, width - 140, 600 - 32)


def test_logo_is_not_reached_with_the_tab_key(main_window):
    assert main_window.logo.focusPolicy() == Qt.FocusPolicy.NoFocus


def columns(page):
    """Return the columns of a page that hold its content, from the top."""
    found = [
        widget
        for widget in page.findChildren(QWidget)
        if widget.maximumWidth() == 1000 and widget.isVisible()
    ]
    return sorted(found, key=lambda column: column.mapTo(page, QPoint(0, 0)).y())


def test_content_of_every_page_starts_just_below_the_buttons(main_window):
    main_window.open()
    main_window.resize(900, 600)
    QApplication.processEvents()
    for name in PAGES:
        click(main_window, name)
        QApplication.processEvents()
        page = main_window.pages.currentWidget()
        first = columns(page)[0]
        # 8 below the row of the buttons, and 24 from the navigation.
        assert first.mapTo(main_window, QPoint(0, 0)) == QPoint(140 + 24, 32 + 8), name
        assert first.width() == 900 - 140 - 2 * 24, name


def test_buttons_of_the_window_are_not_reached_with_the_tab_key(main_window):
    bar = main_window.titleBar
    for button in (bar.minBtn, bar.maxBtn, bar.closeBtn):
        assert button.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_buttons_of_the_window_minimize_maximize_and_close_it(
    main_window, monkeypatch
):
    # The title bar would ask Windows itself, also for what is not a window
    # of Windows.
    asked = []
    monkeypatch.setattr("qframelesswindow.titlebar.toggleMaxState", asked.append)
    main_window.open()
    QApplication.processEvents()
    bar = main_window.titleBar
    size = main_window.size()
    QTest.mouseClick(bar.maxBtn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert main_window.isMaximized()
    QTest.mouseClick(bar.maxBtn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not main_window.isMaximized()
    assert main_window.size() == size
    QTest.mouseClick(bar.minBtn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert main_window.isMinimized()
    main_window.open()
    QApplication.processEvents()
    assert not main_window.isMinimized()
    QTest.mouseClick(bar.closeBtn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert main_window.isHidden()
    assert asked == []


def test_buttons_of_the_window_have_the_colors_of_the_theme(main_window, dark):
    main_window.open()
    QApplication.processEvents()
    bar = main_window.titleBar
    try:
        for now in (dark, not dark, dark):
            use_dark(now)
            QApplication.processEvents()
            text = QColor("white" if now else "black")
            for button in (bar.minBtn, bar.maxBtn, bar.closeBtn):
                assert button.getNormalColor() == text
                assert button.getNormalBackgroundColor().alpha() == 0
                assert contrast(text, BACKGROUND[now]) > 4.5
            for button in (bar.minBtn, bar.maxBtn):
                assert button.getHoverColor() == text
                assert button.getHoverBackgroundColor() == QColor(
                    *([255] * 3 if now else [0] * 3), 26
                )
            # The one of Windows is red below a white cross.
            assert bar.closeBtn.getHoverColor() == QColor("white")
            assert bar.closeBtn.getHoverBackgroundColor().red() > 190
            assert bar.closeBtn.getHoverBackgroundColor().green() < 50
    finally:
        use_dark(False)


HIT_CLIENT, HIT_CAPTION, HIT_MAXIMIZE = 1, 2, 9
HIT_LEFT, HIT_RIGHT, HIT_TOP, HIT_TOP_LEFT, HIT_TOP_RIGHT = range(10, 15)
HIT_BOTTOM, HIT_BOTTOM_LEFT, HIT_BOTTOM_RIGHT = range(15, 18)


@pytest.mark.parametrize(
    ("point", "found"),
    [
        # The edges are 5 wide.
        ((0, 0), HIT_TOP_LEFT),
        ((4, 4), HIT_TOP_LEFT),
        ((5, 4), HIT_TOP),
        ((4, 5), HIT_LEFT),
        ((500, 0), HIT_TOP),
        ((894, 4), HIT_TOP),
        ((895, 4), HIT_TOP_RIGHT),
        ((899, 0), HIT_TOP_RIGHT),
        ((895, 5), HIT_RIGHT),
        ((899, 300), HIT_RIGHT),
        ((0, 300), HIT_LEFT),
        ((4, 594), HIT_LEFT),
        ((4, 595), HIT_BOTTOM_LEFT),
        ((0, 599), HIT_BOTTOM_LEFT),
        ((5, 595), HIT_BOTTOM),
        ((500, 599), HIT_BOTTOM),
        ((895, 595), HIT_BOTTOM_RIGHT),
        ((899, 599), HIT_BOTTOM_RIGHT),
        ((894, 595), HIT_BOTTOM),
        ((895, 594), HIT_RIGHT),
        # Left of the buttons, the row of them is the title bar for Windows.
        ((5, 5), HIT_CAPTION),
        ((500, 5), HIT_CAPTION),
        ((500, 31), HIT_CAPTION),
        ((5, 31), HIT_CAPTION),
        ((761, 5), HIT_CAPTION),
        ((761, 31), HIT_CAPTION),
        ((761.9, 31.9), HIT_CAPTION),
        # The buttons, and what is below their row, belong to the window.
        ((762, 5), HIT_CLIENT),
        ((762, 31), HIT_CLIENT),
        ((807, 16), HIT_CLIENT),
        ((807.9, 16), HIT_CLIENT),
        ((854, 5), HIT_CLIENT),
        ((854, 31), HIT_CLIENT),
        ((894, 5), HIT_CLIENT),
        # Except the one in the middle, which Windows knows as the button
        # that maximizes, so that it offers its layouts there.
        ((808, 5), HIT_MAXIMIZE),
        ((808, 31), HIT_MAXIMIZE),
        ((830, 16), HIT_MAXIMIZE),
        ((853, 5), HIT_MAXIMIZE),
        ((853.9, 31.9), HIT_MAXIMIZE),
        ((808, 32), HIT_CLIENT),
        ((830, 4), HIT_TOP),
        ((5, 32), HIT_CLIENT),
        ((500, 32), HIT_CLIENT),
        ((761, 32), HIT_CLIENT),
        ((450, 300), HIT_CLIENT),
        ((894, 594), HIT_CLIENT),
        ((5, 594), HIT_CLIENT),
    ],
)
def test_windows_finds_the_edges_and_the_title_bar(main_window, point, found):
    main_window.open()
    main_window.resize(900, 600)
    QApplication.processEvents()
    assert main_window.hit(*point) == found


@pytest.mark.parametrize(
    ("point", "found"),
    [
        ((0, 0), HIT_CAPTION),
        ((500, 0), HIT_CAPTION),
        ((0, 31), HIT_CAPTION),
        ((-139, 31), HIT_CAPTION),
        # The buttons reach the corner of the screen.
        ((-138, 0), HIT_CLIENT),
        ((-93, 0), HIT_CLIENT),
        ((-92, 0), HIT_MAXIMIZE),
        ((-47, 31), HIT_MAXIMIZE),
        ((-46, 0), HIT_CLIENT),
        ((-70, 32), HIT_CLIENT),
        ((-1, 0), HIT_CLIENT),
        ((-1, 31), HIT_CLIENT),
        ((0, 32), HIT_CLIENT),
        ((0, 300), HIT_CLIENT),
        ((-1, 300), HIT_CLIENT),
        ((0, -1), HIT_CLIENT),
        ((500, -1), HIT_CLIENT),
        ((-1, -1), HIT_CLIENT),
    ],
)
def test_maximized_window_has_no_edges_for_windows(main_window, point, found):
    main_window.open()
    main_window.showMaximized()
    QApplication.processEvents()
    assert main_window.isMaximized()
    x, y = point
    # From the right and the bottom, where it is negative.
    x += main_window.width() if x < 0 else 0
    y += main_window.height() if y < 0 else 0
    assert main_window.hit(x, y) == found


def question(message, x=0, y=0, found=0):
    asked = wintypes.MSG()
    asked.message = message
    asked.wParam = found
    asked.lParam = (y & 0xFFFF) << 16 | (x & 0xFFFF)
    return ctypes.addressof(asked), asked


@pytest.mark.parametrize("ratio", [1.0, 1.5, 2.0])
def test_window_answers_windows_in_its_own_units(main_window, monkeypatch, ratio):
    """Windows asks in pixels of the screen, which can be smaller."""
    main_window.open()
    main_window.resize(900, 600)
    QApplication.processEvents()
    monkeypatch.setattr(MainWindow, "devicePixelRatioF", lambda self: ratio)
    kind = b"windows_generic_MSG"
    for point, found in (
        ((2, 2), HIT_TOP_LEFT),
        ((450, 2), HIT_TOP),
        ((450, 16), HIT_CAPTION),
        ((761, 31), HIT_CAPTION),
        ((762, 31), HIT_CLIENT),
        ((830, 16), HIT_MAXIMIZE),
        ((880, 16), HIT_CLIENT),
        ((450, 33), HIT_CLIENT),
        ((897, 300), HIT_RIGHT),
        ((450, 597), HIT_BOTTOM),
    ):
        # No window of Windows: the point is taken as one of the window.
        scaled = [round(value * ratio) for value in point]
        address, alive = question(0x84, *scaled)
        assert main_window.nativeEvent(kind, address) == (True, found), point
        assert alive.message == 0x84


def test_window_leaves_the_other_questions_of_windows(main_window, monkeypatch):
    main_window.open()
    QApplication.processEvents()
    kind = b"windows_generic_MSG"
    for message in (0, 0x85, 0x200):
        address, alive = question(message, 450, 16)
        assert tuple(main_window.nativeEvent(kind, address)) == (False, 0)
        assert alive.message == message
    # FramelessWindow answers them, for example how much of the window is its
    # own. It is not asked about a point.
    passed = []

    def answer(self, kind, message):
        passed.append((kind, message))
        return True, 77

    monkeypatch.setattr(godraw.main_window.FramelessWindow, "nativeEvent", answer)
    address, alive = question(0x83)
    assert tuple(main_window.nativeEvent(kind, address)) == (True, 77)
    assert passed == [(kind, address)]
    address, alive = question(0x84, 450, 16)
    assert tuple(main_window.nativeEvent(kind, address)) == (True, HIT_CAPTION)
    assert len(passed) == 1
    assert alive.message == 0x84


def test_records_are_shown_first_and_pages_can_be_changed(main_window):
    navigation = main_window.navigation
    pages = {
        "records": main_window.records,
        "options": main_window.options,
        "timing": main_window.timing,
        "floating": main_window.floating,
        "texts": main_window.texts,
        "general": main_window.general,
    }
    assert list(navigation.items) == list(pages) == PAGES
    assert isinstance(main_window.general, GeneralPage)
    main_window.show()
    QApplication.processEvents()
    tops = [navigation.widget(name).y() for name in pages]
    assert tops == sorted(set(tops))

    def check(name):
        assert [key for key, page in pages.items() if page.isVisible()] == [name]
        assert navigation.widget(navigation.current) is navigation.widget(name)

    check("records")
    # They change at once, even if the indicator still moves.
    for name in ("floating", "floating", "options", "records", "timing", "options"):
        click(main_window, name)
        check(name)
    select(main_window, "floating")
    selected = [key for key in pages if navigation.widget(key).isSelected]
    assert selected == ["floating"]

    main_window.close()
    main_window.open()
    check("floating")


LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


# Pressed on "floating", then moved to all of these, and released on the last.
@pytest.mark.parametrize(
    ("button", "path", "changed"),
    [
        (LEFT, ["floating"], True),
        (LEFT, ["page", "floating"], True),
        (LEFT, ["page"], False),
        (LEFT, ["options"], False),
        (RIGHT, ["floating"], False),
        (Qt.MouseButton.MiddleButton, ["floating"], False),
    ],
)
def test_only_a_click_changes_the_page(main_window, button, path, changed):
    main_window.show()
    QApplication.processEvents()
    navigation = main_window.navigation
    names = "records", "options", "floating"
    items = {name: navigation.widget(name) for name in names}
    # As a real mouse would do, so that Qt decides who gets the events.
    window = main_window.windowHandle()

    def center(name):
        widget = items.get(name, main_window.pages)
        return widget.mapTo(main_window, widget.rect().center())

    QTest.mousePress(window, button, pos=center("floating"))
    # Like other buttons, only by the left button.
    assert items["floating"].isPressed is (button == LEFT)
    for name in path:
        QTest.mouseMove(window, center(name))
    QTest.mouseRelease(window, button, pos=center(path[-1]))
    expected = "floating" if changed else "records"
    assert main_window.pages.currentWidget() is getattr(main_window, expected)
    assert navigation.widget(navigation.current) is items[expected]
    assert not any(item.isPressed for item in items.values())


def test_only_the_indicator_has_the_accent_color_even_while_it_moves(
    main_window, dark, set_accent
):
    main_window.show()
    indicator = main_window.navigation.indicator
    for name, accent in (("floating", "#c04060"), ("options", "#40a060")):
        set_accent(accent)
        click(main_window, name)
        colors = []
        while indicator.isVisible() and len(colors) < 100:
            image = indicator.grab().toImage()
            # The middle of the line, where it is now.
            middle = round(sum(indicator.ends) / 2)
            colors.append(image.pixelColor(ITEM_SIDE + 1, middle).name())
            QTest.qWait(20)
        assert len(colors) > 5
        assert set(colors) == {accent}

        # Everything else, like the text and the icon, is gray.
        image = main_window.navigation.grab().toImage()
        colored = [
            (x, y)
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).saturation() > 0
        ]
        item = main_window.navigation.widget(name)
        corner = item.mapTo(main_window.navigation, QPoint(0, 10))
        left, top = map(min, zip(*colored))
        right, bottom = map(max, zip(*colored))
        # The size in NavigationView_themeresources.xaml of WinUI.
        size = QSize(3, 16)
        assert QRect(QPoint(left, top), QPoint(right, bottom)) == QRect(corner, size)


def test_text_has_the_sizes_of_windows(main_window, dark):
    main_window.show()
    sizes = {}
    for name in reversed(PAGES):
        click(main_window, name)
        item = main_window.navigation.widget(name)
        assert item.height() == 36
        sizes[item.text()] = item.font().pixelSize()
        labels = getattr(main_window, name).findChildren(QLabel)
        sizes |= {w.text(): w.font().pixelSize() for w in labels if w.isVisible()}
    hints = {
        STRINGS["timing.follow_hint"],
        STRINGS["timing.focus_hint"],
        STRINGS["programs.hint"],
        STRINGS["general.backup_folder"].format(
            folder="\u200b".join(str(main_window.general._backups.folder))
        ),
    }
    assert hints < sizes.keys()
    assert sizes == {text: 12 if text in hints else 14 for text in sizes}


@pytest.mark.parametrize("width", [720, 1048 + 140, 1801])
@pytest.mark.parametrize("name", PAGES)
def test_pages_have_one_column_that_is_not_too_wide(main_window, name, width):
    main_window.show()
    main_window.resize(width, 520)
    click(main_window, name)
    page = getattr(main_window, name)
    for _ in range(3):
        QApplication.processEvents()
    cards = [
        QRect(card.mapTo(page, QPoint()), card.size())
        for card in page.findChildren(QWidget)
        if isinstance(card, (SettingBlock, BlockCard)) and card.isVisible()
    ]
    assert len(cards) >= (1 if name == "general" else 2)
    expected = min(page.width() - 2 * 24, 1000)
    for card in cards:
        assert card.width() == expected
        # In the middle, if there is more space.
        assert abs(card.left() - (page.width() - 1 - card.right())) <= 1
    if name not in ("options", "general"):
        first, second, *_ = sorted(cards, key=QRect.top)
        assert second.top() - first.bottom() - 1 == 4
    tops = sorted(card.top() for card in cards)
    labels = page.findChildren(QLabel)
    top = min(w.mapTo(page, QPoint()).y() for w in labels if w.isVisible())
    # Just below the row of the buttons of the window.
    assert 8 in (tops[0], top)


@pytest.mark.parametrize("name", PAGES)
def test_selected_page_is_shown_with_a_readable_name(main_window, dark, name):
    main_window.show()
    select(main_window, name)
    assert getattr(main_window, name).isVisible()
    item = main_window.navigation.widget(main_window.navigation.current)
    assert item.text() == STRINGS[f"page.{name}"]
    assert item.isSelected

    # Only the text, which is to the right of the icon.
    size = QSize(item.width() - 44 - 10, item.height())
    area = QRect(item.mapTo(main_window, QPoint(44, 0)), size)
    image = main_window.grab(area).toImage()
    behind = image.pixelColor(size.width() - 1, 5)
    assert behind != BACKGROUND[dark]
    text = max(
        contrast(image.pixelColor(x, y), behind)
        for x in range(image.width())
        for y in range(5, image.height() - 5)
    )
    assert text >= 4.5


def test_window_is_normal_and_not_shown_at_first(main_window):
    assert main_window.windowTitle() == STRINGS["app.name"]
    assert main_window.windowType() == Qt.WindowType.Window
    assert not main_window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert not main_window.isVisible()


@pytest.mark.parametrize("size", [16, 32, 256])
def test_icon_is_visible_on_light_and_dark_taskbars(main_window, size):
    icon = main_window.windowIcon()
    # Qt does not report a missing file, but then has no sizes.
    assert icon.availableSizes() == [QSize(256, 256)]
    image = icon.pixmap(QSize(size, size), 1.0).toImage()
    assert image.size() == QSize(size, size)
    # Transparent pixels would count as black.
    colors = [
        image.pixelColor(x, y)
        for x in range(size)
        for y in range(size)
        if image.pixelColor(x, y).alpha() == 255
    ]
    for taskbar in BACKGROUND:
        # Not all of it has to be, because it has several colors.
        visible = [color for color in colors if contrast(color, taskbar) >= 3]
        assert len(visible) > len(colors) / 10


def test_window_can_be_closed_and_opened_again_with_the_same_size(main_window):
    main_window.open()
    assert main_window.isVisible()
    main_window.resize(800, 600)
    # If it refused, the app could not always exit, depending on which window
    # Qt closes first.
    assert main_window.close()
    assert not main_window.isVisible()
    main_window.open()
    assert main_window.isVisible()
    assert main_window.size().toTuple() == (800, 600)


@pytest.mark.parametrize("minimized", [False, True])
def test_size_to_restore_is_kept_when_a_maximized_window_is_closed(
    main_window, minimized
):
    main_window.open()
    main_window.setGeometry(40, 30, 700, 400)
    QApplication.processEvents()
    normal = main_window.geometry()
    main_window.showMaximized()
    if minimized:
        main_window.showMinimized()
    QApplication.processEvents()
    assert main_window.geometry() != normal
    assert main_window.close()
    QApplication.processEvents()

    created_with = []

    def show():
        created_with.append(main_window.geometry())
        QWidget.show(main_window)

    main_window.show = show
    main_window.open()
    # Windows restores the geometry that its window was created with.
    assert created_with == [normal]
    assert main_window.isMaximized()
    assert not main_window.isMinimized()


def test_opening_a_visible_maximized_window_does_not_change_it(main_window):
    main_window.open()
    main_window.setGeometry(40, 30, 700, 400)
    QApplication.processEvents()
    normal = main_window.geometry()
    main_window.showMaximized()
    QApplication.processEvents()
    maximized = main_window.geometry()
    assert maximized != normal
    main_window.open()
    QApplication.processEvents()
    assert main_window.geometry() == maximized
    assert main_window.isMaximized()


def test_opening_the_window_also_activates_it(main_window):
    main_window.open()
    other = QWidget()
    other.show()
    other.activateWindow()
    QApplication.processEvents()
    assert QApplication.activeWindow() is other
    main_window.open()
    QApplication.processEvents()
    assert QApplication.activeWindow() is main_window
    other.close()


@pytest.fixture
def used(main_window):
    """Return what the window said about whether it is used."""
    used = []
    main_window.used_changed.connect(used.append)
    return used


def activate(window):
    window.show()
    window.activateWindow()
    QApplication.processEvents()
    assert QApplication.activeWindow() is window


def test_window_says_when_it_is_used_and_when_no_longer(main_window, used):
    other = QWidget()
    activate(other)
    # It is not, at first.
    assert used == []
    main_window.open()
    QApplication.processEvents()
    assert used == [True]
    activate(other)
    assert used == [True, False]
    activate(main_window)
    assert used == [True, False, True]
    main_window.close()
    QApplication.processEvents()
    assert used == [True, False, True, False]
    activate(other)
    assert used == [True, False, True, False]
    main_window.open()
    QApplication.processEvents()
    assert used == [True, False, True, False, True]
    main_window.showMinimized()
    activate(other)
    assert used == [True, False, True, False, True, False]
    other.close()


def test_window_is_no_longer_used_at_once_when_it_is_closed(main_window, used):
    main_window.open()
    QApplication.processEvents()
    assert used == [True]
    # Before Qt says anything about the windows, which it may never do.
    main_window.close()
    assert used == [True, False]
    QApplication.processEvents()
    assert used == [True, False]
    main_window.open()
    QApplication.processEvents()
    main_window.hide()
    assert used == [True, False, True, False]


def test_messages_and_menus_of_the_window_belong_to_it(main_window, used):
    main_window.open()
    QApplication.processEvents()
    # On a page, like the questions before something is deleted.
    box = QMessageBox(main_window.options)
    activate(box)
    assert used == [True]
    box.close()
    QApplication.processEvents()
    activate(main_window)
    menu = QMenu(main_window.records)
    menu.addAction("A")
    menu.popup(main_window.mapToGlobal(QPoint(50, 50)))
    QApplication.processEvents()
    assert menu.isVisible()
    assert used == [True]
    menu.close()
    QApplication.processEvents()
    assert used == [True]
    # But not what only belongs to the app.
    alone = QMessageBox()
    activate(alone)
    assert used == [True, False]
    alone.close()


@pytest.mark.parametrize("maximized", [False, True])
def test_minimized_window_is_restored_as_it_was(main_window, maximized):
    main_window.open()
    if maximized:
        main_window.showMaximized()
    main_window.setWindowState(
        main_window.windowState() | Qt.WindowState.WindowMinimized
    )
    assert main_window.isMinimized()
    main_window.open()
    assert main_window.isVisible()
    assert not main_window.isMinimized()
    assert main_window.isMaximized() == maximized


def test_navigation_stays_open_narrow_and_on_the_left(main_window):
    navigation, pages = main_window.navigation, main_window.pages

    def check():
        assert navigation.x() == 0
        assert navigation.width() == pages.x() == 140
        assert pages.width() == main_window.width() - pages.x()
        for name in PAGES:
            item = navigation.widget(name)
            text = item.fontMetrics().horizontalAdvance(item.text())
            assert item.width() >= 44 + text
            assert navigation.rect().contains(item.geometry())

    # The pages must not move after the window has been shown.
    main_window.show()
    check()
    for width in (1600, 1, 720):
        main_window.resize(width, 520)
        QTest.qWait(200)
        check()
    for name in ("floating", "floating", "options"):
        click(main_window, name)
        QTest.qWait(200)
        check()
    main_window.close()
    main_window.open()
    check()


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_godraw_can_be_uninstalled_in_each_language(
    main_window, uninstalls, use_language, language
):
    use_language(language)
    main_window.retranslate()
    main_window.show()
    click(main_window, "general")
    button = main_window.general.uninstall
    assert button.text() == STRINGS["general.uninstall_button"]
    button.click()
    (box,) = main_window.findChildren(QMessageBox)
    assert box.text() == STRINGS["general.uninstall_title"]
    assert box.checkBox().text() == STRINGS["general.uninstall_discard"]
    confirm, = [b for b in box.buttons() if b.text() == button.text()]
    confirm.click()
    assert uninstalls == [False]


@pytest.mark.parametrize("language", strings.LANGUAGES)
@pytest.mark.parametrize("name", ["options", "timing", "floating", "general"])
def test_window_can_be_resized_and_its_content_always_fits(
    main_window, registry, backups, tmp_path, use_language, language, name
):
    # With everything that the last page can say.
    registry.keys[RUN_KEY][NAME] = ("GoDraw.exe", REG_SZ)
    registry.keys[APPROVED_KEY] = {NAME: (bytes([3]) + bytes(11), REG_BINARY)}
    backups.choose(tmp_path / ("a" * 200))
    use_language(language)
    main_window.retranslate()
    main_window.show()
    click(main_window, name)
    page = getattr(main_window, name)
    assert strings.language() == language
    assert main_window.navigation.widget(name).text() == STRINGS[f"page.{name}"]
    if name == "general":
        page.failed.show()
        page.backup_failed.show()
        page.cannot_choose.show()
        assert page.note.isVisible() and page.default_folder.isVisible()
    default = main_window.size()
    main_window.resize(1, 1)
    QApplication.processEvents()
    smallest = main_window.size()
    # Half of a small screen.
    assert smallest.width() <= 640 < default.width()
    assert smallest.height() < default.height()

    checked = 0
    for widget in (
        page.findChildren(QLabel)
        + page.findChildren(LookSlider)
        + page.findChildren(Switch)
    ):
        if not widget.isVisible():
            continue
        checked += 1
        if name == "timing":
            page.area.ensureWidgetVisible(widget, 0, 0)
        else:
            page.ensureWidgetVisible(widget, 0, 0)
        area = QRect(widget.mapTo(main_window, QPoint()), widget.size())
        assert main_window.rect().contains(area)
        if isinstance(widget, QLabel):
            if widget.wordWrap():
                needed = widget.heightForWidth(widget.width())
                assert widget.height() >= needed, widget.text()
                continue
            assert widget.width() >= widget.sizeHint().width(), widget.text()
            assert widget.height() >= widget.sizeHint().height(), widget.text()
    assert checked >= (12 if name == "general" else 7)


def test_page_of_texts_changes_the_settings(main_window, settings):
    from godraw.texts_page import TextsPage

    page = main_window.texts
    assert isinstance(page, TextsPage)
    main_window.open()
    click(main_window, "texts")
    QApplication.processEvents()
    assert main_window.pages.currentWidget() is page and page.isVisible()
    assert main_window.navigation.widget("texts").text() == "文本"
    names = page.lists["paused"]
    names.add_button.click()
    QApplication.processEvents()
    editor = names.new_row.editor
    editor.edit.setText("mine")
    QTest.keyClick(editor.edit, Qt.Key.Key_Return)
    assert settings.texts.states["paused"] == ["mine"]
    QTest.mouseClick(page.random.indicator, Qt.MouseButton.LeftButton)
    assert settings.texts.random
    # What is changed elsewhere is shown here.
    settings.texts = settings.texts._replace(interval=30)
    assert page.interval.value() == 30


def shown_texts(page):
    """Return the states whose texts are shown."""
    assert all(
        names.isHidden() != page.cards[state].button.isChecked()
        for state, names in page.lists.items()
    )
    return [state for state, card in page.cards.items() if card.button.isChecked()]


def test_texts_of_no_state_are_shown_when_the_window_is_opened_again(main_window):
    page = main_window.texts
    main_window.open()
    click(main_window, "texts")
    page.cards["running"].button.click()
    names = page.lists["active"]
    page.cards["active"].button.click()
    names.add_button.click()
    QApplication.processEvents()
    names.new_row.editor.edit.setText("typed")
    assert shown_texts(page) == ["running", "active"]
    # The window is the same one until GoDraw ends.
    main_window.close()
    QApplication.processEvents()
    main_window.open()
    QApplication.processEvents()
    assert main_window.pages.currentWidget() is page and page.isVisible()
    assert shown_texts(page) == []
    # What was typed is neither saved nor lost.
    page.cards["active"].button.click()
    assert names.new_row.editor.edit.text() == "typed"
    assert names.new_row.editor.edit.isVisible()


def test_texts_stay_shown_on_another_page_and_in_the_minimized_window(main_window):
    page = main_window.texts
    main_window.open()
    click(main_window, "texts")
    page.cards["paused"].button.click()
    click(main_window, "general")
    QApplication.processEvents()
    assert not page.isVisible()
    click(main_window, "texts")
    QApplication.processEvents()
    assert shown_texts(page) == ["paused"]
    main_window.showMinimized()
    QApplication.processEvents()
    main_window.open()
    QApplication.processEvents()
    assert page.isVisible()
    assert shown_texts(page) == ["paused"]


# The page for starting with Windows.


@pytest.mark.parametrize("given", ["nothing", "autostart", "backups"])
def test_window_has_no_last_page_without_what_it_shows(
    app, settings, registry, backups, given
):
    autostart = Autostart("GoDraw.exe", registry) if given == "autostart" else None
    copies = backups if given == "backups" else None
    window = MainWindow(settings, lambda limit: [], None, autostart, backups=copies)
    assert window.general is None
    assert list(window.navigation.items) == PAGES[:5]
    assert window.pages.count() == 5
    window.show()
    QApplication.processEvents()
    assert not window.findChildren(GeneralPage)
    window.close()
    window.deleteLater()


def test_last_page_turns_starting_with_windows_on_and_off(main_window, registry):
    main_window.show()
    page = main_window.general
    item = main_window.navigation.widget("general")
    assert item.text() == STRINGS["page.general"] == "通用"
    assert main_window.pages.indexOf(page) == main_window.pages.count() - 1
    # Nothing is read before the page is opened.
    assert registry.calls == []
    click(main_window, "general")
    QApplication.processEvents()
    assert page.isVisible() and main_window.pages.currentWidget() is page
    assert registry.calls and not {"SetValueEx", "DeleteValue"} & set(registry.calls)
    QTest.mouseClick(page.autostart.indicator, Qt.MouseButton.LeftButton)
    assert registry.keys[RUN_KEY] == {NAME: ("GoDraw.exe", REG_SZ)}
    assert page.autostart.isChecked()
    QTest.mouseClick(page.autostart.indicator, Qt.MouseButton.LeftButton)
    assert registry.keys[RUN_KEY] == {}


def test_switch_follows_windows_when_the_window_is_used_again(main_window, registry):
    registry.keys[RUN_KEY][NAME] = ("GoDraw.exe", REG_SZ)
    main_window.open()
    click(main_window, "general")
    QApplication.processEvents()
    page = main_window.general
    assert page.autostart.isChecked()
    # The user goes to the settings of Windows, and turns it off there.
    other = QWidget()
    other.show()
    other.activateWindow()
    QApplication.processEvents()
    assert QApplication.activeWindow() is other
    registry.keys[APPROVED_KEY] = {NAME: (bytes([3]) + bytes(11), REG_BINARY)}
    assert page.autostart.isChecked()
    main_window.activateWindow()
    QApplication.processEvents()
    assert QApplication.activeWindow() is main_window
    assert not page.autostart.isChecked() and not page.autostart.isEnabled()
    assert page.note.isVisible()
    other.close()


def test_page_for_starting_with_windows_can_be_used_with_the_keyboard(
    main_window, registry
):
    main_window.open()
    QApplication.processEvents()

    def press(key):
        # Like the keyboard, which the window gets first.
        QTest.keyClick(main_window.windowHandle(), key)
        QApplication.processEvents()

    item = main_window.navigation.widget("general")
    main_window.navigation.widget("records").setFocus()
    for _ in range(len(PAGES) - 1):
        press(Qt.Key.Key_Down)
    assert QApplication.focusWidget() is item
    # It is the last one.
    press(Qt.Key.Key_Down)
    assert QApplication.focusWidget() is item
    press(Qt.Key.Key_Return)
    page = main_window.general
    assert main_window.pages.currentWidget() is page
    # First the button for the language.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.language
    # Then the one for the look.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.look
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.autostart.indicator
    press(Qt.Key.Key_Space)
    assert registry.keys[RUN_KEY] == {NAME: ("GoDraw.exe", REG_SZ)}
    assert page.autostart.isChecked()
    press(Qt.Key.Key_Space)
    assert registry.keys[RUN_KEY] == {}
    # Then the button for the hour at which days begin.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.day_start
    # Then the button for the folder of the copies.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.change_folder
    # And last the one that uninstalls GoDraw.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.uninstall
    # Nothing else on the page takes the keyboard.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is item


def test_last_page_chooses_the_folder_of_the_copies(
    main_window, settings, backups, tmp_path
):
    main_window.show()
    click(main_window, "general")
    QApplication.processEvents()
    page = main_window.general
    assert page.backup_card.isVisible()
    # One window of Windows for both pages, which the app closes when it exits.
    assert page.file_dialog is main_window.timing.file_dialog
    calls = []

    def choose(owner, *args):
        calls.append(owner)
        return str(tmp_path / "mine")

    page.file_dialog = SimpleNamespace(choose=choose)
    QTest.mouseClick(page.change_folder, Qt.MouseButton.LeftButton)
    assert calls == [int(main_window.winId())]
    assert settings.backup_folder == backups.folder == tmp_path / "mine"
    (day,) = (tmp_path / "mine").iterdir()
    assert (day / "records.db").is_file()
    assert page.default_folder.isVisible()
    # Tab reaches the new button, after the one in the card.
    page.change_folder.setFocus()
    QTest.keyClick(main_window.windowHandle(), Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.default_folder


@pytest.fixture
def menus(main_window, monkeypatch):
    """What the menu of the window was shown with, and what was left to others."""

    class Menus:
        shown = []
        passed = []

    def answer(self, kind, message):
        Menus.passed.append(wintypes.MSG.from_address(int(message)).message)
        return False, 0

    monkeypatch.setattr(
        godraw.main_window, "show_system_menu", lambda *args: Menus.shown.append(args)
    )
    monkeypatch.setattr(godraw.main_window.FramelessWindow, "nativeEvent", answer)
    main_window.open()
    QApplication.processEvents()
    return Menus


# WM_NCRBUTTONUP
RIGHT_CLICKED = 0xA5


def test_right_click_on_the_title_bar_shows_the_menu_of_the_window(
    main_window, menus
):
    """Windows does not show it by itself for this kind of title bar."""
    kind = b"windows_generic_MSG"
    window = int(main_window.winId())
    address, alive = question(RIGHT_CLICKED, 1300, -40, HIT_CAPTION)
    assert tuple(main_window.nativeEvent(kind, address)) == (True, 0)
    assert menus.shown == [(window, 1300, -40, False)]
    main_window.showMaximized()
    QApplication.processEvents()
    address, alive = question(RIGHT_CLICKED, 20, 10, HIT_CAPTION)
    assert tuple(main_window.nativeEvent(kind, address)) == (True, 0)
    assert menus.shown[1:] == [(window, 20, 10, True)]
    assert menus.passed == []
    assert alive.message == RIGHT_CLICKED


@pytest.mark.parametrize(
    ("message", "found"),
    [
        (RIGHT_CLICKED, HIT_CLIENT),
        (RIGHT_CLICKED, HIT_TOP),
        (RIGHT_CLICKED, 8),
        (RIGHT_CLICKED, 9),
        (RIGHT_CLICKED, 20),
        # The right button is pressed, or the left one is released.
        (0xA4, HIT_CAPTION),
        (0xA2, HIT_CAPTION),
        (0x205, HIT_CAPTION),
    ],
)
def test_other_clicks_do_not_show_the_menu_of_the_window(
    main_window, menus, message, found
):
    address, alive = question(message, 1300, 40, found)
    answer = main_window.nativeEvent(b"windows_generic_MSG", address)
    assert tuple(answer) == (False, 0)
    assert menus.shown == []
    assert menus.passed == [message]
    assert alive.wParam == found


@pytest.mark.parametrize(
    ("area", "kept", "place"),
    [
        (QRect(0, 0, 1920, 1032), None, QRect(460, 176, 1000, 680)),
        (QRect(0, 0, 1920, 1032), QSize(1200, 800), QRect(360, 116, 1200, 800)),
        (QRect(0, 0, 1920, 1032), QSize(3000, 2000), QRect(0, 0, 1920, 1032)),
        (QRect(0, 0, 1920, 1032), QSize(1920, 700), QRect(0, 166, 1920, 700)),
        # 1920 x 1080 at 125 and at 150 percent, with the taskbar.
        (QRect(0, 0, 1536, 826), None, QRect(268, 73, 1000, 680)),
        (QRect(0, 0, 1280, 688), None, QRect(140, 4, 1000, 680)),
        (QRect(0, 0, 1280, 672), None, QRect(140, 0, 1000, 672)),
        # The taskbar is at the left or at the top.
        (QRect(60, 0, 1860, 1080), None, QRect(490, 200, 1000, 680)),
        (QRect(0, 48, 1920, 1032), None, QRect(460, 224, 1000, 680)),
        # A screen at the left of the main one.
        (QRect(-1280, 0, 1280, 984), QSize(701, 501), QRect(-990, 242, 701, 501)),
    ],
)
def test_main_window_opens_in_the_middle_of_what_is_free_of_the_screen(
    app, settings, monkeypatch, area, kept, place
):
    monkeypatch.setattr(MainWindow, "available_area", lambda self: area)
    if kept:
        settings.main_size = kept
    window = made(settings)
    try:
        assert window.geometry() == place
        window.open()
        QApplication.processEvents()
        assert window.geometry() == place
        assert area.contains(window.frameGeometry())
        # Later, it opens where it was closed.
        window.move(place.topLeft() + QPoint(30, 20))
        QApplication.processEvents()
        window.close()
        window.open()
        QApplication.processEvents()
        assert window.geometry() == place.translated(30, 20)
    finally:
        delete(window)


def test_main_window_that_can_not_be_as_small_as_the_screen_starts_in_its_corner(
    app, settings, monkeypatch
):
    area = QRect(40, 30, 500, 240)
    monkeypatch.setattr(MainWindow, "available_area", lambda self: area)
    window = made(settings)
    try:
        window.open()
        QApplication.processEvents()
        assert window.size() == window.minimumSize()
        assert window.width() > 500 and window.height() > 240
        # The buttons of the window may be outside, but not its other corner.
        assert window.geometry().topLeft() == area.topLeft()
    finally:
        delete(window)


# WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCLBUTTONDBLCLK and
# WM_NCMOUSELEAVE
NC_MOVE, NC_DOWN, NC_UP, NC_DOUBLE, NC_LEAVE = 0xA0, 0xA1, 0xA2, 0xA3, 0x2A2
KIND = b"windows_generic_MSG"


@pytest.fixture
def maximize(main_window, monkeypatch):
    """Tells the window what Windows would about the button that maximizes."""
    main_window.open()
    main_window.resize(900, 600)
    QApplication.processEvents()

    class Maximize:
        watched = []
        passed = []

        @staticmethod
        def tell(message, found=HIT_MAXIMIZE):
            told = wintypes.MSG()
            told.message = message
            told.wParam = found
            return tuple(main_window.nativeEvent(KIND, ctypes.addressof(told)))

        @staticmethod
        def ask(x, y):
            address, alive = question(0x84, x, y)
            return tuple(main_window.nativeEvent(KIND, address))

        @staticmethod
        def shade():
            """Return how much darker the button is than the window."""
            QApplication.processEvents()
            bar = main_window.titleBar
            corner = bar.maxBtn.mapTo(main_window, QPoint(2, 2))
            color = main_window.grab().toImage().pixelColor(corner)
            return BACKGROUND[False].red() - color.red()

    def answer(self, kind, message):
        Maximize.passed.append(wintypes.MSG.from_address(int(message)).message)
        return False, 0

    monkeypatch.setattr(godraw.main_window.FramelessWindow, "nativeEvent", answer)
    monkeypatch.setattr(godraw.main_window, "watch_leaving", Maximize.watched.append)
    return Maximize


def test_maximize_button_shows_where_the_mouse_is(main_window, maximize):
    assert maximize.shade() == 0
    # Windows goes on with it, and is asked to tell when the mouse leaves.
    assert maximize.tell(NC_MOVE) == (False, 0)
    assert maximize.passed == [NC_MOVE]
    assert maximize.watched == [int(main_window.winId())]
    hovered = maximize.shade()
    assert hovered > 10
    maximize.tell(NC_MOVE)
    assert maximize.shade() == hovered
    assert maximize.tell(NC_LEAVE) == (False, 0)
    assert maximize.passed == [NC_MOVE, NC_MOVE, NC_LEAVE]
    assert maximize.shade() == 0
    # Again, also if Windows did not tell that the mouse left.
    maximize.tell(NC_MOVE)
    assert maximize.shade() == hovered
    assert maximize.ask(450, 300) == (True, HIT_CLIENT)
    assert maximize.shade() == 0
    maximize.tell(NC_MOVE)
    assert maximize.ask(830, 16) == (True, HIT_MAXIMIZE)
    assert maximize.shade() == hovered
    assert maximize.ask(800, 16) == (True, HIT_CLIENT)
    assert maximize.shade() == 0
    assert not main_window.isMaximized()


def test_mouse_elsewhere_does_not_change_the_maximize_button(main_window, maximize):
    for found in (HIT_CAPTION, HIT_CLIENT, HIT_TOP, 8, 20):
        for message in (NC_MOVE, NC_DOWN, NC_UP, NC_DOUBLE):
            assert maximize.tell(message, found) == (False, 0)
    assert len(maximize.passed) == 20
    assert maximize.watched == []
    assert maximize.shade() == 0
    assert not main_window.isMaximized()


def test_click_on_the_maximize_button_maximizes_and_restores(main_window, maximize):
    maximize.tell(NC_MOVE)
    hovered = maximize.shade()
    # Windows must not go on with these: it would draw its own old buttons.
    assert maximize.tell(NC_DOWN) == (True, 0)
    assert maximize.shade() > hovered
    assert not main_window.isMaximized()
    assert maximize.tell(NC_UP) == (True, 0)
    QApplication.processEvents()
    assert main_window.isMaximized()
    assert maximize.shade() == 0
    assert maximize.passed == [NC_MOVE]
    # The second click of a double click restores it.
    assert maximize.tell(NC_DOUBLE) == (True, 0)
    assert main_window.isMaximized()
    assert maximize.tell(NC_UP) == (True, 0)
    QApplication.processEvents()
    assert not main_window.isMaximized()
    assert main_window.size() == QSize(900, 600)
    assert maximize.passed == [NC_MOVE]


@pytest.mark.parametrize("moved", [True, False])
@pytest.mark.parametrize("away", ["leave", "ask"])
def test_press_that_leaves_the_maximize_button_does_nothing(
    main_window, maximize, away, moved
):
    # Windows may not have told yet that the mouse moved there.
    if moved:
        maximize.tell(NC_MOVE)
    maximize.tell(NC_DOWN)
    assert maximize.shade() > 10
    if away == "leave":
        maximize.tell(NC_LEAVE)
    else:
        maximize.ask(450, 300)
    assert maximize.shade() == 0
    # Back on it, the button of the mouse is released.
    assert maximize.tell(NC_UP) == (True, 0)
    QApplication.processEvents()
    assert not main_window.isMaximized()
    assert maximize.shade() == 0
    # A release without a press does nothing either.
    assert maximize.tell(NC_UP) == (True, 0)
    QApplication.processEvents()
    assert not main_window.isMaximized()


def test_pressed_maximize_button_stays_pressed_while_the_mouse_is_on_it(
    main_window, maximize
):
    maximize.tell(NC_MOVE)
    maximize.tell(NC_DOWN)
    pressed = maximize.shade()
    maximize.tell(NC_MOVE)
    assert maximize.ask(830, 16) == (True, HIT_MAXIMIZE)
    assert maximize.shade() == pressed
    maximize.tell(NC_UP)
    QApplication.processEvents()
    assert main_window.isMaximized()


def test_mouse_that_moves_a_little_while_it_clicks_still_clicks(main_window, maximize):
    """Also right after a click, when Windows has not told a move yet."""
    for expected in (True, False, True):
        maximize.tell(NC_DOWN)
        pressed = maximize.shade()
        assert pressed > 10
        maximize.tell(NC_MOVE)
        assert maximize.shade() == pressed
        maximize.tell(NC_MOVE)
        maximize.tell(NC_UP)
        QApplication.processEvents()
        assert main_window.isMaximized() is expected
        assert maximize.shade() == 0
    assert len(maximize.watched) == 3


def page_names(window):
    """Return what the buttons for the pages say, from the top."""
    items = window.navigation.items
    return [window.navigation.widget(name).text() for name in items]


def pages_of(window):
    return [window.pages.widget(index) for index in range(window.pages.count())]


def delete_what_is_left():
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


ENGLISH_PAGES = ["Records", "Options", "Timing", "Mini window", "Status text", "General"]


def test_pages_are_written_again_in_the_language_of_the_texts(main_window, use_language):
    use_language("en")

    main_window.retranslate()

    assert list(main_window.navigation.items) == PAGES
    assert page_names(main_window) == ENGLISH_PAGES
    assert main_window.floating.blur.indicator.accessibleName() == "Blur"
    assert main_window.floating.blur.label.text() in ("On", "Off")
    assert main_window.timing.manual.indicator.accessibleName() == "Manual timing"
    assert pages_of(main_window) == [
        main_window.records,
        main_window.options,
        main_window.timing,
        main_window.floating,
        main_window.texts,
        main_window.general,
    ]


@pytest.mark.parametrize("shown", PAGES)
def test_writing_again_keeps_the_page_that_is_shown(main_window, use_language, shown):
    main_window.show()
    select(main_window, shown)
    use_language("ja")

    main_window.retranslate()

    assert main_window.pages.currentWidget() is getattr(main_window, shown)
    assert main_window.pages.currentWidget().isVisible()
    buttons = {name: main_window.navigation.widget(name) for name in PAGES}
    assert [name for name in PAGES if buttons[name].isSelected] == [shown]
    # Where the Tab key goes.
    stops = [name for name in PAGES if buttons[name].focusPolicy() == Qt.FocusPolicy.TabFocus]
    assert stops == [shown]
    assert all(buttons[name].focusPolicy() == Qt.FocusPolicy.NoFocus for name in PAGES if name != shown)


def test_page_is_kept_while_its_name_is_not_selected_yet(main_window, use_language):
    main_window.show()
    # The name is selected a moment after the page is shown.
    click(main_window, "texts")
    use_language("en")

    main_window.retranslate()

    assert main_window.pages.currentWidget() is main_window.texts
    QTest.qWait(700)
    selected = [name for name in PAGES if main_window.navigation.widget(name).isSelected]
    assert selected == ["texts"]


def test_another_page_can_be_opened_after_writing_again(main_window, use_language):
    main_window.show()
    # Each name has opened its page of before.
    select(main_window, "timing")
    select(main_window, "records")
    use_language("en")
    main_window.retranslate()
    delete_what_is_left()

    select(main_window, "timing")

    assert isValid(main_window.timing)
    assert main_window.pages.currentWidget() is main_window.timing
    assert main_window.timing.isVisible() and not main_window.records.isVisible()
    assert main_window.navigation.widget("timing").isSelected
    assert not main_window.navigation.widget("records").isSelected


def test_writing_again_deletes_the_pages_of_before(main_window, use_language):
    before = pages_of(main_window)
    buttons = [main_window.navigation.widget(name) for name in PAGES]
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert not any(isValid(widget) for widget in before)
    assert main_window.pages.count() == len(PAGES)
    assert all(isValid(page) for page in pages_of(main_window))
    # Only their names are written again.
    assert [main_window.navigation.widget(name) for name in PAGES] == buttons
    assert all(isValid(button) for button in buttons)


def test_writing_again_does_not_make_the_window_larger(main_window, use_language):
    main_window.resize(main_window.minimumSize())
    main_window.show()
    QApplication.processEvents()
    size, smallest = main_window.size(), main_window.minimumSize()

    # The same texts, which need the same room.
    main_window.retranslate()
    QTest.qWait(100)
    delete_what_is_left()
    QApplication.processEvents()

    assert main_window.minimumSize() == smallest
    assert main_window.size() == size


def test_settings_that_change_later_reach_the_pages_of_now(
    main_window, settings, use_language
):
    use_language("en")
    main_window.retranslate()
    delete_what_is_left()

    # The pages of before were told too, and are gone.
    settings.transparency = 40
    settings.hover_expand = not settings.hover_expand
    settings.top_when_drawing = True

    assert main_window.floating.transparency.value() == 40
    assert main_window.floating.hover_expand.isChecked() == settings.hover_expand
    assert main_window.floating.top_when_drawing.isChecked()


def test_settings_that_change_before_the_old_pages_are_gone_are_no_error(
    main_window, settings, use_language
):
    use_language("en")
    main_window.retranslate()

    settings.transparency = 45

    assert main_window.floating.transparency.value() == 45
    delete_what_is_left()


def test_records_that_changed_are_read_by_the_page_of_now(app, settings, use_language):
    loads = []
    window = MainWindow(settings, lambda limit: loads.append(limit) or [])
    try:
        window.show()
        QApplication.processEvents()
        use_language("en")
        window.retranslate()
        QApplication.processEvents()
        delete_what_is_left()
        del loads[:]

        window.records_changed()

        assert len(loads) == 1
    finally:
        delete(window)


def test_one_window_of_windows_is_for_all_pages_also_those_written_again(
    main_window, use_language
):
    dialog = main_window.file_dialog

    def of_pages():
        pages = main_window.timing, main_window.records, main_window.general
        return [page.file_dialog for page in pages]

    assert all(other is dialog for other in of_pages())
    use_language("en")

    main_window.retranslate()

    assert main_window.file_dialog is dialog
    assert all(other is dialog for other in of_pages())


def test_tab_does_not_stop_at_what_scrolls_in_the_pages_written_again(
    main_window, use_language
):
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    areas = [
        area
        for area in main_window.findChildren(QAbstractScrollArea)
        if area.window() is main_window
    ]
    assert len(areas) >= len(PAGES)
    assert all(area.focusPolicy() == Qt.FocusPolicy.ClickFocus for area in areas)
    bars = main_window.findChildren(ScrollBar)
    assert bars and all(bar.focusPolicy() == Qt.FocusPolicy.NoFocus for bar in bars)


def test_pages_written_again_follow_the_system_accent(
    main_window, set_accent, use_language
):
    set_accent("#c04060")
    use_language("en")

    main_window.retranslate()

    rows = main_window.floating.sections.rows.values()
    switches = [row.switch for row in rows if row.switch]
    assert len(switches) == 3
    for name in ("#c04060", "#40a060"):
        set_accent(name)
        for switch in switches:
            assert switch.indicator.lightCheckedColor.name() == name
    assert main_window.navigation.widget("texts").line_color.name() == "#40a060"
    assert main_window.navigation.indicator.color.name() == "#40a060"


def test_writing_again_leaves_the_window_where_and_as_it_is(main_window, use_language):
    main_window.open()
    QApplication.processEvents()
    geometry = main_window.geometry()
    use_language("en")

    main_window.retranslate()
    QApplication.processEvents()

    assert main_window.isVisible()
    assert main_window.geometry() == geometry
    assert main_window.windowTitle() == "GoDraw"


def test_hidden_window_is_written_again_without_being_shown(main_window, use_language):
    use_language("en")

    main_window.retranslate()
    QApplication.processEvents()

    assert main_window.isHidden()
    assert page_names(main_window) == ENGLISH_PAGES


def test_window_without_the_general_page_is_written_again(app, settings, use_language):
    window = MainWindow(settings, lambda limit: [])
    try:
        use_language("en")

        window.retranslate()

        assert list(window.navigation.items) == PAGES[:-1]
        assert page_names(window) == ENGLISH_PAGES[:-1]
        assert window.general is None
    finally:
        delete(window)


def test_first_language_again_writes_what_a_new_window_has(main_window, use_language):
    before = page_names(main_window)
    use_language("en")
    main_window.retranslate()
    use_language("zh_CN")

    main_window.retranslate()

    assert page_names(main_window) == before
    assert main_window.floating.blur.indicator.accessibleName() == STRINGS["settings.blur"]


# All of the general page fits in the smallest window.
@pytest.mark.parametrize("name", ["floating", "options", "texts"])
def test_page_that_is_shown_stays_where_it_was_scrolled_to(main_window, use_language, name):
    main_window.resize(main_window.width(), main_window.minimumHeight())
    main_window.show()
    select(main_window, name)
    if name == "texts":
        for card in main_window.texts.cards.values():
            card.button.click()
        QApplication.processEvents()
    bar = getattr(main_window, name).verticalScrollBar()
    assert bar.maximum()
    bar.setValue(max(1, bar.maximum() // 2))
    value = bar.value()
    use_language("en")

    main_window.retranslate()

    page = getattr(main_window, name)
    if name != "texts":
        # The cards of the texts are closed again, like in a new page.
        assert page.verticalScrollBar().value() == value
    assert page.verticalScrollBar().value() <= value


def focus(widget):
    widget.window().activateWindow()
    QApplication.processEvents()
    widget.setFocus(Qt.FocusReason.TabFocusReason)
    assert QApplication.focusWidget() is widget


def test_focus_in_a_page_goes_to_the_name_of_the_page_written_again(
    main_window, use_language
):
    main_window.show()
    select(main_window, "floating")
    focus(main_window.floating.blur.indicator)
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert QApplication.focusWidget() is main_window.navigation.widget("floating")


def test_focus_in_a_page_goes_to_the_name_that_the_tab_key_stops_at(
    main_window, use_language
):
    main_window.show()
    select(main_window, "floating")
    # The arrow keys went to another name, without opening its page.
    focus(main_window.navigation.widget("texts"))
    focus(main_window.floating.blur.indicator)
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert QApplication.focusWidget() is main_window.navigation.widget("texts")
    assert main_window.pages.currentWidget() is main_window.floating


def test_focus_on_a_control_of_a_page_is_on_that_of_the_page_written_again(
    main_window, use_language
):
    main_window.show()
    select(main_window, "general")
    old = main_window.general.language
    focus(old)
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert main_window.general.language is not old
    assert QApplication.focusWidget() is main_window.general.language
    assert main_window.general.language.text() == "Same as Windows"


def test_language_chosen_on_the_page_is_saved_with_the_focus_on_its_new_button(
    main_window, settings, use_language
):
    # Like the app, which writes the pages again for another language.
    def apply():
        if settings.language == "en" != strings.language():
            use_language("en")
            main_window.retranslate()

    settings.changed.connect(apply)
    main_window.show()
    select(main_window, "general")
    old = main_window.general.language
    focus(main_window.general.autostart.indicator)

    old.menu().actions()[2].trigger()
    delete_what_is_left()

    assert settings.language == "en"
    assert main_window.pages.currentWidget() is main_window.general
    assert main_window.general.language is not old
    assert main_window.general.language.text() == "English"
    assert QApplication.focusWidget() is main_window.general.language


def test_look_chosen_on_the_page_is_used_with_the_focus_on_its_new_button(
    main_window, settings
):
    from godraw.theme import style, use_style

    # Like the app, which makes the pages again for another look.
    def apply():
        if settings.style != style():
            use_style(settings.style)
            main_window.restyle()

    settings.changed.connect(apply)
    main_window.show()
    select(main_window, "general")
    old = main_window.general.look
    focus(main_window.general.autostart.indicator)
    try:
        old.menu().actions()[1].trigger()
        delete_what_is_left()

        assert settings.style == style() == "godraw"
        assert main_window.pages.currentWidget() is main_window.general
        assert main_window.general.look is not old
        assert main_window.general.look.text() == STRINGS["general.style_godraw"]
        assert QApplication.focusWidget() is main_window.general.look
    finally:
        use_style("windows")


def test_handwriting_turned_off_on_the_page_is_used_with_the_focus_on_its_new_switch(
    main_window, settings
):
    from godraw.theme import handwriting, style, use_fonts, use_handwriting, use_style

    # Like the app, which makes the pages again for other fonts.
    def apply():
        wanted = settings.style, settings.handwriting
        if wanted != (style(), handwriting()):
            use_style(wanted[0])
            use_handwriting(wanted[1])
            use_fonts(strings.language())
            main_window.restyle()

    settings.changed.connect(apply)
    try:
        settings.style = "godraw"
        main_window.show()
        select(main_window, "general")
        old = main_window.general.handwriting
        assert old.isChecked() and main_window.general.handwriting_card.isVisible()
        focus(main_window.general.autostart.indicator)
        old.indicator.click()
        delete_what_is_left()

        assert settings.handwriting is False and not handwriting()
        new = main_window.general.handwriting
        assert new is not old and not new.isChecked()
        assert main_window.pages.currentWidget() is main_window.general
        assert main_window.general.handwriting_card.isVisible()
        assert QApplication.focusWidget() is new.indicator
        # Back on, with the keys.
        QTest.keyClick(new.indicator, Qt.Key.Key_Space)
        delete_what_is_left()
        assert settings.handwriting is True and handwriting()
        newest = main_window.general.handwriting
        assert newest is not new and newest.isChecked()
        assert QApplication.focusWidget() is newest.indicator
    finally:
        use_handwriting(True)
        use_style("windows")
        use_fonts(strings.LANGUAGES[0])


def test_window_without_focus_writes_a_page_again_that_lacks_some_parts(
    main_window, use_language
):
    # The page of the records has nothing for what it was not given.
    assert main_window.records.export_button is None
    assert QApplication.focusWidget() is None
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert main_window.focusWidget() is None
    assert page_names(main_window) == ENGLISH_PAGES


def test_focus_on_the_name_of_a_page_stays_on_the_name_written_again(
    main_window, use_language
):
    main_window.show()
    select(main_window, "timing")
    focus(main_window.navigation.widget("timing"))
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert QApplication.focusWidget() is main_window.navigation.widget("timing")


def test_focus_on_the_name_of_another_page_stays_there(main_window, use_language):
    main_window.show()
    select(main_window, "timing")
    # As after the arrow keys, which do not open a page.
    focus(main_window.navigation.widget("texts"))
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert QApplication.focusWidget() is main_window.navigation.widget("texts")
    assert main_window.pages.currentWidget() is main_window.timing


def test_window_that_is_not_used_gets_no_focus_when_written_again(
    main_window, use_language
):
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert not any(main_window.navigation.widget(name).hasFocus() for name in PAGES)
    assert main_window.focusWidget() is None


def test_question_of_a_page_goes_away_with_it_and_does_nothing(main_window, use_language):
    main_window.show()
    answers = []
    page = main_window.options
    ask(page, QObject(page), "title", "text", "delete", lambda: answers.append(1))
    box = page.findChild(QMessageBox)
    assert box.isVisible()
    use_language("en")

    main_window.retranslate()
    delete_what_is_left()

    assert not isValid(box)
    assert answers == []


def test_pages_wait_for_the_window_of_windows_before_they_are_written_again(
    main_window, use_language
):
    before = pages_of(main_window)
    names = page_names(main_window)
    # As while a page waits for the file that the user chooses.
    main_window.file_dialog._dialog = object()
    use_language("en")

    main_window.retranslate()
    QTest.qWait(500)

    assert main_window.file_dialog.shown
    assert pages_of(main_window) == before
    assert page_names(main_window) == names
    main_window.file_dialog._dialog = None
    assert not main_window.file_dialog.shown
    QTest.qWait(500)
    assert page_names(main_window) == ENGLISH_PAGES
    # Once: what the user does in the new pages stays.
    after = pages_of(main_window)
    QTest.qWait(500)
    assert pages_of(main_window) == after
    assert all(isValid(page) for page in after)


def test_page_that_asks_for_the_language_is_there_until_it_has_finished(
    main_window, use_language
):
    main_window.show()
    select(main_window, "floating")
    page = main_window.floating
    seen = []

    def change_language():
        use_language("en")
        main_window.retranslate()
        # The page is still in the middle of what its switch started.
        seen.append((isValid(page), page.blur.isChecked(), main_window.floating is page))

    page.blur.checkedChanged.connect(change_language)

    page.blur.indicator.click()

    assert seen == [(True, True, False)]
    assert isValid(page)
    delete_what_is_left()
    assert not isValid(page)
    assert page_names(main_window) == ENGLISH_PAGES


@pytest.mark.parametrize("shown", ["options", "general"])
def test_records_are_not_read_for_a_page_that_is_not_shown(
    app, settings, registry, backups, use_language, shown
):
    loads = []
    window = MainWindow(
        settings,
        lambda limit: loads.append("records") or [],
        None,
        Autostart("GoDraw.exe", registry),
        lambda span: loads.append("sums") or {},
        lambda: loads.append("heat") or [],
        backups,
    )
    try:
        window.show()
        select(window, shown)
        QApplication.processEvents()
        del loads[:]
        use_language("en")

        window.retranslate()
        QApplication.processEvents()
        delete_what_is_left()

        assert loads == []
        assert window.pages.currentWidget() is getattr(window, shown)
        assert pages_of(window) == [getattr(window, name) for name in PAGES]
    finally:
        delete(window)


def test_records_are_read_once_when_their_page_is_written_again(
    app, settings, use_language
):
    loads = []
    window = MainWindow(settings, lambda limit: loads.append(limit) or [])
    try:
        window.show()
        QApplication.processEvents()
        del loads[:]
        use_language("en")

        window.retranslate()
        QApplication.processEvents()

        assert len(loads) == 1
    finally:
        delete(window)


def test_closing_collapses_the_texts_of_the_page_written_again(main_window, use_language):
    use_language("en")
    main_window.retranslate()
    main_window.show()
    click(main_window, "texts")
    page = main_window.texts
    card = next(iter(page.cards.values()))
    card.button.click()
    assert shown_texts(page)

    main_window.close()

    assert shown_texts(page) == []


# The navigation in other languages, whose names of pages are longer.


def room_for_names(window):
    """Return how wide the name on each button for a page may be, and is."""
    room = {}
    for name in window.navigation.items:
        button = window.navigation.widget(name)
        needed = button.fontMetrics().horizontalAdvance(button.text())
        # The library writes it 44 from the left, and leaves 13 at the right.
        room[name] = button.width() - 57, needed
    return room


def assert_names_fit(window, language):
    room = room_for_names(window)
    assert list(room) == PAGES
    for name, (allowed, needed) in room.items():
        assert needed <= allowed, (language, name)
    navigation = window.navigation
    width = navigation.width()
    assert window.pages.x() == width
    # The buttons leave 5 on both sides.
    assert {navigation.widget(name).width() for name in PAGES} == {width - 10}
    widest = max(needed for _, needed in room.values())
    if language == "zh_CN":
        # As it was drawn, with room to spare.
        assert width == 140
    else:
        # Only as wide as the longest name needs.
        assert width == widest + 67 > 140


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_names_of_pages_fit_in_a_window_made_in_a_language(
    app, settings, registry, backups, use_language, language
):
    use_language(language)
    autostart = Autostart("GoDraw.exe", registry)
    window = MainWindow(settings, lambda limit: [], None, autostart, backups=backups)
    try:
        window.show()
        QApplication.processEvents()
        assert_names_fit(window, language)
        # Also in the smallest window, where the pages keep what they need.
        window.resize(1, 1)
        QApplication.processEvents()
        assert_names_fit(window, language)
        page = window.pages.currentWidget()
        assert window.pages.width() >= page.minimumSizeHint().width()
        assert window.pages.geometry().right() == window.width() - 1
    finally:
        delete(window)


@pytest.mark.parametrize("language", ["en", "ja"])
def test_names_of_pages_fit_when_they_are_written_in_another_language(
    main_window, use_language, language
):
    main_window.show()
    QApplication.processEvents()
    assert_names_fit(main_window, "zh_CN")
    use_language(language)

    main_window.retranslate()
    QApplication.processEvents()

    assert_names_fit(main_window, language)
    # The pages are next to it, and as wide as the rest of the window.
    assert main_window.pages.geometry().right() == main_window.width() - 1
    page = main_window.pages.currentWidget()
    assert page.width() == main_window.pages.width()
    # And narrower again with shorter names.
    use_language("zh_CN")
    main_window.retranslate()
    QApplication.processEvents()
    assert_names_fit(main_window, "zh_CN")
    assert main_window.pages.geometry().right() == main_window.width() - 1


@pytest.mark.parametrize("language", strings.LANGUAGES)
@pytest.mark.parametrize("written_again", [False, True], ids=["made", "written again"])
def test_window_of_the_default_size_shows_the_whole_year_in_every_language(
    app, settings, registry, backups, use_language, language, written_again
):
    from datetime import date

    from godraw.heatmap import heat

    weeks = heat({}, date(2026, 12, 3))
    assert len(weeks) == 53
    # In this language from the start, or after the first one.
    use_language("zh_CN" if written_again else language)
    window = MainWindow(
        settings,
        lambda limit: [],
        None,
        Autostart("GoDraw.exe", registry),
        lambda span: {},
        lambda: weeks,
        backups,
    )
    try:
        window.show()
        # The screen of the tests is narrower.
        window.resize(godraw.main_window.DEFAULT_SIZE)
        QApplication.processEvents()
        if written_again:
            use_language(language)
            window.retranslate()
            QApplication.processEvents()
        assert window.width() == 1000
        squares = window.records.heat.squares
        assert squares.weeks == weeks
        # The wider navigation of longer names leaves enough for all of it.
        assert len(squares.shown()) == 53
    finally:
        delete(window)


@pytest.mark.parametrize("language", strings.LANGUAGES)
@pytest.mark.parametrize("focus", ["focus_hint", "focus_off", "focus_no_programs"])
def test_smallest_window_is_half_of_a_small_screen_in_every_language(
    app, settings, registry, backups, use_language, language, focus
):
    # What the widest card says, about the reminders, depends on these.
    if focus == "focus_off":
        settings.automatic_timing = False
    if focus == "focus_no_programs":
        settings.programs = ()
    use_language(language)
    autostart = Autostart("GoDraw.exe", registry)
    window = MainWindow(settings, lambda limit: [], None, autostart, backups=backups)
    try:
        window.show()
        select(window, "timing")
        assert STRINGS[f"timing.{focus}"] in {
            label.text() for label in window.timing.findChildren(QLabel)
        }
        window.resize(1, 1)
        QApplication.processEvents()
        # Half of a screen of 1920 at 150 % is 640 wide. Windows draws English
        # and Japanese up to 14 wider than the platform of the tests.
        assert window.width() <= 626, window.width()
        page = window.timing
        assert window.pages.width() >= page.minimumSizeHint().width()
    finally:
        delete(window)


@pytest.mark.parametrize("page", PAGES)
def test_navigation_is_as_wide_as_any_long_name_needs(main_window, monkeypatch, page):
    name = "A much longer name"
    monkeypatch.setitem(STRINGS, f"page.{page}", name)

    main_window.retranslate()
    main_window.show()
    QApplication.processEvents()

    button = main_window.navigation.widget(page)
    assert button.text() == name
    needed = button.fontMetrics().horizontalAdvance(name)
    assert button.width() - 57 == needed
    assert main_window.navigation.width() == needed + 67


def test_navigation_is_wider_for_the_longer_names_of_japanese(main_window, use_language):
    use_language("en")
    main_window.retranslate()
    english = main_window.navigation.width()
    use_language("ja")
    main_window.retranslate()
    assert main_window.navigation.width() > english > 140


def test_main_window_and_its_fields_have_the_accent_of_the_look(
    main_window, settings, set_accent, dark
):
    from godraw.fields import SpinField
    from godraw.options_page import NameField, OptionsPage
    from godraw.theme import use_style

    own = "#a5b09a" if dark else "#557a60"
    set_accent("#c04060")
    page = main_window.floating
    assert page.blur.indicator.lightCheckedColor.name() == "#c04060"
    try:
        use_style("godraw")
        main_window.restyle()
        # The pages are made again for the look.
        assert main_window.floating is not page
        page = main_window.floating
        for switch in (page.blur, page.hover_expand, page.top_when_drawing):
            assert switch.indicator.lightCheckedColor.name() == own
            assert switch.indicator.darkCheckedColor.name() == own
        item = main_window.navigation.widget("records")
        assert item.line_color.name() == own
        # Fields ask when they are drawn.
        assert NameField().focusedBorderColor().name() == own
        assert main_window.timing.findChild(SpinField).focusedBorderColor().name() == own
        # Pages that are made later, like for another language.
        main_window.retranslate()
        assert main_window.floating.blur.indicator.lightCheckedColor.name() == own
        assert main_window.options._accent.name() == own
        # Also a page that is not told the accent afterwards.
        alone = OptionsPage(settings)
        assert alone._accent.name() == own
        delete(alone)
    finally:
        use_style("windows")
    main_window.restyle()
    assert main_window.floating.blur.indicator.lightCheckedColor.name() == "#c04060"
    assert NameField().focusedBorderColor().name() == "#c04060"


# What looks for updates (F26).


@pytest.fixture
def updating(app, settings, registry, backups, uninstalls, monkeypatch, tmp_path):
    """The main window of a GoDraw 1.2.3 that was installed. GitHub would
    tell it of 1.3.0."""
    monkeypatch.setattr(godraw, "__version__", "1.2.3")
    monkeypatch.setattr(updates, "POLL_MS", 5)
    # Never among the temporary files of the user (conftest.py).
    checker = Updates(settings, Fetch("1.3.0"), folder=tmp_path / "temporary files")
    window = MainWindow(
        settings,
        lambda limit: RECORDS[:limit],
        None,
        Autostart("GoDraw.exe", registry),
        backups=backups,
        uninstall=uninstalls.append,
        updates=checker,
    )
    window.checker = checker
    yield window
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def check_for_updates(window):
    window.general.check_update.click()
    start = time.monotonic()
    while window.checker.checking and time.monotonic() - start < 5:
        QTest.qWait(5)
    assert not window.checker.checking


def test_godraw_that_was_not_installed_has_nothing_about_updates(main_window):
    main_window.show()
    click(main_window, "general")
    titles = [card.titleLabel.text() for card in main_window.general.findChildren(SettingBlock)]
    assert STRINGS["general.update"] not in titles
    assert STRINGS["general.update_auto"] not in titles


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_page_tells_of_a_newer_version_in_each_language(updating, use_language, language):
    updating.show()
    click(updating, "general")
    page = updating.general
    assert page.update_card.isVisible() and page.auto_update_card.isVisible()
    check_for_updates(updating)
    assert page.update_card.contentLabel.text() == "有新版本 1.3.0"
    # The pages are made again, and still know it.
    use_language(language)
    updating.retranslate()
    assert updating.general is not page
    page = updating.general
    newer = STRINGS["general.update_newer"].format(version="1.3.0")
    assert page.update_card.contentLabel.text() == newer
    assert page.update_card.titleLabel.text() == STRINGS["general.update"]
    assert page.install_update.isVisible() and not page.check_update.isVisible()
    assert page.install_update.text() == STRINGS["general.update_button"]
    assert page.update_notes.isVisible()
    assert page.update_notes.text() == STRINGS["general.update_notes"]
    assert page.auto_update_card.titleLabel.text() == STRINGS["general.update_auto"]


def test_updates_come_before_uninstalling_for_the_keyboard(updating, settings):
    updating.open()
    QApplication.processEvents()

    def press(key):
        # Like the keyboard, which the window gets first.
        QTest.keyClick(updating.windowHandle(), key)
        QApplication.processEvents()

    click(updating, "general")
    page = updating.general
    check_for_updates(updating)
    page.change_folder.setFocus()
    press(Qt.Key.Key_Tab)
    # The button of the newer version, which is there in place of the other.
    assert QApplication.focusWidget() is page.install_update
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.update_notes
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.auto_update.indicator
    press(Qt.Key.Key_Space)
    assert settings.update_check is False
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.uninstall
    # Nothing else on the page takes the keyboard.
    press(Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is updating.navigation.widget("general")


@pytest.mark.parametrize("name", PAGES)
def test_window_can_be_opened_with_a_page(main_window, name):
    main_window.showMinimized()
    main_window.open_page(name)
    assert main_window.isVisible() and not main_window.isMinimized()
    assert main_window.pages.currentWidget() is getattr(main_window, name)
    assert main_window.navigation.current == name
    # Again, while it is open with another one.
    other = PAGES[PAGES.index(name) - 1]
    main_window.open_page(other)
    assert main_window.pages.currentWidget() is getattr(main_window, other)
    assert main_window.navigation.current == other


def test_window_opens_as_it_is_for_a_page_that_it_does_not_have(app, settings):
    window = MainWindow(settings, lambda limit: RECORDS[:limit])
    try:
        click(window, "timing")
        window.open_page("general")
        assert window.isVisible()
        assert window.pages.currentWidget() is window.timing
        assert window.navigation.current == "timing"
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
