"""The window that reminds the user to draw again (F2)."""

import pytest
from helpers import contrast
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from godraw.buttons import Button
from godraw.labels import BodyLabel, SubtitleLabel
from godraw.reminder_window import ReminderWindow, place
from godraw.strings import LANGUAGES, STRINGS
from godraw.theme import BACKGROUND, look_events
from test_own_buttons import looks  # noqa: F401

LEFT = Qt.MouseButton.LeftButton
NO_MODIFIER = Qt.KeyboardModifier.NoModifier
# Between the window and the edges of the screen.
MARGIN = 16
# Around its content, and its least width: like a dialog of Windows.
PADDING = 24
WIDTH = 320
# Wider than the least width.
LONG = "W" * 40
# A space of no width, where a line can end inside a word.
GAP = chr(0x200B)
# As long as a title can be: one word, words, and Chinese without spaces.
LONG_TITLES = ["W" * 20, "WWWW WWWW WWWW WWWWW", chr(0x753B) * 20]


@pytest.fixture
def popup(app):
    widget = ReminderWindow()
    widget.set_minutes(5)
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def update():
    for _ in range(3):
        QApplication.processEvents()


def show(popup):
    popup.show()
    update()
    return popup


def click(popup):
    place = popup.button.geometry().center()
    QTest.mouseClick(popup.windowHandle(), LEFT, NO_MODIFIER, place)
    update()


def corner():
    """Return where it belongs on the primary screen."""
    return QGuiApplication.primaryScreen().availableGeometry()


def test_it_is_hidden_at_first(popup):
    assert not popup.isVisible()
    update()
    assert not popup.isVisible()


def test_it_stays_on_top_without_a_frame_or_a_button_in_the_taskbar(popup):
    flags = popup.windowFlags()
    assert popup.isWindow() and popup.parent() is None
    # Tool windows have no button in the taskbar.
    assert popup.windowType() == Qt.WindowType.Tool
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert popup.windowTitle() == STRINGS["app.name"]


def test_it_never_takes_the_keyboard_focus(popup):
    # Offscreen, every window that is shown becomes the active one. So this
    # checks what Windows uses: it does not activate such a window when it is
    # shown or clicked.
    assert popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    # Nothing in it can get the focus from Tab or a click either.
    widgets = [popup, *popup.findChildren(QWidget)]
    assert popup.button in widgets
    for widget in widgets:
        assert widget.focusPolicy() == Qt.FocusPolicy.NoFocus
    show(popup)
    assert popup.focusWidget() is None
    click(popup)
    assert popup.focusWidget() is None


@pytest.mark.parametrize(
    ("available", "expected"),
    [
        (QRect(0, 0, 1920, 1040), QPoint(1604, 904)),
        # The taskbar is at the top or on the left.
        (QRect(0, 40, 1920, 1040), QPoint(1604, 944)),
        (QRect(60, 0, 1860, 1080), QPoint(1604, 944)),
        # Another screen is the primary one.
        (QRect(-1280, 100, 1280, 984), QPoint(-316, 948)),
        (QRect(0, 0, 800, 800), QPoint(484, 664)),
    ],
)
def test_place_is_the_lower_right_corner_with_a_margin(available, expected):
    size = QSize(300, 120)
    position = place(size, available)
    assert position == expected
    rect = QRect(position, size)
    assert available.contains(rect)
    assert available.right() - rect.right() == MARGIN
    assert available.bottom() - rect.bottom() == MARGIN
    # For other sizes too.
    assert place(QSize(100, 50), available) == expected + QPoint(200, 70)


