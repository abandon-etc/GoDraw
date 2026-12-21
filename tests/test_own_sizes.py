"""How large the floating window is in the handwriting of the own look,
which is wider than the fonts of Windows."""

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QPoint, QRect, QSize
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication
from test_resize import BOTTOM, LEFT, RIGHT, drag_edges, drag_window

import godraw.floating_window
from godraw.menus import Menu, MenuButton
from godraw.floating_window import (
    BAR_MIN_SIZE,
    BAR_SIZE,
    OWN_BAR_WIDTHS,
    OWN_PANEL_HEIGHT,
    OWN_PANEL_HEIGHTS,
    OWN_PANEL_MIN_WIDTHS,
    PANEL_MIN_SIZE,
    PANEL_SIZE,
    FloatingWindow,
    bar_sizes,
    panel_min_size,
    panel_size,
)
from godraw.settings import STYLES
from godraw.strings import LANGUAGES, STRINGS
from godraw.theme import use_fonts, use_handwriting, use_style

# At 100% on Windows, every character is a whole number of pixels wide,
# which makes the texts wider than in the fonts of the tests: by 7 beside
# a short time, and by 10 beside the longest one. Measured there.
WIDER, WIDER_BESIDE_HOURS = 7, 10
SAID = "a text of the user"


@pytest.fixture
def write(app, use_language, monkeypatch):
    """Use a look and a language as the app does, until the test ends."""
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: False)

    def change(style, language, handwriting=True, *windows):
        use_language(language)
        use_style(style)
        use_handwriting(handwriting)
        use_fonts(language)
        for window in windows:
            window.restyle()

    yield change
    use_style(STYLES[0])
    use_handwriting(True)
    use_fonts(LANGUAGES[0])


@pytest.fixture
def bar(window, write):
    """The window as its bar, at once."""
    window.toggle()
    assert window.bar.isVisible() and window.panel.isHidden()
    return window


def step_texts():
    """What the bar says with each of the first steps of the language."""
    text = STRINGS["bar.today_selected"]
    return [text.replace("{selected}", name) for name in STRINGS["picker.steps"]]


def test_widths_of_the_bar_in_the_handwriting():
    # With the real fonts on Windows at 100%, where text is widest, the
    # first steps need 244, 239 and 229, and 1000 hours 229, 214 and 211.
    assert OWN_BAR_WIDTHS == {"zh_CN": (246, 230), "en": (241, 216), "ja": (231, 212)}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("look", [("windows", True), ("godraw", False)])
def test_bar_is_as_wide_as_ever_in_the_fonts_of_windows(bar, write, look, language):
    write(*look[:1], language, look[1], bar)
    assert bar_sizes() == (BAR_SIZE, BAR_MIN_SIZE)
    assert (bar.size(), bar.bar.size()) == (QSize(200, 40), QSize(188, 28))
    drag_edges(bar, LEFT, QPoint(100, 0))
    assert bar.size() == QSize(200, 40)


@pytest.mark.parametrize("language", LANGUAGES)
def test_bar_is_wider_in_the_handwriting_of_each_language(bar, write, language):
    first, least = OWN_BAR_WIDTHS[language]
    write("godraw", language, True, bar)
    assert bar_sizes() == (QSize(first, 40), QSize(least, 32))
    assert (bar.size(), bar.bar.size()) == (QSize(first, 40), QSize(first - 12, 28))
    # As large as in the fonts of Windows.
    assert bar.bar.today.font().pixelSize() == bar.bar.status.font().pixelSize()
    write("godraw", language, False, bar)
    assert bar.size() == QSize(200, 40)
    write("godraw", language, True, bar)
    write("windows", language, True, bar)
    assert (bar.size(), bar.bar.size()) == (QSize(200, 40), QSize(188, 28))


