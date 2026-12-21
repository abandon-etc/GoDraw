import sys
from datetime import datetime

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
from registry import REG_BINARY, REG_SZ, FakeRegistry
from sessions import Clock

from godraw.autostart import APPROVED_KEY, NAME, RUN_KEY, Autostart
from godraw.backup import Backups
from godraw import strings
from godraw.buttons import Button
from godraw.controls import SLIDE_MS, ErrorBar, SettingBlock
from godraw.general_page import GeneralPage
from godraw.icons import IconView
from godraw.main_window import NAVIGATION_WIDTH
from godraw.menus import MenuButton
from godraw.records import RecordStore
from godraw.session import Session
from godraw.settings import STYLES, Settings
from godraw.strings import STRINGS
from godraw.theme import HINT_TEXT

COMMAND = r"C:\Apps\GoDraw\GoDraw.exe"
OTHER = r"C:\Other\GoDraw.exe"
WRITES = {"CreateKeyEx", "SetValueEx", "DeleteValue"}


@pytest.fixture
def registry():
    registry = FakeRegistry({RUN_KEY: {}})
    yield registry
    assert all(not key.open for key in registry.opened)


class FakeDialog:
    """Answers like the window of Windows would, after the user chose."""

    def __init__(self):
        self.answer = None
        self.calls = []
        # Called while it is "open", like slots.
        self.while_open = lambda: None

    def choose(self, owner, title, ok_label, types):
        self.calls.append((owner, title, ok_label, types))
        self.while_open()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def data(tmp_path):
    """The folder of the app."""
    return tmp_path / "data of the app"


@pytest.fixture
def settings(app, data):
    """With the look of Windows, which these tests are about. The own look
    is the one of settings that were never told another."""
    settings = Settings(data / "settings.ini")
    settings.style = "windows"
    return settings


@pytest.fixture
def backups(data, settings):
    store = RecordStore(data / "records.db")
    clock = Clock()
    clock.wall = round(datetime(2026, 12, 9, 10).timestamp() * 1000)
    yield Backups(Session(store, clock), settings, data)
    store.close()


@pytest.fixture
def make_page(app, registry, backups, settings):
    pages = []

    def make(command=COMMAND, uninstall=None):
        autostart = Autostart(command, registry)
        page = GeneralPage(autostart, backups, FakeDialog(), settings, uninstall)
        pages.append(page)
        page.resize(580, 520)
        page.show()
        QApplication.processEvents()
        return page

    yield make
    for page in pages:
        page.close()
        page.deleteLater()


@pytest.fixture
def page(make_page):
    return make_page()


def started(registry):
    return registry.keys[RUN_KEY].get(NAME)


def problems(page):
    return [name for name in ("unknown", "failed") if getattr(page, name).isVisible()]


def show_again(page):
    page.hide()
    page.show()
    QApplication.processEvents()


STYLE_TITLE = [0x754c, 0x9762, 0x98ce, 0x683c]


def chosen(page):
    """What the button for the language says, and what is saved."""
    return page.language.text(), page._settings.language


def choose_language(page, language):
    """Like a click on the name of a language in the menu, or on the first
    item for that of Windows."""
    index = ["", *strings.LANGUAGES].index(language)
    page.language.menu().actions()[index].trigger()


def test_first_card_has_a_button_for_the_language_that_is_left_to_windows(page):
    card = page.findChildren(SettingBlock)[0]
    assert card is page.language_card
    assert card.titleLabel.text() == STRINGS["general.language"]
    assert STRINGS["general.language"] == chr(0x8BED) + chr(0x8A00)
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    assert card.height() == 70
    button = page.language
    assert isinstance(button, MenuButton) and button.parentWidget() is card
    assert button.isEnabled()
    assert chosen(page) == (STRINGS["general.language_system"], "")
    assert STRINGS["general.language_system"].endswith(" Windows")
    # A screen reader says what the button is for.
    assert button.accessibleDescription() == STRINGS["general.language"]


def test_menu_names_each_language_in_itself_after_windows(page):
    texts = [action.text() for action in page.language.menu().actions()]
    assert texts == [
        STRINGS["general.language_system"],
        chr(0x7B80) + chr(0x4F53) + chr(0x4E2D) + chr(0x6587),
        "English",
        chr(0x65E5) + chr(0x672C) + chr(0x8A9E),
    ]
    assert page.language.menu().parent() is page


@pytest.mark.parametrize("language", ["en", "ja", "zh_CN", ""])
def test_chosen_language_is_saved_at_once_and_shown(page, settings, data, language):
    seen = []
    settings.changed.connect(lambda: seen.append(settings.language))
    # Not what it is at first.
    choose_language(page, "en" if language != "en" else "ja")
    seen.clear()

    choose_language(page, language)

    name = strings.names().get(language, STRINGS["general.language_system"])
    assert chosen(page) == (name, language)
    assert seen == [language]
    settings.save()
    assert Settings(data / "settings.ini").language == language


def test_choosing_a_language_leaves_the_focus_on_its_button(page):
    page.activateWindow()
    page.autostart.indicator.setFocus()
    QApplication.processEvents()

    choose_language(page, "ja")

    assert QApplication.focusWidget() is page.language


def test_saved_language_is_shown_from_the_start(make_page, settings):
    settings.language = "ja"
    page = make_page()
    assert chosen(page) == (strings.names()["ja"], "ja")


def test_language_that_changes_elsewhere_is_shown(page, settings):
    settings.language = "en"
    assert chosen(page) == ("English", "en")
    settings.language = ""
    assert chosen(page) == (STRINGS["general.language_system"], "")
    # Other settings leave it.
    settings.transparency = 30
    assert chosen(page) == (STRINGS["general.language_system"], "")


