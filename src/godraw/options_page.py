"""The page of the main window for the categories and steps (F7)."""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QAbstractAnimation, QObject, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QKeyEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from godraw.buttons import Button
from godraw.clicks import ClickFilter
from godraw.controls import BlockCard, ScrollPage, Switch
from godraw.fields import TextField
from godraw.icons import LookIcon
from godraw.labels import BodyLabel, CaptionLabel, StrongBodyLabel
from godraw.menus import FieldMenu
from godraw.options import change_name, change_step, clean_name, name_error
from godraw.question import ask
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.theme import (
    CARD_BORDER,
    ERROR_TEXT,
    HINT_TEXT,
    accent,
    ink,
    is_dark,
    own,
    set_font,
)
from godraw.views import ElidedLabel, remove_widgets


class NameField(TextField):
    """A field for a name, with its menu for a click with the right button."""

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        FieldMenu(self).exec(event.globalPos())


class NameEditor(QWidget):
    """A field for a name. The text stays until it is saved or cancelled."""

    saved = Signal(str)
    cancelled = Signal()
    # The error appeared or disappeared.
    resized = Signal()

    def __init__(self, name: str):
        super().__init__()
        self.edit = NameField()
        self.edit.setText(name)
        self.edit.selectAll()
        self.save_button = Button(STRINGS["options.save"])
        self.cancel_button = Button(STRINGS["options.cancel"])
        self.error = CaptionLabel()
        self.error.setTextColor(*ERROR_TEXT)
        self.error.hide()

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.edit, 1)
        row.addWidget(self.save_button)
        row.addWidget(self.cancel_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(row)
        layout.addWidget(self.error)

        self.edit.returnPressed.connect(self._save)
        self.save_button.clicked.connect(self._save)
        self.cancel_button.clicked.connect(self.cancelled)
        self.edit.textChanged.connect(lambda: self.show_error(""))

    def show_error(self, error: str) -> None:
        """Show why the name cannot be used, or hide that if it is empty."""
        if error != self.error.text():
            self.error.setText(error)
            self.error.setVisible(bool(error))
            self.edit.setError(bool(error))
            self.resized.emit()
        if error:
            self.edit.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)

    def _save(self) -> None:
        self.saved.emit(self.edit.text())


class ExpandButton(Button):
    """Is checked while something is expanded, with an arrow like in Windows."""

    # Room for the arrow, which is 12 wide, 6 from the end of the room
    # around the text.
    ARROW_ROOM = 19

    def __init__(self, text: str):
        super().__init__(text)
        self.setCheckable(True)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() - 18, self.height() / 2)
        if self.isChecked():
            painter.rotate(180)
        LookIcon("ARROW_DOWN").render(painter, QRectF(-6, -6, 12, 12))


class Card(BlockCard):
    """Looks like a SettingsCard of the Windows Community Toolkit.

    Inside of another card, it looks like an item of a SettingsExpander.
    """

    def __init__(self, label: BodyLabel, inner: bool = False):
        super().__init__()
        self.label = label
        self._inner = inner
        set_font(label, 14)
        # ControlCornerRadius of WinUI.
        self.setBorderRadius(4)
        # More can be added below this line.
        self.line = QHBoxLayout()
        # On the right, items end like the line above them.
        self.line.setContentsMargins(*((58, 8, 16, 8) if inner else [16] * 4))
        self.line.setSpacing(8)
        # With the margins, the height is at least 52 or 68.
        self.line.addStrut(36)
        self.line.addWidget(label, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self.line)

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._inner:
            dark = is_dark()
            line = ink(dark, 12) if own() else CARD_BORDER[dark]
            QPainter(self).fillRect(0, 0, self.width(), 1, line)
        else:
            super().paintEvent(event)


