"""The place of the bar, which is kept after a restart (F3)."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, QSize
from PySide6.QtWidgets import QApplication
from settings_files import DAMAGED, says
from test_resize import BOTTOM, LEFT, RIGHT, TOP, drag_edges, drag_window

import godraw.floating_window
from godraw.floating_window import BAR_SIZE, PANEL_SIZE, FloatingWindow
from godraw.settings import Settings

# The screen of the tests.
AREA = QRect(0, 0, 800, 860)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new folder" / "settings.ini"


@pytest.fixture
def settings(path):
    return Settings(path)


def test_position_is_unknown_at_first(settings):
    assert settings.bar_position is None


def test_position_is_kept(settings, path):
    settings.bar_position = QPoint(120, 340)
    assert settings.bar_position == QPoint(120, 340)
    settings._file.sync()  # Also happens by itself.
    lines = path.read_text().splitlines()
    assert "bar_x=120" in lines and "bar_y=340" in lines
    assert Settings(path).bar_position == QPoint(120, 340)
    # On a screen to the left of, or above, the primary one.
    settings.bar_position = QPoint(-1500, -40)
    settings._file.sync()
    assert Settings(path).bar_position == QPoint(-1500, -40)
    settings.bar_position = QPoint(0, 0)
    settings._file.sync()
    assert Settings(path).bar_position == QPoint(0, 0)


@pytest.mark.parametrize(
    "text",
    ["", "1.5", "abc", "1, 2", "@Invalid()", "16777216", "-16777216", "9" * 30],
)
@pytest.mark.parametrize("side", ["x", "y"])
def test_invalid_position_is_unknown(path, text, side):
    path.parent.mkdir()
    position = {"x": "300", "y": "50"} | {side: text}
    lines = [f"bar_{key}={value}" for key, value in position.items()]
    path.write_text("[General]\n" + "\n".join(lines) + "\n")
    assert Settings(path).bar_position is None


@pytest.mark.parametrize("missing", ["bar_x", "bar_y"])
def test_half_a_position_is_unknown(path, missing):
    path.parent.mkdir()
    lines = {"bar_x": "300", "bar_y": "50"}
    del lines[missing]
    path.write_text("[General]\n" + "".join(f"{k}={v}\n" for k, v in lines.items()))
    assert Settings(path).bar_position is None


@pytest.mark.parametrize("far", [16777215, -16777215])
def test_farthest_position_is_used(path, far):
    path.parent.mkdir()
    path.write_text(f"[General]\nbar_x={far}\nbar_y={-far}\n")
    assert Settings(path).bar_position == QPoint(far, -far)


def test_saving_a_position_is_not_reported_as_a_change_of_settings(settings):
    """The window has it already, and the others did not change."""
    changes = []
    settings.changed.connect(lambda: changes.append(None))
    settings.bar_position = QPoint(300, 50)
    assert changes == []


@DAMAGED
def test_saving_a_position_keeps_automatic_timing_off_if_the_file_was_damaged(
    path, damaged
):
    path.parent.mkdir()
    path.write_bytes(damaged)
    settings = Settings(path)
    settings.bar_position = QPoint(300, 50)
    settings._file.sync()
    assert says(path, False)
    assert settings.automatic_timing is False


def test_saving_a_position_keeps_the_rest_of_the_file(path):
    path.parent.mkdir()
    path.write_text(
        "[General]\nautomatic_timing=false\ntransparency=40\nbar_width=300\n"
        "bar_height=50\n"
    )
    settings = Settings(path)
    settings.bar_position = QPoint(30, 60)
    settings._file.sync()
    assert says(path, False)
    again = Settings(path)
    assert (again.transparency, again.bar_size) == (40, QSize(300, 50))
    # And the other way.
    again.bar_size = QSize(250, 40)
    again._file.sync()
    assert Settings(path).bar_position == QPoint(30, 60)


# The window, which is put there and tells where the bar is.


@pytest.fixture
def fresh(app):
    """A window like at the start of the app, before it is shown."""
    widget = FloatingWindow()
    assert widget.available_area() == AREA
    yield widget
    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def centered(size):
    return QRect(AREA.center() - QPoint(size.width() // 2 - 1, size.height() // 2 - 1), size)


def collapse(window):
    """Collapse the panel, and return where the bar is then."""
    assert window.bar.isHidden()
    window.toggle()
    assert window.panel.isHidden()
    return window.geometry()


def test_window_is_in_the_middle_without_a_position(fresh):
    before = fresh.geometry()
    assert before == centered(PANEL_SIZE)
    fresh.set_position(None)
    assert fresh.geometry() == before
    assert fresh.bar.isHidden() and not fresh.panel.isHidden()
    fresh.show()
    assert fresh.geometry() == before


def test_bar_is_put_where_it_was_and_starts_expanded(fresh):
    fresh.set_position(QPoint(100, 150))
    # As if the bar had been expanded there.
    assert fresh.geometry() == QRect(QPoint(100, 150), PANEL_SIZE)
    assert fresh.bar.isHidden() and not fresh.panel.isHidden()
    assert fresh.bar_position() == QPoint(100, 150)
    fresh.show()
    assert fresh.geometry() == QRect(QPoint(100, 150), PANEL_SIZE)
    assert collapse(fresh) == QRect(QPoint(100, 150), BAR_SIZE)
    assert fresh.bar_position() == QPoint(100, 150)
    fresh.toggle()
    assert fresh.geometry() == QRect(QPoint(100, 150), PANEL_SIZE)


def test_upper_left_corner_is_a_position_too(fresh):
    fresh.set_position(QPoint(0, 0))
    assert fresh.geometry() == QRect(QPoint(0, 0), PANEL_SIZE)
    assert fresh.bar_position() == QPoint(0, 0)
    fresh.show()
    assert collapse(fresh) == QRect(QPoint(0, 0), BAR_SIZE)


def test_bar_at_the_edges_goes_back_there_after_the_panel_was_moved_in(fresh):
    corner = AREA.bottomRight() - QPoint(BAR_SIZE.width() - 1, BAR_SIZE.height() - 1)
    fresh.set_position(corner)
    # The panel does not fit there.
    panel = QRect(QPoint(), PANEL_SIZE)
    panel.moveBottomRight(AREA.bottomRight())
    assert fresh.geometry() == panel
    assert fresh.bar_position() == corner
    fresh.show()
    assert collapse(fresh) == QRect(corner, BAR_SIZE)
    assert fresh.bar_position() == corner


@pytest.mark.parametrize(
    "position",
    [QPoint(5000, 5000), QPoint(-3000, 100), QPoint(100, -900), QPoint(800, 400)],
)
def test_position_on_no_screen_is_not_used(fresh, position):
    # For example, its screen was removed. The middle of the bar counts.
    fresh.set_position(position)
    assert fresh.geometry() == centered(PANEL_SIZE)
    fresh.show()
    middle = collapse(fresh)
    assert middle == QRect(centered(PANEL_SIZE).topLeft(), BAR_SIZE)


@pytest.mark.parametrize(
    ("position", "used"),
    [
        (QPoint(700, 840), QPoint(600, 820)),
        (QPoint(-99, -19), QPoint(0, 0)),
        (QPoint(-50, 300), QPoint(0, 300)),
        (QPoint(300, 839), QPoint(300, 820)),
    ],
)
def test_bar_that_is_partly_on_the_screen_is_moved_in(fresh, position, used):
    fresh.set_position(position)
    assert fresh.bar_position() == used
    assert AREA.contains(fresh.geometry())
    fresh.show()
    assert collapse(fresh) == QRect(used, BAR_SIZE)


def test_position_is_used_with_the_sizes_that_were_set(fresh):
    fresh.set_sizes(QSize(300, 50), QSize(400, 500))
    fresh.set_position(QPoint(50, 60))
    assert fresh.geometry() == QRect(QPoint(50, 60), QSize(400, 500))
    fresh.show()
    assert collapse(fresh) == QRect(QPoint(50, 60), QSize(300, 50))
    # A bar that is wider than before still fits.
    fresh.toggle()
    fresh.set_sizes(QSize(700, 50), QSize(400, 500))
    fresh.set_position(QPoint(90, 60))
    assert fresh.geometry() == QRect(QPoint(90, 60), QSize(700, 500))
    assert collapse(fresh) == QRect(QPoint(90, 60), QSize(700, 50))


def test_position_on_another_screen_is_used(fresh, monkeypatch):
    other = QRect(800, 40, 1000, 560)
    cls = type(fresh)
    monkeypatch.setattr(cls, "area_at", lambda self, point: other if other.contains(point) else None)
    monkeypatch.setattr(cls, "available_area", lambda self: other)
    fresh.set_position(QPoint(1500, 500))
    panel = QRect(QPoint(1500, 500), QSize(PANEL_SIZE.width(), 560))
    panel.moveBottomRight(other.bottomRight())
    assert fresh.geometry() == QRect(QPoint(1416, 40), QSize(384, 560)) == panel
    assert fresh.bar_position() == QPoint(1500, 500)
    fresh.show()
    assert collapse(fresh) == QRect(QPoint(1500, 500), BAR_SIZE)
    # The middle of the bar decides which screen it is on.
    fresh.toggle()
    fresh.set_position(QPoint(701, 500))
    assert fresh.bar_position() == QPoint(800, 500)
    fresh.set_position(QPoint(700, 500))
    assert fresh.geometry() == QRect(other.center() - QPoint(191, 279), QSize(384, 560))


def test_position_on_another_screen_is_used_while_the_window_is_not_there(
    fresh, monkeypatch
):
    other = QRect(800, 40, 1000, 560)
    monkeypatch.setattr(
        type(fresh), "area_at", lambda self, point: other if other.contains(point) else None
    )
    # Before it is shown, the window is still on the primary screen.
    assert fresh.available_area() == AREA
    fresh.set_position(QPoint(1500, 500))
    assert fresh.geometry() == QRect(1416, 40, 384, 560)
    assert other.contains(fresh.geometry())


def test_area_at_is_the_screen_without_the_taskbar_or_nothing(fresh, monkeypatch):
    assert fresh.area_at(QPoint(0, 0)) == AREA
    assert fresh.area_at(QPoint(799, 799)) == AREA
    assert fresh.area_at(QPoint(800, 400)) is None
    assert fresh.area_at(QPoint(-1, 400)) is None

    class Screen:
        def availableGeometry(self):
            return QRect(0, 40, 800, 760)

    found = []
    monkeypatch.setattr(
        godraw.floating_window.QGuiApplication,
        "screenAt",
        lambda point: found.append(QPoint(point)) or Screen(),
    )
    assert fresh.area_at(QPoint(5, 6)) == QRect(0, 40, 800, 760)
    assert found == [QPoint(5, 6)]


def test_bar_position_is_where_the_bar_is(window):
    window.toggle()
    assert window.bar_position() == window.geometry().topLeft() == QPoint(200, 200)
    drag_window(window, QPoint(130, -40))
    assert window.bar_position() == window.geometry().topLeft() == QPoint(330, 160)
    # Also while it is hidden.
    window.hide()
    assert window.bar_position() == QPoint(330, 160)


@pytest.mark.parametrize(
    ("edges", "offset", "expected"),
    [
        (LEFT | TOP, QPoint(-60, -30), QPoint(140, 170)),
        (LEFT, QPoint(-25, 0), QPoint(175, 200)),
        (TOP, QPoint(0, -10), QPoint(200, 190)),
        (RIGHT | BOTTOM, QPoint(60, 30), QPoint(200, 200)),
    ],
)
def test_bar_position_follows_the_bar_when_its_edges_are_dragged(
    window, edges, offset, expected
):
    window.toggle()
    drag_edges(window, edges, offset)
    assert window.geometry().topLeft() == expected
    # Not where it was when the edge was pressed.
    assert window.bar_position() == expected
    window.toggle()
    assert window.bar_position() == expected


def test_bar_position_is_where_the_panel_will_collapse_to(window):
    def check():
        expected = window.bar_position()
        assert collapse(window).topLeft() == expected
        assert window.bar_position() == expected
        window.toggle()
        return expected

    # The panel of the tests was moved to 200, 200.
    assert check() == QPoint(200, 200)
    # Moved against the edges, where the bar stays attached.
    drag_window(window, QPoint(5000, 5000))
    assert window.geometry().bottomRight() == AREA.bottomRight()
    assert check() == QPoint(AREA.right() - 199, AREA.bottom() - 39)
    drag_window(window, QPoint(-100, -100))
    moved = window.geometry().topLeft()
    assert check() == moved
    # Stretched to the edges, which is not a snap.
    drag_edges(window, RIGHT | BOTTOM, QPoint(5000, 5000))
    assert check() == moved
    window.hide()
    assert window.bar_position() == moved


def test_bar_position_is_where_a_running_animation_ends(window, monkeypatch):
    # The bar is in the corner, where the panel does not fit.
    window.toggle()
    drag_window(window, QPoint(5000, 5000))
    corner = window.geometry().topLeft()
    assert corner == AREA.bottomRight() - QPoint(199, 39)
    monkeypatch.setattr(godraw.floating_window, "wants_animations", lambda: True)
    for size in (PANEL_SIZE, BAR_SIZE, PANEL_SIZE):
        window.toggle()
        assert window._animation.state() == window._animation.State.Running
        # It is neither where it was nor where it will be.
        window._animation.setCurrentTime(window._animation.duration() // 2)
        assert window.geometry().size() not in (PANEL_SIZE, BAR_SIZE)
        assert window.geometry().topLeft() != corner
        assert window.bar_position() == corner
        window._finish_animation()
        assert window.geometry().size() == size
        assert window.bar_position() == corner


def test_bar_position_on_a_smaller_screen_is_where_the_bar_fits(window, monkeypatch):
    drag_window(window, QPoint(150, 0))
    smaller = QRect(0, 0, 500, 400)
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    expected = window.bar_position()
    assert smaller.contains(QRect(expected, BAR_SIZE))
    assert collapse(window).topLeft() == expected
