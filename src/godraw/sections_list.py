"""Where the user puts the sections of the panel in an order, and hides some
of them (F14). It is on the page of the floating window."""

from itertools import pairwise

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QFont, QHideEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from godraw.buttons import IconButton
from godraw.controls import ROW_RADIUS, BlockCard, Switch
from godraw.labels import BodyLabel
from godraw.section_grips import (
    DRAGGED_OPACITY,
    MARK_MARGIN,
    MARK_WIDTH,
    DropMark,
    ReleaseWatch,
)
from godraw.sections import HIDEABLE, SECTIONS, TITLES, Sections
from godraw.strings import STRINGS
from godraw.theme import own

# "GripperBarHorizontal" in the Windows icon fonts (Windows 11, then 10).
GRIP_GLYPH = "\ue76f"
ICON_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]
# Lower than the other cards of the page, because there are five.
ROW_HEIGHT, SPACING = 28, 4
# Like for the tiles of the Start menu of Windows, with Alt and Shift.
MOVES = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}
ALT_SHIFT = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier


class Grip(IconButton):
    """Shows that its row can be dragged, and moves it for the keyboard."""

    moved = Signal(int)
    # Of the corners that the library gives such a button, also in the
    # own look.
    own_radius = 5

    def __init__(self, name: str):
        super().__init__()
        self.setText(GRIP_GLYPH)
        font = QFont(ICON_FONTS)
        font.setPixelSize(14)
        self.setFont(font)
        self.setFixedSize(ROW_HEIGHT, ROW_HEIGHT - 4)
        self.setAccessibleName(STRINGS["sections.move"].format(name=name))
        self.setToolTip(STRINGS["sections.move_hint"])
        # The row is dragged, wherever it is pressed.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in MOVES and event.modifiers() == ALT_SHIFT:
            self.moved.emit(MOVES[event.key()])
        else:
            super().keyPressEvent(event)


class SectionRow(BlockCard):
    """The name of a section, with a switch if the section can be hidden."""

    own_radius = ROW_RADIUS

    # Where the mouse is, from the top of the screen.
    pressed = Signal(int)
    dragged = Signal(int)
    released = Signal()

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        title = STRINGS[TITLES[name]]
        self.grip = Grip(title)
        self.title = BodyLabel(title)
        self.switch = Switch(title) if name in HIDEABLE else None
        self.setFixedHeight(ROW_HEIGHT)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 0, 10, 0)
        layout.setSpacing(4)
        layout.addWidget(self.grip)
        layout.addWidget(self.title, 1)
        if self.switch:
            self.switch.setCursor(Qt.CursorShape.ArrowCursor)
            # Only the part that is switched, because the row has the name.
            self.switch.setOnText("")
            self.switch.setOffText("")
            # It does not take a press on the room before that part, or the
            # mouse moving away from it. The row would be dragged, and the
            # switch could still change when the mouse is released.
            self.switch.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
            layout.addWidget(self.switch)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # The keys then move the row that the mouse used last.
        self.grip.setFocus(Qt.FocusReason.MouseFocusReason)
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit(event.globalPosition().toPoint().y())
        # Otherwise, the press would move or collapse the floating window.
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.dragged.emit(event.globalPosition().toPoint().y())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.released.emit()
        event.accept()


