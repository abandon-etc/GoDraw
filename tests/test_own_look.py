"""The floating window in the own look of GoDraw: its shell and the blocks
of its sections."""

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt
from helpers import contrast, send_mouse
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFont,
    QHoverEvent,
    QImage,
    QMouseEvent,
    QPainter,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import godraw.floating_window
from godraw import strings, theme
from godraw.controls import BlockCard, Separator
from godraw.floating_window import OWN_PANEL_HEIGHT, PANEL_MIN_SIZE
from godraw.labels import BodyLabel, CaptionLabel
from godraw.settings import DEFAULT_TRANSPARENCY, STYLES
from godraw.strings import STRINGS
from godraw.totals import Totals
from godraw.views import MAX_OPTION_WIDTH, OptionButton
from test_focus import Painted
from godraw.theme import (
    PROGRESS,
    background,
    block,
    ink,
    is_dark,
    on_accent,
    outline,
    own_button_style,
    secondary_colors,
    text_colors,
    use_style,
)

OWN_BACKGROUND = "#f0ede7", "#141312"
OWN_BLOCK = "#fbfaf7", "#1f1d1b"
OWN_INK = "#2b221b", "#f1e7da"
OWN_SECONDARY = "#6f665d", "#9a8f83"
NAMES = ("auto", "manual", "picker", "totals", "records")


@pytest.fixture
def look(window):
    """Change the look of the window, until the test ends."""

    def change(name):
        use_style(name)
        window.restyle()
        QApplication.processEvents()

    yield change
    use_style(STYLES[0])


def shot(widget):
    """What a widget draws, with one pixel for each of its points."""
    pixmap = widget.grab()
    ratio = pixmap.devicePixelRatio()
    image = pixmap.toImage()
    return image.scaled(image.size() / ratio) if ratio != 1 else image


def near(color: QColor, other: QColor, by: int = 1) -> bool:
    pairs = zip(color.getRgb(), other.getRgb(), strict=True)
    return all(abs(a - b) <= by for a, b in pairs)


def edge(line: QColor, inside: QColor) -> QColor:
    """The outermost points of a shape with a line of one point around it:
    the line is over half of what is inside, and nothing is over the rest."""
    part = line.alphaF()
    rest = 0.5 * (1 - part)
    mixed = [
        round((a * part + b * rest) / (part + rest))
        for a, b in zip(line.getRgb()[:3], inside.getRgb()[:3], strict=True)
    ]
    return QColor(*mixed, round(255 * (part + rest)))


def blocks(window):
    return {name: window.panel._sections[name] for name in NAMES}


def test_colors_of_the_own_look_are_those_of_the_design(dark, look):
    assert background(dark, 0).name() == ("#202020" if dark else "#f3f3f3")
    windows = outline(dark)
    assert windows.alpha() == 40
    look("godraw")
    assert background(dark, 0).name() == OWN_BACKGROUND[dark]
    assert background(dark, 0).alpha() == 255
    # Where it is dark, it cannot be as transparent as that of Windows: its
    # less important text is not as bright.
    look("windows")
    assert background(dark, 100).alpha() == (178 if dark else 215)
    look("godraw")
    alphas = [background(dark, value).alpha() for value in (DEFAULT_TRANSPARENCY, 100)]
    assert alphas[1] == (196 if dark else 215)
    assert 255 > alphas[0] > alphas[1]
    assert [block(dark, value).alpha() for value in (0, DEFAULT_TRANSPARENCY, 100)] == [
        255,
        *alphas,
    ]
    assert block(dark, 0).name() == OWN_BLOCK[dark]
    assert ink(dark, 100).name() == OWN_INK[dark]
    assert ink(dark, 100).alpha() == 255
    assert ink(dark, 18).alpha() == round(255 * 0.18)
    # Of a copy.
    assert theme.OWN_INK[dark].alpha() == 255
    # The line around a window: a little of the ink.
    assert outline(dark).name() == OWN_INK[dark]
    assert outline(dark).alpha() == round(255 * 0.12)
    assert outline(dark) != windows
    look("windows")
    outline(dark).setAlpha(1)
    assert outline(dark).alpha() == 40
    look("godraw")
    # Copies, which can be changed.
    for color in (background(dark, 0), block(dark, 0), ink(dark, 100), outline(dark)):
        color.setAlpha(1)
    assert background(dark, 0).alpha() == block(dark, 0).alpha() == 255
    assert ink(dark, 100).alpha() == 255
    assert outline(dark).alpha() == round(255 * 0.12)


