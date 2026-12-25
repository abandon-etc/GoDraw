import pytest
from helpers import click_at, contrast, wait_for_new_click
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QTextDocument, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QLabel,
    QMessageBox,
    QWidget,
)
from settings_files import (
    PROBLEMS,
    after_restart,
    in_use,
    open_settings,
    programs_after_restart,
    programs_content,
    saved_programs,
    says,
    wait_until_saved,
)

from godraw.controls import SettingBlock
from godraw.main_window import MainWindow
from godraw.options_page import Card, NameField
from godraw.programs import DEFAULT_PROGRAMS
from godraw.settings import (
    BREAK_MINUTES,
    IDLE_SECONDS,
    MAX_TITLE,
    REMIND_MINUTES,
    Settings,
)
from godraw.strings import STRINGS
from godraw.theme import use_dark

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new folder" / "settings.ini"


@pytest.fixture
def open_window(app):
    """Return a function that opens the window on the timing page."""
    windows = []

    def open_window(settings):
        window = MainWindow(settings, lambda limit: [])
        windows.append(window)
        window.pages.setCurrentWidget(window.timing)
        window.open()
        for _ in range(3):
            QApplication.processEvents()
        return window

    yield open_window
    for window in windows:
        window.close()
        window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def lines(manual, automatic):
    return (
        f"[General]\nmanual_timing={str(manual).lower()}\n"
        f"automatic_timing={str(automatic).lower()}\n"
    )


def timing(settings):
    return settings.manual_timing, settings.automatic_timing


def shown(page):
    """Return what is on, and check that the text says so too."""
    switches = page.manual, page.automatic
    for switch in switches:
        name = "settings.on" if switch.isChecked() else "settings.off"
        assert switch.label.text() == STRINGS[name]
    return tuple(switch.isChecked() for switch in switches)


def click(switch):
    QTest.mouseClick(switch.indicator, LEFT)


def record(settings):
    changes = []
    settings.changed.connect(
        lambda: changes.append((timing(settings), settings.unsaved))
    )
    return changes


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("automatic", [False, True])
def test_switches_show_and_change_only_their_setting(
    open_window, path, manual, automatic
):
    settings = open_settings(path, lines(manual, automatic))
    page = open_window(settings).timing
    assert shown(page) == timing(settings) == (manual, automatic)
    changes = record(settings)

    click(page.automatic)
    assert shown(page) == timing(settings) == (manual, not automatic)
    # It is saved at once.
    assert says(path, not automatic)
    click(page.manual)
    assert shown(page) == timing(settings) == (not manual, not automatic)
    # Each click changes it, also if they are quick.
    click(page.manual)
    click(page.manual)
    click(page.automatic)
    assert shown(page) == timing(settings) == (not manual, automatic)
    assert [after for after, _ in changes] == [
        (manual, not automatic),
        (not manual, not automatic),
        (manual, not automatic),
        (not manual, not automatic),
        (not manual, automatic),
    ]
    assert not page.unsaved.isVisible()
    assert says(path, automatic)


def test_everything_is_on_at_first(open_window, path):
    assert shown(open_window(open_settings(path)).timing) == (True, True)
    assert not path.exists()


def test_switches_follow_other_changes_without_changing_anything(open_window, path):
    settings = open_settings(path, lines(True, True))
    page = open_window(settings).timing
    changes = record(settings)
    for name, value, expected in (
        ("automatic_timing", False, (True, False)),
        ("manual_timing", False, (False, False)),
        ("transparency", 40, (False, False)),
        ("automatic_timing", True, (False, True)),
        ("manual_timing", True, (True, True)),
    ):
        setattr(settings, name, value)
        assert changes == [(expected, False)]
        assert shown(page) == expected
        changes.clear()

    # The user changed the file by hand, and this is read before it is saved.
    QApplication.processEvents()
    path.write_text(lines(False, False))
    settings.transparency = 41
    assert changes == [((False, False), False)]
    assert shown(page) == (False, False)


@pytest.mark.parametrize("automatic", [False, True])
def test_file_that_cannot_be_read_is_off_until_it_can_be_read(
    open_window, path, automatic
):
    path.parent.mkdir()
    path.write_text(lines(True, automatic))
    with in_use(path):
        settings = open_settings(path)
        page = open_window(settings).timing
        assert shown(page) == timing(settings) == (True, False)
        assert not page.unsaved.isVisible()
    changes = record(settings)
    # Now the file is read again. Automatic timing is shown when it is used.
    click(page.manual)
    assert changes == [((False, automatic), False)]
    assert shown(page) == timing(settings) == (False, automatic)


def test_automatic_timing_can_be_turned_on_if_the_file_was_damaged(open_window, path):
    settings = open_settings(path, "")
    page = open_window(settings).timing
    assert shown(page) == (True, False)
    click(page.automatic)
    assert shown(page) == timing(settings) == (True, True)
    assert not page.unsaved.isVisible()
    assert after_restart(path)[0]


@PROBLEMS
@pytest.mark.parametrize("automatic", [False, True])
def test_message_is_shown_until_automatic_timing_is_saved(
    open_window, path, problem, automatic
):
    settings = open_settings(path, lines(True, not automatic))
    page = open_window(settings).timing
    changes = record(settings)
    expected = (True, automatic)
    with problem(path):
        assert not page.unsaved.isVisible()
        click(page.automatic)
        # It is already used, and only not saved.
        assert shown(page) == timing(settings) == expected
        assert page.unsaved.isVisible()
        QTest.qWait(200)
        assert page.unsaved.isVisible()
        assert shown(page) == timing(settings) == expected
        assert changes == [(expected, False), (expected, True)]
    assert says(path, not automatic)
    wait_until_saved(settings)
    assert not page.unsaved.isVisible()
    assert shown(page) == timing(settings) == expected
    assert changes[2:] == [(expected, False)]
    assert after_restart(path)[0] == automatic


@PROBLEMS
@pytest.mark.parametrize("content", [None, b"", lines(True, True).encode()])
def test_automatic_timing_stays_off_if_the_file_changes_before_it_is_saved(
    open_window, path, problem, content
):
    settings = open_settings(path, lines(True, True))
    page = open_window(settings).timing
    with problem(path):
        click(page.automatic)
    assert page.unsaved.isVisible()
    path.unlink() if content is None else path.write_bytes(content)
    wait_until_saved(settings)
    assert shown(page) == timing(settings) == (True, False)
    assert not page.unsaved.isVisible()
    assert not after_restart(path)[0]


@PROBLEMS
def test_message_is_correct_if_it_is_changed_back(open_window, path, problem):
    settings = open_settings(path, lines(True, True))
    page = open_window(settings).timing
    with problem(path):
        click(page.automatic)
        assert page.unsaved.isVisible()
        click(page.automatic)
        assert shown(page) == timing(settings) == (True, True)
        # Then, the file is right, if it can be read.
        assert page.unsaved.isVisible() == settings.unsaved == (problem == in_use)
    wait_until_saved(settings)
    assert not page.unsaved.isVisible()


@PROBLEMS
def test_message_is_shown_when_the_window_opens_again(open_window, path, problem):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    page = window.timing
    with problem(path):
        click(page.automatic)
        window.close()
        window.open()
        assert page.unsaved.isVisible()
        # It can also be created later.
        assert open_window(settings).timing.unsaved.isVisible()
        window.close()
    wait_until_saved(settings)
    window.open()
    assert not page.unsaved.isVisible()


def geometry(widget, window):
    return QRect(widget.mapTo(window, QPoint()), widget.size())


def find_content(widget):
    # Everything that a user can see or click.
    kinds = QLabel, QAbstractButton, SettingBlock, Card
    return [w for w in widget.findChildren(QWidget) if isinstance(w, kinds)]


def visible_area(page):
    """Return where the part that can scroll is in the window."""
    return geometry(page.area.viewport(), page.window())


@pytest.mark.parametrize("width", [1, 720, 1800])
def test_nothing_else_moves_and_all_text_fits_when_the_message_is_shown(
    open_window, path, width
):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    page = window.timing

    def update():
        for _ in range(3):
            QApplication.processEvents()

    window.resize(width, 1)
    update()
    smallest = window.size()
    assert smallest.width() <= max(width, 640)
    window.resize(width, 520)
    update()
    others = [w for w in find_content(page.area.widget()) if w.isVisible()]
    before = [geometry(widget, window) for widget in others]
    assert len(before) >= 10

    settings.unsaved = True
    settings.changed.emit()
    update()
    assert [geometry(widget, window) for widget in others] == before
    assert window.size().height() == 520
    message = geometry(page.unsaved, window)
    # Below them, with the usual margin.
    assert message.top() - visible_area(page).bottom() - 1 == 4
    assert message.bottom() == window.rect().bottom() - 24
    assert message.width() == min(page.width() - 2 * 24, 1000)
    assert message.height() >= 48

    # Also in the smallest window with the message.
    for height in (520, 1):
        window.resize(width, height)
        update()
        assert window.height() <= 520
        message = geometry(page.unsaved, window)
        labels = page.unsaved.findChildren(QLabel)
        assert [label.text() for label in labels] == [
            STRINGS["timing.unsaved"],
            STRINGS["timing.unsaved_hint"],
        ]
        areas = [geometry(label, window) for label in labels]
        assert areas[0].bottom() < areas[1].top()
        for label, area in zip(labels, areas):
            assert window.rect().contains(area)
            assert message.contains(area)
            assert area.height() >= label.heightForWidth(area.width())
        for label in page.findChildren(QLabel):
            if label.isVisible() and label not in labels:
                fits = label.wordWrap() or label.width() >= label.sizeHint().width()
                assert fits, label.text()
            assert not visible_area(page).intersects(message)


