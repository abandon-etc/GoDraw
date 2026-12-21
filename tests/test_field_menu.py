"""The menu of a field for a click with the right button."""

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint
from PySide6.QtGui import QContextMenuEvent, QKeySequence
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from godraw import floating_window, strings
from godraw.menus import FIELD_TEXTS, ICON, FieldMenu
from godraw.options_page import NameField
from godraw.record_editor import DateField, TimeField
from godraw.strings import LANGUAGES
from godraw.timing_page import MinutesBox
from test_own_buttons import looks  # noqa: F401


def text(*codes):
    return "".join(map(chr, codes))


TEXTS = {
    "zh_CN": [
        text(0x526A, 0x5207),
        text(0x590D, 0x5236),
        text(0x7C98, 0x8D34),
        text(0x64A4, 0x9500),
        text(0x5168, 0x9009),
    ],
    "en": ["Cut", "Copy", "Paste", "Undo", "Select all"],
    "ja": [
        text(0x5207, 0x308A, 0x53D6, 0x308A),
        text(0x30B3, 0x30D4, 0x30FC),
        text(0x8CBC, 0x308A, 0x4ED8, 0x3051),
        text(0x5143, 0x306B, 0x623B, 0x3059),
        text(0x3059, 0x3079, 0x3066, 0x9078, 0x629E),
    ],
}
KEYS = ["Ctrl+X", "Ctrl+C", "Ctrl+V", "Ctrl+Z", "Ctrl+A"]
FIELDS = {
    "name": NameField,
    "minutes": lambda: MinutesBox("Minutes", range(1, 100)),
    "date": DateField,
    "time": TimeField,
}


class Clipboard:
    """Off screen there is none, and the menu asks it for a text."""

    held = "xyz"

    def mimeData(self):
        data = QMimeData()
        if self.held:
            data.setText(self.held)
        return data


def inner(field):
    """The part of a field that the text is in, and that is clicked."""
    return field if isinstance(field, QLineEdit) else field.lineEdit()


@pytest.fixture
def made(app):
    """Make fields, each in something else like in a page, and delete them
    with their menus when the test ends."""
    fields, holders = [], []

    def make(kind="name", text="abc"):
        field = FIELDS[kind]()
        holders.append(QWidget())
        field.setParent(holders[-1])
        fields.append(field)
        if kind == "name":
            field.setText(text)
        return field

    yield make
    for field in fields:
        for menu in inner(field).findChildren(FieldMenu):
            menu.close()
    for holder in holders:
        holder.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def clipboard(monkeypatch):
    held = Clipboard()
    monkeypatch.setattr(QApplication, "clipboard", staticmethod(lambda: held))
    return held


def click(field, at=QPoint(5, 5)):
    """Click a field with the right button, and return the menus it has."""
    # Without a method of its own, PySide would call that of Qt, which waits
    # until the menu is closed: the test would not end.
    assert "exec" in vars(FieldMenu)
    edit = inner(field)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, edit.mapToGlobal(at))
    QApplication.sendEvent(edit, event)
    QApplication.processEvents()
    return edit.findChildren(FieldMenu)


def menu_of(field):
    """The one menu that a field shows for a click with the right button."""
    (menu,) = click(field)
    assert menu.isVisible()
    return menu


def texts(menu):
    return [action.text() for action in menu.actions()]


def keys(menu):
    portable = QKeySequence.SequenceFormat.PortableText
    return [action.shortcut().toString(portable) for action in menu.actions()]


@pytest.mark.parametrize("language", LANGUAGES)
def test_texts_are_in_every_language(language):
    assert len(FIELD_TEXTS) == 5
    assert [strings.load(language)[name] for name in FIELD_TEXTS] == TEXTS[language]


