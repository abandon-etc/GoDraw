import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QLabel

from godraw.marquee import FRAME_MS, GAP, PAUSE_MS, SPEED, Marquee

# The font of the platform for tests: a letter is half as wide as it is high.
SIZE = 12
LETTER = SIZE // 2
LONG = "x" * 20
WIDTH = len(LONG) * LETTER


def make():
    label = QLabel()
    font = label.font()
    font.setPixelSize(SIZE)
    label.setFont(font)
    return label


@pytest.fixture
def state():
    """The time in seconds, and whether Windows shows animations."""
    return {"now": 100.0, "animated": True}


@pytest.fixture
def marquee(app, state):
    widget = Marquee(make, lambda: state["animated"], lambda: state["now"])
    widget.resize(100, 20)
    widget.show()
    QApplication.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def places(marquee):
    """Return where the text and its start that follows are, from the left."""
    assert marquee.again.isHidden() != marquee.moves()
    return marquee.label.x(), marquee.again.x() if marquee.moves() else None


def test_text_waits_and_moves_as_the_user_chose():
    # About one and a half seconds at the start, and not too fast to read.
    assert (PAUSE_MS, SPEED, GAP) == (1500, 2.5, 2)
    # Often enough to look smooth.
    assert FRAME_MS == 33


def test_timer_is_as_exact_as_a_frame_is_short(marquee):
    # The usual timers of Windows only fire about every 16 ms, so the text
    # would move by one pixel and by two in turns.
    assert marquee._timer.timerType() == Qt.TimerType.PreciseTimer


def test_mouse_goes_through_it(marquee):
    # Qt drops the rest of a press on a widget that is then hidden, and its
    # labels are.
    assert marquee.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_font_of_the_tests_is_as_wide_as_expected(marquee):
    marquee.setText(LONG)
    assert marquee.text_width() == WIDTH
    assert marquee.font().pixelSize() == SIZE


def test_text_that_fits_is_shown_like_in_a_label(marquee):
    marquee.setText("short")
    assert marquee.text() == marquee.label.text() == "short"
    assert not marquee.moves()
    assert places(marquee) == (0, None)
    assert marquee.label.size() == marquee.size()
    assert marquee.label.alignment() == Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    # Also when it is exactly as wide.
    marquee.resize(marquee.text_width(), 20)
    QApplication.processEvents()
    assert not marquee.moves()
    marquee.resize(marquee.text_width() - 1, 20)
    QApplication.processEvents()
    assert marquee.moves()


def test_long_text_waits_and_then_moves_to_the_left(marquee, state):
    marquee.setText(LONG)
    assert marquee.moves()
    assert marquee.label.text() == marquee.again.text() == LONG
    gap = GAP * SIZE
    assert places(marquee) == (0, WIDTH + gap)
    assert marquee.label.width() == marquee.again.width() == WIDTH
    # It stays there for a while.
    state["now"] += (PAUSE_MS - 1) / 1000
    marquee._place()
    assert places(marquee) == (0, WIDTH + gap)
    # Then two and a half times the height of the font in a second.
    state["now"] += 0.001 + 2
    marquee._place()
    moved = round(2 * SPEED * SIZE)
    assert moved == 60
    assert places(marquee) == (-moved, WIDTH + gap - moved)


def test_text_starts_again_when_its_start_is_back(marquee, state):
    marquee.setText(LONG)
    gap = GAP * SIZE
    start = state["now"]
    again = PAUSE_MS / 1000 + (WIDTH + gap) / (SPEED * SIZE)
    state["now"] = start + again - 0.1
    marquee._place()
    # The start that follows is nearly where the text was at first.
    assert places(marquee) == (-(WIDTH + gap) + 3, 3)
    state["now"] = start + again + 0.01
    marquee._place()
    assert places(marquee) == (0, WIDTH + gap)
    # It waits there again.
    state["now"] = start + again + (PAUSE_MS - 1) / 1000
    marquee._place()
    assert places(marquee) == (0, WIDTH + gap)
    state["now"] = start + again + PAUSE_MS / 1000 + 1
    marquee._place()
    assert places(marquee) == (-30, WIDTH + gap - 30)