@pytest.mark.parametrize("language, system", [("en", "Same as Windows"), ("ja", None)])
def test_page_in_another_language_names_the_languages_the_same(
    make_page, use_language, language, system
):
    use_language(language)
    page = make_page()
    texts = [action.text() for action in page.language.menu().actions()]
    assert texts[1:] == list(strings.names().values())
    assert texts[0] == strings.load(language)["general.language_system"]
    assert system in (None, texts[0])
    assert page.language.text() == texts[0]
    assert page.language_card.titleLabel.text() == strings.load(language)["general.language"]


def test_third_card_has_a_switch_that_is_off_at_first(page, registry):
    # The one before it is only seen in the own look.
    _, _, hidden, card, _, _ = page.findChildren(SettingBlock)
    assert hidden is page.handwriting_card and not hidden.isVisible()
    assert card is page.card
    assert card.titleLabel.text() == STRINGS["general.autostart"] == "开机启动"
    # Nothing explains it, and it is as high as a card that has a hint.
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    assert card.height() == 70
    switch = page.autostart
    assert switch.parentWidget() is card
    assert switch.isEnabled() and not switch.isChecked()
    assert switch.label.text() == STRINGS["settings.off"]
    assert switch.indicator.accessibleName() == "开机启动"
    assert problems(page) == []
    # Looking at it writes nothing.
    assert not WRITES & set(registry.calls)
    assert started(registry) is None


def test_switch_shows_what_windows_starts(make_page, registry):
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    page = make_page()
    assert page.autostart.isChecked()
    assert page.autostart.label.text() == STRINGS["settings.on"]
    assert not WRITES & set(registry.calls)


def test_turning_the_switch_on_and_off_is_written_at_once(page, registry):
    page.autostart.indicator.click()
    assert started(registry) == (COMMAND, REG_SZ)
    assert page.autostart.isChecked()
    assert page.autostart.label.text() == STRINGS["settings.on"]
    assert problems(page) == []
    assert registry.calls.count("SetValueEx") == 1
    page.autostart.indicator.click()
    assert started(registry) is None
    assert not page.autostart.isChecked()
    assert problems(page) == []
    assert registry.calls.count("DeleteValue") == 1
    assert registry.calls.count("SetValueEx") == 1


def test_switch_can_be_used_with_the_keyboard(page, registry):
    page.autostart.indicator.setFocus()
    QTest.keyClick(page.autostart.indicator, Qt.Key.Key_Space)
    assert started(registry) == (COMMAND, REG_SZ)
    QTest.keyClick(page.autostart.indicator, Qt.Key.Key_Space)
    assert started(registry) is None


def test_page_reads_again_whenever_it_is_shown(page, registry):
    # Turned on elsewhere, such as by another copy.
    registry.keys[RUN_KEY][NAME] = (OTHER, REG_SZ)
    assert not page.autostart.isChecked()
    show_again(page)
    assert page.autostart.isChecked()
    # Showing it does not replace what the other copy wrote.
    assert started(registry) == (OTHER, REG_SZ)
    del registry.keys[RUN_KEY][NAME]
    show_again(page)
    assert not page.autostart.isChecked()
    assert not WRITES & set(registry.calls)


def test_turning_it_on_again_starts_this_copy(make_page, registry):
    registry.keys[RUN_KEY][NAME] = (OTHER, REG_SZ)
    page = make_page()
    page.autostart.indicator.click()
    assert started(registry) is None
    page.autostart.indicator.click()
    assert started(registry) == (COMMAND, REG_SZ)


@pytest.mark.parametrize("on", [False, True])
def test_copy_that_cannot_be_started_with_windows_only_shows_it(
    make_page, registry, on
):
    if on:
        registry.keys[RUN_KEY][NAME] = (OTHER, REG_SZ)
    page = make_page(None)
    text = "无法设置开机启动：从源代码运行，或程序路径太长"
    assert STRINGS["general.autostart_unavailable"] == text
    assert page.note.text() == text
    assert page.note.isVisible()
    assert not page.card.contentLabel.isVisible()
    assert not page.autostart.isEnabled()
    assert page.autostart.isChecked() == on
    assert problems(page) == []
    page.autostart.indicator.click()
    QTest.mouseClick(page.autostart.indicator, Qt.MouseButton.LeftButton)
    show_again(page)
    assert not page.autostart.isEnabled()
    assert page.autostart.isChecked() == on
    assert not WRITES & set(registry.calls)


PROBLEM_TEXTS = {
    "unknown": (
        "无法读取开机启动的状态",
        "Windows 不允许 GoDraw 读取启动项。切换页面后会重新读取",
    ),
    "failed": ("开机启动设置失败", "Windows 不允许 GoDraw 修改启动项，请重试"),
}


@pytest.mark.parametrize("name", list(PROBLEM_TEXTS))
def test_problems_are_said_in_bars_below_the_card(page, name):
    bar = getattr(page, name)
    assert isinstance(bar, ErrorBar)
    texts = tuple(label.text() for label in bar.findChildren(QLabel))
    assert texts == PROBLEM_TEXTS[name]
    assert texts == (STRINGS[f"general.{name}"], STRINGS[f"general.{name}_hint"])
    bar.show()
    QApplication.processEvents()
    column = page.card.parentWidget()
    place = QRect(bar.mapTo(page, bar.rect().topLeft()), bar.size())
    assert page.rect().contains(place)
    assert not page.note.isVisible()
    assert bar.geometry().top() == page.card.geometry().bottom() + 1 + 4
    assert (bar.geometry().left(), bar.width()) == (0, column.width())