@pytest.mark.parametrize(
    ("available", "expected"),
    [
        (QRect(0, 0, 1920, 1040), QPoint(810, 460)),
        (QRect(0, 40, 1920, 1040), QPoint(810, 500)),
        (QRect(60, 0, 1860, 1080), QPoint(840, 480)),
        (QRect(-1280, 100, 1280, 984), QPoint(-790, 532)),
        (QRect(0, 0, 800, 800), QPoint(250, 340)),
    ],
)
def test_place_can_be_the_middle_of_the_screen(available, expected):
    size = QSize(300, 120)
    position = place(size, available, True)
    assert position == expected
    rect = QRect(position, size)
    # The same space on both sides, and above and below it.
    assert rect.left() - available.left() == available.right() - rect.right()
    assert rect.top() - available.top() == available.bottom() - rect.bottom()
    assert place(QSize(100, 50), available, True) == expected + QPoint(100, 35)
    assert place(size, available, False) == place(size, available)
    assert place(size, available) != position


def in_the_middle(popup):
    return QRect(place(popup.size(), corner(), True), popup.size())


def in_the_corner(popup):
    return QRect(place(popup.size(), corner()), popup.size())


def test_it_is_in_the_corner_until_it_is_centered(popup):
    show(popup)
    assert popup.geometry() == in_the_corner(popup) != in_the_middle(popup)
    # At once, while it is shown.
    popup.set_centered(True)
    assert popup.geometry() == in_the_middle(popup)
    popup.hide()
    update()
    popup.move(10, 20)
    show(popup)
    assert popup.geometry() == in_the_middle(popup)
    # Also when its size changes.
    height = popup.height()
    popup.set_title(LONG)
    update()
    assert popup.height() > height
    assert popup.geometry() == in_the_middle(popup)
    popup.set_centered(False)
    assert popup.geometry() == in_the_corner(popup)
    # Also while it is hidden.
    popup.hide()
    popup.set_centered(True)
    update()
    show(popup)
    assert popup.geometry() == in_the_middle(popup)
    popup.hide()
    popup.set_centered(False)
    show(popup)
    assert popup.geometry() == in_the_corner(popup)


def test_it_has_its_own_title_unless_another_one_is_set(popup):
    own = STRINGS["reminder.title"]
    assert popup.title.text() == own
    popup.set_title("Draw now")
    assert popup.title.text() == "Draw now"
    # The rest stays.
    assert popup.text.text() == STRINGS["reminder.text"].format(minutes=5)
    popup.set_minutes(7)
    assert popup.title.text() == "Draw now"
    popup.set_title("")
    assert popup.title.text() == own
    popup.set_title("Other")
    popup.set_title("Other")
    assert popup.title.text() == "Other"
    # Shown as it is, not as rich text.
    popup.set_title("<b>a</b> &amp;")
    show(popup)
    assert popup.title.text() == "<b>a</b> &amp;"
    assert popup.title.textFormat() == Qt.TextFormat.PlainText
    needed = popup.title.fontMetrics().horizontalAdvance("<b>a</b> &amp;")
    assert popup.title.sizeHint().width() >= needed


def test_it_is_placed_every_time_it_is_shown(popup):
    assert corner().width() > 400 and corner().height() > 300
    show(popup)
    expected = QRect(place(popup.size(), corner()), popup.size())
    assert popup.geometry() == expected
    assert corner().contains(popup.geometry())
    # Windows may move it, for example when the screens change.
    popup.move(10, 20)
    popup.hide()
    update()
    show(popup)
    assert popup.geometry() == expected


def test_it_uses_the_primary_screen_without_the_taskbar(popup, monkeypatch):
    class Screen:
        def geometry(self):
            return QRect(0, 0, 1000, 800)

        def availableGeometry(self):
            return QRect(60, 0, 940, 760)

    monkeypatch.setattr(QGuiApplication, "primaryScreen", Screen)
    show(popup)
    assert popup.geometry().bottomRight() == QPoint(983, 743)
    monkeypatch.setattr(Screen, "availableGeometry", lambda self: QRect(0, 40, 90, 70))
    popup.hide()
    show(popup)
    assert popup.geometry().bottomRight() == QPoint(73, 93)


def test_it_stays_in_the_corner_when_its_size_changes(popup):
    show(popup)
    before = popup.size()
    popup.set_title(LONG)
    update()
    assert popup.width() == before.width() and popup.height() > before.height()
    larger = popup.size()
    assert popup.geometry() == QRect(place(larger, corner()), larger)
    popup.set_title("")
    update()
    assert popup.size() == before
    assert popup.geometry() == QRect(place(before, corner()), before)
    # Also while it is hidden.
    popup.hide()
    popup.set_title(LONG)
    update()
    show(popup)
    assert popup.size() == larger
    assert popup.geometry() == QRect(place(larger, corner()), larger)


