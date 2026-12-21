"""The fields for a line of text, and those with buttons for more and less:
in the look of Windows like the TextBox and the NumberBox of WinUI, in the
own look like they have always been."""

import pytest
from PySide6.QtCore import QDate, QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTime
from PySide6.QtGui import QColor, QFont, QHoverEvent, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QStyle,
    QStyleFactory,
    QStyleOptionFrame,
    QWidget,
)

from godraw.buttons import (
    FILL_DEFAULT,
    FILL_DISABLED,
    FILL_SECONDARY,
    STROKE_DEFAULT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from godraw import fields
from godraw.fields import OWN_HEIGHT, TextField
from godraw.icons import WINDOWS_GLYPHS
from godraw.record_editor import DateField, TimeField
from godraw.scrolling import ScrollArea
from godraw.theme import (
    OWN_ACCENT,
    OWN_ERROR,
    accent,
    block,
    ink,
    look_events,
    make_font,
    on_accent,
    use_dark,
    use_style,
)
from godraw.timing_page import MinutesBox
from test_own_buttons import looks, on_block  # noqa: F401
from test_own_look import near, over, seen

# The theme resources of WinUI, as (light, dark), written here again so that
# a wrong number in the code is noticed: ControlFillColorInputActive,
# ControlStrongStrokeColorDefault, TemporaryTextFillColorDisabled,
# SystemFillColorCritical and TextOnAccentFillColorPrimary.
FILL_FOCUS = QColor("#FFFFFFFF"), QColor("#B31E1E1E")
LINE_BOTTOM = QColor("#72000000"), QColor("#8BFFFFFF")
TEXT_DISABLED = QColor("#5C010101"), QColor("#5DFEFEFE")
CRITICAL = QColor("#C42B1C"), QColor("#FF99A4")
ON_ACCENT = QColor("#FFFFFFFF"), QColor("#FF000000")
# For the buttons in a field, those of a NumberBox, which are those of the
# buttons in a TextBox: SubtleFillColorSecondary and SubtleFillColorTertiary
# under them, and the glyph in TextFillColorSecondary, TextFillColorTertiary
# while it is pressed, and TextFillColorDisabled, that of a RepeatButton.
SUBTLE_SECONDARY = QColor("#09000000"), QColor("#0FFFFFFF")
SUBTLE_TERTIARY = QColor("#06000000"), QColor("#0AFFFFFF")
GLYPH = QColor("#9E000000"), QColor("#C5FFFFFF")
GLYPH_PRESSED = QColor("#72000000"), QColor("#87FFFFFF")
GLYPH_DISABLED = QColor("#5C000000"), QColor("#5DFFFFFF")


def number():
    box = MinutesBox("Minutes", range(1, 1000))
    box.setValue(120)
    return box


def day():
    field = DateField()
    field.setDate(QDate(2026, 12, 17))
    return field


def time():
    field = TimeField()
    field.setTime(QTime(9, 30))
    return field


def text():
    field = TextField()
    field.setText("Text 123")
    field.setCursorPosition(0)
    field.setFixedWidth(160)
    return field


KINDS = {"text": text, "number": number, "day": day, "time": time}
SPINS = ["number", "day", "time"]

# The fill of each state in the look of Windows. The focus counts more
# than the pointer.
FILLS = {
    "normal": FILL_DEFAULT,
    "hover": FILL_SECONDARY,
    "focus": FILL_FOCUS,
    "hover+focus": FILL_FOCUS,
    "disabled": FILL_DISABLED,
}
STATES = list(FILLS)


@pytest.fixture
def shown(looks, on_block):
    """Show a field with a text on what a block has, in a look and a theme."""

    def show(look, dark, kind="text"):
        looks(look)
        use_dark(dark)
        field = KINDS[kind]()
        return field, on_block(field, dark)

    yield show
    use_dark(False)


def settle():
    for _ in range(3):
        QApplication.processEvents()


def point_at(widget, inside=True):
    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, inside)
    kind = QEvent.Type.HoverEnter if inside else QEvent.Type.HoverLeave
    middle = QPointF(widget.rect().center())
    away = QPointF(-1, -1)
    spot, before = (middle, away) if inside else (away, middle)
    QApplication.sendEvent(widget, QHoverEvent(kind, spot, widget.mapToGlobal(spot), before))


def give_focus(field, holder):
    holder.activateWindow()
    field.setFocus()
    settle()
    assert field.hasFocus()


