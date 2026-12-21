"""Parts of the pages of the main window that look like those of Windows."""

from PySide6.QtCore import (
    Property,
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QEnterEvent,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from godraw.buttons import (
    ACCENT_DISABLED,
    FILL_DEFAULT,
    ON_ACCENT_DISABLED,
    ON_ACCENT_PRIMARY,
    ON_ACCENT_SECONDARY,
    STROKE_DEFAULT,
    STROKE_SECONDARY,
    SUBTLE_SECONDARY,
    SUBTLE_TERTIARY,
    TEXT_DISABLED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    css,
)
from godraw.labels import BodyLabel, CaptionLabel, StrongBodyLabel
from godraw.scrolling import ScrollArea
from godraw.strings import STRINGS
from godraw.icons import IconView, LookIcon, Sign, draw_windows_icon
from godraw.theme import (
    BLOCK_RADIUS,
    CARD_BORDER,
    ERROR_BACKGROUND,
    HINT_TEXT,
    OWN_ACCENT,
    OWN_ERROR,
    OWN_ERROR_BACKGROUND,
    OWN_FIELD_RADIUS,
    OWN_SECONDARY,
    OWN_SEGMENT_ROOM,
    OWN_SUCCESS_BACKGROUND,
    SUCCESS_BACKGROUND,
    accent,
    block,
    ink,
    is_dark,
    on_accent,
    own,
    own_segments_style,
    page_layout,
    USUAL_TEXT,
    look_events,
    secondary_colors,
    set_font,
    text_color,
)

# The theme resources of WinUI for a ToggleSwitch and a CheckBox, as
# (light, dark): what is not on, ControlAltFillColorSecondary, Tertiary under
# the pointer, Quarternary while it is pressed, and Disabled; its line,
# ControlStrongStrokeColorDefault, and Disabled.
CONTROL_ALT_FILL = (
    (QColor("#06000000"), QColor("#19000000")),
    (QColor("#0F000000"), QColor("#0BFFFFFF")),
    (QColor("#18000000"), QColor("#12FFFFFF")),
)
CONTROL_ALT_FILL_DISABLED = QColor("#00FFFFFF"), QColor("#00FFFFFF")
STRONG_STROKE = QColor("#72000000"), QColor("#8BFFFFFF")
STRONG_STROKE_DISABLED = QColor("#37000000"), QColor("#28FFFFFF")
# The knob of WinUI: 12 wide, 14 under the pointer, and 17 wide and 14 high
# while it is pressed.
KNOB_SIZES = (12, 12), (14, 14), (17, 14)
# AccentFillColorSecondary and Tertiary are the accent, less opaque.
ACCENT_OPACITY = 1, 0.9, 0.8
# As it has always been, measured in its pictures: the track, and where the
# left of a knob of 12 is while it is off and on; the room before its text,
# and between that and the track.
TRACK = QSize(42, 22)
SLIDER_OFF, SLIDER_ON = 5, 25
SWITCH_MARGIN, SWITCH_GAP = 2, 12
# How the knob slides in the look of Windows: ControlNormalAnimationDuration
# and ControlFastOutSlowInKeySpline. In the own look as it always has,
# measured in its pictures: in 120 ms, at the same speed all the way.
SLIDE_MS = 250
OWN_SLIDE_MS = 120
# Pressed, the knob of WinUI grows from the end of the track where it is
# toward the middle, 3 from the end of its track of 40 by 20. This one is 1
# larger on each side: there, that is 4 from the end, 1 nearer to it than
# the knob of 12.
PRESSED_NEARER = 1


class SwitchKnob(QAbstractButton):
    """The part of a switch that slides, and that gets the focus and the
    keys."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(TRACK)
        self._slider = float(SLIDER_OFF)
        self.lightCheckedColor = self.darkCheckedColor = accent()
        self.slideAni = QPropertyAnimation(self, b"sliderX", self)
        self._curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        self._curve.addCubicBezierSegment(QPointF(0, 0), QPointF(0, 1), QPointF(1, 1))
        self.toggled.connect(self._slide)

    def _get_slider(self) -> float:
        return self._slider

    def _set_slider(self, x: float) -> None:
        self._slider = x
        self.update()

    # Where the left of a knob of 12 is.
    sliderX = Property(float, _get_slider, _set_slider)

    def _slide(self, on: bool) -> None:
        end = SLIDER_ON if on else SLIDER_OFF
        self.slideAni.stop()
        if not self.isVisible():
            # Where it will be shown, without moving then.
            self.sliderX = end
            return
        if own():
            self.slideAni.setDuration(OWN_SLIDE_MS)
            self.slideAni.setEasingCurve(QEasingCurve.Type.Linear)
        else:
            self.slideAni.setDuration(SLIDE_MS)
            self.slideAni.setEasingCurve(self._curve)
        # From where it is, also while it still moved the other way.
        self.slideAni.setStartValue(self.sliderX)
        self.slideAni.setEndValue(float(end))
        self.slideAni.start()

    def hitButton(self, pos: QPoint) -> bool:
        # Released anywhere on the switch, it is a click on it.
        return self.parentWidget().rect().contains(self.mapToParent(pos))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        # It can keep the focus when the page changes.
        if not self.isVisible():
            event.ignore()
            return
        super().keyPressEvent(event)

    def _state(self) -> int:
        """Nothing, the pointer over the switch, or pressed. One that can
        not be used is neither, like the other controls of the app."""
        if not self.isEnabled():
            return 0
        return 2 if self.isDown() else 1 if self.parentWidget().underMouse() else 0

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if own():
            self._paint_own(painter)
        else:
            self._paint_windows(painter)
        painter.end()

    def _paint_windows(self, painter: QPainter) -> None:
        dark, on, state = is_dark(), self.isChecked(), self._state()
        enabled = self.isEnabled()
        track = QRectF(self.rect())
        radius = track.height() / 2
        if on:
            if enabled:
                fill = QColor((self.lightCheckedColor, self.darkCheckedColor)[dark])
                fill.setAlphaF(fill.alphaF() * ACCENT_OPACITY[state])
            else:
                fill = ACCENT_DISABLED[dark]
            painter.setBrush(fill)
            painter.drawRoundedRect(track, radius, radius)
            knob = ON_ACCENT_PRIMARY[dark] if enabled else ON_ACCENT_DISABLED[dark]
        else:
            fill = CONTROL_ALT_FILL[state][dark] if enabled else CONTROL_ALT_FILL_DISABLED[dark]
            line = STRONG_STROKE[dark] if enabled else STRONG_STROKE_DISABLED[dark]
            # The line is inside of the track.
            painter.setPen(QPen(line, 1))
            painter.setBrush(fill)
            inside = track.adjusted(0.5, 0.5, -0.5, -0.5)
            painter.drawRoundedRect(inside, radius - 0.5, radius - 0.5)
            painter.setPen(Qt.PenStyle.NoPen)
            knob = TEXT_SECONDARY[dark] if enabled else TEXT_DISABLED[dark]
        wide, high = KNOB_SIZES[state]
        place = QRectF(0, 0, wide, high)
        place.moveCenter(QPointF(self.sliderX + 6, track.height() / 2))
        if state == 2:
            if on:
                place.moveRight(self.sliderX + 12 + PRESSED_NEARER)
            else:
                place.moveLeft(self.sliderX - PRESSED_NEARER)
        painter.setBrush(knob)
        painter.drawRoundedRect(place, high / 2, high / 2)

    def _paint_own(self, painter: QPainter) -> None:
        dark, on, state = is_dark(), self.isChecked(), self._state()
        if not self.isEnabled():
            painter.setOpacity(0.4)
        # Under the mouse, and pressed, like the buttons of the own look:
        # fainter in the accent, and otherwise with more of the color of
        # the text.
        track = accent() if on else ink(dark, (14, 18, 22)[state])
        if on:
            track.setAlphaF((1, 0.9, 0.8)[state])
        painter.setBrush(track)
        radius = self.height() / 2
        painter.drawRoundedRect(self.rect(), radius, radius)
        if on:
            knob = on_accent(dark)
        elif dark:
            # One in the color of a block would hardly be seen.
            knob = secondary_colors()[dark]
        else:
            knob = block(dark, 0)
        painter.setBrush(knob)
        # Around the middle of the knob of 12 of the look of Windows.
        painter.drawEllipse(QRectF(self.sliderX - 2, 3, 16, 16))


class SwitchText(QWidget):
    """What a switch is set to. It draws its text itself: the cards of the
    settings give their labels a font and a color in their style sheets."""

    def __init__(self, text: str):
        super().__init__()
        self._text = text
        set_font(self, 14)
        self.lightColor, self.darkColor = USUAL_TEXT
        look_events.dark_changed.connect(self.update)

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        self._text = text
        self.updateGeometry()
        self.update()

    def setTextColor(self, light: QColor, dark: QColor) -> None:
        self.lightColor, self.darkColor = QColor(light), QColor(dark)
        self.update()

    def sizeHint(self) -> QSize:
        # Measured like a label measures its text, with what of the letters
        # is beside where they begin and end.
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        size = self.fontMetrics().boundingRect(0, 0, 2000, 2000, flags, self._text).size()
        return QSize(size.width(), self.fontMetrics().height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setPen(text_color((self.lightColor, self.darkColor), is_dark()))
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(self.rect(), flags, self._text)
        painter.end()


class Switch(QWidget):
    """A switch with what it is set to before it, which can only be changed
    while it is visible. A click anywhere on it changes it.

    It looks like the look that is used when it is made. In the own look of
    GoDraw, it has no line around it, a larger knob, and smaller text.
    """

    checkedChanged = Signal(bool)

    def __init__(self, name: str):
        super().__init__()
        self._texts = STRINGS["settings.off"], STRINGS["settings.on"]
        self.label = SwitchText(self._texts[0])
        self.indicator = SwitchKnob(self)
        # It also gets the keys.
        self.indicator.setAccessibleName(name)
        self.indicator.toggled.connect(self._changed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SWITCH_MARGIN, 0, 0, 0)
        layout.setSpacing(SWITCH_GAP)
        layout.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.label)
        layout.addWidget(self.indicator)
        # As high as its track, and, until a page lays it out, at least as
        # wide as with its text in the size of the look of Windows, like it
        # has always been.
        self.setFixedHeight(TRACK.height())
        self._fit()
        self._colors = self.label.lightColor, self.label.darkColor
        if own():
            set_font(self.label, 13)
            self._colors = secondary_colors()
            self.label.setTextColor(*self._colors)

    def _changed(self, on: bool) -> None:
        self.label.setText(self._texts[on])
        self._fit()
        self.checkedChanged.emit(on)

    def isChecked(self) -> bool:
        return self.indicator.isChecked()

    def setChecked(self, on: bool) -> None:
        self.indicator.setChecked(on)

    def _fit(self) -> None:
        # Its layout makes it at least as wide as what it holds while it has
        # no parent, and lets the layout of a page do that once it has one.
        self.layout().activate()

    def setOnText(self, text: str) -> None:
        self._texts = self._texts[0], text
        self.label.setText(self._texts[self.isChecked()])
        self._fit()

    def setOffText(self, text: str) -> None:
        self._texts = text, self._texts[1]
        self.label.setText(self._texts[self.isChecked()])
        self._fit()

    def setCheckedIndicatorColor(self, light: QColor, dark: QColor) -> None:
        """Fill the track in these colors while it is on, in the look of
        Windows: in the light and the dark theme."""
        knob = self.indicator
        knob.lightCheckedColor, knob.darkCheckedColor = QColor(light), QColor(dark)
        self.indicator.update()

    def changeEvent(self, event: QEvent) -> None:
        # Its text is faint while it can not be used, TextFillColorDisabled
        # like ToggleSwitchContentForegroundDisabled, in both looks.
        if event.type() == QEvent.Type.EnabledChange:
            colors = self._colors if self.isEnabled() else TEXT_DISABLED
            self.label.setTextColor(*colors)
        super().changeEvent(event)

    def enterEvent(self, event: QEnterEvent) -> None:
        # Under the pointer, also over its text, like a ToggleSwitch of WinUI.
        self.indicator.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.indicator.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.indicator.setDown(True)
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self.indicator.isDown():
            super().mouseReleaseEvent(event)
            return
        self.indicator.setDown(False)
        # Only on it, and while it is shown: a page that hides it does not
        # take the press away.
        if self.rect().contains(event.position().toPoint()) and self.isVisible():
            self.indicator.toggle()


def paint_focus_line(field: QWidget) -> None:
    """Draw the line that a field with the focus has around it in the own
    look, in the color that the field has for it, or in the red of the
    look while what is in it cannot be saved."""
    if not field.hasFocus():
        return
    painter = QPainter(field)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    wrong = field.isError()
    color = OWN_ERROR[is_dark()] if wrong else field.focusedBorderColor()
    painter.setPen(QPen(color, 2))
    box = QRectF(field.rect()).adjusted(1, 1, -1, -1)
    painter.drawRoundedRect(box, OWN_FIELD_RADIUS - 1, OWN_FIELD_RADIUS - 1)


# How round the corners of a low line of a list are in the own look.
ROW_RADIUS = 10


def paint_block(widget: QWidget, radius: int = BLOCK_RADIUS) -> None:
    """Draw a widget as a block of the own look: one color, without a line
    around it."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(block(is_dark(), 0))
    painter.drawRoundedRect(widget.rect(), radius, radius)


# CardBackgroundFillColorDefault of WinUI, as (light, dark). Its line is
# CardStrokeColorDefault.
CARD_FILL = QColor("#B3FFFFFF"), QColor("#0DFFFFFF")
# As it has always been, measured in its pictures: a card of Windows has its
# line on its outermost points but one, and is round by 5 unless it is
# given another number.
CARD_RADIUS = 5


def paint_card(widget: QWidget, radius: float = CARD_RADIUS) -> None:
    """Draw a widget as a card of WinUI: nearly the color of the page, with
    a faint line around it."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    dark = is_dark()
    painter.setPen(QPen(CARD_BORDER[dark], 1))
    painter.setBrush(CARD_FILL[dark])
    place = QRectF(widget.rect()).adjusted(1, 1, -1, -1)
    painter.drawRoundedRect(place, radius, radius)


# DividerStrokeColorDefault of WinUI, as (light, dark): the line of a
# separator.
DIVIDER = QColor("#0F000000"), QColor("#15FFFFFF")
# How thick a separator is, as it always was, with its line in the middle.
SEPARATOR = 3


class Separator(QWidget):
    """A line between things, across them or up and down. It is drawn
    again with its window when the theme changes."""

    def __init__(self, orientation: Qt.Orientation):
        super().__init__()
        self.orientation = orientation
        if orientation == Qt.Orientation.Horizontal:
            self.setFixedHeight(SEPARATOR)
        else:
            self.setFixedWidth(SEPARATOR)

    def paintEvent(self, event: QPaintEvent) -> None:
        middle = SEPARATOR // 2
        if self.orientation == Qt.Orientation.Horizontal:
            line = QRect(0, middle, self.width(), 1)
        else:
            line = QRect(middle, 0, 1, self.height())
        QPainter(self).fillRect(line, DIVIDER[is_dark()])


class BlockCard(QWidget):
    """A card. In the look of Windows, it is a card of WinUI. In the own look
    of GoDraw, it is a block of one color without a line around it, like a
    section of the floating window."""

    own_radius = BLOCK_RADIUS

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._radius = CARD_RADIUS
        # It is drawn again with its window when the look changes: once is
        # enough, and Qt would draw what is behind it again too.

    @property
    def borderRadius(self) -> int:
        """How round its corners are in the look of Windows."""
        return self._radius

    def setBorderRadius(self, radius: int) -> None:
        self._radius = radius
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if own():
            paint_block(self, self.own_radius)
        else:
            paint_card(self, self._radius)


# The box of a CheckBox of WinUI, CheckBoxSize, with the corners of a
# control, ControlCornerRadius, and its glyph, CheckBoxGlyphSize, 1 lower
# than the middle of it.
CHECK_SIZE = 20
CHECK_RADIUS = 4
CHECK_GLYPH = QRectF(4, 5, 12, 12)


class LookCheckBox(QCheckBox):
    """A check box of a row of the records: only its box, 20 wide and high.
    In the look of Windows, it is drawn like a CheckBox of WinUI. In the own
    look, its box has rounder corners and a thin line around it, or is in
    the accent with a check mark when it is checked. It is a little darker
    under the pointer, and more while it is pressed."""

    # Of the corners of its box in the own look.
    own_radius = 6

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(CHECK_SIZE, CHECK_SIZE)
        self.lightCheckedColor = self.darkCheckedColor = QColor()

    def setCheckedColor(self, light: QColor | str, dark: QColor | str) -> None:
        """Fill the box in these colors while it is checked, instead of the
        accent: in the light and the dark theme."""
        self.lightCheckedColor, self.darkCheckedColor = QColor(light), QColor(dark)
        self.update()

    def hitButton(self, pos: QPoint) -> bool:
        # All of it is its box.
        return self.rect().contains(pos)

    def _held(self) -> int:
        """Nothing, the pointer over it, or pressed."""
        return 2 if self.isDown() else 1 if self.underMouse() else 0

    def _fill(self, dark: bool) -> QColor:
        given = self.darkCheckedColor if dark else self.lightCheckedColor
        return QColor(given if given.isValid() else accent())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if own():
            self._paint_own(painter)
        else:
            self._paint_windows(painter)
        painter.end()

    def _paint_windows(self, painter: QPainter) -> None:
        dark, held, enabled = is_dark(), self._held(), self.isEnabled()
        if self.isChecked() and enabled:
            fill = line = self._fill(dark)
            fill.setAlphaF(fill.alphaF() * ACCENT_OPACITY[held])
            glyph = (ON_ACCENT_SECONDARY if held == 2 else ON_ACCENT_PRIMARY)[dark]
        elif self.isChecked():
            fill, line = ACCENT_DISABLED[dark], STRONG_STROKE_DISABLED[dark]
            glyph = ON_ACCENT_DISABLED[dark]
        else:
            fill = CONTROL_ALT_FILL[held][dark] if enabled else CONTROL_ALT_FILL_DISABLED[dark]
            # Fainter while it is pressed, as WinUI has it.
            pressed = held == 2 or not enabled
            line = (STRONG_STROKE_DISABLED if pressed else STRONG_STROKE)[dark]
        # The line is inside of the box, and over what fills it.
        painter.setPen(QPen(line, 1))
        painter.setBrush(fill)
        inside = CHECK_RADIUS - 0.5
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), inside, inside)
        if self.isChecked():
            draw_windows_icon("CHECK_MARK", glyph, painter, CHECK_GLYPH)

    def _paint_own(self, painter: QPainter) -> None:
        dark, held = is_dark(), self._held()
        # 18 wide and high, in the middle of it.
        box = QRectF(1, 1, 18, 18)
        if not self.isChecked():
            painter.setPen(QPen(OWN_SECONDARY[dark], 1.2))
            painter.setBrush(ink(dark, (0, 6, 10)[held]))
            # The line is inside of the box.
            inside = self.own_radius - 0.6
            painter.drawRoundedRect(box.adjusted(0.6, 0.6, -0.6, -0.6), inside, inside)
            return
        fill = self._fill(dark)
        fill.setAlphaF(ACCENT_OPACITY[held])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(box, self.own_radius, self.own_radius)
        round_cap, round_join = Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        painter.setPen(QPen(on_accent(dark), 1.6, Qt.PenStyle.SolidLine, round_cap, round_join))
        # Down from the left, and further up to the right.
        mark = [QPointF(6, 9.5), QPointF(8.5, 12), QPointF(13, 7)]
        painter.drawPolyline(QPolygonF([box.topLeft() + point for point in mark]))


# The Slider of WinUI, as (light, dark): its track, ControlStrongFillColor
# Default and Disabled; its knob, ControlSolidFillColorDefault, with a line
# of ControlElevationBorderBrush. Inside of the knob, a circle in the
# accent, SliderInnerThumbWidth, made smaller as usual, larger under the
# pointer and while the slider can not be used, and smaller while it is
# pressed: back to usual and to how it is while it can not be used in
# ControlFastAnimationDuration, otherwise in ControlNormalAnimationDuration.
SLIDER_TRACK = QColor("#72000000"), QColor("#8BFFFFFF")
SLIDER_TRACK_DISABLED = QColor("#51000000"), QColor("#3FFFFFFF")
KNOB_FILL = QColor("#FFFFFFFF"), QColor("#FF454545")
INNER_KNOB = 12
INNER_SCALES = 0.86, 1.167, 0.71
INNER_SCALE_DISABLED = 1.167
TO_USUAL_MS, TO_OTHER_MS = 167, 250
# As it has always been, measured in its pictures and how it answers the
# pointer: the knob 22 wide and high, which is the 18 of WinUI with the 2
# that its line is outside of it; the track 4 high, round by 2, from the
# middle of the knob at one end to that at the other. In the own look, the
# circle of the knob has a radius of 7, 8 under the pointer and 6 while it
# is pressed, and changes in 100 ms, at one speed, by whole pixels.
SLIDER_KNOB = 22
SLIDER_KNOB_RADIUS = 10
OWN_KNOB_RADII = 7, 8, 6
OWN_KNOB_MS = 100


class LookSlider(QSlider):
    """A slider that lies, which draws itself: a track, whose part up to the
    value is in the accent, and a knob. A press on the track puts the value
    where it is, and while the left button is held, the value follows the
    pointer. In the look of Windows, it is drawn like a Slider of WinUI. In
    the own look, its track is faint, and its knob is a circle in the accent
    with a ring in the color of a block around it."""

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(SLIDER_KNOB)
        # To know when the pointer is over the knob.
        self.setMouseTracking(True)
        self.lightGrooveColor = self.darkGrooveColor = QColor()
        self._dragging = self._held = self._over = False
        self._knob = self._knob_target()
        self._grow = QPropertyAnimation(self, b"knobSize", self)
        self._curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        self._curve.addCubicBezierSegment(QPointF(0, 0), QPointF(0, 1), QPointF(1, 1))

    def _get_knob(self) -> float:
        return self._knob

    def _set_knob(self, size: float) -> None:
        self._knob = size
        self.update()

    # The radius of the circle of the knob in the own look, and how wide the
    # circle inside of the knob is in the look of Windows.
    knobSize = Property(float, _get_knob, _set_knob)

    def setThemeColor(self, light: QColor | str, dark: QColor | str) -> None:
        """Draw it in these colors instead of the accent: in the light and the
        dark theme."""
        self.lightGrooveColor, self.darkGrooveColor = QColor(light), QColor(dark)
        self.update()

    def _color(self) -> QColor:
        given = self.darkGrooveColor if is_dark() else self.lightGrooveColor
        return QColor(given if given.isValid() else accent())

    def knobRect(self) -> QRect:
        """Where the knob is."""
        steps = self.maximum() - self.minimum()
        room = self.width() - SLIDER_KNOB
        x = int((self.value() - self.minimum()) / steps * room) if steps else 0
        return QRect(x, 0, SLIDER_KNOB, SLIDER_KNOB)

    def _value_at(self, x: float) -> int:
        steps = self.maximum() - self.minimum()
        part = (x - SLIDER_KNOB / 2) / max(1, self.width() - SLIDER_KNOB)
        return min(self.maximum(), max(self.minimum(), self.minimum() + int(part * steps)))

    def _knob_state(self) -> int:
        """Nothing, the pointer over the knob, or the knob pressed."""
        if not self.isEnabled():
            return 0
        return 2 if self._held else 1 if self._over else 0

    def _knob_target(self) -> float:
        if own():
            return OWN_KNOB_RADII[self._knob_state()]
        if not self.isEnabled():
            return INNER_KNOB * INNER_SCALE_DISABLED
        return INNER_KNOB * INNER_SCALES[self._knob_state()]

    def _change_knob(self) -> None:
        target = self._knob_target()
        self._grow.stop()
        if own():
            # By whole pixels, from where it is.
            self._grow.setDuration(OWN_KNOB_MS)
            self._grow.setEasingCurve(QEasingCurve.Type.Linear)
            self._grow.setStartValue(float(int(self._knob)))
        else:
            # Also to how it is while it can not be used, which is state 0.
            fast = self._knob_state() == 0
            self._grow.setDuration(TO_USUAL_MS if fast else TO_OTHER_MS)
            self._grow.setEasingCurve(self._curve)
            self._grow.setStartValue(self._knob)
        self._grow.setEndValue(float(target))
        self._grow.start()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        self._dragging = True
        if self.knobRect().contains(event.position().toPoint()):
            self._held = True
            self._change_knob()
        else:
            self.setValue(self._value_at(event.position().x()))
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self.setValue(self._value_at(event.position().x()))
            return
        over = self.knobRect().contains(event.position().toPoint())
        if over != self._over:
            self._over = over
            self._change_knob()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._dragging:
            event.ignore()
            return
        self._dragging = self._held = False
        self._over = self.knobRect().contains(event.position().toPoint())
        self._change_knob()
        self.update()

    def enterEvent(self, event: QEnterEvent) -> None:
        # Also when it comes to be under the pointer without it moving.
        if not self._dragging:
            self._over = self.knobRect().contains(event.position().toPoint())
            self._change_knob()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if not self._dragging and self._over:
            self._over = False
            self._change_knob()
        self.update()
        super().leaveEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.EnabledChange:
            self._dragging = self._held = False
            self._change_knob()
        super().changeEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if own():
            self._paint_own(painter)
        else:
            self._paint_windows(painter)
        painter.end()

    def _track(self) -> tuple[QRectF, QRectF | None]:
        """The track, 4 high, and its part up to the value, if it has a range."""
        half = SLIDER_KNOB / 2
        track = QRectF(half, half - 2, self.width() - 2 * half, 4)
        steps = self.maximum() - self.minimum()
        if not steps:
            return track, None
        done = QRectF(track)
        done.setWidth(track.width() * (self.value() - self.minimum()) / steps)
        return track, done

    def _paint_own(self, painter: QPainter) -> None:
        dark = is_dark()
        track, done = self._track()
        painter.setBrush(ink(dark, 12))
        painter.drawRoundedRect(track, 2, 2)
        if done is not None:
            painter.setBrush(self._color())
            painter.drawRoundedRect(done, 2, 2)
        knob = self.knobRect()
        # The ring covers the track, like what the slider is on.
        painter.setBrush(block(dark, 0))
        painter.drawEllipse(knob.adjusted(1, 1, -1, -1))
        radius = int(self._knob)
        painter.setBrush(self._color())
        middle = QPointF(knob.x() + SLIDER_KNOB / 2, SLIDER_KNOB / 2)
        painter.drawEllipse(middle, radius, radius)

    def _paint_windows(self, painter: QPainter) -> None:
        dark, enabled = is_dark(), self.isEnabled()
        # Fainter accent while the pointer is over it, and while it is
        # pressed, anywhere on it.
        state = 2 if self._dragging else 1 if self.underMouse() else 0
        if enabled:
            fill = self._color()
            fill.setAlphaF(fill.alphaF() * ACCENT_OPACITY[state])
        else:
            fill = ACCENT_DISABLED[dark]
        track, done = self._track()
        painter.setBrush((SLIDER_TRACK if enabled else SLIDER_TRACK_DISABLED)[dark])
        painter.drawRoundedRect(track, 2, 2)
        if done is not None:
            painter.setBrush(fill)
            painter.drawRoundedRect(done, 2, 2)
        knob = QRectF(self.knobRect())
        # Its line is darker at the bottom in the light theme, and lighter at
        # the top in the dark theme, in the 3 there.
        line = QLinearGradient(0, 0, 0, 3) if dark else QLinearGradient(0, knob.height(), 0, knob.height() - 3)
        line.setColorAt(0.33, STROKE_SECONDARY[dark])
        line.setColorAt(1, STROKE_DEFAULT[dark])
        painter.setPen(QPen(QBrush(line), 1))
        painter.setBrush(KNOB_FILL[dark])
        inside = SLIDER_KNOB_RADIUS - 0.5
        painter.drawRoundedRect(knob.adjusted(0.5, 0.5, -0.5, -0.5), inside, inside)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        half = self._knob / 2
        painter.drawEllipse(knob.center(), half, half)


# How what is chosen slides to what is chosen next, as it always has,
# measured in its pictures: in 187 ms, along a cubic Bezier curve through
# (0.55, 0.55) and (0, 1).
SEGMENT_SLIDE_MS = 187
SEGMENT_CURVE = QPointF(0.55, 0.55), QPointF(0, 1)
# A segment is as wide as its text with 12 at each side, and as high as
# its text with 6 above and below it.
SEGMENT_ROOM = QSize(12, 6)
# In the look of Windows, measured in its pictures: how round all of it is,
# and what is chosen; the shapes under the pointer leave 3 above and below.
# The short line below what is chosen is 16 wide and 3 high, with round
# ends, half a point higher than 3 above the bottom.
SEGMENTS_RADIUS = 6
SEGMENT_RADIUS = 4
SEGMENT_MARGIN = 3
MARK = QSizeF(16, 3)
MARK_BOTTOM = 0.5


def segments_rules(dark: bool) -> str:
    """Return the rules for the segments of Segments in the look of Windows:
    those that are not chosen are filled like a subtle button of WinUI under
    the pointer and while they are pressed."""
    words = {"normal": css(TEXT_PRIMARY[dark]), "pressed": css(TEXT_SECONDARY[dark])}
    chosen = 'SegmentItem[chosen="true"]'
    return (
        f"SegmentItem{{border:none;padding:0;margin:{SEGMENT_MARGIN}px 0;"
        f"border-radius:{SEGMENT_RADIUS}px;background:transparent;color:{words['normal']}}}"
        f"SegmentItem:hover{{background:{css(SUBTLE_SECONDARY[dark])}}}"
        f"SegmentItem:pressed{{background:{css(SUBTLE_TERTIARY[dark])};color:{words['pressed']}}}"
        # After those, which it counts as much as: also under the pointer
        # and while it is pressed.
        f"{chosen}{{background:transparent;color:{words['normal']}}}"
    )


class SegmentItem(QPushButton):
    """One of the things that Segments chooses from: a text, which tells its
    style sheet whether it is chosen."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        set_font(self, 14)
        self.setProperty("chosen", False)

    def sizeHint(self) -> QSize:
        # Like Qt measures the text of a button, also in the fonts that
        # write what its font does not have.
        text = self.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, self.text())
        room = SEGMENT_ROOM
        return text + QSize(2 * room.width(), 2 * room.height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_chosen(self, chosen: bool) -> None:
        if self.property("chosen") == chosen:
            return
        self.setProperty("chosen", chosen)
        # Its style sheet looks at that again.
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class Segments(QWidget):
    """Chooses one of a few things, which are in a row. What is chosen is on
    a shape, which slides to what is chosen next. In the look of Windows,
    that is filled like a control of WinUI with a short line in the accent
    below its text. In the own look of GoDraw, all of it is a capsule, and
    what is chosen is on a smaller one in the color of a block."""

    currentItemChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum)
        self.items: dict[str, SegmentItem] = {}
        self._current: str | None = None
        self.lightIndicatorColor = self.darkIndicatorColor = QColor()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(0)
        self._row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        # Where the shape of what is chosen is on its way.
        self.slideAni = QVariantAnimation(self)
        self.slideAni.setDuration(SEGMENT_SLIDE_MS)
        curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        curve.addCubicBezierSegment(*SEGMENT_CURVE, QPointF(1, 1))
        self.slideAni.setEasingCurve(curve)
        self.slideAni.valueChanged.connect(self.update)
        for event in (look_events.dark_changed, look_events.style_changed, look_events.fonts_changed):
            event.connect(self.restyle)
        self.restyle()

    def restyle(self) -> None:
        """Look like the look and the theme of now."""
        dark = is_dark()
        sheet = own_segments_style(dark) if own() else segments_rules(dark)
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)

    def addItem(self, key: str, text: str) -> SegmentItem:
        """Add a thing to choose, with this text, after the others."""
        item = SegmentItem(text, self)
        item.clicked.connect(lambda: self.setCurrentItem(key))
        self.items[key] = item
        self._row.addWidget(item)
        return item

    def currentItem(self) -> SegmentItem | None:
        return self.items.get(self._current) if self._current is not None else None

    def currentRouteKey(self) -> str | None:
        """Return the key of what is chosen."""
        return self._current

    def setCurrentItem(self, key: str) -> None:
        """Choose what has this key, and tell it if it was not chosen."""
        if key == self._current or key not in self.items:
            return
        before = self.currentItem()
        start = self._chosen_x()
        self._current = key
        for name, item in self.items.items():
            item.set_chosen(name == key)
        self.slideAni.stop()
        if before is not None and self.isVisible():
            self.slideAni.setStartValue(float(start))
            self.slideAni.setEndValue(float(self.items[key].x()))
            self.slideAni.start()
        self.update()
        self.currentItemChanged.emit(key)

    def setIndicatorColor(self, light: QColor | str, dark: QColor | str) -> None:
        """Draw the short line below what is chosen in these colors, where
        the background is light and where it is dark, instead of the
        accent."""
        self.lightIndicatorColor, self.darkIndicatorColor = QColor(light), QColor(dark)
        self.update()

    def _chosen_x(self) -> float:
        """Return where the shape of what is chosen is: on its way, or at
        what is chosen."""
        if self.slideAni.state() != QAbstractAnimation.State.Stopped:
            return float(self.slideAni.currentValue())
        chosen = self.currentItem()
        return float(chosen.x()) if chosen else 0.0

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = is_dark()
        if not own():
            # Filled like a control of WinUI that is not on, with a faint
            # line around it. That of the own look is in its style sheet.
            painter.setPen(QPen(STROKE_DEFAULT[dark], 1))
            painter.setBrush(CONTROL_ALT_FILL[0][dark])
            inside = SEGMENTS_RADIUS - 0.5
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), inside, inside)
        chosen = self.currentItem()
        if not chosen:
            return
        place = QRectF(chosen.rect()).translated(self._chosen_x(), 0)
        if own():
            painter.setPen(Qt.PenStyle.NoPen)
            # That of a block. Where it is dark, that is nearly the color of
            # the capsule that this one is in.
            painter.setBrush(ink(dark, 14) if dark else block(dark, 0))
            room = OWN_SEGMENT_ROOM
            place.adjust(room, room, -room, -room)
            painter.drawRoundedRect(place, place.height() / 2, place.height() / 2)
            return
        # Like a button of WinUI: its line is darker at the bottom in the
        # light theme, and lighter at the top in the dark one, in the 3
        # there.
        high = place.height()
        line = QLinearGradient(0, 0, 0, 3) if dark else QLinearGradient(0, high, 0, high - 3)
        line.setColorAt(0.33, STROKE_SECONDARY[dark])
        line.setColorAt(1, STROKE_DEFAULT[dark])
        painter.setPen(QPen(QBrush(line), 1))
        painter.setBrush(FILL_DEFAULT[dark])
        painter.drawRoundedRect(place.adjusted(1, 1, -1, -1), SEGMENT_RADIUS, SEGMENT_RADIUS)
        painter.setPen(Qt.PenStyle.NoPen)
        color = (self.lightIndicatorColor, self.darkIndicatorColor)[dark]
        painter.setBrush(color if color.isValid() else accent())
        # In the middle of what is chosen, at a whole point, as it always
        # was; at the bottom of all of it, also where that is higher than
        # what is chosen.
        left = int(place.center().x() - MARK.width() / 2)
        top = self.height() - MARK_BOTTOM - MARK.height()
        mark = QRectF(QPointF(left, top), MARK)
        painter.drawRoundedRect(mark, MARK.height() / 2, MARK.height() / 2)


