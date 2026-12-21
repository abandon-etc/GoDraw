"""Buttons, in the look of Windows and in the own look of GoDraw.

In the look of Windows, those with a text look like the Button, the
AccentButton and the ToggleButton of WinUI: a fill that is a little lighter
than what they are on, with a faint line around it that is darker at the
bottom, or the accent for the most important one and for one that is on.
Those with only an icon look like its AppBarButton and AppBarToggleButton:
only filled under the pointer, or with the accent while they are on. The
colors, the room around the text and the corners are the theme resources
of WinUI, in Common_themeresources_any.xaml and in the files of these
buttons of microsoft-ui-xaml (controls/dev/CommonStyles). An icon has the
color of the text, like there."""

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QPushButton, QToolButton, QWidget

from godraw.icons import LookIcon
from godraw.theme import (
    OWN_TEXT_DOWN,
    is_dark,
    look_events,
    own,
    own_text_color,
    own_text_rules,
    set_font,
    written_language,
)
from godraw.theme import accent as look_accent

# The theme resources of WinUI that buttons use, as (light, dark).
TEXT_PRIMARY = QColor("#E4000000"), QColor("#FFFFFFFF")
TEXT_SECONDARY = QColor("#9E000000"), QColor("#C5FFFFFF")
TEXT_TERTIARY = QColor("#72000000"), QColor("#87FFFFFF")
TEXT_DISABLED = QColor("#5C000000"), QColor("#5DFFFFFF")
ON_ACCENT_PRIMARY = QColor("#FFFFFFFF"), QColor("#FF000000")
ON_ACCENT_SECONDARY = QColor("#B3FFFFFF"), QColor("#80000000")
ON_ACCENT_DISABLED = QColor("#FFFFFFFF"), QColor("#87FFFFFF")
ACCENT_DISABLED = QColor("#37000000"), QColor("#28FFFFFF")
FILL_DEFAULT = QColor("#B3FFFFFF"), QColor("#0FFFFFFF")
FILL_SECONDARY = QColor("#80F9F9F9"), QColor("#15FFFFFF")
FILL_TERTIARY = QColor("#4DF9F9F9"), QColor("#08FFFFFF")
FILL_DISABLED = QColor("#4DF9F9F9"), QColor("#0BFFFFFF")
STROKE_DEFAULT = QColor("#0F000000"), QColor("#12FFFFFF")
STROKE_SECONDARY = QColor("#29000000"), QColor("#18FFFFFF")
SUBTLE_SECONDARY = QColor("#09000000"), QColor("#0FFFFFFF")
SUBTLE_TERTIARY = QColor("#06000000"), QColor("#0AFFFFFF")
# ButtonPadding: left, top, right and bottom. ControlCornerRadius.
PADDING = 11, 5, 11, 6
RADIUS = 4
# The room around the text in the own look, as wide as it has always been.
OWN_PADDING = 12, 5, 12, 6
# How round a button with only an icon is in the own look, under the pointer.
OWN_ICON_RADIUS = 5
ICON_SIZE = 16
# Between the icon and the text, like in a StackPanel of buttons in WinUI.
ICON_GAP = 8
STATES = "normal", "hover", "pressed", "disabled"


def css(color: QColor) -> str:
    r, g, b, a = color.getRgb()
    return f"rgba({r},{g},{b},{a})"


def text_color(dark: bool, filled: bool, state: str) -> QColor:
    """Return the color of the text of a button in the look of Windows: on
    a plain one, or on one that is filled with an accent."""
    if filled:
        shades = ON_ACCENT_PRIMARY, ON_ACCENT_SECONDARY, ON_ACCENT_DISABLED
    else:
        shades = TEXT_PRIMARY, TEXT_SECONDARY, TEXT_DISABLED
    usual, pressed, disabled = shades
    return {"pressed": pressed, "disabled": disabled}.get(state, usual)[dark]


