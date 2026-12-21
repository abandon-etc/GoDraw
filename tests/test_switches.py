"""The switches: in the look of Windows like a ToggleSwitch of WinUI, in the
own look like they have always been, and as large as they have always been
in both."""

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QImage, QMouseEvent, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QWidget

from godraw.controls import SLIDE_MS, Switch
from godraw.strings import STRINGS
from godraw.theme import accent, block, secondary_colors, use_dark
from test_own_buttons import looks, on_block  # noqa: F401
from test_own_look import near, over, seen

# The theme resources of WinUI for a ToggleSwitch, as (light, dark), written
# here again so that a wrong number in the code is noticed.
FILL_OFF = (
    (QColor("#06000000"), QColor("#19000000")),
    (QColor("#0F000000"), QColor("#0BFFFFFF")),
    (QColor("#18000000"), QColor("#12FFFFFF")),
)
STROKE_OFF = QColor("#72000000"), QColor("#8BFFFFFF")
STROKE_OFF_DISABLED = QColor("#37000000"), QColor("#28FFFFFF")
FILL_ON_DISABLED = QColor("#37000000"), QColor("#28FFFFFF")
KNOB_OFF = QColor("#9E000000"), QColor("#C5FFFFFF")
KNOB_OFF_DISABLED = QColor("#5C000000"), QColor("#5DFFFFFF")
KNOB_ON = QColor("#FFFFFFFF"), QColor("#FF000000")
KNOB_ON_DISABLED = QColor("#FFFFFFFF"), QColor("#87FFFFFF")
STATES = ["normal", "hover", "pressed"]
# The knob: 12, 14 under the pointer, 17 wide and 14 high while pressed.
KNOBS = {"normal": (12, 12), "hover": (14, 14), "pressed": (17, 14)}


@pytest.fixture(autouse=True)
def pointer_stays():
    """Put the pointer of the platform back where it was: a test that
    clicks a widget moves it, and a widget under it later is hovered."""
    where = QCursor.pos()
    yield
    QCursor.setPos(where)


@pytest.fixture
def shown(looks, on_block):
    """Show a switch on what a block has, in a look and a theme."""

    def show(look, dark, checked=False):
        looks(look)
        use_dark(dark)
        switch = Switch("a switch")
        switch.setChecked(checked)
        switch.setCheckedIndicatorColor("#c04060", "#c04060")
        return switch, on_block(switch, dark)

    yield show
    use_dark(False)


def settle():
    for _ in range(3):
        QApplication.processEvents()


def into(switch, state):
    knob = switch.indicator
    if state in ("hover", "pressed"):
        # Qt tells the switch too, when the pointer is over a part of it.
        switch.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
        knob.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    if state == "pressed":
        knob.setDown(True)
    knob.update()
    settle()


def picture(switch, holder):
    settle()
    return seen(holder, switch.indicator)


def covered(image, points, track, knob):
    """How much of each point the knob covers, from 0 to 1."""
    channel = max(range(3), key=lambda i: abs(knob.getRgb()[i] - track.getRgb()[i]))
    low, high = track.getRgb()[channel], knob.getRgb()[channel]
    return [
        min(1, max(0, (image.pixelColor(x, y).getRgb()[channel] - low) / (high - low)))
        for x, y in points
    ]


def knob_size(image, middle, track, knob):
    """The size of the knob and where its middle is, along the lines through it."""
    row = [(x, 11) for x in range(middle - 10, middle + 11)]
    column = [(middle, y) for y in range(1, 21)]
    across, down = covered(image, row, track, knob), covered(image, column, track, knob)
    center = (
        sum(part * (x + 0.5) for part, (x, _) in zip(across, row, strict=True)) / sum(across),
        sum(part * (y + 0.5) for part, (_, y) in zip(down, column, strict=True)) / sum(down),
    )
    return round(sum(across)), round(sum(down)), center