@pytest.mark.parametrize("language", LANGUAGES)
def test_first_bar_of_the_handwriting_has_room_for_each_step_and_for_a_text(
    bar, write, language
):
    write("godraw", language, True, bar)
    view = bar.bar
    assert view.width() == OWN_BAR_WIDTHS[language][0] - 12
    # Also where the texts are wider than here.
    view.set_size(QSize(view.width() - WIDER, 28))
    view.set_time("0:12:34")
    plain = STRINGS["bar.today"]
    assert len(step_texts()) == 4
    for step in step_texts():
        view.set_today([step, plain], "1h 42m")
        assert view.today.text() == step.format(time="1h 42m")
    view.set_today([plain], "1h 42m", SAID)
    assert not view.status.isHidden() and view.status.text() == SAID


@pytest.mark.parametrize("language", LANGUAGES)
def test_least_bar_of_the_handwriting_has_room_for_the_total(bar, write, language):
    write("godraw", language, True, bar)
    drag_edges(bar, LEFT, QPoint(100, 0))
    assert bar.size() == QSize(OWN_BAR_WIDTHS[language][1], 40)
    view = bar.bar
    # Also where the texts are wider than here.
    view.set_size(QSize(view.width() - WIDER_BESIDE_HOURS, 28))
    view.set_time("1234:56:78")
    plain = STRINGS["bar.today"]
    view.set_today([plain, "{time}"], "1h 42m")
    assert view.today.text() == plain.format(time="1h 42m")


def test_least_width_of_the_handwriting_is_the_least_that_is_kept(bar, write):
    write("godraw", "zh_CN", True, bar)
    chosen = []
    bar.bar_size_chosen.connect(chosen.append)
    drag_edges(bar, LEFT, QPoint(100, 0))
    assert chosen == [QSize(230, 40)]


def test_width_that_was_chosen_comes_back_when_the_fonts_need_no_more(bar, write):
    bar.set_sizes(QSize(220, 36), None)
    bar.setGeometry(200, 200, 220, 36)
    chosen = []
    bar.bar_size_chosen.connect(chosen.append)
    write("godraw", "zh_CN", True, bar)
    assert bar.size() == QSize(230, 36)
    # The least of English is less.
    write("godraw", "en", True, bar)
    assert bar.size() == QSize(220, 36)
    write("windows", "en", True, bar)
    assert bar.size() == QSize(220, 36)
    # Only the user chooses a size.
    assert not chosen


def test_width_that_was_dragged_is_the_one_that_was_chosen(bar, write):
    write("godraw", "en", True, bar)
    drag_edges(bar, LEFT, QPoint(-30, 0))
    assert bar.size() == QSize(271, 40)
    write("godraw", "zh_CN", True, bar)
    assert bar.size() == QSize(271, 40)
    write("windows", "zh_CN", True, bar)
    assert bar.size() == QSize(271, 40)


def test_bar_gets_wider_where_it_is(bar, write):
    assert bar.pos() == QPoint(200, 200)
    write("godraw", "zh_CN", True, bar)
    assert bar.geometry().topLeft() == QPoint(200, 200)
    area = bar.available_area()
    bar.move(area.right() + 1 - bar.width(), 300)
    write("windows", "zh_CN", True, bar)
    assert (bar.width(), bar.geometry().right()) == (200, area.right())
    # It stays at the edge of the screen, and on the screen.
    write("godraw", "zh_CN", True, bar)
    assert (bar.width(), bar.geometry().right()) == (246, area.right())
    assert bar.y() == 300


def test_panel_gets_higher_where_it_is_and_collapses_to_the_wider_bar(window, write):
    # Where the higher panel has room below it.
    window.move(200, 20)
    before = window.geometry()
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == QRect(200, 20, 384, 810)
    window.toggle()
    assert window.geometry() == QRect(200, 20, 246, 40)
    write("windows", "zh_CN", True, window)
    window.toggle()
    assert window.geometry() == before


