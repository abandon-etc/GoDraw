"""Menus: a list of what can be done, which opens over a window, and a button
that opens one.

In the look of Windows, a menu looks like the MenuFlyout of WinUI: the
fill, the line around it, the room around its items and how round they
are are its theme resources (MenuFlyout_themeresources.xaml and those
that it names, in microsoft-ui-xaml). In the own look of GoDraw, it is a
block of the look with a line around it and rounder corners, as large as
it has always been. Both have a shadow below them, and slide down a little
when they open, as long as Windows shows animations."""

from collections.abc import Callable

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLineEdit,
    QWidget,
)

from godraw.buttons import (
    SUBTLE_SECONDARY,
    SUBTLE_TERTIARY,
    TEXT_DISABLED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_TERTIARY,
    Button,
)
from godraw.icons import LookIcon, draw_windows_icon
from godraw.theme import (
    OWN_BLOCK,
    OWN_INK,
    OWN_MENU_ITEM_RADIUS,
    OWN_MENU_RADIUS,
    OWN_SECONDARY,
    is_dark,
    look_events,
    make_font,
    own,
)
from godraw.strings import STRINGS

# The theme resources of WinUI for menus, as (light, dark). Its menus are
# filled with DesktopAcrylicTransparentBrush, over the acrylic that Windows
# draws behind them. These are without it: the FallbackColor of
# AcrylicBackgroundFillColorDefaultBrush. And SurfaceStrokeColorFlyout.
FILL = QColor("#F9F9F9"), QColor("#2C2C2C")
LINE = QColor("#0F000000"), QColor("#33000000")
# OverlayCornerRadius, and ControlCornerRadius for an item.
RADIUS, ITEM_RADIUS = 8, 4
# MenuFlyoutPresenterThemePadding above and below the items, the
# MenuFlyoutItemMargin of an item at its sides and above and below it, and
# MenuFlyoutItemThemePaddingNarrow at the sides and above and below its text.
EDGE = 2
ITEM_MARGIN = 4, 2
TEXT_PADDING = 11, 4, 5
# An icon before the text: how large it is, and how much further the texts
# begin then: MenuFlyoutItemPlaceholderThemeThickness.
ICON_SIZE, ICON_ROOM = 16, 28
# The keys that do the same as an item, after its text: the size of their
# text, CaptionTextBlockFontSize, and the Margin of the KeyboardAccelerator
# TextBlock of an item at its left. The 4 of it above them leaves their line
# of 16 at the bottom of that of the text, of 20.
KEYS_SIZE = 12
KEYS_GAP = 24
# In the own look, as it has always been, measured in its pictures: above
# and below the items, the height of an item, its shape at its sides,
# where its text is drawn from and the room after the longest text, and
# with keys after the texts, the room before and after them.
OWN_EDGE = 6
OWN_ITEM_HEIGHT = 28
OWN_ITEM_MARGIN = 6
OWN_TEXT_LEFT, OWN_TEXT_RIGHT = 20, 22
OWN_KEYS_GAP, OWN_KEYS_RIGHT = 23, 21
# The room around the menu for its shadow, which is a little below it.
SHADOW_BLUR = 24
SHADOW_DOWN = 6
SHADOW = SHADOW_BLUR // 2, SHADOW_BLUR // 2 - SHADOW_DOWN
SHADOW_BELOW = SHADOW_BLUR // 2 + SHADOW_DOWN
# How dark the shadow is, by darkness.
SHADOW_ALPHA = 0.14, 0.37
# How far it slides down when it opens, how long that takes, and its
# curve: ControlNormalAnimationDuration and ControlFastOutSlowInKeySpline.
SLIDE = 12
SLIDE_MS = 250
# When the items do not all fit on the screen: how often the menu scrolls by
# an item while the pointer is near its top or its bottom, and the width
# of the bar that shows where it is, at its right side.
SCROLL_MS = 80
BAR_WIDTH = 2


# The property of an action with the name of its icon.
ICON = "look_icon"


def keys_text(action: QAction) -> str:
    """Return the keys that do what an action does, as Windows writes them."""
    return action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)


def _ink(dark: bool, percent: int) -> QColor:
    color = QColor(OWN_INK[dark])
    color.setAlpha(round(255 * percent / 100))
    return color


