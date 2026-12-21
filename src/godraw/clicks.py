from PySide6.QtCore import (
    QElapsedTimer,
    QEvent,
    QObject,
    QPoint,
    QRect,
    Qt,
)
from PySide6.QtWidgets import QApplication

# How far repeated clicks can be beyond the edge of the button. This is the
# distance of double clicks in Qt. With more, quick clicks on buttons next to
# each other could get lost.
CLICK_MARGIN = 5


class ClickFilter(QObject):
    """Counts quick clicks on the same button, or where it was, as one.

    Also, hidden buttons do not react to keys. They can keep the focus, for
    example if the floating window is collapsed first.

    The first click can change what a button does, or move another button
    there. For example, finish takes the place of undo, and the panel can
    scroll because another category has fewer steps. Not all of them are
    double clicks for Qt, like the third click, or clicks with a pen that
    moved a little.

    Install it on all buttons that could be in the same place, or be hidden.
    Quick clicks on a switch all count, but not where a button was.
    """

    def __init__(self, parent: QObject):
        super().__init__(parent)
        # The parts of the switches that it is installed on.
        self.switches: set[QObject] = set()
        self._press_age = QElapsedTimer()
        self._pressed: QObject | None = None
        # The mouse buttons whose last press was ignored.
        self._ignored: set[Qt.MouseButton] = set()
        # Where it was on the screen at that time, with a margin.
        self._pressed_area = QRect()
        self._blocked = False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress and not watched.isVisible():
            # Other widgets can still use the key, for example to move the focus.
            event.ignore()
            return True
        if event.type() == QEvent.Type.MouseButtonRelease:
            # Switches would change even without a press.
            return event.button() in self._ignored
        if event.type() not in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonDblClick,
        ):
            return False
        interval = QApplication.doubleClickInterval()
        repeated = not self._press_age.hasExpired(interval) and (
            self._blocked
            or not {watched, self._pressed} <= self.switches
            and (
                watched is self._pressed
                or self._pressed_area.contains(event.globalPosition().toPoint())
            )
        )
        if repeated:
            self._ignored.add(event.button())
        else:
            self._ignored.discard(event.button())
        self._press_age.start()
        # Further clicks must still be compared with the first one.
        if not repeated:
            self._blocked = False
            self._pressed = watched
            area = QRect(watched.mapToGlobal(QPoint()), watched.size())
            self._pressed_area = area.adjusted(
                -CLICK_MARGIN, -CLICK_MARGIN, CLICK_MARGIN, CLICK_MARGIN
            )
        return repeated

    def block(self) -> None:
        """Count the next quick click anywhere as a repeated one.

        For example, the first click closed a window of Windows, which Qt
        does not see, and the second would reach what was below it.
        """
        self._blocked = True
        self._press_age.start()