def test_panel_that_is_partly_off_the_screen_is_not_moved(window, write):
    # Of a size that was chosen, which it keeps in every look.
    window.set_sizes(None, QSize(PANEL_SIZE))
    area = window.available_area()
    window.move(area.right() - 100, area.bottom() - 100)
    before = window.geometry()
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == before
    write("windows", "zh_CN", True, window)
    assert window.geometry() == before


def test_panel_collapses_to_the_edge_of_the_screen_that_the_bar_was_at(bar, write):
    write("godraw", "zh_CN", True, bar)
    area = bar.available_area()
    bar.move(area.right() + 1 - bar.width(), 300)
    assert (bar.width(), bar.geometry().right()) == (246, area.right())
    bar.toggle()
    write("windows", "zh_CN", True, bar)
    bar.toggle()
    assert (bar.size(), bar.geometry().right()) == (QSize(200, 40), area.right())
    assert bar.y() == 300
    # And wider again, which is on the screen in any case.
    bar.toggle()
    write("godraw", "zh_CN", True, bar)
    bar.toggle()
    assert (bar.size(), bar.geometry().right()) == (QSize(246, 40), area.right())


def test_bar_that_is_still_collapsing_gets_its_width_at_once(
    window, write, monkeypatch
):
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: True)
    before = window.geometry()
    window.toggle()
    assert window._animation.state() == QAbstractAnimation.State.Running
    write("godraw", "zh_CN", True, window)
    assert window._animation.state() == QAbstractAnimation.State.Stopped
    assert window.geometry() == QRect(before.topLeft(), QSize(246, 40))
    assert window.layout().isEnabled()
    assert window.bar.geometry() == QRect(6, 6, 234, 28)


def test_panel_that_is_still_expanding_goes_on(window, write, monkeypatch):
    # Of a size that was chosen, which it keeps in every look.
    window.set_sizes(None, QSize(PANEL_SIZE))
    window.move(200, 200)
    window.toggle()
    bar = window
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: True)
    bar.toggle()
    assert bar._animation.state() == QAbstractAnimation.State.Running
    end = bar._animation.endValue()
    write("godraw", "zh_CN", True, bar)
    assert bar._animation.state() == QAbstractAnimation.State.Running
    assert bar._animation.endValue() == end
    bar._finish_animation()
    bar.toggle()
    bar._finish_animation()
    assert bar.geometry() == QRect(200, 200, 246, 40)


def test_panel_on_a_smaller_screen_stays_as_small(window, write, monkeypatch):
    window.set_sizes(None, QSize(400, 700))
    smaller = QRect(0, 0, 500, 400)
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    window.toggle()
    window.toggle()
    before = window.geometry()
    assert before.size() == QSize(400, 400)
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == before
    write("windows", "zh_CN", True, window)
    assert window.geometry() == before


def test_bar_on_a_narrower_screen_is_never_wider_than_it(bar, write, monkeypatch):
    narrow = QRect(0, 0, 220, 400)
    monkeypatch.setattr(type(bar), "available_area", lambda self: narrow)
    bar.move(10, 100)
    write("godraw", "zh_CN", True, bar)
    assert bar.geometry() == QRect(0, 100, 220, 40)
    bar.toggle()
    write("godraw", "en", True, bar)
    bar.toggle()
    assert bar.geometry() == QRect(0, 100, 220, 40)


def test_window_that_is_made_in_the_handwriting_begins_with_its_bar(app, write):
    write("godraw", "ja")
    windows = [FloatingWindow(), FloatingWindow()]
    try:
        windows[1].set_sizes(None, None)
        for window in windows:
            window.move(200, 200)
            window.show()
            window.toggle()
            assert (window.size(), window.bar.size()) == (QSize(231, 40), QSize(219, 28))
    finally:
        for window in windows:
            window.close()
            window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_sizes_from_before_are_at_least_those_of_the_handwriting(window, write):
    write("godraw", "zh_CN", True, window)
    window.set_sizes(QSize(200, 32), None)
    window.toggle()
    assert (window.size(), window.bar.size()) == (QSize(230, 32), QSize(218, 20))
    window.toggle()
    window.set_sizes(QSize(300, 60), None)
    window.toggle()
    assert (window.size(), window.bar.size()) == (QSize(300, 60), QSize(288, 48))