class Row(Card):
    """A name with buttons, or with a field to change it.

    It always stays the same widget, so unsaved text and the focus are kept
    when other names change.
    """

    def __init__(self, name: str, inner: bool = False):
        super().__init__(ElidedLabel(name), inner)
        self.name = name
        self.editor: NameEditor | None = None
        self.rename_button = Button(STRINGS["options.rename"])
        self.delete_button = Button(STRINGS["options.delete"])
        self.buttons = [self.rename_button, self.delete_button]
        for button in self.buttons:
            self.line.addWidget(button)

    def set_name(self, name: str) -> None:
        self.name = name
        self.label.set_full_text(name)

    def open_editor(self) -> NameEditor:
        self.editor = NameEditor(self.name)
        self.line.addWidget(self.editor)
        self._set_editing(True)
        return self.editor

    def close_editor(self) -> None:
        self._set_editing(False)
        remove_widgets(self.line, [self.editor])
        self.editor = None

    def focus_widgets(self) -> list[QWidget]:
        """Return what can have the focus, in the order for the Tab key."""
        if self.editor:
            editor = self.editor
            return [editor.edit, editor.save_button, editor.cancel_button]
        return [*self.buttons]

    def _set_editing(self, editing: bool) -> None:
        new = [self.editor] if editing else [self.label, *self.buttons]
        old = [self.label, *self.buttons] if editing else [self.editor]
        for widget in new:
            widget.show()
        # Otherwise, Qt would move the focus from a hidden widget to another
        # one, and could scroll there.
        (self.editor.edit if editing else self.rename_button).setFocus()
        for widget in old:
            widget.hide()


class OptionList(QWidget):
    """A card for each name. Names can be changed.

    With a title, it is above them. Without one, they are inside of a card.
    """

    # The layout changed, and this widget, if any, should be visible now.
    arranged = Signal(object)

    def __init__(
        self,
        title: str,
        change: Callable[[str, str], None],
        clicks: QObject,
        make_row: Callable[[str], Row] = Row,
        add: Callable[[], object] | None = None,
        check: Callable[[str, list[str]], str] = name_error,
        clean: Callable[[str], str] = clean_name,
    ):
        """change() gets the old and the new name.

        The old one is empty to add a name, and the new one to delete it.
        Unless add() is given, a name is added by typing it. check() says why
        a name cannot be used with the others, and clean() returns it as it
        is saved.
        """
        super().__init__()
        self._change = change
        self._check = check
        self._clean = clean
        self._clicks = clicks
        self._make_row = make_row
        self._inner = not title
        self.rows: list[Row] = []
        # The field for a name to add. It is the last one.
        self.new_row: Row | None = None
        empty = BodyLabel(STRINGS["options.empty"])
        empty.setTextColor(*HINT_TEXT)
        self.empty = Card(empty, self._inner)
        self.add_button = Button(STRINGS["options.add"])
        self._connect(self.add_button, add or self._add)
        # Gets the focus when the last row is deleted.
        self.focus_if_empty: QWidget = self.add_button
        self._layout = QVBoxLayout()
        self._layout.addWidget(self.empty)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._layout)
        if self._inner:
            footer = Card(BodyLabel(), True)
            footer.line.addWidget(self.add_button)
            layout.addWidget(footer)
        else:
            header = QHBoxLayout()
            header.setContentsMargins(0, 0, 0, 6)
            header.addWidget(StrongBodyLabel(title), 1)
            header.addWidget(self.add_button)
            layout.insertLayout(0, header)
        # Between cards, it is from the example for SettingsExpander.
        for part in (layout, self._layout):
            part.setSpacing(0 if self._inner else 4)

    def set_names(self, names: list[str]) -> None:
        old_rows = self.rows
        if names == [row.name for row in old_rows]:
            return
        removed = {row.name: row for row in old_rows}
        self.rows = [
            removed.pop(name, None) or self._create_row(name) for name in names
        ]
        self._arrange()
        focused = self.window().focusWidget()
        for index, row in enumerate(old_rows):
            if row.name in removed and row.isAncestorOf(focused):
                following = self.rows[index : index + 1] or self.rows[-1:]
                # Not on a button to delete it, in case the key is pressed again.
                target = following[0].focus_widgets()[0] if following else None
                (target or self.focus_if_empty).setFocus()
        remove_widgets(self._layout, removed.values())
        self.arranged.emit(None)

    def focus_widgets(self) -> list[QWidget]:
        """Return what can have the focus, in the order for the Tab key."""
        widgets = [w for row in self.all_rows() for w in row.focus_widgets()]
        widgets.insert(len(widgets) if self._inner else 0, self.add_button)
        return widgets

    def all_rows(self) -> list[Row]:
        """Return all rows from top to bottom."""
        return [*self.rows, self.new_row] if self.new_row else self.rows

    def _arrange(self) -> None:
        # Everything must be visible or hidden in this order before the next
        # paint. Otherwise, cards could be painted over each other.
        self.empty.setVisible(not self.all_rows())
        for row in self.all_rows():
            # This also moves it there if it was somewhere else.
            self._layout.addWidget(row)
            row.show()

    def _create_row(self, name: str) -> Row:
        row = self._make_row(name)
        self._connect(row.rename_button, partial(self._edit, row))
        self._connect(row.delete_button, lambda: self._change(row.name, ""))
        return row

    def _connect(self, button: Button, action: Callable[[], object]) -> None:
        button.clicked.connect(lambda: action())
        button.installEventFilter(self._clicks)

    def _add(self) -> None:
        if self.new_row:
            self.new_row.editor.edit.setFocus()
            self.arranged.emit(self.new_row)
        else:
            self.new_row = self._create_row("")
            self._arrange()
            self._edit(self.new_row)

    def _edit(self, row: Row) -> None:
        editor = row.open_editor()
        editor.saved.connect(partial(self._save, row))
        editor.cancelled.connect(partial(self._close, row))
        editor.resized.connect(lambda: self.arranged.emit(row))
        for button in (editor.save_button, editor.cancel_button):
            button.installEventFilter(self._clicks)
        self.arranged.emit(row)

    def _save(self, row: Row, text: str) -> None:
        others = [other.name for other in self.rows if other is not row]
        error = self._check(text, others)
        if error:
            row.editor.show_error(error)
            return
        old, new = row.name, self._clean(text)
        row.set_name(new)
        self._close(row)
        if new != old:
            self._change(old, new)

    def _close(self, row: Row) -> None:
        if row is self.new_row:
            self.new_row = None
            self.add_button.setFocus()
            self.empty.setVisible(not self.rows)
            remove_widgets(self._layout, [row])
        else:
            row.close_editor()
        self.arranged.emit(None)