@pytest.mark.parametrize("state", STATES)
def test_switch_that_is_off_has_the_colors_of_winui(dark, shown, state):
    switch, holder = shown("windows", dark)
    into(switch, state)
    image = picture(switch, holder)
    behind = block(dark, 0)
    track = over(FILL_OFF[STATES.index(state)][dark], behind)
    # Inside of the line, where the knob is not.
    assert near(image.pixelColor(31, 11), track, 1)
    # The line, with some of what is inside of it below.
    assert near(image.pixelColor(21, 0), over(STROKE_OFF[dark], behind), 8)
    assert near(image.pixelColor(21, 1), track, 2)
    assert near(image.pixelColor(11, 11), over(KNOB_OFF[dark], track), 2)
    # Round at its ends.
    assert near(image.pixelColor(0, 0), behind, 1)


@pytest.mark.parametrize("state", STATES)
def test_switch_that_is_on_has_the_colors_of_winui(dark, shown, state):
    switch, holder = shown("windows", dark, True)
    into(switch, state)
    image = picture(switch, holder)
    behind = block(dark, 0)
    # AccentFillColorDefault, Secondary and Tertiary: less of the accent.
    part = (1, 0.9, 0.8)[STATES.index(state)]
    fill = QColor("#c04060")
    fill.setAlphaF(part)
    track = over(fill, behind)
    assert near(image.pixelColor(11, 11), track, 1)
    # Without a line around it.
    assert near(image.pixelColor(21, 0), track, 2)
    assert near(image.pixelColor(31, 11), over(KNOB_ON[dark], track), 2)


@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
def test_switch_that_can_not_be_used_has_the_colors_of_winui(dark, shown, checked):
    switch, holder = shown("windows", dark, checked)
    switch.setEnabled(False)
    into(switch, "pressed")
    image = picture(switch, holder)
    behind = block(dark, 0)
    if checked:
        track = over(FILL_ON_DISABLED[dark], behind)
        knob, at = KNOB_ON_DISABLED[dark], 31
        assert near(image.pixelColor(21, 0), track, 2)
    else:
        track = behind
        knob, at = KNOB_OFF_DISABLED[dark], 11
        assert near(image.pixelColor(21, 0), over(STROKE_OFF_DISABLED[dark], behind), 6)
    assert near(image.pixelColor(42 - at, 11), track, 1)
    assert near(image.pixelColor(at, 11), over(knob, track), 2)
    # The knob does not grow.
    wide, high, _ = knob_size(image, at, track, over(knob, track))
    assert (wide, high) == (12, 12)


@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("state", STATES)
def test_knob_of_the_look_of_windows_grows_like_in_winui(shown, state, checked):
    switch, holder = shown("windows", False, checked)
    into(switch, state)
    image = picture(switch, holder)
    track = image.pixelColor(31 if not checked else 11, 11)
    knob = (KNOB_ON if checked else KNOB_OFF)[0]
    # Around its middle, 11 from the end where it is. Pressed, it grows
    # from 4 from that end toward the middle, as in WinUI it does from 3 of
    # its track, which is 1 smaller on each side.
    middle = 31 if checked else 11
    wide, high, center = knob_size(image, middle, track, over(knob, track))
    assert (wide, high) == KNOBS[state]
    if state == "pressed":
        middle = 42 - 4 - 17 / 2 if checked else 4 + 17 / 2
    assert center == pytest.approx((middle, 11), abs=0.25)
    # Its ends are round all the way: the corners of the rectangle around
    # it are those of the track.
    left, top = round(middle - wide / 2), 11 - high // 2
    for x, y in ((left, top), (left + wide - 1, top), (left, top + high - 1)):
        assert near(image.pixelColor(x, y), track, 2), (x, y)
    assert near(image.pixelColor(left + wide - 1, top + high - 1), track, 2)


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_switch_is_as_large_as_it_has_always_been(shown, look):
    switch, _ = shown(look, False)
    assert switch.indicator.size() == QSize(42, 22)
    assert switch.height() == switch.maximumHeight() == 22
    margins = switch.layout().contentsMargins()
    assert (margins.left(), margins.right(), switch.layout().spacing()) == (2, 0, 12)
    # The text before the track.
    assert switch.label.x() + switch.label.width() + 12 == switch.indicator.x()