@pytest.mark.parametrize("language", LANGUAGES)
def test_everything_grows_from_the_first_size_of_the_handwriting(
    window, write, language
):
    write("godraw", language, True, window)
    view = window.bar
    labels = view.time, view.status, view.today
    first = [label.font().pixelSize() for label in labels]
    width = OWN_BAR_WIDTHS[language][0] - 12
    # Twice as wide, and three times as high.
    window.set_sizes(QSize(12 + width * 2, 12 + 28 * 3), None)
    window.toggle()
    assert view.size() == QSize(width * 2, 84)
    assert [label.font().pixelSize() for label in labels] == [
        pixels * 2 for pixels in first
    ]
    # What had room has it at every size of the same shape.
    view.set_time("0:12:34")
    plain = STRINGS["bar.today"]
    for step in step_texts():
        view.set_today([step, plain], "1h 42m")
        assert view.today.text() == step.format(time="1h 42m")
    view.set_today([plain], "1h 42m", SAID)
    assert not view.status.isHidden()
    write("windows", language, True, window)
    # From the width of 188 again.
    assert view.size() == QSize(width * 2, 84)
    scale = min(width * 2 / 188, 3)
    # The text is 12 high in the look of Windows.
    assert 2 < scale and view.today.font().pixelSize() == int(12 * scale)


# The least width of the panel in the handwriting of each language.
LEAST = {"zh_CN": 308, "en": 280, "ja": 284}
RECORDS = [("A", "11-28 18:30", "0:04:58"), ("B", "11-28 16:56", "0:34:37")]


HEIGHTS = {"zh_CN": 810, "en": 776, "ja": 788}


def test_heights_of_the_panel_in_the_own_look():
    # With the real fonts on Windows, at the scale of the screen where it
    # needs the most, the first of the recent records ends 800, 766 and
    # 777 below the top of the panel in the handwriting, with the space
    # that is below the last one, and 729 in the fonts of Windows.
    assert OWN_PANEL_HEIGHTS == HEIGHTS
    assert OWN_PANEL_HEIGHT == 740
    assert PANEL_SIZE == QSize(384, 640)


LOOKS = [("windows", True), ("godraw", False), ("godraw", True)]


def first_height(look, language):
    if look == ("godraw", True):
        return HEIGHTS[language]
    return 740 if look[0] == "godraw" else 640


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("look", LOOKS)
def test_first_panel_shows_the_first_of_the_recent_records(window, write, look, language):
    # Where the higher panel of the own look has room below it.
    window.move(200, 20)
    write(look[0], language, look[1], window)
    panel = window.panel
    panel.retranslate()
    for row, key in enumerate(("picker.categories", "picker.steps")):
        panel.set_options(row, STRINGS[key])
    panel.set_records(RECORDS)
    for _ in range(3):
        QApplication.processEvents()
    height = first_height(look, language)
    assert panel_size() == QSize(384, height)
    assert window.geometry() == QRect(200, 20, 384, height)
    view = panel.scroll.viewport()
    card = panel.record_cards[0]
    top = card.mapTo(view, QPoint(0, 0)).y()
    # All of it, without scrolling.
    assert panel.scroll.verticalScrollBar().value() == 0
    assert 0 < top and top + card.height() <= view.height()
    # But the panel is no higher than that needs, and some to spare.
    assert view.height() - (top + card.height()) < 70