class StepsSection(QWidget):
    """Where a category can use the common steps, or steps of its own."""

    arranged = Signal(object)

    def __init__(
        self,
        choose: Callable[[bool], None],
        change: Callable[[str, str], None],
        clicks: QObject,
    ):
        """choose() gets whether it should have its own steps, after a click.

        change() is for these steps, like in OptionList.
        """
        super().__init__()
        self._change = change
        self._clicks = clicks
        self.own: OptionList | None = None
        self.own_switch = Switch(STRINGS["options.own_steps"])
        choice = Card(BodyLabel(STRINGS["options.own_steps"]), True)
        choice.line.addWidget(self.own_switch)
        # Unlike other switches, a quick second click does nothing. Otherwise,
        # a double click would ask whether to use the common steps again.
        for part in (self.own_switch, self.own_switch.indicator):
            part.installEventFilter(clicks)
        self.own_switch.checkedChanged.connect(choose)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(choice)

    def set_steps(self, steps: list[str] | None) -> None:
        """Show its own steps, or that it uses the common ones if it is None."""
        self.own_switch.setChecked(steps is not None)
        slide = self.own_switch.indicator.slideAni
        if not self.isVisible() and slide.state() == QAbstractAnimation.State.Running:
            # Otherwise, it would still move when the steps are shown.
            slide.setCurrentTime(slide.duration())
        changed = (steps is None) != (self.own is None)
        if changed and self.own:
            # Including what was not saved.
            remove_widgets(self.layout(), [self.own])
            self.own = None
        elif changed:
            self.own = OptionList(
                "", self._change, self._clicks, partial(Row, inner=True)
            )
            self.own.arranged.connect(self.arranged)
            self.layout().addWidget(self.own)
            self.own.show()
        if self.own:
            self.own.set_names(steps)
        if changed:
            self.arranged.emit(None)

    def set_accent(self, accent: QColor) -> None:
        self.own_switch.setCheckedIndicatorColor(accent, accent)

    def focus_widgets(self) -> list[QWidget]:
        """Return what can have the focus, in the order for the Tab key."""
        own = self.own.focus_widgets() if self.own else []
        return [self.own_switch.indicator, *own]


