"""The menus of GoDraw: what they show in the look of Windows, how the mouse
and the keys choose in them, where they open and how wide they are."""

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QKeySequence,
    QPainter,
    QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QWidget

from godraw import floating_window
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
from godraw.menus import (
    FILL,
    ITEM_RADIUS,
    LINE,
    RADIUS,
    SHADOW,
    SCROLL_MS,
    SHADOW_ALPHA,
    SLIDE,
    SLIDE_MS,
    Menu,
    MenuButton,
)
from godraw.theme import OWN_INK, OWN_SECONDARY, look_events, make_font, use_dark
from helpers import send_mouse
from test_own_buttons import looks, on_block  # noqa: F401
from test_own_fields import count
from test_own_look import edge, near, over
from test_own_look import seen as look_seen

TEXTS = "First", "Second", "Third"


@pytest.fixture
def menus(app, monkeypatch):
    """Make menus with three items, and close them when the test ends. They
    do not slide, unless a test says so, and are without their shadow,
    which would be behind their outermost points."""
    monkeypatch.setattr(floating_window, "wants_animations", lambda: False)
    made = []

    def make(texts=TEXTS, disabled=()):
        menu = Menu()
        for text in texts:
            menu.add_action(text).setEnabled(text not in disabled)
        made.append(menu)
        return menu

    yield make
    for menu in made:
        menu.close()
        menu.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    use_dark(False)


def settle():
    for _ in range(5):
        QApplication.processEvents()


def opened(menu, place=QPoint(100, 100)):
    menu.view.setGraphicsEffect(None)
    menu.exec(place)
    settle()
    assert menu.isVisible()
    return menu


def seen(menu):
    settle()
    return menu.grab().toImage().copy(menu.view.geometry())


def at(menu, number):
    """Where the middle of an item is on the screen."""
    return menu.view.mapToGlobal(menu.view.item_rect(number).center())


def move(menu, number):
    send_mouse(menu.view, QEvent.Type.MouseMove, at(menu, number), Qt.MouseButton.NoButton)


def press(menu, number, button=Qt.MouseButton.LeftButton):
    send_mouse(menu.view, QEvent.Type.MouseButtonPress, at(menu, number), button)


def release(menu, number, button=Qt.MouseButton.LeftButton):
    send_mouse(menu.view, QEvent.Type.MouseButtonRelease, at(menu, number), button)


def chosen(menu):
    """The texts of the actions of a menu each time one is done."""
    done = []
    for action in menu.actions():
        action.triggered.connect(lambda _=False, text=action.text(): done.append(text))
    return done


class Paints(QObject):
    """Count how often a widget is painted."""

    def __init__(self, widget):
        super().__init__(widget)
        self.count = 0
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def test_actions_are_added_with_their_text_in_order(menus):
    menu = menus(TEXTS[:2])
    third = menu.add_action(TEXTS[2])
    assert third.text() == TEXTS[2] and third.parent() is menu
    assert [action.text() for action in menu.actions()] == list(TEXTS)


def test_click_on_an_item_closes_the_menu_and_does_it(menus):
    menu = opened(menus())
    done = chosen(menu)
    # The menu is closed before the action is done, which may open another.
    menu.actions()[1].triggered.connect(lambda: done.append(menu.isVisible()))
    press(menu, 1)
    assert done == [] and menu.isVisible()
    release(menu, 1)
    assert done == ["Second", False]
    assert not menu.isVisible()


def test_click_that_ends_on_another_item_does_nothing(menus):
    menu = opened(menus())
    done = chosen(menu)
    press(menu, 0)
    move(menu, 2)
    release(menu, 2)
    assert done == [] and menu.isVisible()
    # And the next click counts again.
    press(menu, 2)
    release(menu, 2)
    assert done == ["Third"]


def test_click_with_another_button_does_nothing(menus):
    menu = opened(menus())
    done = chosen(menu)
    press(menu, 1, Qt.MouseButton.RightButton)
    release(menu, 1, Qt.MouseButton.RightButton)
    assert done == [] and menu.isVisible()


@pytest.mark.parametrize(
    ("first", "then"),
    [
        (Qt.MouseButton.RightButton, Qt.MouseButton.LeftButton),
        (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton),
    ],
)
def test_click_that_begins_or_ends_with_another_button_does_nothing(menus, first, then):
    menu = opened(menus())
    done = chosen(menu)
    press(menu, 1, first)
    release(menu, 1, then)
    assert done == [] and menu.isVisible()


def test_item_no_longer_looks_pressed_once_the_mouse_is_released(menus):
    menu = opened(menus())
    press(menu, 1)
    settle()
    paints = Paints(menu.view)
    # Where there is no item.
    send_mouse(menu.view, QEvent.Type.MouseButtonRelease, menu.view.mapToGlobal(QPoint(1, 1)))
    settle()
    assert paints.count > 0
    assert menu.view.pressed is None