def into(field, holder, state):
    if "focus" in state:
        give_focus(field, holder)
    else:
        # A window that is shown gives the focus to its first field.
        field.clearFocus()
    if "hover" in state:
        point_at(field)
    if state == "disabled":
        field.setEnabled(False)


def picture(field, holder):
    settle()
    return seen(holder, field)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("state", STATES)
def test_field_of_the_look_of_windows_has_the_fill_of_winui(dark, shown, state, kind):
    field, holder = shown("windows", dark, kind)
    into(field, holder, state)
    image = picture(field, holder)
    # Where there is no text.
    spot = field.width() - 10, field.height() // 2
    assert near(image.pixelColor(*spot), over(FILLS[state][dark], block(dark, 0)), 1)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("state", [*STATES, "error"])
def test_line_of_a_field_of_the_look_of_windows_is_darker_at_the_bottom(dark, shown, state, kind):
    field, holder = shown("windows", dark, kind)
    if state == "error":
        field.setError(True)
        give_focus(field, holder)
    else:
        into(field, holder, state)
    behind = block(dark, 0)
    inside = over({**FILLS, "error": FILL_FOCUS}[state][dark], behind)
    line = over(STROKE_DEFAULT[dark], behind)
    bottom = {
        "normal": over(LINE_BOTTOM[dark], behind),
        "hover": over(LINE_BOTTOM[dark], behind),
        "focus": accent(),
        "hover+focus": accent(),
        "error": CRITICAL[dark],
        "disabled": line,
    }[state]
    image = picture(field, holder)
    middle, high, wide = field.width() // 2, field.height(), field.width()
    # Faint at the top and at the sides.
    assert near(image.pixelColor(middle, 0), line, 1)
    assert near(image.pixelColor(0, high // 2), line, 1)
    assert near(image.pixelColor(wide - 1, high // 2), line, 1)
    assert near(image.pixelColor(1, high // 2), inside, 1)
    # At the bottom two wide while it has the focus, one otherwise.
    thick = 2 if "focus" in state or state == "error" else 1
    for y in range(high - thick, high):
        assert near(image.pixelColor(middle, y), bottom, 1), y
    assert near(image.pixelColor(middle, high - thick - 1), inside, 1)


def test_corners_of_a_field_of_the_own_look_are_as_round_as_they_have_always_been(shown):
    field, holder = shown("godraw", False)
    field.clearFocus()
    image = picture(field, holder)
    # Measured in its pictures from before.
    corner = [[image.pixelColor(x, y).name() for x in range(2, 5)] for y in range(2, 4)]
    assert corner == [["#fbfaf7", "#faf9f6", "#f2f0ed"], ["#faf9f6", "#f1f0ed", "#efedea"]]


def test_line_of_a_field_of_the_look_of_windows_is_as_wide_at_the_corners(shown):
    field, holder = shown("windows", False)
    field.clearFocus()
    image = picture(field, holder)
    # The inside of the line is round by 1 less than its outside: measured
    # in its picture, which differs where the inside is as round.
    right = field.width() - 1
    left = [[image.pixelColor(x, y).name() for x in range(1, 4)] for y in range(1, 4)]
    mirrored = [[image.pixelColor(right - x, y).name() for x in range(1, 4)] for y in range(1, 4)]
    assert left == mirrored == [
        ["#eeedea", "#f4f3f1", "#fbfaf9"],
        ["#f4f3f1", "#fefefd", "#fefefd"],
        ["#fbfaf9", "#fefefd", "#fefefd"],
    ]


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_selected_text_can_be_read(dark, shown, look):
    field, holder = shown(look, dark)
    give_focus(field, holder)
    field.selectAll()
    palette = field.palette()
    back = palette.color(QPalette.ColorRole.Highlight)
    front = palette.color(QPalette.ColorRole.HighlightedText)
    # The accent of Windows is chosen by the user; that of Qt is here.
    assert contrast(front, back) >= 3
    if look == "windows":
        # Black on the light accent of the dark theme, white on the dark one.
        assert front == ON_ACCENT[dark]
    # It is drawn in them.
    image = picture(field, holder)
    points = [(x, y) for x in range(image.width()) for y in range(image.height())]
    assert sum(near(image.pixelColor(x, y), back, 1) for x, y in points) > 100
    assert sum(near(image.pixelColor(x, y), front, 1) for x, y in points) > 10


def luminance(color):
    def part(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (part(value) for value in color.getRgb()[:3])
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(color, other):
    light, dark = sorted((luminance(color), luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_corners_of_a_field_of_the_look_of_windows_are_round(shown):
    field, holder = shown("windows", False)
    field.clearFocus()
    image = picture(field, holder)
    behind = block(False, 0)
    assert near(image.pixelColor(0, 0), behind, 1)
    assert not near(image.pixelColor(2, 2), behind, 1)
    assert near(image.pixelColor(4, 0), over(STROKE_DEFAULT[0], behind), 1)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_text_of_a_field_has_the_colors_of_the_look(dark, shown, look, kind):
    field, _ = shown(look, dark, kind)
    if look == "windows":
        text, faint, hint = TEXT_PRIMARY[dark], TEXT_DISABLED[dark], TEXT_SECONDARY[dark]
        selected, on_selected = accent(), ON_ACCENT[dark]
    else:
        text, faint, hint = ink(dark, 100), ink(dark, 36), ink(dark, 50)
        selected, on_selected = QColor(OWN_ACCENT[dark]), on_accent(dark)
    # That of the field for the text in a field with buttons.
    inside = field if kind == "text" else field.lineEdit()
    palette = inside.palette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        assert palette.color(group, QPalette.ColorRole.Text) == text
        assert palette.color(group, QPalette.ColorRole.Highlight) == selected
        assert palette.color(group, QPalette.ColorRole.HighlightedText) == on_selected
    assert palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text) == faint
    assert palette.color(QPalette.ColorRole.PlaceholderText) == hint
    # Nothing is drawn behind the text but the box.
    assert palette.color(QPalette.ColorRole.Base).alpha() == 0


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_hint_of_an_empty_field_can_be_seen(dark, shown, look):
    field, holder = shown(look, dark)
    field.clear()
    field.setPlaceholderText("Name")
    hinted = picture(field, holder)
    field.setPlaceholderText("")
    assert picture(field, holder) != hinted


@pytest.mark.parametrize("kind", KINDS)
def test_field_takes_the_theme_when_it_changes(shown, kind):
    field, holder = shown("windows", False, kind)
    # Like on the pages, which have style sheets. Then Qt gives the field
    # for the text in a field with buttons a palette of its own.
    holder.setStyleSheet("QLabel{margin:0}")
    inside = field if kind == "text" else field.lineEdit()
    light = picture(field, holder)
    use_dark(True)
    assert inside.palette().color(QPalette.ColorRole.Text) == TEXT_PRIMARY[1]
    use_dark(False)
    assert inside.palette().color(QPalette.ColorRole.Text) == TEXT_PRIMARY[0]
    assert picture(field, holder) == light


def test_field_takes_the_look_when_it_changes(shown):
    field, _ = shown("windows", False)
    use_style("godraw")
    assert field.palette().color(QPalette.ColorRole.Text) == ink(False, 100)
    assert field.textMargins().left() == 11
    use_style("windows")
    assert field.palette().color(QPalette.ColorRole.Text) == TEXT_PRIMARY[0]
    assert field.textMargins().left() == 9


@pytest.mark.parametrize("kind", KINDS)
def test_field_takes_the_fonts_when_they_change(shown, kind):
    field, _ = shown("godraw", False, kind)
    field.setFont(QFont("Arial", 30))
    look_events.fonts_changed.emit()
    assert field.font() == make_font(14)
    if kind != "text":
        assert field.lineEdit().font() == make_font(14)


def test_fill_of_the_own_look_is_darker_under_the_pointer_also_with_the_focus(shown):
    field, holder = shown("godraw", False)
    field.clearFocus()
    behind = block(False, 0)

    def fill():
        image = picture(field, holder)
        return image.pixelColor(field.width() - 30, field.height() // 2)

    assert near(fill(), over(ink(False, 6), behind), 1)
    # Else it is not told when the pointer comes and goes.
    assert field.testAttribute(Qt.WidgetAttribute.WA_Hover)
    point_at(field)
    assert near(fill(), over(ink(False, 10), behind), 1)
    give_focus(field, holder)
    assert near(fill(), over(ink(False, 10), behind), 1)
    point_at(field, False)
    assert near(fill(), over(ink(False, 6), behind), 1)
    field.clearFocus()
    field.setEnabled(False)
    assert near(fill(), over(ink(False, 4), behind), 1)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_line_that_shows_the_focus_is_red_while_the_text_can_not_be_saved(
    dark, shown, look, kind
):
    field, holder = shown(look, dark, kind)
    red = QColor((OWN_ERROR if look == "godraw" else CRITICAL)[dark])
    assert not field.isError()
    assert field.focusedBorderColor() == accent()
    give_focus(field, holder)
    # Where the line is in both looks: the middle of the bottom.
    spot = field.width() // 2, field.height() - 1
    calm = picture(field, holder).pixelColor(*spot)
    field.setError(True)
    assert field.isError()
    assert field.focusedBorderColor() == red
    # It is drawn again by itself.
    assert near(picture(field, holder).pixelColor(*spot), red, 2)
    field.setError(False)
    assert picture(field, holder).pixelColor(*spot) == calm


class Paints(QObject):
    """Counts how often a widget is drawn."""

    def __init__(self, widget):
        super().__init__()
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        self.count += event.type() == QEvent.Type.Paint
        return False


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_field_is_drawn_again_when_the_pointer_comes_and_goes_and_for_an_error(shown, look):
    field, _ = shown(look, False)
    field.clearFocus()
    settle()
    paints = Paints(field)
    for change in (point_at, lambda field: point_at(field, False), lambda field: field.setError(True)):
        paints.count = 0
        change(field)
        settle()
        assert paints.count >= 1
    # Not when nothing changed.
    paints.count = 0
    field.setError(True)
    settle()
    assert paints.count == 0


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_field_is_as_high_as_it_has_always_been(shown, look, kind):
    field, _ = shown(look, False, kind)
    assert OWN_HEIGHT == 33
    assert field.sizeHint().height() == field.minimumSizeHint().height() == 33
    assert field.height() == 33


@pytest.mark.parametrize(("look", "left", "right"), [("windows", 11, 7), ("godraw", 13, 13)])
def test_text_has_the_room_beside_it_of_the_look(shown, look, left, right):
    field, _ = shown(look, False)
    # With what QLineEdit leaves itself.
    margins = field.textMargins()
    assert (margins.left() + 2, margins.right() + 2) == (left, right)
    assert (margins.top(), margins.bottom()) == (0, 0)


@pytest.mark.parametrize(("look", "left"), [("windows", 11), ("godraw", 13)])
def test_text_begins_there_in_any_style_of_qt(app, looks, look, left):
    """Also in the style of Windows 11 of the app, which leaves room on both
    sides of the text itself, and in an area that scrolls, as on the pages."""
    looks(look)
    area = ScrollArea()
    content = QWidget()
    field = TextField(content)
    field.setText("Text")
    field.setGeometry(0, 0, 200, 33)
    area.setWidget(content)
    found = {}
    styles = {name: QStyleFactory.create(name) for name in ("Fusion", "windows11")}
    for name, style in styles.items():
        field.setStyle(style)
        option = QStyleOptionFrame()
        field.initStyleOption(option)
        inside = style.subElementRect(QStyle.SubElement.SE_LineEditContents, option, field)
        margins = field.textMargins()
        # With what QLineEdit leaves itself.
        assert inside.left() + margins.left() + 2 == left, name
        field.setCursorPosition(0)
        found[name] = (field.cursorRect(), field.sizeHint(), field.minimumSizeHint())
    assert found["Fusion"] == found["windows11"]
    assert inside.left() > 0
    field.setStyle(None)
    area.deleteLater()


# Where the parts of a field with buttons have always been, measured in the
# app with the style of Windows 11 of Qt: how wide it is, its field for the
# text, and its buttons. Here its text is measured a little wider than on
# the screen, where the fields are 140, 189 and 151 wide, as they were.
PLACES = {
    "number": (142, QRect(11, 1, 60, 31), QRect(71, 5, 31, 23), QRect(107, 5, 31, 23)),
    "day": (192, QRect(11, 1, 110, 31), QRect(121, 5, 31, 23), QRect(157, 5, 31, 23)),
    "time": (153, QRect(11, 1, 71, 31), QRect(82, 5, 31, 23), QRect(118, 5, 31, 23)),
}


@pytest.mark.parametrize("kind", SPINS)
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_parts_of_a_field_with_buttons_are_where_they_have_always_been(shown, look, kind):
    field, _ = shown(look, False, kind)
    wide, edit, up, down = PLACES[kind]
    assert field.sizeHint().width() == field.minimumSizeHint().width() == wide
    assert field.width() == wide
    assert field.lineEdit().geometry() == edit
    assert (field.upButton.geometry(), field.downButton.geometry()) == (up, down)


@pytest.mark.parametrize(("kind", "wide"), [("number", 147), ("day", 200), ("time", 163)])
def test_field_with_buttons_is_as_wide_as_its_text_needs(looks, on_block, kind, wide):
    # In the handwriting for Chinese, which is larger.
    looks("godraw", "zh_CN", True)
    field = KINDS[kind]()
    on_block(field, False)
    assert field.sizeHint().width() == wide


@pytest.mark.parametrize("kind", SPINS)
def test_parts_of_a_field_with_buttons_stay_at_their_places(shown, kind):
    field, _ = shown("windows", False, kind)
    field.setFixedWidth(200)
    settle()
    assert field.lineEdit().geometry() == QRect(11, 1, 200 - 82, 31)
    assert field.upButton.geometry() == QRect(200 - 71, 5, 31, 23)
    assert field.downButton.geometry() == QRect(200 - 35, 5, 31, 23)
    # Qt places the field for the text again, where its own buttons would be.
    field.lineEdit().setGeometry(0, 0, 10, 10)
    assert field.lineEdit().geometry() == QRect(11, 1, 200 - 82, 31)
    field.lineEdit().move(3, 3)
    assert field.lineEdit().geometry() == QRect(11, 1, 200 - 82, 31)
    field.lineEdit().resize(10, 10)
    assert field.lineEdit().geometry() == QRect(11, 1, 200 - 82, 31)


@pytest.mark.parametrize("kind", SPINS)
def test_only_the_buttons_give_more_and_less(shown, kind):
    field, _ = shown("windows", False, kind)
    before = field.text()
    # Beside the buttons, where those of Qt would be.
    for x in (field.width() - 2, field.downButton.x() - 2, field.upButton.x() - 2):
        for y in (2, field.height() // 2, field.height() - 2):
            no = Qt.KeyboardModifier.NoModifier
            QTest.mouseClick(field, Qt.MouseButton.LeftButton, no, QPoint(x, y))
    assert field.text() == before


@pytest.mark.parametrize("kind", SPINS)
def test_buttons_give_more_and_less_and_the_focus_to_their_field(shown, kind):
    field, holder = shown("windows", False, kind)
    other = QWidget(holder)
    other.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    other.show()
    give_focus(other, holder)
    before = field.text()
    QTest.mouseClick(field.upButton, Qt.MouseButton.LeftButton)
    more = field.text()
    assert more != before
    QTest.mouseClick(field.downButton, Qt.MouseButton.LeftButton)
    assert field.text() == before
    QTest.mouseClick(field.downButton, Qt.MouseButton.LeftButton)
    assert field.text() not in (before, more)
    # Like the fields have always done: the click goes to the field, as the
    # buttons do not take the focus.
    assert field.hasFocus() and not other.hasFocus()
    assert not field.upButton.hasFocus() and not field.downButton.hasFocus()
    if kind == "number":
        assert field.value() == 119


def arrow_box(image, button, fill):
    """Where the arrow of a button is in a picture of its field."""
    place = button.geometry()
    points = [
        (x, y)
        for x in range(place.width())
        for y in range(place.height())
        if abs(image.pixelColor(place.x() + x, place.y() + y).lightness() - fill.lightness()) > 25
    ]
    xs, ys = [point[0] for point in points], [point[1] for point in points]
    return min(xs), min(ys), max(xs), max(ys)


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_arrows_are_as_large_as_they_have_always_been(dark, shown, look):
    field, holder = shown(look, dark, "number")
    field.clearFocus()
    fill = over(FILLS["normal"][dark] if look == "windows" else ink(dark, 6), block(dark, 0))
    image = picture(field, holder)
    for button in (field.upButton, field.downButton):
        left, top, right, bottom = arrow_box(image, button, fill)
        # 11 or 12 wide, as far as it is seen, and 6 high, at the same
        # height on both buttons.
        assert (top, bottom) == (9, 14), button.up
        assert left == 10 and right in (20, 21), button.up
        # Pointing up or down: its tip is a short row in the middle, its
        # ends a long one.
        rows = [arrow_row(image, button, fill, y) for y in (top, bottom)]
        tip, ends = rows if button.up else rows[::-1]
        assert tip[1] - tip[0] < 6 < ends[1] - ends[0], button.up


def arrow_row(image, button, fill, y):
    """The first and last point of the arrow of a button in one of its rows."""
    place = button.geometry()
    xs = [
        x
        for x in range(place.width())
        if abs(image.pixelColor(place.x() + x, place.y() + y).lightness() - fill.lightness()) > 25
    ]
    return min(xs), max(xs)


class Drawn:
    """What the buttons draw their arrows with, instead of drawing them."""

    def __init__(self, monkeypatch):
        self.calls = []
        test = self

        class Icon:
            def __init__(self, name):
                self.name = name

            def render(self, painter, rect, **attributes):
                test.calls.append((self.name, QColor(attributes["fill"]), QRectF(rect)))

        def glyph(name, color, painter, rect):
            self.calls.append((name, QColor(color), QRectF(rect)))

        monkeypatch.setattr(fields, "LookIcon", Icon)
        monkeypatch.setattr(fields, "draw_windows_icon", glyph)

    def of(self, button):
        self.calls.clear()
        button.grab()
        (call,) = self.calls
        return call


def test_glyphs_of_the_buttons_in_the_look_of_windows(dark, shown, monkeypatch):
    field, _ = shown("windows", dark, "number")
    drawn = Drawn(monkeypatch)
    for button, name in ((field.upButton, "CHEVRON_UP"), (field.downButton, "CHEVRON_DOWN")):
        glyph, color, rect = drawn.of(button)
        assert glyph == name
        assert color == GLYPH[dark]
        # The FontSize of the NumberBox, in the middle of the button.
        assert rect.size().toSize().width() == rect.height() == 14
        assert rect.center() == QRectF(button.rect()).center()
        button.setDown(True)
        assert drawn.of(button)[1] == GLYPH_PRESSED[dark]
        button.setDown(False)
    field.setEnabled(False)
    assert drawn.of(field.upButton)[1] == GLYPH_DISABLED[dark]
    # The glyphs of the buttons of a NumberBox.
    assert WINDOWS_GLYPHS["CHEVRON_UP"] == 0xE70E
    assert WINDOWS_GLYPHS["CHEVRON_DOWN"] == 0xE70D


def test_arrows_of_the_buttons_in_the_own_look(dark, shown, monkeypatch):
    field, _ = shown("godraw", dark, "number")
    drawn = Drawn(monkeypatch)
    for button in (field.upButton, field.downButton):
        name, color, rect = drawn.of(button)
        assert name == "CHEVRON_DOWN_MED"
        assert color == ink(dark, 100)
        assert rect.width() == rect.height() == 16
        assert rect.center() == QRectF(button.rect()).center()
        button.setDown(True)
        assert drawn.of(button)[1] == ink(dark, 100)
        button.setDown(False)
    field.setEnabled(False)
    assert drawn.of(field.downButton)[1] == ink(dark, 36)


@pytest.mark.parametrize("kind", SPINS)
def test_buttons_of_the_look_of_windows_answer_the_mouse(dark, shown, kind):
    field, holder = shown("windows", dark, kind)
    field.clearFocus()
    behind = over(FILLS["hover"][dark], block(dark, 0))
    for button in (field.upButton, field.downButton):
        place = button.geometry()

        def at(x, y):
            return picture(field, holder).pixelColor(place.x() + x, place.y() + y)

        point_at(field)
        middle = place.width() // 2, 1
        assert near(at(*middle), behind, 1)
        point_at(button)
        over_it = over(SUBTLE_SECONDARY[dark], behind)
        assert near(at(*middle), over_it, 1)
        # Round by 4, like a button of WinUI.
        assert near(at(0, 0), behind, 1) and not near(at(1, 1), behind, 0)
        assert near(at(4, 0), over_it, 1)
        button.setDown(True)
        assert near(at(*middle), over(SUBTLE_TERTIARY[dark], behind), 1)
        button.setDown(False)
        point_at(button, False)
        assert near(at(*middle), behind, 1)
        # Also while it is pressed and the pointer is not over it.
        button.setDown(True)
        assert near(at(*middle), over(SUBTLE_TERTIARY[dark], behind), 1)
        button.setDown(False)


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_buttons_of_a_field_that_can_not_be_used_do_not_answer(shown, look):
    field, holder = shown(look, False, "number")
    image = picture(field, holder)
    field.setEnabled(False)
    faint = picture(field, holder)
    point_at(field)
    point_at(field.upButton)
    field.upButton.setDown(True)
    assert picture(field, holder) == faint != image


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_button_is_drawn_again_when_the_pointer_comes_and_goes(shown, look):
    field, _ = shown(look, False, "number")
    settle()
    # Else it is not told when the pointer comes and goes.
    assert field.upButton.testAttribute(Qt.WidgetAttribute.WA_Hover)
    assert field.downButton.testAttribute(Qt.WidgetAttribute.WA_Hover)
    paints = Paints(field.upButton)
    for inside in (True, False):
        paints.count = 0
        point_at(field.upButton, inside)
        settle()
        assert paints.count >= 1