def windows_rules(dark: bool, filled: bool, selector: str) -> list[str]:
    """Return the rules for a button in the look of Windows: a plain one,
    whose line is darker at the bottom in the light theme and lighter at
    the top in the dark one, or the text of one that is filled with an
    accent, which has its own rules for that."""
    words = {state: css(text_color(dark, filled, state)) for state in STATES}
    if filled:
        fill = css(ACCENT_DISABLED[dark])
        return [
            f"{selector}{{color:{words['normal']}}}",
            f"{selector}:pressed{{color:{words['pressed']}}}",
            f"{selector}:disabled{{color:{words['disabled']};"
            f"background-color:{fill};border:1px solid transparent}}",
        ]
    line, edge = css(STROKE_DEFAULT[dark]), css(STROKE_SECONDARY[dark])
    side = "top" if dark else "bottom"
    return [
        f"{selector}{{color:{words['normal']};background:{css(FILL_DEFAULT[dark])};"
        f"border:1px solid {line};border-{side}:1px solid {edge}}}",
        f"{selector}:hover{{background:{css(FILL_SECONDARY[dark])}}}",
        f"{selector}:pressed{{color:{words['pressed']};"
        f"background:{css(FILL_TERTIARY[dark])};border:1px solid {line}}}",
        f"{selector}:disabled{{color:{words['disabled']};"
        f"background:{css(FILL_DISABLED[dark])};border:1px solid {line}}}",
    ]


def accent_rules(color: QColor, line: bool, selector: str) -> list[str]:
    """Return the rules for the fill of a button in an accent, which is
    lighter under the pointer and while it is pressed, like AccentFillColor
    Secondary and Tertiary of WinUI. With a line, that is in the accent too;
    the own look has none, which would show over a fill that lets through
    what is behind it."""
    r, g, b, _ = color.getRgb()
    rules = []
    for state, part in (("", 1), (":hover", 0.9), (":pressed", 0.8)):
        shade = f"rgba({r},{g},{b},{part})"
        around = shade if line else "transparent"
        rules.append(
            f"{selector}{state}{{background-color:{shade};border:1px solid {around}}}"
        )
    return rules


def subtle_rules(dark: bool, selector: str) -> list[str]:
    """Return the rules for a button with only an icon in the look of
    Windows, which is only filled under the pointer and while it is
    pressed."""
    words = {state: css(text_color(dark, False, state)) for state in STATES}
    return [
        f"{selector}{{color:{words['normal']};background:transparent;border:none}}",
        f"{selector}:hover{{background:{css(SUBTLE_SECONDARY[dark])}}}",
        f"{selector}:pressed{{color:{words['pressed']};"
        f"background:{css(SUBTLE_TERTIARY[dark])}}}",
        f"{selector}:disabled{{color:{words['disabled']};background:transparent}}",
    ]


class _Look:
    """What the buttons of the app share: they look like the look that is
    used now, in the accent of the look unless they are given one, and can
    be given rules of their own for each theme, which count more than those
    of the look. An icon is drawn in the color of the text."""

    SELECTOR = ""
    # Whether it is filled with an accent, always or while it is on.
    FILLED = False
    FILLED_ON = False

    def _start(self, icon: LookIcon | None) -> None:
        self._icon = icon
        self._accent: QColor | None = None
        self._rules = ("", "")
        set_font(self, 14)
        look_events.dark_changed.connect(self.restyle)
        look_events.style_changed.connect(self.restyle)
        look_events.fonts_changed.connect(self.restyle)
        self.restyle()

    def accent(self) -> QColor:
        """Return the accent that it is filled with, if it is: the one that
        it was given, or else that of the look."""
        if self._accent is None:
            return look_accent()
        return QColor(self._accent)

    def set_accent(self, color: QColor | None) -> None:
        """Be filled with this accent, or with that of the look if None."""
        self._accent = None if color is None else QColor(color)
        self.restyle()

    def look_icon(self) -> LookIcon | None:
        return self._icon

    def set_icon(self, icon: LookIcon | None) -> None:
        """Show this icon, or none."""
        had, self._icon = self._icon, icon
        if (had is None) != (icon is None):
            # The room for it.
            self.restyle()
        self.update()

    def set_rules(self, light: str, dark: str | None = None) -> None:
        """Give it these rules of its own, for the light and the dark theme."""
        self._rules = (light, light if dark is None else dark)
        self.restyle()

    def _look_rules(self, dark: bool) -> list[str]:
        """Return the rules of the look of now, and its shape."""
        raise NotImplementedError

    def _on_rules(self, dark: bool) -> list[str]:
        """Return the rules for while it is on, if it is filled then."""
        if not self.FILLED_ON:
            return []
        on = f"{self.SELECTOR}:checked"
        rules = windows_rules(dark, True, on)
        return rules + accent_rules(self.accent(), not own(), on)

    def restyle(self) -> None:
        """Look like the look and the theme of now."""
        dark = is_dark()
        sheet = "".join(self._look_rules(dark) + self._on_rules(dark))
        sheet += self._rules[dark]
        # Another one would make it look at everything again.
        if sheet != self.styleSheet():
            self.setStyleSheet(sheet)

    def _state(self) -> str:
        if not self.isEnabled():
            return "disabled"
        if self.isDown():
            return "pressed"
        return "hover" if self.underMouse() else "normal"

    def ink(self) -> QColor:
        """Return the color of the text and of the icon of the look in the
        state of now, without rules that it was given."""
        state, dark = self._state(), is_dark()
        filled = self.FILLED or (self.FILLED_ON and self.isChecked())
        if own():
            return own_text_color(dark, filled, state != "disabled")
        return text_color(dark, filled, state)

    def _icon_place(self) -> QRectF:
        """Return where the icon is: in the middle."""
        left, top = (self.width() - ICON_SIZE) / 2, (self.height() - ICON_SIZE) / 2
        return QRectF(left, top, ICON_SIZE, ICON_SIZE)

    def _draw_icon(self) -> None:
        if self._icon is None:
            return
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        color = self.ink()
        painter.setOpacity(color.alphaF())
        self._icon.render(painter, self._icon_place(), fill=color.name())


