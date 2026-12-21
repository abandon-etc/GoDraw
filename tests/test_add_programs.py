"""Adding programs on the timing page (F1), with the window of Windows replaced."""

import pytest
from helpers import wait_for_new_click
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QPushButton, QVBoxLayout, QWidget
from settings_files import (
    in_use,
    open_settings,
    programs_after_restart,
    programs_content,
)
from test_shortcuts import link_info, shortcut
from test_timing_page import (  # noqa: F401
    NAMES,
    geometry,
    no_question,
    open_window,
    path,
    update,
    visible_area,
)

from godraw.clicks import ClickFilter
from godraw.programs import MAX_PROGRAMS
from godraw.strings import STRINGS


class FakeDialog:
    """Answers like the window of Windows would, after the user chose."""

    def __init__(self, answer=None):
        self.answer = answer
        self.calls = []
        # Called while it is "open", like slots.
        self.while_open = lambda: None

    def choose(self, owner, title, ok_label, types):
        self.calls.append((owner, title, ok_label, types))
        self.while_open()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def close(self):
        pass


@pytest.fixture
def page_with(open_window, path):
    """Return a function that opens the timing page with these programs."""

    def page_with(programs, answer=None):
        settings = open_settings(path, programs_content(*programs))
        page = open_window(settings).timing
        page.file_dialog = FakeDialog(answer)
        return settings, page

    return page_with


def add(page):
    QTest.mouseClick(page.programs.add_button, Qt.MouseButton.LeftButton)
    update()


def message(page):
    """Return the title and the text of the message, and close it with OK."""
    (box,) = page.window().findChildren(QMessageBox)
    assert box.isVisible()
    # Like questions, so that the floating window can still be used.
    assert box.windowModality() == Qt.WindowModality.WindowModal
    assert box.textFormat() == Qt.TextFormat.PlainText
    (button,) = box.buttons()
    assert button.text() == STRINGS["options.ok"]
    said = box.text(), box.informativeText()
    button.click()
    update()
    assert no_question(page)
    return said


def told(key, **values):
    return (
        STRINGS[f"programs.{key}_title"].format(**values),
        # Some titles say it all.
        STRINGS.get(f"programs.{key}_text", "").format(**values),
    )


def test_window_of_windows_is_asked_for_programs_and_shortcuts(page_with):
    _, page = page_with(NAMES)
    add(page)
    ((owner, title, ok_label, types),) = page.file_dialog.calls
    assert owner == int(page.window().winId())
    assert title == STRINGS["programs.choose"]
    assert ok_label == STRINGS["options.add"]
    assert types == [(STRINGS["programs.types"], "*.exe;*.lnk")]
    assert "*.exe" in types[0][0] and "*.lnk" in types[0][0]


def test_nothing_changes_if_nothing_was_chosen(page_with, path):
    settings, page = page_with(NAMES)
    add(page)
    assert no_question(page)
    assert settings.programs == NAMES
    assert programs_after_restart(path) == (True, NAMES)


def test_chosen_program_is_added_at_the_end_and_shown(page_with, path):
    many = tuple(f"program {number}.exe" for number in range(40))
    settings, page = page_with(many, "D:\\Tools\\Paint Tool\\PaintTool.EXE")
    add(page)
    assert no_question(page)
    assert settings.programs == (*many, "PaintTool.EXE")
    row = page.programs.rows[-1]
    assert row.name == "PaintTool.EXE"
    # It is scrolled to it.
    assert visible_area(page).contains(geometry(row, page.window()))
    assert programs_after_restart(path) == (True, (*many, "PaintTool.EXE"))


def test_program_of_a_shortcut_is_added(page_with, tmp_path):
    link = tmp_path / "Krita (x64).lnk"
    link.write_bytes(shortcut(link_info("C:\\Program Files\\Krita\\bin\\krita.exe")))
    settings, page = page_with(("a.exe",), str(link))
    add(page)
    assert no_question(page)
    assert settings.programs == ("a.exe", "krita.exe")


