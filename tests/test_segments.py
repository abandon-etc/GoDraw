"""Segments, which choose one of a few things: how they answer the pointer
and the keyboard, how what is chosen slides, and how they look in the look
of Windows, where they are drawn with the colors of WinUI."""

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSizePolicy

from godraw import strings
from godraw.controls import Segments
from godraw.strings import LANGUAGES
from godraw.theme import accent, background, use_dark, use_style
from test_own_buttons import looks, point_at  # noqa: F401
from test_own_cards import on_page  # noqa: F401
from test_own_look import furthest, near, over, seen

# The theme resources of WinUI, as (light, dark), written here again so
# that a wrong number in the code is noticed: ControlAltFillColorSecondary
# and ControlStrokeColorDefault for all of it; ControlFillColorDefault for
# what is chosen; SubtleFillColorSecondary and Tertiary under the pointer
# and while pressed; TextFillColorPrimary and Secondary for the texts.
FILL = QColor("#06000000"), QColor("#19000000")
LINE = QColor("#0F000000"), QColor("#12FFFFFF")
CHOSEN = QColor("#B3FFFFFF"), QColor("#0FFFFFFF")
HOVER = QColor("#09000000"), QColor("#0FFFFFFF")
PRESSED = QColor("#06000000"), QColor("#0AFFFFFF")
TEXT = QColor("#E4000000"), QColor("#FFFFFFFF")
TEXT_PRESSED = QColor("#9E000000"), QColor("#C5FFFFFF")
# ControlStrokeColorSecondary, at the bottom of the line of what is chosen
# in the light theme, and at its top in the dark one.
EDGE = QColor("#29000000"), QColor("#18FFFFFF")
ACCENT = QColor("#c04060")
LEFT = Qt.MouseButton.LeftButton


def settle(ms=0):
    QTest.qWait(ms)
    for _ in range(3):
        QApplication.processEvents()


@pytest.fixture
def shown(looks, on_page):
    """Show segments a, b, c and d, of which b is chosen, as large as they
    want to be."""

    def show(style="windows", dark=False, texts=None):
        looks(style)
        use_dark(dark)
        widget = Segments()
        for name, text in zip("abcd", texts or [f"Text {name}" for name in "abcd"]):
            widget.addItem(name, text)
        widget.setCurrentItem("b")
        widget.setIndicatorColor(ACCENT, ACCENT)
        holder = on_page(widget, dark)
        widget.resize(widget.sizeHint())
        settle(300)
        return widget, holder

    yield show
    use_dark(False)


def picture(widget, holder):
    widget.update()
    settle()
    return seen(holder, widget)


def test_segments_are_not_those_of_the_library(shown):
    widget, _ = shown()
    for part in (widget, *widget.items.values(), widget.slideAni):
        for kind in type(part).__mro__:
            assert not kind.__module__.startswith("qfluentwidgets"), kind


@pytest.mark.parametrize("style", ["windows", "godraw"])
def test_segments_are_as_large_as_their_texts_in_a_row(shown, style):
    widget, _ = shown(style)
    left = 0
    for item in widget.items.values():
        text = item.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, item.text())
        # 12 at each side of the text, and 6 above and below it.
        assert item.size() == item.sizeHint() == text + type(text)(24, 12)
        assert item.minimumSizeHint() == item.sizeHint()
        assert (item.x(), item.y()) == (left, 0)
        left += item.width()
    assert widget.sizeHint().width() == left == widget.minimumSizeHint().width()
    policy = widget.sizePolicy()
    assert policy.horizontalPolicy() == policy.verticalPolicy() == QSizePolicy.Policy.Minimum


