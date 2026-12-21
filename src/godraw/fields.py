"""Fields for a line of text, and those for a number, a day or a time with
buttons for more and less, in the look of Windows and in the own look of
GoDraw.

In the look of Windows, a field looks like the TextBox of WinUI: its fill,
its faint line that is darker at the bottom, the line of the accent at its
bottom while it has the focus, how round it is and the room beside its text
are the theme resources of WinUI (TextBox_themeresources.xaml,
Common_themeresources.xaml and Common_themeresources_any.xaml in
microsoft-ui-xaml). In the own look, it is a box of one color with round
corners, with a line around it while it has the focus. In both, it is as
high as it has always been, and the buttons are where they have always
been."""

from PySide6.QtCore import QEvent, QMargins, QObject, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QDateTimeEdit,
    QLineEdit,
    QStyle,
    QStyleOptionFrame,
    QWidget,
)

from godraw.buttons import (
    FILL_DEFAULT,
    FILL_DISABLED,
    FILL_SECONDARY,
    ON_ACCENT_PRIMARY,
    STROKE_DEFAULT,
    SUBTLE_SECONDARY,
    SUBTLE_TERTIARY,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_TERTIARY,
)
from godraw.buttons import TEXT_DISABLED as ICON_DISABLED
from godraw.controls import paint_focus_line
from godraw.icons import LookIcon, draw_windows_icon
from godraw.menus import FieldMenu
from godraw.theme import (
    OWN_ACCENT,
    OWN_ERROR,
    OWN_FIELD_RADIUS,
    accent,
    ink,
    is_dark,
    look_events,
    on_accent,
    own,
    set_font,
)

# The theme resources of WinUI for a field, as (light, dark): its fill while
# it has the focus, ControlFillColorInputActive; the bottom of its line,
# ControlStrongStrokeColorDefault; its text while it can not be used,
# TemporaryTextFillColorDisabled; and SystemFillColorCritical, for a field
# whose text can not be saved, in place of the accent.
FILL_FOCUS = QColor("#FFFFFFFF"), QColor("#B31E1E1E")
LINE_BOTTOM = QColor("#72000000"), QColor("#8BFFFFFF")
TEXT_DISABLED = QColor("#5C010101"), QColor("#5DFEFEFE")
CRITICAL = QColor("#C42B1C"), QColor("#FF99A4")
# ControlCornerRadius, TextControlThemePadding (left, top, right, bottom),
# and how wide its line is at the bottom while it has the focus,
# TextControlBorderThemeThicknessFocused.
RADIUS = 4
PADDING = 10, 5, 6, 6
FOCUS_BOTTOM = 2
# As it has always been, measured in its pictures: how high it is, and in
# the own look where its text begins and the room after it, with the line.
OWN_HEIGHT = 33
OWN_TEXT_LEFT = OWN_TEXT_RIGHT = 13
# QLineEdit leaves this much on both sides of its text itself.
_QT_MARGIN = 2
# Of a field with buttons, as it has always been, measured in the app with
# the style of Windows 11 of Qt: where the field for its text begins, after
# the line and the padding of WinUI, and the room after the text, before the
# buttons. The buttons, how far from the top and the bottom they are, how
# far apart, and from the right edge, which is the margin of the buttons of
# a NumberBox of WinUI.
TEXT_LEFT = 1 + PADDING[0]
TEXT_ROOM = 30
BUTTON_WIDTH, BUTTON_TOP, BUTTON_GAP, BUTTON_RIGHT = 31, 5, 5, 4
# How large the glyph of a button is: a NumberBox of WinUI gives its
# buttons its own FontSize, ControlContentThemeFontSize. In the own look
# the box of its arrow, as large as the arrows have always been, and how
# round the button is, as round as the corners of the field allow.
ARROW_SIZE = 14
OWN_ARROW_SIZE = 16
# How far the middle of the lines of the arrow is below that of its box.
OWN_ARROW_DROP = 0.5
OWN_BUTTON_RADIUS = 6