class CategoryRow(Row):
    """Can be expanded to show and change the steps of the category."""

    def __init__(self, name: str):
        super().__init__(name)
        self.steps_button = ExpandButton(STRINGS["options.category_steps"])
        self.buttons.insert(0, self.steps_button)
        self.line.insertWidget(
            self.line.indexOf(self.rename_button), self.steps_button
        )
        # Created when it is first expanded, because most of them never are.
        self.section: StepsSection | None = None

    def focus_widgets(self) -> list[QWidget]:
        section = self.section.focus_widgets() if self.section else []
        return super().focus_widgets() + section


class OptionsPage(ScrollPage):
    """Lists the categories and the common steps, which can be changed."""

    def __init__(self, settings: Settings):
        super().__init__()
        self._settings = settings
        # Deleting a name moves the next one to the same place, and closing
        # a question uncovers what is below it.
        self._clicks = clicks = ClickFilter(self)
        self._accent = accent()
        self.categories = OptionList(
            STRINGS["options.categories"],
            self._change_category,
            clicks,
            self._create_category,
        )
        self.steps = OptionList(STRINGS["options.steps"], self._change_step, clicks)

        self.column.setSpacing(34)
        self.column.addWidget(self.categories)
        self.column.addWidget(self.steps)
        self.column.addStretch()

        self.categories.arranged.connect(self._settle)
        self.steps.arranged.connect(self._settle)
        settings.changed.connect(self._update)
        self._update()

    def _update(self) -> None:
        options = self._settings.options
        self.categories.set_names(list(options.categories))
        self.steps.set_names(options.steps)
        for row in self.categories.rows:
            if row.section:
                row.section.set_steps(options.categories[row.name])

    def set_accent(self, accent: QColor) -> None:
        self._accent = accent
        for row in self.categories.rows:
            if row.section:
                row.section.set_accent(accent)

    def _create_category(self, name: str) -> CategoryRow:
        row = CategoryRow(name)
        row.steps_button.toggled.connect(partial(self._expand, row))
        row.steps_button.installEventFilter(self._clicks)
        return row

    def _expand(self, row: CategoryRow, expanded: bool) -> None:
        if not row.section:
            # Its name can change later.
            row.section = StepsSection(
                lambda own: self._choose_steps(row.name, own),
                lambda old, new: self._change_own_step(row.name, old, new),
                self._clicks,
            )
            row.section.set_steps(self._settings.options.categories[row.name])
            row.section.set_accent(self._accent)
            row.section.arranged.connect(self._settle)
            row.layout().addWidget(row.section)
        row.section.setVisible(expanded)
        self._settle(None)

    def _choose_steps(self, category: str, own: bool) -> None:
        options = self._settings.options
        if own == (options.categories[category] is not None):
            return
        if own:
            self._set_own_steps(category, options.steps)
        else:
            # Until it is confirmed, the switch is still on.
            self._update()
            self._ask("common", category, partial(self._set_own_steps, category, None))

    def _set_own_steps(self, category: str, steps: list[str] | None) -> None:
        options = self._settings.options
        categories = {**options.categories, category: steps}
        self._settings.options = options._replace(categories=categories)

    def _change_own_step(self, category: str, old: str, new: str) -> None:
        steps = self._settings.options.categories[category]
        self._set_own_steps(category, change_step(steps, old, new))

    def _change_category(self, old: str, new: str) -> None:
        if not new and self._settings.options.categories[old] is not None:
            self._ask("delete", old, partial(self._set_category, old, ""))
        else:
            self._set_category(old, new)

    def _set_category(self, old: str, new: str) -> None:
        options = self._settings.options
        categories = change_name(options.categories, old, new)
        self._settings.options = options._replace(categories=categories)

    def _change_step(self, old: str, new: str) -> None:
        options = self._settings.options
        steps = change_step(options.steps, old, new)
        self._settings.options = options._replace(steps=steps)

    def _ask(
        self, question: str, category: str, confirmed: Callable[[], None]
    ) -> None:
        """Ask before the own steps of a category are deleted."""
        ask(
            self.window(),
            self._clicks,
            STRINGS[f"options.{question}_title"].format(name=category),
            STRINGS["options.question_text"],
            STRINGS[f"options.{question}"],
            confirmed,
        )

    def _settle(self, shown: QWidget | None) -> None:
        widgets = self.categories.focus_widgets() + self.steps.focus_widgets()
        self.settle(shown, widgets)
