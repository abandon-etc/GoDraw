"""The editor of a recent record, beside the floating window (F18)."""

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QCursor,
    QGuiApplication,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QApplication, QLayout, QVBoxLayout, QWidget

from godraw.clicks import ClickFilter
from godraw.focus import KeyboardFocus
from godraw.options import Options
from godraw.record_editor import RecordEditor
from godraw.records import Record
from godraw.strings import STRINGS

# Between the floating window and the popup.
GAP = 8


def place_beside(window: QRect, card: QRect, size: QSize, area: QRect) -> QPoint:
    """Return where a popup of this size goes: beside the window, on the side
    with more room in the area, with its top where the card is, but inside
    of the area. Without enough room on either side, it covers the window."""
    if area.right() - window.right() >= window.left() - area.left():
        x = window.right() + 1 + GAP
    else:
        x = window.left() - GAP - size.width()
    x = max(area.left(), min(x, area.right() + 1 - size.width()))
    y = max(area.top(), min(card.top(), area.bottom() + 1 - size.height()))
    return QPoint(x, y)


class RecordPopup(QWidget):
    """A window with the editor of a record, above all others like the
    floating window, see RecordEditor.

    It closes with the Escape key, with the button for cancelling, and when
    it is no longer the active window: then the user clicked something else,
    like another program, the desktop, the floating window or the main
    window. That click still does what it does there. But a press on the card
    it is for, which also activates the floating window, only closes it once
    it ends, unless it was a click there and show_again() was called. So a
    double click on the card keeps it open, with what was changed. It also
    stays open while its own window is active, like the question before its
    record is deleted, and is activated again once that closes.

    saved and delete_requested have its record before what the editor gives.
    saved is followed by closed, unless show_problem() was called meanwhile:
    then it stays open, so that the user can try again. delete_requested
    leaves it open. closed comes once, however it closes.
    """

    saved = Signal(Record, object, object, object, object)
    delete_requested = Signal(Record)
    closed = Signal()

    def __init__(
        self, record: Record, options: Options, accent: QColor, clicks: ClickFilter
    ):
        super().__init__()
        self.record = record
        self.setWindowTitle(STRINGS["records.edit"])
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        # The editor paints its own rounded corners.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.editor = RecordEditor(
            record, options, accent, clicks, self, deletable=True
        )
        self.editor.saved.connect(self._save)
        self.editor.delete_requested.connect(
            lambda: self.delete_requested.emit(self.record)
        )
        self.editor.closed.connect(self._close_unless_kept)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # As large as the editor, also when it gets higher.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(self.editor)
        # Like in the main window, also for the Enter key.
        self.keyboard = KeyboardFocus(self)
        # The window, the card and the area of the screen it is shown for.
        self._beside: tuple[QRect, QRect, QRect] | None = None
        # A press on the card has not ended yet.
        self._waiting = False
        # Saving failed, so it stays open when the editor closes.
        self._kept = False
        # Its own window closed, and it was not activated again yet.
        self._answered = False
        self._closed = False

    def show_beside(self, window: QRect, card: QRect) -> None:
        """Show it beside the window, next to the card, both on the screen,
        and give it the keyboard."""
        screen = QGuiApplication.screenAt(window.center()) or self.screen()
        area = screen.availableGeometry()
        self._beside = window, card, area
        self.editor.limit_height(area.height())
        self.layout().activate()
        self._place()
        self.show()
        # Windows shows tool windows without activating them.
        self.activateWindow()
        self.editor.focus_start()

    def show_again(self) -> None:
        """Keep it open after a click on its card, and give it the keyboard
        again."""
        self._waiting = False
        self.raise_()
        self.activateWindow()

    def show_problem(self, title: str, hint: str) -> None:
        """Say in the editor why its record was not saved or deleted, until
        the user tries again."""
        self.editor.show_problem(title, hint)

    def cursor_position(self) -> QPoint:
        return QCursor.pos()

    def has_keyboard(self) -> bool:
        """Return whether it is active, or its own window was until that
        closed just now."""
        return self._answered or self.isActiveWindow()

    def _save(self, *values: object) -> None:
        # This is trying again.
        self.editor.show_problem("", "")
        self.saved.emit(self.record, *values)
        # The editor closes next, but not the popup if it says why it failed.
        self._kept = not self.editor.problem.isHidden()

    def _close_unless_kept(self) -> None:
        if self._kept:
            self._kept = False
        else:
            self.close()

    def _place(self) -> None:
        window, card, area = self._beside
        self.move(place_beside(window, card, self.size(), area))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.keyboard.watch()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # The editor got higher or lower, and must stay on the screen.
        if self._beside:
            self._place()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        activation = event.type() == QEvent.Type.ActivationChange
        if not activation or self._closed:
            return
        self._answered = False
        self._follow_activation(settled=False)

    def _follow_activation(self, settled: bool = True) -> None:
        if self.isActiveWindow():
            return
        active = QApplication.activeWindow()
        # Just after it was shown, Qt can say for a moment that no window is
        # active, before it activates it. So that waits until Qt is done.
        if active is None and not settled:
            QTimer.singleShot(0, self, self._follow_activation)
            return
        # Its own window, like a question, which is above it. Windows does
        # not activate it again once that closes.
        if active and active.parentWidget() is self:
            active.installEventFilter(self)
            return
        card = self._beside[1] if self._beside else QRect()
        # A press on its card, which activated the floating window. What it
        # becomes is only known once it ends.
        if active and card.contains(self.cursor_position()):
            self._waiting = True
            QApplication.instance().installEventFilter(self)
        else:
            self.close()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        own = isinstance(watched, QWidget) and watched.parentWidget() is self
        if event.type() == QEvent.Type.Hide and own:
            # Its question closed. This comes before what the answer does,
            # which can close it too.
            self._answered = True
            if not self._closed:
                self.activateWindow()
        # Qt sends it to the window of Windows first, and then to the card,
        # which reports its click before this checks.
        if event.type() == QEvent.Type.MouseButtonRelease:
            QApplication.instance().removeEventFilter(self)
            QTimer.singleShot(0, self, self._close_if_waiting)
        return False

    def _close_if_waiting(self) -> None:
        if self._waiting:
            self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        self._waiting = False
        QApplication.instance().removeEventFilter(self)
        if not self._closed:
            self._closed = True
            self.closed.emit()