def test_shell_of_the_own_look_has_its_color_and_rounder_corners(dark, window, look):
    window.set_appearance(0, False)
    width, height = window.width(), window.height()
    middle = QPoint(width // 2, 3)
    corners = [(4, 4), (width - 5, 4), (4, height - 5), (width - 5, height - 5)]
    image = shot(window)
    assert image.pixelColor(middle).name() == ("#202020" if dark else "#f3f3f3")
    # Inside the corners of 8.
    assert [image.pixelColor(*corner).alpha() for corner in corners] == [255] * 4
    look("godraw")
    # The panel is higher in this look.
    height = window.height()
    corners = [(4, 4), (width - 5, 4), (4, height - 5), (width - 5, height - 5)]
    image = shot(window)
    assert image.pixelColor(middle).name() == OWN_BACKGROUND[dark]
    # Outside the corners of 18.
    assert [image.pixelColor(*corner).alpha() for corner in corners] == [0] * 4
    # Inside them.
    for x, y in ((7, 7), (width - 8, 7), (7, height - 8), (width - 8, height - 8)):
        assert image.pixelColor(x, y).name() == OWN_BACKGROUND[dark]
    # The line around it, in the middle of each side.
    line = edge(outline(dark), QColor(OWN_BACKGROUND[dark]))
    assert line.name() != OWN_BACKGROUND[dark]
    for x, y in (
        (width // 2, 0),
        (width // 2, height - 1),
        (0, height // 2),
        (width - 1, height // 2),
    ):
        assert near(image.pixelColor(x, y), line, 3), (x, y)
    look("windows")
    image = shot(window)
    assert image.pixelColor(middle).name() == ("#202020" if dark else "#f3f3f3")
    assert [image.pixelColor(*corner).alpha() for corner in corners] == [255] * 4


def test_whole_window_is_drawn_again_when_its_look_changes(app, window, look):
    class Painted(QObject):
        def __init__(self):
            super().__init__()
            self.area = QRect()

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                self.area |= event.region().boundingRect()
            return False

    painted = Painted()
    window.installEventFilter(painted)
    # Until nothing of a new window is left to draw.
    for _ in range(10):
        app.processEvents()
    painted.area = QRect()
    app.processEvents()
    assert painted.area.isNull()
    for name in ("godraw", "windows"):
        look(name)
        # Also its corners, where nothing is that could have moved.
        assert painted.area == window.rect(), name
        painted.area = QRect()
    window.removeEventFilter(painted)


@pytest.fixture
def bar(window, monkeypatch):
    """The window as its bar, at once."""
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: False)
    window.set_appearance(0, False)
    window.toggle()
    for _ in range(3):
        QApplication.processEvents()
    assert window.bar.isVisible() and window.panel.isHidden()
    return window


def test_bar_of_the_own_look_is_a_capsule_in_the_color_of_a_block(dark, bar, look):
    width, height = bar.width(), bar.height()
    assert height == 40
    top = QPoint(width // 2, 3)
    before = shot(bar)
    assert before.pixelColor(top).name() == ("#202020" if dark else "#f3f3f3")
    look("godraw")
    image = shot(bar)
    assert image.pixelColor(top).name() == OWN_BLOCK[dark]
    # Its ends are half circles of 20: nothing is drawn outside of them, where
    # the corners of 18 of the panel would be.
    middle = height // 2
    ends = [(QPoint(20, middle), -1), (QPoint(width - 21, middle), 1)]
    for center, side in ends:
        for up in (-1, 1):
            # 19 from the middle of the half circle is in it, 21 is not.
            for far, drawn in ((19, True), (21, False)):
                across = round(far * 0.7071)
                point = center + QPoint(side * across, up * across)
                assert (image.pixelColor(point).alpha() == 255) == drawn, (point, far)
                assert (image.pixelColor(point).alpha() == 0) != drawn, (point, far)
    # The line around it, where it is straight. The ends reach the sides.
    line = edge(outline(dark), QColor(OWN_BLOCK[dark]))
    for x, y in ((width // 2, 0), (width // 2, height - 1)):
        assert near(image.pixelColor(x, y), line, 3), (x, y)
    for x in (0, width - 1):
        assert image.pixelColor(x, middle).alpha() > 64, x
        assert image.pixelColor(x, middle - 10).alpha() == 0, x
    look("windows")
    assert shot(bar) == before
    assert before.pixelColor(4, 4).alpha() == 255


def test_bar_of_the_own_look_is_a_capsule_at_any_height(bar, look):
    look("godraw")
    bar.resize(300, 80)
    for _ in range(3):
        QApplication.processEvents()
    image = shot(bar)
    # Inside corners of 18, but outside half circles of 40.
    for x, y in ((4, 12), (295, 12), (4, 67), (295, 67)):
        assert image.pixelColor(x, y).alpha() == 0, (x, y)
    for x, y in ((14, 18), (285, 18), (14, 61), (285, 61)):
        assert image.pixelColor(x, y).name() == OWN_BLOCK[False], (x, y)


def test_window_that_shrinks_to_its_bar_is_already_as_round_as_the_bar(
    window, look, monkeypatch
):
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: True)
    window.set_appearance(0, False)
    look("godraw")
    window.toggle()
    # Still about as high as the panel, but with the bar in it.
    assert window.bar.isVisible() and window.height() > 400
    image = shot(window)
    assert image.pixelColor(window.width() // 2, 3).name() == OWN_BLOCK[False]
    # In half circles of 20, which are not as large as the window allows.
    assert image.pixelColor(10, 10).name() == OWN_BLOCK[False]
    assert image.pixelColor(3, 3).alpha() == 0


def test_bar_that_is_higher_than_wide_is_a_capsule_too(bar, look):
    look("godraw")
    bar.resize(200, 400)
    for _ in range(3):
        QApplication.processEvents()
    image = shot(bar)
    # Its ends are half circles of 100, above and below straight sides.
    for x, y in ((3, 120), (196, 120), (3, 280), (196, 280), (100, 3), (100, 396)):
        assert image.pixelColor(x, y).name() == OWN_BLOCK[False], (x, y)
        assert image.pixelColor(x, y).alpha() == 255, (x, y)
    for x, y in ((25, 25), (174, 25), (25, 374), (174, 374)):
        assert image.pixelColor(x, y).alpha() == 0, (x, y)


@pytest.mark.parametrize("sizes", [(300, 220, 280, 200), (384, 640, 384, 640)])
def test_window_that_stays_as_large_is_drawn_again_as_bar_or_panel(
    app, window, look, monkeypatch, sizes
):
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: False)
    window.set_sizes(QSize(*sizes[:2]), QSize(*sizes[2:]))
    look("godraw")
    window.toggle()
    painted = Painted(window)
    for _ in range(4):
        # Until nothing is left to draw.
        for _ in range(10):
            app.processEvents()
        painted.area = QRect()
        size = window.size()
        window.toggle()
        app.processEvents()
        assert window.size() == size
        # Its color and its corners are others now.
        assert painted.area == window.rect(), window.bar.isVisible()


def test_bar_of_the_own_look_is_resized_from_its_round_ends(bar, look, monkeypatch):
    bar.resize(300, 80)
    for _ in range(3):
        QApplication.processEvents()
    shapes = Qt.CursorShape
    corner = bar.geometry().topLeft()
    # Halfway around a quarter of its end, 3 inside the outline, and where
    # a window with corners is resized from one.
    on_end, on_corner = corner + QPoint(14, 14), corner + QPoint(2, 2)

    def send(event_type, point, button=Qt.MouseButton.NoButton, held=None):
        # To the window of Windows, which gives it to the widget that is
        # there, like the mouse itself.
        event = QMouseEvent(
            event_type,
            QPointF(point - bar.geometry().topLeft()),
            QPointF(point),
            button,
            button if held is None else held,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(bar.windowHandle(), event)

    def cursor_at(point):
        send(QEvent.Type.MouseMove, point)
        # How the pointer looks is that of the widget that gets the mouse
        # there, or of what it is in.
        widget = bar.childAt(bar.mapFromGlobal(point)) or bar
        while not widget.testAttribute(Qt.WidgetAttribute.WA_SetCursor):
            widget = widget.parentWidget()
        return widget.cursor().shape()

    assert cursor_at(on_end) == shapes.ArrowCursor
    assert cursor_at(on_corner) == shapes.SizeFDiagCursor
    look("godraw")
    # The first sizes are others in this look, which the window took.
    bar.resize(300, 80)
    for _ in range(3):
        QApplication.processEvents()
    # Also where the texts of the bar are, which the end is over.
    assert bar.bar.geometry().contains(QPoint(14, 14))
    assert cursor_at(on_end) == shapes.SizeFDiagCursor
    # Nothing is drawn there.
    assert cursor_at(on_corner) == shapes.ArrowCursor
    assert cursor_at(corner + QPoint(285, 14)) == shapes.SizeBDiagCursor
    assert cursor_at(corner + QPoint(150, 2)) == shapes.SizeVerCursor
    assert cursor_at(corner + QPoint(2, 40)) == shapes.SizeHorCursor
    assert cursor_at(corner + QPoint(150, 40)) == shapes.ArrowCursor
    # Dragging the end resizes both ways.
    before = bar.geometry()
    left = Qt.MouseButton.LeftButton
    send(QEvent.Type.MouseButtonPress, on_end, left)
    send(QEvent.Type.MouseMove, on_end + QPoint(-30, -20), held=left)
    none = Qt.MouseButton.NoButton
    send(QEvent.Type.MouseButtonRelease, on_end + QPoint(-30, -20), left, held=none)
    assert bar.geometry() == before.adjusted(-30, -20, 0, 0)
    # While it blurs, it has the corners of Windows again.
    monkeypatch.setattr(godraw.floating_window, "set_blur", lambda *args: True)
    monkeypatch.setattr(
        godraw.floating_window.QGuiApplication, "platformName", lambda: "windows"
    )
    bar.set_appearance(0, True)
    corner = bar.geometry().topLeft()
    assert cursor_at(corner + QPoint(2, 2)) == shapes.SizeFDiagCursor
    assert cursor_at(corner + QPoint(28, 28)) == shapes.ArrowCursor


def to_window(window, event_type, point, button=Qt.MouseButton.NoButton, held=None):
    """Send the mouse to the window of Windows, which gives it to the widget
    that is there, like the mouse itself."""
    event = QMouseEvent(
        event_type,
        QPointF(point - window.geometry().topLeft()),
        QPointF(point),
        button,
        button if held is None else held,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(window.windowHandle(), event)


@pytest.mark.parametrize("name", STYLES)
def test_pointer_is_an_arrow_on_the_bar_that_a_click_collapsed_the_panel_to(
    name, window, look, monkeypatch
):
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: False)
    # Where the higher panel of the own look has room below it.
    window.move(200, 40)
    look(name)
    shapes, left = Qt.CursorShape, Qt.MouseButton.LeftButton
    corner = window.geometry().topLeft()
    # It comes in over the left edge, and goes to the title.
    edge, title = corner + QPoint(2, 200), corner + QPoint(60, 20)
    monkeypatch.setattr(window, "cursor_position", lambda: title)
    to_window(window, QEvent.Type.MouseMove, edge)
    assert window.cursor().shape() == shapes.SizeHorCursor
    to_window(window, QEvent.Type.MouseMove, title)
    to_window(window, QEvent.Type.MouseButtonPress, title, left)
    to_window(window, QEvent.Type.MouseButtonRelease, title, left, Qt.MouseButton.NoButton)
    assert window.bar.isVisible() and window.panel.isHidden()
    # The bar is below the pointer, which did not move since.
    assert window.geometry().contains(title)
    assert window.cursor().shape() == shapes.ArrowCursor


@pytest.mark.parametrize("name", STYLES)
def test_pointer_on_an_edge_of_the_bar_that_the_panel_collapsed_to_shows_it(
    name, window, look, monkeypatch
):
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: False)
    # Where the higher panel of the own look has room below it.
    window.move(200, 40)
    look(name)
    corner = window.geometry().topLeft()
    # On the lower edge of the bar, which is inside of the panel.
    monkeypatch.setattr(window, "cursor_position", lambda: corner + QPoint(100, 38))
    assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
    window.toggle()
    assert window.bar.isVisible()
    assert window.geometry() == QRect(corner, QSize(200, 40))
    assert window.cursor().shape() == Qt.CursorShape.SizeVerCursor
    # And the other way around.
    window.toggle()
    assert window.panel.isVisible()
    assert window.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_panel_of_the_own_look_is_not_drawn_like_its_bar(bar, look):
    look("godraw")
    bar.toggle()
    for _ in range(3):
        QApplication.processEvents()
    assert bar.panel.isVisible()
    image = shot(bar)
    assert image.pixelColor(bar.width() // 2, 3).name() == OWN_BACKGROUND[False]
    # Corners of 18 again, of a window that is higher than the bar.
    assert image.pixelColor(4, 4).alpha() == 0
    assert image.pixelColor(7, 7).name() == OWN_BACKGROUND[False]
    assert image.pixelColor(1, 40).alpha() == 255


def test_bar_of_the_own_look_is_as_transparent_as_a_block(dark, bar, look):
    look("godraw")
    bar.set_appearance(60, False)
    top = shot(bar).pixelColor(bar.width() // 2, 3)
    assert top.alpha() == block(dark, 60).alpha() < 255
    assert near(top, block(dark, 60), 2)


def test_bar_that_blurs_keeps_the_corners_of_windows(bar, look, monkeypatch):
    monkeypatch.setattr(godraw.floating_window, "set_blur", lambda *args: True)
    monkeypatch.setattr(
        godraw.floating_window.QGuiApplication, "platformName", lambda: "windows"
    )
    look("godraw")
    assert shot(bar).pixelColor(4, 4).alpha() == 0
    bar.set_appearance(0, True)
    image = shot(bar)
    assert image.pixelColor(4, 4).alpha() == 255
    assert image.pixelColor(bar.width() // 2, 3).name() == OWN_BLOCK[False]


def test_shell_is_as_transparent_in_the_own_look(dark, window, look):
    look("godraw")
    image = shot(window)
    alpha = image.pixelColor(window.width() // 2, 3).alpha()
    assert alpha == background(dark, DEFAULT_TRANSPARENCY).alpha() < 255
    window.set_appearance(100, False)
    assert shot(window).pixelColor(window.width() // 2, 3).alpha() < alpha


def test_corners_stay_those_of_windows_while_it_blurs(window, look, monkeypatch):
    # Windows rounds what it blurs itself, and only like its own windows.
    monkeypatch.setattr(godraw.floating_window, "set_blur", lambda *args: True)
    monkeypatch.setattr(
        godraw.floating_window.QGuiApplication, "platformName", lambda: "windows"
    )
    look("godraw")
    window.set_appearance(0, True)
    assert shot(window).pixelColor(4, 4).alpha() == 255
    window.set_appearance(0, False)
    assert shot(window).pixelColor(4, 4).alpha() == 0
    window.set_appearance(0, True)
    assert shot(window).pixelColor(4, 4).alpha() == 255


def test_sections_of_the_own_look_are_blocks_without_a_line(dark, window, look):
    window.set_appearance(0, False)
    for name, card in blocks(window).items():
        assert isinstance(card, BlockCard), name
    look("godraw")
    for name, card in blocks(window).items():
        if not card.isVisible():
            continue
        image = shot(card)
        width, height = card.width(), card.height()
        # No line: the color goes to the sides.
        for x, y in (
            (0, height // 2),
            (width - 1, height // 2),
            (width // 2, 0),
            (width // 2, height - 1),
            (8, height // 2),
        ):
            assert image.pixelColor(x, y).name() == OWN_BLOCK[dark], (name, x, y)
            assert image.pixelColor(x, y).alpha() == 255
        # Corners of 14: nothing is drawn here, but it is inside them.
        for x, y in ((3, 3), (width - 4, 3), (3, height - 4), (width - 4, height - 4)):
            assert image.pixelColor(x, y).alpha() == 0, (name, x, y)
        for x, y in ((5, 5), (width - 6, 5), (5, height - 6), (width - 6, height - 6)):
            assert image.pixelColor(x, y).name() == OWN_BLOCK[dark], (name, x, y)
    look("windows")
    for name, card in blocks(window).items():
        if card.isVisible():
            image = shot(card)
            # Inside the corners of 5 of a card of Windows, which has a line.
            assert image.pixelColor(3, 3).alpha() > 0, name
            assert image.pixelColor(0, card.height() // 2).alpha() < 64, name


def test_blocks_are_as_transparent_as_the_window(dark, window, look):
    look("godraw")
    card = blocks(window)["manual"]
    point = QPoint(0, card.height() // 2)
    expected = block(dark, DEFAULT_TRANSPARENCY).alpha()
    assert shot(card).pixelColor(point).alpha() == expected < 255
    window.set_appearance(100, False)
    QApplication.processEvents()
    assert shot(card).pixelColor(point).alpha() == block(dark, 100).alpha()
    window.set_appearance(0, False)
    assert shot(card).pixelColor(point).alpha() == 255
    # In the look of Windows, the cards are as before, whatever it is.
    look("windows")
    before = shot(card)
    window.set_appearance(100, False)
    assert shot(card) == before


def places(window):
    """Where the things of the panel are, in the panel."""
    panel = window.panel
    content = panel.scroll.widget()
    shown = [card for card in blocks(window).values() if card.isVisible()]
    shown.sort(key=lambda card: card.y())
    first = shown[0]
    inner = first.layout().contentsMargins()
    return {
        "title": panel.title.mapTo(panel, QPoint(0, 0)).x(),
        "menu": panel.width() - panel.menu_button.mapTo(panel, QPoint(0, 0)).x()
        - panel.menu_button.width(),
        "pin": panel.pin_button.mapTo(panel, QPoint(0, 0)).y(),
        "scroll": panel.scroll.y() - (panel.pin_button.y() + panel.pin_button.height()),
        "left": first.x(),
        "right": content.width() - first.x() - first.width(),
        "top": first.y(),
        "gaps": {b.y() - a.y() - a.height() for a, b in zip(shown, shown[1:])},
        "inner": (inner.left(), inner.top(), inner.right(), inner.bottom()),
        "spacings": [card.layout().spacing() for card in blocks(window).values()],
        "below": content.layout().contentsMargins().bottom(),
    }


WINDOWS_PLACES = {
    "title": 10,
    "menu": 4,
    "pin": 0,
    "left": 10,
    "right": 10,
    "top": 10,
    "gaps": {10},
    "inner": (13, 18, 13, 11),
    "spacings": [6, 6, 4, 12, 4],
    "below": 6,
}
OWN_PLACES = {
    "title": 20,
    "menu": 10,
    "pin": 10,
    # With what is around the panel, and inside a block, as much as in the
    # look of Windows: 6 + 7 + 16 is 6 + 10 + 13.
    "left": 7,
    "right": 7,
    # Room for the mark of a drop.
    "top": 3,
    "gaps": {8},
    "inner": (16, 20, 16, 16),
    "spacings": [8, 8, 8, 20, 8],
    "below": 10,
}


def test_things_of_the_own_look_are_where_the_design_has_them(window, look):
    found = places(window)
    # The line under the title bar is between them.
    assert found.pop("scroll") == 2 + 3
    assert found == WINDOWS_PLACES
    look("godraw")
    found = places(window)
    # With what is above the first block, the 6 of the design.
    assert found.pop("scroll") == 3
    assert found == OWN_PLACES
    look("windows")
    found = places(window)
    assert found.pop("scroll") == 2 + 3
    assert found == WINDOWS_PLACES


def test_own_look_has_no_lines_between_things(window, look):
    panel = window.panel
    lines = panel.findChildren(Separator)
    under_title = [line for line in lines if line.parent() is panel]
    between = panel.totals.findChildren(Separator)
    assert [line.orientation for line in under_title + between] == [
        Qt.Orientation.Horizontal,
        Qt.Orientation.Vertical,
    ]
    assert len(under_title) == len(between) == 1
    lines = under_title + between
    assert [line.isVisible() for line in lines] == [True, True]
    look("godraw")
    assert [line.isVisible() for line in lines] == [False, False]
    look("windows")
    assert [line.isVisible() for line in lines] == [True, True]


def test_grips_of_the_own_look_are_short_and_faint(dark, window, look):
    grip = window.panel.grips["manual"]
    size = grip.size()

    def drawn():
        image = shot(grip)
        points = [
            (x, y)
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).alpha() > 0
        ]
        xs, ys = [x for x, _ in points], [y for _, y in points]
        middle = image.pixelColor(grip.width() // 2, (min(ys) + max(ys)) // 2)
        return (min(xs), min(ys), max(xs), max(ys)), middle

    box, color = drawn()
    assert box == (10, 7, 37, 10)
    assert color.alpha() == (0xA8 if dark else 0x80)
    look("godraw")
    # It takes the mouse where it did.
    assert grip.size() == size
    box, color = drawn()
    # 18 wide and 2 high, 7 below the top of the block.
    assert box == (15, 7, 32, 8)
    # As exactly as so little of a color can be.
    assert near(color, ink(dark, 18), 5)
    assert color.alpha() == round(255 * 0.18)
    look("windows")
    box, color = drawn()
    assert box == (10, 7, 37, 10)


def test_mark_of_a_drop_is_as_round_as_the_block(window, look):
    mark = window.panel.drop_mark
    mark.color = QColor("#ff0000")
    card = blocks(window)["manual"]

    def corner():
        mark.show_around(card.geometry())
        image = shot(mark)
        # On the line of a corner of 14 and 3 around it, not of one of 7.
        return image.pixelColor(3, 3).alpha(), image.pixelColor(6, 6).alpha()

    outside, inside = corner()
    assert outside > 0 and inside == 0
    look("godraw")
    outside, inside = corner()
    assert outside == 0 and inside > 0
    look("windows")
    outside, inside = corner()
    assert outside > 0 and inside == 0
    mark.hide()


@pytest.mark.parametrize("name", STYLES)
def test_mark_of_a_drop_is_all_in_the_panel(window, look, name):
    look(name)
    panel = window.panel
    content = panel.scroll.widget()
    shown = [card for card in blocks(window).values() if card.isVisible()]
    shown.sort(key=lambda card: card.y())
    mark = panel.drop_mark
    # Around each block, also the first one, and below the last one.
    for card in shown:
        mark.show_around(card.geometry())
        assert mark.geometry().contains(card.geometry())
        assert content.rect().contains(mark.geometry()), card.y()
    mark.show_below(shown[-1].geometry())
    assert mark.y() > shown[-1].geometry().bottom()
    assert content.rect().contains(mark.geometry())
    mark.hide()


@pytest.mark.parametrize("language", strings.LANGUAGES)
@pytest.mark.parametrize("start", ["timer.start", "timer.pause", "timer.resume"])
@pytest.mark.parametrize("can_undo", [False, True])
def test_nothing_of_the_own_look_is_wider_than_the_smallest_panel(
    window, look, use_language, language, start, can_undo
):
    use_language(language)
    window.retranslate()
    look("godraw")
    panel = window.panel
    # What the first button says before, during and after a pause.
    panel.start_button.setText(STRINGS[start])
    panel.finish_button.setVisible(not can_undo)
    panel.undo_button.setVisible(can_undo)
    for time in (panel.auto_time, panel.time):
        time.setText("10:00:00")
    window.resize(PANEL_MIN_SIZE)
    panel.set_records([("A", "11-28 18:30", "0:04:58")])
    for _ in range(3):
        QApplication.processEvents()
    assert window.size() == PANEL_MIN_SIZE
    scroll = panel.scroll
    # As much room as in the look of Windows, in which all of it fits.
    card = blocks(window)["manual"]
    inside = card.width() - 2 * card.layout().contentsMargins().left()
    assert inside == scroll.viewport().width() - 2 * (7 + 16) == 268 - 2 * (10 + 13)
    assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width()
    # Nothing can be moved to the side.
    assert scroll.widget().width() == scroll.viewport().width()
    assert scroll.horizontalScrollBar().maximum() == 0


def test_look_of_windows_is_drawn_as_before_after_the_own_look(dark, window, look):
    for transparency in (DEFAULT_TRANSPARENCY, 0):
        window.set_appearance(transparency, False)
        QApplication.processEvents()
        before = shot(window)
        size = window.size()
        look("godraw")
        assert shot(window) != before
        # Higher at first, in this look.
        assert window.size() == QSize(size.width(), OWN_PANEL_HEIGHT)
        look("windows")
        assert shot(window) == before
        assert window.size() == size


def test_window_that_is_made_in_the_own_look_is_like_one_that_changed_to_it(
    app, window, look
):
    from conftest import FloatingWindow

    look("godraw")
    other = FloatingWindow()
    for row, key in enumerate(("picker.categories", "picker.steps")):
        other.panel.set_options(row, STRINGS[key])
    other.move(window.pos())
    other.show()
    QApplication.processEvents()
    try:
        assert other.size() == window.size()
        assert shot(other) == shot(window)
    finally:
        other.close()
        other.deleteLater()


RECORDS = [
    ("Figure, lines", "12-12 13:05 - 14:30, automatic", "1h 25m"),
    ("a long name " * 20, "a long time " * 20, "42m"),
]
SAME_WIDTH = QFont.Tag("tnum")
WEIGHT = QFont.Weight
BLACK = "#000000", "#ffffff"
GRAY = "#555555", "#eeeeee"
# How each kind of text is written: the size, the weight, the first font,
# whether every digit is as wide, and the colors.
WINDOWS_TEXTS = {
    "title": (13, WEIGHT.Normal, "Segoe UI", 0, BLACK),
    "time": (25, WEIGHT.Bold, "Cascadia Mono", 0, BLACK),
    "total": (14, WEIGHT.Bold, "Cascadia Mono", 0, BLACK),
    "status": (13, WEIGHT.Normal, "Segoe UI", 0, GRAY),
    "notice": (13, WEIGHT.Normal, "Segoe UI", 0, GRAY),
    "caption": (12, WEIGHT.Normal, "Segoe UI", 0, GRAY),
    "name": (13, WEIGHT.Normal, "Segoe UI", 0, BLACK),
    "when": (12, WEIGHT.Normal, "Segoe UI", 0, GRAY),
    "duration": (13, WEIGHT.Bold, "Cascadia Mono", 0, BLACK),
}
SEMIBOLD, REGULAR = "Segoe UI Variable Display Semibold", "Segoe UI Variable Display"
OWN_TEXTS = {
    "title": (13, WEIGHT.DemiBold, "Segoe UI", 0, OWN_INK),
    "time": (38, WEIGHT.DemiBold, SEMIBOLD, 1, OWN_INK),
    "total": (20, WEIGHT.DemiBold, SEMIBOLD, 1, OWN_INK),
    "status": (12, WEIGHT.Normal, "Segoe UI", 0, OWN_SECONDARY),
    # It is not on a block.
    "notice": (12, WEIGHT.Normal, "Segoe UI", 0, OWN_INK),
    "caption": (11, WEIGHT.Medium, "Segoe UI", 0, OWN_SECONDARY),
    "name": (13, WEIGHT.Normal, "Segoe UI", 0, OWN_INK),
    "when": (11, WEIGHT.Normal, "Segoe UI", 0, OWN_SECONDARY),
    "duration": (13, WEIGHT.Normal, REGULAR, 1, OWN_INK),
}


def texts(panel):
    """The texts of the panel, by their kind."""
    captions = panel.findChildren(CaptionLabel)
    # The titles of both timers, of the categories and the steps, of both
    # totals with the count of the week, and of the records.
    assert len(captions) == 8
    found = {
        "title": [panel.title],
        "time": [panel.auto_time, panel.time],
        "total": [panel.today, panel.week],
        "status": [panel.auto_status, panel.status],
        "notice": [panel.timing_off],
        "caption": captions,
        "name": [
            # What is said while there are no records.
            panel.empty_state.findChild(BodyLabel),
            *(card.title for card in panel.record_cards),
        ],
        "when": [card.when for card in panel.record_cards],
        "duration": [card.duration for card in panel.record_cards],
    }
    assert all(found.values())
    return found


def written(label):
    font = label.font()
    colors = label.lightColor.name(), label.darkColor.name()
    return (
        font.pixelSize(),
        font.weight(),
        font.families()[0],
        font.featureValue(SAME_WIDTH),
        colors,
    )


def test_colors_of_the_text_are_those_of_the_look(look):
    assert [color.name() for color in text_colors()] == list(BLACK)
    assert [color.name() for color in secondary_colors()] == list(GRAY)
    look("godraw")
    assert [color.name() for color in text_colors()] == list(OWN_INK)
    assert [color.name() for color in secondary_colors()] == list(OWN_SECONDARY)
    # Copies, which can be changed.
    for color in (*text_colors(), *secondary_colors()):
        color.setAlpha(1)
    colors = (*text_colors(), *secondary_colors())
    assert [color.alpha() for color in colors] == [255] * 4
    look("windows")
    for color in (*text_colors(), *secondary_colors()):
        color.setAlpha(1)
    colors = (*text_colors(), *secondary_colors())
    assert [color.alpha() for color in colors] == [255] * 4


def test_texts_of_the_panel_are_written_as_the_look_has_them(window, look):
    panel = window.panel
    panel.set_records(RECORDS)
    QApplication.processEvents()

    def all_written():
        return {
            kind: [written(label) for label in labels]
            for kind, labels in texts(panel).items()
        }

    def fonts():
        return [
            label.font().toString()
            for labels in texts(panel).values()
            for label in labels
        ]

    before = fonts()
    found = all_written()
    assert found == {kind: [WINDOWS_TEXTS[kind]] * len(found[kind]) for kind in found}
    look("godraw")
    found = all_written()
    assert found == {kind: [OWN_TEXTS[kind]] * len(found[kind]) for kind in found}
    # The fonts for the language come after the one for the digits.
    assert panel.time.font().families()[1:] == panel.title.font().families()
    look("windows")
    found = all_written()
    assert found == {kind: [WINDOWS_TEXTS[kind]] * len(found[kind]) for kind in found}
    # In everything, as they were.
    assert fonts() == before


def test_records_that_come_in_the_own_look_are_written_like_it(window, look):
    panel = window.panel
    look("godraw")
    panel.set_records(RECORDS)
    QApplication.processEvents()
    for kind in ("name", "when", "duration"):
        for label in texts(panel)[kind]:
            assert written(label) == OWN_TEXTS[kind], kind
    look("windows")
    panel.set_records(RECORDS[:1])
    QApplication.processEvents()
    for kind in ("name", "when", "duration"):
        for label in texts(panel)[kind]:
            assert written(label) == WINDOWS_TEXTS[kind], kind


def test_long_texts_of_records_are_shortened_for_the_font_of_the_look(window, look):
    panel = window.panel
    panel.set_records(RECORDS)
    QApplication.processEvents()

    def fit():
        for label in (panel.record_cards[1].title, panel.record_cards[1].when):
            text = label.text()
            assert text.endswith("\u2026") and len(text) > 10
            width = label.fontMetrics().horizontalAdvance(text)
            assert width <= label.width()
            # Not shorter than it has to be: one more character would not fit.
            longer = label.toolTip() and text[:-1] + "ww\u2026"
            assert label.fontMetrics().horizontalAdvance(longer) > label.width()

    fit()
    shown = panel.record_cards[1].when.text()
    look("godraw")
    fit()
    # The smaller font has room for more.
    assert len(panel.record_cards[1].when.text()) > len(shown)
    look("windows")
    fit()
    assert panel.record_cards[1].when.text() == shown


def test_time_of_the_own_look_is_below_its_title_on_the_left(window, look):
    panel = window.panel

    def rows():
        found = []
        timers = (panel.auto_card, panel.auto_time), (panel.manual_card, panel.time)
        for card, time in timers:
            title = card.findChild(CaptionLabel)
            found.append((title.geometry(), time.geometry(), card.width()))
        return found

    for title, time, width in rows():
        # In one row, the time in the middle of the card.
        assert time.top() < title.bottom() and time.left() > title.right() + 8
        assert abs(time.center().x() - width // 2) <= 1
    look("godraw")
    for title, time, _ in rows():
        assert title.topLeft() == QPoint(16, 20)
        assert time.left() == 16
        assert time.top() == title.bottom() + 1 + 8
    look("windows")
    for title, time, width in rows():
        assert time.top() < title.bottom() and time.left() > title.right() + 8
        assert abs(time.center().x() - width // 2) <= 1


def test_time_is_in_the_middle_again_after_another_language_in_the_own_look(
    window, look, use_language
):
    panel = window.panel
    look("godraw")
    # The titles are written again, in the smaller font of the own look.
    use_language("en")
    window.retranslate()
    look("windows")
    timers = (panel.auto_card, panel.auto_time), (panel.manual_card, panel.time)
    for card, time in timers:
        title = card.findChild(CaptionLabel)
        assert title.width() > 40
        assert abs(time.geometry().center().x() - card.width() // 2) <= 1


def test_statuses_of_the_own_look_are_on_the_left(window, look):
    panel = window.panel
    center = Qt.AlignmentFlag.AlignCenter
    left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    panel.auto_status.setText("short")
    QApplication.processEvents()
    statuses = (panel.auto_status, panel.status)
    margin = panel.auto_status.contentsMargins().left()
    # As much as the two buttons on its right take, so it is in the middle.
    assert margin == 2 * (panel.auto_reset_button.width() + 6) > 0
    assert [label.alignment() for label in statuses] == [center, center]
    look("godraw")
    assert [label.alignment() for label in statuses] == [left, left]
    assert panel.auto_status.contentsMargins().left() == 0
    assert panel.auto_status.x() == 16
    # What says that no timing is on stays in the middle.
    assert panel.timing_off.alignment() == center
    look("windows")
    assert [label.alignment() for label in statuses] == [center, center]
    assert panel.auto_status.contentsMargins().left() == margin


def dot_of(window, label, accent=None):
    """Where the accent of the own look is drawn in a status, or None."""
    image = seen(window, label)
    accent = QColor(accent or OWN_ACCENT[is_dark()])
    found = QRect()
    dot_of.pixels = 0
    for x in range(image.width()):
        for y in range(image.height()):
            if near(image.pixelColor(x, y), accent, 2):
                found |= QRect(x, y, 1, 1)
                dot_of.pixels += 1
    return None if found.isNull() else found


def test_status_of_a_timer_that_counts_has_a_dot_in_the_own_look(dark, window, look):
    panel = window.panel
    window.set_appearance(0, False)
    statuses = panel.auto_status, panel.status
    for label in statuses:
        label.setText("it says this")
    look("godraw")
    assert [label.contentsMargins().left() for label in statuses] == [0, 0]
    assert [dot_of(window, label) for label in statuses] == [None, None]
    for counting in ((True, False), (False, True), (True, True), (False, False)):
        panel.set_running(*counting)
        QApplication.processEvents()
        for label, counts in zip(statuses, counting, strict=True):
            # The text begins after the dot and the room behind it.
            assert label.contentsMargins().left() == (12 if counts else 0)
            dot = dot_of(window, label)
            if counts:
                # 6 wide, at the left, beside the middle of the line. Its
                # outermost pixels are fainter.
                assert dot.adjusted(-1, -1, 1, 1).contains(QRect(0, 0, 6, 6).translated(
                    0, (label.height() - 6) // 2
                ))
                assert dot.width() <= 6 and dot.height() <= 6
                # Round: not all of a square of 6 has the color.
                assert 12 <= dot_of.pixels < 32
                assert dot.center().x() in (2, 3)
                assert abs(dot.center().y() - label.height() // 2) <= 1
            else:
                assert dot is None
    panel.set_running(True, True)
    # Not without a text.
    panel.status.setText("")
    QApplication.processEvents()
    assert panel.status.contentsMargins().left() == 0
    assert dot_of(window, panel.status) is None


def test_dot_of_a_status_is_beside_its_first_line(window, look):
    panel = window.panel
    window.set_appearance(0, False)
    look("godraw")
    panel.set_running(True, True)
    panel.status.setText("one line")
    QApplication.processEvents()
    one = dot_of(window, panel.status)
    panel.status.setText("one line\nand another")
    for _ in range(3):
        QApplication.processEvents()
    two = dot_of(window, panel.status)
    assert panel.status.height() > 2 * one.height()
    # As far from the top as with one line.
    assert two == one


def test_dot_of_a_status_is_beside_the_first_line_of_a_text_that_wraps(window, look):
    panel = window.panel
    window.set_appearance(0, False)
    look("godraw")
    panel.set_running(True, True)
    panel.status.setText("one line")
    QApplication.processEvents()
    one = dot_of(window, panel.status)
    high = panel.status.height()
    # Without a line break of its own.
    panel.status.setText("it says many words " * 12)
    for _ in range(3):
        QApplication.processEvents()
    assert panel.status.height() >= 2 * high
    assert dot_of(window, panel.status) == one


def test_dot_of_a_status_is_drawn_again_with_another_text(window, look):
    panel = window.panel
    label = panel.auto_status
    look("godraw")
    panel.set_running(True, False)
    label.setText("one line")
    for _ in range(3):
        QApplication.processEvents()
    painted = Painted(label)
    size = label.size()
    # The buttons beside it make its row high enough for two lines, so the
    # label stays as large, and the dot is beside another line.
    label.setText("one line\nand another")
    for _ in range(3):
        QApplication.processEvents()
    assert label.size() == size
    assert painted.area == label.rect()
    # Not when the same text is written again, which happens all the time.
    painted.area = QRect()
    label.setText("one line\nand another")
    QApplication.processEvents()
    assert painted.area.isNull()


def test_statuses_that_stay_as_large_have_their_dots_in_another_look(window, look):
    panel = window.panel
    statuses = panel.auto_status, panel.status
    panel.set_running(True, True)
    for label in statuses:
        label.setText("it says this")
    QApplication.processEvents()
    before = [label.contentsMargins().left() for label in statuses]
    # Qt then does not tell them that their size changed.
    for label in statuses:
        label.setFixedSize(label.size())
    look("godraw")
    assert [label.contentsMargins().left() for label in statuses] == [12, 12]
    look("windows")
    assert [label.contentsMargins().left() for label in statuses] == before


def test_dot_of_a_status_follows_the_accent_and_the_look(window, look):
    panel = window.panel
    window.set_appearance(0, False)
    panel.set_running(True, True)
    statuses = panel.auto_status, panel.status
    for label in statuses:
        label.setText("it says this")
    QApplication.processEvents()

    def drawn():
        return [(label.contentsMargins(), shot(label)) for label in statuses]

    before = drawn()
    # The look of Windows has no dot, whether a timer counts or not.
    panel.set_running(False, False)
    QApplication.processEvents()
    assert drawn() == before
    panel.set_running(True, True)
    look("godraw")
    assert [label.contentsMargins().left() for label in statuses] == [12, 12]
    assert all(dot_of(window, label) for label in statuses)
    # Another accent is drawn at once.

    class Painted(QObject):
        def __init__(self):
            super().__init__()
            self.labels = []

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                self.labels.append(watched)
            return False

    painted = Painted()
    for label in statuses:
        label.installEventFilter(painted)
    QApplication.processEvents()
    painted.labels.clear()
    panel.set_accent(QColor("#ff0000"))
    QApplication.processEvents()
    assert set(painted.labels) == set(statuses)
    for label in statuses:
        label.removeEventFilter(painted)
        assert dot_of(window, label, "#ff0000")
    look("windows")
    assert [label.contentsMargins().left() for label in statuses] == [
        margin.left() for margin, _ in before
    ]
    assert [dot_of(window, label) for label in statuses] == [None, None]


def test_totals_of_the_own_look_have_more_room_between_their_lines(window, look):
    panel = window.panel
    halves = [panel.today.parentWidget().layout(), panel.week.parentWidget().layout()]
    assert halves[0] is not halves[1]
    assert [half.spacing() for half in halves] == [2, 2]
    look("godraw")
    assert [half.spacing() for half in halves] == [4, 4]
    look("windows")
    assert [half.spacing() for half in halves] == [2, 2]


@pytest.mark.parametrize("backdrop", ["black", "white"])
def test_text_of_the_own_look_is_readable_over_any_backdrop(
    dark, window, look, backdrop
):
    look("godraw")
    window.set_appearance(100, False)
    panel = window.panel
    panel.set_records(RECORDS[:1])
    QApplication.processEvents()
    pixmap = window.grab()
    ratio = pixmap.devicePixelRatio()
    pixmap.setDevicePixelRatio(1)
    image = QImage(pixmap.size(), QImage.Format.Format_RGB32)
    image.fill(QColor(backdrop))
    painter = QPainter(image)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    primary, secondary = QColor(OWN_INK[dark]), QColor(OWN_SECONDARY[dark])
    card = panel.manual_card
    # Places without text: on the window itself, where only the important
    # text is, and on a block, which has both.
    for widget, position, colors in (
        (panel, QPoint(panel.width() // 2, 3), (primary,)),
        (card, QPoint(6, card.height() // 2), (primary, secondary)),
    ):
        point = widget.mapTo(window, position)
        behind = image.pixelColor(int(point.x() * ratio), int(point.y() * ratio))
        for color in colors:
            assert contrast(color, behind) >= 4.5, (color.name(), behind.name())


OWN_ACCENT = "#557a60", "#a5b09a"


def button_sizes(panel):
    text = [panel.start_button, panel.finish_button, panel.undo_button]
    return {
        "text": {(button.height(), button.font().pixelSize()) for button in text},
        "weight": {button.font().weight() for button in text},
        "reset": panel.reset_button.size().toTuple(),
        "auto": {
            button.size().toTuple()
            for button in (
                panel.auto_finish_button,
                panel.auto_undo_button,
                panel.auto_reset_button,
            )
        },
        "header": {
            button.size().toTuple() for button in (panel.pin_button, panel.menu_button)
        },
    }


WINDOWS_BUTTONS = {
    "text": {(28, 12)},
    "weight": {WEIGHT.Normal},
    "reset": (34, 28),
    "auto": {(34, 28)},
    "header": {(28, 24)},
}
OWN_BUTTONS = {
    "text": {(34, 13)},
    "weight": {WEIGHT.Medium},
    "reset": (34, 34),
    "auto": {(32, 32)},
    "header": {(28, 28)},
}


def test_buttons_of_the_own_look_have_the_sizes_of_the_design(window, look):
    panel = window.panel
    assert button_sizes(panel) == WINDOWS_BUTTONS
    look("godraw")
    assert button_sizes(panel) == OWN_BUTTONS
    # As far from each other as in the look of Windows. The design has 8
    # between those of the manual timer, with which their texts would not
    # fit in the narrowest panel.
    assert panel.finish_button.x() - panel.start_button.geometry().right() - 1 == 6
    gap = panel.auto_reset_button.x() - panel.auto_finish_button.geometry().right()
    assert gap - 1 == 6
    look("windows")
    assert button_sizes(panel) == WINDOWS_BUTTONS


def seen(window, widget):
    """A part of the window as it is drawn there, on what is behind it."""
    place = QRect(widget.mapTo(window, QPoint()), widget.size())
    return shot(window).copy(place)


def over(color, behind):
    """A color that does not cover all of what it is drawn on."""
    part = color.alphaF()
    mixed = [
        round(a * part + b * (1 - part))
        for a, b in zip(color.getRgb()[:3], behind.getRgb()[:3], strict=True)
    ]
    return QColor(*mixed)


def colors(image):
    return {
        image.pixelColor(x, y).name()
        for x in range(image.width())
        for y in range(image.height())
    }


def furthest(image, color):
    """The color of the point of a picture that is the least like a color."""

    def distance(point):
        other = image.pixelColor(*point)
        return sum(abs(a - b) for a, b in zip(other.getRgb(), color.getRgb()))

    points = [(x, y) for x in range(image.width()) for y in range(image.height())]
    return image.pixelColor(*max(points, key=distance))


def test_buttons_of_the_own_look_are_shapes_without_lines(
    dark, window, look, set_accent
):
    panel = window.panel
    set_accent("#c04060")
    window.set_appearance(0, False)
    look("godraw")
    accent = QColor(OWN_ACCENT[dark])
    on_block, on_window = QColor(OWN_BLOCK[dark]), QColor(OWN_BACKGROUND[dark])
    faint = over(ink(dark, 6), on_block)
    assert faint not in (on_block, accent)

    def shape(button, fill, behind):
        """Filled to its sides, with a half circle at each end."""
        image = seen(window, button)
        width, height = button.width(), button.height()
        name = button.accessibleName() or button.text()
        # A circle only touches its sides, where it is drawn a little fainter.
        by = 2 if width > height else 8
        for x, y in ((height // 2, 0), (width // 2, height - 1), (1, height // 2)):
            assert near(image.pixelColor(x, y), fill, by), (name, x, y)
        for x, y in ((1, 1), (width - 2, 1), (1, height - 2), (width - 2, height - 2)):
            assert image.pixelColor(x, y) == behind, (name, x, y)
        # Outside a half circle, but inside a corner of 8.
        for x, y in ((3, 3), (width - 4, 3), (3, height - 4), (width - 4, height - 4)):
            assert image.pixelColor(x, y) == behind, (name, x, y)
        # Inside a circle as high as the button, outside corners of 5.
        inside = round(height / 2 * 0.3) + 1
        assert near(image.pixelColor(inside, inside), fill, 2), name
        return image

    # The first button of the manual timer, in the accent of the look. What
    # it says is in the color for text on the accent.
    start = shape(panel.start_button, accent, on_block)
    written = on_accent(dark)
    assert written.name() == ("#2b221b" if dark else "#ffffff")
    # A copy, which can be changed.
    on_accent(dark).setAlpha(1)
    assert on_accent(dark).alpha() == 255 == theme.OWN_INK[0].alpha()
    # Of its right half, without the ends, where only the text is.
    width, height = panel.start_button.width(), panel.start_button.height()
    text = start.copy(width // 2, 0, width // 2 - height, height)
    assert near(furthest(text, accent), written, 12)
    # The others are a little darker or lighter than what they are on.
    for button in (
        panel.finish_button,
        panel.reset_button,
        panel.auto_finish_button,
        panel.auto_reset_button,
    ):
        image = shape(button, faint, on_block)
        # Its icon is in its middle.
        drawn = [
            (x, y)
            for x in range(image.width())
            for y in range(image.height())
            if not near(image.pixelColor(x, y), faint, 2)
            and 4 < x < image.width() - 5
            and 4 < y < image.height() - 5
        ]
        if button.width() == button.height():
            left, right = min(x for x, _ in drawn), max(x for x, _ in drawn)
            assert abs(left + right + 1 - button.width()) <= 2, button.accessibleName()
    # Also those that undo, which are only there after something was done.
    panel.finish_button.hide()
    for button in (panel.undo_button, panel.auto_undo_button):
        button.show()
        QApplication.processEvents()
        shape(button, faint, on_block)
        button.hide()
    panel.finish_button.show()
    QApplication.processEvents()
    # Those of the title bar are only there when the mouse is over them.
    assert colors(seen(window, panel.menu_button)) - {on_window.name()}
    assert seen(window, panel.menu_button).pixelColor(3, 14) == on_window
    # But the pin is a circle in the accent while the panel is pinned.
    panel.set_pinned(True)
    QApplication.processEvents()
    shape(panel.pin_button, accent, on_window)
    panel.set_pinned(False)
    QApplication.processEvents()
    assert seen(window, panel.pin_button).pixelColor(14, 1) == on_window
    # The accent of Windows does not change them.
    set_accent("#40a060")
    shape(panel.start_button, accent, on_block)
    look("windows")
    start = seen(window, panel.start_button)
    assert start.pixelColor(6, 14).name() == "#40a060"
    # With corners of 5 and a line around them again.
    assert start.pixelColor(5, 5).name() == "#40a060"
    finish = seen(window, panel.finish_button)
    middle = panel.finish_button.width() // 2
    assert finish.pixelColor(middle, 27) != finish.pixelColor(6, 14)


def states(sheet):
    """The background and the color of the text in each state of a button,
    as its style sheet has them."""
    found = {}
    for rule in sheet.split("}"):
        if rule.startswith("QAbstractButton"):
            selector, body = rule.split("{")
            values = dict(value.split(":", 1) for value in body.split(";"))
            # No line, and a half circle at each end, in every state.
            assert values.pop("border") == "none"
            assert values.pop("border-radius") == "17px"
            state = selector.removeprefix("QAbstractButton")
            assert state not in found and set(values) == {"background", "color"}
            found[state] = values["background"], values["color"]
    return found


def rgba(color, percent=100):
    red, green, blue, _ = color.getRgb()
    return f"rgba({red},{green},{blue},{round(255 * percent / 100)})"


@pytest.mark.parametrize("dark", [False, True])
def test_buttons_of_the_own_look_have_a_color_for_each_state(dark):
    accent = QColor(OWN_ACCENT[dark])
    text, on = rgba(QColor(OWN_INK[dark])), rgba(on_accent(dark))

    def faint(percent):
        return rgba(QColor(OWN_INK[dark]), percent)

    # Fainter while the mouse is over it, and more while it is pressed.
    in_accent = {
        "": (rgba(accent), on),
        ":hover": (rgba(accent, 90), on),
        ":pressed": (rgba(accent, 80), on),
    }
    assert states(own_button_style(dark, accent, 17, "accent")) == in_accent
    # Stronger while the mouse is over it, and more while it is pressed.
    assert states(own_button_style(dark, accent, 17, "plain")) == {
        "": (faint(6), text),
        ":hover": (faint(10), text),
        ":pressed": (faint(14), text),
    }
    # Only there under the mouse, and in the accent while it is checked.
    assert states(own_button_style(dark, accent, 17, "clear")) == {
        "": (faint(0), text),
        ":hover": (faint(6), text),
        ":pressed": (faint(10), text),
        **{f":checked{state}": colors for state, colors in in_accent.items()},
    }
    # The panel never has a button that cannot be used.
    for kind in ("accent", "plain", "clear"):
        assert "disabled" not in own_button_style(dark, accent, 17, kind)


def put_mouse(button, over_it):
    """Tell a button that the mouse came to its middle, or left it."""
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, over_it)
    middle = QPointF(button.rect().center())
    place = QPointF(button.mapToGlobal(button.rect().center()))
    if over_it:
        QApplication.sendEvent(button, QEnterEvent(middle, middle, place))
        hover = QHoverEvent(QEvent.Type.HoverEnter, middle, place, QPointF(-1, -1))
        QApplication.sendEvent(button, hover)
        # A button only knows from this that the mouse is over it.
        send_mouse(button, QEvent.Type.MouseMove, place.toPoint())
    else:
        QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))
        hover = QHoverEvent(QEvent.Type.HoverLeave, QPointF(-1, -1), place, middle)
        QApplication.sendEvent(button, hover)
    QApplication.processEvents()


def test_buttons_of_the_own_look_are_drawn_as_the_mouse_is(dark, window, look):
    panel = window.panel
    window.set_appearance(0, False)
    look("godraw")
    accent, text = QColor(OWN_ACCENT[dark]), QColor(OWN_INK[dark])
    on_block, on_window = QColor(OWN_BLOCK[dark]), QColor(OWN_BACKGROUND[dark])

    def part(color, percent, behind):
        color = QColor(color)
        color.setAlpha(round(255 * percent / 100))
        return over(color, behind)

    # Each with what it is usually, under the mouse, and while pressed.
    for button, color, parts, behind in (
        (panel.start_button, accent, (100, 90, 80), on_block),
        (panel.finish_button, text, (6, 10, 14), on_block),
        (panel.auto_reset_button, text, (6, 10, 14), on_block),
        (panel.menu_button, text, (0, 6, 10), on_window),
    ):
        name = button.accessibleName() or button.text()
        # Where nothing is written.
        point = QPoint(button.width() // 2, 3)
        usual, under, pressed = (part(color, share, behind) for share in parts)
        assert len({usual.name(), under.name(), pressed.name()}) == 3
        assert near(seen(window, button).pixelColor(point), usual, 2), name
        put_mouse(button, True)
        assert near(seen(window, button).pixelColor(point), under, 2), name
        place = button.mapToGlobal(button.rect().center())
        send_mouse(button, QEvent.Type.MouseButtonPress, place)
        QApplication.processEvents()
        assert near(seen(window, button).pixelColor(point), pressed, 2), name
        # Released beside it, which does not click it.
        outside = button.mapToGlobal(QPoint(-20, -20))
        send_mouse(button, QEvent.Type.MouseMove, outside)
        send_mouse(button, QEvent.Type.MouseButtonRelease, outside)
        put_mouse(button, False)
        assert near(seen(window, button).pixelColor(point), usual, 2), name
    # The pin of a pinned panel stays in the accent, fainter.
    panel.set_pinned(True)
    QApplication.processEvents()
    point = QPoint(14, 4)
    assert near(seen(window, panel.pin_button).pixelColor(point), accent, 2)
    put_mouse(panel.pin_button, True)
    under = part(accent, 90, on_window)
    assert under != accent
    assert near(seen(window, panel.pin_button).pixelColor(point), under, 2)
    put_mouse(panel.pin_button, False)
    assert near(seen(window, panel.pin_button).pixelColor(point), accent, 2)


def test_buttons_of_the_look_of_windows_are_drawn_as_before(dark, window, look):
    panel = window.panel
    panel.set_pinned(True)
    buttons = (
        panel.start_button,
        panel.finish_button,
        panel.reset_button,
        panel.auto_finish_button,
        panel.auto_reset_button,
        panel.pin_button,
        panel.menu_button,
    )
    QApplication.processEvents()
    before = [shot(button) for button in buttons]
    look("godraw")
    assert all(shot(button) != old for button, old in zip(buttons, before, strict=True))
    look("windows")
    assert [shot(button) for button in buttons] == before


def test_progress_of_the_own_look_is_higher_on_a_faint_track(dark, window, look):
    panel = window.panel
    bar = panel.goal_progress
    window.set_appearance(0, False)
    panel.set_totals(Totals(30 * 60_000, 0, 1))
    # Until it has grown to what it shows.
    QTest.qWait(300)
    assert bar.height() == 4
    image = seen(window, bar)
    width = bar.width()
    assert image.pixelColor(3, 2) == PROGRESS[dark]
    # What is left to do is a thin line.
    rest = 3 * width // 4
    assert image.pixelColor(rest, 0) != image.pixelColor(rest, 2)
    assert image.pixelColor(rest, 0) == image.pixelColor(rest, 3)
    look("godraw")
    assert bar.height() == 6
    image = seen(window, bar)
    width = bar.width()
    on_block = QColor(OWN_BLOCK[dark])
    track = over(ink(dark, 10), on_block)
    # Half of the goal, in the accent, on a track with round ends.
    for x, y in ((width // 4, 3), (width // 4, 0), (width // 4, 5)):
        assert image.pixelColor(x, y) == QColor(OWN_ACCENT[dark]), (x, y)
    for x, y in ((3 * width // 4, 3), (3 * width // 4, 0), (width - 4, 3)):
        assert near(image.pixelColor(x, y), track, 2), (x, y)
    for x, y in ((0, 0), (0, 5), (width - 1, 0), (width - 1, 5)):
        assert near(image.pixelColor(x, y), on_block, 8), (x, y)
        assert image.pixelColor(x, y) not in (track, QColor(OWN_ACCENT[dark]))
    # It grows to what it shows: it is drawn as far as it has grown.
    bar.shown = 15
    QApplication.processEvents()
    image = seen(window, bar)
    assert image.pixelColor(width // 8, 3) == QColor(OWN_ACCENT[dark])
    assert near(image.pixelColor(3 * width // 8, 3), track, 2)
    bar.shown = bar.value()
    look("windows")
    assert bar.height() == 4
    assert seen(window, bar).pixelColor(3, 2) == PROGRESS[dark]


def option_titles(panel):
    return [title for title, _, _ in panel._option_rows]


def needed_width(title):
    """How wide the text of a title is."""
    plain = CaptionLabel(title.text())
    plain.setFont(title.font())
    return plain.sizeHint().width()


def test_titles_of_the_options_are_before_them_in_the_own_look(dark, window, look):
    panel = window.panel
    window.set_appearance(0, False)
    look("godraw")
    rows = panel.category_buttons, panel.step_buttons
    rows[0][0].setChecked(True)
    for _ in range(3):
        QApplication.processEvents()
    titles = option_titles(panel)
    card = titles[0].parentWidget()
    # Both titles are as wide as the wider one needs, so that the names of
    # both rows begin at the same place.
    wide = max(needed_width(title) for title in titles)
    assert [title.width() for title in titles] == [wide, wide]
    for title, buttons in zip(titles, rows):
        first = buttons[0]
        # As far from the side of the block as the texts of the other blocks.
        assert title.x() == 16
        # Beside the first line of names, in the middle of its height.
        assert (title.y(), title.height()) == (first.y(), first.height()) == (first.y(), 28)
        # Where its text is too, like the names: not only its room.
        middle = title.y() + title.contentsRect().center().y()
        assert middle == first.geometry().center().y()
        assert title.contentsRect().height() < 28
        # Its names begin 14 after it, with the room of the dot of the first.
        assert first.x() == 16 + wide + 14
        assert all(button.y() == first.y() for button in buttons[:3])
    # The dot of what is chosen is not at the side of the block, and not at
    # the title either.
    image = seen(window, card)
    accent = QColor(OWN_ACCENT[dark])
    dots = [
        x
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y) == accent
    ]
    start = rows[0][0].x()
    # It is 5 wide, and its outermost points are fainter.
    assert start <= min(dots) <= start + 1 and start + 3 <= max(dots) <= start + 4
    assert min(dots) - titles[0].geometry().right() >= 14


def test_names_on_another_line_begin_where_the_first_name_does(window, look):
    panel = window.panel
    look("godraw")
    names = [f"Name {number}" for number in range(12)]
    buttons = panel.set_options(0, names)
    for _ in range(3):
        QApplication.processEvents()
    first, title = buttons[0], option_titles(panel)[0]
    lines = sorted({button.y() for button in buttons})
    assert len(lines) >= 3
    for line in lines:
        assert min(button.x() for button in buttons if button.y() == line) == first.x()
    # The title stays beside the first line, and the block is as high as
    # all lines need.
    assert title.y() == first.y() and title.height() == 28
    card = title.parentWidget()
    steps = option_titles(panel)[1]
    assert steps.y() >= lines[-1] + 28
    assert card.height() >= steps.y() + 28


def test_titles_of_the_options_are_above_them_in_the_look_of_windows(window, look):
    panel = window.panel

    def places():
        for _ in range(3):
            QApplication.processEvents()
        widgets = option_titles(panel) + panel.category_buttons + panel.step_buttons
        return [widget.geometry() for widget in widgets]

    usual = places()
    titles, first = option_titles(panel), panel.category_buttons[0]
    assert titles[0].x() == first.x() == 13
    # With 4 between them, like between the lines of names.
    assert first.y() - titles[0].geometry().bottom() - 1 == 4
    assert titles[0].height() < 28 and titles[0].width() > 200
    look("godraw")
    assert places() != usual
    look("windows")
    assert places() == usual


@pytest.mark.parametrize("row", [0, 1])
def test_names_of_both_rows_begin_after_the_wider_title(window, look, row):
    panel = window.panel
    look("godraw")
    titles = option_titles(panel)
    titles[row].setText("A title that is much wider")
    # Like when the language changes.
    panel._place_option_titles()
    for _ in range(3):
        QApplication.processEvents()
    wide = needed_width(titles[row])
    assert wide > 2 * needed_width(titles[1 - row])
    assert [title.width() for title in titles] == [wide, wide]
    for buttons in (panel.category_buttons, panel.step_buttons):
        assert buttons[0].x() == 16 + wide + 14


@pytest.mark.parametrize("language", ["en", "ja"])
def test_names_follow_the_titles_of_another_language(window, look, use_language, language):
    panel = window.panel
    look("godraw")
    for _ in range(3):
        QApplication.processEvents()
    before = option_titles(panel)[0].width()
    use_language(language)
    window.retranslate()
    for _ in range(3):
        QApplication.processEvents()
    titles = option_titles(panel)
    wide = max(needed_width(title) for title in titles)
    assert wide != before
    assert [title.width() for title in titles] == [wide, wide]
    for buttons in (panel.category_buttons, panel.step_buttons):
        assert buttons[0].x() == 16 + wide + 14


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_long_name_fits_beside_its_title_in_the_narrowest_panel(
    window, look, use_language, language
):
    panel = window.panel
    use_language(language)
    theme.use_fonts(language)
    try:
        look("godraw")
        window.retranslate()
        window.resize(window.minimumSize())
        long = "A name that is much too long for the room that it has " * 2
        (button,) = panel.set_options(0, [long])
        for _ in range(3):
            QApplication.processEvents()
        title = option_titles(panel)[0]
        card = title.parentWidget()
        # The title, what is between, and the name are no wider than the
        # widest name was.
        assert button.geometry().right() + 1 - title.x() <= MAX_OPTION_WIDTH
        assert button.geometry().right() < card.width() - 16
        assert button.text().endswith("\u2026") and button.toolTip()
        assert button.width() > 60
    finally:
        use_style("windows")
        theme.use_fonts(strings.LANGUAGES[0])


def test_row_without_names_takes_no_room_in_the_own_look(window, look):
    panel = window.panel
    look("godraw")
    for _ in range(3):
        QApplication.processEvents()
    card = option_titles(panel)[0].parentWidget()
    both = card.height()
    panel.set_options(1, [])
    for _ in range(3):
        QApplication.processEvents()
    assert option_titles(panel)[1].isHidden()
    # The line of the names, and what is between the two rows.
    assert both - card.height() == 28 + card.layout().spacing()


@pytest.mark.parametrize("row", [0, 1])
@pytest.mark.parametrize("language", ["en", "ja"])
def test_title_that_is_not_shown_makes_the_other_no_wider(
    window, look, use_language, language, row
):
    panel = window.panel
    look("godraw")
    use_language(language)
    window.retranslate()
    titles = option_titles(panel)
    rows = [buttons for _, _, buttons in panel._option_rows]
    widths = [needed_width(title) for title in titles]
    # Not as wide as each other in this language.
    assert widths[0] != widths[1]
    other = 1 - row
    names = [button.text() for button in rows[row]]
    panel.set_options(row, [])
    for _ in range(3):
        QApplication.processEvents()
    assert titles[row].isHidden() and not titles[other].isHidden()
    # The title that is left is as wide as its own text, and its names
    # begin 14 after it.
    assert titles[other].width() == widths[other]
    assert rows[other][0].x() == 16 + widths[other] + 14
    # A long name is shortened to the room after that, and no more.
    assert {button.before for button in rows[other]} == {widths[other] + 14}
    around = titles[row].contentsMargins()
    assert min(around.left(), around.top(), around.right(), around.bottom()) >= 0
    # With its names again, both are as wide as the wider one.
    panel.set_options(row, names)
    for _ in range(3):
        QApplication.processEvents()
    wide = max(widths)
    assert [title.width() for title in titles] == [wide, wide]
    for buttons in rows:
        assert buttons[0].x() == 16 + wide + 14
        assert {button.before for button in buttons} == {wide + 14}


def test_titles_of_rows_without_names_need_no_room(window, look):
    panel = window.panel
    look("godraw")
    for row in (0, 1):
        panel.set_options(row, [])
    assert all(title.isHidden() for title in option_titles(panel))
    # And the first names that come are placed after their own title.
    (button,) = panel.set_options(1, ["Name"])
    for _ in range(3):
        QApplication.processEvents()
    title = option_titles(panel)[1]
    assert title.width() == needed_width(title)
    assert button.x() == 16 + title.width() + 14


def test_options_of_the_own_look_are_only_their_names(dark, window, look, set_accent):
    panel = window.panel
    set_accent("#c04060")
    window.set_appearance(0, False)
    first, second, third = panel.category_buttons[:3]
    second.setChecked(True)
    QApplication.processEvents()
    assert first.font().pixelSize() == 12
    look("godraw")
    on_block = QColor(OWN_BLOCK[dark])
    assert {button.font().pixelSize() for button in (first, second, third)} == {13}
    assert {button.height() for button in (first, second, third)} == {28}

    def name(button):
        return button.fontMetrics().horizontalAdvance(button.text())

    # Each has the room of the dot before its name, chosen or not, and 2
    # after it, for the strokes that reach past the width of a name.
    for button in (first, second, third):
        assert button.width() == 11 + name(button) + 2
        assert button.minimumSizeHint() == button.sizeHint() == button.size()
    # So the names are 18 from each other.
    assert second.x() - first.geometry().right() - 1 == 5
    assert third.x() - second.geometry().right() - 1 == 5
    assert (second.x() + 11) - (first.x() + 11 + name(first)) == 18
    # The titles begin as far from the side of the block as the texts of
    # the other blocks, and the names are after them, see below.
    card = first.parentWidget()
    titles = card.findChildren(CaptionLabel)
    assert [label.x() for label in titles] == [16, 16]
    assert [label.contentsMargins().left() for label in titles] == [0, 0]
    assert first.x() == titles[0].geometry().right() + 1 + 14
    # Nothing but the name, in the color for what is less important.
    image = seen(window, first)
    corners = ((0, 0), (first.width() - 1, 0), (0, 27), (first.width() - 1, 27))
    assert {image.pixelColor(*corner).name() for corner in corners} == {on_block.name()}
    assert near(furthest(image, on_block), QColor(OWN_SECONDARY[dark]), 30)
    # Nothing where the dot would be, and nothing in the last 2.
    before = image.copy(0, 0, 9, 28)
    after = image.copy(first.width() - 2, 0, 2, 28)
    assert colors(before) == colors(after) == {on_block.name()}
    # What is chosen has a dot of 5 in the accent, 6 before its name, which
    # is in the color of the text.
    image = seen(window, second)
    accent = QColor(OWN_ACCENT[dark])
    assert image.pixelColor(2, 14) == accent
    assert image.pixelColor(2, 11) != on_block and image.pixelColor(2, 16) != on_block
    for x, y in ((2, 9), (2, 18), (6, 14), (8, 14)):
        assert image.pixelColor(x, y) == on_block, (x, y)
    text = image.copy(11, 0, second.width() - 11, 28)
    assert near(furthest(text, on_block), QColor(OWN_INK[dark]), 30)
    # Not in the accent of Windows.
    set_accent("#40a060")
    assert seen(window, second).pixelColor(2, 14) == accent
    # Under the mouse, one that is not chosen is in the color of the text
    # too, without a dot.
    put_mouse(first, True)
    image = seen(window, first)
    assert near(furthest(image, on_block), QColor(OWN_INK[dark]), 30)
    assert colors(image.copy(0, 0, 9, 28)) == {on_block.name()}
    put_mouse(first, False)
    image = seen(window, first)
    assert near(furthest(image, on_block), QColor(OWN_SECONDARY[dark]), 30)


def test_choosing_an_option_of_the_own_look_moves_nothing(window, look):
    panel = window.panel
    look("godraw")
    buttons = panel.category_buttons + panel.step_buttons
    card = buttons[0].parentWidget()

    def places():
        QApplication.processEvents()
        return [button.geometry() for button in buttons], card.geometry()

    rows = set()
    # Also as wide as a row is when it is just full, or just not.
    for width in range(PANEL_MIN_SIZE.width(), 422, 2):
        window.resize(width, window.height())
        before = places()
        rows.add(len({button.y() for button in panel.category_buttons}))
        for button in buttons:
            button.setChecked(True)
            assert places() == before, (width, button.text())
            button.setChecked(False)
            assert places() == before, (width, button.text())
    # In one row and in more.
    assert len(rows) > 1


def test_options_of_the_look_of_windows_are_drawn_as_before(dark, window, look):
    panel = window.panel
    panel.category_buttons[1].setChecked(True)
    QApplication.processEvents()
    buttons = panel.category_buttons + panel.step_buttons
    titles = buttons[0].parent().findChildren(CaptionLabel)

    def drawn():
        return [(button.geometry(), shot(button)) for button in buttons]

    def moved():
        return [label.contentsMargins().left() for label in titles]

    before = drawn()
    assert moved() == [0, 0]
    look("godraw")
    assert all(new != old for new, old in zip(drawn(), before, strict=True))
    look("windows")
    assert drawn() == before
    assert moved() == [0, 0]


def test_rows_of_options_of_the_own_look_have_no_room_between_them(window, look):
    panel = window.panel
    names = [f"option {number}" for number in range(12)]

    def rows():
        buttons = panel.set_options(0, names)
        QApplication.processEvents()
        tops = sorted({button.y() for button in buttons})
        assert len(tops) > 1
        return tops[1] - tops[0], buttons[1].x() - buttons[0].geometry().right() - 1

    assert rows() == (28 + 4, 4)
    look("godraw")
    # Each row is high enough to be clicked. With the room that each option
    # has, the names are 18 from each other.
    assert rows() == (28, 18 - 11 - 2)
    look("windows")
    assert rows() == (28 + 4, 4)


def test_options_that_come_in_the_own_look_are_like_the_others(window, look):
    panel = window.panel
    look("godraw")
    buttons = panel.set_options(1, ["one", "A & B"])
    QApplication.processEvents()
    assert all(isinstance(button, OptionButton) for button in buttons)
    one, other = buttons
    assert one.font().pixelSize() == 13
    assert one.width() == 11 + one.fontMetrics().horizontalAdvance("one") + 2
    # The sign is written once, as in the name.
    assert other.text() == "A && B"
    assert other.width() == 11 + other.fontMetrics().horizontalAdvance("A & B") + 2
    assert other.x() - one.geometry().right() - 1 == 5


def test_long_name_of_an_option_of_the_own_look_is_shortened(window, look):
    panel = window.panel
    long = "w" * 80
    button = panel.set_options(0, [long])[0]
    QApplication.processEvents()
    shown = button.text()
    assert shown.endswith("\u2026") and long in button.toolTip()
    look("godraw")
    window.resize(PANEL_MIN_SIZE)
    for chosen in (False, True):
        button.setChecked(chosen)
        QApplication.processEvents()
        # Again, for the larger font, and with room for the dot.
        text = button.text()
        assert text.endswith("\u2026") and len(text) < len(shown)
        assert long in button.toolTip()
        # With its title before it, and what is between them, it is no
        # wider than the widest name of the look of Windows.
        room = MAX_OPTION_WIDTH - (button.x() - option_titles(panel)[0].x())
        assert room - 25 < button.width() <= room < MAX_OPTION_WIDTH - 30
        assert panel.scroll.horizontalScrollBar().maximum() == 0
    look("windows")
    assert button.text() == shown
    # One that is only too long for the larger font is only shortened for it.
    letters, metrics = 1, button.fontMetrics()
    while metrics.horizontalAdvance("w" * (letters + 1)) < MAX_OPTION_WIDTH:
        letters += 1
    middle = panel.set_options(0, ["w" * letters])[0]
    assert middle.text() == "w" * letters and middle.toolTip() == ""
    look("godraw")
    assert middle.text().endswith("\u2026") and middle.toolTip() != ""
    look("windows")
    assert middle.text() == "w" * letters and middle.toolTip() == ""
    # A short one has no tooltip in either look.
    short = panel.set_options(0, ["short"])[0]
    assert short.toolTip() == ""
    look("godraw")
    assert short.toolTip() == ""


def show_records(panel, records):
    panel.set_records(records)
    # Qt needs several steps to give new cards their places.
    for _ in range(3):
        QApplication.processEvents()


def record_places(panel):
    """Where the records and their texts are, in their block."""
    block = panel.records
    title = block.findChild(CaptionLabel)
    cards = panel.record_cards
    margins = cards[0].layout().contentsMargins()
    return {
        # Where the text of the title of the block begins.
        "title": title.x() + title.contentsMargins().left(),
        "card": cards[0].x(),
        "right": block.width() - cards[0].geometry().right() - 1,
        "name": cards[0].title.mapTo(block, QPoint()).x(),
        "inside": (margins.left(), margins.top(), margins.right(), margins.bottom()),
        "lines": cards[0].when.y() - cards[0].title.geometry().bottom() - 1,
        "first": cards[0].y() - title.geometry().bottom() - 1,
        "between": cards[1].y() - cards[0].geometry().bottom() - 1,
        "below": block.height() - cards[1].geometry().bottom() - 1,
    }


WINDOWS_RECORDS = {
    "title": 13,
    "card": 13,
    "right": 13,
    "name": 13 + 12,
    "inside": (12, 9, 12, 9),
    "lines": 0,
    "first": 4,
    "between": 4,
    "below": 11,
}
OWN_RECORDS = {
    # The texts begin where those of the other blocks do.
    "title": 16,
    "card": 8,
    "right": 8,
    "name": 16,
    "inside": (8, 4, 8, 4),
    "lines": 2,
    "first": 8,
    "between": 8,
    "below": 16,
}


def test_records_of_the_own_look_are_where_the_design_has_them(window, look):
    panel = window.panel
    show_records(panel, RECORDS)
    assert record_places(panel) == WINDOWS_RECORDS
    look("godraw")
    assert record_places(panel) == OWN_RECORDS
    # Also those that come in this look.
    show_records(panel, RECORDS[::-1])
    assert record_places(panel) == OWN_RECORDS
    look("windows")
    assert record_places(panel) == WINDOWS_RECORDS
    show_records(panel, RECORDS)
    assert record_places(panel) == WINDOWS_RECORDS


def test_records_of_the_own_look_have_no_card_until_the_mouse_is_there(
    dark, window, look
):
    panel = window.panel
    window.set_appearance(0, False)
    show_records(panel, RECORDS[:1])
    look("godraw")
    panel.scroll.ensureWidgetVisible(panel.record_cards[0], 0, 0)
    QApplication.processEvents()
    card = panel.record_cards[0]
    on_block = QColor(OWN_BLOCK[dark])
    width, height = card.width(), card.height()
    # Where nothing is written: at its sides, and in its corners.
    sides = ((0, height // 2), (width - 1, height // 2), (width // 2, 0))
    corners = ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1))

    def drawn(points, color):
        image = seen(window, card)
        return all(near(image.pixelColor(x, y), color, 1) for x, y in points)

    assert drawn(sides + corners, on_block)

    class Painted(QObject):
        times = 0

        def eventFilter(self, watched, event):
            self.times += event.type() == QEvent.Type.Paint
            return False

    def again():
        """Whether it was drawn again since the last time this was asked."""
        for _ in range(3):
            QApplication.processEvents()
        times, painted.times = painted.times, 0
        return times > 0

    painted = Painted()
    card.installEventFilter(painted)
    again()
    assert not again()
    # A little darker or lighter under the mouse, with corners of 8.
    put_mouse(card, True)
    assert again()
    under = over(ink(dark, 6), on_block)
    assert not near(under, on_block, 4)
    assert drawn(sides, under)
    assert drawn(corners, on_block)
    assert drawn([(1, 1), (width - 2, height - 2)], on_block)
    assert drawn([(3, 3), (width - 4, height - 4)], under)
    # More while it is pressed.
    place = card.mapToGlobal(card.rect().center())
    clicks = []
    card.clicked.connect(lambda: clicks.append(1))
    send_mouse(card, QEvent.Type.MouseButtonPress, place)
    assert again()
    pressed = over(ink(dark, 10), on_block)
    assert not near(pressed, under, 4)
    assert drawn(sides, pressed)
    send_mouse(card, QEvent.Type.MouseButtonRelease, place)
    assert again()
    assert clicks == [1]
    assert drawn(sides, under)
    put_mouse(card, False)
    assert again()
    card.removeEventFilter(painted)
    assert drawn(sides + corners, on_block)


def test_records_of_the_look_of_windows_are_drawn_as_before(dark, window, look):
    panel = window.panel
    show_records(panel, RECORDS)

    def drawn():
        cards = panel.record_cards
        return [(card.geometry(), shot(card)) for card in cards], shot(panel.records)

    def is_card(card):
        # A line at its sides, and a color inside, above its texts.
        image = shot(card)
        middle, last = card.height() // 2, card.width() - 1
        edges = [image.pixelColor(x, middle).alpha() for x in (0, last)]
        return all(edges) and image.pixelColor(card.width() // 2, 4).alpha() > 0

    before = drawn()
    assert all(is_card(card) for card in panel.record_cards)
    look("godraw")
    assert drawn() != before
    assert not any(is_card(card) for card in panel.record_cards)
    look("windows")
    assert drawn() == before
    assert all(is_card(card) for card in panel.record_cards)


# The time of the bar, the text of the user, and what is on the right.
WINDOWS_BAR = [
    (14, WEIGHT.Bold, "Cascadia Mono", 0, BLACK),
    (12, WEIGHT.Normal, "Segoe UI", 0, GRAY),
    (12, WEIGHT.Normal, "Segoe UI", 0, GRAY),
    (12, WEIGHT.Normal, "Segoe UI", 0, GRAY),
]
OWN_BAR = [
    (14, WEIGHT.DemiBold, SEMIBOLD, 1, OWN_INK),
    (11, WEIGHT.Normal, "Segoe UI", 0, OWN_INK),
    (11, WEIGHT.Normal, "Segoe UI", 0, OWN_INK),
    (11, WEIGHT.Normal, "Segoe UI", 0, OWN_SECONDARY),
]


def bar_texts(view):
    # The text of the user is there twice while it moves.
    return view.time, view.status.label, view.status.again, view.today


def test_texts_of_the_bar_are_written_as_the_look_has_them(bar, look):
    view = bar.bar
    view.set_today(["Today {time}"], "42m", "a text of the user")
    QApplication.processEvents()

    def fonts():
        return [label.font().toString() for label in (*bar_texts(view), view.status)]

    before, drawn = fonts(), shot(bar)
    assert [written(label) for label in bar_texts(view)] == WINDOWS_BAR
    look("godraw")
    assert [written(label) for label in bar_texts(view)] == OWN_BAR
    # The fonts for the language come after the one for the digits.
    assert view.time.font().families()[1:] == view.today.font().families()
    # How fast the text of the user moves follows its font.
    assert view.status.font() == view.status.label.font()
    look("windows")
    assert [written(label) for label in bar_texts(view)] == WINDOWS_BAR
    # In everything, as they were.
    assert fonts() == before
    assert shot(bar) == drawn


def test_bar_of_the_own_look_begins_with_a_dot(dark, bar, look):
    view = bar.bar
    # From the left of the bar: the room at its ends, and the dot.
    assert view.time.x() == 6
    assert view.width() - view.today.geometry().right() - 1 == 6
    before = seen(bar, view)
    look("godraw")
    # Its ends are round, so it has more room than that of Windows there:
    # 16 from the ends of the window, which has 6 around the bar.
    place = QRect(10, (view.height() - 6) // 2, 6, 6)
    assert view.mapTo(bar, place.topLeft()).x() == 16
    # The time begins after the dot and the room between the texts.
    assert view.time.x() == 10 + 6 + 8
    assert view.width() - view.today.geometry().right() - 1 == 10
    assert not view.running
    # Not in the accent while the time that it shows does not count.
    assert dot_of(bar, view) is None
    middle = seen(bar, view).pixelColor(place.center())
    assert near(middle, over(ink(dark, 30), block(dark, 0)), 2)
    view.set_running(True)
    QApplication.processEvents()
    dot = dot_of(bar, view)
    # Its outermost pixels are fainter.
    assert dot.adjusted(-1, -1, 1, 1).contains(place)
    assert place.adjusted(-1, -1, 1, 1).contains(dot)
    # Round: not all of a square of 6 has the color.
    assert 12 <= dot_of.pixels < 32
    image = seen(bar, view)
    assert image.pixelColor(place.center()).name() == OWN_ACCENT[dark]
    # It has no line around it: every color there is between its own and
    # that of the bar.
    ends = [color.getRgb()[:3] for color in (QColor(OWN_ACCENT[dark]), block(dark, 0))]
    for x in range(place.left() - 2, place.right() + 3):
        for y in range(place.top() - 2, place.bottom() + 3):
            parts = image.pixelColor(x, y).getRgb()[:3]
            for part, *limits in zip(parts, *ends, strict=True):
                assert min(limits) - 2 <= part <= max(limits) + 2, (x, y)
    view.set_running(False)
    QApplication.processEvents()
    assert dot_of(bar, view) is None
    # The bar of Windows has none, also while the time counts.
    view.set_running(True)
    look("windows")
    assert view.time.x() == 6
    assert seen(bar, view) == before


def test_bar_of_a_window_that_opens_in_the_own_look_is_written_like_it(app):
    use_style("godraw")
    try:
        window = godraw.floating_window.FloatingWindow()
        view = window.bar
        assert [written(label) for label in bar_texts(view)] == OWN_BAR
        assert view.layout().contentsMargins().left() == 10 + 6 + 8
        assert view.layout().contentsMargins().right() == 10
        window.deleteLater()
    finally:
        use_style("windows")


def test_dot_of_the_bar_is_drawn_again_when_it_changes(bar, look):
    view = bar.bar
    look("godraw")
    for _ in range(3):
        QApplication.processEvents()
    painted = Painted(view)

    def again():
        painted.area = QRect()
        for _ in range(3):
            QApplication.processEvents()
        return painted.area.contains(QRect(10, (view.height() - 6) // 2, 6, 6))

    assert not again()
    view.set_running(True)
    assert again()
    # Not while nothing changes: the time is written every second.
    view.set_running(True)
    assert not again()
    view.set_accent(QColor("#ff0000"))
    assert again()
    assert dot_of(bar, view, "#ff0000") is not None
    view.set_running(False)
    assert again()


def test_window_gives_its_accent_to_the_dot_of_the_bar(dark, bar, look, set_accent):
    view = bar.bar
    view.set_running(True)
    look("godraw")
    assert view.accent.name() == OWN_ACCENT[dark]
    look("windows")
    set_accent("#123456")
    assert view.accent.name() == "#123456"


def test_dot_and_texts_of_the_bar_grow_with_it(window, look, monkeypatch):
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: False)
    window.set_appearance(0, False)
    # Twice the first size of the bar, in both directions.
    window.set_sizes(QSize(400, 80), None)
    window.toggle()
    view = window.bar
    view.set_running(True)

    def sizes():
        return [label.font().pixelSize() for label in bar_texts(view)]

    assert sizes() == [28, 24, 24, 24]
    look("godraw")
    assert sizes() == [28, 22, 22, 22]
    assert view.time.x() == 20 + 12 + 16
    assert view.layout().contentsMargins().right() == 20
    dot = dot_of(window, view)
    place = QRect(20, (view.height() - 12) // 2, 12, 12)
    assert dot.adjusted(-1, -1, 1, 1).contains(place)
    assert place.adjusted(-1, -1, 1, 1).contains(dot)
    look("windows")
    assert sizes() == [28, 24, 24, 24]
    assert view.time.x() == 12


# How wide the fonts of Windows write, which the tests do not have: a time
# below ten hours, the name of a step of two Chinese characters with the
# longest total of today, and that total alone.
REAL_TIME, REAL_STEP, REAL_TODAY = 46, 99, 68


def test_bar_of_the_default_size_has_room_for_a_step_and_for_a_text(
    bar, look, monkeypatch
):
    view = bar.bar
    look("godraw")
    assert (bar.width(), view.width()) == (200, 188)

    def real(label, text):
        if label is view.time:
            return REAL_TIME
        if label is view.today:
            return REAL_STEP if text.startswith("step") else REAL_TODAY
        # A long text of the user.
        return 300

    monkeypatch.setattr(godraw.views, "_text_width", real)
    monkeypatch.setattr(view.time, "sizeHint", lambda: QSize(REAL_TIME, 20))
    view.set_time("0:12:34")
    view.set_today(["step {time}", "{time}"], "1h 42m")
    assert view.today.text() == "step 1h 42m"
    view.set_today(["{time}"], "1h 42m", "a text of the user")
    assert not view.status.isHidden() and view.status.text() == "a text of the user"
    # The room for it is that of two of its characters, or more.
    assert view.status.font().pixelSize() == 11
    layout = view.layout()
    margins = layout.contentsMargins()
    ends = margins.left() + margins.right()
    assert 188 - ends - REAL_TIME - REAL_TODAY - 2 * layout.spacing() >= 2 * 11


def test_text_on_the_right_of_the_bar_leaves_room_for_the_dot(window, look):
    window.toggle()
    view = window.bar
    long, short = "a long text {time}", "{time}"
    look("godraw")

    def shown(width):
        view.set_size(QSize(width, 28))
        view.set_today([long, short], "42m")
        return view.today.text()

    # The longest total has to fit too.
    total = max(("42m", godraw.views.widest_total()), key=len)
    needed = godraw.views._text_width(view.today, long.format(time=total))
    time = max(
        godraw.views._text_width(view.time, view.time.text()),
        view.time.sizeHint().width(),
    )
    # The room at both ends, the dot, and the room after it and the time.
    least = 10 + 6 + 8 + time + 8 + needed + 10
    assert shown(least) == "a long text 42m"
    assert shown(least - 1) == "42m"
    look("windows")
    needed = godraw.views._text_width(view.today, long.format(time=total))
    time = max(
        godraw.views._text_width(view.time, view.time.text()),
        view.time.sizeHint().width(),
    )
    other = 6 + time + 8 + needed + 6
    assert shown(other) == "a long text 42m"
    assert shown(other - 1) == "42m"
    # What fits is found again when the look changes.
    assert least != other
    narrow, wide = ("godraw", "windows") if least < other else ("windows", "godraw")
    look(narrow)
    assert shown(min(least, other)) == "a long text 42m"
    # Without the window, whose layout makes the bar as wide as before.
    use_style(wide)
    view.restyle()
    assert view.today.text() == "42m"
    use_style(narrow)
    view.restyle()
    assert view.today.text() == "a long text 42m"