class SectionsList(QWidget):
    """All sections from the top. A row is dragged to another place, or
    moved with the keyboard.

    Like a section in the floating window, a row that is dragged stays
    where it is and fades. The row that will be below it is marked, and
    it moves when it is dropped.
    """

    # With the sections as they are now.
    changed = Signal(Sections)

    def __init__(self):
        super().__init__()
        self._column = QVBoxLayout(self)
        # With room for the line that marks the end.
        self._column.setContentsMargins(0, 0, 0, MARK_MARGIN + MARK_WIDTH)
        self._column.setSpacing(SPACING)
        self.rows = {name: SectionRow(name) for name in SECTIONS}
        for row in self.rows.values():
            self._column.addWidget(row)
            row.pressed.connect(lambda y, row=row: self._start_drag(row, y))
            row.dragged.connect(self._drag)
            row.released.connect(self._drop)
            row.grip.moved.connect(lambda by, row=row: self._move(row, by))
            if row.switch:
                row.switch.checkedChanged.connect(self._report)
        self._column.addStretch()
        self._order = SECTIONS
        # On the edge of the row, because the list has no room around it.
        self.drop_mark = DropMark(self, margin=0)
        if own():
            self.drop_mark.radius = ROW_RADIUS
        # The row that is dragged, the one that will be below it, and where
        # the mouse was pressed.
        self._dragged: SectionRow | None = None
        self._below: SectionRow | None = None
        self._pressed_y = 0
        self._watch = ReleaseWatch(self)
        self._watch.lost.connect(self._end_drag)
        self.set_sections(Sections())

    def sections(self) -> Sections:
        hidden = {
            name
            for name, row in self.rows.items()
            if row.switch and not row.switch.isChecked()
        }
        return Sections(self._order, frozenset(hidden))

    def set_accent(self, accent: QColor) -> None:
        self.drop_mark.color = accent
        for row in self.rows.values():
            if row.switch:
                row.switch.setCheckedIndicatorColor(accent, accent)

    def set_sections(self, sections: Sections) -> None:
        """Show these, without reporting a change."""
        self._end_drag()
        self._order = sections.order
        for index, name in enumerate(sections.order):
            row = self.rows[name]
            self._column.insertWidget(index, row)
            if row.switch:
                with QSignalBlocker(row.switch):
                    row.switch.setChecked(name not in sections.hidden)
        # The Tab key goes through the rows from the top. The part of a
        # switch that it reaches is its indicator.
        stops = []
        for name in sections.order:
            row = self.rows[name]
            stops += [row.grip, row.switch.indicator] if row.switch else [row.grip]
        for first, second in pairwise(stops):
            QWidget.setTabOrder(first, second)
        # The next drag uses the places that the rows have now.
        self._column.activate()

    def hideEvent(self, event: QHideEvent) -> None:
        self._end_drag()
        super().hideEvent(event)

    def _report(self) -> None:
        self.changed.emit(self.sections())

    def _start_drag(self, row: SectionRow, y: int) -> None:
        self._end_drag()
        self._dragged, self._pressed_y = row, y
        self._watch.start()
        effect = QGraphicsOpacityEffect(row)
        effect.setOpacity(DRAGGED_OPACITY)
        row.setGraphicsEffect(effect)

    def _drag(self, y: int) -> None:
        """Mark where the row would go: after the rows whose middle is
        above the mouse."""
        if self._dragged is None:
            return
        # Like in Windows, a hand that trembles does not drag.
        far = abs(y - self._pressed_y) >= QApplication.startDragDistance()
        if not (far or self.drop_mark.isVisible()):
            return
        others = [
            self.rows[name] for name in self._order if name != self._dragged.name
        ]
        above = sum(
            other.mapToGlobal(other.rect().center()).y() < y for other in others
        )
        self._below = others[above] if above < len(others) else None
        if self._below:
            self.drop_mark.show_around(self._below.geometry())
        else:
            self.drop_mark.show_below(self.rows[self._order[-1]].geometry())

    def _drop(self) -> None:
        row, below, marked = self._dragged, self._below, self.drop_mark.isVisible()
        self._end_drag()
        if row is None or not marked:
            return
        order = [name for name in self._order if name != row.name]
        self._put(row, order.index(below.name) if below else len(order))

    def _end_drag(self) -> None:
        if self._dragged is not None:
            self._dragged.setGraphicsEffect(None)
        self._dragged = self._below = None
        self.drop_mark.hide()
        self._watch.stop()

    def _move(self, row: SectionRow, by: int) -> None:
        index = self._order.index(row.name) + by
        if 0 <= index < len(self._order):
            self._put(row, index)

    def _put(self, row: SectionRow, index: int) -> None:
        order = [name for name in self._order if name != row.name]
        order.insert(index, row.name)
        if tuple(order) != self._order:
            self.set_sections(Sections(tuple(order), self.sections().hidden))
            self._report()
