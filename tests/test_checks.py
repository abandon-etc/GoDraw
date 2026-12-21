"""The check boxes of the rows of the records, in the look of Windows: like a
CheckBox of WinUI, 20 wide and high."""

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from godraw.controls import LookCheckBox
from godraw.theme import accent, block, use_dark
from test_own_buttons import looks, on_block  # noqa: F401
from test_own_look import furthest, near, over, seen

# The theme resources of WinUI for a CheckBox, as (light, dark), written
# here again so that a wrong number in the code is noticed: what fills the
# box that is not checked, usual, under the pointer and pressed, and its
# line, which is fainter while it is pressed and can not be used.
FILL = (
    (QColor("#06000000"), QColor("#19000000")),
    (QColor("#0F000000"), QColor("#0BFFFFFF")),
    (QColor("#18000000"), QColor("#12FFFFFF")),
)
LINE = QColor("#72000000"), QColor("#8BFFFFFF")
LINE_FAINT = QColor("#37000000"), QColor("#28FFFFFF")
FILL_CHECKED_DISABLED = QColor("#37000000"), QColor("#28FFFFFF")
MARK = QColor("#FFFFFFFF"), QColor("#FF000000")
MARK_PRESSED = QColor("#B3FFFFFF"), QColor("#80000000")
MARK_DISABLED = QColor("#FFFFFFFF"), QColor("#87FFFFFF")
STATES = ["usual", "hover", "pressed"]
ACCENT = "#c04060"


@pytest.fixture
def shown(looks, on_block):
    """Show a check box on what a block has, in the look of Windows."""

    def show(dark, checked=False, state="usual"):
        looks("windows")
        use_dark(dark)
        box = LookCheckBox()
        box.setChecked(checked)
        box.setCheckedColor(ACCENT, ACCENT)
        holder = on_block(box, dark)
        box.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, state != "usual")
        box.setDown(state == "pressed")
        return box, holder

    yield show
    use_dark(False)


def settle():
    for _ in range(3):
        QApplication.processEvents()


def picture(box, holder):
    box.update()
    settle()
    return seen(holder, box)


def edge(line, fill, behind):
    """A point of the line at the middle of a side: the line covers all of
    it, over what fills the box, which covers half of it."""
    half = QColor(fill)
    half.setAlphaF(fill.alphaF() / 2)
    return over(line, over(half, behind))


def distance(color, other):
    return sum(abs(a - b) for a, b in zip(color.getRgb()[:3], other.getRgb()[:3], strict=True))


def mark_on(fill, mark):
    """The check mark of the icon fonts of Windows, 12 high, on a box of 20
    in one color, 1 lower than its middle."""
    image = QImage(20, 20, QImage.Format.Format_RGB32)
    image.fill(fill)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont()
    font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
    font.setPixelSize(12)
    painter.setFont(font)
    painter.setPen(mark)
    painter.drawText(QRectF(4, 5, 12, 12), Qt.AlignmentFlag.AlignCenter, chr(0xE73E))
    painter.end()
    return image


def drawn(image, fill):
    """Where the mark is: what is not like what fills the box."""
    return [
        (x, y)
        for x in range(2, 18)
        for y in range(2, 18)
        if distance(image.pixelColor(x, y), fill) > 36
    ]


@pytest.mark.parametrize("state", STATES)
def test_box_that_is_not_checked_has_the_colors_of_winui(dark, shown, state):
    box, holder = shown(dark, False, state)
    image = picture(box, holder)
    behind = block(dark, 0)
    fill = over(FILL[STATES.index(state)][dark], behind)
    line = (LINE_FAINT if state == "pressed" else LINE)[dark]
    assert near(image.pixelColor(10, 10), fill, 1)
    assert near(image.pixelColor(10, 1), fill, 1)
    # The line, 1 wide, inside of the box and over some of what fills it.
    inside = FILL[STATES.index(state)][dark]
    assert near(image.pixelColor(10, 0), edge(line, inside, behind), 2)
    assert near(image.pixelColor(0, 10), edge(line, inside, behind), 2)
    # Corners that are round by 4: the line goes through the point 1 in
    # from the corner, and not through those beside it.
    assert near(image.pixelColor(0, 0), behind, 1)
    assert near(image.pixelColor(1, 0), behind, 2)
    assert near(image.pixelColor(0, 1), behind, 2)
    corner, side = (distance(image.pixelColor(*at), behind) for at in ((1, 1), (10, 0)))
    assert corner > side / 2
    assert near(image.pixelColor(2, 2), fill, 1)
    # Nothing in it.
    assert not drawn(image, fill)


