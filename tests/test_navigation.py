"""The names of the pages of the main window, and the line beside the open one."""

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QKeyEvent, QPainter, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

from godraw.icons import LookIcon
from godraw.navigation import (
    ICON_PLACE,
    ITEM_GAP,
    ITEM_HEIGHT,
    ITEM_RADIUS,
    ITEM_SIDE,
    ITEM_TOP,
    LINE_HEIGHT,
    LINE_RADIUS,
    LINE_WIDTH,
    OPEN_RADIUS,
    OPEN_WEIGHT,
    SLIDE_MS,
    STRETCH_PART,
    SUBTLE_SECONDARY,
    SUBTLE_TERTIARY,
    TEXT_LEFT,
    TEXT_RIGHT,
    Line,
    Navigation,
    PageButton,
)
from godraw.theme import (
    block,
    ink,
    look_events,
    make_font,
    secondary_colors,
    text_colors,
    use_dark,
    use_style,
)

ACCENT = QColor("#c04060")
NAMES = "first", "second", "third", "fourth"
# Behind the navigation, in the light and the dark theme.
BACKGROUND = QColor("#f3f3f3"), QColor("#202020")
WIDTH = 140


@pytest.fixture
def pointer():
    """Put the pointer back where it was, for the tests after this one."""
    before = QCursor.pos()
    yield
    QCursor.setPos(before)