def test_all_of_a_text_was_seen_when_its_start_is_back(marquee, state):
    marquee.setText("short")
    # All of it is there.
    assert marquee.finished()
    marquee.setText(LONG)
    assert not marquee.finished()
    again = PAUSE_MS / 1000 + (WIDTH + GAP * SIZE) / (SPEED * SIZE)
    start = state["now"]
    state["now"] = start + again - 0.01
    assert not marquee.finished()
    state["now"] = start + again + 0.01
    assert marquee.finished()
    state["now"] = start + 3 * again
    assert marquee.finished()
    # Not of another text, or after it was hidden.
    marquee.setText(LONG + "y")
    assert not marquee.finished()
    state["now"] += 100
    assert marquee.finished()
    marquee.hide()
    assert marquee.finished()
    marquee.show()
    assert not marquee.finished()
    # It is all there is to see without animations.
    state["animated"] = False
    marquee.setText(LONG)
    assert marquee.finished()


def test_timer_moves_the_text(marquee, state):
    marquee.setText(LONG)
    assert marquee._timer.interval() == FRAME_MS
    state["now"] += PAUSE_MS / 1000 + 1
    marquee._timer.timeout.emit()
    assert marquee.label.x() == -30


def test_another_text_starts_at_its_start(marquee, state):
    marquee.setText(LONG)
    state["now"] += PAUSE_MS / 1000 + 1
    marquee._place()
    assert marquee.label.x() == -30
    # The same text again does not.
    marquee.setText(LONG)
    marquee._place()
    assert marquee.label.x() == -30
    marquee.setText(LONG + "y")
    assert places(marquee) == (0, WIDTH + LETTER + GAP * SIZE)
    assert marquee.label.text() == LONG + "y"
    marquee.setText("short")
    assert not marquee.moves()
    assert places(marquee) == (0, None)
    assert marquee.label.width() == marquee.width()


def test_text_moves_only_while_it_is_shown(marquee, state):
    marquee.setText(LONG)
    state["now"] += PAUSE_MS / 1000 + 1
    marquee._place()
    marquee.hide()
    assert not marquee.moves()
    assert not marquee._timer.isActive()
    marquee.show()
    # From its start.
    assert marquee.moves()
    assert places(marquee) == (0, WIDTH + GAP * SIZE)


def test_text_does_not_move_without_animations(marquee, state):
    state["animated"] = False
    marquee.setText(LONG)
    assert not marquee.moves()
    assert places(marquee) == (0, None)
    # It ends with an ellipsis, and all of it is still known.
    assert marquee.text() == LONG
    shown = marquee.label.text()
    assert shown.endswith("\N{HORIZONTAL ELLIPSIS}") and shown.startswith("xx")
    width = marquee.label.fontMetrics().horizontalAdvance
    assert width(shown) <= marquee.width() < width("x" + shown)
    assert marquee.label.width() == marquee.width()
    # The setting of Windows is read again when something changes.
    state["animated"] = True
    marquee.resize(101, 20)
    QApplication.processEvents()
    assert marquee.moves() and marquee.label.text() == LONG


def test_a_larger_font_moves_faster_and_its_text_is_wider(marquee, state):
    marquee.setText(LONG)
    font = marquee.font()
    font.setPixelSize(2 * SIZE)
    marquee.setFont(font)
    assert marquee.label.font().pixelSize() == marquee.again.font().pixelSize() == 2 * SIZE
    assert places(marquee) == (0, 2 * WIDTH + 2 * GAP * SIZE)
    state["now"] += PAUSE_MS / 1000 + 1
    marquee._place()
    assert marquee.label.x() == -2 * 30


def test_it_needs_no_room_for_all_of_its_text(marquee):
    marquee.setText(LONG)
    assert marquee.minimumSizeHint().width() == 0
    assert marquee.sizeHint().width() == WIDTH
    assert marquee.sizeHint().height() == marquee.label.sizeHint().height()


def test_text_is_shown_as_it_is(marquee):
    marquee.setText("<b>a</b>")
    assert marquee.label.textFormat() == Qt.TextFormat.PlainText
    assert marquee.again.textFormat() == Qt.TextFormat.PlainText
    assert marquee.label.text() == "<b>a</b>"