class _Rows(QWidget):
    """What a menu shows: a list of its actions in a block. It paints itself
    and tells the menu what the mouse chose."""

    def __init__(self, menu: "Menu"):
        super().__init__(menu)
        self.menu = menu
        self.setMouseTracking(True)
        self.pressed: int | None = None
        # How far the items are scrolled, when they do not all fit, and
        # which way they scroll while the pointer is near an end.
        self.offset = 0
        self._toward = 0
        # Where the pointer was last, which stays still while they scroll.
        self._pointer = QPoint()
        self._scroller = QTimer(self)
        self._scroller.setInterval(SCROLL_MS)
        self._scroller.timeout.connect(self._scroll_on)

    def item_height(self) -> int:
        if own():
            return OWN_ITEM_HEIGHT
        top, bottom = TEXT_PADDING[1:]
        return ITEM_MARGIN[1] * 2 + top + self.fontMetrics().height() + bottom

    def edge(self) -> int:
        """Return the room above and below the items, with the line."""
        return 1 + (OWN_EDGE if own() else EDGE)

    def content_left(self) -> int:
        """Return where what an item shows begins in the look of Windows:
        its icon, or else its text."""
        return 1 + ITEM_MARGIN[0] + TEXT_PADDING[0]

    def has_icons(self) -> bool:
        """Return whether the items have icons: in the look of Windows, if
        one of them has."""
        return not own() and any(action.property(ICON) for action in self.menu.actions())

    def text_left(self) -> int:
        """Return where the texts are drawn from, after room for icons if
        there are any."""
        if own():
            return OWN_TEXT_LEFT
        return self.content_left() + (ICON_ROOM if self.has_icons() else 0)

    def keys_font(self) -> QFont:
        return make_font(KEYS_SIZE)

    def widest_keys(self) -> int:
        """Return how wide the longest keys are, or 0 if there are none."""
        metrics = QFontMetrics(self.keys_font())
        texts = [keys_text(action) for action in self.menu.actions()]
        return max((metrics.horizontalAdvance(text) for text in texts if text), default=0)

    def keys_right(self) -> int:
        """Return where the keys end, right after the last of them."""
        if own():
            return self.width() - OWN_KEYS_RIGHT
        return self.width() - self.content_left()

    def item_rect(self, row: int) -> QRect:
        """Return where an item is, as far as it is scrolled."""
        height = self.item_height()
        return QRect(1, self.edge() + row * height - self.offset, self.width() - 2, height)

    def inner_rect(self) -> QRect:
        """Return where the items can be seen: between the ends of the block."""
        return QRect(0, self.edge(), self.width(), self.height() - 2 * self.edge())

    def full_height(self) -> int:
        """Return how high the block is with all of its items."""
        return 2 * self.edge() + len(self.menu.actions()) * self.item_height()

    def scroll_by(self, pixels: int) -> None:
        """Scroll the items, as far as there are more of them that way."""
        most = max(0, self.full_height() - self.height())
        offset = min(max(self.offset + pixels, 0), most)
        if offset != self.offset:
            self.offset = offset
            self.update()

    def _scroll_on(self) -> None:
        """Scroll by an item toward the end that the pointer is near, and
        show the item that comes under it."""
        self.scroll_by(self._toward * self.item_height())
        self.menu.set_current(self.row_at(self._pointer))

    def show_row(self, row: int) -> None:
        """Scroll as little as needed for all of an item to be seen."""
        place, inner = self.item_rect(row), self.inner_rect()
        if place.top() < inner.top():
            self.scroll_by(place.top() - inner.top())
        elif place.bottom() > inner.bottom():
            self.scroll_by(place.bottom() - inner.bottom())

    def text_rect(self, row: int) -> QRect:
        """Return where the text of an item is drawn, in its middle."""
        place = self.item_rect(row)
        place.setLeft(self.text_left())
        if not own():
            top, bottom = TEXT_PADDING[1:]
            margin = ITEM_MARGIN[1]
            place.adjust(0, margin + top, 0, -margin - bottom)
        return place

    def keys_rect(self, row: int) -> QRect:
        """Return where the keys of an item are drawn, at its right side."""
        place = self.text_rect(row)
        place.setRight(self.keys_right() - 1)
        return place

    def keys_align(self) -> Qt.AlignmentFlag:
        """Return how the keys are placed there: in the middle of the item,
        or, in the look of Windows, at the bottom of the line of its text,
        which the margin above them leaves them at."""
        down = Qt.AlignmentFlag.AlignVCenter if own() else Qt.AlignmentFlag.AlignBottom
        return Qt.AlignmentFlag.AlignRight | down

    def icon_rect(self, row: int) -> QRectF:
        """Return where the icon of an item is drawn, before its text."""
        item = self.item_rect(row)
        top = item.top() + (item.height() - ICON_SIZE) // 2
        return QRectF(self.content_left(), top, ICON_SIZE, ICON_SIZE)

    def shape_rect(self, row: int) -> QRectF:
        """Return where the shape behind an item is drawn."""
        place = QRectF(self.item_rect(row))
        if own():
            return place.adjusted(OWN_ITEM_MARGIN, 0, -OWN_ITEM_MARGIN, 0)
        side, top = ITEM_MARGIN
        return place.adjusted(side, top, -side, -top)

    def row_at(self, point: QPoint) -> int | None:
        if not self.inner_rect().contains(point):
            return None
        for row in range(len(self.menu.actions())):
            if self.item_rect(row).contains(point):
                return row
        return None

    def sizeHint(self) -> QSize:
        texts = [action.text() for action in self.menu.actions()]
        widest = max((self.fontMetrics().horizontalAdvance(t) for t in texts), default=0)
        keys = self.widest_keys()
        if own():
            right = OWN_KEYS_GAP + keys + OWN_KEYS_RIGHT if keys else OWN_TEXT_RIGHT
        else:
            right = (KEYS_GAP + keys if keys else 0) + self.content_left()
        width = self.text_left() + widest + right
        return QSize(width, 2 * self.edge() + len(texts) * self.item_height())

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = OWN_MENU_RADIUS if own() else RADIUS
        line = _ink(dark, 12) if own() else LINE[dark]
        fill = OWN_BLOCK[dark] if own() else FILL[dark]
        painter.setPen(QPen(line, 1))
        painter.setBrush(fill)
        # The line is inside the edge, so its middle is half a pixel in, and
        # rounds half a pixel less.
        inside = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(inside, radius - 0.5, radius - 0.5)
        inner = self.inner_rect()
        if self.full_height() > self.height():
            # Where the items that can be seen are of all of them.
            share = self.height() / self.full_height()
            high = inner.height() * share
            top = inner.top() + self.offset * share
            bar = QRectF(self.width() - 2 - BAR_WIDTH, top, BAR_WIDTH, high)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_ink(dark, 36) if own() else TEXT_SECONDARY[dark])
            painter.drawRoundedRect(bar, BAR_WIDTH / 2, BAR_WIDTH / 2)
        painter.setClipRect(inner)
        current = self.menu.current
        for row, action in enumerate(self.menu.actions()):
            if row == current and action.isEnabled():
                if own():
                    shade = _ink(dark, 10 if row == self.pressed else 6)
                    corner = OWN_MENU_ITEM_RADIUS
                else:
                    tones = SUBTLE_TERTIARY if row == self.pressed else SUBTLE_SECONDARY
                    shade, corner = tones[dark], ITEM_RADIUS
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(shade)
                painter.drawRoundedRect(self.shape_rect(row), corner, corner)
            enabled = action.isEnabled()
            if own():
                text = _ink(dark, 100 if enabled else 36)
                faint = QColor(OWN_SECONDARY[dark]) if enabled else text
            else:
                text = (TEXT_PRIMARY if enabled else TEXT_DISABLED)[dark]
                faint = (TEXT_SECONDARY if enabled else TEXT_DISABLED)[dark]
            painter.setPen(text)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(self.text_rect(row), align, action.text())
            keys = keys_text(action)
            if keys:
                painter.save()
                painter.setFont(self.keys_font())
                painter.setPen(faint)
                painter.drawText(self.keys_rect(row), self.keys_align(), keys)
                painter.restore()
            name = action.property(ICON)
            if name and self.has_icons():
                painter.save()
                painter.setOpacity(text.alphaF())
                draw_windows_icon(name, text.name(), painter, self.icon_rect(row))
                painter.restore()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        point = self._pointer = event.position().toPoint()
        self.menu.set_current(self.row_at(point))
        # Near an end where there are more items, they scroll that way.
        inner, near = self.inner_rect(), self.item_height() // 2
        if point.y() < inner.top() + near:
            self._toward = -1
        elif point.y() > inner.bottom() - near:
            self._toward = 1
        else:
            self._toward = 0
        if self._toward and self.full_height() > self.height():
            self._scroller.start()
        else:
            self._scroller.stop()

    def leaveEvent(self, event: QEvent) -> None:
        self._scroller.stop()
        if self.pressed is None:
            self.menu.set_current(None)

    def hideEvent(self, event: QEvent) -> None:
        self._scroller.stop()

    def wheelEvent(self, event: QWheelEvent) -> None:
        notches = event.angleDelta().y() / 120
        self.scroll_by(-round(notches * self.item_height()))
        self._pointer = event.position().toPoint()
        self.menu.set_current(self.row_at(self._pointer))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed = self.row_at(event.position().toPoint())
            self.menu.set_current(self.pressed)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        row = self.row_at(event.position().toPoint())
        pressed, self.pressed = self.pressed, None
        self.update()
        if event.button() == Qt.MouseButton.LeftButton and row is not None and row == pressed:
            self.menu.choose(row)