def test_message_looks_like_an_error_of_windows(open_window, path, dark):
    settings = open_settings(path, lines(True, True))
    page = open_window(settings).timing
    settings.unsaved = True
    settings.changed.emit()
    QTest.qWait(50)
    message = page.unsaved
    title, text = message.findChildren(QLabel)
    # The values are from InfoBar_themeresources.xaml of WinUI.
    assert [x.font().pixelSize() for x in (title, text)] == [14, 14]
    assert title.font().weight() == QFont.Weight.DemiBold
    assert text.font().weight() == QFont.Weight.Normal
    assert title.mapTo(message, QPoint()).x() == 16 + 16 + 14
    image = message.grab().toImage()
    background = QColor("#442726" if dark else "#fde7e9")
    assert image.pixelColor(image.width() - 8, 8) == background
    # The icon is the only colored part.
    colored = [
        (x, y)
        for x in range(2, image.width() - 2)
        for y in range(2, image.height() - 2)
        if contrast(image.pixelColor(x, y), background) >= 3
        and image.pixelColor(x, y).saturation() > 60
    ]
    left, top = map(min, zip(*colored))
    right, bottom = map(max, zip(*colored))
    icon = QRect(16, 16, 16, 16)
    assert icon.contains(left, top) and icon.contains(right, bottom)
    assert right - left >= 10 and bottom - top >= 10
    for label in (title, text):
        area = QRect(label.mapTo(message, QPoint()), label.size())
        best = max(
            contrast(image.pixelColor(x, y), background)
            for x in range(area.left(), area.right())
            for y in range(area.top(), area.bottom())
        )
        assert best >= 4.5


def test_switches_have_the_margin_of_windows(open_window, path):
    window = open_window(open_settings(path))
    timing, floating = window.timing, window.floating
    for page, name in (
        (timing, "manual"),
        (timing, "automatic"),
        (timing, "follow"),
        (timing, "focus"),
        (timing, "centered"),
        (floating, "blur"),
        (floating, "hover_expand"),
    ):
        window.pages.setCurrentWidget(page)
        QApplication.processEvents()
        switch = getattr(page, name)
        # Like SettingsCard of the Windows Community Toolkit.
        assert switch.parentWidget().width() - switch.geometry().right() - 1 == 16


def test_only_the_empty_list_says_that_nothing_is_recorded(open_window, path):
    settings = open_settings(path, programs_content("a.exe"))
    window = open_window(settings)
    page = window.timing

    def said():
        update()
        return [
            label.text()
            for label in page.findChildren(QLabel)
            if label.isVisible() and "\u81ea\u52a8\u8bb0\u5f55" in label.text()
        ]

    # The cards of manual and automatic timing explain nothing.
    for switch in (page.manual, page.automatic):
        card = switch.parentWidget()
        assert isinstance(card, SettingBlock)
        assert not card.contentLabel.isVisible() and not card.contentLabel.text()
        assert card.height() == 70
    assert said() == []
    click(page.automatic)
    assert said() == []
    settings.programs = ()
    assert said() == [STRINGS["programs.empty"]]
    click(page.automatic)
    assert said() == [STRINGS["programs.empty"]]
    assert STRINGS["programs.empty"] == "名单为空，不会自动记录"
    settings.programs = ("b.exe",)
    assert said() == []


# The setting of each switch.
SETTINGS = {
    "manual": "manual_timing",
    "automatic": "automatic_timing",
    "follow": "manual_follows",
    "focus": "focus_mode",
    "centered": "remind_centered",
    "blur": "blur",
    "hover_expand": "hover_expand",
}