# As it has always been, measured in its pictures: a card of settings is 70
# high, and round by 6; its icon is 16 wide and high, and has 16 before and
# after it, like its texts and each of what changes the setting.
SETTING_RADIUS = 6
SETTING_HEIGHT = 70
SETTING_ICON = 16
SETTING_ROOM = 16


class SettingBlock(QWidget):
    """A card of settings: an icon, a title with a hint below it, and what
    changes the setting on the right. It is a card of WinUI in the look of
    Windows, and a block in the own look of GoDraw. Its hint can be hidden.
    """

    def __init__(self, icon: LookIcon, title: str, hint: str | None = None):
        super().__init__()
        self.setFixedHeight(SETTING_HEIGHT)
        # In the color of the title, in both looks.
        self.iconLabel = IconView(icon, self)
        self.iconLabel.setFixedSize(SETTING_ICON, SETTING_ICON)
        self.titleLabel = BodyLabel(title, self)
        self.contentLabel = CaptionLabel(hint or "", self)
        self.contentLabel.setTextColor(*HINT_TEXT)
        if not hint:
            self.contentLabel.hide()
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        texts.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        for label in (self.titleLabel, self.contentLabel):
            texts.addWidget(label, 0, Qt.AlignmentFlag.AlignLeft)
        # Everything in the middle from top to bottom.
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(SETTING_ROOM, 0, 0, 0)
        self.row.setSpacing(0)
        self.row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.row.addWidget(self.iconLabel)
        self.row.addSpacing(SETTING_ROOM)
        self.row.addLayout(texts)
        self.row.addSpacing(SETTING_ROOM)
        self.row.addStretch(1)
        look_events.dark_changed.connect(self.update)
        look_events.style_changed.connect(self.update)

    def paintEvent(self, event: QPaintEvent) -> None:
        if own():
            paint_block(self)
        else:
            paint_card(self, SETTING_RADIUS)