def test_segments_of_windows_have_the_colors_of_winui(dark, shown):
    widget, holder = shown("windows", dark)
    image = picture(widget, holder)
    page = background(dark, 0)
    inside = over(FILL[dark], page)
    first, chosen = widget.items["a"], widget.items["b"]
    middle = first.geometry().center().x()
    # Above the text of one that is not chosen, and the line around all of
    # it, over what fills it.
    assert near(image.pixelColor(middle, 4), inside)
    # On its outermost points, over what fills half of them.
    half = QColor(FILL[dark])
    half.setAlphaF(half.alphaF() / 2)
    edge = over(LINE[dark], over(half, page))
    for x, y in ((middle, 0), (middle, widget.height() - 1), (0, widget.height() // 2)):
        assert near(image.pixelColor(x, y), edge), (x, y)
    # What is chosen, above its text.
    assert near(image.pixelColor(chosen.geometry().center().x(), 4), over(CHOSEN[dark], inside))


def drawn(widget, dark):
    """Segments of Windows as they are with these numbers, without texts:
    all of it round by 6, and what is chosen round by 4, in the middle of
    the lines of one point around them; the short line 16 by 3, round by
    1.5, at a whole point in the middle of what is chosen, and half a point
    higher than 3 above the bottom."""
    image = QImage(widget.size(), QImage.Format.Format_RGB32)
    image.fill(background(dark, 0))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(LINE[dark], 1))
    painter.setBrush(FILL[dark])
    painter.drawRoundedRect(QRectF(image.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 5.5, 5.5)
    place = QRectF(widget.currentItem().geometry())
    high = place.height()
    line = QLinearGradient(0, 0, 0, 3) if dark else QLinearGradient(0, high, 0, high - 3)
    line.setColorAt(0.33, EDGE[dark])
    line.setColorAt(1, LINE[dark])
    painter.setPen(QPen(QBrush(line), 1))
    painter.setBrush(CHOSEN[dark])
    painter.drawRoundedRect(place.adjusted(1, 1, -1, -1), 4, 4)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ACCENT)
    left = int(place.x() + place.width() / 2 - 8)
    painter.drawRoundedRect(QRectF(left, widget.height() - 3.5, 16, 3), 1.5, 1.5)
    painter.end()
    return image


def odd_texts(looks):
    """Texts of which the second, which is chosen, is an odd number of
    points wide, so that its middle is between two points; and where the
    short line below it begins too, 8 before that, between an odd number of
    points and the next: there, a whole point down is not the nearest even
    one."""
    ends = ("b", "i", "bi", "ii", "bii", "iii", "w", "wi", "wb", "wii", "bbi", "wwi")
    for first in ("Text a", "Text ab", "Text aa"):
        for end in ends:
            texts = [first, "Text " + end, "Text c", "Text d"]
            widget = Segments()
            left = widget.addItem("a", texts[0]).sizeHint().width()
            width = widget.addItem("b", texts[1]).sizeHint().width()
            widget.deleteLater()
            if width % 2 and (left + width // 2 - 8) % 2:
                return texts
    raise AssertionError("no text is odd")


@pytest.mark.parametrize("odd", [False, True])
def test_segments_of_windows_are_drawn_with_these_numbers(dark, shown, looks, odd):
    looks("windows")
    widget, holder = shown("windows", dark, odd_texts(looks) if odd else None)
    assert widget.currentItem().width() % 2 == odd
    image, expected = picture(widget, holder), drawn(widget, dark)
    texts = [item.geometry().adjusted(10, 6, -10, -6) for item in widget.items.values()]
    for x in range(image.width()):
        for y in range(image.height()):
            if not any(text.contains(x, y) for text in texts):
                assert near(image.pixelColor(x, y), expected.pixelColor(x, y)), (x, y)


@pytest.mark.parametrize("handwriting", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_segments_are_as_large_as_their_texts_in_every_font(looks, on_page, language, handwriting):
    looks("godraw", language, handwriting)
    strings.use(language)
    try:
        widget = Segments()
        for span in ("today", "week", "month", "all"):
            item = widget.addItem(span, strings.STRINGS[f"statistics.{span}"])
            # Also in the fonts that write what the first one does not have.
            text = item.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, item.text())
            assert item.sizeHint() == text + type(text)(24, 12)
        widget.deleteLater()
    finally:
        strings.use(LANGUAGES[0])


def mark_of(image, color):
    """The points of a picture that have a color, as (x, y)."""
    return [
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if near(image.pixelColor(x, y), color, 2)
    ]


@pytest.mark.parametrize("stretched", [False, True])
def test_short_line_is_below_what_is_chosen_at_the_bottom(dark, shown, stretched):
    widget, holder = shown("windows", dark)
    if stretched:
        widget.resize(widget.width(), widget.height() + 10)
    chosen = widget.items["b"]
    image = picture(widget, holder)
    points = mark_of(image, ACCENT)
    xs, ys = {x for x, _ in points}, {y for _, y in points}
    # 16 wide and 3 high with round ends, in the middle of what is chosen,
    # and half a point higher than 3 above the bottom: the 2 rows in the
    # middle of it are all the accent, except at its ends.
    middle = chosen.x() + chosen.width() / 2
    assert ys == {widget.height() - 3, widget.height() - 2}
    assert min(xs) == middle - 7 and max(xs) == middle + 6
    # Half of the row above it and the one below it.
    for y in (widget.height() - 4, widget.height() - 1):
        found = image.pixelColor(int(middle), y)
        assert not near(found, ACCENT, 20) and found != image.pixelColor(int(middle), 4)


def test_short_line_has_the_accent_until_it_is_given_another(shown):
    widget, holder = shown()
    widget.setIndicatorColor(QColor(), QColor())
    image = picture(widget, holder)
    assert len(mark_of(image, accent())) >= 28
    assert not mark_of(image, ACCENT)
    widget.setIndicatorColor("#40c060", ACCENT)
    assert len(mark_of(picture(widget, holder), QColor("#40c060"))) >= 28


class Paints(QObject):
    """Counts how often a widget is drawn, and notes where what is chosen
    is each time."""

    def __init__(self, widget):
        super().__init__()
        self.count = 0
        self.places = []
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
            self.places.append(watched._chosen_x())
        return False


def test_segments_are_drawn_again_in_another_color_of_the_line(shown):
    widget, _ = shown()
    paints = Paints(widget)
    widget.setIndicatorColor("#40c060", "#40c060")
    settle()
    assert paints.count


def test_segments_of_windows_answer_the_pointer_like_subtle_buttons(dark, shown):
    widget, holder = shown("windows", dark)
    inside = over(FILL[dark], background(dark, 0))
    item = widget.items["c"]
    middle = item.geometry().center().x()

    def fill():
        return picture(widget, holder).pixelColor(middle, 4)

    def written():
        part = picture(widget, holder).copy(item.geometry().adjusted(10, 6, -10, -6))
        return furthest(part, part.pixelColor(0, 0))

    usual = written()
    assert near(usual, over(TEXT[dark], inside), 40)
    point_at(item, True)
    assert near(fill(), over(HOVER[dark], inside))
    # 3 above and below it are not filled.
    image = picture(widget, holder)
    for y in (2, widget.height() - 3):
        assert near(image.pixelColor(middle, y), inside), y
    assert near(image.pixelColor(middle, widget.height() - 4), over(HOVER[dark], inside))
    item.setDown(True)
    assert near(fill(), over(PRESSED[dark], inside))
    assert near(written(), over(TEXT_PRESSED[dark], over(PRESSED[dark], inside)), 40)
    assert not near(written(), usual, 20)
    item.setDown(False)
    point_at(item, False)
    assert near(fill(), inside)
    # What is chosen stays as it is.
    chosen = widget.items["b"]
    before = picture(widget, holder)
    point_at(chosen, True)
    assert picture(widget, holder) == before
    point_at(chosen, False)


def test_left_button_chooses_when_it_is_let_go_over_what_it_pressed(shown):
    widget, _ = shown()
    told = []
    widget.currentItemChanged.connect(told.append)
    item = widget.items["c"]
    QTest.mousePress(item, LEFT)
    assert widget.currentRouteKey() == "b" and not told
    QTest.mouseRelease(item, LEFT)
    assert widget.currentRouteKey() == "c" and told == ["c"]
    assert widget.currentItem() is item
    other = widget.items["d"]
    QTest.mousePress(other, LEFT)
    QTest.mouseRelease(other, LEFT, pos=QPoint(-50, 5))
    for button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
        QTest.mouseClick(other, button)
    assert widget.currentRouteKey() == "c" and told == ["c"]


def test_keys_choose_and_move_like_those_of_buttons(shown):
    widget, _ = shown()
    first = widget.items["a"]
    for key, focused, chosen in (
        (Qt.Key.Key_Space, "a", "a"),
        (Qt.Key.Key_Return, "a", "b"),
        (Qt.Key.Key_Enter, "a", "b"),
        (Qt.Key.Key_Right, "b", "b"),
        (Qt.Key.Key_Down, "b", "b"),
        # Around to the last.
        (Qt.Key.Key_Left, "d", "b"),
        (Qt.Key.Key_Up, "d", "b"),
    ):
        widget.setCurrentItem("b")
        first.setFocus()
        QTest.keyClick(first, key)
        assert widget.items[focused].hasFocus(), key
        assert widget.currentRouteKey() == chosen, key


def test_what_is_chosen_later_looks_chosen(shown):
    widget, holder = shown()
    QTest.mouseClick(widget.items["d"], LEFT)
    settle(300)
    image = picture(widget, holder)
    inside = over(FILL[False], background(False, 0))
    chosen = over(CHOSEN[False], inside)
    for name, color in (("b", inside), ("d", chosen)):
        assert near(image.pixelColor(widget.items[name].geometry().center().x(), 4), color), name
    # Under the pointer and pressed, it stays as it is.
    item = widget.items["d"]
    before = picture(widget, holder)
    point_at(item, True)
    item.setDown(True)
    assert picture(widget, holder) == before
    item.setDown(False)
    point_at(item, False)


def test_choosing_tells_it_once(shown):
    widget, _ = shown()
    told = []
    widget.currentItemChanged.connect(told.append)
    widget.setCurrentItem("a")
    widget.setCurrentItem("a")
    widget.setCurrentItem("nothing")
    assert told == ["a"] and widget.currentRouteKey() == "a"
    assert [item.property("chosen") for item in widget.items.values()] == [True, False, False, False]


def test_nothing_is_chosen_at_first(app):
    widget = Segments()
    widget.addItem("a", "A")
    assert widget.currentItem() is None and widget.currentRouteKey() is None
    widget.deleteLater()


def test_segments_that_can_not_be_used_choose_nothing(shown):
    widget, _ = shown()
    widget.setEnabled(False)
    QTest.mouseClick(widget.items["d"], LEFT)
    assert widget.currentRouteKey() == "b"


def bezier(progress):
    """How far it is at a part of the time, along the cubic Bezier curve
    through (0.55, 0.55) and (0, 1)."""

    def at(t, first, second):
        return 3 * first * t * (1 - t) ** 2 + 3 * second * t * t * (1 - t) + t**3

    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if at(middle, 0.55, 0) < progress:
            low = middle
        else:
            high = middle
    return at(low, 0.55, 1)


def test_what_is_chosen_slides_as_it_always_has(shown):
    widget, _ = shown()
    slide = widget.slideAni
    assert slide.duration() == 187
    curve = slide.easingCurve()
    for step in range(11):
        assert curve.valueForProgress(step / 10) == pytest.approx(bezier(step / 10), abs=0.002)
    widget.setCurrentItem("d")
    assert slide.state() == QAbstractAnimation.State.Running
    assert slide.startValue() == widget.items["b"].x()
    assert slide.endValue() == widget.items["d"].x()
    settle(250)
    assert slide.state() == QAbstractAnimation.State.Stopped


def test_slide_goes_on_from_where_it_is(shown):
    widget, _ = shown()
    slide = widget.slideAni
    widget.setCurrentItem("d")
    slide.pause()
    slide.setCurrentTime(60)
    there = slide.currentValue()
    assert widget.items["b"].x() < there < widget.items["d"].x()
    widget.setCurrentItem("a")
    assert slide.startValue() == there and slide.endValue() == 0


def test_what_is_chosen_is_drawn_on_its_way(shown):
    widget, _ = shown()
    paints = Paints(widget)
    widget.setCurrentItem("d")
    settle(300)
    start, end = widget.items["b"].x(), widget.items["d"].x()
    # At several places on its way, and at last where it belongs.
    on_the_way = {place for place in paints.places if start < place < end}
    assert len(on_the_way) >= 3
    assert paints.places[-1] == end


def test_slide_starts_again_when_something_else_is_chosen_on_the_way(shown):
    widget, _ = shown()
    slide = widget.slideAni
    widget.setCurrentItem("d")
    settle(60)
    assert slide.state() == QAbstractAnimation.State.Running
    there = slide.currentValue()
    widget.setCurrentItem("a")
    # From where it is, and from the beginning of the time.
    assert slide.currentValue() == there
    assert slide.currentTime() < 20
    assert slide.state() == QAbstractAnimation.State.Running
    # Longer than what was left of the first slide.
    settle(150)
    assert slide.state() == QAbstractAnimation.State.Running
    settle(100)
    assert slide.state() == QAbstractAnimation.State.Stopped
    assert widget._chosen_x() == widget.items["a"].x() == 0


def test_first_choice_does_not_slide(looks, on_page):
    looks("windows")
    widget = Segments()
    for name in "abcd":
        widget.addItem(name, f"Text {name}")
    on_page(widget, False)
    widget.resize(widget.sizeHint())
    settle()
    widget.setCurrentItem("c")
    assert widget.slideAni.state() == QAbstractAnimation.State.Stopped
    assert widget._chosen_x() == widget.items["c"].x() > 0


def test_slide_goes_on_when_the_size_changes(shown):
    widget, _ = shown()
    widget.setCurrentItem("d")
    settle(30)
    widget.resize(widget.width(), widget.height() + 10)
    settle()
    assert widget.slideAni.state() == QAbstractAnimation.State.Running


def test_nothing_slides_while_it_is_not_shown(app):
    widget = Segments()
    for name in "ab":
        widget.addItem(name, name)
    widget.setCurrentItem("a")
    widget.setCurrentItem("b")
    assert widget.slideAni.state() == QAbstractAnimation.State.Stopped
    widget.deleteLater()


def test_segments_look_again_when_the_look_changes(shown):
    widget, _ = shown()
    paints = Paints(widget)
    sheet = widget.styleSheet()
    for change in (lambda: use_dark(True), lambda: use_style("godraw")):
        before = paints.count
        change()
        settle()
        assert widget.styleSheet() != sheet and paints.count > before
        sheet = widget.styleSheet()
    use_dark(False)
    use_style("windows")