class Menu(QWidget):
    """A list of actions that opens at a place, above all windows, and closes
    when one is chosen, when Escape is pressed or when something else is
    clicked. The pointer and the arrow keys show which one would be
    chosen. Its texts are in the fonts of now, and it is as wide as the
    longest of them each time it opens."""

    # The action that the pointer or the keys are at.
    hovered = Signal(QAction)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.current: int | None = None
        self.view = _Rows(self)
        shadow = QGraphicsDropShadowEffect(self.view)
        shadow.setBlurRadius(SHADOW_BLUR)
        shadow.setOffset(0, SHADOW_DOWN)
        self.view.setGraphicsEffect(shadow)
        layout = QHBoxLayout(self)
        left, top = SHADOW
        layout.setContentsMargins(left, top, left, SHADOW_BELOW)
        layout.addWidget(self.view)
        self._slide = QPropertyAnimation(self.view, b"pos", self)
        self._slide.setDuration(SLIDE_MS)
        curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        curve.addCubicBezierSegment(QPointF(0, 0), QPointF(0, 1), QPointF(1, 1))
        self._slide.setEasingCurve(curve)
        look_events.dark_changed.connect(self.view.update)
        look_events.style_changed.connect(self.view.update)

    def add_action(
        self, text: str, icon: str | None = None, keys: QKeySequence | None = None
    ) -> QAction:
        """Add an action with this text at the end, and return it. In the
        look of Windows, it shows an icon of the look by its name before
        the text, and keys that do the same after it."""
        action = QAction(text, self)
        if icon is not None:
            action.setProperty(ICON, icon)
        if keys is not None:
            action.setShortcut(keys)
        self.addAction(action)
        return action

    def actionEvent(self, event: QEvent) -> None:
        super().actionEvent(event)
        self.view.update()

    def fit(self) -> None:
        """Be as large as the texts need in the fonts of now."""
        self.view.setFont(make_font(14))
        self.view.setFixedSize(self.view.sizeHint())
        self.adjustSize()

    def exec(self, place: QPoint, animate: bool = True, above: int | None = None) -> None:
        """Open with the top left corner of its block at a place, or more to
        the left where the screen ends. Where it does not fit below the
        place, it ends above it, or at the height above that it is given,
        such as the top of the button that opens it. Where it fits on
        neither side, it is on the side with more room, as high as that,
        and its items scroll. Unlike exec() of Qt, this does not wait until
        it is closed."""
        self.fit()
        shadow = self.view.graphicsEffect()
        if isinstance(shadow, QGraphicsDropShadowEffect):
            color = QColor(0, 0, 0)
            color.setAlphaF(SHADOW_ALPHA[is_dark()])
            shadow.setColor(color)
        screen = QGuiApplication.screenAt(place) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        start = max(place.y(), area.top())
        end = min(place.y() if above is None else above, area.bottom() + 1)
        below, over = area.bottom() + 1 - start, end - area.top()
        full = self.view.height()
        if full <= below:
            y = start
        elif full <= over:
            y = end - full
        elif below >= over:
            y, full = start, below
        else:
            y, full = area.top(), over
        self.view.offset = 0
        self.view.setFixedHeight(full)
        self.adjustSize()
        left, top = SHADOW
        x = min(place.x() - left, area.right() + 1 - self.width())
        x = max(x, area.left() - left)
        self.current = None
        self.move(QPoint(x, y - top))
        # It gets the keys as the menu that is open, without taking them
        # from the widget that has them: a field would lose what is
        # selected in it, which the menu cuts or copies.
        self.show()
        from godraw import floating_window

        if animate and floating_window.wants_animations():
            end = QPoint(left, top)
            self._slide.setStartValue(end - QPoint(0, SLIDE))
            self._slide.setEndValue(end)
            self._slide.start()

    def set_current(self, row: int | None) -> None:
        """Show that the pointer or the keys are at this item, or at none."""
        if row != self.current:
            self.current = row
            self.view.update()
            if row is not None:
                self.hovered.emit(self.actions()[row])

    def choose(self, row: int) -> None:
        """Close, and do what an item says, if it can be done."""
        action = self.actions()[row]
        if action.isEnabled():
            self.close()
            action.trigger()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        rows = [row for row, action in enumerate(self.actions()) if action.isEnabled()]
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and rows:
            step = 1 if key == Qt.Key.Key_Down else -1
            if self.current is None:
                self.set_current(rows[0] if step > 0 else rows[-1])
            else:
                later = [row for row in rows if (row - self.current) * step > 0]
                self.set_current(min(later, key=lambda row: abs(row - self.current)) if later else self.current)
            self.view.show_row(self.current)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self.current is not None:
                self.choose(self.current)
        elif key == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)