def setting_card(name: str, icon: str, widgets: list[QWidget]) -> SettingBlock:
    """Return a card with the texts of this name, and these widgets on the
    right. Few names have a hint, but all cards are as high as with one."""
    card = SettingBlock(LookIcon(icon), STRINGS[name], STRINGS.get(f"{name}_hint"))
    for widget in widgets:
        card.row.addWidget(widget)
        card.row.addSpacing(SETTING_ROOM)
    return card


def finish_layout(area: ScrollArea) -> None:
    """Give everything in a scroll area its place now.

    Otherwise, Qt would need more than one round of events, and could
    paint something in the wrong place between them.
    """
    content = area.widget()
    # From the inside out, because each can change what is around it.
    for widget in reversed([content, *content.findChildren(QWidget)]):
        if widget.layout():
            widget.layout().activate()
    # This resizes the content.
    QApplication.sendEvent(area, QEvent(QEvent.Type.LayoutRequest))


class ScrollPage(ScrollArea):
    """Has one column, and only scrolls up and down."""

    def __init__(self):
        super().__init__()
        content = QWidget()
        # The layout of the column.
        self.column = page_layout(content)
        self.setWidget(content)

    def minimumSizeHint(self) -> QSize:
        # It only scrolls up and down, so the window is never narrower than
        # what is on it.
        size = super().minimumSizeHint()
        return size.expandedTo(QSize(self.widget().minimumSizeHint().width(), 0))

    def settle(self, shown: QWidget | None, widgets: list[QWidget]) -> None:
        """Finish the layout now, and scroll to a widget, if there is one.

        The Tab key goes through the other widgets in this order.
        """
        finish_layout(self)
        if shown:
            self.ensureWidgetVisible(shown)
        for widget, following in zip(widgets, widgets[1:]):
            QWidget.setTabOrder(widget, following)