def test_first_panel_is_as_high_as_the_look_and_its_fonts_need(window, write):
    window.move(200, 20)
    chosen = []
    window.panel_size_chosen.connect(chosen.append)
    heights = []
    for look in (
        ("godraw", "zh_CN", False),
        ("godraw", "zh_CN", True),
        ("godraw", "en", True),
        ("godraw", "ja", True),
        ("godraw", "ja", False),
        ("windows", "ja", True),
    ):
        write(*look, window)
        heights.append(window.height())
        assert window.geometry().topLeft() == QPoint(200, 20)
        assert window.width() == 384
    assert heights == [740, 810, 776, 788, 740, 640]
    # Only the user chooses a size.
    assert not chosen


def test_height_of_the_panel_that_was_chosen_stays_in_every_look(window, write):
    chosen = []
    window.panel_size_chosen.connect(chosen.append)
    drag_edges(window, BOTTOM, QPoint(0, -140))
    assert window.geometry() == QRect(200, 200, 384, 500)
    assert chosen == [QSize(384, 500)]
    for look in (("godraw", "zh_CN", True), ("godraw", "en", False), ("windows", "en", True)):
        write(*look, window)
        assert window.geometry() == QRect(200, 200, 384, 500)
    assert chosen == [QSize(384, 500)]


def test_window_that_is_made_in_the_own_look_begins_with_its_higher_panel(app, write):
    write("godraw", "zh_CN")
    window = FloatingWindow()
    try:
        # As the app does, without a size from before.
        window.set_sizes(None, None)
        assert window.size() == QSize(384, 810)
        window.set_sizes(None, QSize(400, 500))
        assert window.size() == QSize(400, 500)
    finally:
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_higher_panel_is_never_higher_than_the_screen(window, write, monkeypatch):
    smaller = QRect(0, 0, 800, 700)
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    window.move(200, 30)
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == QRect(200, 0, 384, 700)
    write("windows", "zh_CN", True, window)
    assert window.size() == QSize(384, 640)


def test_bar_belongs_where_the_panel_was_before_it_got_higher(window, write):
    # Nothing says where its bar belongs: it was never one.
    assert window.geometry() == QRect(200, 200, 384, 640)
    area = window.available_area()
    write("godraw", "zh_CN", True, window)
    # The higher panel has no room below, and was put against the screen.
    assert window.geometry() == QRect(200, area.bottom() + 1 - 810, 384, 810)
    window.toggle()
    # Not at the lower edge of the screen, like a panel that was moved there.
    assert window.geometry() == QRect(200, 200, 246, 40)
    window.toggle()
    assert window.geometry() == QRect(200, area.bottom() + 1 - 810, 384, 810)


def test_bar_of_a_higher_panel_at_the_side_of_the_screen_belongs_there(window, write):
    area = window.available_area()
    right = area.right() + 1
    window.move(right - 384, 200)
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == QRect(right - 384, area.bottom() + 1 - 810, 384, 810)
    window.toggle()
    # At the side of the screen, like the bar of a panel that was not made
    # higher, and as far from the top as the panel was.
    assert window.geometry() == QRect(right - 246, 200, 246, 40)


def test_bar_of_a_lower_panel_at_the_side_of_the_screen_belongs_there(window, write):
    # Where the higher panel has room, so that the look does not move it,
    # and not near the top or the bottom of the screen.
    window.move(200, 40)
    write("godraw", "en", True, window)
    assert bar_sizes()[0].width() == 241
    right = window.available_area().right() + 1
    # After the user moved the panel there, nothing says where its bar
    # belongs.
    drag_window(window, QPoint(5000, 0))
    assert window.geometry() == QRect(right - 384, 40, 384, 776)
    write("windows", "en", True, window)
    assert window.geometry() == QRect(right - 384, 40, 384, 640)
    window.toggle()
    # Its bar is narrower in this look, and at the side of the screen too:
    # not where a bar as wide as the one before would begin.
    assert window.geometry() == QRect(right - 200, 40, 200, 40)