@pytest.mark.parametrize(
    ("before", "problem"),
    [(None, "CreateKeyEx"), (None, "SetValueEx"), ((COMMAND, REG_SZ), "DeleteValue")],
)
def test_change_that_fails_is_said_and_the_switch_goes_back(
    make_page, registry, before, problem
):
    if before:
        registry.keys[RUN_KEY][NAME] = before
    page = make_page()
    registry.problem = problem
    page.autostart.indicator.click()
    assert started(registry) == before
    assert page.autostart.isChecked() == bool(before)
    assert page.autostart.isEnabled()
    assert problems(page) == ["failed"]
    # It stays until a change works, also when the page is shown again.
    show_again(page)
    assert problems(page) == ["failed"]
    page.autostart.indicator.click()
    assert problems(page) == ["failed"]
    registry.problem = None
    page.autostart.indicator.click()
    assert bool(started(registry)) != bool(before)
    assert page.autostart.isChecked() != bool(before)
    assert problems(page) == []


@pytest.mark.parametrize("problem", ["OpenKey", "QueryValueEx"])
def test_switch_cannot_be_used_while_it_is_not_known(make_page, registry, problem):
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    registry.problem = problem
    page = make_page()
    assert problems(page) == ["unknown"]
    assert not page.autostart.isEnabled()
    # Not as if it was off.
    page.autostart.indicator.click()
    assert started(registry) == (COMMAND, REG_SZ)
    assert not WRITES & set(registry.calls)
    registry.problem = None
    show_again(page)
    assert problems(page) == []
    assert page.autostart.isEnabled() and page.autostart.isChecked()
    # Later, it keeps what it showed last.
    registry.problem = problem
    show_again(page)
    assert problems(page) == ["unknown"]
    assert not page.autostart.isEnabled() and page.autostart.isChecked()


def test_change_that_cannot_be_read_afterwards_is_not_said_to_have_failed(
    page, registry
):
    page.autostart.indicator.click()
    assert started(registry) == (COMMAND, REG_SZ)
    registry.problem = "QueryValueEx"
    show_again(page)
    assert problems(page) == ["unknown"]
    registry.problem = None
    show_again(page)
    assert problems(page) == []
    assert page.autostart.isChecked()


def test_switch_for_the_handwriting_is_only_there_in_the_own_look(page, settings):
    card, switch = page.handwriting_card, page.handwriting
    name = "".join(map(chr, (0x624B, 0x5199, 0x5B57, 0x4F53)))
    assert card.titleLabel.text() == STRINGS["general.handwriting"] == name
    assert switch.indicator.accessibleName() == name
    # On, unless it was turned off.
    assert switch.isChecked() and settings.handwriting
    assert not card.isVisible()
    settings.style = "godraw"
    QApplication.processEvents()
    assert card.isVisible()
    # Below the look that it belongs to.
    assert page.look_card.geometry().bottom() < card.y()
    assert card.geometry().bottom() < page.card.y()
    assert card.x() == page.look_card.x() and card.size() == page.look_card.size()
    settings.style = "windows"
    QApplication.processEvents()
    assert not card.isVisible()
    assert page.card.y() - page.look_card.geometry().bottom() == 1 + 4 + 12


@pytest.mark.parametrize("key", [False, True], ids=["click", "space"])
def test_switch_for_the_handwriting_changes_the_setting_and_follows_it(
    page, settings, key
):
    settings.style = "godraw"
    QApplication.processEvents()
    switch, changes = page.handwriting, []
    settings.changed.connect(lambda: changes.append(settings.handwriting))

    def use():
        if key:
            switch.indicator.setFocus()
            QTest.keyClick(switch.indicator, Qt.Key.Key_Space)
        else:
            switch.indicator.click()

    use()
    assert changes == [False] and not switch.isChecked()
    # The keys stay on it.
    assert QApplication.focusWidget() is switch.indicator is page.handwriting_keys
    use()
    assert changes == [False, True] and switch.isChecked()
    # It can also be changed in the file, like every setting. That is shown,
    # and not written again. The keys stay where they are.
    page.look.setFocus()
    settings.handwriting = False
    assert changes == [False, True, False] and not switch.isChecked()
    assert QApplication.focusWidget() is page.look
    settings.transparency = 40
    assert changes[3:] == [False] and not switch.isChecked()


def test_hidden_switch_for_the_handwriting_has_no_keys(page, settings):
    # Like the other buttons: it could still have the focus.
    assert not page.handwriting_card.isVisible()
    QTest.keyClick(page.handwriting.indicator, Qt.Key.Key_Space)
    assert settings.handwriting is True and page.handwriting.isChecked()
    settings.style = "godraw"
    QApplication.processEvents()
    QTest.keyClick(page.handwriting.indicator, Qt.Key.Key_Space)
    assert settings.handwriting is False and not page.handwriting.isChecked()


def test_page_opens_with_the_handwriting_as_it_was_set(make_page, settings):
    settings.style = "godraw"
    settings.handwriting = False
    page = make_page()
    assert page.handwriting_card.isVisible() and not page.handwriting.isChecked()
    assert settings.handwriting is False


def test_switch_uses_the_accent_color(page):
    accent = QColor("#c04060")
    page.set_accent(accent)
    page.autostart.indicator.click()
    QApplication.processEvents()
    image = page.autostart.indicator.grab().toImage()
    colors = {
        image.pixelColor(x, y).name()
        for x in range(image.width())
        for y in range(image.height())
    }
    assert accent.name() in colors


