from importlib.resources import files

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from godraw.settings import STYLES

# (light, dark) pairs. The backgrounds are SolidBackgroundFillColorBase of
# WinUI, like in the apps of Windows.
BACKGROUND = QColor("#f3f3f3"), QColor("#202020")
# More transparent than this, text could not be read over any backdrop.
MIN_ALPHA = 215, 178
# The same in the own look of GoDraw, whose less important text is not as
# bright where the background is dark.
OWN_MIN_ALPHA = 215, 196
BORDER = QColor(0, 0, 0, 40), QColor(255, 255, 255, 40)
# The usual color of text.
USUAL_TEXT = QColor("black"), QColor("white")
SECONDARY_TEXT = QColor("#555555"), QColor("#eeeeee")
# TextFillColorSecondary of WinUI. Only for opaque windows.
HINT_TEXT = QColor(0, 0, 0, 0x9E), QColor(255, 255, 255, 0xC5)
# CardStrokeColorDefault of WinUI
CARD_BORDER = QColor(0, 0, 0, 0x0F), QColor(0, 0, 0, 0x19)
# SystemFillColorCritical of WinUI
ERROR_TEXT = QColor("#c42b1c"), QColor("#ff99a4")
# SystemFillColorCriticalBackground of WinUI
ERROR_BACKGROUND = QColor("#fde7e9"), QColor("#442726")
# SystemFillColorSuccess of WinUI
SUCCESS_FILL = QColor("#0f7b0f"), QColor("#6ccb5f")
# SystemFillColorSuccessBackground of WinUI
SUCCESS_BACKGROUND = QColor("#dff6dd"), QColor("#393d1b")
PROGRESS = QColor("#2f7fe0"), QColor("#60a5fa")
# What is selected or important in the own look of GoDraw. It is from the
# icon of the app, and does not follow Windows.
OWN_ACCENT = QColor("#557a60"), QColor("#a5b09a")
# Its windows, the blocks of what is in them, and its text.
OWN_BACKGROUND = QColor("#f0ede7"), QColor("#141312")
OWN_BLOCK = QColor("#fbfaf7"), QColor("#1f1d1b")
OWN_INK = QColor("#2b221b"), QColor("#f1e7da")
# Its text that is less important. Only on blocks, where it can be read
# whatever is behind the window.
OWN_SECONDARY = QColor("#6f665d"), QColor("#9a8f83")
# What failed or would be lost, and the bars that say that something
# failed or worked. Where it is dark, they are from the design. Where it is
# light, they are a little of the color of their dot in that of a block.
OWN_ERROR = QColor("#b5412f"), QColor("#e59483")
OWN_ERROR_BACKGROUND = QColor("#f3e4df"), QColor("#3a2420")
OWN_SUCCESS_BACKGROUND = QColor("#e4e8e2"), QColor("#2a3229")
# How round the corners of its blocks are.
BLOCK_RADIUS = 14
# And those of what opens over a window.
OWN_POPUP_RADIUS = 18
_style = STYLES[0]
# Whether the theme of now is dark.
_dark = False
# What draws the text of a language, if not the fonts of the others.
# Windows draws Japanese with the first one, which has the letters of
# Segoe UI. It is first, because Qt chooses only once, for as long as it
# runs, what draws the characters that the first font of a list does not
# have. The last one is for those of simplified Chinese, like in the
# names of the user, which Windows would draw with a font with serifs.
FONTS = {"ja": ["Yu Gothic UI", "Segoe UI", "Microsoft YaHei"]}
# Those of the other languages. The second draws Chinese.
_OTHER_FONTS = ["Segoe UI", "Microsoft YaHei", "PingFang SC"]
# The fonts that text is drawn with now, the one that draws most of it first.
_families = list(_OTHER_FONTS)
# The handwriting for each language in the own look of GoDraw: files of
# the app in its folder "fonts", which also says where they are from.
OWN_FONT_FILES = {
    "zh_CN": "XiguanTi-7838-Merged.otf",
    "en": "Schoolbell-Regular.ttf",
    "ja": "ZenKurenaido-Regular.ttf",
}
# The languages whose handwriting every language has: the English one
# first, so that letters and digits are written alike everywhere, and the
# one with the characters of Chinese last, which the names that the user
# gave can have in every language.
_LATIN, _CHINESE = "en", "zh_CN"
# The name of each of them that was needed so far. None, if Qt cannot
# use it.
_own_families: dict[str, str | None] = {}
# Whether the own look writes in them. Else, in the fonts of Windows.
_handwriting = True
# How much larger the handwriting of each language is written than the
# fonts of Windows, which look larger at the same size. The user chose
# these from pictures.
OWN_SCALE = {"zh_CN": 1.4, "en": 1.12, "ja": 1.1}
# That of the fonts that are used now, and the language whose handwriting
# they are, if they are one.
_scale = 1.0
_written: str | None = None