@pytest.fixture
def made(app, pointer):
    navigation = Navigation()
    navigation.resize(WIDTH, 400)
    opened = []
    group = []
    for name in NAMES:
        button = PageButton(group, LookIcon("HISTORY"), name[0].upper())
        navigation.add(name, button, lambda name=name: opened.append(name))
    navigation.set_accent(ACCENT)
    navigation.set_current(NAMES[0])
    group[0].stop_here()
    navigation.show()
    QApplication.processEvents()
    # Not on a name.
    QCursor.setPos(navigation.mapToGlobal(QPoint(WIDTH // 2, 390)))
    yield navigation, opened
    navigation.close()
    navigation.deleteLater()
    use_style("windows")
    use_dark(False)


@pytest.fixture
def navigation(made):
    return made[0]


def drawn(widget, dark=False, background=None):
    image = QImage(widget.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(background or BACKGROUND[dark])
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image


def same(found, expected, off=2, where=None):
    pairs = zip(found.getRgb(), expected.getRgb())
    assert all(abs(a - b) <= off for a, b in pairs), (found.name(), expected.name(), where)


def over(color, background):
    """Return the color on the background."""
    alpha = color.alphaF()
    return QColor(*(
        round(a * alpha + b * (1 - alpha))
        for a, b in zip(color.getRgb()[:3], background.getRgb()[:3])
    ))


def rounded(size, place, radius):
    """Draw a shape in the accent, with corners this round."""
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ACCENT)
    painter.drawRoundedRect(place, radius, radius)
    painter.end()
    return image


def expected(button, behind, line, dark):
    """Draw what a name should look like where its icon and its text are
    not, with the values of WinUI."""
    image = QImage(button.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(BACKGROUND[dark])
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    if behind is not None:
        painter.setBrush(behind)
        painter.drawRoundedRect(QRectF(button.rect()), 4, 4)
    if line:
        painter.setBrush(ACCENT)
        painter.drawRoundedRect(QRectF(0, 10, 3, 16), 2, 2)
    painter.end()
    return image


def assert_drawn_like(button, behind, line, dark):
    found, wanted = drawn(button, dark), expected(button, behind, line, dark)
    # Before the icon, between it and the text, and after the text.
    columns = [*range(0, 11), *range(28, 44), *range(button.width() - TEXT_RIGHT, button.width())]
    for x in columns:
        for y in range(button.height()):
            same(found.pixelColor(x, y), wanted.pixelColor(x, y), where=(x, y))


def bezier(first, second, x):
    """Return y of a cubic bezier curve from (0, 0) to (1, 1) at x."""

    def point(t, a, b):
        return 3 * (1 - t) ** 2 * t * a + 3 * (1 - t) * t ** 2 * b + t ** 3

    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if point(middle, first[0], second[0]) < x:
            low = middle
        else:
            high = middle
    return point(low, first[1], second[1])


def place(button):
    """Where the line beside a name is, from the top of the navigation."""
    top = button.y() + (ITEM_HEIGHT - LINE_HEIGHT) / 2
    return top, top + LINE_HEIGHT


def slide_to(navigation, part):
    navigation._slide.setCurrentTime(round(SLIDE_MS * part))


def test_navigation_is_not_that_of_the_library(navigation):
    for widget in (navigation, navigation.widget("first"), navigation.indicator):
        for kind in type(widget).__mro__:
            assert not kind.__module__.startswith("qfluentwidgets"), kind
    assert isinstance(navigation.widget("first"), QAbstractButton)
    assert isinstance(navigation.indicator, Line)


def test_values_are_those_of_winui():
    assert ITEM_HEIGHT == 36
    assert ITEM_RADIUS == 4
    assert (LINE_WIDTH, LINE_HEIGHT, LINE_RADIUS) == (3, 16, 2)
    assert SLIDE_MS == 600
    assert STRETCH_PART == pytest.approx(1 / 3)
    names = "SubtleFillColorSecondary", "SubtleFillColorTertiary"
    for colors, name, values in (
        (SUBTLE_SECONDARY, names[0], ("#09000000", "#0fffffff")),
        (SUBTLE_TERTIARY, names[1], ("#06000000", "#0affffff")),
    ):
        found = tuple(color.name(QColor.NameFormat.HexArgb) for color in colors)
        assert found == values, name
    # Where the icon and the text are, as the names always had them.
    assert ICON_PLACE == QRectF(11.5, 10, 16, 16)
    assert (TEXT_LEFT, TEXT_RIGHT) == (44, 13)
    assert (ITEM_SIDE, ITEM_TOP, ITEM_GAP) == (5, 6, 4)
    assert (OPEN_RADIUS, OPEN_WEIGHT) == (10, QFont.Weight.Medium)


def test_names_are_one_below_the_other(navigation):
    buttons = [navigation.widget(name) for name in NAMES]
    assert list(navigation.items) == list(NAMES)
    for index, button in enumerate(buttons):
        assert button.geometry().getRect() == (5, 6 + 40 * index, WIDTH - 10, 36)
    navigation.resize(200, 120)
    QApplication.processEvents()
    assert {button.width() for button in buttons} == {190}
    assert buttons[0].y() == 6


def test_clicking_a_name_opens_its_page(made):
    navigation, opened = made
    for name in ("third", "third", "second"):
        QTest.mouseClick(navigation.widget(name), Qt.MouseButton.LeftButton)
        assert opened[-1] == name
        assert navigation.current == name
        selected = [key for key in NAMES if navigation.widget(key).isSelected]
        assert selected == [name]
    assert opened == ["third", "third", "second"]


def test_only_a_left_click_on_a_name_opens_its_page(made):
    navigation, opened = made
    button = navigation.widget("third")
    for mouse in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
        QTest.mouseClick(button, mouse)
    # Released elsewhere.
    QTest.mousePress(button, Qt.MouseButton.LeftButton)
    assert button.isPressed
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton, pos=QPoint(-3, 50))
    assert not button.isPressed
    assert opened == []
    assert navigation.current == "first"


def test_setting_the_open_page_does_not_open_it(made):
    navigation, opened = made
    navigation.set_current("fourth")
    assert navigation.current == "fourth"
    assert navigation.widget("fourth").isSelected
    assert opened == []


def test_tab_stops_at_one_name(navigation):
    policy = Qt.FocusPolicy

    def stops():
        return [
            name for name in NAMES
            if navigation.widget(name).focusPolicy() == policy.TabFocus
        ]

    assert stops() == ["first"]
    assert all(
        navigation.widget(name).focusPolicy() == policy.NoFocus for name in NAMES[1:]
    )
    # A click does not take the focus, from a page for example.
    navigation.widget("first").clearFocus()
    QTest.mouseClick(navigation.widget("third"), Qt.MouseButton.LeftButton)
    assert stops() == ["third"]
    assert navigation.focusWidget() is None
    # But it goes along, if one of them has it.
    navigation.widget("first").setFocus()
    QTest.mouseClick(navigation.widget("second"), Qt.MouseButton.LeftButton)
    assert stops() == ["second"]
    assert navigation.focusWidget() is navigation.widget("second")


def press(widget, key):
    event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, event)
    return event.isAccepted()


def test_up_and_down_go_to_the_other_names(navigation):
    buttons = [navigation.widget(name) for name in NAMES]
    buttons[0].setFocus()
    assert navigation.focusWidget() is buttons[0]
    for key, index in (
        (Qt.Key.Key_Up, 0),
        (Qt.Key.Key_Down, 1),
        (Qt.Key.Key_Down, 2),
        (Qt.Key.Key_Down, 3),
        (Qt.Key.Key_Down, 3),
        (Qt.Key.Key_Up, 2),
    ):
        press(navigation.focusWidget(), key)
        assert navigation.focusWidget() is buttons[index], (key, index)
        # The Tab key goes there now.
        assert buttons[index].focusPolicy() == Qt.FocusPolicy.TabFocus


def test_other_keys_are_left_to_the_window(made):
    navigation, opened = made
    button = navigation.widget("second")
    button.setFocus()
    for key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_A, Qt.Key.Key_Escape):
        assert not press(button, key)
        assert navigation.focusWidget() is button
    assert opened == []


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_names_are_drawn_like_those_of_winui(navigation, dark):
    use_dark(dark)
    background = BACKGROUND[dark]
    first, second = navigation.widget("first"), navigation.widget("second")
    # The open one, on a fill, with the line beside it.
    assert_drawn_like(first, SUBTLE_SECONDARY[dark], True, dark)
    # The others on nothing.
    assert_drawn_like(second, None, False, dark)
    # The text of both in the usual color.
    for button in (first, second):
        image = drawn(button, dark)
        colors = {
            image.pixelColor(x, y).name()
            for x in range(TEXT_LEFT, button.width() - TEXT_RIGHT)
            for y in range(button.height())
        }
        assert text_colors()[dark].name() in colors
    # In the middle of the line.
    same(drawn(first, dark).pixelColor(1, 18), ACCENT)
    # The open one is written like the others.
    assert first.name_font() == second.name_font() == first.font()
    same(drawn(first, dark).pixelColor(3, 18), over(SUBTLE_SECONDARY[dark], background))


def enter(button):
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))