def test_bar_belongs_where_the_panel_was_on_a_screen_that_changed(
    bar, write, monkeypatch
):
    # Expanding says where the bar belongs, on the screen as it is then.
    bar.toggle()
    assert bar.geometry() == QRect(200, 200, 384, 640)
    # Like with a higher taskbar, which the panel still does not reach.
    lower = bar.available_area().adjusted(0, 0, 0, -10)
    assert lower.bottom() > bar.geometry().bottom()
    monkeypatch.setattr(type(bar), "available_area", lambda self: lower)
    write("godraw", "zh_CN", True, bar)
    assert bar.geometry() == QRect(200, lower.bottom() + 1 - 810, 384, 810)
    bar.toggle()
    # Not where the higher panel was put on that screen.
    assert bar.geometry() == QRect(200, 200, 246, 40)


def fits(window):
    """Whether the content of the panel is as wide as its room, or less."""
    for _ in range(3):
        QApplication.processEvents()
    content = window.panel.scroll.widget()
    viewport = window.panel.scroll.viewport()
    return content.minimumSizeHint().width() <= viewport.width()


def test_least_widths_of_the_panel_in_the_handwriting():
    # English has room in the 280 of the fonts of Windows.
    assert OWN_PANEL_MIN_WIDTHS == {"zh_CN": 308, "ja": 284}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("look", [("windows", True), ("godraw", False)])
def test_panel_can_be_as_narrow_as_ever_in_the_fonts_of_windows(
    window, write, look, language
):
    # Where the higher panel of the own look has room below it.
    window.move(200, 20)
    write(look[0], language, look[1], window)
    assert panel_min_size() == PANEL_MIN_SIZE
    drag_edges(window, RIGHT, QPoint(-300, 0))
    assert window.size() == QSize(280, 640 if look[0] == "windows" else 740)


@pytest.mark.parametrize("language", LANGUAGES)
def test_least_panel_of_the_handwriting_has_room_for_its_content(
    window, write, language
):
    window.move(200, 20)
    write("godraw", language, True, window)
    window.panel.retranslate()
    window.panel.set_records(RECORDS)
    assert panel_min_size() == QSize(LEAST[language], 200)
    # Its first size is wide enough in every language.
    height = HEIGHTS[language]
    assert window.size() == QSize(384, height) and fits(window)
    chosen = []
    window.panel_size_chosen.connect(chosen.append)
    drag_edges(window, RIGHT, QPoint(-300, 0))
    assert window.size() == QSize(LEAST[language], height)
    assert chosen == [QSize(LEAST[language], height)]
    assert fits(window)
    if language != "en":
        # One less would not be enough.
        window.resize(LEAST[language] - 1, height)
        assert not fits(window)


def test_narrow_panel_is_as_wide_as_the_handwriting_needs_it(window, write):
    window.set_sizes(None, QSize(280, 500))
    assert window.size() == QSize(280, 500)
    before = window.geometry()
    chosen = []
    window.panel_size_chosen.connect(chosen.append)
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == QRect(before.topLeft(), QSize(308, 500))
    write("godraw", "ja", True, window)
    assert window.geometry() == QRect(before.topLeft(), QSize(284, 500))
    write("godraw", "en", True, window)
    assert window.geometry() == before
    write("godraw", "zh_CN", True, window)
    write("windows", "zh_CN", True, window)
    assert window.geometry() == before
    # Only the user chooses a size.
    assert not chosen