@pytest.mark.parametrize("height", [504, 1200])
@pytest.mark.parametrize("narrow", [False, True])
@pytest.mark.parametrize("command", [COMMAND, None])
def test_everything_fits_in_the_page(
    make_page, registry, backups, tmp_path, command, narrow, height
):
    # With the longest note of each copy.
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    registry.keys[APPROVED_KEY] = {NAME: (bytes([3]) + bytes(11), REG_BINARY)}
    # A folder with a long name without any space, and the day of its copy.
    long = tmp_path / ("a" * 120) / ("备份" * 40)
    backups.choose(long)
    page = make_page(command)
    assert page.note.isVisible()
    page.unknown.show()
    page.failed.show()
    page.backup_failed.show()
    page.cannot_choose.show()
    QApplication.processEvents()
    # Long texts do not make it wider. The smallest main window is at most
    # 640 wide, of which the navigation takes 140.
    smallest = page.minimumSizeHint().width()
    assert smallest <= 640 - NAVIGATION_WIDTH == 500
    # The window is never narrower than that.
    page.resize(smallest if narrow else 580, height)
    for _ in range(3):
        QApplication.processEvents()
    assert page.minimumSizeHint().width() == smallest
    # A page that is too low for all of it scrolls up and down, and only so.
    content = page.widget()
    assert content.width() == page.viewport().width() == page.width()
    assert (content.height() > page.height()) == (height == 504)
    assert content.height() >= page.viewport().height() == page.height()
    column = page.card.parentWidget()
    assert column.geometry() == content.rect().adjusted(24, 8, -24, -24)
    below = -1
    for widget in (
        page.language_card,
        page.look_card,
        page.card,
        page.note,
        page.unknown,
        page.failed,
        page.day_start_card,
        page.backup_card,
        page.backup_note,
        page.default_folder,
        page.backup_failed,
        page.cannot_choose,
    ):
        assert widget.isVisible()
        place = widget.geometry()
        if widget is page.default_folder:
            # Only as wide as its text needs.
            assert (place.left(), place.size()) == (0, widget.sizeHint())
        else:
            assert (place.left(), place.width()) == (0, column.width())
        # Each card is further from what belongs to the one before.
        firsts = (page.card, page.day_start_card, page.backup_card)
        gap = 16 if widget in firsts else 4
        assert place.top() == below + 1 + (gap if below > 0 else 0)
        below = place.bottom()
    assert below < column.height()
    # They are as high as their words need, however high the page is.
    for bar in (page.unknown, page.failed, page.backup_failed, page.cannot_choose):
        assert bar.height() == max(48, bar.heightForWidth(bar.width()))
        # The icon stays next to the first line.
        assert bar.findChild(IconView).geometry() == QRect(16, 16, 16, 16)
    # All of the words can be read.
    for label in page.findChildren(QLabel):
        if label.isVisible() and label.text():
            needed = label.heightForWidth(label.width())
            assert needed <= label.height() or needed == -1, label.text()


def knob_place(page):
    """Return where the knob of the switch is, once it has stopped moving."""
    QTest.qWait(SLIDE_MS + 50)
    knob = page.autostart.indicator
    assert knob.slideAni.state() == QAbstractAnimation.State.Stopped
    return knob.sliderX


@pytest.mark.parametrize(
    ("before", "problem"),
    [((COMMAND, REG_SZ), "DeleteValue"), (None, "SetValueEx")],
)
def test_knob_goes_back_with_the_switch_when_a_change_fails(
    make_page, registry, before, problem
):
    if before:
        registry.keys[RUN_KEY][NAME] = before
    page = make_page()
    on, off = 25, 5
    assert knob_place(page) == (on if before else off)
    registry.problem = problem
    page.autostart.indicator.click()
    assert page.autostart.isChecked() == bool(before)
    # Not where the click would have moved it.
    assert knob_place(page) == (on if before else off)
    # And it moves when the change works.
    registry.problem = None
    page.autostart.indicator.click()
    knob = page.autostart.indicator
    assert knob.slideAni.state() == QAbstractAnimation.State.Running
    assert knob_place(page) == (off if before else on)


@pytest.mark.parametrize("before", [None, (COMMAND, REG_SZ)])
def test_knob_follows_what_was_changed_elsewhere_during_a_change(
    make_page, registry, before
):
    if before:
        registry.keys[RUN_KEY][NAME] = before
    page = make_page()
    knob_place(page)
    # Another copy undoes it at once, so this change does nothing.
    name = "DeleteValue" if before else "SetValueEx"
    real = getattr(registry, name)
    setattr(registry, name, lambda key, *args: None)
    page.autostart.indicator.click()
    setattr(registry, name, real)
    assert started(registry) == before
    assert page.autostart.isChecked() == bool(before)
    assert knob_place(page) == (25 if before else 5)
    assert problems(page) == []


# What the user turned off in the settings of Windows.

ON = bytes([2]) + bytes(11)
OFF = bytes([3]) + bytes(11)
BLOCKED = (
    "已在 Windows 设置里关闭。要重新打开，"
    "请到“设置 > 应用 > 启动”或任务管理器里启用 GoDraw"
)


def approve(registry, value):
    registry.keys.setdefault(APPROVED_KEY, {})[NAME] = (value, REG_BINARY)


def activate(page):
    """Like when the user comes back to the window."""
    QApplication.sendEvent(page, QEvent(QEvent.Type.WindowActivate))
    QApplication.processEvents()


def test_nothing_is_said_below_the_card_while_the_switch_can_be_used(
    make_page, registry
):
    page = make_page()
    assert not page.note.isVisible() and page.note.text() == ""
    page.autostart.indicator.click()
    assert not page.note.isVisible()
    approve(registry, ON)
    show_again(page)
    assert not page.note.isVisible() and page.note.text() == ""
    assert page.autostart.isEnabled() and page.autostart.isChecked()