def test_switch_is_as_wide_as_with_the_text_of_the_look_of_windows(looks, on_block):
    looks("windows")
    wide = Switch("a").sizeHint().width()
    looks("godraw")
    switch = Switch("a")
    # Its text is smaller, but it takes as much room.
    assert switch.sizeHint().width() < wide == switch.minimumWidth()
    # Without texts, only the track and the room before it.
    switch.setOnText("")
    switch.setOffText("")
    assert switch.minimumWidth() == 2 + 12 + 42
    on_block(switch, False)
    assert switch.indicator.x() == 14


@pytest.mark.parametrize("shown_first", [True, False], ids=["shown", "not shown"])
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_page_lets_a_switch_be_as_narrow_as_its_text_like_it_always_has(looks, look, shown_first):
    looks(look)
    page = QWidget()
    row = QHBoxLayout(page)
    switch = Switch("a")
    switch.setOffText("Off for a long while")
    switch.setOnText("On")
    row.addWidget(switch)
    if shown_first:
        page.show()
    settle()
    try:
        wide = page.minimumSizeHint().width()
        switch.setChecked(True)
        settle()
        # Only the track, the room before it, and the shorter text now.
        assert switch.minimumSizeHint().width() == 2 + switch.label.sizeHint().width() + 12 + 42
        assert page.minimumSizeHint().width() == wide - (
            switch.label.fontMetrics().boundingRect("Off for a long while").width()
            - switch.label.sizeHint().width()
        )
    finally:
        page.close()


@pytest.mark.parametrize("text", ["Off", "On", "fifty", "关", "オフ"])
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_text_takes_as_much_room_as_in_a_label(looks, look, text):
    looks(look)
    switch = Switch("a")
    switch.setOffText(text)
    label = QLabel(text)
    label.setFont(switch.label.font())
    # A label also counts what of the letters is beside where they begin.
    assert switch.label.sizeHint() == QSize(label.sizeHint().width(), label.fontMetrics().height())


def test_text_for_on_changes_how_wide_a_switch_that_is_on_is_at_once(looks):
    looks("windows")
    switch = Switch("a")
    switch.setChecked(True)
    switch.setOnText("")
    assert switch.minimumWidth() == 2 + 12 + 42


