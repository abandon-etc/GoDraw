import math
import os
import subprocess
import sys
import unicodedata

import pytest
from PySide6.QtCore import (
    QEvent,
    QPoint,
    QRect,
    QSize,
    QObject,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QPalette,
    Qt as GuiQt,
    QTextDocument,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from godraw.controls import BlockCard
from godraw.floating_window import (
    BAR_MIN_SIZE,
    BAR_SIZE,
    PANEL_MIN_SIZE,
    PANEL_SIZE,
    FloatingWindow,
)
from godraw.geometry import RESIZE_MARGIN
from godraw.labels import CaptionLabel
from godraw.options import MAX_LENGTH
from godraw.strings import STRINGS
from godraw.theme import SECONDARY_TEXT, apply_color_scheme, is_dark
from godraw.totals import Totals
from godraw.views import (
    BUTTON_HEIGHT,
    GAP,
    ElidedLabel,
    RecordCard,
    format_minutes,
    remove_widgets,
)
import guard
from helpers import send_mouse

MINUTE = 60_000
SMALL_AREA = QRect(0, 0, 640, 312)
RECORDS = [("A", "11-28 18:30", "0:04:58"), ("B", "11-28 16:56", "0:34:37")]


def rect_in(widget, ancestor):
    return QRect(widget.mapTo(ancestor, QPoint()), widget.size())


def click(widget):
    position = widget.mapToGlobal(widget.rect().center())
    send_mouse(widget, QEvent.Type.MouseButtonPress, position)
    send_mouse(widget, QEvent.Type.MouseButtonRelease, position)


def test_only_the_view_for_the_current_size_is_visible(window):
    assert window.panel.isVisible() and not window.bar.isVisible()
    window.toggle()
    assert window.bar.isVisible() and not window.panel.isVisible()
    window.toggle()
    assert window.panel.isVisible() and not window.bar.isVisible()


@pytest.mark.parametrize("can_undo", [False, True])
def test_panel_content_is_not_cut_off_or_overlapping(window, can_undo):
    window.panel.finish_button.setVisible(not can_undo)
    window.panel.undo_button.setVisible(can_undo)
    window.panel.set_records(RECORDS)
    assert check_content(window) == 5 + len(RECORDS)


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE])
def test_hidden_buttons_of_manual_timing_leave_no_gap(window, size):
    panel = window.panel
    content = panel.scroll.widget()
    buttons = (panel.start_button, panel.finish_button, panel.reset_button)
    timer_card = panel.start_button.parentWidget()

    def places():
        # Qt needs several steps.
        QTest.qWait(50)
        assert check_content(window) == 5
        cards = (timer_card, panel._options_card)
        return [rect_in(card, content) for card in cards]

    window.resize(size)
    timer, options = before = places()
    for button in buttons:
        button.hide()
    # Also without the space above them.
    removed = BUTTON_HEIGHT + 6
    assert places() == [
        timer.adjusted(0, 0, 0, -removed),
        options.translated(0, -removed),
    ]
    for button in buttons:
        button.show()
    assert places() == before


def check_content(window):
    """Check that everything fits, and return the number of cards."""
    QApplication.processEvents()
    content = window.panel.scroll.widget()
    viewport = window.panel.scroll.viewport()
    assert content.minimumSizeHint().width() <= viewport.width()
    assert content.width() <= viewport.width()
    cards = window.panel.findChildren(BlockCard)
    cards = [card for card in cards if card.isVisible()]
    # The cards of the records are in the card of their section.
    records = window.panel.record_cards
    whole = rect_in(window.panel.records, content).adjusted(1, 1, -1, -1)
    for group in ([card for card in cards if card not in records], records):
        rects = [rect_in(card, content) for card in group]
        for index, rect in enumerate(rects):
            assert (whole if group is records else content.rect()).contains(rect)
            assert not any(rect.intersects(other) for other in rects[index + 1 :])
    for card in cards:
        for button in card.findChildren(QAbstractButton):
            if button.isHidden():
                continue
            assert card.rect().contains(rect_in(button, card)), button.text()
            assert button.width() >= button.minimumSizeHint().width(), button.text()
    for buttons in (window.panel.category_buttons, window.panel.step_buttons):
        assert all(button.isVisible() for button in buttons)
    buttons = window.panel.category_buttons + window.panel.step_buttons
    rects = [rect_in(button, content) for button in buttons]
    for index, rect in enumerate(rects):
        assert not any(rect.intersects(other) for other in rects[index + 1 :])
    return len(cards)