@pytest.mark.parametrize("target", [None, "C:\\Tools\\read me.txt"])
def test_shortcut_without_a_known_program_asks_for_the_program(
    page_with, tmp_path, target
):
    link = tmp_path / "Wacom Center.lnk"
    data = shortcut(link_info(target)) if target else shortcut(flags=0)
    link.write_bytes(data)
    settings, page = page_with(NAMES, str(link))
    add(page)
    assert message(page) == told("unknown", name="Wacom Center.lnk")
    assert ".exe" in told("unknown", name="x")[1]
    assert settings.programs == NAMES


@pytest.mark.parametrize("chosen", ["krita.exe", "KRITA.EXE", "Krita.exe"])
def test_listed_program_is_not_added_again(page_with, chosen):
    settings, page = page_with(("a.exe", "krita.exe"), f"C:\\Krita\\{chosen}")
    add(page)
    assert message(page) == told("listed", name=chosen)
    assert settings.programs == ("a.exe", "krita.exe")


def test_full_list_is_not_longer(page_with):
    names = tuple(f"program {number}.exe" for number in range(MAX_PROGRAMS))
    settings, page = page_with(names[:-1], "C:\\last.exe")
    add(page)
    assert no_question(page)
    assert settings.programs == (*names[:-1], "last.exe")
    page.file_dialog.answer = "C:\\one too many.exe"
    wait_for_new_click()
    add(page)
    assert message(page) == told("full", count=MAX_PROGRAMS)
    assert settings.programs == (*names[:-1], "last.exe")
    assert MAX_PROGRAMS == 100


def test_window_that_cannot_be_shown_is_explained(page_with):
    settings, page = page_with(NAMES, OSError("no window"))
    add(page)
    assert message(page) == told("cannot_choose")
    assert settings.programs == NAMES


def test_list_as_it_is_after_the_window_closed_is_used(page_with):
    settings, page = page_with(NAMES, "C:\\new.exe")

    def change():
        settings.programs = ("c.exe", "x.exe")

    page.file_dialog.while_open = change
    add(page)
    assert settings.programs == ("c.exe", "x.exe", "new.exe")
    assert [row.name for row in page.programs.rows] == list(settings.programs)


def test_unknown_list_is_read_again_before_a_program_is_added(open_window, path):
    path.parent.mkdir()
    path.write_text(programs_content("a.exe", "b.exe"))
    with in_use(path):
        settings = open_settings(path)
        page = open_window(settings).timing
        page.file_dialog = FakeDialog("C:\\new.exe")
        # Others would be lost, because the file cannot be read yet.
        add(page)
        assert message(page) == told("unreadable")
        assert settings.programs == ()
    wait_for_new_click()
    add(page)
    assert no_question(page)
    assert settings.programs == ("a.exe", "b.exe", "new.exe")
    assert programs_after_restart(path) == (True, ("a.exe", "b.exe", "new.exe"))


def test_list_that_qt_read_while_it_was_in_use_is_kept(open_window, path):
    path.parent.mkdir()
    path.write_text(programs_content("a.exe", "b.exe"))
    with in_use(path):
        settings = open_settings(path)
    file = settings._file

    def too_early():
        # Qt read it again just before it was free, and later after that.
        del file.sync

    file.sync = too_early
    assert settings.known_programs() == ("a.exe", "b.exe")
    assert "sync" not in vars(file)
    page = open_window(settings).timing
    page.file_dialog = FakeDialog("C:\\new.exe")
    add(page)
    assert no_question(page)
    assert settings.programs == ("a.exe", "b.exe", "new.exe")
    assert programs_after_restart(path) == (True, ("a.exe", "b.exe", "new.exe"))


def test_list_missing_from_a_readable_file_is_empty(open_window, path):
    path.parent.mkdir()
    # Damaged, because both are always saved together.
    path.write_text("[General]\nautomatic_timing=true\n")
    settings = open_settings(path)
    assert settings.known_programs() == ()
    page = open_window(settings).timing
    page.file_dialog = FakeDialog("C:\\new.exe")
    add(page)
    assert settings.programs == ("new.exe",)