@pytest.mark.parametrize("state", STATES)
def test_box_that_is_checked_is_in_the_accent_with_a_mark(dark, shown, state):
    box, holder = shown(dark, True, state)
    image = picture(box, holder)
    behind = block(dark, 0)
    # AccentFillColorDefault, Secondary and Tertiary: less of the accent.
    color = QColor(ACCENT)
    color.setAlphaF((1, 0.9, 0.8)[STATES.index(state)])
    fill = over(color, behind)
    assert near(image.pixelColor(3, 10), fill, 1)
    assert near(image.pixelColor(10, 1), fill, 1)
    # Its line is in the accent too.
    assert near(image.pixelColor(10, 0), edge(color, color, behind), 2)
    assert near(image.pixelColor(0, 0), behind, 1)
    # The check mark of the icon font, 12 high, in the color of text on the
    # accent: 10 wide and 7 high, a little lower than the middle.
    mark = (MARK_PRESSED if state == "pressed" else MARK)[dark]
    expected = mark_on(fill, mark)
    for x in range(4, 16):
        for y in range(5, 17):
            assert near(image.pixelColor(x, y), expected.pixelColor(x, y), 2), (x, y)
    points = drawn(image, fill)
    xs, ys = [x for x, _ in points], [y for _, y in points]
    box = (min(xs), min(ys), max(xs), max(ys))
    # A fainter mark is less of its edges.
    assert box == (5, 8, 14, 14) or state == "pressed" and QRect(5, 8, 10, 7).contains(
        QRect(QPoint(box[0], box[1]), QPoint(box[2], box[3]))
    )


@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
def test_box_that_can_not_be_used_has_the_colors_of_winui(dark, shown, checked):
    box, holder = shown(dark, checked, "pressed")
    box.setEnabled(False)
    image = picture(box, holder)
    behind = block(dark, 0)
    # Under the pointer and pressed, it stays as it is.
    inside = FILL_CHECKED_DISABLED[dark] if checked else QColor(0, 0, 0, 0)
    fill = over(inside, behind)
    assert near(image.pixelColor(3, 10), fill, 1)
    assert near(image.pixelColor(10, 0), edge(LINE_FAINT[dark], inside, behind), 2)
    if checked:
        expected = mark_on(fill, MARK_DISABLED[dark])
        assert near(image.pixelColor(10, 13), expected.pixelColor(10, 13), 2)
        assert near(furthest(image.copy(QRect(4, 5, 12, 12)), fill), over(MARK_DISABLED[dark], fill), 60)
    else:
        assert not drawn(image, fill)


def test_box_has_the_color_it_is_given_for_the_theme_or_the_accent(shown):
    box, holder = shown(True, True)
    settle()
    paints = []

    class Paints(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                paints.append(watched)
            return False

    counter = Paints()
    box.installEventFilter(counter)
    box.setCheckedColor("#c04060", "#40a060")
    settle()
    box.removeEventFilter(counter)
    # It is drawn again in it at once.
    assert paints
    assert near(picture(box, holder).pixelColor(3, 10), QColor("#40a060"), 1)
    use_dark(False)
    assert near(picture(box, holder).pixelColor(3, 10), QColor("#c04060"), 1)
    box.setCheckedColor(QColor(), QColor())
    assert near(picture(box, holder).pixelColor(3, 10), accent(), 1)


@pytest.mark.parametrize("at", [QPoint(0, 0), QPoint(19, 19), QPoint(10, 10)])
def test_click_anywhere_on_it_checks_it(shown, at):
    box, _ = shown(False)
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=at)
    assert box.isChecked()


def test_space_checks_it(shown):
    box, _ = shown(False)
    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_Space)
    assert box.isChecked()