class MenuButton(Button):
    """Shows its menu below it when it is clicked, also with the keyboard,
    with an arrow after its text.

    In the look of Windows, it is like the DropDownButton of WinUI
    (DropDownButton.xaml and DropDownButton_themeresources.xaml): its arrow
    is 12 wide and high, 8 after the text, and fainter than the text. In
    the own look it is as it has always been, measured in its pictures:
    its arrow is 10 wide and high, 12 from its right side, in the color of
    the text."""

    ARROW_ROOM = 19
    ARROW_MARGIN, ARROW_SIZE = 8, 12
    OWN_ARROW_SIZE, OWN_ARROW_RIGHT = 10, 12

    def __init__(self, text: str, menu: Menu):
        super().__init__(text)
        self._menu = menu
        self.clicked.connect(self._show_menu)

    def menu(self) -> Menu:
        return self._menu

    def _show_menu(self) -> None:
        # Above the button where there is no room below it.
        top = self.mapToGlobal(QPoint()).y()
        self._menu.exec(self.mapToGlobal(QPoint(0, self.height())), above=top)

    def _padding(self) -> tuple[int, int, int, int]:
        left, top, right, bottom = super()._padding()
        if not own():
            right += self.ARROW_MARGIN + self.ARROW_SIZE - self.ARROW_ROOM
        return left, top, right, bottom

    def arrow_place(self) -> QRectF:
        """Return where the arrow is drawn."""
        if own():
            size, right = self.OWN_ARROW_SIZE, self.OWN_ARROW_RIGHT
        else:
            size, right = self.ARROW_SIZE, self.PADDING[2]
        return QRectF(self.width() - right - size, (self.height() - size) / 2, size, size)

    def arrow_color(self) -> QColor:
        """Return the color of the arrow in the state of now."""
        if own():
            return self.ink()
        state = self._state()
        if state == "disabled":
            return self.ink()
        return (TEXT_SECONDARY if state == "normal" else TEXT_TERTIARY)[is_dark()]

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = self.arrow_color()
        painter.setOpacity(color.alphaF())
        LookIcon("ARROW_DOWN").render(painter, self.arrow_place(), fill=color.name())