def test_item_that_can_not_be_done_stays_as_it_is(menus):
    menu = opened(menus(disabled=TEXTS[1:2]))
    done = chosen(menu)
    before = seen(menu)
    move(menu, 1)
    assert seen(menu) == before
    press(menu, 1)
    assert seen(menu) == before
    release(menu, 1)
    assert done == [] and menu.isVisible()


@pytest.mark.parametrize("look", ["godraw", "windows"])
def test_pointer_is_at_an_item_also_beside_its_shape(looks, menus, look):
    looks(look)
    menu = opened(menus())
    item = menu.view.item_rect(1)
    for spot in (item.topLeft(), item.bottomRight(), QPoint(item.left(), item.center().y())):
        send_mouse(menu.view, QEvent.Type.MouseMove, menu.view.mapToGlobal(spot), Qt.MouseButton.NoButton)
        assert menu.current == 1, spot
        send_mouse(menu.view, QEvent.Type.MouseMove, menu.view.mapToGlobal(QPoint(0, 0)), Qt.MouseButton.NoButton)
        assert menu.current is None


def test_pointer_shows_the_item_it_is_over(menus):
    menu = opened(menus())
    hovered = []
    menu.hovered.connect(lambda action: hovered.append(action.text()))
    move(menu, 1)
    assert menu.current == 1
    move(menu, 1)
    move(menu, 2)
    # Once for each item that it comes to.
    assert hovered == ["Second", "Third"]
    QApplication.sendEvent(menu.view, QEvent(QEvent.Type.Leave))
    assert menu.current is None


def test_item_stays_shown_while_the_mouse_is_pressed_on_it(menus):
    menu = opened(menus())
    press(menu, 1)
    QApplication.sendEvent(menu.view, QEvent(QEvent.Type.Leave))
    assert menu.current == 1


def test_arrow_keys_go_to_the_items_that_can_be_done(menus):
    menu = opened(menus(("A", "B", "C", "D"), disabled=("A", "C")))
    hovered = []
    menu.hovered.connect(lambda action: hovered.append(action.text()))
    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert menu.current == 1
    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert menu.current == 3
    # And stay at the last one.
    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert menu.current == 3
    QTest.keyClick(menu, Qt.Key.Key_Up)
    assert menu.current == 1
    QTest.keyClick(menu, Qt.Key.Key_Up)
    assert menu.current == 1
    assert hovered == ["B", "D", "B"]


def test_up_goes_to_the_last_item_first(menus):
    menu = opened(menus(("A", "B", "C"), disabled=("C",)))
    QTest.keyClick(menu, Qt.Key.Key_Up)
    assert menu.current == 1


def test_arrow_keys_do_nothing_when_no_item_can_be_done(menus):
    menu = opened(menus(disabled=TEXTS))
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Up)
    assert menu.current is None


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space])
def test_keys_do_the_item_that_is_shown(menus, key):
    menu = opened(menus())
    done = chosen(menu)
    # Nothing while none is shown.
    QTest.keyClick(menu, key)
    assert done == [] and menu.isVisible()
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, key)
    assert done == ["Second"]
    assert not menu.isVisible()


def test_escape_closes_the_menu(menus):
    menu = opened(menus())
    done = chosen(menu)
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Escape)
    assert not menu.isVisible() and done == []


def test_menu_shows_no_item_when_it_opens(menus):
    menu = opened(menus())
    move(menu, 1)
    menu.close()
    opened(menu)
    assert menu.current is None


def test_menu_gets_the_keys_but_leaves_them_where_they_were(app, menus):
    holder = QWidget()
    other = Button("Other", holder)
    holder.show()
    holder.activateWindow()
    other.setFocus()
    settle()
    try:
        menu = opened(menus())
        assert QApplication.focusWidget() is other
        # The keys of the window go to the menu that is open.
        QTest.keyClick(holder.windowHandle(), Qt.Key.Key_Down)
        assert menu.current == 0
        QTest.keyClick(holder.windowHandle(), Qt.Key.Key_Escape)
        assert not menu.isVisible()
        assert QApplication.focusWidget() is other
    finally:
        holder.close()
        holder.deleteLater()


def test_menu_opens_with_its_block_at_the_place(menus):
    menu = opened(menus(), QPoint(100, 120))
    assert menu.view.mapToGlobal(QPoint()) == QPoint(100, 120)


def test_menu_opens_above_the_place_and_more_to_the_left_where_the_screen_ends(menus):
    area = QGuiApplication.primaryScreen().availableGeometry()
    place = area.bottomRight() - QPoint(10, 10)
    menu = opened(menus(), place)
    block = QRect(menu.view.mapToGlobal(QPoint()), menu.view.size())
    # Ending where it was to begin.
    assert block.bottom() + 1 == place.y()
    # With room for its shadow before the end of the screen.
    left, top = SHADOW
    assert menu.geometry().right() == area.right()
    assert block.right() + left == area.right()


def test_menu_is_not_beyond_the_left_or_the_top_of_the_screen(menus):
    area = QGuiApplication.primaryScreen().availableGeometry()
    menu = opened(menus(), area.topLeft() - QPoint(50, 50))
    assert menu.view.mapToGlobal(QPoint()) == area.topLeft()