class _LookEvents(QObject):
    # After the theme changed to light or dark, or was set again, when the
    # style sheets are those of the theme.
    dark_changed = Signal()
    # After another look was chosen, when the style sheets are those of it.
    style_changed = Signal()
    # After text is drawn with other fonts or in another size.
    fonts_changed = Signal()


look_events = _LookEvents()


def is_dark() -> bool:
    """Return whether the theme of now is dark."""
    return _dark


def use_dark(dark: bool) -> None:
    """Use the dark or the light theme from now on, also in what is shown."""
    global _dark
    _dark = dark
    look_events.dark_changed.emit()


def apply_color_scheme(scheme: Qt.ColorScheme) -> None:
    use_dark(scheme == Qt.ColorScheme.Dark)


def use_style(name: str) -> None:
    """Use one of the looks from now on. What is shown already has to be
    told, to look like it."""
    global _style
    if name != _style:
        _style = name
        look_events.style_changed.emit()


def style() -> str:
    """Return the look that is used now."""
    return _style


def use_handwriting(wanted: bool) -> None:
    """Let the own look write in its handwriting from now on, or in the
    fonts of the look of Windows. The fonts have to be chosen again."""
    global _handwriting
    _handwriting = wanted


def handwriting() -> bool:
    """Return whether the own look writes in its handwriting."""
    return _handwriting


def own() -> bool:
    """Return whether the look that is used now is the own one of GoDraw."""
    return _style == "godraw"


def accent() -> QColor:
    """Return the color for what is selected or important, in the look and
    the theme of now."""
    if _style == "godraw":
        return QColor(OWN_ACCENT[is_dark()])
    # That of Windows. Qt uses the shades of WinUI: Dark1 in the light
    # theme, else Light2.
    return QApplication.palette().color(QPalette.ColorRole.Accent)


def written() -> bool:
    """Return whether the fonts that are used now are the handwriting of
    the own look."""
    return _written is not None


def written_language() -> str | None:
    """Return the language whose handwriting the fonts that are used now
    are, or None for the fonts of Windows."""
    return _written


def scaled_digits(pixels: int) -> int:
    """Return the size at which the fonts that are used now write a time,
    which has this size in the fonts of Windows. Its digits are in the
    English handwriting in every language, so it is as large in all."""
    return round(pixels * OWN_SCALE[_LATIN]) if written() else pixels


def scaled(pixels: int) -> int:
    """Return the size at which the fonts that are used now write what has
    this size in the fonts of Windows."""
    return round(pixels * _scale)


def used_families() -> list[str]:
    """Return the fonts that text is drawn with now."""
    return list(_families)