class Dot(QWidget):
    """A small circle of one color, as large as an icon with what is
    around it."""

    def __init__(self, colors: tuple[QColor, QColor]):
        super().__init__()
        self._colors = colors

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._colors[is_dark()])
        painter.drawEllipse(QRectF(self.rect()).center(), 4, 4)


class ErrorBar(QWidget):
    """Looks like an InfoBar of WinUI that cannot be closed.

    The one of the library would not fit in a small window.

    In the own look of GoDraw, it is a shape without a line around it,
    which starts with a dot in place of the icon. It is as large.
    """

    ICON = "ERROR"
    BACKGROUND = ERROR_BACKGROUND
    OWN_BACKGROUND = OWN_ERROR_BACKGROUND
    OWN_DOT = OWN_ERROR

    def __init__(self, title: str, text: str):
        """Without a title, the text is all that it says."""
        super().__init__()
        icon = Dot(self.OWN_DOT) if own() else IconView(Sign(self.ICON))
        icon.setFixedSize(16, 16)
        labels = QVBoxLayout()
        labels.setSpacing(4)
        self.title, self.text = StrongBodyLabel(title), BodyLabel(text)
        for label in (self.title, self.text):
            label.setWordWrap(True)
            labels.addWidget(label)
        if not title:
            self.title.hide()
        icons = QVBoxLayout()
        # The icon starts a little below the top of the text.
        icons.setContentsMargins(0, 2, 0, 0)
        # Not with a stretch below it: the page would then make the bar higher
        # than its text needs.
        icons.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(14)
        layout.addLayout(icons)
        layout.addLayout(labels, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Otherwise, some of the text would be hidden in a low window.
        self.setMinimumHeight(max(48, self.heightForWidth(self.width())))
        # While it is being shown, Qt does not do this if the line above
        # changes the height.
        self.layout().setGeometry(self.rect())

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if own():
            painter.setBrush(self.OWN_BACKGROUND[dark])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(self.rect(), 12, 12)
            return
        painter.setBrush(self.BACKGROUND[dark])
        painter.setPen(CARD_BORDER[dark])
        # ControlCornerRadius of WinUI.
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 4, 4)


class SuccessBar(ErrorBar):
    """Like ErrorBar, but says that something worked."""

    ICON = "SUCCESS"
    BACKGROUND = SUCCESS_BACKGROUND
    OWN_BACKGROUND = OWN_SUCCESS_BACKGROUND
    OWN_DOT = OWN_ACCENT
