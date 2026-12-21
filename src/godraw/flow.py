"""A layout that puts its widgets in lines, as many in each as fit."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget

# Between the widgets of a line, and between the lines, unless it is set.
SPACING = 10


class FlowLayout(QLayout):
    """Puts its widgets from left to right, at the top of their line, and
    begins a new line below when the next does not fit. As it always did, a
    widget that would end right at the edge goes on the next line too. A line
    is as high as its highest widget. Hidden widgets take no room."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacings = [SPACING, SPACING]

    def horizontalSpacing(self) -> int:
        return self._spacings[0]

    def setHorizontalSpacing(self, spacing: int) -> None:
        self._spacings[0] = spacing
        self.invalidate()

    def verticalSpacing(self) -> int:
        return self._spacings[1]

    def setVerticalSpacing(self, spacing: int) -> None:
        self._spacings[1] = spacing
        self.invalidate()

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if not 0 <= index < len(self._items):
            return None
        item = self._items.pop(index)
        self.invalidate()
        return item

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        """As wide and as high as the largest widget needs at least. Qt
        gives hidden ones no size."""
        size = QSize(0, 0)
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _place(self, rect: QRect, move: bool) -> int:
        """Place the widgets in this room, or only see where they would go,
        and return how far down they reach, with the margin below them."""
        margins = self.contentsMargins()
        room = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        across, down = self._spacings
        x, y, line = room.x(), room.y(), 0
        for item in self._items:
            if item.isEmpty():
                continue
            size = item.sizeHint()
            # QRect.right() is the last column in it.
            if line and x + size.width() > room.right():
                x, y, line = room.x(), y + line + down, 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), size))
            x += size.width() + across
            line = max(line, size.height())
        return y + line + margins.bottom()