def test_panel_of_a_size_from_before_is_at_least_as_wide_as_the_handwriting(
    app, write
):
    write("godraw", "zh_CN")
    window = FloatingWindow()
    try:
        window.set_sizes(None, QSize(100, 100))
        assert window.size() == QSize(308, 200)
        window.set_sizes(None, QSize(400, 500))
        assert window.size() == QSize(400, 500)
    finally:
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_wider_panel_stays_at_the_edge_of_the_screen(window, write):
    window.set_sizes(None, QSize(280, 500))
    area = window.available_area()
    window.move(area.right() + 1 - 280, 100)
    write("godraw", "zh_CN", True, window)
    assert (window.size(), window.geometry().right()) == (QSize(308, 500), area.right())
    write("windows", "zh_CN", True, window)
    assert (window.size(), window.geometry().right()) == (QSize(280, 500), area.right())
    assert window.y() == 100


def test_narrow_panel_gets_wider_when_the_bar_expands_in_the_handwriting(bar, write):
    bar.toggle()
    bar.set_sizes(None, QSize(280, 500))
    bar.move(200, 200)
    bar.toggle()
    assert bar.geometry() == QRect(200, 200, 200, 40)
    write("godraw", "zh_CN", True, bar)
    # Only the bar changed where it is.
    assert bar.geometry() == QRect(200, 200, 246, 40)
    bar.toggle()
    assert bar.geometry() == QRect(200, 200, 308, 500)


def test_width_of_the_panel_that_was_dragged_is_the_one_that_was_chosen(window, write):
    window.move(200, 20)
    write("godraw", "zh_CN", True, window)
    drag_edges(window, RIGHT, QPoint(-40, 0))
    # With the height that it had, which is chosen too by this.
    assert window.size() == QSize(344, 810)
    write("godraw", "en", True, window)
    assert window.size() == QSize(344, 810)
    drag_edges(window, RIGHT, QPoint(-300, 0))
    assert window.size() == QSize(280, 810)
    write("godraw", "zh_CN", True, window)
    assert window.size() == QSize(308, 810)
    write("windows", "zh_CN", True, window)
    assert window.size() == QSize(280, 810)


def test_panel_gets_wider_also_if_the_bar_stays_as_wide(window, write):
    window.set_sizes(QSize(300, 40), QSize(280, 500))
    window.move(200, 100)
    assert window.geometry() == QRect(200, 100, 280, 500)
    write("godraw", "zh_CN", True, window)
    assert window.geometry() == QRect(200, 100, 308, 500)
    write("windows", "zh_CN", True, window)
    # It covers the bar, as when the bar expands.
    assert window.geometry() == QRect(200, 100, 300, 500)


# The menu of the window, which is as wide as its texts each time it opens.
# Beside the longest text, in the own look: the line and the room that the
# menus have always had; in the look of Windows: the line, the margin of
# an item and the padding of its text.
BESIDE = {"godraw": 42, "windows": 2 * (1 + 4 + 11)}


def widest(menu):
    """How wide the longest text of a menu is in the font of the menu."""
    metrics = menu.view.fontMetrics()
    return max(metrics.horizontalAdvance(action.text()) for action in menu.actions())


def open_menu(window, how):
    assert not window.menu.isVisible()
    if how == "button":
        window.panel.menu_button.click()
    else:
        position = window.rect().center()
        reason = QContextMenuEvent.Reason.Mouse
        event = QContextMenuEvent(reason, position, window.mapToGlobal(position))
        QApplication.sendEvent(window, event)
    assert window.menu.isVisible()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("how", ["button", "right click"])