# Pressed on the first part, then moved to all of these, and released on the last.
@pytest.mark.parametrize(
    "button, moves, changed",
    [
        (LEFT, ["first"], True),
        (LEFT, ["second"], True),
        (LEFT, ["outside", "first"], True),
        (LEFT, ["outside"], False),
        (RIGHT, ["first"], False),
        (RIGHT, ["outside"], False),
        (Qt.MouseButton.MiddleButton, ["first"], False),
    ],
)
@pytest.mark.parametrize("parts", [("label", "indicator"), ("indicator", "label")])
@pytest.mark.parametrize(
    "name",
    ["manual", "automatic", "follow", "focus", "centered", "blur", "hover_expand"],
)
def test_only_a_click_changes_a_switch(
    open_window, path, name, parts, button, moves, changed
):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    page = window.timing if hasattr(window.timing, name) else window.floating
    window.pages.setCurrentWidget(page)
    QApplication.processEvents()
    switch = getattr(page, name)
    if page is window.timing:
        page.area.ensureWidgetVisible(switch)
        update()
    places = {"outside": QPoint(window.width() // 2, window.height() - 5)}
    for key, part in zip(("first", "second"), parts):
        widget = getattr(switch, part)
        places[key] = widget.mapTo(window, widget.rect().center())

    before = switch.isChecked()
    assert getattr(settings, SETTINGS[name]) == before
    changes = record(settings)
    # As a real mouse would do, so that Qt decides who gets the events.
    handle = window.windowHandle()
    QTest.mousePress(handle, button, pos=places["first"])
    for move in moves:
        QTest.mouseMove(handle, places[move])
    QTest.mouseRelease(handle, button, pos=places[moves[-1]])
    assert switch.isChecked() == (before != changed)
    assert getattr(settings, SETTINGS[name]) == (before != changed)
    assert bool(changes) == changed
    # It does not look as if it is still pressed.
    assert not switch.indicator.isDown()


def test_switches_can_be_used_with_the_keyboard(open_window, path):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    page = window.timing
    handle = window.windowHandle()
    page.manual.indicator.setFocus()
    assert QApplication.focusWidget() is page.manual.indicator
    QTest.keyClick(handle, Qt.Key.Key_Space)
    assert shown(page) == timing(settings) == (False, True)
    QTest.keyClick(handle, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is page.automatic.indicator
    QTest.keyClick(handle, Qt.Key.Key_Space)
    assert shown(page) == timing(settings) == (False, False)
    assert says(path, False)
    QTest.keyClick(handle, Qt.Key.Key_Backtab)
    assert QApplication.focusWidget() is page.manual.indicator
    page.focus.indicator.setFocus()
    for expected in (True, False):
        QTest.keyClick(handle, Qt.Key.Key_Space)
        assert page.focus.isChecked() == settings.focus_mode == expected
    page.centered.indicator.setFocus()
    for expected in (True, False):
        QTest.keyClick(handle, Qt.Key.Key_Space)
        assert page.centered.isChecked() == settings.remind_centered == expected
    assert shown(page) == timing(settings) == (False, False)
    assert not settings.focus_mode
    names = [page.manual, page.automatic, page.follow, page.focus, page.centered]
    names += [window.floating.blur, window.floating.hover_expand]
    assert [switch.indicator.accessibleName() for switch in names] == [
        STRINGS["timing.manual"],
        STRINGS["timing.automatic"],
        STRINGS["timing.follow"],
        STRINGS["timing.focus"],
        STRINGS["timing.remind_centered"],
        STRINGS["settings.blur"],
        STRINGS["settings.hover_expand"],
    ]


@pytest.mark.parametrize(
    "name",
    ["manual", "automatic", "follow", "focus", "centered", "blur", "hover_expand"],
)
@pytest.mark.parametrize("inactive", [False, True])
def test_hidden_switches_do_not_react_to_keys(open_window, path, name, inactive):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    page = window.timing if hasattr(window.timing, name) else window.floating
    window.pages.setCurrentWidget(page)
    QApplication.processEvents()
    switch = getattr(page, name)
    switch.indicator.setFocus()
    other = QWidget()
    if inactive:
        # Then, Qt does not move the focus when the page changes.
        other.show()
        other.activateWindow()
        QApplication.processEvents()
    window.pages.setCurrentWidget(window.options)
    window.activateWindow()
    QApplication.processEvents()
    before = [getattr(settings, setting) for setting in SETTINGS.values()]
    changes = record(settings)
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Select):
        QTest.keyClick(window.windowHandle(), key)
        QTest.keyClick(switch.indicator, key)
    assert [getattr(settings, setting) for setting in SETTINGS.values()] == before
    assert not changes
    assert not switch.indicator.isDown()
    # Other keys still work, for example to move the focus to what is visible.
    switch.indicator.setFocus()
    QTest.keyClick(switch.indicator, Qt.Key.Key_Tab)
    assert window.focusWidget().isVisible()
    other.close()


@pytest.mark.parametrize("width", [1, 720, 1800])
def test_message_also_fits_if_it_appears_in_a_low_window(open_window, path, width):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    window.resize(width, 1)
    QApplication.processEvents()
    # There is not much space for the message yet.
    assert window.pages.height() < 290
    settings.unsaved = True
    settings.changed.emit()
    for _ in range(3):
        QApplication.processEvents()
    for label in window.timing.unsaved.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width())
        assert window.rect().contains(geometry(label, window))


@pytest.mark.parametrize("width", [1, 720, 1800])
def test_message_is_only_as_high_as_its_text(open_window, path, width):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    window.resize(width, 520)
    QApplication.processEvents()
    settings.unsaved = True
    settings.changed.emit()
    for _ in range(3):
        QApplication.processEvents()
    message = window.timing.unsaved
    assert message.height() == max(48, message.heightForWidth(message.width()))
    # So the title is next to the icon.
    title = message.findChildren(QLabel)[0]
    assert title.mapTo(message, QPoint()).y() == 14


NAMES = ("a.exe", "b.exe", "c.exe")
MANY = tuple(f"program {number}.exe" for number in range(100))
WIDE = tuple(
    251 * char + ".exe" for char in ("W", "i", chr(0x6F2B), chr(0x1F600), "&")
)


def update():
    for _ in range(3):
        QApplication.processEvents()


def listed(page):
    """Return the programs, from top to bottom."""
    update()
    rows = page.programs.rows
    assert all(row.isVisible() for row in rows)
    content = page.area.widget()
    tops = [row.mapTo(content, QPoint()).y() for row in rows]
    assert tops == sorted(set(tops))
    # It only says that it is empty if it is.
    assert page.programs.empty.isVisible() == (not rows)
    return tuple(row.name for row in rows)


def watch_programs(settings):
    changes = []
    settings.changed.connect(lambda: changes.append(settings.programs))
    return changes


def test_programs_are_listed_and_follow_other_changes(open_window, path):
    settings = open_settings(path)
    page = open_window(settings).timing
    assert listed(page) == settings.programs == DEFAULT_PROGRAMS
    changes = watch_programs(settings)
    lists = [NAMES, NAMES[::-1], ("b.exe",), (), MANY, (*NAMES, "d.exe"), ()]
    for programs in lists:
        settings.programs = programs
        assert listed(page) == settings.programs == programs
        for row in page.programs.rows:
            tooltip = QTextDocument()
            tooltip.setHtml(row.label.toolTip())
            assert row.label.text() == tooltip.toPlainText() == row.name
    # Showing them does not save them again.
    assert changes == lists


def test_page_follows_what_the_file_changed_when_the_window_closes(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    page = window.timing
    assert listed(page) == NAMES
    assert shown(page)[1]
    larger = window.size() + QSize(20, 30)
    window.resize(larger)
    update()
    # The user changed the file by hand, or an old copy was restored. Closing
    # keeps the size of the window, and Qt reads the file again for that.
    path.write_text(programs_content("b.exe", "c.exe", automatic="false"))
    window.close()
    assert settings.main_size == larger
    assert (settings.automatic_timing, settings.programs) == (False, ("b.exe", "c.exe"))
    # Already while it is hidden.
    assert tuple(row.name for row in page.programs.rows) == ("b.exe", "c.exe")
    assert not page.automatic.isChecked()
    window.open()
    assert listed(page) == ("b.exe", "c.exe")
    assert not shown(page)[1]


def test_switch_follows_what_the_file_changed_when_the_window_closes(
    open_window, path
):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    page = window.timing
    assert shown(page) == (True, True)
    window.resize(window.size() + QSize(20, 30))
    update()
    # Only manual timing, so automatic timing and its programs are the same.
    path.write_text(programs_content(*NAMES) + "manual_timing=false\n")
    changes = record(settings)
    window.close()
    assert changes == [((False, True), False)]
    # Already while it is hidden.
    assert not page.manual.isChecked()
    assert page.automatic.isChecked()
    window.open()
    assert shown(page) == (False, True)
    assert listed(page) == NAMES


def test_rows_stay_the_same_if_only_others_change(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    page = open_window(settings).timing
    first, second, third = rows = [*page.programs.rows]
    settings.transparency = 20
    settings.automatic_timing = False
    settings.programs = NAMES
    assert page.programs.rows == rows
    third.delete_button.setFocus()
    settings.programs = ("c.exe", "d.exe", "a.exe")
    assert listed(page) == settings.programs
    assert [page.programs.rows[0], page.programs.rows[2]] == [third, first]
    assert not second.isVisible()
    assert page.window().focusWidget() is third.delete_button


def test_programs_in_the_file_can_be_found_later(open_window, path):
    path.parent.mkdir()
    path.write_text(programs_content("a.exe"))
    with in_use(path):
        page = open_window(settings := open_settings(path)).timing
        # It cannot be known now. The text says that this can be the reason.
        assert listed(page) == ()
        assert shown(page) == (True, False)
    click(page.automatic)
    assert listed(page) == settings.programs == ("a.exe",)
    assert shown(page) == (True, True)


def texts(page):
    return [label.text() for label in page.findChildren(QLabel) if label.isVisible()]


def test_page_explains_the_list(open_window, path):
    settings = open_settings(path)
    page = open_window(settings).timing
    for programs in (DEFAULT_PROGRAMS, ()):
        settings.programs = programs
        update()
        for name in ("programs.title", "programs.hint"):
            assert STRINGS[name] in texts(page)
        assert (STRINGS["programs.empty"] in texts(page)) == (not programs)
        # Programs can be added, but not renamed.
        buttons = [b for b in page.findChildren(QAbstractButton) if b.isVisible()]
        labels = [b.text() for b in buttons if b.text()]
        assert labels.count(STRINGS["options.delete"]) == len(programs)
        assert labels.count(STRINGS["options.add"]) == 1
        assert STRINGS["options.rename"] not in labels
    # They do not say any more that programs cannot be added.
    for name in ("programs.hint", "programs.delete_text"):
        assert "\u8fd8\u4e0d\u80fd\u6dfb\u52a0" not in STRINGS[name]


@pytest.mark.parametrize("name", ["hint", "empty"])
def test_explanations_are_readable(open_window, path, dark, name):
    settings = open_settings(path, programs_content())
    window = open_window(settings)
    page = window.timing
    (label,) = [
        x for x in page.findChildren(QLabel) if x.text() == STRINGS[f"programs.{name}"]
    ]
    page.area.ensureWidgetVisible(label)
    update()
    area = geometry(label, window)
    image = window.grab(area).toImage()
    colors = {
        image.pixelColor(x, y).rgb(): image.pixelColor(x, y)
        for x in range(image.width())
        for y in range(image.height())
    }
    background = image.pixelColor(image.width() - 1, image.height() - 1)
    assert max(contrast(color, background) for color in colors.values()) >= 4.5


def find_question(page):
    (box,) = page.window().findChildren(QMessageBox)
    assert box.isVisible()
    # The floating window can still be used, for example to pause the timer.
    assert box.windowModality() == Qt.WindowModality.WindowModal
    return box


def no_question(page):
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return page.window().findChildren(QMessageBox) == []


def answer_question(page, name, answer):
    update()
    box = find_question(page)
    assert box.textFormat() == Qt.TextFormat.PlainText
    assert box.text() == STRINGS["programs.delete_title"].format(name=name)
    assert box.informativeText() == STRINGS["programs.delete_text"]
    # The safe one is last, and is used by default.
    buttons = sorted(box.buttons(), key=lambda b: b.mapTo(box, QPoint()).x())
    assert [button.text() for button in buttons] == [
        STRINGS["options.delete"],
        STRINGS["options.cancel"],
    ]
    assert box.defaultButton() is box.escapeButton() is buttons[1]
    if answer == "delete":
        buttons[0].click()
    elif answer == "cancel":
        buttons[1].click()
    elif answer == "escape":
        QTest.keyClick(box, Qt.Key.Key_Escape)
    else:
        # Otherwise, the app could not exit.
        assert box.close()
    update()
    assert no_question(page)


@pytest.mark.parametrize("answer", ["delete", "cancel", "escape", "close"])
@pytest.mark.parametrize("index", [0, 1, 2])
def test_deleting_a_program_has_to_be_confirmed(open_window, path, answer, index):
    names = ["<b>&amp; {name}.exe", "a b, c;#%.exe", "\u753b.exe"]
    # These characters cannot be in a file name.
    names[0] = names[0].replace("<", "(").replace(">", ")")
    settings = open_settings(path, programs_content(*names))
    page = open_window(settings).timing
    content = path.read_bytes()
    changes = watch_programs(settings)
    row = page.programs.rows[index]
    row.delete_button.setFocus()
    row.delete_button.click()
    assert listed(page) == settings.programs == tuple(names)
    answer_question(page, names[index], answer)
    if answer != "delete":
        assert not changes and path.read_bytes() == content
        assert listed(page) == settings.programs == tuple(names)
        assert page.programs.rows[index] is row
        assert page.window().focusWidget() is row.delete_button
        return
    del names[index]
    assert changes == [tuple(names)]
    assert listed(page) == settings.programs == tuple(names)
    assert saved_programs(path) == names
    assert programs_after_restart(path) == (True, tuple(names))
    # The next one, or the last one.
    focused = page.programs.rows[min(index, 1)]
    assert page.window().focusWidget() is focused.delete_button


def test_all_programs_can_be_deleted(open_window, path):
    settings = open_settings(path)
    page = open_window(settings).timing
    for count in range(len(DEFAULT_PROGRAMS), 0, -1):
        name = page.programs.rows[0].name
        page.programs.rows[0].delete_button.setFocus()
        page.programs.rows[0].delete_button.click()
        answer_question(page, name, "delete")
        assert len(listed(page)) == count - 1
        # The keyboard can always be used to continue.
        assert page.window().focusWidget().isVisible()
    assert listed(page) == settings.programs == ()
    assert page.window().focusWidget() is page.programs.add_button
    assert programs_after_restart(path) == (True, ())
    assert not open_window(open_settings(path)).timing.programs.rows


def test_only_this_program_is_deleted_if_others_change(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    page = open_window(settings).timing
    for name, programs, expected in (
        # For example, the user also changes the file by hand.
        ("b.exe", ("c.exe", "b.exe"), ("c.exe",)),
        ("c.exe", ("x.exe",), ("x.exe",)),
    ):
        (row,) = [row for row in page.programs.rows if row.name == name]
        row.delete_button.click()
        settings.programs = programs
        answer_question(page, name, "delete")
        assert listed(page) == settings.programs == expected
        assert programs_after_restart(path) == (True, expected)


@pytest.mark.parametrize("size", [QSize(1, 1), QSize(720, 520), QSize(1800, 900)])
@pytest.mark.parametrize("unsaved", [False, True])
@pytest.mark.parametrize("names", [(), NAMES, MANY, WIDE])
def test_everything_fits_and_can_be_reached(open_window, path, size, unsaved, names):
    settings = open_settings(path, programs_content(*names))
    window = open_window(settings)
    page = window.timing
    settings.unsaved = unsaved
    settings.changed.emit()
    window.resize(size)
    update()
    assert window.width() <= max(size.width(), 640)
    assert window.height() <= max(size.height(), 400)
    content, viewport = page.area.widget(), page.area.viewport()
    assert content.width() == viewport.width()
    for widget in find_content(page.area.widget()):
        if not widget.isVisible():
            continue
        area = geometry(widget, content)
        assert content.rect().contains(area), widget
        if isinstance(widget, QLabel) and widget.text() not in names:
            needed = widget.sizeHint().width()
            if widget.wordWrap():
                assert widget.height() >= widget.heightForWidth(widget.width())
            elif "\u2026" not in widget.text():
                assert widget.width() >= needed, widget.text()
    for row in page.programs.rows:
        assert row.height() == 68
        page.area.ensureWidgetVisible(row.delete_button, 0, 0)
        button = geometry(row.delete_button, window)
        assert visible_area(page).contains(button)
        assert not (unsaved and geometry(page.unsaved, window).intersects(button))
        assert row.rect().contains(geometry(row.delete_button, row))
        assert row.label.toolTip()
    if unsaved:
        assert window.rect().contains(geometry(page.unsaved, window))


@pytest.mark.parametrize("name", WIDE)
def test_long_names_are_shortened_in_the_question(open_window, path, name):
    settings = open_settings(path, programs_content("a.exe", name))
    page = open_window(settings).timing
    page.programs.rows[1].delete_button.click()
    update()
    short = name[:20] + "\u2026" + name[-19:]
    box = find_question(page)
    assert box.width() <= 1000
    for button in box.buttons():
        assert box.rect().contains(geometry(button, box))
    answer_question(page, short, "delete")
    assert listed(page) == settings.programs == ("a.exe",)


def test_names_are_only_shortened_if_they_are_too_long(open_window, path):
    names = 36 * "a" + ".exe", 37 * "a" + ".exe"
    page = open_window(open_settings(path, programs_content(*names))).timing
    page.programs.rows[0].delete_button.click()
    answer_question(page, names[0], "cancel")
    page.programs.rows[1].delete_button.click()
    answer_question(page, 20 * "a" + "\u2026" + 15 * "a" + ".exe", "cancel")


def scroll_to_the_end(page):
    bar = page.area.verticalScrollBar()
    bar.setValue(bar.maximum())
    update()
    return bar


@pytest.mark.parametrize("height", [300, 520])
@pytest.mark.parametrize("names", [DEFAULT_PROGRAMS, MANY])
@pytest.mark.parametrize("at_the_end", [False, True])
def test_nothing_moves_when_the_message_appears_or_disappears(
    open_window, path, height, names, at_the_end
):
    # Otherwise, a click could turn automatic timing off by accident.
    settings = open_settings(path, programs_content(*names))
    window = open_window(settings)
    page = window.timing
    window.resize(720, height)
    update()

    def places():
        return [geometry(w, window) for w in find_content(page.area.widget())]

    bar = page.area.verticalScrollBar()
    ends = []
    for unsaved in (True, False, True, False, True, False):
        if at_the_end:
            scroll_to_the_end(page)
        before = places()
        settings.unsaved = unsaved
        settings.changed.emit()
        update()
        assert page.unsaved.isVisible() == unsaved
        assert places() == before
        # Later changes also move nothing.
        settings.transparency += 1
        update()
        assert places() == before
        ends.append(bar.maximum())
        if at_the_end and not unsaved:
            # There is not more space than needed.
            assert bar.value() == bar.maximum()
    # Nor does it grow.
    assert len(set(ends[::2])) == len(set(ends[1::2])) == 1
    # The space is only there as long as the page is.
    window.pages.setCurrentWidget(window.floating)
    update()
    window.pages.setCurrentWidget(page)
    update()
    last = page.programs.rows[-1]
    scroll_to_the_end(page)
    assert geometry(last, window).bottom() == window.rect().bottom() - 24
    assert bar.maximum() == page.area.widget().height() - page.area.height()


def show_message(settings, unsaved):
    settings.unsaved = unsaved
    settings.changed.emit()
    update()


@pytest.mark.parametrize("change", ["size", "list"])
def test_space_is_removed_if_the_size_or_the_list_changes(open_window, path, change):
    names = NAMES[:1] if change == "size" else MANY[:30]
    settings = open_settings(path, programs_content(*names))
    window = open_window(settings)
    page = window.timing
    window.resize(720, 1300 if change == "size" else 900)
    update()
    show_message(settings, True)
    scroll_to_the_end(page)
    show_message(settings, False)
    if change == "size":
        window.resize(720, 900)
    else:
        settings.programs = NAMES[:1]
    assert listed(page) == NAMES[:1]
    # Everything fits without scrolling, and can be seen.
    assert page.area.verticalScrollBar().maximum() == 0
    button = geometry(page.programs.rows[0].delete_button, window)
    assert visible_area(page).contains(button)


def test_nothing_moves_if_the_list_changed_before_the_message_appears(
    open_window, path
):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    page = window.timing
    window.resize(720, 520)
    update()
    for unsaved in (True, False):
        show_message(settings, unsaved)
        scroll_to_the_end(page)
    settings.programs = NAMES[:1]
    update()
    scroll_to_the_end(page)
    before = geometry(page.focus.indicator, window)
    assert visible_area(page).contains(before)
    show_message(settings, True)
    assert geometry(page.focus.indicator, window) == before


@pytest.mark.parametrize("value", [0, 100])
def test_there_is_no_extra_space_if_it_is_not_at_the_end(open_window, path, value):
    settings = open_settings(path, programs_content(*MANY))
    page = open_window(settings).timing
    bar = page.area.verticalScrollBar()
    bar.setValue(value)
    update()
    before = bar.value(), bar.maximum()
    assert bar.value() == value < bar.maximum()
    for unsaved in (True, False):
        show_message(settings, unsaved)
    assert (bar.value(), bar.maximum()) == before


def test_there_is_no_extra_space_if_the_message_disappears_on_another_page(
    open_window, path
):
    settings = open_settings(path, programs_content(*MANY))
    window = open_window(settings)
    page = window.timing
    bar = page.area.verticalScrollBar()
    end = bar.maximum()
    show_message(settings, True)
    scroll_to_the_end(page)
    assert bar.value() > end
    window.pages.setCurrentWidget(window.floating)
    update()
    show_message(settings, False)
    window.pages.setCurrentWidget(page)
    update()
    assert bar.value() == bar.maximum() == end


def test_page_only_scrolls_if_needed(open_window, path):
    settings = open_settings(path, programs_content("a.exe"))
    window = open_window(settings)
    window.resize(720, 1000)
    update()
    settings.transparency += 1
    update()
    window.resize(720, 900)
    update()
    assert window.timing.area.verticalScrollBar().maximum() == 0
    # Not with less.
    window.resize(720, 520)
    update()
    assert window.timing.area.verticalScrollBar().maximum() > 0


@PROBLEMS
def test_deleted_programs_stay_deleted_if_they_cannot_be_saved(
    open_window, path, problem
):
    settings = open_settings(path, programs_content(*MANY))
    window = open_window(settings)
    page = window.timing
    scroll_to_the_end(page)
    with problem(path):
        page.programs.rows[-1].delete_button.click()
        answer_question(page, MANY[-1], "delete")
        assert listed(page) == settings.programs == MANY[:-1]
        # It can also be seen while the page is scrolled.
        assert page.unsaved.isVisible()
        assert window.rect().contains(geometry(page.unsaved, window))
        QTest.qWait(100)
        assert listed(page) == MANY[:-1] and page.unsaved.isVisible()
    assert saved_programs(path) == [*MANY]
    wait_until_saved(settings)
    update()
    assert not page.unsaved.isVisible()
    assert listed(page) == settings.programs == MANY[:-1]
    assert programs_after_restart(path) == (True, MANY[:-1])


@pytest.mark.parametrize(
    "lost", [None, b"", bytes(200), programs_content(*NAMES).encode()]
)
def test_deleted_programs_stay_deleted_if_the_file_changes(open_window, path, lost):
    settings = open_settings(path, programs_content(*NAMES))
    page = open_window(settings).timing
    page.programs.rows[0].delete_button.click()
    answer_question(page, "a.exe", "delete")
    path.unlink() if lost is None else path.write_bytes(lost)
    click(page.manual)
    update()
    assert listed(page) == settings.programs == NAMES[1:]
    assert programs_after_restart(path) == (True, NAMES[1:])


def center(widget):
    return widget.mapToGlobal(widget.rect().center())


def show_first_program(page):
    """Scroll until the button of the first program can be clicked, and return it."""
    button = page.programs.rows[0].delete_button
    page.area.ensureWidgetVisible(button)
    update()
    assert visible_area(page).contains(geometry(button, page.window()))
    return button


def move_question(page, text, position):
    """Move the question, like a user, until this button is there."""
    box = find_question(page)
    (button,) = [b for b in box.buttons() if b.text() == STRINGS[text]]
    box.move(box.pos() + position - center(button))
    update()
    assert center(button) == position
    return box


@pytest.mark.parametrize("answer", ["options.delete", "options.cancel"])
def test_quick_clicks_do_not_answer_the_question(open_window, path, answer):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    # The question must fit on the screen.
    window.move(200, 200)
    page = window.timing
    position = center(show_first_program(page))
    click_at(window, window.mapFromGlobal(position))
    box = move_question(page, answer, position)
    for _ in range(2):
        click_at(box, box.mapFromGlobal(position))
        assert find_question(page) is box
        assert listed(page) == settings.programs == NAMES

    wait_for_new_click()
    click_at(box, box.mapFromGlobal(position))
    assert no_question(page)
    expected = NAMES[1:] if answer == "options.delete" else NAMES
    assert listed(page) == settings.programs == expected


@pytest.mark.parametrize("answer", ["options.delete", "options.cancel"])
@pytest.mark.parametrize("send", [QTest.mouseClick, QTest.mouseDClick])
@pytest.mark.parametrize(
    "below",
    [
        "manual",
        "automatic",
        "focus",
        "centered",
        "manual text",
        "automatic text",
        "focus text",
        "centered text",
        "delete",
    ],
)
def test_quick_clicks_on_the_question_do_not_reach_the_page(
    open_window, path, answer, send, below
):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    # The question must fit on the screen.
    window.move(200, 200)
    page = window.timing
    if below == "delete":
        target = show_first_program(page)
    else:
        switch = getattr(page, below.split()[0])
        target = switch.label if "text" in below else switch.indicator
        page.area.ensureWidgetVisible(switch)
        update()
        assert visible_area(page).contains(geometry(target, window))
    position = center(target)
    page.programs.rows[2].delete_button.click()
    update()
    box = move_question(page, answer, position)
    click_at(box, box.mapFromGlobal(position))
    assert no_question(page)
    expected = NAMES[:2] if answer == "options.delete" else NAMES
    for _ in range(2):
        click_at(window, window.mapFromGlobal(position), send)
        assert no_question(page)
        assert listed(page) == settings.programs == expected
        assert shown(page) == timing(settings) == (True, True)
        assert not page.focus.isChecked() and not settings.focus_mode
        assert not page.centered.isChecked() and not settings.remind_centered
        switches = page.manual, page.automatic, page.follow, page.focus, page.centered
        for switch in switches:
            assert not switch.indicator.isDown()

    # Later, the same place can be clicked.
    wait_for_new_click()
    click_at(window, window.mapFromGlobal(position))
    if below == "delete":
        find_question(page)
    else:
        assert shown(page) == (
            "manual" not in below,
            "automatic" not in below,
        )
        assert page.focus.isChecked() == settings.focus_mode == ("focus" in below)
        centered = "centered" in below
        assert page.centered.isChecked() == settings.remind_centered == centered


@pytest.mark.parametrize("parts", [("label", "indicator"), ("indicator", "label")])
def test_every_quick_click_on_a_switch_counts(open_window, path, parts):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    for count in range(1, 7):
        part = getattr(page.automatic, parts[count % 2])
        click_at(window, window.mapFromGlobal(center(part)))
        assert shown(page) == timing(settings) == (True, count % 2 == 0)
    # Also on another one right afterwards.
    click_at(window, window.mapFromGlobal(center(page.manual.indicator)))
    assert shown(page) == timing(settings) == (False, True)
    for count in range(1, 7):
        part = getattr(page.focus, parts[count % 2])
        click_at(window, window.mapFromGlobal(center(part)))
        assert page.focus.isChecked() == settings.focus_mode == (count % 2 == 1)
    page.area.ensureWidgetVisible(page.centered)
    update()
    for count in range(1, 7):
        part = getattr(page.centered, parts[count % 2])
        click_at(window, window.mapFromGlobal(center(part)))
        checked = count % 2 == 1
        assert page.centered.isChecked() == settings.remind_centered == checked
    assert shown(page) == timing(settings) == (False, True)
    assert not page.focus.isChecked() and not settings.focus_mode


@pytest.mark.parametrize("first, second", [(LEFT, RIGHT), (RIGHT, LEFT)])
@pytest.mark.parametrize("below", ["delete", "label", "indicator"])
def test_two_mouse_buttons_can_be_used_at_once(
    open_window, path, below, first, second
):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    # The question must fit on the screen.
    window.move(200, 200)
    page = window.timing
    if below == "delete":
        target = show_first_program(page)
    else:
        target = getattr(page.automatic, below)
    position = center(target)

    def click_with_both(released):
        place = window.mapFromGlobal(position)
        for button in (LEFT, RIGHT):
            QTest.mousePress(window.windowHandle(), button, pos=place)
        for button in released:
            QTest.mouseRelease(window.windowHandle(), button, pos=place)
        update()
        assert not page.automatic.indicator.isDown()
        assert not any(row.delete_button.isDown() for row in page.programs.rows)

    # The left one still counts.
    click_with_both([first, second])
    if below == "delete":
        answer_question(page, "a.exe", "cancel")
    else:
        assert shown(page) == timing(settings) == (True, False)
    wait_for_new_click()

    # Neither counts where a question was closed.
    before = timing(settings)
    page.programs.rows[2].delete_button.click()
    update()
    box = move_question(page, "options.cancel", position)
    click_at(box, box.mapFromGlobal(position))
    assert no_question(page)
    click_with_both([first, second])
    assert no_question(page)
    assert shown(page) == timing(settings) == before
    assert listed(page) == settings.programs == NAMES


def press(window, key, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(window.windowHandle(), key, modifier)
    update()


def test_tab_goes_from_top_to_bottom(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    page = window.timing
    # Also after others were added, removed and moved.
    for programs in (NAMES, ("c.exe", "x.exe", "a.exe"), (), MANY[:30]):
        settings.programs = programs
        update()
        expected = [page.manual.indicator, page.automatic.indicator]
        expected += [page.idle_box, page.break_box, page.follow.indicator]
        expected += [page.focus.indicator, page.remind_box]
        expected += [page.title_field, page.centered.indicator]
        expected += [page.programs.add_button]
        expected += [row.delete_button for row in page.programs.rows]
        # Also from top to bottom on the page.
        content = page.area.widget()
        tops = [geometry(widget, content).top() for widget in expected[:10]]
        assert tops == sorted(set(tops))
        expected[0].setFocus()
        for widget in expected[1:]:
            press(window, Qt.Key.Key_Tab)
            assert window.focusWidget() is widget
            # It is scrolled to it.
            assert visible_area(page).contains(geometry(widget, window))
        for widget in reversed(expected[:-1]):
            press(window, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
            assert window.focusWidget() is widget


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return])
@pytest.mark.parametrize("delete", [False, True])
def test_programs_can_be_deleted_with_the_keyboard(open_window, path, key, delete):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    page = window.timing
    page.programs.rows[1].delete_button.setFocus()
    press(window, Qt.Key.Key_Space)
    box = find_question(page)
    box.activateWindow()
    update()
    # By default, nothing is deleted.
    assert box.focusWidget().text() == STRINGS["options.cancel"]
    if delete:
        press(box, Qt.Key.Key_Tab)
        assert box.focusWidget().text() == STRINGS["options.delete"]
    press(box, key)
    assert no_question(page)
    expected = ("a.exe", "c.exe") if delete else NAMES
    assert listed(page) == settings.programs == expected
    assert programs_after_restart(path) == (True, expected)
    assert window.focusWidget() is page.programs.rows[1].delete_button


def test_hidden_programs_do_not_react_to_keys(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    button = window.timing.programs.rows[0].delete_button
    button.setFocus()
    window.pages.setCurrentWidget(window.options)
    update()
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
        QTest.keyClick(button, key)
        press(window, key)
        assert no_question(window.timing)


def test_changed_lists_are_never_painted_in_the_wrong_place(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    # So that the list can be seen.
    window.resize(720, 900)
    update()
    page = window.timing
    content = page.area.widget()

    def places():
        widgets = find_content(page.area.widget())
        return {w: geometry(w, content) for w in widgets if w.isVisible()}

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                painted.append(places())
            return False

    painted = []
    event_filter = Filter()
    for widget in (page.area.viewport(), content, page.programs):
        widget.installEventFilter(event_filter)
    for programs in (("a.exe",), (), NAMES, NAMES[::-1], (*NAMES, "d.exe"), MANY, ()):
        painted.clear()
        settings.programs = programs
        update()
        assert painted
        final = places()
        assert all(p == final for p in painted), programs


def test_question_closes_if_the_app_exits(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    window.timing.programs.rows[0].delete_button.click()
    update()
    find_question(window.timing)
    QApplication.closeAllWindows()
    assert not window.isVisible()
    assert settings.programs == NAMES


def test_question_stays_open_if_the_window_is_opened_again(open_window, path):
    settings = open_settings(path, programs_content(*NAMES))
    window = open_window(settings)
    page = window.timing
    page.programs.rows[0].delete_button.click()
    update()
    box = find_question(page)
    # For example, GoDraw is started again.
    window.open()
    update()
    assert find_question(page) is box
    assert settings.programs == NAMES
    answer_question(page, "a.exe", "delete")
    assert listed(page) == settings.programs == NAMES[1:]


# The two times of automatic timing.


def times(settings):
    return settings.idle_seconds, settings.break_minutes


def enter(window, box, text, key=Qt.Key.Key_Return):
    """Type into the box, replacing what is there, and press this key."""
    box.setFocus()
    update()
    press(window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    press(window, Qt.Key.Key_Backspace)
    for character in text:
        QTest.keyClick(window.windowHandle(), character)
    update()
    if key is not None:
        press(window, key)


def test_times_are_shown_and_have_the_ranges_of_the_settings(open_window, path):
    settings = open_settings(path)
    page = open_window(settings).timing
    for box, time, values, name, unit_name in (
        (page.idle_box, 120, IDLE_SECONDS, "timing.idle", "texts.seconds"),
        (page.break_box, 5, BREAK_MINUTES, "timing.break", "timing.minutes"),
        (page.remind_box, 5, REMIND_MINUTES, "timing.remind", "timing.minutes"),
    ):
        assert box.value() == time
        assert (box.minimum(), box.maximum()) == (values.start, values.stop - 1)
        assert box.isVisible()
        assert box.accessibleName() == STRINGS[name]
        # The unit is next to it, on the card with its name.
        (unit,) = box.parentWidget().findChildren(QLabel)
        assert unit.text() == STRINGS[unit_name]
        card = box.parentWidget().parentWidget()
        assert isinstance(card, SettingBlock)
        assert card.titleLabel.text() == STRINGS[name]
        assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    assert (IDLE_SECONDS, BREAK_MINUTES) == (range(5, 1801), range(1, 121))
    assert REMIND_MINUTES == range(1, 61)
    # They line up.
    boxes = page.idle_box, page.break_box, page.remind_box
    assert len({box.width() for box in boxes}) == 1
    assert len({box.mapTo(page, QPoint()).x() for box in boxes}) == 1
    # In this order, the reminder below the times of automatic timing.
    tops = [box.mapTo(page, QPoint()).y() for box in boxes]
    tops.insert(2, page.focus.mapTo(page, QPoint()).y())
    # Then its title and its place.
    tops += [w.mapTo(page, QPoint()).y() for w in (page.title_field, page.centered)]
    assert len(tops) == 6
    assert tops == sorted(set(tops))


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab])
def test_typed_time_counts_once_it_is_entered(open_window, path, key):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    changes = []
    settings.changed.connect(lambda: changes.append(times(settings)))
    enter(window, page.idle_box, "15", key=None)
    # Not while it is typed, so 1 is never used.
    assert times(settings) == (120, 5)
    assert changes == []
    press(window, key)
    assert times(settings) == (15, 5)
    assert changes == [(15, 5)]
    enter(window, page.break_box, "120")
    assert times(settings) == (15, 120)
    # Written to the file.
    update()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert "idle_seconds=15" in lines
    assert "break_minutes=120" in lines


def test_time_counts_when_another_widget_is_clicked(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    enter(window, page.break_box, "30", key=None)
    QTest.mouseClick(page.manual.indicator, LEFT)
    update()
    assert times(settings) == (120, 30)


def test_arrows_change_the_time_by_one(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    page.idle_box.setFocus()
    update()
    press(window, Qt.Key.Key_Up)
    assert times(settings) == (121, 5)
    press(window, Qt.Key.Key_Down)
    press(window, Qt.Key.Key_Down)
    assert times(settings) == (119, 5)
    # Not below the smallest.
    settings.idle_seconds = 6
    update()
    press(window, Qt.Key.Key_Down)
    press(window, Qt.Key.Key_Down)
    assert times(settings) == (5, 5)
    assert page.idle_box.value() == 5


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("idle", ""),
        ("idle", "0"),
        ("idle", "4"),
        ("idle", "1801"),
        ("idle", "99999999999999999999"),
        ("break", "0"),
        ("break", "121"),
        ("break", "500"),
        ("remind", ""),
        ("remind", "0"),
        ("remind", "61"),
        ("remind", "120"),
    ],
)
@pytest.mark.parametrize("key", [Qt.Key.Key_Return, None])
def test_empty_or_out_of_range_goes_back_to_the_time_before(
    open_window, path, name, text, key
):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    box = getattr(page, f"{name}_box")
    changes = []
    settings.changed.connect(lambda: changes.append(times(settings)))
    enter(window, box, text, key=None)
    # Even the last digit can be typed.
    assert box.lineEdit().text() == text
    if key is not None:
        press(window, key)
    page.manual.indicator.setFocus()
    update()
    assert (page.idle_box.value(), page.break_box.value()) == (120, 5)
    assert page.remind_box.value() == settings.remind_minutes == 5
    assert box.text() == str(box.value())
    assert times(settings) == (120, 5)
    assert changes == []


def test_only_digits_can_be_typed(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    box = window.timing.idle_box
    enter(window, box, "1x-5 ", key=None)
    assert box.lineEdit().text() == "15"
    press(window, Qt.Key.Key_Return)
    assert times(settings) == (15, 5)


def text_area(box):
    """Return where the text of the box can be, in the box."""
    edit = box.lineEdit()
    area = edit.contentsRect().marginsRemoved(edit.textMargins())
    return QRect(edit.mapTo(box, area.topLeft()), area.size())


def test_numbers_can_be_seen(open_window, path, dark):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    settings.idle_seconds, settings.break_minutes = 1800, 120
    settings.remind_minutes = 60
    page.manual.indicator.setFocus()
    update()

    def check():
        for box, widest in (
            (page.idle_box, "1800"),
            (page.break_box, "120"),
            (page.remind_box, "60"),
        ):
            page.area.ensureWidgetVisible(box)
            update()
            assert visible_area(page).contains(geometry(box, window))
            assert box.text() == widest
            area = text_area(box)
            assert area.width() >= box.lineEdit().fontMetrics().horizontalAdvance(widest)
            # Inside the border, and not below the buttons.
            assert area.left() >= 1
            assert area.right() < box.upButton.x()
            # The digits are painted there. The box is partly transparent, so
            # with what is behind it.
            image = window.grab(geometry(box, window)).toImage()
            background = image.pixelColor(area.right(), area.center().y())
            painted = [
                x
                for x in range(area.left(), area.right() + 1)
                for y in range(area.top(), area.bottom() + 1)
                if abs(image.pixelColor(x, y).lightness() - background.lightness()) > 100
            ]
            assert painted

    check()
    # Its style sheet is set again, and Qt places the text again.
    use_dark(not dark)
    update()
    check()
    window.resize(1800, 900)
    update()
    check()


def test_times_follow_other_changes_without_changing_anything(open_window, path):
    settings = open_settings(path)
    page = open_window(settings).timing
    saved = []
    settings.changed.connect(lambda: saved.append(times(settings)))
    settings.idle_seconds = 7
    settings.break_minutes = 99
    update()
    assert (page.idle_box.value(), page.break_box.value()) == (7, 99)
    # Only the two changes themselves.
    assert saved == [(7, 5), (7, 99)]


@pytest.mark.parametrize("name", ["idle", "remind"])
def test_what_is_typed_stays_if_other_settings_change(open_window, path, name):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    box = getattr(page, f"{name}_box")
    enter(window, box, "12", key=None)
    settings.transparency = 50
    click(page.automatic)
    click(page.focus)
    box.setFocus()
    update()
    assert box.text() == "12"
    press(window, Qt.Key.Key_Return)
    key = {"idle": "idle_seconds", "remind": "remind_minutes"}[name]
    assert getattr(settings, key) == 12
    expected = {"idle_seconds": 120, "break_minutes": 5, "remind_minutes": 5}
    expected[key] = 12
    assert {key: getattr(settings, key) for key in expected} == expected


def test_times_can_be_changed_while_automatic_timing_is_off(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    click(page.automatic)
    assert not settings.automatic_timing
    assert page.idle_box.isEnabled() and page.break_box.isEnabled()
    enter(window, page.idle_box, "9")
    enter(window, page.break_box, "60")
    assert times(settings) == (9, 60)
    # So can the reminder, for later.
    assert page.focus.isEnabled() and page.remind_box.isEnabled()
    enter(window, page.remind_box, "30")
    click(page.focus)
    assert reminding(settings) == (True, 30)
    assert not settings.automatic_timing


def wheel(widget, steps=-1):
    center = QPoint(widget.width() // 2, widget.height() // 2)
    event = QWheelEvent(
        QPointF(center),
        QPointF(widget.mapToGlobal(center)),
        QPoint(),
        QPoint(0, 120 * steps),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)
    update()
    return event.isAccepted()


def test_wheel_scrolls_the_page_until_the_time_has_the_focus(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    page.manual.indicator.setFocus()
    update()
    # Qt gives a wheel event that is not accepted to the widgets around it, up
    # to the page. It only does that for events from the mouse itself.
    for box in (page.idle_box, page.break_box, page.remind_box):
        assert not wheel(box)
        assert not wheel(box, 1)
        # With WheelFocus, the wheel itself would give it the focus first,
        # when it comes from the mouse.
        assert box.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert (page.idle_box.value(), page.break_box.value()) == (120, 5)
    assert times(settings) == (120, 5)
    assert page.remind_box.value() == settings.remind_minutes == 5
    page.break_box.setFocus()
    update()
    assert wheel(page.break_box, 1)
    assert page.break_box.value() == 6
    assert times(settings) == (120, 6)


def test_times_use_the_accent_color(open_window, path, set_accent):
    page = open_window(open_settings(path)).timing
    set_accent("#0063b1")
    for box in (page.idle_box, page.break_box, page.remind_box):
        assert box.focusedBorderColor() == QColor("#0063b1")
        box.setError(True)
        assert box.focusedBorderColor() != QColor("#0063b1")
        box.setError(False)


# The focus mode (F2).


def reminding(settings):
    return settings.focus_mode, settings.remind_minutes


def test_focus_mode_is_off_at_first_and_changes_only_its_setting(open_window, path):
    settings = open_settings(path, lines(True, True))
    page = open_window(settings).timing
    switch = page.focus
    assert not switch.isChecked() and reminding(settings) == (False, 5)
    assert switch.label.text() == STRINGS["settings.off"]
    assert switch.isVisible()
    # On a card with its name, like the other switches.
    card = switch.parentWidget()
    assert isinstance(card, SettingBlock)
    name = "\u4e13\u6ce8\u6a21\u5f0f"
    assert card.titleLabel.text() == STRINGS["timing.focus"] == name
    assert card.contentLabel is page.focus_status
    others = timing(settings), times(settings), settings.programs
    changes = []
    settings.changed.connect(lambda: changes.append(reminding(settings)))
    click(switch)
    assert switch.isChecked() and reminding(settings) == (True, 5)
    assert switch.label.text() == STRINGS["settings.on"]
    # It is written to the file.
    update()
    assert "focus_mode=true" in path.read_text(encoding="utf-8").splitlines()
    # Each click changes it, also if they are quick.
    click(switch)
    click(switch)
    click(switch)
    assert changes == [(True, 5), (False, 5), (True, 5), (False, 5)]
    assert not switch.isChecked()
    assert switch.label.text() == STRINGS["settings.off"]
    assert (timing(settings), times(settings), settings.programs) == others
    assert shown(page) == (True, True)
    update()
    assert "focus_mode=false" in path.read_text(encoding="utf-8").splitlines()


def test_manual_timing_does_not_follow_at_first_and_its_switch_changes_only_that(
    open_window, path
):
    settings = open_settings(path, lines(True, True))
    page = open_window(settings).timing
    switch = page.follow
    assert not switch.isChecked() and not settings.manual_follows
    assert switch.label.text() == STRINGS["settings.off"]
    assert switch.isVisible()
    # On a card with its name, like the other switches, below the times.
    card = switch.parentWidget()
    assert isinstance(card, SettingBlock)
    name = "\u624b\u52a8\u8ba1\u65f6\u81ea\u52a8\u6682\u505c"
    assert card.titleLabel.text() == STRINGS["timing.follow"] == name
    assert card.contentLabel is page.follow_status
    content = page.area.widget()
    tops = [geometry(w, content).top() for w in (page.break_box, switch, page.focus)]
    assert tops == sorted(set(tops))
    others = timing(settings), times(settings), reminding(settings), settings.programs
    changes = []
    settings.changed.connect(lambda: changes.append(settings.manual_follows))
    click(switch)
    assert switch.isChecked() and settings.manual_follows
    assert switch.label.text() == STRINGS["settings.on"]
    # It is written to the file.
    update()
    assert "manual_follows=true" in path.read_text(encoding="utf-8").splitlines()
    click(switch)
    click(switch)
    click(switch)
    assert changes == [True, False, True, False]
    assert not switch.isChecked()
    assert switch.label.text() == STRINGS["settings.off"]
    now = timing(settings), times(settings), reminding(settings), settings.programs
    assert now == others
    assert shown(page) == (True, True)
    update()
    assert "manual_follows=false" in path.read_text(encoding="utf-8").splitlines()


def test_switch_shows_whether_manual_timing_follows_and_what_that_needs(
    open_window, path
):
    settings = open_settings(path, programs_content("a.exe") + "manual_follows=true\n")
    page = open_window(settings).timing
    assert page.follow.isChecked()
    hint = "\u53ea\u5728\u753b\u753b\u65f6\u8ba1\u65f6"
    assert page.follow_status.text() == STRINGS["timing.follow_hint"] == hint
    assert page.follow_status.isVisible()
    changes = []
    settings.changed.connect(lambda: changes.append(settings.manual_follows))
    # Without programs, nothing is drawing. The switch stays as it is.
    settings.programs = ()
    update()
    empty = "\u540d\u5355\u4e3a\u7a7a\uff0c\u4e0d\u4f1a\u6682\u505c"
    assert page.follow_status.text() == STRINGS["timing.follow_no_programs"] == empty
    assert page.follow.isChecked() and settings.manual_follows
    settings.programs = ("b.exe",)
    update()
    assert page.follow_status.text() == hint
    # It does not need automatic timing, nor the focus mode.
    settings.automatic_timing = False
    update()
    assert page.follow_status.text() == hint
    # Changed elsewhere.
    settings.manual_follows = False
    update()
    assert not page.follow.isChecked()
    assert changes == [True, True, True, False]


def test_focus_mode_follows_other_changes_without_changing_anything(open_window, path):
    settings = open_settings(path)
    page = open_window(settings).timing
    changes = []
    settings.changed.connect(lambda: changes.append(reminding(settings)))
    settings.focus_mode = True
    assert page.focus.isChecked()
    settings.transparency = 40
    settings.remind_minutes = 44
    update()
    assert page.focus.isChecked() and page.remind_box.value() == 44
    settings.focus_mode = False
    assert not page.focus.isChecked() and page.remind_box.value() == 44
    # Only the changes themselves.
    assert changes == [(True, 5), (True, 5), (True, 44), (False, 44)]
    assert shown(page) == timing(settings) == (True, True)
    assert times(settings) == (120, 5)


def test_focus_mode_that_was_saved_is_shown(open_window, path):
    text = "[General]\nfocus_mode=true\nremind_minutes=17\n"
    page = open_window(open_settings(path, text)).timing
    assert page.focus.isChecked() and page.remind_box.value() == 17
    assert page.focus.label.text() == STRINGS["settings.on"]


def test_page_says_whether_it_reminds_now(open_window, path):
    settings = open_settings(path, programs_content("a.exe"))
    window = open_window(settings)
    page = window.timing
    # As small as possible.
    window.resize(1, 1)

    def check(name):
        update()
        assert page.focus_status.text() == STRINGS[name]
        assert page.focus_status.isVisible()
        assert page.focus_status.width() >= page.focus_status.sizeHint().width()

    # Whether it is on or off itself.
    for focus_mode in (False, True):
        settings.focus_mode = focus_mode
        check("timing.focus_hint")
        click(page.automatic)
        check("timing.focus_off")
        settings.programs = ()
        check("timing.focus_off")
        click(page.automatic)
        check("timing.focus_no_programs")
        settings.programs = ("b.exe",)
        check("timing.focus_hint")
    names = "timing.focus_hint", "timing.focus_off", "timing.focus_no_programs"
    assert len({STRINGS[name] for name in names}) == 3
    # The time has no explanation.
    card = page.remind_box.parentWidget().parentWidget()
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab])
def test_typed_time_to_remind_counts_once_it_is_entered(open_window, path, key):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    changes = []
    settings.changed.connect(lambda: changes.append(reminding(settings)))
    enter(window, page.remind_box, "45", key=None)
    # Not while it is typed, so 4 is never used.
    assert reminding(settings) == (False, 5)
    assert changes == []
    press(window, key)
    assert reminding(settings) == (False, 45)
    assert changes == [(False, 45)]
    # Not one of the other times.
    assert times(settings) == (120, 5)
    assert (page.idle_box.value(), page.break_box.value()) == (120, 5)
    # Written to the file.
    update()
    assert "remind_minutes=45" in path.read_text(encoding="utf-8").splitlines()


def test_time_to_remind_counts_when_another_widget_is_clicked(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    enter(window, page.remind_box, "60", key=None)
    QTest.mouseClick(page.manual.indicator, LEFT)
    update()
    assert reminding(settings) == (False, 60)
    assert times(settings) == (120, 5)


def test_arrows_change_the_time_to_remind_by_one(open_window, path):
    settings = open_settings(path, "[General]\nremind_minutes=59\n")
    window = open_window(settings)
    page = window.timing
    page.remind_box.setFocus()
    update()
    press(window, Qt.Key.Key_Up)
    assert reminding(settings) == (False, 60)
    # Not above the largest.
    press(window, Qt.Key.Key_Up)
    assert reminding(settings) == (False, 60)
    assert page.remind_box.value() == 60
    press(window, Qt.Key.Key_Down)
    assert reminding(settings) == (False, 59)
    assert times(settings) == (120, 5)


def test_focus_mode_uses_the_accent_color(open_window, path, set_accent):
    page = open_window(open_settings(path)).timing
    for name in ("#0063b1", "#c04060"):
        set_accent(name)
        switches = page.manual, page.automatic, page.follow, page.focus, page.centered
        for switch in switches:
            assert switch.indicator.lightCheckedColor.name() == name
            assert switch.indicator.darkCheckedColor.name() == name
        field = page.title_field
        assert field.focusedBorderColor() == QColor(name)
        field.setError(True)
        assert field.focusedBorderColor() != QColor(name)
        field.setError(False)


def test_cards_of_the_focus_mode_look_like_the_others(open_window, path):
    window = open_window(open_settings(path))
    page = window.timing
    content = page.area.widget()
    cards = [
        widget.parentWidget()
        for widget in (page.manual, page.automatic, page.focus)
    ]
    cards[2:2] = [
        box.parentWidget().parentWidget() for box in (page.idle_box, page.break_box)
    ]
    cards.insert(4, page.follow.parentWidget())
    cards.append(page.remind_box.parentWidget().parentWidget())
    cards += [page.title_field.parentWidget(), page.centered.parentWidget()]
    assert len(set(cards)) == 9
    assert all(isinstance(card, SettingBlock) for card in cards)
    areas = [geometry(card, content) for card in cards]
    # The same size, below each other with the same space, above the programs.
    assert len({(area.left(), area.size().toTuple()) for area in areas}) == 1
    gaps = {below.top() - above.bottom() - 1 for above, below in zip(areas, areas[1:])}
    assert gaps == {4}
    assert geometry(page.programs, content).top() - areas[-1].bottom() - 1 == 30 + 4
    for card in cards[-4:]:
        assert card.iconLabel.isVisible()
    # No two cards have the same icon.
    icons = [card.iconLabel.grab().toImage() for card in cards]
    assert all(a != b for i, a in enumerate(icons) for b in icons[i + 1 :])


# The title and the place of the reminder (F2).


def popup(settings):
    return settings.remind_title, settings.remind_centered


def everything_else(settings):
    return timing(settings), times(settings), reminding(settings), settings.programs


def saved_lines(path):
    update()
    return path.read_text(encoding="utf-8").splitlines()


def test_field_for_the_title_is_empty_at_first_and_says_the_own_title(
    open_window, path
):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    field = page.title_field
    assert type(field) is NameField
    page.area.ensureWidgetVisible(field)
    update()
    assert field.isVisible() and field.isEnabled()
    assert visible_area(page).contains(geometry(field, window))
    assert field.text() == settings.remind_title == ""
    # What the reminder says without a title of the user.
    assert field.placeholderText() == STRINGS["reminder.title"]
    assert field.maxLength() == MAX_TITLE == 20
    assert field.accessibleName() == STRINGS["timing.remind_title"]
    # On a card with its name. The field does not take more than the limit.
    card = field.parentWidget()
    assert isinstance(card, SettingBlock)
    assert card.titleLabel.text() == STRINGS["timing.remind_title"]
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    # Nothing is saved by showing it.
    assert not path.exists()


def test_field_for_the_title_is_wide_and_lines_up_with_the_switches(
    open_window, path
):
    window = open_window(open_settings(path))
    page = window.timing
    field, content = page.title_field, page.area.widget()
    for width in (1, 720, 1800):
        window.resize(width, 520)
        update()
        card = field.parentWidget()
        assert card.rect().contains(field.geometry())
        # Like SettingsCard of the Windows Community Toolkit.
        assert card.width() - field.geometry().right() - 1 == 16
        right = geometry(field, content).right()
        assert right == geometry(page.centered, content).right()
        assert right == geometry(page.focus, content).right()
        # In the middle of the card, like the times.
        middle = geometry(field, content).center().y()
        assert abs(middle - geometry(card, content).center().y()) <= 1
        assert field.height() == page.remind_box.height()
        # The same width in every window, enough for most titles.
        assert field.width() == 200
        # The texts of the card are not below it.
        assert card.contentLabel.geometry().right() < field.geometry().left()
        assert card.titleLabel.geometry().right() < field.geometry().left()
    # Without the border and the padding of the library.
    needed = field.fontMetrics().horizontalAdvance("画" * 12)
    assert field.width() - 2 * 11 >= needed


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab])
def test_typed_title_counts_once_it_is_entered(open_window, path, key):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    others = everything_else(settings)
    changes = []
    settings.changed.connect(lambda: changes.append(popup(settings)))
    enter(window, page.title_field, "Draw now", key=None)
    # Not while it is typed, so "D" is never used.
    assert page.title_field.text() == "Draw now"
    assert popup(settings) == ("", False)
    assert changes == []
    press(window, key)
    assert popup(settings) == ("Draw now", False)
    assert changes == [("Draw now", False)]
    assert page.title_field.text() == "Draw now"
    if key == Qt.Key.Key_Tab:
        assert window.focusWidget() is page.centered.indicator
    else:
        # It can be changed further.
        assert window.focusWidget() is page.title_field
        # What was not changed is not saved again.
        press(window, key)
        assert changes == [("Draw now", False)]
    # Nothing else.
    assert everything_else(settings) == others
    assert shown(page) == (True, True) and not page.centered.isChecked()
    # Written to the file.
    assert "remind_title=Draw now" in saved_lines(path)
    page.manual.indicator.setFocus()
    update()
    assert changes == [("Draw now", False)]


def test_title_counts_when_another_widget_is_clicked(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    enter(window, page.title_field, "Go on", key=None)
    assert settings.remind_title == ""
    QTest.mouseClick(page.manual.indicator, LEFT)
    update()
    assert settings.remind_title == page.title_field.text() == "Go on"
    assert "remind_title=Go on" in saved_lines(path)


def test_title_counts_when_the_window_is_closed(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    enter(window, window.timing.title_field, "Go on", key=None)
    window.close()
    update()
    assert settings.remind_title == "Go on"


def test_no_more_than_the_longest_title_can_be_typed(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    field = window.timing.title_field
    enter(window, field, "x" * (MAX_TITLE + 5), key=None)
    assert field.text() == "x" * MAX_TITLE
    press(window, Qt.Key.Key_Return)
    assert settings.remind_title == field.text() == "x" * MAX_TITLE


@pytest.mark.parametrize(
    ("pasted", "saved"),
    [
        ("  a   b  ", "a b"),
        ("　a\tb ", "a b"),
        ("   ", ""),
        ("x" * 30, "x" * 20),
        ("画" * 25, "画" * 20),
        # Other letters and signs stay as they are.
        ('a, "b"; % = [画]', 'a, "b"; % = [画]'),
        ("<b>a</b>", "<b>a</b>"),
    ],
)
def test_title_is_cleaned_when_it_is_saved(open_window, path, pasted, saved):
    settings = open_settings(path, "[General]\nremind_title=Old\n")
    window = open_window(settings)
    field = window.timing.title_field
    assert field.text() == "Old"
    changes = []
    settings.changed.connect(lambda: changes.append(popup(settings)))
    field.setFocus()
    update()
    field.selectAll()
    # Like pasted text, or text from an input method.
    field.insert(pasted)
    assert len(field.text()) <= MAX_TITLE
    assert settings.remind_title == "Old"
    press(window, Qt.Key.Key_Return)
    assert settings.remind_title == saved
    assert changes == [(saved, False)]
    # The field shows what was saved.
    assert field.text() == saved
    assert field.placeholderText() == STRINGS["reminder.title"]
    assert after_title(path) == saved


def after_title(path):
    """Return the title after a restart."""
    update()
    return Settings(path).remind_title


def test_empty_field_goes_back_to_the_own_title(open_window, path):
    settings = open_settings(path, "[General]\nremind_title=Old\n")
    window = open_window(settings)
    field = window.timing.title_field
    enter(window, field, "")
    assert settings.remind_title == field.text() == ""
    assert after_title(path) == ""
    # The field says the own title again.
    assert field.placeholderText() == STRINGS["reminder.title"]
    assert "remind_title=" in saved_lines(path)


def test_spaces_around_the_title_are_removed_from_the_field(open_window, path):
    settings = open_settings(path, "[General]\nremind_title=Old\n")
    window = open_window(settings)
    field = window.timing.title_field
    enter(window, field, "  Old ")
    assert field.text() == settings.remind_title == "Old"
    enter(window, field, " Older  ", key=Qt.Key.Key_Tab)
    assert field.text() == settings.remind_title == "Older"
    enter(window, field, "   ")
    assert field.text() == settings.remind_title == ""


def test_title_and_place_that_were_saved_are_shown(open_window, path):
    text = "[General]\nremind_title=Draw now\nremind_centered=true\n"
    settings = open_settings(path, text)
    page = open_window(settings).timing
    assert page.title_field.text() == "Draw now"
    assert page.centered.isChecked()
    assert page.centered.label.text() == STRINGS["settings.on"]
    # The other switches and times are their own.
    assert shown(page) == (True, True) and not page.focus.isChecked()
    assert popup(settings) == ("Draw now", True)


def test_title_and_place_follow_other_changes_without_changing_anything(
    open_window, path
):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    others = everything_else(settings)
    changes = []
    settings.changed.connect(lambda: changes.append(popup(settings)))
    settings.remind_title = "Other"
    assert page.title_field.text() == "Other" and not page.centered.isChecked()
    settings.remind_centered = True
    assert page.title_field.text() == "Other" and page.centered.isChecked()
    settings.transparency = 40
    settings.remind_title = ""
    assert page.title_field.text() == "" and page.centered.isChecked()
    settings.remind_centered = False
    assert not page.centered.isChecked()
    assert page.centered.label.text() == STRINGS["settings.off"]
    # While the field has the focus too, as long as nothing was typed.
    page.title_field.setFocus()
    update()
    settings.remind_title = "Third"
    assert page.title_field.text() == "Third"
    # What is selected stays selected when something else changes.
    page.title_field.setSelection(1, 3)
    settings.remind_centered = False
    settings.transparency = 41
    assert page.title_field.selectedText() == "hir"
    # Only the changes themselves.
    assert changes == [
        ("Other", False),
        ("Other", True),
        ("Other", True),
        ("", True),
        ("", False),
        ("Third", False),
        ("Third", False),
        ("Third", False),
    ]
    page.manual.indicator.setFocus()
    update()
    assert len(changes) == 8
    assert everything_else(settings) == others


def test_typed_title_stays_if_other_settings_change(open_window, path):
    settings = open_settings(path, "[General]\nremind_title=Old\n")
    window = open_window(settings)
    page = window.timing
    field = page.title_field
    enter(window, field, "New", key=None)
    settings.transparency = 50
    settings.focus_mode = True
    settings.remind_minutes = 9
    settings.remind_centered = True
    settings.programs = ("a.exe",)
    update()
    assert field.text() == "New" and settings.remind_title == "Old"
    # Even if the title itself changes elsewhere, what is typed wins.
    settings.remind_title = "Else"
    update()
    assert field.text() == "New" and window.focusWidget() is field
    # The cursor is still at the end.
    QTest.keyClick(window.windowHandle(), "s")
    press(window, Qt.Key.Key_Return)
    assert settings.remind_title == field.text() == "News"
    assert reminding(settings) == (True, 9) and settings.remind_centered
    # Afterwards, it follows again.
    settings.remind_title = "Else"
    assert field.text() == "Else"


def test_place_of_the_reminder_is_the_corner_at_first_and_changes_only_its_setting(
    open_window, path
):
    settings = open_settings(path, lines(True, True))
    window = open_window(settings)
    page = window.timing
    switch = page.centered
    page.area.ensureWidgetVisible(switch)
    update()
    assert switch.isVisible()
    assert visible_area(page).contains(geometry(switch, window))
    assert not switch.isChecked() and popup(settings) == ("", False)
    assert switch.label.text() == STRINGS["settings.off"]
    # On a card with its name, like the other switches.
    card = switch.parentWidget()
    assert isinstance(card, SettingBlock)
    assert card.titleLabel.text() == STRINGS["timing.remind_centered"]
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    # The one of the focus mode still says whether it reminds.
    assert page.focus_status is page.focus.parentWidget().contentLabel
    assert page.focus_status.isVisible() and page.focus_status.text()
    assert page.focus_status.text() != card.contentLabel.text()
    others = everything_else(settings)
    changes = []
    settings.changed.connect(lambda: changes.append(popup(settings)))
    click(switch)
    assert switch.isChecked() and popup(settings) == ("", True)
    assert switch.label.text() == STRINGS["settings.on"]
    # It is written to the file.
    assert "remind_centered=true" in saved_lines(path)
    # Each click changes it, also if they are quick.
    click(switch)
    click(switch)
    click(switch)
    assert changes == [("", True), ("", False), ("", True), ("", False)]
    assert not switch.isChecked()
    assert switch.label.text() == STRINGS["settings.off"]
    assert everything_else(settings) == others
    assert shown(page) == (True, True) and not page.focus.isChecked()
    assert page.title_field.text() == ""
    assert "remind_centered=false" in saved_lines(path)
    # The card still explains nothing.
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()


def test_title_and_place_can_be_changed_while_nothing_reminds(open_window, path):
    settings = open_settings(path)
    window = open_window(settings)
    page = window.timing
    click(page.automatic)
    assert not settings.automatic_timing and not settings.focus_mode
    assert page.title_field.isEnabled() and page.centered.isEnabled()
    enter(window, page.title_field, "Later")
    click(page.centered)
    assert popup(settings) == ("Later", True)
    assert not settings.automatic_timing and not settings.focus_mode


def test_text_of_the_title_can_be_seen(open_window, path, dark):
    settings = open_settings(path, "[General]\nremind_title=Draw now\n")
    window = open_window(settings)
    page = window.timing
    field = page.title_field
    page.area.ensureWidgetVisible(field)
    update()

    def best():
        image = window.grab(geometry(field, window)).toImage()
        background = image.pixelColor(field.width() - 12, field.height() // 2)
        colors = [
            image.pixelColor(x, y)
            for x in range(4, field.width() - 12)
            for y in range(4, field.height() - 4)
        ]
        return max(contrast(color, background) for color in colors)

    assert best() >= 4.5
    # The own title is shown instead of an empty field.
    settings.remind_title = ""
    update()
    assert best() >= 2
