"""The main window in the own look of GoDraw: its background, the names of
its pages, the cards of settings, and their switches."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QEnterEvent,
    QFont,
    QImage,
    QPainter,
    QPalette,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

import godraw.main_window
from godraw.controls import SettingBlock, Switch, setting_card
from godraw.icons import LookIcon
from godraw.main_window import MainWindow
from godraw.navigation import PageButton
from godraw.settings import STYLES, Settings
from godraw.theme import (
    accent,
    background,
    block,
    ink,
    on_accent,
    secondary_colors,
    text_colors,
    use_style,
)
from helpers import contrast, send_mouse
from test_focus import Painted
from test_own_look import furthest, near, over, seen, shot

WINDOWS_BACKGROUND = "#f3f3f3", "#202020"
OWN_BACKGROUND = "#f0ede7", "#141312"
OWN_BLOCK = "#fbfaf7", "#1f1d1b"
PAGES = ["records", "options", "timing", "floating", "texts"]
# Of the cards of settings of the library: their titles and hints.
WINDOWS_TEXT = "#000000", "#ffffff"
ARGB = QColor.NameFormat.HexArgb
# TextFillColorSecondary of WinUI.
WINDOWS_HINT = "#9e000000", "#c5ffffff"
LEFT = Qt.MouseButton.LeftButton
MEDIUM = QFont.Weight.Medium


def make(tmp_path):
    return MainWindow(Settings(tmp_path / "settings.ini"), lambda limit: [])


def discard(window):
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def main_window(app, tmp_path):
    window = make(tmp_path)
    window.show()
    for _ in range(3):
        QApplication.processEvents()
    yield window
    discard(window)
    use_style("windows")


@pytest.fixture
def look(main_window):
    """Change the look of the window, until the test ends."""

    def change(name):
        use_style(name)
        main_window.restyle()
        for _ in range(3):
            QApplication.processEvents()

    yield change
    use_style("windows")


@pytest.fixture
def pointer(monkeypatch):
    """Let Qt say that the pointer is on this point of a widget."""

    def put(widget, point):
        spot = widget.mapToGlobal(point)
        monkeypatch.setattr(QCursor, "pos", lambda *screen: spot)

    return put


def names(main_window):
    return [main_window.navigation.widget(name) for name in PAGES]


def color_at(main_window, item, x, y):
    return shot(main_window).pixelColor(item.mapTo(main_window, QPoint(x, y)))


def test_background_of_the_main_window_is_that_of_the_look(dark, main_window, look):
    # Below the names of the pages.
    corner = QPoint(3, main_window.height() - 3)
    assert background(dark, 0).name() == WINDOWS_BACKGROUND[dark]
    assert shot(main_window).pixelColor(corner).name() == WINDOWS_BACKGROUND[dark]
    look("godraw")
    assert shot(main_window).pixelColor(corner).name() == OWN_BACKGROUND[dark]
    look("windows")
    assert shot(main_window).pixelColor(corner).name() == WINDOWS_BACKGROUND[dark]


def test_name_of_the_open_page_is_on_a_block_in_the_own_look(dark, main_window, look):
    opened, other = names(main_window)[:2]
    assert opened.isSelected and not other.isSelected
    right = opened.width() - 5
    # Windows has a line in its accent at the left of the name.
    line = color_at(main_window, opened, 1, 18)
    assert line.name() not in (WINDOWS_BACKGROUND[dark], OWN_BLOCK[dark])
    look("godraw")
    for x in (1, right):
        assert color_at(main_window, opened, x, 18).name() == OWN_BLOCK[dark]
    # Its corners are rounder than those of Windows, with a radius of 10:
    # next to each other, a point that is outside and one that is inside.
    last = opened.width() - 1
    for x, y in ((2, 2), (last - 2, 2), (2, 33), (last - 2, 33)):
        outside = color_at(main_window, opened, x, y)
        assert near(outside, background(dark, 0), 2), (x, y)
    for x, y in ((3, 3), (last - 3, 3), (3, 32), (last - 3, 32)):
        assert color_at(main_window, opened, x, y).name() == OWN_BLOCK[dark]
    # The other names have nothing behind them.
    for x in (1, right):
        assert color_at(main_window, other, x, 18).name() == OWN_BACKGROUND[dark]


def mark_of(dark):
    """What is behind the name of a page under the pointer."""
    return ink(dark, 3 if dark else 6)


def test_name_under_the_pointer_is_marked_in_the_own_look(
    dark, main_window, look, pointer
):
    opened, other = names(main_window)[:2]
    look("godraw")
    right, middle = other.width() - 5, QPointF(60, 18)
    under = over(mark_of(dark), background(dark, 0))
    # Where it is dark, a block is hardly lighter than what is behind it,
    # and the mark is between them.
    assert not near(under, block(dark, 0), 3)
    assert not near(under, background(dark, 0), 3)
    pointer(other, middle.toPoint())
    QApplication.sendEvent(other, QEnterEvent(middle, middle, middle))
    QApplication.processEvents()
    assert near(color_at(main_window, other, right, 18), under, 1)
    assert color_at(main_window, other, 2, 2).name() == OWN_BACKGROUND[dark]
    # Also on its outermost points, but not beside it.
    for x, y, marked in ((0, 18, True), (-1, 18, False), (60, 35, True), (60, 36, False)):
        pointer(other, QPoint(x, y))
        other.update()
        QApplication.processEvents()
        found = color_at(main_window, other, right, 18)
        assert near(found, under, 1) == marked, (x, y)
    # The one of the open page stays as it is.
    pointer(opened, middle.toPoint())
    QApplication.sendEvent(opened, QEnterEvent(middle, middle, middle))
    QApplication.processEvents()
    assert color_at(main_window, opened, right, 18).name() == OWN_BLOCK[dark]
    for item in (other, opened):
        QApplication.sendEvent(item, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert color_at(main_window, other, right, 18).name() == OWN_BACKGROUND[dark]


def test_mark_of_a_name_does_not_stay_without_the_pointer(
    dark, main_window, look, pointer
):
    other = names(main_window)[1]
    look("godraw")
    right, middle = other.width() - 5, QPointF(60, 18)
    pointer(other, middle.toPoint())
    # The pointer can be there on another window, which is over this one.
    other.update()
    QApplication.processEvents()
    assert not other.isEnter
    assert color_at(main_window, other, right, 18).name() == OWN_BACKGROUND[dark]
    QApplication.sendEvent(other, QEnterEvent(middle, middle, middle))
    QApplication.processEvents()
    assert color_at(main_window, other, right, 18).name() != OWN_BACKGROUND[dark]
    # The pointer leaves while the window is hidden, or behind a message:
    # nothing tells the name.
    pointer(main_window, QPoint(500, 300))
    main_window.update()
    QApplication.processEvents()
    assert other.isEnter
    assert color_at(main_window, other, right, 18).name() == OWN_BACKGROUND[dark]
    look("windows")
    assert color_at(main_window, other, right, 18).name() == WINDOWS_BACKGROUND[dark]


def test_pressed_name_is_fainter_in_the_own_look(dark, main_window, look, pointer):
    other = names(main_window)[1]
    look("godraw")
    right, middle = other.width() - 5, QPointF(60, 18)
    pointer(other, middle.toPoint())
    QApplication.sendEvent(other, QEnterEvent(middle, middle, middle))
    QTest.mousePress(other, LEFT)
    QApplication.processEvents()
    # Like the library: everything of it covers 7 of 10 parts.
    mark = mark_of(dark)
    mark.setAlphaF(mark.alphaF() * 0.7)
    pressed = color_at(main_window, other, right, 18)
    assert near(pressed, over(mark, background(dark, 0)), 1)
    # Released outside of it, which opens nothing.
    QTest.mouseRelease(other, LEFT, pos=QPoint(-20, -20))
    QApplication.processEvents()
    assert not other.isSelected
    released = color_at(main_window, other, right, 18)
    assert near(released, over(mark_of(dark), background(dark, 0)), 1)
    assert released != pressed


def mostly(color, behind, line):
    """Whether a color is that of a thin line over what is behind it,
    where the line covers more than half of the point."""
    channels = zip(color.getRgb()[:3], behind.getRgb()[:3], line.getRgb()[:3])
    parts = [
        (got - start) / (end - start)
        for got, start, end in channels
        if abs(end - start) > 40
    ]
    return bool(parts) and 0.5 < min(parts) and max(parts) < 1.05


def written(item, selected, dark, icon=None):
    """How the name of a page is written in the own look: only the room of
    the name without its icon, or all of it."""
    image = QImage(item.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(background(dark, 0))
    painter = QPainter(image)
    hints = QPainter.RenderHint
    painter.setRenderHints(hints.Antialiasing | hints.TextAntialiasing)
    if selected:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(block(dark, 0))
        painter.drawRoundedRect(item.rect(), 10, 10)
    font = QFont(item.font())
    if selected:
        # The fonts of the tests are as heavy at any weight.
        font.setWeight(MEDIUM)
    painter.setFont(font)
    color = (text_colors() if selected else secondary_colors())[dark]
    if icon:
        icon.render(painter, QRectF(11.5, 10, 16, 16), fill=color.name())
    painter.setPen(color)
    room = QRectF(44, 0, item.width() - 57, item.height())
    painter.drawText(room, Qt.AlignmentFlag.AlignVCenter, item.text())
    painter.end()
    return image if icon else image.copy(room.toRect())


def differences(found, expected):
    assert found.size() == expected.size()
    return [
        (x, y)
        for x in range(found.width())
        for y in range(found.height())
        if not near(found.pixelColor(x, y), expected.pixelColor(x, y), 2)
    ]


def test_names_of_pages_are_written_as_the_own_look_has_them(dark, main_window, look):
    opened, other = names(main_window)[:2]
    look("godraw")
    image = shot(main_window)
    for item, selected in ((opened, True), (other, False)):
        expected = written(item, selected, dark)
        place = QRect(44, 0, item.width() - 57, item.height())
        found = image.copy(place.translated(item.mapTo(main_window, QPoint())))
        different = [
            (x, y)
            for x in range(place.width())
            for y in range(place.height())
            if not near(found.pixelColor(x, y), expected.pixelColor(x, y), 2)
        ]
        assert different == [], selected
        # The same with the other color is not what is drawn.
        assert written(item, not selected, dark) != expected
        assert item.name_font().weight() == (MEDIUM if selected else item.font().weight())
        assert item.name_font().pixelSize() == item.font().pixelSize() == 14
    look("windows")
    assert opened.name_font() == opened.font()


def test_names_of_pages_are_drawn_with_their_icons_where_windows_has_them(
    dark, main_window, look
):
    opened, other = names(main_window)[:2]
    look("godraw")
    image = shot(main_window)
    for item, selected, icon in (
        (opened, True, LookIcon("HISTORY")),
        (other, False, LookIcon("TAG")),
    ):
        place = QRect(item.mapTo(main_window, QPoint()), item.size())
        expected = written(item, selected, dark, icon)
        assert differences(image.copy(place), expected) == [], selected
        # The icon is a part of what is compared: 16 wide, 11.5 from the left.
        without = written(item, selected, dark)
        room = QRect(44, 0, item.width() - 57, item.height())
        assert expected.copy(room) == without
        pin = LookIcon("PIN")
        drawn = differences(expected, written(item, selected, dark, pin))
        # The lines leave a little room at the sides of that.
        assert 11 <= min(x for x, _ in drawn) <= 15
        assert 23 <= max(x for x, _ in drawn) <= 28


def test_name_of_a_page_is_written_in_the_font_that_it_tells(
    main_window, look, monkeypatch
):
    opened = names(main_window)[0]
    look("godraw")
    room = QRect(opened.mapTo(main_window, QPoint(44, 0)), opened.size())
    before = shot(main_window).copy(room)

    def larger(item):
        font = QFont(item.font())
        font.setPixelSize(20)
        return font

    monkeypatch.setattr(PageButton, "name_font", larger)
    opened.update()
    QApplication.processEvents()
    assert shot(main_window).copy(room) != before


def test_icons_of_pages_have_the_color_of_their_names(dark, main_window, look):
    opened, other = names(main_window)[:2]
    look("godraw")
    image = shot(main_window)
    for item, colors in ((opened, text_colors()), (other, secondary_colors())):
        behind = (block if item is opened else background)(dark, 0)
        corner = item.mapTo(main_window, QPoint(11, 10))

        def strength(point, behind=behind):
            color = image.pixelColor(point)
            return sum(abs(a - b) for a, b in zip(color.getRgb(), behind.getRgb()))

        points = [corner + QPoint(x, y) for x in range(17) for y in range(16)]
        # Where it is drawn most.
        strongest = max(points, key=strength)
        # The lines of the icons are as thin as a point.
        assert mostly(image.pixelColor(strongest), behind, colors[dark]), item.text()


def test_open_page_is_shown_at_once_in_the_own_look(main_window, look):
    navigation = main_window.navigation
    records, options, timing = names(main_window)[:3]
    look("godraw")
    QTest.mouseClick(options, LEFT)
    assert options.isSelected and not records.isSelected
    assert navigation.indicator.isHidden()
    assert main_window.pages.currentWidget() is main_window.options
    # The line of Windows still moves to the other name.
    look("windows")
    QTest.mouseClick(timing, LEFT)
    assert navigation.indicator.isVisible()
    QTest.qWait(700)
    assert timing.isSelected and navigation.indicator.isHidden()


def test_window_that_opens_in_the_own_look_has_its_names(app, tmp_path):
    use_style("godraw")
    try:
        window = make(tmp_path)
        assert not window.navigation.animated
        discard(window)
    finally:
        use_style("windows")
    window = make(tmp_path)
    assert window.navigation.animated
    discard(window)


def test_names_of_pages_are_drawn_again_when_the_look_changes(main_window, look):
    opened = names(main_window)[0]
    painted = Painted(opened)
    look("godraw")
    assert painted.area == opened.rect()
    painted.area = QRect()
    look("windows")
    assert painted.area == opened.rect()


def test_main_window_of_the_look_of_windows_is_drawn_as_before(
    dark, main_window, look
):
    before = shot(main_window)
    look("godraw")
    assert shot(main_window) != before
    look("windows")
    assert shot(main_window) == before


def open_page(main_window, name):
    """Click the name of a page, in the own look, which shows it at once."""
    QTest.mouseClick(main_window.navigation.widget(name), LEFT)
    for _ in range(3):
        QApplication.processEvents()
    assert main_window.pages.currentWidget() is getattr(main_window, name)


def test_pages_are_made_again_when_the_look_changes(main_window, look):
    look("godraw")
    open_page(main_window, "floating")
    for name in ("windows", "godraw"):
        before = {page: getattr(main_window, page) for page in PAGES}
        look(name)
        after = {page: getattr(main_window, page) for page in PAGES}
        assert not [page for page in PAGES if after[page] is before[page]]
        # The same page is open, and only the new ones are there.
        assert main_window.pages.currentWidget() is main_window.floating
        assert main_window.pages.count() == len(PAGES)
        assert names(main_window)[3].isSelected


def test_new_window_makes_its_pages_once(app, tmp_path, monkeypatch):
    made = []

    class Counted(godraw.main_window.FloatingPage):
        def __init__(self, *args):
            super().__init__(*args)
            made.append(self)

    monkeypatch.setattr(godraw.main_window, "FloatingPage", Counted)
    window = make(tmp_path)
    assert made == [window.floating]
    window.restyle()
    assert made[1:] == [window.floating]
    discard(window)


def test_cards_of_settings_are_blocks_in_the_own_look(dark, main_window, look):
    look("godraw")
    open_page(main_window, "floating")
    cards = main_window.floating.findChildren(SettingBlock)
    assert len(cards) == 4
    card = cards[0]
    right, bottom = card.width() - 1, card.height() - 1
    assert bottom == 69
    # Without a line: also their outermost points have the color.
    for x, y in ((0, 35), (right, 35), (300, 0), (300, bottom)):
        assert color_at(main_window, card, x, y).name() == OWN_BLOCK[dark], (x, y)
    # With a radius of 14: next to each other, a point that is outside and
    # one that is inside.
    for x, y in ((3, 3), (right - 3, 3), (3, bottom - 3), (right - 3, bottom - 3)):
        outside = color_at(main_window, card, x, y)
        assert near(outside, background(dark, 0), 2), (x, y)
    for x, y in ((4, 4), (right - 4, 4), (4, bottom - 4), (right - 4, bottom - 4)):
        inside = color_at(main_window, card, x, y)
        assert near(inside, block(dark, 0), 2), (x, y)
    # Its round corners are smooth: some points have a color between.
    image, corner = shot(main_window), card.mapTo(main_window, QPoint())
    between = [
        point
        for point in (corner + QPoint(x, y) for x in range(14) for y in range(14))
        if not near(image.pixelColor(point), background(dark, 0), 3)
        and not near(image.pixelColor(point), block(dark, 0), 3)
    ]
    assert between
    # The card of Windows leaves its outermost points to the page.
    look("windows")
    card = main_window.floating.findChildren(SettingBlock)[0]
    for x, y in ((0, 35), (5, 5)):
        found = color_at(main_window, card, x, y).name()
        assert found not in (OWN_BLOCK[dark], OWN_BACKGROUND[dark]), (x, y)
    assert color_at(main_window, card, 0, 0).name() == WINDOWS_BACKGROUND[dark]


def colors_of(card, dark):
    """The colors of the title, the hint and the icon of a card of settings."""
    found = []
    for label in (card.titleLabel, card.contentLabel):
        label.ensurePolished()
        found.append(label.palette().color(QPalette.ColorRole.WindowText).name(ARGB))
    image, place = shot(card), card.iconLabel.geometry()
    behind = image.pixelColor(place.left() - 3, place.center().y()).getRgb()

    def strength(point):
        return sum(abs(a - b) for a, b in zip(image.pixelColor(point).getRgb(), behind))

    points = [
        QPoint(x, y)
        for x in range(place.left(), place.right() + 1)
        for y in range(place.top(), place.bottom() + 1)
    ]
    # Where the icon is drawn most.
    return (*found, image.pixelColor(max(points, key=strength)))


def test_texts_and_icons_of_cards_have_the_colors_of_the_look(dark, app, look):
    def card():
        made = setting_card("timing.focus", "PIN", [])
        assert made.contentLabel.text()
        made.show()
        QApplication.processEvents()
        return made

    windows = card()
    *texts, icon = colors_of(windows, dark)
    assert texts == [QColor(WINDOWS_TEXT[dark]).name(ARGB), WINDOWS_HINT[dark]]
    # Black or white.
    assert near(icon, QColor(WINDOWS_TEXT[dark]), 12)
    assert windows.contentLabel.font().pixelSize() == 12
    assert windows.iconLabel.size().width() == 16
    use_style("godraw")
    own = card()
    *texts, icon = colors_of(own, dark)
    assert texts == [text_colors()[dark].name(ARGB), secondary_colors()[dark].name(ARGB)]
    # Lines as thin as a point, on a block.
    assert mostly(icon, block(dark, 0), text_colors()[dark])
    assert not near(icon, QColor(WINDOWS_TEXT[dark]), 12)
    # As large as those of Windows.
    assert own.contentLabel.font().pixelSize() == 12
    assert own.titleLabel.font().pixelSize() == 14
    assert own.height() == windows.height() == 70
    for made in (windows, own):
        made.close()
        made.deleteLater()


def test_window_that_opens_in_the_own_look_has_blocks(dark, app, tmp_path):
    use_style("godraw")
    try:
        window = make(tmp_path)
        window.show()
        open_page(window, "texts")
        card = window.texts.findChildren(SettingBlock)[0]
        assert color_at(window, card, 0, 35).name() == OWN_BLOCK[dark]
        discard(window)
    finally:
        use_style("windows")


@pytest.mark.parametrize("gap", [0, 60])
@pytest.mark.parametrize("name", STYLES)
def test_knob_of_a_switch_ends_where_two_quick_clicks_leave_it(app, name, gap):
    use_style(name)
    try:
        for checked, place in ((True, 25), (False, 5)):
            switch = Switch("a switch")
            switch.setChecked(checked)
            switch.show()
            QTest.qWait(200)
            assert switch.indicator.sliderX == place
            # The second one while the knob still moves for the first one.
            switch.indicator.toggle()
            if gap:
                QTest.qWait(gap)
            switch.indicator.toggle()
            QTest.qWait(300)
            assert switch.isChecked() == checked
            assert switch.indicator.sliderX == place
            switch.close()
            switch.deleteLater()
    finally:
        use_style("windows")


@pytest.fixture
def on_block(app):
    """Show a widget on what has the color of a block, until the test ends."""
    holders = []

    def show(widget, dark):
        holder = QWidget()
        palette = holder.palette()
        palette.setColor(QPalette.ColorRole.Window, block(dark, 0))
        holder.setPalette(palette)
        holder.setAutoFillBackground(True)
        holder.resize(200, 60)
        widget.setParent(holder)
        widget.move(10, 10)
        holder.show()
        # Until the knob of a switch is where it belongs.
        QTest.qWait(200)
        holders.append(holder)
        return holder

    yield show
    for holder in holders:
        holder.close()
        holder.deleteLater()
    use_style("windows")


def faded(color, part, behind):
    """A color of which only a part covers what is behind it."""
    color = QColor(color)
    color.setAlphaF(color.alphaF() * part)
    return over(color, behind)


@pytest.mark.parametrize("enabled", [True, False], ids=["enabled", "disabled"])
@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
def test_switches_are_drawn_as_the_own_look_has_them(dark, on_block, checked, enabled):
    use_style("godraw")
    switch = Switch("a switch")
    switch.setChecked(checked)
    switch.setEnabled(enabled)
    holder = on_block(switch, dark)
    indicator = switch.indicator
    assert indicator.size().width() == 42 and indicator.size().height() == 22
    image, behind = seen(holder, indicator), block(dark, 0)
    # What is disabled is fainter.
    part = 1 if enabled else 0.4
    # Without a line: of the accent, or a little of the color of the text.
    track = faded(accent() if checked else ink(dark, 14), part, behind)
    knob = faded(knob_of(dark, checked), part, track)
    # The knob is 16 wide, 3 from the end that it is at.
    middle = 31 if checked else 11
    for x, y in ((middle, 11), (middle - 7, 11), (middle + 6, 11), (middle, 4), (middle, 17)):
        assert near(image.pixelColor(x, y), knob, 2), (x, y)
    around = ((middle - 9, 11), (middle + 9, 11), (middle, 1), (middle, 20))
    other_end = 11 if checked else 31
    for x, y in (*around, (other_end, 11), (other_end - 8, 11), (other_end + 8, 11)):
        assert near(image.pixelColor(x, y), track, 2), (x, y)
    # Its ends are half circles.
    outside = ((1, 1), (40, 1), (1, 20), (40, 20), (0, 3), (41, 18))
    for x, y in (*outside, (2, 2), (39, 2), (2, 19), (39, 19)):
        assert near(image.pixelColor(x, y), behind, 2), (x, y)
    for x, y in ((4, 4), (37, 4), (4, 17), (37, 17)):
        assert near(image.pixelColor(x, y), track, 2), (x, y)
    # They are smooth: some points have a color between.
    between = [
        (x, y)
        for x in range(11)
        for y in range(11)
        if not near(image.pixelColor(x, y), behind, 3)
        and not near(image.pixelColor(x, y), track, 3)
    ]
    assert between


def hovered(indicator, inside):
    """Tell the knob of a switch, and the switch, that the pointer is over
    them, or has left."""
    indicator.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, inside)
    indicator.parentWidget().setAttribute(Qt.WidgetAttribute.WA_UnderMouse, inside)
    indicator.update()


def knob_of(dark, checked):
    """The color of the knob of a switch in the own look."""
    if checked:
        return on_accent(dark)
    # Where it is dark, one in the color of a block would hardly be seen.
    return secondary_colors()[1] if dark else block(dark, 0)


@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
def test_switches_of_the_own_look_answer_the_mouse(dark, on_block, checked):
    use_style("godraw")
    switch = Switch("a switch")
    switch.setChecked(checked)
    holder = on_block(switch, dark)
    indicator, behind = switch.indicator, block(dark, 0)
    # Of the track, where the knob is not.
    place = QPoint(11 if checked else 31, 11)

    def track():
        QApplication.processEvents()
        return seen(holder, indicator).pixelColor(place)

    def expected(state):
        # Like the buttons of the own look: fainter in the accent, and
        # otherwise with more of the color of the text.
        if checked:
            return faded(accent(), (1, 0.9, 0.8)[state], behind)
        return over(ink(dark, (14, 18, 22)[state]), behind)

    usual = track()
    assert near(usual, expected(0), 2)
    hovered(indicator, True)
    under = track()
    assert near(under, expected(1), 2) and under != usual
    indicator.setDown(True)
    pressed = track()
    assert near(pressed, expected(2), 2) and pressed != under
    indicator.setDown(False)
    assert track() == under
    hovered(indicator, False)
    assert track() == usual
    # The knob stays as it is.
    hovered(indicator, True)
    QApplication.processEvents()
    knob = seen(holder, indicator).pixelColor(31 if checked else 11, 11)
    assert near(knob, over(knob_of(dark, checked), expected(1)), 2)


def test_switches_of_the_own_look_are_changed_by_a_click_and_by_space(on_block):
    use_style("godraw")
    switch = Switch("a switch")
    on_block(switch, False)
    indicator = switch.indicator
    changes = []
    switch.checkedChanged.connect(changes.append)
    place = indicator.mapToGlobal(indicator.rect().center())
    send_mouse(indicator, QEvent.Type.MouseButtonPress, place)
    send_mouse(indicator, QEvent.Type.MouseButtonRelease, place)
    assert changes == [True] and switch.isChecked()
    QTest.keyClick(indicator, Qt.Key.Key_Space)
    assert changes == [True, False] and not switch.isChecked()


def test_knob_of_a_switch_that_is_off_can_be_seen_where_it_is_dark(app):
    track = over(ink(True, 14), block(True, 0))
    # 3 to 1, like the parts of controls should have.
    assert contrast(knob_of(True, False), track) >= 3
    assert contrast(block(True, 0), track) < 1.5


def test_knob_of_a_switch_moves_in_the_own_look(dark, on_block):
    use_style("godraw")
    switch = Switch("a switch")
    holder = on_block(switch, dark)
    indicator = switch.indicator
    indicator.toggle()
    QTest.qWait(60)
    # Halfway, it is where the knob is at neither end.
    assert 5 < indicator.sliderX < 25
    image = seen(holder, indicator)
    knob = on_accent(dark)
    place = round(indicator.sliderX) + 6
    assert near(image.pixelColor(place, 11), knob, 2)
    QTest.qWait(200)
    assert near(seen(holder, indicator).pixelColor(31, 11), knob, 2)


@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
def test_switches_of_the_own_look_are_not_those_of_the_look_of_windows(
    dark, on_block, checked
):
    def drawn():
        switch = Switch("a switch")
        switch.setChecked(checked)
        switch.setCheckedIndicatorColor("#c04060", "#c04060")
        return seen(on_block(switch, dark), switch.indicator)

    windows = drawn()
    use_style("godraw")
    assert drawn() != windows


def test_texts_of_switches_have_the_color_of_the_look(dark, on_block):
    def written():
        switch = Switch("a switch")
        holder = on_block(switch, dark)
        # Drawn in it, where nothing else is.
        image = seen(holder, switch.label)
        color = furthest(image, block(dark, 0))
        return color, switch.label.font().pixelSize()

    color, size = written()
    assert near(color, QColor(WINDOWS_TEXT[dark]), 30) and size == 14
    use_style("godraw")
    color, size = written()
    assert near(color, secondary_colors()[dark], 30) and size == 13


def test_icons_of_the_main_window_follow_the_look(main_window, look):
    pages = [
        "HISTORY",
        "TAG",
        "STOP_WATCH",
        "PIN",
        "CHAT",
        "SETTING",
    ]
    for style in ("windows", "godraw"):
        look(style)
        icons = [item._icon for item in names(main_window) if item]
        assert all(isinstance(icon, LookIcon) for icon in icons)
        assert [icon.name for icon in icons] == pages[: len(icons)]
        assert len(icons) >= 5
        # Every card of settings of every page.
        cards = main_window.findChildren(SettingBlock)
        assert len(cards) >= 15
        assert all(isinstance(card.iconLabel.icon, LookIcon) for card in cards)


@pytest.mark.parametrize("style", ["windows", "godraw"])
def test_card_of_settings_keeps_the_icon_that_it_was_given(app, style):
    use_style(style)
    try:
        made = setting_card("timing.focus", "RINGER", [])
        icon = made.iconLabel.icon
        assert isinstance(icon, LookIcon) and icon.name == "RINGER"
        made.deleteLater()
    finally:
        use_style("windows")


def test_other_icons_of_the_pages_follow_the_look(app, monkeypatch):
    import godraw.options_page
    from godraw.breakdown_view import Line
    from godraw.options_page import ExpandButton
    from godraw.records_page import EditButton

    parent = QWidget()
    edit = EditButton(parent)._icon
    assert isinstance(edit, LookIcon) and edit.name == "EDIT"
    for opened, arrow in (
        (True, "CHEVRON_DOWN_MED"),
        (False, "CHEVRON_RIGHT_MED"),
    ):
        line = Line("name", 1, 2, (60, 60), QColor("red"), opened=opened)
        icon = line.arrow.icon
        assert isinstance(icon, LookIcon) and icon.name == arrow
        line.deleteLater()
    # The arrow of a button that expands something is drawn by the button.
    drawn = []

    class Recorded(LookIcon):
        def render(self, painter, rect, **given):
            drawn.append((self.name, QRectF(rect)))
            super().render(painter, rect, **given)

    monkeypatch.setattr(godraw.options_page, "LookIcon", Recorded)
    button = ExpandButton("text")
    button.resize(120, 32)
    button.grab()
    assert drawn == [("ARROW_DOWN", QRectF(-6, -6, 12, 12))]
    button.deleteLater()
    parent.deleteLater()