def test_it_says_how_long_there_was_no_drawing(popup):
    assert type(popup.title) is SubtitleLabel and type(popup.text) is BodyLabel
    assert popup.title.text() == STRINGS["reminder.title"]
    assert popup.text.text() == STRINGS["reminder.text"].format(minutes=5)
    assert "5" in popup.text.text() and "{" not in popup.text.text()
    assert type(popup.button) is Button
    assert popup.button.text() == STRINGS["reminder.dismiss"]
    popup.set_minutes(60)
    assert popup.text.text() == STRINGS["reminder.text"].format(minutes=60)
    assert "60" in popup.text.text()
    assert popup.title.text() == STRINGS["reminder.title"]


def drawn(label):
    """Where the text of a label is drawn, in as many lines as it needs."""
    wrap = int(Qt.TextFlag.TextWordWrap)
    return label.fontMetrics().boundingRect(label.contentsRect(), wrap, label.text())


def lines(label):
    return round(drawn(label).height() / label.fontMetrics().lineSpacing())


@pytest.mark.parametrize("minutes", [1, 5, 60])
@pytest.mark.parametrize("title", [None, *LONG_TITLES, LONG])
def test_everything_fits_with_the_same_space_around_it(popup, minutes, title):
    popup.set_minutes(minutes)
    show(popup)
    short = popup.height()
    assert lines(popup.title) == 1
    if title:
        popup.set_title(title)
        update()
    title, text, button = popup.title, popup.text, popup.button
    inside = popup.rect().adjusted(PADDING, PADDING, -PADDING, -PADDING)
    needed = {}
    for widget in (text, button):
        assert widget.isVisible()
        assert inside.contains(widget.geometry())
        needed[widget] = widget.fontMetrics().horizontalAdvance(widget.text())
        assert widget.contentsRect().width() >= needed[widget]
        assert widget.height() >= widget.sizeHint().height()
    # The title has room for each of its lines.
    assert title.isVisible()
    assert inside.contains(title.geometry())
    assert title.contentsRect().contains(drawn(title))
    assert title.height() == title.heightForWidth(title.width())
    assert lines(title) == (1 if popup._title == "" else 3 if popup._title == LONG else 2)
    # Words that fit stay in one piece.
    assert (GAP in title.text()) == (popup._title in (LONG, LONG_TITLES[0], LONG_TITLES[2]))
    # Large enough to be noticed. A long title does not make it wider, but
    # higher by the lines that it needs.
    assert needed[text] <= WIDTH - 2 * PADDING
    assert popup.width() == WIDTH
    more = (lines(title) - 1) * title.fontMetrics().lineSpacing()
    assert popup.height() == popup.sizeHint().height() == short + more
    assert short < 200
    assert title.geometry().topLeft() == inside.topLeft()
    assert text.geometry().left() == inside.left()
    assert text.geometry().top() - title.geometry().bottom() - 1 == 12
    # The button is below the text, on the right, like in a dialog.
    assert button.geometry().top() - text.geometry().bottom() - 1 == PADDING
    assert button.geometry().bottomRight() == inside.bottomRight()
    assert button.size() == button.sizeHint()
    # The sizes of text in Windows: Subtitle and Body.
    assert title.font().pixelSize() == 20 and text.font().pixelSize() == 14
    assert title.font().weight() > text.font().weight()