def test_known_programs_are_not_read_again(path):
    settings = open_settings(path, programs_content("a.exe"))
    settings.programs = ("a.exe", "b.exe")
    path.write_text(programs_content("x.exe"))
    assert settings.known_programs() == ("a.exe", "b.exe")


def test_long_names_are_shortened_in_messages(page_with):
    name = "a" * 50 + ".exe"
    settings, page = page_with((name,), f"C:\\{name.upper()}")
    add(page)
    title, _ = message(page)
    assert title == told("listed", name=f"{'A' * 20}\u2026{'A' * 15}.EXE")[0]


@pytest.mark.parametrize("slow", [False, True])
@pytest.mark.parametrize("target", ["delete", "add"])
def test_quick_second_click_after_the_window_closed_does_nothing(
    page_with, target, slow
):
    """The first one was on the button of the window of Windows."""
    settings, page = page_with(NAMES, "C:\\new.exe")
    if slow:
        # Choosing usually takes longer than a double click.
        page.file_dialog.while_open = wait_for_new_click
    add(page)
    assert settings.programs == (*NAMES, "new.exe")
    page.file_dialog.answer = "C:\\other.exe"
    button = page.programs.add_button
    if target == "delete":
        button = page.programs.rows[0].delete_button
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    update()
    assert no_question(page)
    assert len(page.file_dialog.calls) == 1
    # Later, it works again.
    wait_for_new_click()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    update()
    if target == "delete":
        assert not no_question(page)
    else:
        assert settings.programs == (*NAMES, "new.exe", "other.exe")


def test_only_the_next_quick_click_is_blocked(app):
    clicks = ClickFilter(None)
    first, second = QPushButton("first"), QPushButton("second")
    widget = QWidget()
    layout = QVBoxLayout(widget)
    for button in (first, second):
        layout.addWidget(button)
        button.installEventFilter(clicks)
    layout.setSpacing(100)
    widget.show()
    update()
    counted = []
    first.clicked.connect(lambda: counted.append("first"))
    second.clicked.connect(lambda: counted.append("second"))
    # Even if the last click was long ago.
    wait_for_new_click()
    clicks.block()
    QTest.mouseClick(second, Qt.MouseButton.LeftButton)
    assert counted == []
    wait_for_new_click()
    QTest.mouseClick(first, Qt.MouseButton.LeftButton)
    # A quick click on another button counts again, like before.
    QTest.mouseClick(second, Qt.MouseButton.LeftButton)
    assert counted == ["first", "second"]
    widget.close()


def test_list_of_a_file_that_was_deleted_is_empty(open_window, path):
    path.parent.mkdir()
    path.write_text(programs_content("a.exe"))
    with in_use(path):
        settings = open_settings(path)
    path.unlink()
    page = open_window(settings).timing
    page.file_dialog = FakeDialog("C:\\new.exe")
    add(page)
    assert no_question(page)
    assert settings.programs == ("new.exe",)


def test_quick_clicks_do_not_close_the_message(page_with):
    settings, page = page_with(NAMES, "C:\\a.exe")
    add(page)
    (box,) = page.window().findChildren(QMessageBox)
    (button,) = box.buttons()
    center = button.rect().center()
    # The second click of a double click on the button of the window.
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=center)
    update()
    assert box.isVisible()
    wait_for_new_click()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=center)
    update()
    assert no_question(page)


def test_message_closes_with_escape(page_with):
    settings, page = page_with(NAMES, "C:\\a.exe")
    add(page)
    (box,) = page.window().findChildren(QMessageBox)
    QTest.keyClick(box, Qt.Key.Key_Escape)
    update()
    assert no_question(page)
    assert settings.programs == NAMES


@pytest.mark.parametrize("programs", [NAMES, ()])
def test_add_button_is_next_to_the_title_of_the_list(page_with, programs):
    _, page = page_with(programs)
    button = page.programs.add_button
    assert button.isVisible() and button.isEnabled()
    assert button.text() == STRINGS["options.add"]
    # Above the list, on the right, like for the categories and steps.
    area = geometry(button, page.window())
    below = page.programs.rows[0] if programs else page.programs.empty
    first = geometry(below, page.window())
    assert area.bottom() < first.top()
    assert area.right() == first.right()