@pytest.mark.parametrize("kind", FIELDS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_menu_of_a_field_is_in_the_language(made, clipboard, use_language, language, kind):
    use_language(language)
    field = made(kind)
    inner(field).selectAll()
    assert inner(field).selectedText()
    menu = menu_of(field)
    assert type(menu) is FieldMenu
    # Each text with the keys for what it does.
    assert texts(menu) == TEXTS[language]
    assert keys(menu) == KEYS


def test_menu_is_in_the_language_that_is_used_when_it_opens(made, clipboard, use_language):
    field = made()
    field.selectAll()
    assert texts(menu_of(field)) == TEXTS["zh_CN"]
    use_language("en")
    assert texts(click(field)[-1]) == TEXTS["en"]


@pytest.mark.parametrize("kind", FIELDS)
def test_menu_opens_where_the_field_was_clicked(made, clipboard, monkeypatch, kind):
    opened = []
    monkeypatch.setattr(FieldMenu, "exec", lambda menu, place: opened.append((menu, place)))
    field = made(kind)
    field.move(300, 200)
    at = QPoint(9, 7)
    click(field, at)
    ((menu, place),) = opened
    # It is the menu of the part with the text, which it cuts and pastes.
    assert menu.parent() is inner(field)
    assert place == inner(field).mapToGlobal(at)
    assert place != at


def test_menu_is_shown_at_its_place_like_the_other_menus(made, clipboard, monkeypatch):
    monkeypatch.setattr(floating_window, "wants_animations", lambda: False)
    field = made()
    field.selectAll()
    place = QPoint(120, 90)
    menu = FieldMenu(field)
    menu.exec(place)
    assert menu.isVisible()
    assert menu.view.mapToGlobal(QPoint()) == place


def test_menu_offers_what_can_be_done_each_time_it_opens(made, clipboard):
    field = made()
    field.selectAll()
    menu = FieldMenu(field)
    menu.exec(QPoint(120, 90))
    assert len(menu.actions()) == 5
    menu.close()
    field.deselect()
    menu.exec(QPoint(120, 90))
    # Not what it offered before, nor twice.
    assert texts(menu) == TEXTS["zh_CN"][2:]


def test_items_do_what_they_say(made, clipboard, monkeypatch):
    field = made()
    field.insert("d")
    field.selectAll()
    done = []
    for name in ("cut", "copy", "paste", "undo", "selectAll"):
        monkeypatch.setattr(field, name, lambda *_, name=name: done.append(name))
    for number in range(5):
        click(field)[-1].actions()[number].trigger()
    assert done == ["cut", "copy", "paste", "undo", "selectAll"]


def test_field_that_can_not_be_written_in_can_only_be_copied_and_selected(made, clipboard):
    field = made()
    field.insert("d")
    field.setReadOnly(True)
    field.selectAll()
    wanted = TEXTS["zh_CN"]
    assert texts(menu_of(field)) == [wanted[1], wanted[4]]


def test_hidden_text_can_not_be_cut_or_copied(made, clipboard):
    field = made()
    field.setEchoMode(QLineEdit.EchoMode.Password)
    field.selectAll()
    assert texts(menu_of(field)) == TEXTS["zh_CN"][2:]


def test_text_for_undoing_is_on_what_undoes(made, clipboard):
    field = made()
    field.insert("d")
    assert field.text() == "abcd"
    menu = menu_of(field)
    # Nothing is selected, so there is nothing to cut or copy.
    assert texts(menu) == TEXTS["zh_CN"][2:]
    menu.actions()[1].trigger()
    assert field.text() == "abc"


def test_text_for_selecting_all_is_on_what_selects_all(made, clipboard):
    field = made()
    menu = menu_of(field)
    assert texts(menu)[-1] == TEXTS["zh_CN"][4]
    menu.actions()[-1].trigger()
    assert field.selectedText() == "abc"


def test_empty_field_can_only_be_pasted_into(made, clipboard):
    field = made(text="")
    assert texts(menu_of(field)) == [TEXTS["zh_CN"][2]]


def test_empty_field_has_no_menu_without_a_text_to_paste(made, clipboard):
    clipboard.held = ""
    (menu,) = click(made(text=""))
    assert not menu.isVisible()


class EmptyText:
    """Has a text, but nothing in it."""

    def mimeData(self):
        data = QMimeData()
        data.setText("")
        return data


def test_nothing_is_pasted_from_an_empty_text(made, monkeypatch):
    monkeypatch.setattr(QApplication, "clipboard", staticmethod(EmptyText))
    assert EmptyText().mimeData().hasText()
    field = made()
    field.selectAll()
    wanted = TEXTS["zh_CN"]
    assert texts(menu_of(field)) == wanted[:2] + wanted[3:]


def test_nothing_is_pasted_without_a_text_to_paste(made, clipboard):
    clipboard.held = ""
    field = made()
    field.selectAll()
    wanted = TEXTS["zh_CN"]
    assert texts(menu_of(field)) == wanted[:2] + wanted[3:]


@pytest.mark.parametrize("kind", FIELDS)
def test_menu_has_icons_in_the_look_of_windows(made, clipboard, looks, kind):
    looks("windows")
    field = made(kind)
    inner(field).selectAll()
    menu = menu_of(field)
    icons = [action.property(ICON) for action in menu.actions()]
    # Like it always had: none for selecting all.
    assert icons == ["CUT", "COPY", "PASTE", "UNDO", None]
    # And so room for them before the texts.
    assert menu.view.has_icons()
    assert menu.view.text_left() == 16 + 28


@pytest.mark.parametrize("handwriting", [False, True])
@pytest.mark.parametrize("kind", FIELDS)
def test_menu_is_without_icons_in_the_own_look(made, clipboard, looks, kind, handwriting):
    looks("godraw", handwriting=handwriting)
    field = made(kind)
    inner(field).selectAll()
    menu = menu_of(field)
    assert not menu.view.has_icons()
    # And so without the room for them before the texts.
    assert menu.view.text_left() == 20


def test_menu_has_its_icons_again_in_the_look_of_windows(made, clipboard, looks):
    field = made()
    field.selectAll()
    looks("godraw")
    assert not menu_of(field).view.has_icons()
    looks("windows")
    assert click(field)[-1].view.has_icons()


@pytest.mark.parametrize("name", ["copy", "cut"])
def test_menu_that_opens_keeps_what_is_selected_for_what_it_does(
    made, clipboard, monkeypatch, name
):
    field = made()
    holder = field.parentWidget()
    holder.show()
    holder.activateWindow()
    field.setFocus()
    QApplication.processEvents()
    field.selectAll()
    found = []
    monkeypatch.setattr(field, name, lambda *_: found.append(field.selectedText()))
    menu = FieldMenu(field)
    menu.exec(field.mapToGlobal(QPoint(5, 5)), animate=False)
    QApplication.processEvents()
    assert menu.isVisible()
    # Still selected while the menu is open.
    assert field.selectedText() == "abc"
    menu.choose(FIELD_TEXTS.index(f"field.{name}"))
    assert found == ["abc"]