def test_switch_is_off_and_cannot_be_used_while_windows_has_turned_it_off(
    make_page, registry
):
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    approve(registry, OFF)
    page = make_page()
    assert not page.autostart.isChecked()
    assert not page.autostart.isEnabled()
    assert page.autostart.label.text() == STRINGS["settings.off"]
    assert page.note.isVisible() and page.note.wordWrap()
    assert page.note.text() == STRINGS["general.autostart_blocked"] == BLOCKED
    assert (page.note.lightColor, page.note.darkColor) == HINT_TEXT
    assert problems(page) == []
    # Neither GoDraw nor a click changes anything.
    page.autostart.indicator.click()
    QTest.mouseClick(page.autostart.indicator, Qt.MouseButton.LeftButton)
    assert not WRITES & set(registry.calls)
    assert started(registry) == (COMMAND, REG_SZ)
    assert registry.keys[APPROVED_KEY] == {NAME: (OFF, REG_BINARY)}


@pytest.mark.parametrize("again", [show_again, activate])
def test_switch_follows_the_settings_of_windows(make_page, registry, again):
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    page = make_page()
    assert page.autostart.isChecked() and page.autostart.isEnabled()
    # Turned off there, while this page stays open or is hidden.
    approve(registry, OFF)
    again(page)
    assert not page.autostart.isChecked() and not page.autostart.isEnabled()
    assert page.note.isVisible() and page.note.text() == BLOCKED
    assert knob_place(page) == 5
    # And on again.
    approve(registry, ON)
    again(page)
    assert page.autostart.isChecked() and page.autostart.isEnabled()
    assert not page.note.isVisible()
    assert knob_place(page) == 25
    assert not WRITES & set(registry.calls)
    # The switch works as before.
    page.autostart.indicator.click()
    assert started(registry) is None
    assert not page.autostart.isChecked() and page.autostart.isEnabled()


def test_window_that_is_used_again_is_not_read_while_the_page_is_hidden(
    make_page, registry
):
    page = make_page()
    page.hide()
    registry.calls.clear()
    activate(page)
    assert registry.calls == []


def test_turning_it_on_shows_that_windows_still_has_it_turned_off(make_page, registry):
    # Left from before it was turned off here.
    approve(registry, OFF)
    page = make_page()
    assert page.autostart.isEnabled() and not page.note.isVisible()
    page.autostart.indicator.click()
    assert started(registry) == (COMMAND, REG_SZ)
    # It is written, so that Windows lists GoDraw again.
    assert not page.autostart.isChecked() and not page.autostart.isEnabled()
    assert page.note.isVisible() and page.note.text() == BLOCKED
    assert problems(page) == []
    # The knob goes back, although the click had moved it.
    assert knob_place(page) == 5


def test_copy_that_cannot_be_started_with_windows_says_only_that(make_page, registry):
    registry.keys[RUN_KEY][NAME] = (OTHER, REG_SZ)
    approve(registry, OFF)
    page = make_page(None)
    assert page.note.text() == STRINGS["general.autostart_unavailable"]
    assert not page.autostart.isEnabled() and not page.autostart.isChecked()


def test_switch_cannot_be_used_while_what_windows_keeps_is_not_known(
    make_page, registry
):
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    approve(registry, ON)
    page = make_page()
    # Only the second key cannot be read.
    real = registry.OpenKey

    def open_key(root, path, reserved=0, access=0):
        if path == APPROVED_KEY:
            raise PermissionError(5, "Access is denied")
        return real(root, path, reserved, access)

    registry.OpenKey = open_key
    show_again(page)
    assert problems(page) == ["unknown"]
    assert not page.autostart.isEnabled() and page.autostart.isChecked()
    assert not page.note.isVisible()
    registry.OpenKey = real
    show_again(page)
    assert problems(page) == []
    assert page.autostart.isEnabled() and page.autostart.isChecked()


# The copies of the records and the settings.

FOLDER = "位置："
LATEST = "上次备份："


def shown(page):
    """Return the lines below the second card, as the user reads them."""
    return page.backup_note.text().replace("\u200b", "").split("\n")


def copy_problems(page):
    names = "backup_failed", "cannot_choose"
    return [name for name in names if getattr(page, name).isVisible()]