# Many options, and the longest names with wide characters, an emoji that
# consists of two parts of UTF-16, and characters that are shown doubled.
MANY = [str(number) for number in range(100)]
WIDE = [char * MAX_LENGTH for char in ("W", chr(0x6F2B), chr(0x1F600), "&")]


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE, QSize(700, 700)])
@pytest.mark.parametrize(
    "rows",
    [([], []), (["a"], []), ([], ["a"]), (MANY, WIDE), (WIDE, MANY)],
    ids=["none", "category", "step", "many-wide", "wide-many"],
)
@pytest.mark.parametrize("state", ["shown", "collapsed", "hidden"])
def test_any_options_fit(window, size, rows, state):
    panel = window.panel
    window.resize(size)
    window._panel_size = size
    QApplication.processEvents()
    if state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.hide()
    for row, names in enumerate(rows):
        panel.set_options(row, names)
    QApplication.processEvents()
    if state == "collapsed":
        window.toggle()
    elif state == "hidden":
        window.show()
    assert window.size() == size
    # Without any options, their card is hidden, too.
    assert check_content(window) == (5 if any(rows) else 4)
    buttons = (panel.category_buttons, panel.step_buttons)
    assert [len(group) for group in buttons] == [len(names) for names in rows]
    titles = {label.text(): label for label in panel.findChildren(CaptionLabel)}
    for key, names in zip(("picker.category", "picker.step"), rows):
        assert titles[STRINGS[key]].isVisible() == bool(names)

    # Then the usual ones again, in the same place as at first.
    first = FloatingWindow()
    for row, key in enumerate(("picker.categories", "picker.steps")):
        panel.set_options(row, STRINGS[key])
        first.panel.set_options(row, STRINGS[key])
    first.resize(size)
    first.show()
    assert check_content(window) == check_content(first) == 5
    for name in ("category_buttons", "step_buttons"):
        places = [
            [rect_in(button, shown.panel) for button in getattr(shown.panel, name)]
            for shown in (window, first)
        ]
        assert places[0] == places[1]
    first.close()
    first.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class PaintWatcher(QObject):
    """Remembers where the options are whenever something is painted."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.seen = []
        self.watched = (panel, panel.scroll.viewport(), panel._options_card)
        for widget in self.watched:
            widget.installEventFilter(self)

    def places(self):
        buttons = self.panel.category_buttons + self.panel.step_buttons
        card = self.panel._options_card
        return [card.geometry(), *(rect_in(button, card) for button in buttons)]

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Paint:
            self.seen.append(self.places())
        return False


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE])
@pytest.mark.parametrize("state", ["shown", "collapsed", "hidden"])
def test_options_are_never_painted_in_the_wrong_place(window, size, state):
    panel = window.panel
    window.resize(size)
    window._panel_size = size
    QTest.qWait(50)
    watcher = PaintWatcher(panel)
    for names in (MANY, ["a"], MANY[:30], STRINGS["picker.steps"]):
        if state == "collapsed":
            window.toggle()
        elif state == "hidden":
            window.hide()
        QTest.qWait(10)
        watcher.seen.clear()
        # For example, after selecting a category with its own steps.
        panel.set_options(1, names)
        QTest.qWait(10)
        if state == "collapsed":
            window.toggle()
        elif state == "hidden":
            window.show()
        QTest.qWait(50)
        assert watcher.seen
        places = watcher.places()
        assert all(seen == places for seen in watcher.seen)


def test_only_names_that_are_too_long_are_shortened(window):
    long = '<b>&"' + chr(0x6F2B) * (MAX_LENGTH - 5)
    # Doubled, the last one would be too long.
    short = [chr(0x6F2B) * 16, "x" * MAX_LENGTH, "<b>", "&" * 18]
    for row in (0, 1):
        *buttons, button = window.panel.set_options(row, [*short, long])
        texts = [other.text() for other in buttons]
        assert texts == [name.replace("&", "&&") for name in short]
        assert not any(other.toolTip() for other in buttons)
        shown = button.text().replace("&&", "&")
        assert shown.endswith(chr(0x2026))
        assert long.startswith(shown[:-1])
        # The whole name is shown as plain text.
        assert GuiQt.mightBeRichText(button.toolTip())
        document = QTextDocument()
        document.setHtml(button.toolTip())
        assert document.toPlainText() == long


BAR_KEYS = {
    "auto": ["bar.auto_full", "bar.auto", "bar.today"],
    "manual": ["bar.manual_full", "bar.manual", "bar.today"],
    "idle": ["bar.today"],
    "failed": ["bar.save_failed"],
}


# The longest total of a day.
WIDEST_TOTAL = format_minutes(1439 * MINUTE)


def bar_texts(kind):
    """Return what the bar can say, the longest first, as the controller does."""
    return [STRINGS[key] for key in BAR_KEYS[kind]]


def check_longest_that_fits(bar, templates, total):
    """Check that the text also fits later in the day, and a longer one would not."""
    metrics = bar.today.fontMetrics()

    def widest(template):
        texts = (template.format(time=time) for time in (total, WIDEST_TOTAL))
        return max(map(metrics.horizontalAdvance, texts))

    texts = [template.format(time=total) for template in templates]
    index = texts.index(bar.today.text())
    assert widest(templates[index]) <= bar.today.width()
    for longer in templates[:index]:
        assert widest(longer) > bar.today.width()


@pytest.mark.parametrize("time", ["0:00:00", "10:00:00", "100:00:00", "1000:00:00"])
@pytest.mark.parametrize("today", [None, 0, 600 * MINUTE, 1439 * MINUTE])
@pytest.mark.parametrize(
    "size",
    [BAR_MIN_SIZE, BAR_SIZE, QSize(230, 40), QSize(294, 54), QSize(388, 68), QSize(460, 68)],
)
def test_bar_shows_the_longest_text_that_fits(window, time, today, size):
    window._bar_size = QSize(size)
    window.toggle()
    assert window.size() == window._bar_size
    bar = window.bar
    bar.set_time(time)
    total = format_minutes(today)
    for kind in BAR_KEYS:
        templates = bar_texts(kind)
        bar.set_today(templates, total)
        QApplication.processEvents()
        texts = [template.format(time=total) for template in templates]
        shown = bar.today.text()
        assert shown in texts
        for label in (bar.time, bar.today):
            assert bar.rect().contains(rect_in(label, bar))
            assert label.width() >= label.sizeHint().width()
            assert label.height() >= label.sizeHint().height()
        # The text is at the right end.
        assert bar.today.alignment() & Qt.AlignmentFlag.AlignRight
        right = bar.width() - bar.layout().contentsMargins().right()
        assert rect_in(bar.today, bar).right() == right - 1
        check_longest_that_fits(bar, templates, total)


def test_text_of_the_user_is_on_the_left_between_the_time_and_the_rest(window):
    window._bar_size = QSize(388, 68)
    window.toggle()
    bar = window.bar
    bar.set_today(bar_texts("idle"), "0m", "mine")
    QApplication.processEvents()
    assert bar.status.text() == "mine" and bar.status.isVisible()
    assert bar.today.text() == STRINGS["bar.today"].format(time="0m")
    time, status, today = (rect_in(label, bar) for label in (bar.time, bar.status, bar.today))
    spacing = bar.layout().spacing()
    assert spacing == 16
    # A little away from both, and it starts next to the time.
    assert status.left() == time.right() + 1 + spacing
    assert status.right() + 1 + spacing == today.left()
    assert bar.status.label.alignment() & Qt.AlignmentFlag.AlignLeft
    assert bar.status.label.alignment() & Qt.AlignmentFlag.AlignVCenter
    assert bar.status.height() == bar.status.label.height() == bar.height()
    assert rect_in(bar.status.label, bar) == status
    # The rest is as long as its text, at the right end.
    right = bar.width() - bar.layout().contentsMargins().right()
    assert today.right() == right - 1
    width = bar.today.fontMetrics().horizontalAdvance(bar.today.text())
    assert width <= today.width() <= width + 2
    # It looks like the rest, and grows with the bar like it.
    assert bar.status.font() == bar.status.label.font() == bar.today.font()
    assert bar.status.font().pixelSize() == 24
    assert bar.status.label.palette() == bar.today.palette()
    assert type(bar.status.label) is type(bar.today)
    window.resize(BAR_SIZE)
    QApplication.processEvents()
    assert bar.status.font().pixelSize() == 12
    # Without it, the rest has all the room again.
    bar.set_today(bar_texts("auto"), "0m")
    QApplication.processEvents()
    assert bar.status.isHidden() and bar.status.text() == ""
    assert rect_in(bar.today, bar).left() == rect_in(bar.time, bar).right() + 1 + 8


def test_rest_of_the_bar_has_room_for_text_that_is_wider_than_qt_expects(
    window, monkeypatch
):
    # Like at some scales of the screen.
    def wider(label, text):
        return math.ceil(QFontMetricsF(label.font(), label).horizontalAdvance(text)) + 3

    monkeypatch.setattr("godraw.views._text_width", wider)
    window._bar_size = QSize(388, 68)
    window.toggle()
    bar = window.bar
    bar.set_today(bar_texts("idle"), "0m", "mine")
    QApplication.processEvents()
    assert bar.status.text() == "mine"
    assert bar.today.width() >= wider(bar.today, bar.today.text())
    right = bar.width() - bar.layout().contentsMargins().right()
    assert rect_in(bar.today, bar).right() == right - 1
    # Without a text of the user, it has all the room anyway.
    bar.set_today(bar_texts("idle"), "0m")
    assert bar.today.minimumWidth() == 0


def test_bar_shows_names_and_texts_of_the_user_as_they_are(window):
    window._bar_size = QSize(388, BAR_SIZE.height())
    window.toggle()
    bar = window.bar
    # Otherwise, Qt would read these as formatting, and join the spaces.
    bar.set_today(["<i>name</i>   {time}"], "0m", "<b>mine</b>")
    for label, text in ((bar.status.label, "<b>mine</b>"), (bar.today, "<i>name</i>   0m")):
        assert label.text() == text
        assert label.textFormat() == Qt.TextFormat.PlainText
        # As wide as all of its characters.
        assert label.sizeHint().width() >= label.fontMetrics().horizontalAdvance(text)


def bar_width(bar, time, *texts):
    """Return how wide the bar must be for these texts of its three parts."""
    margins = bar.layout().contentsMargins()
    width = margins.left() + margins.right()
    bar.set_time(time)
    width += bar.time.sizeHint().width()
    metrics = QFontMetricsF(bar.today.font(), bar.today)
    for text in texts:
        width += bar.layout().spacing() + math.ceil(metrics.horizontalAdvance(text))
    return width


# Two characters of a text of the user, which are as wide as they are high.
SOME = chr(0x753B) * 2


@pytest.mark.parametrize("twice", [False, True], ids=["normal", "twice"])
@pytest.mark.parametrize("text", ["a", SOME, chr(0x753B) * 30])
def test_text_of_the_user_is_shown_if_some_of_it_fits(window, text, twice):
    window.toggle()
    bar = window.bar
    height = 68 if twice else BAR_SIZE.height()
    longer = " much longer than before" if twice else " longer"
    templates = ["{time}" + longer, "{time}"]
    # Everything is twice as large in a bar that is twice as large.
    window.resize(600, height)
    QApplication.processEvents()
    assert look(bar) == (TWICE if twice else NORMAL)
    # All of a short text, or else two characters.
    some = min((text, SOME), key=bar.today.fontMetrics().horizontalAdvance)
    needed = bar_width(bar, bar.time.text(), some, WIDEST_TOTAL + longer)
    for width, status in (
        (needed, text),
        # The longest of the rest comes first.
        (needed - 1, ""),
    ):
        window.resize(width + 2 * RESIZE_MARGIN, height)
        QApplication.processEvents()
        assert bar.width() == width
        assert look(bar) == (TWICE if twice else NORMAL)
        bar.set_today(templates, "0m", text)
        QApplication.processEvents()
        assert (bar.status.text(), bar.today.text()) == (status, "0m" + longer)
        assert bar.status.isHidden() == (status == "")
    # It is left out when the bar becomes narrower, and comes back.
    window.resize(needed + 2 * RESIZE_MARGIN, height)
    QApplication.processEvents()
    assert bar.status.text() == text
    # Between the time and the rest, however long it is.
    time, status, today = (rect_in(label, bar) for label in (bar.time, bar.status, bar.today))
    spacing = bar.layout().spacing()
    assert status.left() == time.right() + 1 + spacing
    assert status.right() + 1 + spacing == today.left()
    assert today.right() == bar.width() - bar.layout().contentsMargins().right() - 1
    if twice:
        return
    window.resize(BAR_SIZE)
    QApplication.processEvents()
    shown = text if bar.width() >= needed else ""
    assert bar.status.text() == shown and bar.status.isHidden() == (shown == "")
    assert shown == ("a" if text == "a" else "")


@pytest.mark.parametrize("then", ["short", "none"])
def test_window_is_still_dragged_when_the_text_under_the_mouse_changes(
    window, monkeypatch, then
):
    monkeypatch.setattr("godraw.floating_window.wants_animations", lambda: True)
    window.toggle()
    QApplication.processEvents()
    bar = window.bar
    now = [0.0]
    monkeypatch.setattr(bar.status, "_clock", lambda: now[0])
    long = chr(0x753B) * 30
    bar.set_today(bar_texts("idle"), "0m", long)
    QApplication.processEvents()
    # Until the start that follows the end is nearly back.
    size = bar.status.font().pixelSize()
    length = bar.status.text_width() + 2 * size
    now[0] = 1.5 + (length - 10) / (2.5 * size)
    bar.status._place()
    assert bar.status.again.x() == 10 and bar.status.again.isVisible()
    start = bar.status.again.mapTo(window, QPoint(5, bar.height() // 2))
    handle, left = window.windowHandle(), Qt.MouseButton.LeftButton
    place = window.pos()
    QTest.mousePress(handle, left, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(handle, start + QPoint(30, 20))
    QApplication.processEvents()
    assert window.pos() == place + QPoint(30, 20)
    # That hides what was pressed.
    bar.set_today(bar_texts("idle"), "0m", "a" if then == "short" else "")
    QApplication.processEvents()
    assert bar.status.again.isHidden()
    # The window has followed the mouse, which is at the same place in it.
    QTest.mouseMove(handle, start + QPoint(10, 5))
    QApplication.processEvents()
    assert window.pos() == place + QPoint(40, 25)
    QTest.mouseRelease(handle, left, Qt.KeyboardModifier.NoModifier, start)
    QApplication.processEvents()
    assert window._press_position is None
    assert window.pos() == place + QPoint(40, 25)
    # It was not a click, which would show the panel.
    assert bar.isVisible()
    # The window itself was pressed, not a label, which can be hidden
    # meanwhile, and not the bar either.
    bar.set_today(bar_texts("idle"), "0m", long)
    assert window.childAt(bar.status.mapTo(window, QPoint(5, 5))) is None


def test_long_text_of_the_user_moves_in_the_bar_while_it_is_shown(window, monkeypatch):
    monkeypatch.setattr("godraw.floating_window.wants_animations", lambda: True)
    window.toggle()
    QApplication.processEvents()
    bar = window.bar
    long = chr(0x753B) * 30
    bar.set_today(bar_texts("idle"), "0m", long)
    QApplication.processEvents()
    assert bar.status.text() == bar.status.label.text() == long
    assert bar.status.moves()
    # Only what is in its room is seen.
    assert bar.status.label.width() > bar.status.width()
    assert bar.status.width() < bar.width()
    # Not a text that fits.
    bar.set_today(bar_texts("idle"), "0m", "a")
    assert not bar.status.moves()
    bar.set_today(bar_texts("idle"), "0m", long)
    assert bar.status.moves()
    # Not while the panel is shown instead of the bar.
    window.toggle()
    QApplication.processEvents()
    assert not bar.isVisible() and not bar.status.moves()
    window.toggle()
    QApplication.processEvents()
    assert bar.status.moves()
    # Windows can be set to show no animations.
    monkeypatch.setattr("godraw.floating_window.wants_animations", lambda: False)
    bar.set_today(bar_texts("idle"), "0m", long + "!")
    assert not bar.status.moves()
    assert bar.status.label.text().endswith("\N{HORIZONTAL ELLIPSIS}")


def test_text_that_just_fits_is_shown(window):
    window.toggle()
    bar = window.bar
    bar.set_time("100:00:00")
    templates = bar_texts("auto")
    _, short, shortest = (text.format(time="0m") for text in templates)
    layout = bar.layout()
    margins = layout.contentsMargins()
    metrics = bar.today.fontMetrics()
    widest = max(
        metrics.horizontalAdvance(templates[1].format(time=time))
        for time in ("0m", WIDEST_TOTAL)
    )
    needed = (
        margins.left() + margins.right() + layout.spacing()
        + bar.time.sizeHint().width() + widest + 2 * RESIZE_MARGIN
    )
    for width, text in ((needed, short), (needed - 1, shortest)):
        window.resize(width, BAR_SIZE.height())
        QApplication.processEvents()
        bar.set_today(templates, "0m")
        assert bar.today.text() == text


def look(bar):
    """Return the font sizes of the bar, and its space around and between them."""
    layout = bar.layout()
    margins = layout.contentsMargins()
    return (
        bar.time.font().pixelSize(),
        bar.today.font().pixelSize(),
        (margins.left(), margins.top(), margins.right(), margins.bottom()),
        layout.spacing(),
    )


NORMAL = (14, 12, (6, 0, 6, 0), 8)
TWICE = (28, 24, (12, 0, 12, 0), 16)


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (BAR_SIZE, NORMAL),
        # Never smaller.
        (BAR_MIN_SIZE, NORMAL),
        # Only taller leaves room above and below, and only longer room for text.
        (QSize(200, 80), NORMAL),
        (QSize(320, 40), NORMAL),
        # The content is 188 x 28 at first, without the edges of the window.
        (QSize(388, 68), TWICE),
        (QSize(294, 54), (21, 18, (9, 0, 9, 0), 12)),
        (QSize(700, 68), TWICE),
        (QSize(388, 400), TWICE),
        # 1.25 times, rounded down, so that it never grows more than the bar.
        (QSize(247, 47), (17, 15, (7, 0, 7, 0), 10)),
    ],
)
def test_bar_text_grows_in_proportion(window, size, expected):
    window._bar_size = QSize(size)
    window.toggle()
    QApplication.processEvents()
    assert window.size() == size
    bar = window.bar
    assert look(bar) == expected
    # In the middle, from top to bottom.
    for label in (bar.time, bar.today):
        assert label.alignment() & Qt.AlignmentFlag.AlignVCenter
        assert label.height() == bar.height()


def test_bar_text_shrinks_again(window):
    window.toggle()
    bar = window.bar
    templates = bar_texts("manual")
    bar.set_today(templates, "0m")
    window.resize(388, 68)
    QApplication.processEvents()
    assert look(bar) == TWICE
    assert bar.today.text() == templates[1].format(time="0m")
    window.resize(BAR_SIZE)
    QApplication.processEvents()
    assert look(bar) == NORMAL
    assert bar.today.text() == templates[1].format(time="0m")


def test_bar_text_follows_each_size_while_an_edge_is_dragged(window):
    window.toggle()
    bar = window.bar
    templates = bar_texts("auto")
    bar.set_today(templates, "0m")
    for size, expected in (
        (QSize(388, 68), TWICE),
        (QSize(294, 54), (21, 18, (9, 0, 9, 0), 12)),
        (QSize(247, 47), (17, 15, (7, 0, 7, 0), 10)),
        (QSize(460, 68), TWICE),
        (QSize(580, 96), (42, 36, (18, 0, 18, 0), 24)),
        # Limited by the width: 308 / 188 times.
        (QSize(320, 96), (22, 19, (9, 0, 9, 0), 13)),
    ):
        window.resize(size)
        QApplication.processEvents()
        assert look(bar) == expected
        check_longest_that_fits(bar, templates, "0m")
        for label in (bar.time, bar.today):
            assert label.width() >= label.sizeHint().width()


def test_hours_and_minutes_are_written_as_chosen():
    assert (M(42), H(2), HM(1, 30)) == ("42m", "2h", "1h 30m")


def test_bar_says_more_only_when_it_is_long_enough(window):
    window.toggle()
    bar = window.bar
    templates = bar_texts("auto")
    full, short, shortest = (text.format(time="0m") for text in templates)
    # The longest one would fit now, but not with a longer total later.
    bar.set_today(templates, "0m")
    assert bar.today.text() == short
    for width, text in ((260, full), (BAR_SIZE.width(), short)):
        window.resize(width, BAR_SIZE.height())
        QApplication.processEvents()
        assert bar.today.text() == text
    # A longer time leaves less room, so in the end it only says the total.
    bar.set_time("10000:00:00")
    assert bar.today.text() == shortest
    # Even if that does not fit any more.
    bar.set_time("100000000:00:00")
    assert bar.today.text() == shortest
    bar.set_time("0:00:00")
    assert bar.today.text() == short
    assert bar.time.text() == "0:00:00"


def test_hidden_bar_chooses_its_text_for_the_size_it_will_have(window):
    assert window.bar.isHidden()
    short = STRINGS["bar.manual"].format(time="0m")
    window.bar.set_today(bar_texts("manual"), "0m")
    assert window.bar.today.text() == short
    window.toggle()
    QApplication.processEvents()
    assert window.bar.today.text() == short


def test_top_row_only_has_the_title_and_its_buttons(window):
    panel = window.panel
    top = rect_in(panel.scroll, panel).top()
    # Also a text that was shown and is hidden again.
    above = [
        label
        for label in panel.findChildren(QLabel)
        if rect_in(label, panel).bottom() < top
    ]
    assert above == [panel.title]


def test_status_of_either_card_moves_nothing_else(window):
    panel = window.panel
    window.resize(PANEL_MIN_SIZE)
    # Also nothing, like before it starts.
    manual = ["", "timer.running", "timer.paused", "timer.reset_done"]
    manual += ["timer.saved", "timer.nothing"]
    for label, keys in (
        (panel.status, manual),
        (panel.auto_status, ["auto.active", "auto.inactive"]),
    ):
        places = set()
        for key in keys:
            label.setText(STRINGS.get(key, "").format(time="100:00:00"))
            for _ in range(3):
                QApplication.processEvents()
            place = rect_in(panel.start_button, panel)
            places.add((place.getRect(), label.height()))
        assert len(places) == 1, keys


def test_panel_shrinks_and_scrolls_on_a_small_screen(app, monkeypatch):
    monkeypatch.setattr(FloatingWindow, "available_area", lambda self: SMALL_AREA)
    small = FloatingWindow()
    small.show()
    QApplication.processEvents()
    assert small.size() == PANEL_SIZE.boundedTo(SMALL_AREA.size())
    assert SMALL_AREA.contains(small.geometry())

    small.toggle()
    assert small.size() == BAR_SIZE
    bar = small.geometry()
    bar.moveBottomRight(SMALL_AREA.bottomRight())
    small.move(bar.topLeft())
    small.toggle()
    QApplication.processEvents()
    assert SMALL_AREA.contains(small.geometry())

    scroll_bar = small.panel.scroll.verticalScrollBar()
    scroll_bar.setValue(scroll_bar.maximum())
    last = rect_in(small.panel.records, small.panel.scroll.viewport())
    assert scroll_bar.maximum() > 0
    assert last.bottom() <= small.panel.scroll.viewport().rect().bottom()
    small.close()
    small.deleteLater()


def test_only_clicking_the_title_collapses_and_the_bar_expands(window):
    for target in (
        window.panel.scroll.viewport(),
        window.panel.findChild(BlockCard),
        window.panel.time,
    ):
        click(target)
        assert window.size() == PANEL_SIZE
    for _ in range(2):
        click(window.panel.title)
        assert window.size() == BAR_SIZE
        # At once, without waiting for anything.
        click(window.bar.time)
        assert window.size() == PANEL_SIZE


def test_clicking_a_button_does_not_collapse_the_panel(window):
    buttons = [
        b
        for card in window.panel.findChildren(BlockCard)
        for b in card.findChildren(QAbstractButton)
        if b.isVisible()
    ]
    assert len(buttons) == 15
    for button in buttons:
        click(button)
        assert window.size() == PANEL_SIZE, button.text()


def test_dragging_a_card_moves_the_window(window):
    card = window.panel.findChild(BlockCard)
    start = card.mapToGlobal(QPoint(5, 5))
    send_mouse(card, QEvent.Type.MouseButtonPress, start)
    send_mouse(card, QEvent.Type.MouseMove, start + QPoint(40, -30))
    send_mouse(card, QEvent.Type.MouseButtonRelease, start + QPoint(40, -30))
    assert window.pos() == QPoint(240, 170)
    assert window.size() == PANEL_SIZE


@pytest.mark.parametrize("expanded", [True, False])
def test_background_and_text_follow_the_color_scheme(window, expanded):
    if not expanded:
        window.toggle()
    view = window.panel if expanded else window.bar
    try:
        for scheme, dark in (
            (Qt.ColorScheme.Dark, True),
            (Qt.ColorScheme.Light, False),
            (Qt.ColorScheme.Dark, True),
        ):
            apply_color_scheme(scheme)
            QApplication.processEvents()
            assert is_dark() is dark
            image = window.grab().toImage()
            background = image.pixelColor(image.width() // 2, 4).lightness()
            label = view.time.grab().toImage()
            values = [
                label.pixelColor(x, y).lightness()
                for x in range(label.width())
                for y in range(label.height())
                if label.pixelColor(x, y).alpha() > 200
            ]
            assert (background < 80) if dark else (background > 180)
            # The text must contrast with the window behind it.
            assert (max(values) > 180) if dark else (min(values) < 80)
    finally:
        apply_color_scheme(Qt.ColorScheme.Light)


def test_window_is_translucent_with_clear_corners(window):
    image = window.grab().toImage()
    assert image.pixelColor(0, 0).alpha() == 0
    assert 0 < image.pixelColor(image.width() // 2, 4).alpha() < 255


def test_stats_cards_are_aligned(window):
    QApplication.processEvents()
    content = window.panel.scroll.widget()
    today, week = window.panel.today, window.panel.week
    titles = [v.parentWidget().findChild(CaptionLabel) for v in (today, week)]
    for left, right in (titles, (today, week)):
        assert rect_in(left, content).top() == rect_in(right, content).top()


def M(minutes):
    return STRINGS["stats.minutes"].format(minutes=minutes)


def H(hours):
    return STRINGS["stats.hours"].format(hours=hours)


def HM(hours, minutes):
    return STRINGS["stats.hours_minutes"].format(hours=hours, minutes=minutes)


@pytest.mark.parametrize(
    ("today", "week", "texts", "progress"),
    [
        (0, 0, (M(0), M(0)), 0),
        (MINUTE - 1, MINUTE - 1, (M(0), M(0)), 0),
        (MINUTE, 2 * MINUTE - 1, (M(1), M(1)), 1),
        # From an hour on, as hours and minutes.
        (60 * MINUTE - 1, 60 * MINUTE, (M(59), H(1)), 59),
        (60 * MINUTE, 61 * MINUTE, (H(1), HM(1, 1)), 60),
        (61 * MINUTE, 100 * 60 * MINUTE, (HM(1, 1), H(100)), 60),
        (120 * MINUTE - 1, (25 * 60 - 1) * MINUTE, (HM(1, 59), HM(24, 59)), 60),
    ],
)
def test_totals_are_rounded_down(window, today, week, texts, progress):
    panel = window.panel
    panel.set_totals(None)
    panel.set_totals(Totals(today, week, 12))
    assert [panel.today.text(), panel.week.text()] == list(texts)
    assert panel.week_count.text() == STRINGS["stats.week_count"].format(count=12)
    assert not panel.goal_progress.isHidden()
    assert panel.goal_progress.value() == progress
    # This is how much of it is painted, after its animation.
    QTest.qWait(250)
    assert panel.goal_progress.shown == progress


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE], ids=["min", "default"])
def test_totals_fit_and_move_nothing_else(window, size):
    panel = window.panel
    window.resize(size)
    content = panel.scroll.widget()
    # The widest texts, even with a day of 25 hours.
    most = Totals((25 * 60 - 1) * MINUTE, (7 * 24 + 1) * 60 * MINUTE - 1, 99999)
    places = []
    for totals in (Totals(0, 0, 0), None, Totals(MINUTE, MINUTE, 1), most, None):
        panel.set_totals(totals)
        QApplication.processEvents()
        assert panel.goal_progress.isVisible() == (totals is not None)
        for label in (panel.today, panel.week, panel.week_count):
            assert label.width() >= label.sizeHint().width()
            assert label.parentWidget().rect().contains(label.geometry())
        places.append(
            {
                widget: rect_in(widget, content)
                for widget in content.findChildren(QWidget)
                if widget.isVisible() and widget is not panel.goal_progress
            }
        )
    assert all(place == places[0] for place in places)
    assert panel.today in places[0]
    # Unknown times do not look like no time.
    zero = STRINGS["stats.minutes"].format(minutes=0)
    assert zero not in (panel.today.text(), panel.week.text())
    assert "0" not in panel.week_count.text()


def test_goal_is_written_like_the_totals(window):
    captions = [label.text() for label in window.panel.findChildren(CaptionLabel)]
    goal = STRINGS["stats.today"].format(goal=H(1))
    assert goal in captions
    # Without a unit of its own after it.
    assert goal.endswith(" " + H(1))


def test_supporting_text_uses_a_secondary_color(window):
    primary = window.panel.time
    labels = window.findChildren(CaptionLabel) + [window.panel.status]
    for label in labels:
        assert label.lightColor != primary.lightColor, label.text()
        assert label.darkColor != primary.darkColor, label.text()


def test_panel_matches_the_prototype_proportions(window):
    QApplication.processEvents()
    # Taller than the prototype, which only had one timer.
    assert window.size().toTuple() == (384, 640)
    for group in (window.panel.category_buttons, window.panel.step_buttons):
        assert len({b.mapTo(window, QPoint()).y() for b in group}) == 1
        assert {b.height() for b in group} == {28}
    assert window.panel.category_buttons[0].width() == 46
    assert window.panel.time.text() == window.bar.time.text() == "0:00:00"


def test_header_button_opens_the_menu(window):
    assert not window.menu.isVisible()
    click(window.panel.menu_button)
    assert window.menu.isVisible()
    assert window.size() == PANEL_SIZE
    window.menu.close()


def test_records_replace_the_empty_state(window):
    panel = window.panel
    assert panel.empty_state.isVisible()
    panel.set_records(RECORDS)
    QApplication.processEvents()
    assert not panel.empty_state.isVisible()
    texts = [
        [label.text() for label in card.findChildren(QLabel)]
        for card in panel.record_cards
    ]
    assert [sorted(text) for text in texts] == [sorted(r) for r in RECORDS]

    old = list(panel.record_cards)
    panel.set_records(RECORDS[:1])
    assert len(panel.record_cards) == 1
    old += panel.record_cards
    assert not any(card.isVisible() for card in old[:2])
    panel.set_records([])
    assert not panel.record_cards
    assert not any(card.isVisible() for card in old)
    assert panel.empty_state.isVisible()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not panel.findChildren(RecordCard)


def test_clicking_a_recent_record_says_which(window):
    panel = window.panel
    panel.set_records(RECORDS)
    # Qt shows the cards in a moment, before the mouse can reach them.
    QApplication.processEvents()
    clicked = []
    panel.record_clicked.connect(clicked.append)
    # Qt sends the click to what is under the pointer, which can be a text.
    for widget in (panel.record_cards[1].title, panel.record_cards[0]):
        click(widget)
    assert clicked == [1, 0]
    # Screen readers say what it shows.
    names = [card.accessibleName() for card in panel.record_cards]
    assert names == [", ".join(record) for record in RECORDS]
    # Not with the right button, which opens the menu of the window.
    card = panel.record_cards[0]
    position = card.mapToGlobal(card.rect().center())
    right = Qt.MouseButton.RightButton
    send_mouse(card, QEvent.Type.MouseButtonPress, position, right)
    send_mouse(card, QEvent.Type.MouseButtonRelease, position, right)
    # Also when it is let go while the left one is held down.
    send_mouse(card, QEvent.Type.MouseButtonPress, position, right)
    send_mouse(card, QEvent.Type.MouseButtonPress, position)
    send_mouse(card, QEvent.Type.MouseButtonRelease, position, right)
    send_mouse(card, QEvent.Type.MouseButtonRelease, position)
    # Nor after the pointer moved as far as it takes to drag, also not back.
    far = position + QPoint(QApplication.startDragDistance(), 0)
    send_mouse(card, QEvent.Type.MouseButtonPress, position)
    send_mouse(card, QEvent.Type.MouseMove, far)
    send_mouse(card, QEvent.Type.MouseMove, position)
    send_mouse(card, QEvent.Type.MouseButtonRelease, position)
    # Also when it is only let go there.
    send_mouse(card, QEvent.Type.MouseButtonPress, position)
    send_mouse(card, QEvent.Type.MouseButtonRelease, far)
    # Nor if it was replaced meanwhile, because it showed another record.
    send_mouse(card, QEvent.Type.MouseButtonPress, position)
    panel.set_records(RECORDS[1:])
    send_mouse(card, QEvent.Type.MouseButtonRelease, position)
    assert clicked == [1, 0]
    # The cards of other records say their own place.
    QApplication.processEvents()
    click(panel.record_cards[0])
    assert clicked == [1, 0, 0]
    assert window.size() == PANEL_SIZE


def test_start_and_selected_buttons_follow_the_system_accent(window):
    original = QApplication.palette()
    selected = window.panel.category_buttons[0]
    selected.setChecked(True)
    try:
        for name in ("#c04060", "#40a060"):
            palette = QPalette(original)
            palette.setColor(QPalette.ColorRole.Accent, QColor(name))
            QApplication.setPalette(palette)
            QApplication.processEvents()
            for button in (window.panel.start_button, selected):
                image = button.grab().toImage()
                pixel = image.pixelColor(6, image.height() // 2)
                assert pixel.name() == name, button.text()
    finally:
        QApplication.setPalette(original)


def blend(top, bottom):
    alpha = top.alphaF()
    return [
        channel * alpha + under * (1 - alpha)
        for channel, under in zip(top.getRgbF()[:3], bottom)
    ]


def contrast(first, second):
    """WCAG contrast ratio."""

    def luminance(rgb):
        r, g, b = (
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb
        )
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("dark", [True, False])
def test_text_is_readable_over_any_backdrop(window, dark):
    try:
        apply_color_scheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
        card = window.panel.findChild(BlockCard)
        # Cards have their new color at once.
        QApplication.processEvents()
        image = window.grab().toImage()
        corner = card.mapTo(window, QPoint(8, card.height() // 2))
        labels = window.findChildren(CaptionLabel) + [window.panel.status]
        for point in (QPoint(image.width() // 2, 4), corner):
            surface = image.pixelColor(point)
            for backdrop in ([0, 0, 0], [1, 1, 1]):
                for label in labels:
                    color = label.darkColor if dark else label.lightColor
                    ratio = contrast(color.getRgbF()[:3], blend(surface, backdrop))
                    assert ratio >= 4.5, (label.text(), backdrop, round(ratio, 2))
    finally:
        apply_color_scheme(Qt.ColorScheme.Light)


def record_title(window, title):
    window.panel.set_records([(title, "11-28 18:30", "0:04:58")])
    QApplication.processEvents()
    return window.panel.record_cards[0].title


@pytest.mark.parametrize("width", [PANEL_SIZE.width(), PANEL_MIN_SIZE.width()])
@pytest.mark.parametrize("length", [40, 200])
def test_long_record_titles_are_elided_without_widening_the_panel(
    window, width, length
):
    window.resize(width, PANEL_SIZE.height())
    title = "W" * length
    label = record_title(window, title)
    scroll = window.panel.scroll
    # The minimum width is up to date even before the panel is laid out again.
    needed = scroll.widget().minimumSizeHint().width()
    assert needed <= scroll.viewport().width()
    text_width = label.fontMetrics().horizontalAdvance(label.text())
    assert text_width <= label.width()
    assert label.text().startswith("W")
    assert label.text().endswith("\u2026")


def test_record_title_updates_when_the_panel_is_resized(window):
    title = "W" * 20
    window.resize(PANEL_MIN_SIZE)
    label = record_title(window, title)
    assert label.text() != title
    window.resize(700, PANEL_SIZE.height())
    QApplication.processEvents()
    assert label.text() == title
    window.resize(PANEL_MIN_SIZE)
    QApplication.processEvents()
    assert label.text() != title


def test_record_title_is_a_single_line(window):
    assert record_title(window, "A\nB").text() == "A B"


@pytest.mark.parametrize("title", ["<b>A</b>", "<img src='x'>", "A & B", "A &lt; B"])
def test_record_titles_are_never_interpreted_as_html(window, title):
    label = record_title(window, title)
    assert label.text() == title
    assert label.textFormat() == Qt.TextFormat.PlainText
    # Qt guesses the format of tooltips, so check what it would really show.
    tooltip = label.toolTip()
    assert GuiQt.mightBeRichText(tooltip)
    document = QTextDocument()
    document.setHtml(tooltip)
    assert document.toPlainText() == title


@pytest.mark.parametrize(
    "text",
    ["<b>A</b>", "<img src='x' width=200 height=120>", "A & B", "A &lt; B"],
)
def test_other_texts_of_a_record_are_never_interpreted_as_html(window, text):
    # The day of a record can be any text in a damaged file.
    records = [("A", "B", "0:01"), ("A", text, "0:01"), ("A", "B", text)]
    window.panel.set_records(records)
    # Qt needs several steps, now that the cards are in a card.
    for _ in range(3):
        QApplication.processEvents()
    assert window.panel.record_cards[0].height() >= 40
    usual, *cards = window.panel.record_cards
    for card, label in zip(cards, (cards[0].when, cards[1].duration)):
        assert label.text() == text
        assert label.textFormat() == Qt.TextFormat.PlainText
        # A picture would make it more than a hundred pixels higher.
        assert card.height() == usual.height()
        assert card.width() == usual.width()


@pytest.mark.parametrize("size", [PANEL_SIZE, PANEL_MIN_SIZE])
def test_long_small_text_of_a_record_is_shortened_like_its_title(window, size):
    # The day of a record can be any text in a damaged file.
    long = "day " * 50
    window.resize(size)
    window.panel.set_records([("A", "B", "0:00:01"), ("A", long, "0:00:01")])
    for _ in range(3):
        QApplication.processEvents()
    usual, card = window.panel.record_cards
    assert card.width() == usual.width()
    assert card.height() == usual.height()
    assert card.when.text().startswith("day day")
    assert card.when.text().endswith("…")
    assert long.strip() in card.when.toolTip()
    assert usual.when.text() == "B"
    # Nothing is pushed out of the window.
    assert window.panel.scroll.horizontalScrollBar().maximum() == 0
    for shown in (card, card.duration, usual.duration):
        window.panel.scroll.ensureWidgetVisible(shown, 0, 0)
        QApplication.processEvents()
        area = QRect(shown.mapTo(window, QPoint()), shown.size())
        assert window.rect().contains(area)
    assert card.duration.width() >= card.duration.sizeHint().width()
    # Like before, it is smaller and less strong than the title.
    for small in (card.when, usual.when):
        assert small.font().pixelSize() == 12 < card.title.font().pixelSize()
        assert (small.lightColor, small.darkColor) == SECONDARY_TEXT


def test_interface_text_has_no_emoji(window):
    texts = [label.text() for label in window.findChildren(QLabel)]
    for value in STRINGS.values():
        texts += value if isinstance(value, list) else [value]
    for text in texts:
        assert not [c for c in text if unicodedata.category(c) == "So"], text


def test_header_fits_and_lines_up_with_the_cards(window):
    window.resize(PANEL_MIN_SIZE)
    QApplication.processEvents()
    panel = window.panel
    title = rect_in(panel.title, panel)
    button = rect_in(panel.menu_button, panel)
    assert panel.title.text() == STRINGS["app.name"]
    assert title.width() >= panel.title.sizeHint().width()
    assert panel.rect().contains(title) and panel.rect().contains(button)
    assert not title.intersects(button)
    assert title.left() == rect_in(panel.findChild(BlockCard), panel).left()


def test_pin_button_is_left_of_the_menu_button_and_as_large(window):
    panel = window.panel
    menu = rect_in(panel.menu_button, panel)
    # Neither moves, as narrow as the panel can be and with all of the row.
    window.resize(PANEL_MIN_SIZE)
    QApplication.processEvents()
    pin = rect_in(panel.pin_button, panel)
    assert panel.pin_button.isVisible()
    assert pin.size() == menu.size()
    assert pin.top() == menu.top()
    assert rect_in(panel.title, panel).right() < pin.left()
    assert pin.right() < rect_in(panel.menu_button, panel).left()
    # The menu button is where it was without the pin button.
    moved = PANEL_SIZE.width() - PANEL_MIN_SIZE.width()
    assert rect_in(panel.menu_button, panel) == menu.translated(-moved, 0)
    assert menu.getRect() == (PANEL_SIZE.width() - 2 * RESIZE_MARGIN - 32, 0, 28, 24)
    # The title bar is as high as before.
    assert panel.header.geometry().height() == 26
    # A pin, as the library keeps the icon of its buttons.
    assert panel.pin_button._icon.name == "PIN"


def test_pin_button_has_the_accent_only_while_the_panel_stays_expanded(
    window, dark, set_accent
):
    panel = window.panel
    for name in ("#c04060", "#40a060"):
        set_accent(name)
        for on in (True, False):
            panel.set_pinned(on)
            assert panel.pin_button.isChecked() == on
            image = panel.pin_button.grab().toImage()
            # Near its edge, where the icon is not.
            filled = image.pixelColor(4, image.height() // 2).name() == name
            assert filled == on


def test_changed_text_is_shortened_at_once(app):
    label = ElidedLabel("short")
    label.resize(60, 20)
    label.show()
    QApplication.processEvents()
    assert label.text() == "short"
    # Its size does not change.
    for text, shortened in (("W" * 30, True), ("a  b", False)):
        label.set_full_text(text)
        assert (label.text() != " ".join(text.split())) == shortened
        assert label.fontMetrics().horizontalAdvance(label.text()) <= 60
        document = QTextDocument()
        document.setHtml(label.toolTip())
        assert document.toPlainText() == " ".join(text.split())
    label.close()
    label.deleteLater()


def test_removed_widgets_are_never_shown_again(app):
    class Filter(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Show:
                shown.append(watched)
            return False

    shown = []
    parent = QWidget()
    layout = QVBoxLayout(parent)
    parent.show()
    event_filter = Filter()
    for explicitly in (False, True):
        widget = QWidget()
        # Qt shows it later, when it might already have been removed.
        layout.addWidget(widget)
        if explicitly:
            widget.show()
        widget.installEventFilter(event_filter)
        remove_widgets(layout, [widget])
        assert not widget.isVisible() and layout.count() == 0
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(widget)
    assert shown == []
    parent.close()
    parent.deleteLater()


def test_default_panel_shows_everything_without_scrolling(window):
    for _ in range(3):
        QApplication.processEvents()
    assert window.size() == PANEL_SIZE
    assert window.panel.scroll.verticalScrollBar().maximum() == 0
    # Without squeezing anything either.
    content = window.panel.scroll.widget().sizeHint().height()
    assert content <= window.panel.scroll.viewport().height()
    # Both kinds of timing are on by default.
    assert window.panel.timing_off.isHidden()


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE])
@pytest.mark.parametrize("text", ["0:00:00", "99:59:59", "100:00:00", "1000:00:00"])
def test_title_of_each_card_is_beside_its_time(window, size, text):
    panel = window.panel
    window.resize(size)
    for card, time, key in (
        (panel.auto_card, panel.auto_time, "timing.automatic"),
        (panel.manual_card, panel.time, "timing.manual"),
    ):
        time.setText(text)
        for _ in range(3):
            QApplication.processEvents()
        (title,) = [
            label
            for label in card.findChildren(CaptionLabel)
            if label.text() == STRINGS[key]
        ]
        title_place, time_place = rect_in(title, card), rect_in(time, card)
        assert time_place.width() >= time.sizeHint().width()
        assert card.rect().contains(time_place)
        # Never over the title, even if it is long and the panel narrow.
        assert time_place.left() - title_place.right() - 1 >= GAP
        assert title_place.center().y() == time_place.center().y()
        # In the middle, where there is room.
        if size == PANEL_SIZE or text == "0:00:00":
            assert abs(time_place.center().x() - card.rect().center().x()) <= 1
    # Nothing became wider than the panel.
    assert check_content(window) == 5


@pytest.mark.parametrize("size", [PANEL_MIN_SIZE, PANEL_SIZE])
def test_buttons_of_the_automatic_card_are_beside_its_status(window, size):
    panel = window.panel
    window.resize(size)
    finish, undo, reset = (
        panel.auto_finish_button,
        panel.auto_undo_button,
        panel.auto_reset_button,
    )
    for _ in range(3):
        QApplication.processEvents()
    assert undo.isHidden()
    status = rect_in(panel.auto_status, panel.auto_card)
    place = rect_in(finish, panel.auto_card)
    assert status.right() < place.left()
    assert status.center().y() == place.center().y()
    # Undo takes the place of Finish, not of Reset.
    finish.hide()
    undo.show()
    for _ in range(3):
        QApplication.processEvents()
    assert rect_in(undo, panel.auto_card) == place
    assert not rect_in(reset, panel.auto_card).intersects(place)
    # They only show icons, so they say what they do.
    for button, key in ((finish, "timer.finish"), (undo, "timer.undo"), (reset, "timer.reset")):
        assert STRINGS[key] in button.toolTip()
        assert button.accessibleName() == STRINGS[key]
    # A long status wraps instead of pushing them out.
    reason = STRINGS["error.busy"]
    panel.auto_status.setText(STRINGS["auto.save_failed"].format(reason=reason))
    assert check_content(window) == 5


# Nothing is shown here. It only asks for heights, which depend on the fonts.
STATUS_HEIGHTS = guard.GUARD + """
from PySide6.QtWidgets import QApplication