def test_long_word_of_a_title_can_go_on_in_the_next_line(popup):
    room = WIDTH - 2 * PADDING
    wide = popup.title.fontMetrics().horizontalAdvance
    assert popup.title.wordWrap()
    assert wide("W" * 20) > room > wide("W" * 10)
    # A label only ends a line between words.
    popup.set_title("W" * 20)
    assert popup.title.text() == GAP.join("W" * 20)
    # Not a word that fits, which stays in one piece.
    popup.set_title("W" * 10)
    assert popup.title.text() == "W" * 10
    popup.set_title("Now get back to it")
    assert popup.title.text() == "Now get back to it"
    popup.set_title("WWW " + "W" * 16)
    assert popup.title.text() == "WWW " + GAP.join("W" * 16)
    popup.set_title("")
    assert popup.title.text() == STRINGS["reminder.title"]


@pytest.mark.parametrize("letter", ["W", "m", "i", chr(0x753B)])
def test_only_a_word_that_is_wider_than_the_title_can_be_is_broken(popup, letter):
    room = WIDTH - 2 * PADDING
    show(popup)
    wide = popup.title.fontMetrics().horizontalAdvance
    # As many of the letter as fit in one line.
    most = next(n for n in range(200, 0, -1) if wide(letter * n) <= room)
    assert wide(letter * most) <= room < wide(letter * (most + 1))
    popup.set_title(letter * most)
    update()
    assert popup.title.text() == letter * most
    assert lines(popup.title) == 1 and popup.width() == WIDTH
    # With one more, it would make the window wider.
    popup.set_title(letter * (most + 1))
    update()
    assert popup.title.text() == GAP.join(letter * (most + 1))
    assert lines(popup.title) == 2 and popup.width() == WIDTH
    assert popup.title.contentsRect().contains(drawn(popup.title))