def test_menu_is_as_wide_as_its_longest_text(menus):
    short, long = opened(menus(("Ab",))), opened(menus(("Ab", "A much longer text")))
    metrics = long.view.fontMetrics()
    grown = metrics.horizontalAdvance("A much longer text") - metrics.horizontalAdvance("Ab")
    assert long.view.width() - short.view.width() == grown
    assert long.width() - short.width() == grown


def test_menu_follows_its_texts_and_the_fonts_of_now_each_time_it_opens(looks, menus):
    looks("godraw", handwriting=False)
    menu = opened(menus())
    first = menu.view.width()
    menu.close()
    menu.actions()[0].setText("A much longer first item")
    opened(menu)
    longer = menu.view.width()
    assert longer > first
    menu.close()
    looks("godraw", handwriting=True)
    opened(menu)
    assert menu.view.width() != longer
    metrics = menu.view.fontMetrics()
    assert menu.view.width() == 42 + metrics.horizontalAdvance("A much longer first item")


def test_menu_of_the_look_of_windows_has_the_sizes_of_winui(looks, menus):
    looks("windows")
    menu = opened(menus())
    view = menu.view
    widest = max(view.fontMetrics().horizontalAdvance(text) for text in TEXTS)
    # The line, the margin of an item and the padding of its text.
    assert view.width() == 2 * (1 + 4 + 11) + widest
    height = 2 + 4 + view.fontMetrics().height() + 5 + 2
    assert [view.item_rect(number) for number in range(3)] == [
        QRect(1, 3 + height * number, view.width() - 2, height) for number in range(3)
    ]
    assert view.height() == 3 + 3 * height + 3


def test_menu_of_the_look_of_windows_has_the_theme_resources_of_winui():
    assert FILL == (QColor("#F9F9F9"), QColor("#2C2C2C"))
    assert LINE == (QColor("#0F000000"), QColor("#33000000"))
    assert (RADIUS, ITEM_RADIUS) == (8, 4)


def written(menu, number, color):
    """An item of a menu as it would be with its text drawn in its place, on
    what it is drawn on."""
    image = seen(menu)
    place = menu.view.text_rect(number)
    # Not where the corners of the block are.
    place.setRight(place.right() - 12)
    part = image.copy(place)
    part.fill(image.pixelColor(place.left(), place.top()))
    painter = QPainter(part)
    painter.setFont(menu.view.font())
    painter.setPen(color)
    align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    painter.drawText(QRect(QPoint(), place.size()), align, menu.actions()[number].text())
    painter.end()
    return image.copy(place), part


@pytest.mark.parametrize("look", ["godraw", "windows"])
def test_texts_are_drawn_in_their_place(dark, looks, menus, look):
    looks(look)
    use_dark(dark)
    menu = opened(menus())
    view = menu.view
    for number in range(3):
        item = view.item_rect(number)
        if look == "godraw":
            # Measured in pictures of the menus of before.
            assert view.text_rect(number) == QRect(20, item.top(), view.width() - 21, 28)
        else:
            # With the margin of an item and the padding of its text above
            # and below it.
            high = view.fontMetrics().height()
            assert view.text_rect(number) == QRect(16, item.top() + 2 + 4, view.width() - 17, high)
        found, wanted = written(menu, number, color_of_text(look, dark))
        assert found == wanted, number


def color_of_text(look, dark):
    from godraw.theme import OWN_INK

    return QColor(OWN_INK[dark]) if look == "godraw" else TEXT_PRIMARY[dark]