class FieldLook:
    """What the fields share: how they look in each state, their colors, and
    that they can say that what is in them can not be saved. Then the line
    that shows the focus is red instead. Put it before the class of Qt."""

    _error = False

    def _follow_the_look(self) -> None:
        # Drawn again when the pointer comes and goes: the fill changes.
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        look_events.dark_changed.connect(self.restyle)
        look_events.style_changed.connect(self.restyle)
        look_events.fonts_changed.connect(self.restyle)

    def isError(self) -> bool:
        return self._error

    def setError(self, error: bool) -> None:
        if error != self._error:
            self._error = error
            self.update()

    def focusedBorderColor(self) -> QColor:
        """Return the color of the line that shows the focus."""
        dark = is_dark()
        if self._error:
            return QColor((OWN_ERROR if own() else CRITICAL)[dark])
        return accent()

    def restyle(self) -> None:
        """Take the look, the theme and the fonts of now."""
        dark = is_dark()
        set_font(self, 14)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Base, QColor(Qt.GlobalColor.transparent))
        if own():
            text, faint = ink(dark, 100), ink(dark, 36)
            # Half of the text, like Qt has it.
            hint = ink(dark, 50)
            selected, on_selected = QColor(OWN_ACCENT[dark]), on_accent(dark)
        else:
            text, faint = TEXT_PRIMARY[dark], TEXT_DISABLED[dark]
            # TextControlPlaceholderForeground.
            hint = TEXT_SECONDARY[dark]
            # Selected text is on the accent of the theme, like on a
            # button of the accent: AccentFillColorDefault, Dark1 in the
            # light theme, else Light2, with TextOnAccentFillColorPrimary.
            selected, on_selected = accent(), ON_ACCENT_PRIMARY[dark]
        palette.setColor(QPalette.ColorRole.PlaceholderText, hint)
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            palette.setColor(group, QPalette.ColorRole.Text, text)
            palette.setColor(group, QPalette.ColorRole.Highlight, selected)
            palette.setColor(group, QPalette.ColorRole.HighlightedText, on_selected)
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, faint)
        self.setPalette(palette)

    def _state(self) -> str:
        if not self.isEnabled():
            return "disabled"
        if self.hasFocus():
            return "focus"
        return "hover" if self.underMouse() else "normal"

    def _paint_box(self) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if own():
            self._paint_own(painter)
        else:
            self._paint_windows(painter)
        painter.end()

    def _paint_own(self, painter: QPainter) -> None:
        dark = is_dark()
        # Darker under the pointer, also while it has the focus.
        if not self.isEnabled():
            percent = 4
        else:
            percent = 10 if self.underMouse() else 6
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink(dark, percent))
        # Its edges half a pixel in, like they have always been.
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(box, OWN_FIELD_RADIUS - 0.5, OWN_FIELD_RADIUS - 0.5)

    def _paint_windows(self, painter: QPainter) -> None:
        dark, state = is_dark(), self._state()
        fill = {
            "normal": FILL_DEFAULT,
            "hover": FILL_SECONDARY,
            "focus": FILL_FOCUS,
            "disabled": FILL_DISABLED,
        }[state][dark]
        # The line is 1 wide, and at the bottom 2 while it has the focus.
        bottom = FOCUS_BOTTOM if state == "focus" else 1
        whole = QRectF(self.rect())
        outer, inner = QPainterPath(), QPainterPath()
        outer.addRoundedRect(whole, RADIUS, RADIUS)
        inner.addRoundedRect(whole.adjusted(1, 1, -1, -bottom), RADIUS - 1, RADIUS - 1)
        painter.fillPath(inner, fill)
        line = outer.subtracted(inner)
        below = QPainterPath()
        below.addRect(whole.adjusted(0, whole.height() - bottom, 0, 0))
        if state == "disabled":
            under = STROKE_DEFAULT[dark]
        elif state == "focus":
            under = self.focusedBorderColor()
        else:
            under = LINE_BOTTOM[dark]
        painter.fillPath(line.subtracted(below), STROKE_DEFAULT[dark])
        painter.fillPath(line.intersected(below), under)


class TextField(FieldLook, QLineEdit):
    """A field for a line of text."""

    # The room that the style of Qt leaves on both sides of the text.
    _style_room = 0

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFrame(False)
        self._follow_the_look()
        self.restyle()

    def restyle(self) -> None:
        super().restyle()
        self._place_text()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._place_text()

    def _place_text(self) -> None:
        """Begin and end the text where the look has it, in any style of Qt.
        Some, as that of Windows 11, leave room on both sides themselves."""
        if own():
            left, right = OWN_TEXT_LEFT, OWN_TEXT_RIGHT
        else:
            left, right = 1 + PADDING[0], 1 + PADDING[2]
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        style = self.style()
        inside = style.subElementRect(QStyle.SubElement.SE_LineEditContents, option, self)
        before, after = inside.left(), self.width() - 1 - inside.right()
        # Qt does not count that room in its sizes.
        self._style_room = before + after
        self.setTextMargins(
            QMargins(left - _QT_MARGIN - before, 0, right - _QT_MARGIN - after, 0)
        )

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        return QSize(size.width() + self._style_room, max(size.height(), OWN_HEIGHT))

    def minimumSizeHint(self) -> QSize:
        size = super().minimumSizeHint()
        return QSize(size.width() + self._style_room, max(size.height(), OWN_HEIGHT))

    def paintEvent(self, event: QPaintEvent) -> None:
        self._paint_box()
        super().paintEvent(event)
        if own():
            paint_focus_line(self)