def test_text_is_drawn_again_when_the_theme_changes(shown):
    switch, _ = shown("windows", False)
    paints = []

    class Paints(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                paints.append(watched)
            return False

    counter = Paints()
    switch.label.installEventFilter(counter)
    try:
        use_dark(True)
        settle()
        assert paints
    finally:
        switch.label.removeEventFilter(counter)


def test_page_lets_a_switch_of_the_own_look_be_as_narrow_as_its_smaller_text(looks):
    looks("windows")
    wide = Switch("a").sizeHint().width()
    looks("godraw")
    page = QWidget()
    row = QHBoxLayout(page)
    switch = Switch("a")
    row.addWidget(switch)
    page.show()
    settle()
    try:
        margins = row.contentsMargins()
        # Not as wide as with the text of the look of Windows any more.
        assert switch.sizeHint().width() < wide
        assert page.minimumSizeHint().width() == (
            margins.left() + switch.sizeHint().width() + margins.right()
        )
    finally:
        page.close()


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_text_is_in_the_middle_from_top_to_bottom(looks, on_block, look):
    looks(look)
    switch = Switch("a")
    switch.label.setTextColor(QColor("#000000"), QColor("#000000"))
    holder = on_block(switch, False)
    text = switch.label
    assert text.height() == 22 > text.fontMetrics().height()
    # The same text in the same font, in the middle of as much room.
    expected = QImage(text.size(), QImage.Format.Format_RGB32)
    expected.fill(QColor("#ffffff"))
    painter = QPainter(expected)
    painter.setFont(text.font())
    painter.setPen(QColor("#000000"))
    flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    painter.drawText(QRect(QPoint(0, 0), text.size()), flags, text.text())
    painter.end()

    def middle(image):
        """How far down the text is, by how dark each row of it is."""
        behind = image.pixelColor(image.width() - 1, 0).lightness()
        rows = [
            sum(behind - image.pixelColor(x, y).lightness() for x in range(image.width()))
            for y in range(image.height())
        ]
        return sum(y * dark for y, dark in enumerate(rows)) / sum(rows)

    # Drawn at the top, it would be 1 or 2 higher.
    assert middle(seen(holder, text)) == pytest.approx(middle(expected), abs=0.3)


def test_text_says_what_the_switch_is_set_to(shown):
    switch, _ = shown("windows", False)
    changes = []
    switch.checkedChanged.connect(changes.append)
    assert switch.label.text() == STRINGS["settings.off"]
    switch.setChecked(True)
    assert switch.label.text() == STRINGS["settings.on"] and changes == [True]
    switch.setOnText("Yes")
    switch.setOffText("No")
    assert switch.label.text() == "Yes"
    switch.setChecked(False)
    assert switch.label.text() == "No" and changes == [True, False]


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_text_of_a_switch_that_can_not_be_used_is_faint(dark, shown, look):
    switch, _ = shown(look, dark)
    label = switch.label
    usual = (label.lightColor, label.darkColor)
    if look == "godraw":
        assert usual == secondary_colors()
    switch.setEnabled(False)
    # TextFillColorDisabled, like the content of a ToggleSwitch.
    assert (label.lightColor, label.darkColor) == KNOB_OFF_DISABLED
    switch.setEnabled(True)
    assert (label.lightColor, label.darkColor) == usual


def test_text_is_not_given_a_font_by_the_style_sheets_around_it(looks, on_block):
    looks("godraw")
    holder = QWidget()
    holder.setStyleSheet("QLabel{font-size:30px}")
    switch = Switch("a")
    switch.setParent(holder)
    holder.show()
    settle()
    assert switch.label.font().pixelSize() == 13
    holder.close()


@pytest.mark.parametrize("button", [Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton])
@pytest.mark.parametrize("part", ["label", "indicator", "margin"])
def test_only_a_left_click_anywhere_on_it_changes_it(shown, part, button):
    switch, _ = shown("windows", False)
    place = {
        "label": switch.label.geometry().center(),
        "indicator": switch.indicator.geometry().center(),
        "margin": QPoint(1, 11),
    }[part]
    widget = switch.childAt(place) or switch
    QTest.mouseClick(widget, button, pos=widget.mapFrom(switch, place))
    assert switch.isChecked() == (button == Qt.MouseButton.LeftButton)
    assert not switch.indicator.isDown()


def test_click_on_the_knob_released_elsewhere_on_the_switch_changes_it(shown):
    switch, _ = shown("windows", False)
    knob = switch.indicator
    QTest.mousePress(knob, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    # Released over its text.
    over_text = knob.mapFrom(switch, switch.label.geometry().center())
    QTest.mouseRelease(knob, Qt.MouseButton.LeftButton, pos=over_text)
    assert switch.isChecked()
    QTest.mousePress(knob, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    # Not beside it.
    QTest.mouseRelease(knob, Qt.MouseButton.LeftButton, pos=QPoint(10, 40))
    assert switch.isChecked()


def test_press_on_the_text_released_beside_the_switch_does_not_change_it(shown):
    switch, _ = shown("windows", False)
    at = switch.label.geometry().center()
    QTest.mousePress(switch, Qt.MouseButton.LeftButton, pos=at)
    assert switch.indicator.isDown()
    QTest.mouseRelease(switch, Qt.MouseButton.LeftButton, pos=QPoint(at.x(), 40))
    assert not switch.isChecked() and not switch.indicator.isDown()


def test_release_after_the_switch_was_hidden_does_not_change_it(looks):
    looks("windows")
    window = QWidget()
    page = QWidget(window)
    switch = Switch("a")
    switch.setParent(page)
    window.resize(200, 60)
    window.show()
    settle()
    at = switch.label.geometry().center()
    QTest.mousePress(window.windowHandle(), Qt.MouseButton.LeftButton, pos=switch.mapTo(window, at))
    assert switch.indicator.isDown()
    # Another page is shown instead, in the same window.
    page.hide()
    # Where it was pressed, as the release still comes to it.
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(at),
        QPointF(switch.mapToGlobal(at)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    try:
        QApplication.sendEvent(switch, release)
        assert not switch.isChecked() and not switch.indicator.isDown()
    finally:
        # The button of the pointer of the platform is up again too.
        QTest.mouseRelease(window.windowHandle(), Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
        window.close()


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_switch_wider_than_it_needs_has_its_text_and_track_at_its_right(looks, on_block, look):
    looks(look)
    switch = Switch("a")
    switch.setFixedWidth(200)
    on_block(switch, False)
    assert switch.indicator.geometry().right() == 199
    assert switch.label.geometry().right() + 1 + 12 == switch.indicator.x()


def test_space_changes_it_and_enter_does_not(shown):
    switch, holder = shown("windows", False)
    holder.activateWindow()
    switch.indicator.setFocus()
    settle()
    QTest.keyClick(switch.indicator, Qt.Key.Key_Return)
    assert not switch.isChecked()
    QTest.keyClick(switch.indicator, Qt.Key.Key_Space)
    assert switch.isChecked()
    # Only the knob gets the focus, and only with the keyboard.
    assert switch.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert switch.indicator.focusPolicy() == Qt.FocusPolicy.TabFocus
    assert switch.indicator.accessibleName() == "a switch"


def test_keys_do_nothing_while_it_is_not_shown(shown):
    switch, holder = shown("windows", False)
    switch.hide()
    event_ = QEvent(QEvent.Type.None_)
    assert event_
    QTest.keyClick(switch.indicator, Qt.Key.Key_Space)
    assert not switch.isChecked()


def test_knob_slides_from_where_it_is(shown):
    switch, _ = shown("godraw", False)
    knob = switch.indicator
    assert knob.sliderX == 5
    switch.setChecked(True)
    assert knob.slideAni.state() == QAbstractAnimation.State.Running
    QTest.qWait(SLIDE_MS // 3)
    between = knob.sliderX
    assert 5 < between < 25
    # Changed back while it moves: it goes back from there.
    switch.setChecked(False)
    assert knob.slideAni.startValue() == pytest.approx(between, abs=3)
    QTest.qWait(SLIDE_MS + 50)
    assert knob.slideAni.state() == QAbstractAnimation.State.Stopped
    assert knob.sliderX == 5


def test_knob_slides_back_for_as_long_as_it_slides(shown):
    switch, _ = shown("windows", False)
    knob = switch.indicator
    switch.setChecked(True)
    QTest.qWait(SLIDE_MS // 2)
    switch.setChecked(False)
    # From the start again, and not only for the time that was left.
    assert knob.slideAni.currentTime() < SLIDE_MS // 4
    assert knob.slideAni.endValue() == 5


def test_knob_of_a_switch_hidden_while_it_slides_stays_where_it_is_set(shown):
    switch, holder = shown("windows", False)
    knob = switch.indicator
    switch.setChecked(True)
    QTest.qWait(SLIDE_MS // 3)
    holder.hide()
    switch.setChecked(False)
    assert knob.sliderX == 5
    QTest.qWait(SLIDE_MS + 50)
    assert knob.sliderX == 5


def test_switch_that_is_on_has_the_accent_it_is_given_for_the_theme(shown):
    switch, holder = shown("windows", True, True)
    settle()
    # While it is shown, as a page changes its accent: drawn again at once.
    paints = []

    class Paints(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                paints.append(watched)
            return False

    counter = Paints()
    switch.indicator.installEventFilter(counter)
    switch.setCheckedIndicatorColor("#c04060", "#40a060")
    settle()
    switch.indicator.removeEventFilter(counter)
    assert paints
    image = picture(switch, holder)
    assert near(image.pixelColor(11, 11), QColor("#40a060"), 1)
    use_dark(False)
    image = picture(switch, holder)
    assert near(image.pixelColor(11, 11), QColor("#c04060"), 1)


def test_knob_of_the_own_look_slides_at_one_speed_like_it_always_has(shown):
    switch, _ = shown("godraw", False)
    knob = switch.indicator
    switch.setChecked(True)
    assert knob.slideAni.duration() == 120
    knob.slideAni.setCurrentTime(60)
    assert knob.sliderX == pytest.approx(15)
    knob.slideAni.setCurrentTime(30)
    assert knob.sliderX == pytest.approx(10)


def test_knob_of_the_look_of_windows_slides_fast_and_then_slowly(shown):
    switch, _ = shown("windows", False)
    knob = switch.indicator
    switch.setChecked(True)
    assert knob.slideAni.duration() == SLIDE_MS == 250
    # ControlFastOutSlowInKeySpline: most of the way in the first half.
    knob.slideAni.setCurrentTime(SLIDE_MS // 2)
    assert knob.sliderX > 5 + 20 * 0.75
    knob.slideAni.setCurrentTime(SLIDE_MS // 10)
    assert knob.sliderX > 5 + 20 * 0.25


@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_switch_is_under_the_pointer_also_over_its_text(looks, on_block, look):
    looks(look)
    switch = Switch("a")
    holder = on_block(switch, False)
    window = holder.windowHandle()

    def track():
        settle()
        return seen(holder, switch.indicator).pixelColor(31, 11)

    paints = []

    class Paints(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Paint:
                paints.append(watched)
            return False

    counter = Paints()
    try:
        QTest.mouseMove(window, QPoint(299, 79))
        usual = track()
        switch.indicator.installEventFilter(counter)
        QTest.mouseMove(window, switch.mapTo(holder, switch.label.geometry().center()))
        settle()
        # It is drawn again as soon as the pointer comes over its text.
        assert paints
        over_text = track()
        assert over_text != usual
        QTest.mouseMove(window, switch.mapTo(holder, switch.indicator.geometry().center()))
        assert track() == over_text
        QTest.mouseMove(window, switch.mapTo(holder, switch.label.geometry().center()))
        assert track() == over_text
        # Away from it, also from its text.
        paints.clear()
        QTest.mouseMove(window, QPoint(switch.x() + switch.width() + 20, 60))
        settle()
        assert paints
        assert track() == usual
    finally:
        switch.indicator.removeEventFilter(counter)
        QTest.mouseMove(window, QPoint(299, 79))


@pytest.mark.parametrize("checked", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("look", ["windows", "godraw"])
def test_switch_that_can_not_be_used_is_not_under_the_pointer(looks, on_block, look, checked):
    looks(look)
    switch = Switch("a")
    switch.setChecked(checked)
    switch.setEnabled(False)
    holder = on_block(switch, False)
    window = holder.windowHandle()

    def picture():
        settle()
        return seen(holder, switch.indicator)

    try:
        QTest.mouseMove(window, QPoint(299, 79))
        away = picture()
        for part in (switch.label, switch.indicator):
            QTest.mouseMove(window, switch.mapTo(holder, part.geometry().center()))
            assert switch.underMouse()
            assert picture() == away, part
    finally:
        QTest.mouseMove(window, QPoint(299, 79))


def test_knob_of_a_switch_that_is_not_shown_does_not_slide(looks):
    looks("windows")
    switch = Switch("a")
    switch.setChecked(True)
    assert switch.indicator.sliderX == 25
    assert switch.indicator.slideAni.state() == QAbstractAnimation.State.Stopped


def test_accent_of_a_new_switch_is_that_of_the_look(looks):
    looks("windows")
    knob = Switch("a").indicator
    assert knob.lightCheckedColor == knob.darkCheckedColor == accent()