def test_menu_of_the_look_of_windows_is_a_block_with_a_line(dark, looks, menus):
    looks("windows")
    use_dark(dark)
    menu = opened(menus())
    image = seen(menu)
    wide, high = image.width(), image.height()
    for point in ((wide // 2, 1), (wide // 2, high - 2), (1, high // 2), (wide - 2, high // 2)):
        assert image.pixelColor(*point) == FILL[dark], point
    for point in ((wide // 2, 0), (wide // 2, high - 1), (0, high // 2), (wide - 1, high // 2)):
        assert near(image.pixelColor(*point), edge(LINE[dark], FILL[dark]), 2), point
    # Corners of 8: nothing where those of 5 would end, and the block where
    # those of 11 would not be yet.
    assert RADIUS == 8
    for x, y in ((0, 0), (1, 1), (0, 2), (2, 0)):
        assert image.pixelColor(x, y).alpha() == 0, (x, y)
    assert image.pixelColor(3, 3).alpha() == 255


def test_texts_of_the_look_of_windows_have_its_colors(dark, looks, menus):
    looks("windows")
    use_dark(dark)
    menu = opened(menus(disabled=TEXTS[2:]))
    image = seen(menu)
    fill = FILL[dark]
    for number, color in ((0, TEXT_PRIMARY), (2, TEXT_DISABLED)):
        text = over(color[dark], fill)
        part = image.copy(menu.view.text_rect(number))
        assert count(part, text) > 3, number
    assert count(image.copy(menu.view.text_rect(2)), over(TEXT_PRIMARY[dark], fill)) == 0


@pytest.mark.parametrize("pressed", [False, True])
def test_item_of_the_look_of_windows_has_a_shape_behind_it(dark, looks, menus, pressed):
    looks("windows")
    use_dark(dark)
    menu = opened(menus())
    if pressed:
        press(menu, 1)
    else:
        move(menu, 1)
    image = seen(menu)
    fill = FILL[dark]
    shade = over((SUBTLE_TERTIARY if pressed else SUBTLE_SECONDARY)[dark], fill)
    assert shade != fill
    item = menu.view.item_rect(1)
    # 4 from the sides of the item, 2 from its top and bottom.
    shape = item.adjusted(4, 2, -4, -2)
    middle = shape.center().y()
    for x in (shape.left() + 1, shape.right() - 1):
        assert near(image.pixelColor(x, middle), shade), x
    for x in (shape.left() - 1, shape.right() + 1):
        assert image.pixelColor(x, middle) == fill, x
    for y in (shape.top() - 1, shape.bottom() + 1):
        assert image.pixelColor(item.center().x(), y) == fill, y
    # Its corners are of 4: its outermost point there is nearly as it was.
    assert ITEM_RADIUS == 4
    assert near(image.pixelColor(shape.topLeft()), fill, 3)
    assert near(image.pixelColor(shape.left() + 2, shape.top() + 2), shade, 4)
    # The others have nothing behind them.
    other = menu.view.item_rect(0).adjusted(4, 2, -4, -2)
    assert image.pixelColor(other.left() + 1, other.center().y()) == fill


def test_menu_is_painted_again_when_the_look_or_the_theme_changes(menus):
    menu = opened(menus())
    paints = Paints(menu.view)
    settle()
    before = paints.count
    for signal in (look_events.dark_changed, look_events.style_changed):
        signal.emit()
        settle()
        assert paints.count > before
        before = paints.count


def test_menu_is_painted_again_when_its_actions_change(menus):
    menu = opened(menus())
    paints = Paints(menu.view)
    settle()
    before = paints.count
    menu.actions()[0].setEnabled(False)
    settle()
    assert paints.count > before


def test_shadow_is_below_the_menu_and_darker_in_the_dark(menus):
    assert SHADOW_ALPHA == (0.14, 0.37)
    for dark in (False, True):
        use_dark(dark)
        menu = menus()
        menu.exec(QPoint(100, 100))
        shadow = menu.view.graphicsEffect()
        assert isinstance(shadow, QGraphicsDropShadowEffect)
        assert shadow.color().alphaF() == pytest.approx(SHADOW_ALPHA[dark], abs=0.01)
        assert shadow.color().rgb() == QColor(0, 0, 0).rgb()
        assert shadow.blurRadius() == 24
        assert (shadow.xOffset(), shadow.yOffset()) == (0, 6)
        # With room for it around the block: half of how far it spreads,
        # less above and more below, where it is.
        block = menu.view.geometry()
        assert (block.left(), block.top()) == (12, 6)
        assert menu.width() - block.right() - 1 == 12
        assert menu.height() - block.bottom() - 1 == 18
        menu.close()


@pytest.mark.parametrize("animated", [False, True])
def test_menu_slides_down_when_it_opens_if_windows_shows_animations(menus, monkeypatch, animated):
    monkeypatch.setattr(floating_window, "wants_animations", lambda: animated)
    menu = menus()
    menu.view.setGraphicsEffect(None)
    menu.exec(QPoint(100, 100))
    slide = menu._slide
    assert (slide.state() == QAbstractAnimation.State.Running) == animated
    left, top = SHADOW
    if animated:
        # ControlNormalAnimationDuration and ControlFastOutSlowInKeySpline,
        # which is fast at first.
        assert slide.duration() == SLIDE_MS == 250
        assert slide.easingCurve().valueForProgress(0.25) > 0.6
        assert slide.startValue() == QPoint(left, top - SLIDE) == QPoint(left, top - 12)
        assert slide.endValue() == QPoint(left, top)
        assert menu.view.pos().y() < top
        slide.setCurrentTime(SLIDE_MS)
    assert menu.view.pos() == QPoint(left, top)
    menu.close()
    # Not when told not to.
    assert slide.state() != QAbstractAnimation.State.Running
    menu.exec(QPoint(100, 100), animate=False)
    assert slide.state() != QAbstractAnimation.State.Running
    assert menu.view.pos() == QPoint(left, top)


@pytest.fixture
def button(app, menus):
    holder = QWidget()
    menu = menus()
    button = MenuButton("Menu", menu)
    button.setParent(holder)
    holder.resize(300, 200)
    button.move(20, 30)
    button.adjustSize()
    holder.show()
    settle()
    yield button
    holder.close()
    holder.deleteLater()


def test_menu_button_shows_its_menu_below_it(button):
    menu = button.menu()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    settle()
    assert menu.isVisible()
    assert menu.view.mapToGlobal(QPoint()) == button.mapToGlobal(QPoint(0, button.height()))


def test_menu_button_shows_its_menu_by_the_keys(button):
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    settle()
    assert button.menu().isVisible()


def test_menu_button_shows_its_menu_only_by_the_left_button(button):
    QTest.mouseClick(button, Qt.MouseButton.RightButton)
    settle()
    assert not button.menu().isVisible()


@pytest.mark.parametrize(("look", "room"), [("godraw", 19), ("windows", 8 + 12)])
def test_menu_button_has_room_for_its_arrow(looks, button, look, room):
    looks(look)
    plain = Button("Menu")
    try:
        assert button.sizeHint().width() - plain.sizeHint().width() == room
        assert button.sizeHint().height() == plain.sizeHint().height()
    finally:
        plain.deleteLater()


def arrow(dark, place, color, fill):
    """The arrow of the look, as it is drawn on what a button is filled with."""
    image = QImage(place.size(), QImage.Format.Format_RGB32)
    image.fill(fill)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(color.alphaF())
    LookIcon("ARROW_DOWN").render(painter, QRectF(0, 0, place.width(), place.height()), fill=color.name())
    painter.end()
    return image


def drawn(image):
    """Something is drawn on what a picture is filled with."""
    fill = image.pixelColor(0, 0)
    points = [(x, y) for x in range(image.width()) for y in range(image.height())]
    return sum(not near(image.pixelColor(*point), fill, 40) for point in points) > 3


def found_arrow(holder, button, place):
    for _ in range(3):
        QApplication.processEvents()
    return look_seen(holder, button).copy(place)


@pytest.mark.parametrize("state", ["normal", "hover", "pressed", "disabled"])
def test_arrow_of_a_menu_button_in_the_own_look_is_as_it_was(dark, looks, on_block, state):
    looks("godraw")
    button = MenuButton("Text", Menu())
    holder = on_block(button, dark)
    button.resize(button.sizeHint().width(), 32)
    hold(button, state)
    # 10 wide and high, 12 from its right side, in the color of the text.
    place = QRect(button.width() - 22, 11, 10, 10)
    found = found_arrow(holder, button, place)
    assert found == arrow(dark, place, button.ink(), found.pixelColor(0, 0))
    assert drawn(found)


@pytest.mark.parametrize("state", ["normal", "hover", "pressed", "disabled"])
def test_arrow_of_a_menu_button_in_the_look_of_windows_is_that_of_winui(
    dark, looks, on_block, state
):
    looks("windows")
    use_dark(dark)
    button = MenuButton("Text", Menu())
    holder = on_block(button, dark)
    button.resize(button.sizeHint().width(), 32)
    hold(button, state)
    # 12 wide and high, before the room at the right side of the text.
    place = QRect(button.width() - 11 - 12, 10, 12, 12)
    found = found_arrow(holder, button, place)
    # Fainter than the text, and more under the pointer, but as faint as
    # it when nothing can be done.
    color = {
        "normal": TEXT_SECONDARY,
        "hover": TEXT_TERTIARY,
        "pressed": TEXT_TERTIARY,
        "disabled": TEXT_DISABLED,
    }[state][dark]
    assert found == arrow(dark, place, color, found.pixelColor(0, 0))
    assert drawn(found)


def hold(button, state):
    """Put a button in a state: under the pointer, pressed or disabled."""
    if state == "hover":
        button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    elif state == "pressed":
        button.setDown(True)
    elif state == "disabled":
        button.setEnabled(False)
    button.update()
    assert button._state() == state



def many(menus, count=40):
    """A menu with more items than fit on the screen."""
    return menus([f"Item {number}" for number in range(count)])


def test_menu_of_a_button_near_the_bottom_opens_above_it_without_covering_it(app, menus):
    area = QGuiApplication.primaryScreen().availableGeometry()
    holder = QWidget()
    menu = menus()
    button = MenuButton("Menu", menu)
    button.setParent(holder)
    holder.setGeometry(100, area.bottom() + 1 - 60, 300, 60)
    button.move(20, 20)
    holder.show()
    settle()
    try:
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        settle()
        assert menu.isVisible()
        block = QRect(menu.view.mapToGlobal(QPoint()), menu.view.size())
        place = QRect(button.mapToGlobal(QPoint()), button.size())
        # Ending where the button begins.
        assert block.bottom() + 1 == place.top()
        assert not block.intersects(place)
        assert menu.view.height() == menu.view.full_height()
    finally:
        menu.close()
        holder.close()
        holder.deleteLater()


def test_menu_that_fits_on_neither_side_is_on_the_one_with_more_room(menus):
    area = QGuiApplication.primaryScreen().availableGeometry()
    for place, above, top, high in (
        # More room below: from the place to the end of the screen.
        (QPoint(100, 300), 280, 300, area.bottom() + 1 - 300),
        # More room above: from the top of the screen to where it may end.
        (QPoint(100, 600), 580, area.top(), 580 - area.top()),
    ):
        menu = many(menus)
        menu.view.setGraphicsEffect(None)
        menu.exec(place, above=above)
        settle()
        block = QRect(menu.view.mapToGlobal(QPoint()), menu.view.size())
        assert (block.top(), block.height()) == (top, high)
        assert area.contains(block)
        assert menu.view.full_height() > high
        menu.close()


def test_every_item_of_a_menu_that_does_not_fit_can_be_reached_by_the_wheel(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    last = len(menu.actions()) - 1
    assert not view.inner_rect().contains(view.item_rect(last))
    for _ in range(100):
        wheel = QWheelEvent(
            QPointF(view.rect().center()), QPointF(view.mapToGlobal(view.rect().center())),
            QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
        )
        QApplication.sendEvent(view, wheel)
    # At the end, and no further.
    assert view.item_rect(last).bottom() == view.inner_rect().bottom()
    done = chosen(menu)
    press(menu, last)
    release(menu, last)
    assert done == [f"Item {last}"]


def test_keys_scroll_the_menu_to_the_item_they_show(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    QTest.keyClick(menu, Qt.Key.Key_Up)
    assert menu.current == len(menu.actions()) - 1
    assert view.inner_rect().contains(view.item_rect(menu.current))
    for _ in range(len(menu.actions()) - 1):
        QTest.keyClick(menu, Qt.Key.Key_Up)
        assert view.inner_rect().contains(view.item_rect(menu.current)), menu.current
    assert menu.current == 0 and view.offset == 0


def test_menu_scrolls_while_the_pointer_is_near_an_end_with_more_items(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    inner = view.inner_rect()

    def point(y):
        send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(QPoint(30, y)), Qt.MouseButton.NoButton)

    # Not at the top, where there are none.
    point(inner.top() + 1)
    QTest.qWait(3 * SCROLL_MS)
    assert view.offset == 0
    point(inner.bottom() - 1)
    QTest.qWait(3 * SCROLL_MS)
    assert view.offset > 0
    # Not in the middle.
    point(inner.center().y())
    stopped = view.offset
    QTest.qWait(3 * SCROLL_MS)
    assert view.offset == stopped
    point(inner.top() + 1)
    QTest.qWait(3 * SCROLL_MS)
    assert view.offset < stopped
    # Nor once the pointer has left the menu, near an end.
    point(inner.bottom() - 1)
    QApplication.sendEvent(view, QEvent(QEvent.Type.Leave))
    stopped = view.offset
    QTest.qWait(3 * SCROLL_MS)
    assert view.offset == stopped


def test_menu_whose_items_all_fit_does_not_try_to_scroll(menus):
    menu = opened(menus())
    view = menu.view
    send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(QPoint(30, view.height() - 3)), Qt.MouseButton.NoButton)
    assert not view._scroller.isActive()


def test_menu_opens_scrolled_to_its_top_again(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    menu.view.scroll_by(100)
    assert menu.view.offset == 100
    menu.close()
    opened(menu, QPoint(100, 300))
    assert menu.view.offset == 0
    assert menu.view.item_rect(0).top() == menu.view.inner_rect().top()


@pytest.mark.parametrize("look", ["godraw", "windows"])
def test_menu_that_scrolls_shows_where_it_is_and_items_stay_between_its_ends(looks, menus, look):
    looks(look)
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    image = seen(menu)
    # Beside the items.
    fill = image.pixelColor(3, view.inner_rect().center().y())
    # A bar at the right side, at the top while it is not scrolled.
    side = image.width() - 3
    assert image.pixelColor(side, view.inner_rect().top() + 2) != fill
    assert image.pixelColor(side, view.inner_rect().bottom() - 2) == fill
    view.scroll_by(view.item_height() // 2)
    image = seen(menu)
    # The pointer is at no item there, though the first is behind it.
    send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(QPoint(30, 1)), Qt.MouseButton.NoButton)
    assert view.item_rect(0).contains(QPoint(30, 1)) and menu.current is None
    QApplication.sendEvent(view, QEvent(QEvent.Type.Leave))
    # No text over the ends of the block.
    for y in (1, image.height() - 2):
        assert all(image.pixelColor(x, y) == image.pixelColor(image.width() // 2, y) for x in range(20, 60)), y
    # The bar is at the bottom once it is scrolled to the end.
    view.scroll_by(view.full_height())
    image = seen(menu)
    assert image.pixelColor(side, view.inner_rect().top() + 2) == fill
    assert image.pixelColor(side, view.inner_rect().bottom() - 2) != fill
    # And none of that bar where all items fit.
    small = opened(menus())
    image = seen(small)
    assert image.pixelColor(image.width() - 3, small.view.inner_rect().top() + 2) == image.pixelColor(image.width() // 2, 3)


def with_keys(menus, icons=True):
    """A menu whose items have keys, and icons but for the last."""
    menu = menus(())
    for number, (text, icon) in enumerate((("Cut", "CUT"), ("Copy", "COPY"), ("Select all", None))):
        keys = QKeySequence(("Ctrl+X", "Ctrl+C", "Ctrl+A")[number])
        menu.add_action(text, icon if icons else None, keys)
    return menu


def drawn_keys(menu, number, color):
    """Where the keys of an item are, as they are and as they would be drawn
    in their place, on what is behind them."""
    image = seen(menu)
    place = menu.view.keys_rect(number)
    keys = menu.actions()[number].shortcut().toString()
    # Only where the keys are, and not the text before them.
    place.setLeft(place.right() - QFontMetrics(make_font(12)).horizontalAdvance(keys) - 2)
    part = image.copy(place)
    part.fill(image.pixelColor(place.right(), place.top()))
    painter = QPainter(part)
    painter.setFont(make_font(12))
    painter.setPen(color)
    painter.drawText(QRect(QPoint(), place.size()), menu.view.keys_align(), keys)
    painter.end()
    return image.copy(place), part


@pytest.mark.parametrize("look", ["godraw", "windows"])
def test_keys_of_an_item_are_after_its_text(dark, looks, menus, look):
    looks(look)
    use_dark(dark)
    menu = opened(with_keys(menus))
    view = menu.view
    texts = max(view.fontMetrics().horizontalAdvance(action.text()) for action in menu.actions())
    keys = max(QFontMetrics(make_font(12)).horizontalAdvance(t) for t in ("Ctrl+X", "Ctrl+C", "Ctrl+A"))
    if look == "godraw":
        # Measured in pictures of the menus of before: no icons, 23 between
        # the texts and the keys, and 21 after them.
        assert view.width() == 20 + texts + 23 + keys + 21
        assert view.keys_rect(0) == QRect(20, view.item_rect(0).top(), view.width() - 41, 28)
        # In the middle of the item, like its text.
        assert view.keys_align() == Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        color = QColor(OWN_SECONDARY[dark])
    else:
        # Room for the icons, 24 before the keys, which are at the bottom of
        # the line of the text.
        assert view.width() == 16 + 28 + texts + 24 + keys + 16
        text = view.text_rect(0)
        assert view.keys_rect(0) == QRect(44, text.top(), view.width() - 16 - 44, text.height())
        assert view.keys_align() & Qt.AlignmentFlag.AlignBottom
        color = TEXT_SECONDARY[dark]
    for number in range(3):
        found, wanted = drawn_keys(menu, number, color)
        assert found == wanted, number


@pytest.mark.parametrize("look", ["godraw", "windows"])
def test_keys_of_an_item_that_can_not_be_done_are_fainter(looks, menus, look):
    looks(look)
    menu = with_keys(menus)
    menu.actions()[1].setEnabled(False)
    opened(menu)
    if look == "godraw":
        # As faint as its text.
        color = QColor(OWN_INK[0])
        color.setAlpha(round(255 * 0.36))
    else:
        color = TEXT_DISABLED[0]
    found, wanted = drawn_keys(menu, 1, color)
    assert found == wanted


def test_menu_without_keys_or_icons_is_as_wide_as_before(looks, menus):
    for look, room in (("godraw", 42), ("windows", 32)):
        looks(look)
        menu = opened(with_keys(menus, icons=False))
        for action in menu.actions():
            action.setShortcut(QKeySequence())
        menu.close()
        opened(menu)
        widest = max(menu.view.fontMetrics().horizontalAdvance(a.text()) for a in menu.actions())
        assert menu.view.width() == widest + room


@pytest.mark.parametrize("enabled", [True, False])
def test_icons_are_drawn_before_the_texts_in_the_look_of_windows(dark, looks, menus, enabled):
    looks("windows")
    use_dark(dark)
    menu = with_keys(menus)
    menu.actions()[0].setEnabled(enabled)
    opened(menu)
    view = menu.view
    place = view.icon_rect(0)
    # In the middle of the item.
    assert place == QRectF(16, view.item_rect(0).top() + (view.item_height() - 16) // 2, 16, 16)
    image = seen(menu)
    found = image.copy(place.toRect())
    wanted = QImage(found)
    wanted.fill(FILL[dark])
    painter = QPainter(wanted)
    color = (TEXT_PRIMARY if enabled else TEXT_DISABLED)[dark]
    painter.setOpacity(color.alphaF())
    draw_windows_icon("CUT", color.name(), painter, QRectF(0, 0, 16, 16))
    painter.end()
    assert found == wanted
    assert drawn(found)
    # None where an item has none.
    assert image.copy(view.icon_rect(2).toRect()) == blank(found, FILL[dark])


def blank(like, color):
    image = QImage(like)
    image.fill(color)
    return image


def test_own_look_shows_no_icons(looks, menus):
    looks("godraw")
    menu = opened(with_keys(menus))
    assert not menu.view.has_icons()
    assert menu.view.text_left() == 20


@pytest.mark.parametrize(
    ("name", "code"), [("CUT", 0xE8C6), ("COPY", 0xE8C8), ("PASTE", 0xE77F), ("UNDO", 0xE7A7)]
)
def test_icons_of_the_menu_of_a_field_are_glyphs_of_windows_as_large_as_their_box(app, name, code):
    def picture(draw):
        image = QImage(16, 16, QImage.Format.Format_ARGB32)
        image.fill(QColor("white"))
        painter = QPainter(image)
        draw(painter)
        painter.end()
        return image

    def glyph(painter):
        # The icon font of Windows 11, at 16, like FontIcon in WinUI.
        font = QFont()
        font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        font.setPixelSize(16)
        painter.setFont(font)
        painter.setPen(QColor("black"))
        painter.drawText(QRectF(0, 0, 16, 16), Qt.AlignmentFlag.AlignCenter, chr(code))

    found = picture(lambda painter: draw_windows_icon(name, "#000000", painter, QRectF(0, 0, 16, 16)))
    assert found == picture(glyph)
    assert drawn(found)


def wheel(view, at, notches):
    event = QWheelEvent(
        QPointF(at), QPointF(view.mapToGlobal(at)), QPoint(), QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )
    QApplication.sendEvent(view, event)


def test_item_under_the_pointer_is_shown_while_the_menu_scrolls_under_it(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    done = chosen(menu)
    # The pointer stays still near the bottom while the items scroll.
    spot = QPoint(30, view.inner_rect().bottom() - 1)
    send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(spot), Qt.MouseButton.NoButton)
    QTest.qWait(4 * SCROLL_MS)
    assert view.offset > 0
    assert menu.current == view.row_at(spot)
    QTest.keyClick(menu, Qt.Key.Key_Return)
    assert done == [f"Item {view.row_at(spot)}"]


def test_item_under_the_pointer_is_shown_once_the_wheel_scrolled(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    spot = view.inner_rect().center()
    send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(spot), Qt.MouseButton.NoButton)
    before = menu.current
    wheel(view, spot, -2)
    assert view.offset == 2 * view.item_height()
    assert menu.current == view.row_at(spot) == before + 2


def test_menu_is_painted_again_when_it_scrolls(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    paints = Paints(menu.view)
    settle()
    before = paints.count
    menu.view.scroll_by(5)
    settle()
    assert paints.count > before


def test_menu_stops_scrolling_once_it_is_closed(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    spot = QPoint(30, view.inner_rect().bottom() - 1)
    send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(spot), Qt.MouseButton.NoButton)
    assert view._scroller.isActive()
    QTest.keyClick(menu, Qt.Key.Key_Escape)
    assert not view._scroller.isActive()
    opened(menu, QPoint(100, 300))
    QTest.qWait(3 * SCROLL_MS)
    assert view.offset == 0


def test_menu_scrolls_by_an_item_only_near_its_ends(menus):
    menu = many(menus)
    opened(menu, QPoint(100, 300))
    view = menu.view
    inner, near = view.inner_rect(), view.item_height() // 2

    def toward(y):
        send_mouse(view, QEvent.Type.MouseMove, view.mapToGlobal(QPoint(30, y)), Qt.MouseButton.NoButton)
        return view._scroller.isActive()

    # Half an item from the bottom, not yet.
    assert not toward(inner.bottom() - near)
    assert toward(inner.bottom() - near + 1)
    # Each time by an item.
    view._scroller.timeout.emit()
    assert view.offset == view.item_height()
    view._scroller.timeout.emit()
    assert view.offset == 2 * view.item_height()
    assert not toward(inner.top() + near)
    assert toward(inner.top() + near - 1)
    view._scroller.timeout.emit()
    assert view.offset == view.item_height()
    QApplication.sendEvent(view, QEvent(QEvent.Type.Leave))


def test_menu_is_below_the_place_where_it_just_fits_there_or_above_where_it_just_fits_there(menus):
    area = QGuiApplication.primaryScreen().availableGeometry()
    menu = many(menus, 10)
    menu.fit()
    full = menu.view.height()
    end = area.bottom() + 1
    # Just as much room below, though there is more above.
    opened(menu, QPoint(100, end - full))
    assert end - full - area.top() > full
    assert menu.view.mapToGlobal(QPoint()).y() == end - full
    assert menu.view.height() == full
    menu.close()
    # One less below, and just as much above.
    menu.exec(QPoint(100, end - full + 1), above=area.top() + full)
    assert menu.view.mapToGlobal(QPoint()).y() == area.top()
    assert menu.view.height() == full
    menu.close()


def test_menu_that_fits_on_neither_side_is_below_where_they_are_as_large(menus):
    area = QGuiApplication.primaryScreen().availableGeometry()
    middle = area.top() + area.height() // 2
    room = area.bottom() + 1 - middle
    # As much room above, up to the middle, as below it.
    assert middle - area.top() == room
    menu = many(menus)
    menu.exec(QPoint(100, middle), above=middle)
    block = QRect(menu.view.mapToGlobal(QPoint()), menu.view.size())
    assert (block.top(), block.height()) == (middle, room)
    assert menu.view.full_height() > room
