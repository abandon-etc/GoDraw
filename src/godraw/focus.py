"""Shows which control the keyboard uses, like the focus visuals of Windows.

Also, the Enter key clicks buttons and opens pages, like in Windows. Its
documents do not say this for switches and choices. The cards of records take
both Enter and Space, like buttons.
"""

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QRegion
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QApplication,
    QFocusFrame,
    QProxyStyle,
    QPushButton,
    QScrollArea,
    QStyle,
    QWidget,
)
from shiboken6 import isValid

from godraw.buttons import IconButton
from godraw.controls import Switch
from godraw.navigation import PageButton
from godraw.theme import accent, is_dark, own
from godraw.views import RecordCard

# FocusStrokeColorOuter and FocusStrokeColorInner of WinUI, by darkness. In
# the own look of GoDraw, the outer line has its accent instead.
OUTER = {False: QColor(0, 0, 0, 0xE4), True: QColor(255, 255, 255)}
INNER = {False: QColor(255, 255, 255, 0xB3), True: QColor(0, 0, 0, 0xB3)}
# FocusVisualMargin of buttons is -3: the outer line is 2 wide, the inner 1.
MARGIN = 3
# ControlCornerRadius, around the control.
RADIUS = 4 + MARGIN
ENTER = Qt.Key.Key_Return, Qt.Key.Key_Enter
# What it clicks: buttons with text, or only with an icon, also one that can be
# on, the names of the pages, and the cards of records. The part of a switch is
# another kind of button.
CLICKED = (
    QPushButton,
    IconButton,
    PageButton,
    RecordCard,
)
# What Space clicks too, at once like Enter: the names of the pages, and the
# cards of records, which do not take the key themselves.
SPACE_CLICKED = PageButton, RecordCard
# What the frame is around.
FRAMED = QAbstractButton, QAbstractSlider, PageButton, RecordCard
# Keys that move the focus.
MOVE = Qt.Key.Key_Tab, Qt.Key.Key_Backtab
# Between the names of the pages.
ARROWS = Qt.Key.Key_Up, Qt.Key.Key_Down
# Input that is not from the keyboard. Qt also sends a mouse press for touches
# and pens, unless a control takes them.
POINTER = QEvent.Type.MouseButtonPress, QEvent.Type.TabletPress


class _Margins(QProxyStyle):
    def pixelMetric(self, metric, option=None, widget=None) -> int:
        if metric in (
            QStyle.PixelMetric.PM_FocusFrameHMargin,
            QStyle.PixelMetric.PM_FocusFrameVMargin,
        ):
            return MARGIN
        return super().pixelMetric(metric, option, widget)

    def styleHint(self, hint, option=None, widget=None, returnData=None) -> int:
        # Then it is not cut off by what the control is in, but by the window
        # or the part of it that scrolls.
        if hint == QStyle.StyleHint.SH_FocusFrame_AboveWidget:
            return 1
        # Qt would let the frame be only the 3 around the control, so that
        # nothing of it is drawn over the control. The round ends of the
        # frame of the own look are over the corners of the control,
        # where they would be left out. The frame leaves the mouse to
        # the control anyway, and draws only its lines.
        if hint == QStyle.StyleHint.SH_FocusFrame_Mask:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def frame_radius(control: QWidget | None, height: float) -> float:
    """Return how round the corners of a frame of this height around a
    control are. In the own look of GoDraw, the frame is as round as the
    control: with ends that are half circles, like its buttons, switches
    and sliders, unless the control says how round it is."""
    if not own():
        return RADIUS
    given = getattr(control, "own_radius", None)
    return height / 2 if given is None else min(given + MARGIN, height / 2)