def test_name_under_the_pointer_is_on_a_fill(navigation):
    first, second = navigation.widget("first"), navigation.widget("second")
    QCursor.setPos(second.mapToGlobal(QPoint(60, 18)))
    enter(second)
    assert second.isEnter
    assert_drawn_like(second, SUBTLE_SECONDARY[0], False, False)
    # The open one is darker then.
    QCursor.setPos(first.mapToGlobal(QPoint(60, 18)))
    enter(first)
    assert_drawn_like(first, SUBTLE_TERTIARY[0], True, False)
    QApplication.sendEvent(second, QEvent(QEvent.Type.Leave))
    assert not second.isEnter
    assert_drawn_like(second, None, False, False)


def test_only_a_pointer_that_is_on_it_counts(navigation):
    """It is not told when the pointer leaves while the window is hidden."""
    second = navigation.widget("second")
    enter(second)
    QCursor.setPos(second.mapToGlobal(QPoint(60, 80)))
    assert_drawn_like(second, None, False, False)


@pytest.mark.parametrize("under", [False, True], ids=["elsewhere", "under"])
def test_pressed_name_is_on_another_fill_with_lighter_text(navigation, under):
    # The one of the open page stays on its fill, the others are on a
    # lighter one, also while the pointer is on them.
    for name, line, behind in (("second", False, SUBTLE_TERTIARY), ("first", True, SUBTLE_SECONDARY)):
        button = navigation.widget(name)
        if under:
            QCursor.setPos(button.mapToGlobal(QPoint(60, 18)))
            enter(button)
        button.setDown(True)
        assert button.isPressed
        assert_drawn_like(button, behind[0], line, False)
        image = drawn(button)
        colors = {
            image.pixelColor(x, y).name()
            for x in range(TEXT_LEFT, button.width() - TEXT_RIGHT)
            for y in range(button.height())
        }
        assert secondary_colors()[0].name() in colors
        assert text_colors()[0].name() not in colors
        button.setDown(False)