def test_menu_is_as_wide_as_its_texts_in_the_font_of_the_look(
    window, write, how, language
):
    menu, view = window.menu, window.menu.view
    write("windows", language, True, window)
    open_menu(window, how)
    assert view.font().pixelSize() == 14
    usual = widest(menu)
    assert view.width() == usual + BESIDE["windows"]
    # The room for its shadow.
    beside = menu.width() - view.width()
    menu.close()

    # The handwriting is larger, and the texts are wider in it.
    write("godraw", language, True, window)
    open_menu(window, how)
    assert view.font().pixelSize() > 14
    assert widest(menu) > usual
    assert view.width() == widest(menu) + BESIDE["godraw"]
    assert menu.width() == view.width() + beside
    menu.close()

    # And as narrow as in the fonts of Windows again.
    write("godraw", language, False, window)
    open_menu(window, how)
    assert view.font().pixelSize() == 14
    assert widest(menu) == usual
    assert (view.width(), menu.width()) == (usual + 42, usual + 42 + beside)
    menu.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_menu_is_as_wide_as_its_texts_when_they_are_written_again(
    window, write, language
):
    menu = window.menu
    write("godraw", language, True, window)

    window.retranslate()
    open_menu(window, "button")

    assert menu.view.width() == widest(menu) + BESIDE["godraw"]
    assert [action.text() for action in menu.actions()] == [
        STRINGS["menu.main_window"],
        STRINGS["menu.hide"],
        STRINGS["menu.exit"],
    ]
    menu.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_menu_fits_the_first_time_it_opens_in_the_handwriting(write, language):
    # Before anything showed the menu, it does not have the font of its
    # style yet.
    write("godraw", language)
    window = FloatingWindow()
    try:
        window.show()
        open_menu(window, "button")
        assert window.menu.view.font().pixelSize() > 14
        assert window.menu.view.width() == widest(window.menu) + BESIDE["godraw"]
        window.menu.close()
    finally:
        window.close()
        window.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_menu_of_a_button_is_as_wide_as_its_texts_in_the_font_of_the_look(write):
    write("godraw", "zh_CN")
    menu = Menu()
    for key in ("menu.main_window", "menu.hide"):
        menu.add_action(STRINGS[key])
    button = MenuButton("a", menu)
    try:
        button.show()
        widths = []
        for look in ("godraw", "windows", "godraw"):
            write(look, "zh_CN")
            button.click()
            assert menu.isVisible()
            assert menu.view.width() == widest(menu) + BESIDE[look]
            widths.append(menu.view.width())
            menu.close()
        # Narrower in the fonts of Windows, and as wide as before again.
        assert widths[1] < widths[0] == widths[2]
    finally:
        button.close()
        button.deleteLater()
        menu.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("how", ["button", "right click"])
def test_menu_has_its_width_before_it_is_placed(window, write, monkeypatch, how):
    # Where it is shown depends on how large it is, near the edges of the
    # screen.
    write("godraw", "zh_CN", True, window)
    menu = window.menu
    placed, move = [], menu.move

    def note_and_move(*given):
        placed.append((menu.view.width(), menu.width()))
        return move(*given)

    monkeypatch.setattr(menu, "move", note_and_move)
    open_menu(window, how)
    ((view_width, width),) = placed
    assert (view_width, width) == (menu.view.width(), menu.width())
    assert view_width == widest(menu) + BESIDE["godraw"]
    menu.close()


def test_items_of_the_menu_stay_as_high_in_the_handwriting(window, write):
    view = window.menu.view

    def high():
        return [view.item_rect(row).height() for row in range(len(window.menu.actions()))]

    for handwriting in (False, True):
        write("godraw", "zh_CN", handwriting, window)
        open_menu(window, "button")
        assert high() == [28] * 3
        window.menu.close()


def test_menu_of_the_button_near_the_bottom_opens_above_it(window, write):
    write("godraw", "zh_CN", True, window)
    area = QApplication.primaryScreen().availableGeometry()
    button = window.panel.menu_button
    # The bottom of the button a little above the end of the screen.
    below = button.mapTo(window, QPoint(0, button.height())).y()
    window.move(window.x(), area.bottom() + 1 - 10 - below)
    QApplication.processEvents()
    place = QRect(button.mapToGlobal(QPoint()), button.size())
    assert area.bottom() - place.bottom() == 10
    open_menu(window, "button")
    menu = window.menu
    block = QRect(menu.view.mapToGlobal(QPoint()), menu.view.size())
    assert block.bottom() + 1 == place.top()
    assert not block.intersects(place)
    menu.close()