app = QApplication([])
from godraw.strings import STRINGS
from godraw.views import PanelView

status = PanelView().status
heights = []
for text in (None, STRINGS["timer.running"], ""):
    if text is not None:
        status.setText(text)
    # Like a layout asks.
    if status.hasHeightForWidth():
        heights.append(status.heightForWidth(326))
    else:
        heights.append(status.sizeHint().height())
print("platform", app.platformName())
print("heights", *heights)
"""


@pytest.mark.parametrize("platform", ["offscreen", "windows"])
def test_status_that_never_had_a_text_is_as_high_as_a_line(platform):
    # With the fonts of Windows, a line with these characters is higher than
    # a label without a text. The first text must not move what is below it.
    environment = {**os.environ, "QT_QPA_PLATFORM": platform}
    result = subprocess.run(
        [sys.executable, "-c", STATUS_HEIGHTS],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = result.stdout.splitlines()
    assert f"platform {platform}" in lines
    (heights,) = [line.split()[1:] for line in lines if line.startswith("heights")]
    first, with_text, without = map(int, heights)
    assert first == with_text == without > 10


def text_span(label, ancestor):
    """Return where the text that the label draws starts and ends."""
    image = label.grab().toImage()
    empty = image.pixel(0, 0)
    columns = [
        x
        for x in range(image.width())
        if any(image.pixel(x, y) != empty for y in range(image.height()))
    ]
    left = rect_in(label, ancestor).left()
    return left + columns[0], left + columns[-1]


def settle(window):
    for _ in range(3):
        QApplication.processEvents()
    assert check_content(window) == 5


def show_status(window, label, text):
    label.setText(text)
    settle(window)


@pytest.mark.parametrize("key", ["auto.active", "auto.inactive", "auto.saved"])
def test_status_of_the_automatic_card_is_in_the_middle_of_it(window, key):
    panel = window.panel
    card, label = panel.auto_card, panel.auto_status
    # The other card says nothing before its time starts.
    panel.status.setText(STRINGS["timer.paused"])
    show_status(window, label, STRINGS[key].format(time="0:12:34"))
    left, right = text_span(label, card)
    # Like its time, and like the status of the other card.
    middle = rect_in(panel.auto_time, card).center().x()
    assert abs((left + right) / 2 - middle) <= 2
    left, right = text_span(panel.status, panel.manual_card)
    assert abs((left + right) / 2 - panel.manual_card.rect().center().x()) <= 2
    # In one line, beside the buttons.
    assert label.height() == BUTTON_HEIGHT
    assert right < rect_in(panel.auto_finish_button, card).left()


def test_status_of_the_automatic_card_with_two_lines_is_in_the_middle_too(window):
    panel = window.panel
    card, label = panel.auto_card, panel.auto_status
    lines = STRINGS["auto.saved"].format(time="0:12:34"), STRINGS["auto.inactive"]
    show_status(window, label, "\n".join(lines))
    assert label.height() > BUTTON_HEIGHT
    left, right = text_span(label, card)
    assert abs((left + right) / 2 - card.rect().center().x()) <= 2


def test_status_of_the_automatic_card_moves_left_for_a_long_text(window):
    panel = window.panel
    card, label = panel.auto_card, panel.auto_status
    middle = card.rect().center().x()
    buttons = rect_in(panel.auto_finish_button, card).left()
    words = STRINGS["auto.inactive"]
    # One that still fits in a line, but not in the middle.
    longer = words
    while label.fontMetrics().horizontalAdvance(longer + words[0]) < label.width() - 8:
        longer += words[0]
    assert len(longer) > len(words) + 2
    show_status(window, label, longer)
    assert label.height() == BUTTON_HEIGHT
    left, right = text_span(label, card)
    assert (left + right) / 2 < middle - 4
    # It only moved as far as it had to.
    assert 0 <= buttons - right <= 9
    # A short one is in the middle again, also if the label stays as it is.
    size = label.size()
    show_status(window, label, words)
    assert label.size() == size
    left, right = text_span(label, card)
    assert abs((left + right) / 2 - middle) <= 2
    # Of several lines, the longest one counts.
    show_status(window, label, words + "\n" + words[0])
    two_lines = label.height()
    show_status(window, label, longer + "\n" + words[0])
    assert label.height() == two_lines
    show_status(window, label, longer)
    # One that needs more lines has all of the room.
    show_status(window, label, longer + words)
    assert label.height() > BUTTON_HEIGHT
    assert label.contentsRect() == label.rect()
    left, right = text_span(label, card)
    assert right < buttons
    # A short one is in the middle again.
    show_status(window, label, words)
    left, right = text_span(label, card)
    assert abs((left + right) / 2 - middle) <= 2


@pytest.mark.parametrize("width", [PANEL_SIZE.width(), 332, PANEL_MIN_SIZE.width()])
def test_status_of_the_automatic_card_needs_no_more_lines_than_before(window, width):
    panel = window.panel
    label = panel.auto_status
    window.resize(width, PANEL_SIZE.height())
    settle(window)
    # What a label needs that has all of the room beside the buttons. For
    # some texts with spaces, that is more than their characters are wide.
    plain = QLabel()
    plain.setFont(label.font())
    plain.setWordWrap(True)
    words = "Auto timing is off for now while you rest a bit".split()
    texts = [" ".join(words[:count]) for count in range(2, len(words) + 1)]
    texts += [" ".join(words[start : start + 4]) for start in range(len(words) - 3)]
    texts += [text + "\nshort one" for text in texts]
    moved = 0
    for text in texts:
        show_status(window, label, text)
        plain.setText(text)
        needed = plain.heightForWidth(label.width())
        assert label.height() == max(BUTTON_HEIGHT, needed), text
        margin = label.contentsMargins().left()
        if 0 < margin < label.balance:
            moved += 1
            # It only moved as far as it had to: it would not fit in less.
            assert plain.heightForWidth(label.width() - margin - 2) > needed, text
    # Some of them fit in a line, but not in the middle.
    assert moved >= 4


def test_status_of_the_automatic_card_stays_in_a_line_in_a_narrow_panel(window):
    panel = window.panel
    card, label = panel.auto_card, panel.auto_status
    # As long as what GoDraw said here at first.
    show_status(window, label, "现在没有自动计时")
    left, right = text_span(label, card)
    assert abs((left + right) / 2 - card.rect().center().x()) <= 2
    window.resize(PANEL_MIN_SIZE)
    settle(window)
    # There is no room in the middle now, but it needs no second line.
    assert label.height() == BUTTON_HEIGHT
    left, right = text_span(label, card)
    assert (left + right) / 2 < card.rect().center().x() - 4
    assert right < rect_in(panel.auto_finish_button, card).left()
    # In the middle again when there is room.
    window.resize(PANEL_SIZE)
    settle(window)
    left, right = text_span(label, card)
    assert abs((left + right) / 2 - card.rect().center().x()) <= 2


def test_option_buttons_that_are_made_later_use_the_accent_too(window):
    accent = QColor("#c04060")
    window.panel.set_accent(accent)
    (button,) = window.panel.set_options(0, ["new"])
    button.setChecked(True)
    QApplication.processEvents()
    image = button.grab().toImage()
    assert image.pixelColor(6, image.height() // 2).name() == accent.name()