# The texts of the menu of a field, in its order.
FIELD_TEXTS = ("field.cut", "field.copy", "field.paste", "field.undo", "field.select_all")


class FieldMenu(Menu):
    """The menu of a field for a click with the right button: what can be
    done with its text now, in the language of now. In the look of
    Windows, with icons like its menus have, but none for selecting all."""

    def __init__(self, field: QLineEdit):
        super().__init__(field)
        self.field = field

    def _offers(self) -> list[tuple[str, str | None, QKeySequence.StandardKey, Callable[[], None]]]:
        field = self.field
        writable = not field.isReadOnly()
        shown = field.echoMode() == QLineEdit.EchoMode.Normal
        data = QApplication.clipboard().mimeData()
        pasted = data is not None and data.hasText() and bool(data.text())
        keys = QKeySequence.StandardKey
        offers = [
            (field.hasSelectedText() and writable and shown, "CUT", keys.Cut, field.cut),
            (field.hasSelectedText() and shown, "COPY", keys.Copy, field.copy),
            (pasted and writable, "PASTE", keys.Paste, field.paste),
            # Like it always was: whenever there is a text.
            (bool(field.text()) and writable, "UNDO", keys.Undo, field.undo),
            (bool(field.text()), None, keys.SelectAll, field.selectAll),
        ]
        return [
            (name, icon, key, do)
            for (can, icon, key, do), name in zip(offers, FIELD_TEXTS, strict=True)
            if can
        ]

    def exec(self, place: QPoint, animate: bool = True) -> None:
        """Open at a place with what can be done now, unless nothing can."""
        for action in self.actions():
            self.removeAction(action)
            action.deleteLater()
        for name, icon, key, do in self._offers():
            action = self.add_action(STRINGS[name], icon, QKeySequence(key))
            action.triggered.connect(do)
        if self.actions():
            super().exec(place, animate)