class FocusFrame(QFocusFrame):
    """Follows the control, and is cut off where it is, for example by scrolling."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        # Kept, because the frame does not own it.
        self._margins = _Margins()
        self.setStyle(self._margins)

    def setVisible(self, visible: bool) -> None:
        # Qt also hides it when the style of the control changes, or when the
        # control is out of view, and does not show it again. Out of view, it
        # is cut off anyway.
        control = self.widget()
        super().setVisible(visible or (control is not None and control.isVisible()))

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if not own():
            # Only around the control, like Qt has it.
            around = QRegion(self.rect())
            around -= QRegion(self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN))
            painter.setClipRegion(around)
        rect = QRectF(self.rect())
        radius = frame_radius(self.widget(), rect.height())
        painter.setPen(QPen(accent() if own() else OUTER[dark], 2))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius - 1, radius - 1)
        painter.setPen(QPen(INNER[dark], 1))
        inner = radius - 2.5
        painter.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), inner, inner)


def framed(widget: QWidget | None) -> QWidget | None:
    """Return what the frame is around if this has the focus, or None."""
    if isinstance(widget, FRAMED):
        parent = widget.parentWidget()
        # The part of a switch with the focus is only the knob and its track.
        return parent if isinstance(parent, Switch) else widget
    # Others, like fields for text, show the focus in their own way.
    return None


def reveal(control: QWidget) -> None:
    """Scroll what the control is in, so that all of its frame can be seen."""
    area = control.parentWidget()
    while area is not None and not isinstance(area, QScrollArea):
        area = area.parentWidget()
    # Its scroll bars are in it too, but they do not scroll.
    if area is None or not area.widget() or not area.widget().isAncestorOf(control):
        return
    # Qt does this when the focus moves within what scrolls, but not when it
    # moves into it, for example backwards from the header of the panel.
    area.ensureWidgetVisible(control)
    # And it stops as soon as the control can be seen, without the frame.
    rect = QRect(control.mapTo(area.widget(), QPoint()), control.size())
    for corner in (rect.bottomRight() + QPoint(1, 1), rect.topLeft()):
        area.ensureVisible(corner.x(), corner.y(), MARGIN, MARGIN)


class KeyboardFocus(QObject):
    """Shows the frame after the keyboard moved the focus, until the mouse is used.

    Like in Windows, it is also shown if the app moves the focus meanwhile,
    and only while the window has the keyboard.

    Installed on the window of Windows, which gets all input for its widgets
    first, but nothing else.
    """

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self._keyboard = False
        # What the Tab key scrolled into view last, which is done once.
        self._revealed: QWidget | None = None
        self._frame: FocusFrame | None = None
        QApplication.instance().focusChanged.connect(self._update)

    @property
    def frame(self) -> FocusFrame:
        # Qt moves it into what scrolls around the control, and leaves it
        # there, so it is deleted with it, for example with an editor.
        if self._frame is None or not isValid(self._frame):
            self._frame = FocusFrame(self._window)
            # Without a control, it would be shown with the window.
            self._frame.hide()
        return self._frame

    def watch(self) -> None:
        """Install it, once there is a window of Windows."""
        handle = self._window.windowHandle()
        # Again, if it is already installed, Qt calls it only once.
        if handle:
            handle.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            focused = self._window.focusWidget()
            if key in MOVE:
                # The focus moves next, and the frame with it. If nothing
                # else can have the focus, the frame is shown where it is.
                self._keyboard = True
                QTimer.singleShot(0, self._show_moved)
            elif key in ARROWS and isinstance(focused, PageButton):
                # Shown at once, because the first and the last name keep the focus.
                self._keyboard = True
                self._update()
            elif (
                key in ENTER
                and isinstance(focused, CLICKED)
                or key == Qt.Key.Key_Space
                and isinstance(focused, SPACE_CLICKED)
            ):
                # Only once, even if it is held down. Disabled buttons do
                # nothing, and neither do hidden ones, which Qt can leave the
                # focus on, for example when the panel collapses.
                if not event.isAutoRepeat() and focused.isVisible():
                    focused.click()
                return True
        elif event.type() in POINTER and self._keyboard:
            self._keyboard = False
            self._revealed = None
            self._update()
        return False

    def _update(self) -> None:
        # The focus also changes while the window is being deleted.
        if not isValid(self._window):
            return
        focused = self._window.focusWidget()
        # The window remembers it while another window is used.
        shown = self._keyboard and focused is not None and focused.hasFocus()
        target = framed(focused) if shown else None
        if self.frame.widget() is not target:
            self.frame.setWidget(target)

    def _show_moved(self) -> None:
        """Show the frame after the Tab key, and scroll it into view.

        Only then, and not when the window is used again or the app moves the
        focus. A click that comes next must find what it is on.
        """
        self._update()
        target = self.frame.widget() if isValid(self._window) else None
        # Not again where the focus stays. The user may have scrolled.
        if target is not None and target is not self._revealed:
            self._revealed = target
            reveal(target)
