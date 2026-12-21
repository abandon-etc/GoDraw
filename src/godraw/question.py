"""Questions before something is deleted or done, and messages that are only
closed."""

from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from godraw.buttons import AccentButton, Button
from godraw.controls import CHECK_SIZE, LookCheckBox
from godraw.focus import KeyboardFocus
from godraw.labels import BodyLabel
from godraw.reminder_window import breakable
from godraw.strings import STRINGS
from godraw.theme import (
    OWN_ERROR,
    OWN_POPUP_RADIUS,
    block,
    ink,
    is_dark,
    look_events,
    on_accent,
    own,
    secondary_colors,
    set_font,
    text_colors,
)

# In the own look: how wide it is, the room around what it says, and the room
# between its texts and between its buttons.
WIDTH = 360
PADDING = 24
SPACING = 8


def delete_style(dark: bool) -> str:
    """Return the rules for the button that deletes something, in the own
    look: in the color for errors instead of the accent."""
    r, g, b, _ = OWN_ERROR[dark].getRgb()
    text = on_accent(dark).name()
    return "".join(
        f"QPushButton{state}{{color:{text};background:rgba({r},{g},{b},{part})}}"
        for state, part in (("", 1), (":hover", 0.9), (":pressed", 0.8))
    )


class _Choice(QWidget):
    """A check box of the own look with its text beside it, which is part
    of it: a click there is one on the box."""

    def __init__(self, check: LookCheckBox, label: BodyLabel):
        super().__init__()
        self._check = check
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING)
        row.addWidget(check, alignment=Qt.AlignmentFlag.AlignTop)
        row.addWidget(label)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # Those on the box itself do not come here.
        left = event.button() == Qt.MouseButton.LeftButton
        if left and self.rect().contains(event.position().toPoint()):
            self._check.click()


class Question(QDialog):
    """A question or a message in the own look: a block with a faint line
    around it, like what opens over a window there.

    It behaves like a box of Qt: it is in the middle of its parent, which
    cannot be used until it closes, and is deleted then. The Escape key only
    closes it, and the Enter key clicks the button that has the keyboard.
    """

    def __init__(self, parent: QWidget, title: str, text: str):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        # Lets paintEvent draw rounded corners.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(STRINGS["app.name"])
        # What is read out when it opens.
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.title = self._label(title, 16, text_colors())
        self.text = self._label(text, 13, secondary_colors())
        # Some titles say it all.
        self.text.setVisible(bool(text))
        self.line = QHBoxLayout()
        self.line.setSpacing(SPACING)
        self.line.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        layout.setSpacing(SPACING)
        # As high as its texts need.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(self.title)
        layout.addWidget(self.text)
        # Where a choice goes.
        self._texts = layout
        # Together with the spacing.
        layout.addSpacing(PADDING - SPACING)
        layout.addLayout(self.line)
        # Like in the main window, also for the Enter key.
        self.keyboard = KeyboardFocus(self)
        look_events.dark_changed.connect(self.update)

    def _label(
        self, text: str, size: int, colors: tuple[QColor, QColor], indent: int = 0
    ) -> BodyLabel:
        label = BodyLabel(self)
        # It can have names that the user chose.
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextColor(*colors)
        set_font(label, size)
        label.setWordWrap(True)
        label.setFixedWidth(WIDTH - 2 * PADDING - indent)
        label.setText(breakable(text, label))
        return label

    def add_choice(self, text: str) -> LookCheckBox:
        """Add a box to check below the texts, which is not checked yet."""
        check = LookCheckBox()
        check.setAccessibleName(text)
        label = self._label(text, 13, text_colors(), CHECK_SIZE + SPACING)
        self._texts.insertSpacing(2, SPACING)
        self._texts.insertWidget(3, _Choice(check, label))
        return check

    def add_button(self, text: str, accent: bool = False) -> Button:
        """Add a button that closes it, after the others. In an accent, it
        is the most important one."""
        button = (AccentButton if accent else Button)(text, self)
        button.clicked.connect(self.close)
        self.line.addWidget(button)
        return button

    def _place(self) -> None:
        """Go to the middle of the window of the parent, but stay on its
        screen. Qt would leave room for a title bar."""
        # The frame of something in a window is not where it is on the screen.
        parent = self.parentWidget().window()
        area = parent.screen().availableGeometry()
        corner = parent.frameGeometry().center() - self.rect().center()
        last = area.bottomRight() - self.rect().bottomRight()
        self.move(
            max(area.left(), min(corner.x(), last.x())),
            max(area.top(), min(corner.y(), last.y())),
        )

    def showEvent(self, event: QShowEvent) -> None:
        self._place()
        super().showEvent(event)
        self.keyboard.watch()

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(block(dark, 0))
        painter.setPen(ink(dark, 12))
        # In the middle of the pixels at the edge, so that the line is sharp.
        edge = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(edge, OWN_POPUP_RADIUS, OWN_POPUP_RADIUS)