class Button(_Look, QPushButton):
    """A button with a text, and an icon before it if it is given one."""

    SELECTOR = "QPushButton"
    # The room around the text in each look: left, top, right and bottom.
    PADDING, OWN_PADDING = PADDING, OWN_PADDING
    # More room after the text, for what is drawn there.
    ARROW_ROOM = 0

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
        icon: LookIcon | None = None,
    ):
        QPushButton.__init__(self, text, parent)
        self._start(icon)

    def _padding(self) -> tuple[int, int, int, int]:
        """Return the room around the text: left, top, right and bottom."""
        if not own():
            left, top, right, bottom = self.PADDING
        else:
            left, top, right, bottom = self.OWN_PADDING
            # The handwriting needs to be a little lower.
            down = OWN_TEXT_DOWN.get(written_language(), 0)
            top, bottom = top + down, bottom - down
        if self._icon is not None:
            left += ICON_SIZE + ICON_GAP
        return left, top, right + self.ARROW_ROOM, bottom

    def _look_rules(self, dark: bool) -> list[str]:
        selector = self.SELECTOR
        color = self.accent() if self.FILLED else None
        left, top, right, bottom = self._padding()
        padding = f"{top}px {right}px {bottom}px {left}px"
        shape = f"border-radius:{RADIUS}px;padding:{padding};outline:none"
        rules = [f"{selector}{{{shape}}}", *windows_rules(dark, self.FILLED, selector)]
        if own():
            rules += own_text_rules(dark, color, selector)
        if color is not None:
            rules += accent_rules(color, not own(), selector)
        return rules

    def _icon_place(self) -> QRectF:
        # Before the text, which is in the middle.
        left = self._padding()[0] - ICON_SIZE - ICON_GAP
        left += (self.width() - self.minimumSizeHint().width()) // 2
        return QRectF(left, (self.height() - ICON_SIZE) / 2, ICON_SIZE, ICON_SIZE)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        self._draw_icon()


class AccentButton(Button):
    """A button in an accent: for the most important thing to do."""

    FILLED = True


class ToggleButton(Button):
    """A button that is on or off, and is in an accent while it is on."""

    FILLED_ON = True

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setCheckable(True)


class IconButton(_Look, QToolButton):
    """A button with only an icon, or a sign of the font of icons, in the
    middle."""

    SELECTOR = "QToolButton"

    def __init__(self, icon: LookIcon | None = None, parent: QWidget | None = None):
        QToolButton.__init__(self, parent)
        self._start(icon)

    def _look_rules(self, dark: bool) -> list[str]:
        radius = OWN_ICON_RADIUS if own() else RADIUS
        shape = f"border-radius:{radius}px;padding:0;outline:none"
        return [f"{self.SELECTOR}{{{shape}}}", *subtle_rules(dark, self.SELECTOR)]

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        self._draw_icon()


class ToggleIconButton(IconButton):
    """A button with only an icon that is on or off, and is in an accent
    while it is on."""

    FILLED_ON = True

    def __init__(self, icon: LookIcon | None = None, parent: QWidget | None = None):
        super().__init__(icon, parent)
        self.setCheckable(True)
