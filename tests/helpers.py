from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

# Must run in another process. In a thread, waiting for the answer would block
# the event loop that has to answer.
REOPEN = """
import sys
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from godraw.reopen import reopen

app = QCoreApplication([])
print("answered", reopen(Path(sys.argv[1])))
"""


def luminance(color):
    def linear(value):
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue, _ = (linear(value) for value in color.getRgbF())
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def send_mouse(widget, event_type, position, button=Qt.MouseButton.LeftButton):
    moving = event_type == QEvent.Type.MouseMove
    released = event_type == QEvent.Type.MouseButtonRelease
    event = QMouseEvent(
        event_type,
        QPointF(widget.mapFromGlobal(position)),
        QPointF(position),
        Qt.MouseButton.NoButton if moving else button,
        Qt.MouseButton.NoButton if released else button,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def click_at(window, position, send=QTest.mouseClick):
    # Let Qt find the button. Update the layout, like between real clicks.
    send(
        window.windowHandle(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        position,
    )
    QApplication.processEvents()


def wait_for_new_click():
    QTest.qWait(QApplication.doubleClickInterval() + 50)