def _box(
    icon: QMessageBox.Icon, parent: QWidget, title: str, text: str
) -> QMessageBox:
    # The dialog of the library would refuse to close at first, even when
    # the app exits.
    box = QMessageBox(icon, STRINGS["app.name"], title, parent=parent)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setInformativeText(text)
    return box


def _open(box: QDialog, parent: QWidget) -> None:
    """Open the box over its parent, which cannot be used until it closes."""
    window = parent.window()
    # Above all others if its window is, like the one for a record, which
    # would cover it otherwise.
    if window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint:
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    # Qt does not do this for a tool window, like the one for a record, and
    # would let clicks on it through. Unlike winId(), this does not make
    # what is in the parent native windows of their own.
    box.create()
    box.windowHandle().setTransientParent(window.windowHandle())
    # Unlike exec(), this does not run an event loop. Unlike with show(),
    # the floating window can still be used.
    box.open()


def ask(
    parent: QWidget,
    clicks: QObject,
    title: str,
    text: str,
    action: str,
    confirmed: Callable[..., object],
    choice: str = "",
    deletes: bool = True,
) -> None:
    """Ask before something is deleted, or before something else that the
    user asked for if not deletes. Quick clicks do not answer it.

    The keyboard begins at the button that is safe: the one that cancels
    before something is deleted, and else the one that does it. With a text
    for a choice, the box has one that is not checked at first, and
    confirmed is told whether it was."""
    check: QCheckBox | None = None
    if own():
        box = Question(parent, title, text)
        if choice:
            check = box.add_choice(choice)
        confirm = box.add_button(action, accent=not deletes)
        if deletes:
            confirm.set_rules(delete_style(False), delete_style(True))
        cancel = box.add_button(STRINGS["options.cancel"])
        first = cancel if deletes else confirm
        first.setDefault(True)
        # Qt would begin at the choice.
        first.setFocus()
    else:
        icon = QMessageBox.Icon.Warning if deletes else QMessageBox.Icon.Question
        box = _box(icon, parent, title, text)
        if choice:
            check = QCheckBox(choice)
            box.setCheckBox(check)
        confirm = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(
            STRINGS["options.cancel"], QMessageBox.ButtonRole.RejectRole
        )
        box.setDefaultButton(cancel if deletes else confirm)
        box.setEscapeButton(cancel)
    for button in (confirm, cancel):
        button.installEventFilter(clicks)
    # After what closes the box, so that it is closed already.
    if check:
        confirm.clicked.connect(lambda: confirmed(check.isChecked()))
    else:
        confirm.clicked.connect(lambda: confirmed())
    _open(box, parent)


def tell(parent: QWidget, clicks: QObject, title: str, text: str) -> None:
    """Show a message that can only be closed. Quick clicks do not close it."""
    if own():
        box = Question(parent, title, text)
        button = box.add_button(STRINGS["options.ok"])
    else:
        box = _box(QMessageBox.Icon.Information, parent, title, text)
        button = box.addButton(
            STRINGS["options.ok"], QMessageBox.ButtonRole.AcceptRole
        )
    button.installEventFilter(clicks)
    _open(box, parent)
