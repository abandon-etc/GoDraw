from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QLabel, QLayout, QVBoxLayout, QWidget

from godraw.buttons import Button
from godraw.floating_window import CORNER_RADIUS
from godraw.labels import BodyLabel, SubtitleLabel
from godraw.strings import STRINGS
from godraw.theme import (
    BACKGROUND,
    BORDER,
    OWN_POPUP_RADIUS,
    block,
    ink,
    is_dark,
    look_events,
    own,
)

# Between the window and the edges of the screen.
MARGIN = 16
# Like a dialog of Windows: around the content, below the title, and the least
# width. So that it is noticed.
PADDING = 24
SPACING = 12
MIN_WIDTH = 320


def place(size: QSize, available: QRect, centered: bool = False) -> QPoint:
    """Return where a window of this size belongs: in the lower right corner,
    or in the middle."""
    if centered:
        free = available.size() - size
        return available.topLeft() + QPoint(free.width() // 2, free.height() // 2)
    corner = available.bottomRight() - QPoint(MARGIN, MARGIN)
    return corner - QPoint(size.width() - 1, size.height() - 1)


def breakable(text: str, label: QLabel) -> str:
    """Return the text with places to go on in the next line inside each
    word that is wider than the label is at least. A label only breaks
    a line between words, and such a word would be cut off."""
    metrics, room = label.fontMetrics(), label.minimumWidth()
    words = text.split(" ")
    # A space of no width.
    gap = chr(0x200B)
    return " ".join(
        gap.join(word) if metrics.horizontalAdvance(word) > room else word for word in words
    )


class ReminderWindow(QWidget):
    """Reminds the user to draw again, above all other windows (F2).

    It never takes the keyboard focus, so that it does not interrupt typing.
    """

    # The user has seen it. It is already hidden.
    dismissed = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            # Clicks do not activate it either.
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # Lets paintEvent draw rounded corners.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(STRINGS["app.name"])
        self._centered = False
        # What the user chose to read first, and how long it says.
        self._title, self._minutes = "", None
        self.title = SubtitleLabel(STRINGS["reminder.title"])
        # The user can choose it.
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setMinimumWidth(MIN_WIDTH - 2 * PADDING)
        # A long one goes on in the next line. With a least width, Qt has it
        # ask for no more, so only the other text makes the window wider.
        self.title.setWordWrap(True)
        self.text = BodyLabel()
        self.button = Button(STRINGS["reminder.dismiss"])
        self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button.clicked.connect(self.hide)
        self.button.clicked.connect(self.dismissed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        layout.setSpacing(SPACING)
        # As small as its content allows, also when the text changes.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(self.title)
        layout.addWidget(self.text)
        # Together with the spacing.
        layout.addSpacing(PADDING - SPACING)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignRight)
        look_events.dark_changed.connect(self.update)

    def set_minutes(self, minutes: int) -> None:
        """Change how long it says that there was no drawing."""
        self._minutes = minutes
        self.text.setText(STRINGS["reminder.text"].format(minutes=minutes))

    def set_title(self, title: str) -> None:
        """Change what it says first. Nothing stands for its own title."""
        self._title = title
        self.title.setText(breakable(title or STRINGS["reminder.title"], self.title))

    def retranslate(self) -> None:
        """Write the texts again, in the language that they are in now."""
        self.button.setText(STRINGS["reminder.dismiss"])
        self.set_title(self._title)
        if self._minutes is not None:
            self.set_minutes(self._minutes)

    def set_centered(self, centered: bool) -> None:
        """Choose the middle of the screen, or its lower right corner."""
        self._centered = centered
        self._place()

    def _place(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(place(self.size(), area, self._centered))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Every time, because the screens could have changed.
        self._place()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place()

    def restyle(self) -> None:
        """Look like the style that is used now."""
        # Its texts and its button follow by themselves, but only they
        # would be drawn again. In another font, other words are too wide.
        self.set_title(self._title)
        self.update()

    def paintEvent(self, event) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # In the own look, a block with a faint line, like what opens
        # over a window there.
        painter.setBrush(block(dark, 0) if own() else BACKGROUND[dark])
        painter.setPen(ink(dark, 12) if own() else BORDER[dark])
        radius = OWN_POPUP_RADIUS if own() else CORNER_RADIUS
        outline = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(outline, radius, radius)