def test_moving_line_is_as_round_as_in_winui(navigation):
    """Its ends are a little higher than round."""
    navigation.set_current("third")
    slide_to(navigation, STRETCH_PART)
    line = navigation.indicator
    found = QImage(line.size(), QImage.Format.Format_ARGB32_Premultiplied)
    found.fill(Qt.GlobalColor.transparent)
    line.render(found, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    top, bottom = line.ends
    place = QRectF(5, top, 3, bottom - top)
    assert found == rounded(line.size(), place, 2)
    # Which is not the same as round.
    assert found != rounded(line.size(), place, 1.5)


def test_line_follows_the_accent(navigation):
    navigation.set_accent(QColor("#20a040"))
    same(drawn(navigation.widget("first")).pixelColor(1, 18), QColor("#20a040"))
    assert navigation.indicator.color == QColor("#20a040")


def test_line_slides_to_a_name_below(navigation):
    start = place(navigation.widget("first"))
    end = place(navigation.widget("third"))
    QTest.mouseClick(navigation.widget("third"), Qt.MouseButton.LeftButton)
    slide = navigation._slide
    assert slide.state() == QAbstractAnimation.State.Running
    assert slide.duration() == SLIDE_MS
    line = navigation.indicator
    assert line.isVisible()
    # It begins where it was.
    assert line.ends == pytest.approx(start)
    # First its bottom stretches down to the name, then its top follows.
    for part in (0.1, 0.2, 0.3):
        slide_to(navigation, part)
        stretched = bezier((0.9, 0.1), (1.0, 0.2), part * 3)
        wanted = start[0], start[1] + (end[1] - start[1]) * stretched
        assert line.ends == pytest.approx(wanted, abs=0.01), part
    slide_to(navigation, STRETCH_PART)
    assert line.ends == pytest.approx((start[0], end[1]), abs=0.01)
    for part in (0.4, 0.6, 0.9):
        slide_to(navigation, part)
        followed = bezier((0.1, 0.9), (0.2, 1.0), (part - 1 / 3) * 1.5)
        wanted = start[0] + (end[0] - start[0]) * followed, end[1]
        assert line.ends == pytest.approx(wanted, abs=0.01), part
    slide_to(navigation, 1)
    assert slide.state() == QAbstractAnimation.State.Stopped
    assert not line.isVisible()


def test_line_slides_to_a_name_above(navigation):
    navigation.animated = False
    navigation.set_current("fourth")
    navigation.animated = True
    start = place(navigation.widget("fourth"))
    end = place(navigation.widget("second"))
    navigation.set_current("second")
    line = navigation.indicator
    assert line.ends == pytest.approx(start)
    # First its top stretches up, then its bottom follows.
    slide_to(navigation, 0.2)
    stretched = bezier((0.9, 0.1), (1.0, 0.2), 0.6)
    assert line.ends == pytest.approx((start[0] + (end[0] - start[0]) * stretched, start[1]), abs=0.01)
    slide_to(navigation, STRETCH_PART)
    assert line.ends == pytest.approx((end[0], start[1]), abs=0.01)
    slide_to(navigation, 0.7)
    followed = bezier((0.1, 0.9), (0.2, 1.0), (0.7 - 1 / 3) * 1.5)
    assert line.ends == pytest.approx((end[0], start[1] + (end[1] - start[1]) * followed), abs=0.01)


def test_line_is_drawn_only_once_while_it_slides(navigation):
    third = navigation.widget("third")
    navigation.set_current("third")
    slide_to(navigation, STRETCH_PART)
    # Not by the name, which it has not reached yet.
    assert third.line_moves
    same(drawn(third).pixelColor(1, 18), over(SUBTLE_SECONDARY[0], BACKGROUND[0]))
    # From the middle of the first name to the middle of the third, at the
    # left of the names.
    image = drawn(navigation)
    top, bottom = place(navigation.widget("first"))[0], place(third)[1]
    for y in range(round(top) + 2, round(bottom) - 2):
        same(image.pixelColor(ITEM_SIDE + 1, y), ACCENT)
        assert image.pixelColor(ITEM_SIDE + 4, y) != ACCENT
    same(image.pixelColor(ITEM_SIDE + 1, round(bottom) + 3), over(SUBTLE_SECONDARY[0], BACKGROUND[0]))
    slide_to(navigation, 1)
    assert not third.line_moves
    same(drawn(third).pixelColor(1, 18), ACCENT)


def test_line_is_there_at_once_where_it_does_not_slide(navigation):
    def check(name):
        assert navigation._slide.state() == QAbstractAnimation.State.Stopped
        assert not navigation.indicator.isVisible()
        assert not navigation.widget(name).line_moves
        same(drawn(navigation.widget(name)).pixelColor(1, 18), ACCENT)

    # Not to the same name.
    navigation.set_current("first")
    check("first")
    navigation.animated = False
    navigation.set_current("second")
    check("second")
    navigation.animated = True
    navigation.hide()
    navigation.set_current("third")
    navigation.show()
    check("third")


def test_line_stops_sliding_when_it_should_not(navigation):
    navigation.set_current("fourth")
    slide_to(navigation, 0.5)
    navigation.animated = False
    assert not navigation.animated
    assert not navigation.indicator.isVisible()
    assert not navigation.widget("fourth").line_moves
    same(drawn(navigation.widget("fourth")).pixelColor(1, 18), ACCENT)


def test_line_stops_sliding_when_another_name_is_opened(navigation):
    navigation.set_current("fourth")
    slide_to(navigation, 0.5)
    middle = navigation.indicator.ends
    navigation.set_current("second")
    assert not navigation.widget("fourth").line_moves
    assert navigation.widget("second").line_moves
    # From the name that is open, not from where the line was, and from
    # the beginning.
    assert navigation.indicator.ends != middle
    start, end = place(navigation.widget("fourth")), place(navigation.widget("second"))
    assert navigation.indicator.ends == pytest.approx(start)
    slide = navigation._slide
    assert slide.state() == QAbstractAnimation.State.Running
    assert slide.currentTime() == 0
    slide_to(navigation, 0.2)
    stretched = bezier((0.9, 0.1), (1.0, 0.2), 0.6)
    wanted = start[0] + (end[0] - start[0]) * stretched, start[1]
    assert navigation.indicator.ends == pytest.approx(wanted, abs=0.01)
    slide_to(navigation, 1)
    assert not navigation.indicator.isVisible()
    assert not navigation.widget("second").line_moves


class Paints(QObject):
    """Counts how often a widget is drawn."""

    def __init__(self, widget):
        super().__init__()
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def test_names_are_drawn_again_in_another_accent(navigation):
    """So that the line beside the open one has it at once."""
    QApplication.processEvents()
    paints = {name: Paints(navigation.widget(name)) for name in NAMES}
    QApplication.processEvents()
    assert {paint.count for paint in paints.values()} == {0}
    navigation.set_accent(QColor("#20a040"))
    QApplication.processEvents()
    assert all(paint.count >= 1 for paint in paints.values())


def test_line_covers_the_navigation_when_it_grows(navigation):
    navigation.set_current("fourth")
    assert navigation.indicator.geometry() == navigation.rect()
    navigation.resize(WIDTH, 600)
    QApplication.processEvents()
    assert navigation.indicator.geometry() == navigation.rect()


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_own_look_puts_the_open_name_on_a_block(navigation, dark):
    use_style("godraw")
    use_dark(dark)
    first, second = navigation.widget("first"), navigation.widget("second")
    image = drawn(first, dark)
    same(image.pixelColor(5, 18), over(block(dark, 0), BACKGROUND[dark]))
    # Round, and without a line.
    same(image.pixelColor(0, 0), BACKGROUND[dark])
    same(image.pixelColor(1, 18), over(block(dark, 0), BACKGROUND[dark]))
    assert first.name_font().weight() == OPEN_WEIGHT
    assert second.name_font().weight() == first.font().weight()
    same(drawn(second, dark).pixelColor(5, 18), BACKGROUND[dark])
    # Pressed, it lets through a part of what is behind.
    second.setDown(True)
    same(drawn(second, dark).pixelColor(5, 18), BACKGROUND[dark])
    first.setDown(True)
    behind = QColor("#ff0000")
    lighter = QColor(block(dark, 0))
    lighter.setAlphaF(0.7)
    same(drawn(first, dark, behind).pixelColor(5, 18), over(lighter, behind))


def test_own_look_marks_the_name_under_the_pointer(navigation):
    use_style("godraw")
    second = navigation.widget("second")
    QCursor.setPos(second.mapToGlobal(QPoint(60, 18)))
    enter(second)
    same(drawn(second).pixelColor(5, 18), over(ink(False, 6), BACKGROUND[0]))


def test_names_follow_the_fonts(navigation):
    button = navigation.widget("first")
    assert button.font() == make_font(14, QFont.Weight.Normal)
    button.setFont(QFont("Arial", 30))
    look_events.fonts_changed.emit()
    assert button.font() == make_font(14, QFont.Weight.Normal)
    assert button.height() == ITEM_HEIGHT