def make_font(size: int = 14, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Return a font of the fonts that are used now, for text that has this
    size in pixels in the fonts of Windows."""
    font = QFont()
    font.setFamilies(_families)
    font.setPixelSize(scaled(size))
    font.setWeight(weight)
    return font


def set_font(widget: QWidget, size: int = 14, weight: QFont.Weight = QFont.Weight.Normal) -> None:
    """Let a widget write in the fonts that are used now, at this size."""
    widget.setFont(make_font(size, weight))


def _own_family(language: str) -> str | None:
    """Return the name of the handwriting for a language. Qt gets its file
    the first time."""
    if language not in _own_families:
        try:
            data = (files("godraw") / "fonts" / OWN_FONT_FILES[language]).read_bytes()
        except OSError:
            names = []
        else:
            # Windows and Qt name the same font differently. Qt has no names
            # for what it could not load.
            loaded = QFontDatabase.addApplicationFontFromData(data)
            names = QFontDatabase.applicationFontFamilies(loaded)
        _own_families[language] = names[0] if names else None
    return _own_families[language]


def font_families(language: str) -> list[str]:
    """Return the fonts for a language in the look that is used now, the
    one that draws most of the text first."""
    usual = FONTS.get(language, _OTHER_FONTS)
    if not (own() and _handwriting):
        return usual
    # The usual ones draw what the handwriting does not have.
    languages = dict.fromkeys((_LATIN, language, _CHINESE))
    written = [_own_family(name) for name in languages]
    return [*filter(None, written), *usual]


def use_fonts(language: str) -> None:
    """Draw text with the fonts for a language in the look that is used
    now, and in their size, also the text that widgets already show. The
    fonts for other things stay."""
    global _families, _scale, _written
    old, new = used_families(), font_families(language)
    _written = language if own() and _handwriting else None
    was, _scale = _scale, OWN_SCALE.get(language, 1.0) if _written else 1.0
    if new == old and _scale == was:
        return
    _families = list(new)
    for widget in QApplication.allWidgets():
        font = widget.font()
        # Not what only follows the font around it: the font of a widget
        # also says what it follows, and setting that would end it.
        given = widget.testAttribute(Qt.WidgetAttribute.WA_SetFont)
        if given and font.families() == old:
            font.setFamilies(new)
            if font.pixelSize() > 0:
                # In the size that it has in the fonts of Windows, first.
                font.setPixelSize(scaled(round(font.pixelSize() / was)))
            widget.setFont(font)
    look_events.fonts_changed.emit()


def _faded(color: QColor, dark: bool, transparency: int) -> QColor:
    color = QColor(color)
    least = (OWN_MIN_ALPHA if own() else MIN_ALPHA)[dark]
    color.setAlpha(255 - round((255 - least) * transparency / 100))
    return color


def background(dark: bool, transparency: int) -> QColor:
    """Return the background of the look for a transparency from 0 to 100."""
    return _faded((OWN_BACKGROUND if own() else BACKGROUND)[dark], dark, transparency)


def block(dark: bool, transparency: int) -> QColor:
    """Return the color of a block of the own look, which is as transparent
    as the background that it is on."""
    return _faded(OWN_BLOCK[dark], dark, transparency)


def ink(dark: bool, percent: int) -> QColor:
    """Return the color of the text of the own look, of which this many
    parts of 100 cover what is below it."""
    color = QColor(OWN_INK[dark])
    color.setAlpha(round(255 * percent / 100))
    return color


def text_colors() -> tuple[QColor, QColor]:
    """Return the colors of the text of the look, where the background is
    light and where it is dark."""
    if own():
        return QColor(OWN_INK[0]), QColor(OWN_INK[1])
    return QColor("black"), QColor("white")


# Colors of text in the look of Windows, and those of the own look for them.
_OWN_TEXT = (
    (USUAL_TEXT, OWN_INK),
    (HINT_TEXT, OWN_SECONDARY),
    (ERROR_TEXT, OWN_ERROR),
)


def text_color(colors: tuple[QColor, QColor], dark: bool) -> QColor:
    """Return the color that text of these colors in the look of Windows has
    in the look that is used now. The usual color of text, that of a hint
    and that of what is wrong have others in the own look."""
    color = colors[dark]
    if own():
        for given, instead in _OWN_TEXT:
            if color.rgba() == given[dark].rgba():
                return QColor(instead[dark])
    return QColor(color)


def secondary_colors() -> tuple[QColor, QColor]:
    """Return the same for text that is less important."""
    light, dark = OWN_SECONDARY if own() else SECONDARY_TEXT
    return QColor(light), QColor(dark)


def hint_color(dark: bool) -> QColor:
    """Return the color of a hint in the look that is used now, for what
    draws its text itself."""
    return QColor((OWN_SECONDARY if own() else HINT_TEXT)[dark])


def on_accent(dark: bool) -> QColor:
    """Return the color of text on the accent of the own look."""
    return QColor(OWN_INK[0]) if dark else QColor("white")


def own_button_style(dark: bool, accent: QColor, radius: int, kind: str) -> str:
    """Return the style sheet of a button of the own look: a shape without a
    line around it, with corners this round.

    An "accent" button is in the accent. A "plain" one is a little darker or
    lighter than what it is on. A "clear" one is only that while the mouse is
    over it, and in the accent while it is checked."""

    def css(color: QColor) -> str:
        r, g, b, a = color.getRgb()
        return f"rgba({r},{g},{b},{a})"

    def part(percent: int) -> str:
        color = QColor(accent)
        color.setAlpha(round(255 * percent / 100))
        return css(color)

    def rule(state: str, background: str, color: QColor) -> str:
        # The line is named in every state, like in the rules of the library.
        return (
            f"QAbstractButton{state}{{background:{background};color:{css(color)};"
            f"border:none;border-radius:{radius}px}}"
        )

    text = ink(dark, 100)
    in_accent = [
        (":hover", part(90), on_accent(dark)),
        (":pressed", part(80), on_accent(dark)),
    ]
    if kind == "accent":
        states = [("", part(100), on_accent(dark)), *in_accent]
    else:
        shades = (6, 10, 14) if kind == "plain" else (0, 6, 10)
        names = ("", ":hover", ":pressed")
        states = [
            (name, css(ink(dark, shade)), text)
            for name, shade in zip(names, shades, strict=True)
        ]
        if kind == "clear":
            states.append((":checked", part(100), on_accent(dark)))
            states += [(f":checked{name}", *rest) for name, *rest in in_accent]
    return "".join(rule(*state) for state in states)


# How round the corners of a field are.
OWN_FIELD_RADIUS = 10


def _css(color: QColor, percent: int = 100) -> str:
    r, g, b, _ = color.getRgb()
    return f"rgba({r},{g},{b},{round(255 * percent / 100)})"


# How far the text of a button is moved down in the handwriting. All its
# lines are as high as those of the English font, whose letters go further
# down, so that the characters of Chinese were too near to the top.
OWN_TEXT_DOWN = {"zh_CN": 2, "en": 1}


def own_button_radius() -> int:
    """Return how round the corners of a button with a text are in the own
    look, whose ends are half circles."""
    # How high such a button is: its text, 11 around that, and the line. Qt
    # would draw corners that are more round than half of that as if they
    # were not round at all.
    return (QFontMetrics(make_font()).height() + 13) // 2


def own_text_color(dark: bool, filled: bool, enabled: bool = True) -> QColor:
    """Return the color of the text of a button in the own look: that of
    text, or of text on the accent if it is filled with it, and a faint one
    while it cannot be used."""
    if not enabled:
        faint = QColor(OWN_INK[dark])
        faint.setAlpha(round(255 * 36 / 100))
        return faint
    return on_accent(dark) if filled else QColor(OWN_INK[dark])


def own_text_rules(dark: bool, color: QColor | None, selector: str) -> list[str]:
    """Return the rules for a button with a text in the own look: a shape
    without a line around it, whose ends are half circles. The line stays
    as wide, without a color, so that a button is as large as in the look
    of Windows. A plain one is a little darker or lighter than what it is
    on; one in an accent does the most important thing."""
    text, css = OWN_INK[dark], _css

    def lettering(enabled: bool) -> str:
        r, g, b, a = own_text_color(dark, color is not None, enabled).getRgb()
        return f"rgba({r},{g},{b},{a})"

    faint = lettering(False)
    if color is None:
        states = [
            (state, css(text, shade), lettering(True))
            for state, shade in (("", 6), (":hover", 10), (":pressed", 14))
        ]
        states.append((":disabled", css(text, 4), faint))
    else:
        on = lettering(True)
        states = [
            (state, css(color, part), on)
            for state, part in (("", 100), (":hover", 90), (":pressed", 80))
        ]
        states.append((":disabled", css(text, 10), faint))
    radius = own_button_radius()
    return [
        f"{selector}{state}{{color:{written};background:{background};"
        f"border:1px solid transparent;border-radius:{radius}px}}"
        for state, background, written in states
    ]


# How far the capsule of what is chosen ends before the one that it is in.
OWN_SEGMENT_ROOM = 3


def own_segments_style(dark: bool) -> str:
    """Return the rules for Segments in the own look: a capsule without a
    line around it. What is chosen is on a smaller capsule, which Segments
    draws itself, and the others get one while the pointer is over them."""
    # How high a segment is: its text, and 6 above and below. Qt would draw
    # corners that are more round than half of the height as if they were
    # not round at all.
    high = QFontMetrics(make_font()).height() + 12
    room = OWN_SEGMENT_ROOM
    text, quiet = OWN_INK[dark], OWN_SECONDARY[dark]
    chosen = 'SegmentItem[chosen="true"]'
    return (
        f"Segments{{background:{_css(text, 6)};"
        f"border:none;border-radius:{high // 2}px}}"
        f"SegmentItem{{border:none;padding:0;color:{_css(quiet)};margin:{room}px;"
        f"border-radius:{(high - 2 * room) // 2}px;background:transparent}}"
        f"SegmentItem:hover{{background:{_css(text, 6)}}}"
        f"SegmentItem:pressed{{background:{_css(text, 10)}}}"
        # After those, which it counts as much as: also under the pointer
        # and while it is pressed.
        f"{chosen}{{color:{_css(text)};background:transparent}}"
    )


# How round the corners of a menu are, and those of the shape behind one
# of its items.
OWN_MENU_RADIUS = 12
OWN_MENU_ITEM_RADIUS = 8


# The colors of a button at the top of a window: of its lines, usually, under
# the pointer and while it is pressed, and of what is behind them under the
# pointer and while it is pressed. Usually, nothing is behind them.
WindowButtonColors = tuple[QColor, QColor, QColor, QColor, QColor]
# In the look of Windows, the red behind the cross of the button that closes
# a window, under the pointer and while it is pressed.
CLOSE_RED = QColor("#e81123"), QColor("#f1707a")


def window_button_colors(dark: bool) -> tuple[WindowButtonColors, WindowButtonColors]:
    """Return the colors of the buttons at the top of a window in the look
    of now: of the ones that minimize and maximize it, and of the one that
    closes it.

    In the look of Windows, their lines are black or white, with a tenth of
    that color behind them under the pointer and a fifth while pressed, like
    the frameless window has them. In the own look, they have the color of
    its ink, on a little of it. The one that closes the window is red under
    the pointer, in the red of the look in the own one."""
    if own():
        text, red = QColor(OWN_INK[dark]), QColor(OWN_ERROR[dark])
        on_red, fainter = on_accent(dark), QColor(red)
        fainter.setAlphaF(0.8)
        lines = text, text, text, ink(dark, 6), ink(dark, 10)
        return lines, (text, on_red, on_red, red, fainter)
    text = QColor("white" if dark else "black")
    hovered, pressed = QColor(text), QColor(text)
    hovered.setAlpha(26)
    pressed.setAlpha(51)
    white = QColor("white")
    return (text, text, text, hovered, pressed), (text, white, white, *CLOSE_RED)


def outline(dark: bool) -> QColor:
    """Return the color of the line around a window of the look."""
    return ink(dark, 12) if own() else QColor(BORDER[dark])


def page_layout(page: QWidget) -> QVBoxLayout:
    """Return the layout of a page with one column, like in Windows Settings."""
    column = QWidget()
    # The guidelines for app settings recommend 1000 to 1100.
    column.setMaximumWidth(1000)
    outer = QHBoxLayout(page)
    # The margin for content in a NavigationView. Less at the top, which is
    # below the row of the buttons of the window.
    outer.setContentsMargins(24, 8, 24, 24)
    outer.addWidget(column)
    layout = QVBoxLayout(column)
    layout.setContentsMargins(0, 0, 0, 0)
    return layout