def word_as_wide_as(width, wide):
    """A word of these letters that is exactly this wide."""
    for many in range(width // wide("W"), -1, -1):
        for some in range(40):
            for few in range(40):
                word = "W" * many + "i" * some + "t" * few
                if wide(word) == width:
                    return word
    raise AssertionError(width)


def test_word_is_broken_from_one_pixel_more_than_the_title_can_be(popup):
    room = WIDTH - 2 * PADDING
    show(popup)
    wide = popup.title.fontMetrics().horizontalAdvance
    fits, more = word_as_wide_as(room, wide), word_as_wide_as(room + 1, wide)
    popup.set_title(fits)
    update()
    assert popup.title.text() == fits
    assert lines(popup.title) == 1 and popup.width() == WIDTH
    popup.set_title(more)
    update()
    assert popup.title.text() == GAP.join(more)
    assert lines(popup.title) == 2 and popup.width() == WIDTH


@pytest.mark.parametrize(
    "title",
    [
        " a  b ",
        "  Draw   now",
        "WW  " + "W" * 20,
        " " + "W" * 20 + "  " + "W" * 20 + " ",
        "a\tb",
    ],
)
def test_title_is_what_was_set_but_for_the_places_to_break(popup, title):
    popup.set_title(title)
    # Also the blanks at its start, and two of them in a row.
    assert popup.title.text().replace(GAP, "") == title
    assert (GAP in popup.title.text()) == ("W" * 20 in title)


def test_long_word_is_as_wide_as_in_the_font_of_the_look(popup, looks):
    room = WIDTH - 2 * PADDING
    wide = lambda text: popup.title.fontMetrics().horizontalAdvance(text)  # noqa: E731
    # The longest that fits in the font of Windows.
    word = next("W" * n for n in range(20, 0, -1) if wide("W" * n) <= room)
    popup.set_title(word)
    assert popup.title.text() == word
    looks("godraw", handwriting=True)
    popup.restyle()
    # The handwriting is larger.
    assert wide(word) > room
    assert popup.title.text() == GAP.join(word)
    looks("windows")
    popup.restyle()
    assert popup.title.text() == word


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("title", LONG_TITLES)
def test_long_title_does_not_make_it_wider_in_the_handwriting(popup, looks, language, title):
    # In a larger font, a label that breaks its lines would ask for more
    # than the least width.
    looks("godraw", language, True)
    popup.restyle()
    show(popup)
    short = popup.size()
    popup.set_title(title)
    update()
    assert lines(popup.title) >= 2
    assert popup.title.contentsRect().contains(drawn(popup.title))
    assert popup.width() == short.width() and popup.height() > short.height()


@pytest.mark.parametrize("handwriting", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_own_title_is_in_one_line_in_every_language(
    popup, looks, use_language, language, handwriting
):
    use_language(language)
    looks("godraw" if handwriting else "windows", language, handwriting)
    popup.retranslate()
    popup.restyle()
    show(popup)
    title = popup.title
    assert title.text() == STRINGS["reminder.title"]
    assert title.fontMetrics().horizontalAdvance(title.text()) <= title.width()
    assert popup.width() == WIDTH


def test_button_hides_it_and_tells_once_for_each_click(popup):
    calls = []
    popup.dismissed.connect(lambda *args: calls.append(args))
    show(popup)
    assert calls == []
    click(popup)
    assert not popup.isVisible()
    assert calls == [()]
    # Hiding it in another way tells nothing.
    show(popup)
    popup.hide()
    update()
    assert calls == [()]
    show(popup)
    click(popup)
    assert not popup.isVisible()
    assert calls == [(), ()]


def test_clicks_beside_the_button_do_nothing(popup):
    calls = []
    popup.dismissed.connect(lambda: calls.append(1))
    show(popup)
    for widget in (popup.title, popup.text):
        place = widget.geometry().center()
        QTest.mouseClick(popup.windowHandle(), LEFT, NO_MODIFIER, place)
        QTest.mouseDClick(popup.windowHandle(), LEFT, NO_MODIFIER, place)
        update()
    assert popup.isVisible() and calls == []


def extreme(image, rect, background):
    """Return the color in this part that differs most from the background."""
    colors = [
        image.pixelColor(x, y)
        for x in range(rect.left(), rect.right() + 1)
        for y in range(rect.top(), rect.bottom() + 1)
    ]
    return max(colors, key=lambda color: contrast(color, background))


def test_it_has_the_colors_of_the_app_and_can_be_read(popup, dark):
    show(popup)
    image = popup.grab().toImage()
    background = BACKGROUND[dark]
    # Not translucent, unlike the floating window.
    between = QPoint(popup.width() // 2, MARGIN // 2)
    assert image.pixelColor(between) == background
    assert image.pixelColor(between).alpha() == 255
    for widget in (popup.title, popup.text):
        assert contrast(extreme(image, widget.geometry(), background), background) > 7
    inner = popup.button.geometry().adjusted(4, 4, -4, -4)
    button = image.pixelColor(inner.topLeft())
    assert contrast(extreme(image, inner, button), button) > 7


def test_all_of_it_is_drawn_again_when_the_theme_changes(popup):
    painted = []

    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                painted.append(event.rect())
            return False

    show(popup)
    event_filter = Filter()
    popup.installEventFilter(event_filter)
    update()
    assert painted == []
    look_events.dark_changed.emit()
    update()
    # Not only what is behind the text, but the border too.
    assert painted == [popup.rect()]
    popup.removeEventFilter(event_filter)


def test_it_has_round_corners_and_a_border(popup, dark):
    show(popup)
    image = popup.grab().toImage()
    right, bottom = image.width() - 1, image.height() - 1
    background = BACKGROUND[dark]
    # The radius of windows in Windows is 8.
    for x, y, to_x, to_y in (
        (0, 0, 1, 1),
        (right, 0, -1, 1),
        (0, bottom, 1, -1),
        (right, bottom, -1, -1),
    ):
        alphas = [
            image.pixelColor(x + n * to_x, y + n * to_y).alpha() for n in range(4)
        ]
        assert alphas[:2] == [0, 0] and alphas[2] < 255 and alphas[3] == 255
        assert image.pixelColor(x + 3 * to_x, y + 3 * to_y) == background
    # A line around it, so that it can be seen on any background. Its outer
    # half is not covered by the background, like the floating window.
    for x, y in ((right // 2, 0), (0, bottom // 2), (right, bottom // 2)):
        edge = image.pixelColor(x, y)
        assert edge.alpha() > 128
        assert contrast(QColor(edge.rgb()), background) > 1.5
    assert image.pixelColor(right // 2, 1) == background