def choose(page, answer):
    page.file_dialog.answer = answer
    QTest.mouseClick(page.change_folder, Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def wait_for_new_click():
    QTest.qWait(QApplication.doubleClickInterval() + 50)


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_fourth_card_says_where_the_copies_go(page, backups, data):
    cards = page.findChildren(SettingBlock)
    assert cards == [
        page.language_card,
        page.look_card,
        page.handwriting_card,
        page.card,
        page.day_start_card,
        page.backup_card,
    ]
    card = page.backup_card
    assert card.titleLabel.text() == STRINGS["general.backup"] == "自动备份"
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    assert card.height() == 70
    button = page.change_folder
    assert isinstance(button, Button) and button.parentWidget() is card
    assert button.text() == STRINGS["general.backup_change"] == "更改文件夹"
    assert page.default_folder.text() == STRINGS["general.backup_default"] == "恢复默认"
    # Nothing was copied yet, and nothing is by looking at the page.
    assert shown(page) == [FOLDER + str(data / "backups")]
    assert STRINGS["general.backup_folder"] == FOLDER + "{folder}"
    assert not (data / "backups").exists()
    assert not page.default_folder.isVisible()
    assert copy_problems(page) == []
    note = page.backup_note
    assert note.isVisible() and note.wordWrap()
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert (note.lightColor, note.darkColor) == HINT_TEXT
    assert page.file_dialog.calls == []


def test_note_has_the_day_of_the_last_copy(make_page, backups, data):
    backups.back_up()
    page = make_page()
    assert shown(page) == [FOLDER + str(data / "backups"), LATEST + "2026-12-09"]
    assert STRINGS["general.backup_day"] == LATEST + "{day}"
    assert copy_problems(page) == []
    assert not page.default_folder.isVisible()


@pytest.mark.parametrize("name", ["mine", "my copies, 备份; a&b"])
def test_chosen_folder_is_used_and_gets_a_copy_at_once(
    page, backups, settings, data, tmp_path, name
):
    mine = tmp_path / name
    choose(page, str(mine))
    owner = int(page.window().winId())
    assert page.file_dialog.calls == [(owner, "选择备份文件夹", "选择文件夹", [])]
    assert STRINGS["general.backup_choose"] == "选择备份文件夹"
    assert STRINGS["general.backup_select"] == "选择文件夹"
    assert settings.backup_folder == mine
    assert names(mine) == ["2026-12-09"]
    assert names(mine / "2026-12-09") == ["records.db", "settings.ini"]
    assert not (data / "backups").exists()
    assert shown(page) == [FOLDER + str(mine), LATEST + "2026-12-09"]
    assert page.default_folder.isVisible()
    assert copy_problems(page) == []


def test_choosing_nothing_changes_nothing(page, backups, settings, data, monkeypatch):
    # What Qt would only print, if the click raised something.
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    choose(page, None)
    assert errors == []
    assert len(page.file_dialog.calls) == 1
    assert settings.backup_folder is None
    assert shown(page) == [FOLDER + str(data / "backups")]
    assert not (data / "backups").exists()
    assert not page.default_folder.isVisible()
    assert copy_problems(page) == []


def test_button_below_goes_back_to_the_first_folder(
    page, backups, settings, data, tmp_path
):
    mine = tmp_path / "mine"
    choose(page, str(mine))
    wait_for_new_click()
    QTest.mouseClick(page.default_folder, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert settings.backup_folder is None
    assert shown(page) == [FOLDER + str(data / "backups"), LATEST + "2026-12-09"]
    assert names(data / "backups") == ["2026-12-09"]
    assert not page.default_folder.isVisible()
    # What the other folder has stays there.
    assert names(mine / "2026-12-09") == ["records.db", "settings.ini"]
    assert len(page.file_dialog.calls) == 1


def test_buttons_can_be_used_with_the_keyboard(page, settings, tmp_path):
    page.file_dialog.answer = str(tmp_path / "mine")
    page.change_folder.setFocus()
    QTest.keyClick(page.change_folder, Qt.Key.Key_Space)
    assert settings.backup_folder == tmp_path / "mine"
    wait_for_new_click()
    page.default_folder.setFocus()
    QTest.keyClick(page.default_folder, Qt.Key.Key_Space)
    assert settings.backup_folder is None


COPY_PROBLEM_TEXTS = {
    "backup_failed": (
        "备份失败",
        "无法写入所选文件夹。请检查它是否存在、能否写入，或更换文件夹",
    ),
    "cannot_choose": ("无法打开选择文件夹的窗口", "请重试"),
}


@pytest.mark.parametrize("name", list(COPY_PROBLEM_TEXTS))
def test_problems_with_the_copies_are_said_in_bars(page, name):
    bar = getattr(page, name)
    assert isinstance(bar, ErrorBar)
    texts = tuple(label.text() for label in bar.findChildren(QLabel))
    assert texts == COPY_PROBLEM_TEXTS[name]
    assert texts == (STRINGS[f"general.{name}"], STRINGS[f"general.{name}_hint"])


def test_copy_that_fails_is_said_until_one_works(page, backups, settings, tmp_path):
    (tmp_path / "taken").write_bytes(b"a file")
    choose(page, str(tmp_path / "taken" / "copies"))
    assert copy_problems(page) == ["backup_failed"]
    # Where it failed, and without a day.
    assert shown(page) == [FOLDER + str(tmp_path / "taken" / "copies")]
    assert page.default_folder.isVisible()
    assert problems(page) == []
    show_again(page)
    assert copy_problems(page) == ["backup_failed"]
    wait_for_new_click()
    choose(page, None)
    assert copy_problems(page) == ["backup_failed"]
    wait_for_new_click()
    choose(page, str(tmp_path / "free"))
    assert copy_problems(page) == []
    assert shown(page) == [FOLDER + str(tmp_path / "free"), LATEST + "2026-12-09"]


def test_copy_that_failed_when_the_app_started_is_said(
    make_page, backups, settings, tmp_path
):
    (tmp_path / "taken").write_bytes(b"a file")
    settings.backup_folder = tmp_path / "taken" / "copies"
    backups.back_up()
    page = make_page()
    assert copy_problems(page) == ["backup_failed"]
    wait_for_new_click()
    QTest.mouseClick(page.default_folder, Qt.MouseButton.LeftButton)
    assert copy_problems(page) == []
    assert settings.backup_folder is None


def test_window_that_cannot_be_shown_is_said_until_it_can(
    page, backups, settings, data, tmp_path
):
    choose(page, OSError("no window"))
    assert copy_problems(page) == ["cannot_choose"]
    assert settings.backup_folder is None
    assert shown(page) == [FOLDER + str(data / "backups")]
    assert not (data / "backups").exists()
    wait_for_new_click()
    choose(page, None)
    assert copy_problems(page) == []
    wait_for_new_click()
    choose(page, OSError("no window"))
    wait_for_new_click()
    choose(page, str(tmp_path / "mine"))
    assert copy_problems(page) == []
    assert settings.backup_folder == tmp_path / "mine"


def test_other_errors_of_choosing_are_not_hidden(page, settings):
    page.file_dialog.answer = ValueError("a mistake in the code")
    with pytest.raises(ValueError):
        page._choose_folder()
    assert copy_problems(page) == []
    assert settings.backup_folder is None


@pytest.mark.parametrize("slow", [False, True])
@pytest.mark.parametrize("target", ["change", "default", "switch"])
def test_quick_second_click_after_the_window_closed_does_nothing(
    page, settings, registry, tmp_path, target, slow
):
    """The first one was on the button of the window of Windows."""
    if slow:
        # Choosing usually takes longer than a double click.
        page.file_dialog.while_open = wait_for_new_click
    choose(page, str(tmp_path / "mine"))
    assert settings.backup_folder == tmp_path / "mine"
    page.file_dialog.answer = str(tmp_path / "other")
    widget = {
        "change": page.change_folder,
        "default": page.default_folder,
        "switch": page.autostart.indicator,
    }[target]

    def changed():
        return (
            len(page.file_dialog.calls) > 1
            or settings.backup_folder != tmp_path / "mine"
            or started(registry) is not None
        )

    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert not changed()
    # Later, it works again.
    wait_for_new_click()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert changed()


def test_quick_clicks_on_the_switch_still_count(page, registry):
    for on in (True, False, True):
        QTest.mouseClick(page.autostart.indicator, Qt.MouseButton.LeftButton)
        assert bool(started(registry)) == on


def test_page_shows_the_folder_again_whenever_it_is_shown(
    page, backups, settings, data, tmp_path
):
    # Changed elsewhere, such as in the file of the settings.
    settings.backup_folder = tmp_path / "elsewhere"
    show_again(page)
    assert shown(page) == [FOLDER + str(tmp_path / "elsewhere")]
    assert page.default_folder.isVisible()
    assert not (tmp_path / "elsewhere").exists()
    settings.backup_folder = None
    show_again(page)
    assert shown(page) == [FOLDER + str(data / "backups")]
    assert not page.default_folder.isVisible()


def test_folder_can_be_broken_into_lines_anywhere(page, tmp_path):
    long = tmp_path / ("a" * 300)
    choose(page, str(long))
    text = page.backup_note.text()
    assert text.replace("\u200b", "").startswith(FOLDER + str(long))
    path = text.split("\n")[0].removeprefix(FOLDER)
    assert path == "\u200b".join(str(long))


def look(page):
    """What the button for the look says, and what is saved."""
    return page.look.text(), page._settings.style


def test_page_of_settings_that_were_never_told_a_look_is_for_the_own_look(
    app, registry, backups, data
):
    fresh = Settings(data / "fresh.ini")
    page = GeneralPage(Autostart(COMMAND, registry), backups, FakeDialog(), fresh)
    try:
        page.resize(580, 520)
        page.show()
        QApplication.processEvents()
        assert look(page) == ("GoDraw", "godraw")
        # With the switch that is only for the own look.
        assert page.handwriting_card.isVisible()
        assert page.handwriting.isChecked()
    finally:
        page.close()
        page.deleteLater()


def test_second_card_has_a_button_for_the_look_which_is_that_of_windows(page):
    cards = page.findChildren(SettingBlock)
    card = cards[1]
    assert card is page.look_card
    assert card.titleLabel.text() == STRINGS["general.style"]
    assert STRINGS["general.style"] == "".join(map(chr, STYLE_TITLE))
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    assert card.height() == 70
    # Just below the one for the language, and before the others.
    assert card.y() - (cards[0].y() + cards[0].height()) == 4
    assert card.size() == cards[0].size()
    assert page.card.y() - (card.y() + card.height()) == 16
    button = page.look
    assert isinstance(button, MenuButton) and button.parentWidget() is card
    assert button.isEnabled()
    assert look(page) == ("Windows 11", "windows")
    # A screen reader says what the button is for.
    assert button.accessibleDescription() == STRINGS["general.style"]


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_menu_names_the_looks_the_same_in_every_language(
    make_page, use_language, language
):
    use_language(language)
    page = make_page()
    texts = [action.text() for action in page.look.menu().actions()]
    assert texts == ["Windows 11", "GoDraw"]
    assert page.look.menu().parent() is page


@pytest.mark.parametrize("name, text", [("godraw", "GoDraw"), ("windows", "Windows 11")])
def test_chosen_look_is_saved_at_once_and_shown(page, settings, data, name, text):
    seen = []
    settings.changed.connect(lambda: seen.append(settings.style))
    # Not what it is at first.
    other = STYLES.index(name) ^ 1
    page.look.menu().actions()[other].trigger()
    seen.clear()

    page.look.menu().actions()[STYLES.index(name)].trigger()

    assert look(page) == (text, name)
    assert seen == [name]
    settings.save()
    assert Settings(data / "settings.ini").style == name
    # The language is another setting.
    assert chosen(page) == (STRINGS["general.language_system"], "")


def test_choosing_a_look_leaves_the_focus_on_its_button(page):
    page.activateWindow()
    page.autostart.indicator.setFocus()
    QApplication.processEvents()

    page.look.menu().actions()[1].trigger()

    assert QApplication.focusWidget() is page.look


def test_saved_look_is_shown_from_the_start(make_page, settings):
    settings.style = "godraw"
    page = make_page()
    assert look(page) == ("GoDraw", "godraw")


def test_look_that_changes_elsewhere_is_shown(page, settings):
    settings.style = "godraw"
    assert look(page) == ("GoDraw", "godraw")
    settings.style = "windows"
    assert look(page) == ("Windows 11", "windows")
    # Other settings leave it.
    settings.transparency = 30
    assert look(page) == ("Windows 11", "windows")


DAY_START_TITLE = [0x4E00, 0x5929, 0x7684, 0x5F00, 0x59CB, 0x65F6, 0x95F4]
HOURS = [f"{hour}:00" for hour in range(13)]


def day_start(page):
    """What the button for the start of a day says, and what is saved."""
    return page.day_start.text(), page._settings.day_start


def test_card_for_the_start_of_a_day_is_between_autostart_and_the_copies(page):
    card = page.day_start_card
    assert card.titleLabel.text() == STRINGS["general.day_start"]
    assert STRINGS["general.day_start"] == "".join(map(chr, DAY_START_TITLE))
    # Nothing explains it.
    assert not card.contentLabel.isVisible() and not card.contentLabel.text()
    assert card.height() == 70 and card.size() == page.card.size()
    assert page.card.geometry().bottom() < card.y()
    assert card.geometry().bottom() + 1 + 16 == page.backup_card.y()
    button = page.day_start
    assert isinstance(button, MenuButton) and button.parentWidget() is card
    assert button.isEnabled()
    # Midnight, unless another hour was chosen.
    assert day_start(page) == ("0:00", 0)
    # A screen reader says what the button is for.
    assert button.accessibleDescription() == STRINGS["general.day_start"]


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_menu_offers_each_hour_until_noon_in_every_language(
    make_page, use_language, language
):
    use_language(language)
    page = make_page()
    texts = [action.text() for action in page.day_start.menu().actions()]
    assert texts == HOURS
    assert page.day_start.menu().parent() is page
    title = strings.load(language)["general.day_start"]
    assert page.day_start_card.titleLabel.text() == title


@pytest.mark.parametrize("hour", [4, 12, 0])
def test_chosen_hour_is_saved_at_once_and_shown(page, settings, data, hour):
    seen = []
    settings.changed.connect(lambda: seen.append(settings.day_start))
    # Not what it is at first.
    page.day_start.menu().actions()[7].trigger()
    seen.clear()

    page.day_start.menu().actions()[hour].trigger()

    assert day_start(page) == (HOURS[hour], hour)
    assert seen == [hour]
    settings.save()
    assert Settings(data / "settings.ini").day_start == hour
    # The others are other settings.
    assert look(page) == ("Windows 11", "windows")
    assert chosen(page) == (STRINGS["general.language_system"], "")


def test_choosing_an_hour_leaves_the_focus_on_its_button(page):
    page.activateWindow()
    page.autostart.indicator.setFocus()
    QApplication.processEvents()

    page.day_start.menu().actions()[5].trigger()

    assert QApplication.focusWidget() is page.day_start


def test_saved_hour_is_shown_from_the_start(make_page, settings):
    settings.day_start = 6
    page = make_page()
    assert day_start(page) == ("6:00", 6)


def test_hour_that_changes_elsewhere_is_shown(page, settings):
    settings.day_start = 12
    assert day_start(page) == ("12:00", 12)
    settings.day_start = 3
    assert day_start(page) == ("3:00", 3)
    # Other settings leave it.
    settings.style = "godraw"
    assert day_start(page) == ("3:00", 3)


def test_last_card_uninstalls_it_after_a_question(make_page):
    wanted = []
    page = make_page(uninstall=wanted.append)
    card = page.findChildren(SettingBlock)[-1]
    assert card.isVisible() and card.titleLabel.text() == "卸载 GoDraw"
    assert page.uninstall.parentWidget() is card and page.uninstall.text() == "卸载"
    # Below all others.
    assert all(
        card.y() > other.geometry().bottom()
        for other in page.findChildren(SettingBlock)[:-1]
        if other.isVisible()
    )

    def answer(discards, confirms):
        page.uninstall.click()
        QApplication.processEvents()
        (box,) = [b for b in page.findChildren(QMessageBox) if b.isVisible()]
        assert box.text() == "卸载 GoDraw？"
        assert box.informativeText() == STRINGS["general.uninstall_text"]
        check = box.checkBox()
        assert check.text() == "记录、设置和自动备份移到回收站"
        # The records stay unless the user chooses otherwise.
        assert not check.isChecked()
        assert box.defaultButton() is box.escapeButton()
        check.setChecked(discards)
        confirm, = [b for b in box.buttons() if b.text() == "卸载"]
        (confirm if confirms else box.escapeButton()).click()
        QApplication.processEvents()

    answer(False, False)
    answer(True, False)
    assert wanted == []
    answer(False, True)
    answer(True, True)
    assert wanted == [False, True]


def test_copy_that_was_not_installed_cannot_be_uninstalled(page):
    texts = [card.titleLabel.text() for card in page.findChildren(SettingBlock)]
    assert len(texts) == 6 and "卸载 GoDraw" not in texts


def test_quick_clicks_do_not_uninstall_it(make_page):
    wanted = []
    page = make_page(uninstall=wanted.append)
    page.move(200, 200)
    QApplication.processEvents()
    middle = page.uninstall.rect().center()
    position = page.uninstall.mapToGlobal(middle)
    QTest.mouseClick(page.uninstall, Qt.MouseButton.LeftButton, pos=middle)
    QApplication.processEvents()
    (box,) = page.findChildren(QMessageBox)
    (confirm,) = [b for b in box.buttons() if b.text() == "卸载"]
    # The question is there, and the user still clicks.
    box.move(box.pos() + position - confirm.mapToGlobal(confirm.rect().center()))
    QApplication.processEvents()
    place = confirm.mapFromGlobal(position)
    assert confirm.rect().contains(place)
    for _ in range(2):
        QTest.mouseClick(confirm, Qt.MouseButton.LeftButton, pos=place)
        assert box.isVisible() and wanted == []
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    QTest.mouseClick(confirm, Qt.MouseButton.LeftButton, pos=place)
    assert wanted == [False]