class SpinButton(QAbstractButton):
    """A button for more or for less in a field: only its arrow, with a fill
    under the pointer and a darker one while it is pressed."""

    def __init__(self, up: bool, field: "SpinField"):
        super().__init__(field)
        self.up = up
        # Only the field gets the focus.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # Drawn again when the pointer comes and goes. Most styles of Qt do
        # this for a button too, not the plain style of Windows.
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(field.stepUp if up else field.stepDown)

    def paintEvent(self, event: QPaintEvent) -> None:
        dark, held = is_dark(), self.isDown()
        shown = self.isEnabled() and (held or self.underMouse())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if own():
            fill, radius = ink(dark, 14 if held else 10), OWN_BUTTON_RADIUS
            size, color = OWN_ARROW_SIZE, ink(dark, 100 if self.isEnabled() else 36)
        else:
            # The colors that a NumberBox gives its buttons, those of the
            # buttons in a TextBox: TextControlButtonBackgroundPointerOver
            # and Pressed, and TextControlButtonForeground and Pressed. One
            # that can not be used keeps that of a RepeatButton.
            fill, radius = (SUBTLE_TERTIARY if held else SUBTLE_SECONDARY)[dark], RADIUS
            size = ARROW_SIZE
            if not self.isEnabled():
                color = ICON_DISABLED[dark]
            else:
                color = (TEXT_TERTIARY if held else TEXT_SECONDARY)[dark]
        if shown:
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        place = QRectF(0, 0, size, size)
        place.moveCenter(QRectF(self.rect()).center())
        if own():
            # The arrow for less, turned over for more around the middle of
            # its lines, so that both are at the same height.
            if self.up:
                painter.translate(0, 2 * (place.center().y() + OWN_ARROW_DROP))
                painter.scale(1, -1)
            fill = color.name(QColor.NameFormat.HexArgb)
            LookIcon("CHEVRON_DOWN_MED").render(painter, place, fill=fill)
        else:
            draw_windows_icon("CHEVRON_UP" if self.up else "CHEVRON_DOWN", color, painter, place)
        painter.end()


class SpinField(FieldLook):
    """For a field with buttons for more and less of Qt, like the NumberBox
    of WinUI with its buttons in it. Put it before the class of Qt.

    Like in Windows, only the field gets the focus, and the Tab key goes to
    the next control, not to the next part of a date or time. The wheel only
    changes it once it has the focus, so that what it is in scrolls over it.
    """

    def __init__(self):
        super().__init__()
        # Without those of Qt, which would answer the mouse beside these.
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.upButton = SpinButton(True, self)
        self.downButton = SpinButton(False, self)
        # Qt places the field for the text again whenever it changes, also
        # when the field gets another size: then these are placed again.
        self.lineEdit().installEventFilter(self)
        self._follow_the_look()
        self.restyle()

    def restyle(self) -> None:
        super().restyle()
        # Qt gives the field for the text a palette of its own, which would
        # keep the colors of before.
        self.lineEdit().setPalette(self.palette())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.lineEdit() and event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self._place()
        return super().eventFilter(watched, event)

    def _place(self) -> None:
        high = self.height() - 2 * BUTTON_TOP
        right = self.width() - BUTTON_RIGHT
        self.downButton.setGeometry(right - BUTTON_WIDTH, BUTTON_TOP, BUTTON_WIDTH, high)
        left = right - 2 * BUTTON_WIDTH - BUTTON_GAP
        self.upButton.setGeometry(left, BUTTON_TOP, BUTTON_WIDTH, high)
        edit = QRect(TEXT_LEFT, 1, max(1, left - TEXT_LEFT), self.height() - 2)
        if self.lineEdit().geometry() != edit:
            self.lineEdit().setGeometry(edit)

    def _text_width(self) -> int:
        """How wide the text of the least or the most is, the wider one, with
        what Qt adds to it for a field with buttons: a space, and 2 for the
        cursor."""
        if isinstance(self, QDateTimeEdit):
            limits = self.minimumDateTime(), self.maximumDateTime()
            texts = [self.textFromDateTime(limit) for limit in limits]
        else:
            texts = [self.textFromValue(limit) for limit in (self.minimum(), self.maximum())]
        metrics = self.fontMetrics()
        return max(metrics.horizontalAdvance(text + " ") for text in texts) + 2

    def sizeHint(self) -> QSize:
        wide = TEXT_LEFT + self._text_width() + TEXT_ROOM
        wide += 2 * BUTTON_WIDTH + BUTTON_GAP + BUTTON_RIGHT
        return QSize(wide, OWN_HEIGHT)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def focusNextPrevChild(self, next: bool) -> bool:
        return QWidget.focusNextPrevChild(self, next)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        FieldMenu(self.lineEdit()).exec(event.globalPos())

    def paintEvent(self, event: QPaintEvent) -> None:
        self._paint_box()
        if own():
            paint_focus_line(self)
