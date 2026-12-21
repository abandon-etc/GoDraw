"""Sizes of the bar and the panel, which are kept after a restart."""

import json
import subprocess
import sys

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from helpers import send_mouse
from settings_files import DAMAGED, says
from settings_files import programs_content as content
from test_resize import BOTTOM, LEFT, RIGHT, drag_edges, drag_window, grab

from godraw.floating_window import (
    BAR_MIN_SIZE,
    BAR_SIZE,
    PANEL_MIN_SIZE,
    PANEL_SIZE,
    FloatingWindow,
)
from godraw.options import Options, dump_options
from godraw.settings import Settings

NAMES = ("a.exe", "b.exe", "c.exe")


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new folder" / "settings.ini"


@pytest.fixture
def settings(path):
    return Settings(path)


SIZES_AFTER_RESTART = """
import json
import sys
from pathlib import Path
from godraw.settings import Settings
settings = Settings(Path(sys.argv[1]))
sizes = settings.bar_size, settings.panel_size
print(json.dumps([size and [size.width(), size.height()] for size in sizes]))
"""


def sizes_after_restart(path):
    """Return the sizes after another start, which needs another process."""
    command = [sys.executable, "-c", SIZES_AFTER_RESTART, path]
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert not result.stderr
    return tuple(size and QSize(*size) for size in json.loads(result.stdout))


def test_sizes_are_unknown_at_first(settings):
    assert (settings.bar_size, settings.panel_size) == (None, None)


def test_sizes_are_kept(settings, path):
    settings.bar_size = QSize(300, 50)
    settings.panel_size = QSize(400, 600)
    assert (settings.bar_size, settings.panel_size) == (QSize(300, 50), QSize(400, 600))
    settings._file.sync()  # Also happens by itself.
    assert sizes_after_restart(path) == (QSize(300, 50), QSize(400, 600))
    # Each one by itself.
    settings.bar_size = QSize(250, 40)
    settings._file.sync()
    assert sizes_after_restart(path) == (QSize(250, 40), QSize(400, 600))


def test_sizes_are_read_from_the_file(path):
    path.parent.mkdir()
    path.write_text(
        "[General]\nbar_width=300\nbar_height=50\npanel_width=400\npanel_height=600\n"
    )
    settings = Settings(path)
    assert (settings.bar_size, settings.panel_size) == (QSize(300, 50), QSize(400, 600))


@pytest.mark.parametrize(
    "text",
    ["", "0", "-5", "1.5", "abc", "1, 2", "@Invalid()", "16777216", "9" * 30],
)
@pytest.mark.parametrize("side", ["width", "height"])
def test_invalid_sizes_are_unknown(path, text, side):
    path.parent.mkdir()
    sizes = {"width": "300", "height": "50"} | {side: text}
    lines = [f"{name}_{key}={value}" for name in ("bar", "panel") for key, value in sizes.items()]
    path.write_text("[General]\n" + "\n".join(lines) + "\n")
    settings = Settings(path)
    assert (settings.bar_size, settings.panel_size) == (None, None)


@pytest.mark.parametrize("missing", ["bar_width", "bar_height"])
def test_half_a_size_is_unknown(path, missing):
    path.parent.mkdir()
    lines = {"bar_width": "300", "bar_height": "50"}
    del lines[missing]
    path.write_text("[General]\n" + "".join(f"{k}={v}\n" for k, v in lines.items()))
    assert Settings(path).bar_size is None


def test_largest_size_is_used(path):
    path.parent.mkdir()
    path.write_text("[General]\nbar_width=16777215\nbar_height=16777215\n")
    assert Settings(path).bar_size == QSize(16777215, 16777215)


def test_saving_a_size_is_not_reported_as_a_change_of_settings(settings):
    """The window has it already, and the others did not change."""
    changes = []
    settings.changed.connect(lambda: changes.append(None))
    settings.bar_size = QSize(300, 50)
    settings.panel_size = QSize(400, 600)
    assert changes == []


@DAMAGED
def test_saving_a_size_keeps_automatic_timing_off_if_the_file_was_damaged(path, damaged):
    path.parent.mkdir()
    path.write_bytes(damaged)
    settings = Settings(path)
    settings.bar_size = QSize(300, 50)
    settings._file.sync()
    assert says(path, False)
    assert settings.automatic_timing is False


def test_saving_a_size_keeps_the_rest_of_the_file(path):
    path.parent.mkdir()
    path.write_text("[General]\nautomatic_timing=false\ntransparency=40\n")
    settings = Settings(path)
    settings.panel_size = QSize(400, 600)
    settings._file.sync()
    assert says(path, False)
    assert Settings(path).transparency == 40


@pytest.mark.parametrize("name", ["bar_size", "panel_size", "main_size"])
@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (content("b.exe", "c.exe"), (True, ("b.exe", "c.exe"))),
        (content("a.exe", "b.exe", "c.exe", automatic="false"), (False, NAMES)),
        (content("c.exe", automatic="false"), (False, ("c.exe",))),
    ],
    ids=["programs", "switch", "both"],
)
def test_saving_a_size_reports_what_the_file_changed(path, name, now, expected):
    """Qt reads the file again before it saves, and the others must know."""
    path.parent.mkdir()
    path.write_text(content(*NAMES))
    settings = Settings(path)
    assert (settings.automatic_timing, settings.programs) == (True, NAMES)
    # For example, the user changes it by hand, or an old copy is restored.
    path.write_text(now)
    changes = []
    settings.changed.connect(
        lambda: changes.append(
            (settings.automatic_timing, settings.programs, getattr(settings, name))
        )
    )
    setattr(settings, name, QSize(900, 600))
    # Those who are told can already read the size too.
    assert changes == [(*expected, QSize(900, 600))]
    # Only once.
    setattr(settings, name, QSize(910, 600))
    assert len(changes) == 1
    assert (settings.automatic_timing, settings.programs) == expected


@pytest.mark.parametrize("name", ["bar_size", "panel_size", "main_size"])
def test_saving_a_size_reports_nothing_if_the_file_has_the_same(path, name):
    path.parent.mkdir()
    path.write_text(content(*NAMES))
    settings = Settings(path)
    # In another order and case, and with one that was never here.
    path.write_text(content("C.EXE", "other.exe", "b.exe", "a.exe"))
    changes = []
    settings.changed.connect(lambda: changes.append(None))
    setattr(settings, name, QSize(900, 600))
    assert changes == []
    assert (settings.automatic_timing, settings.programs) == (True, NAMES)


CHOSEN = Options({"Figure": ["Sketch", "Color"]}, ["Sketch", "Color"])
# What another program writes into the file, and how it is read then.
OTHER = {
    "manual_timing": ("manual_timing=false", False),
    "blur": ("blur=true", True),
    "hover_expand": ("hover_expand=false", False),
    "transparency": ("transparency=55", 55),
    "idle_seconds": ("idle_seconds=7", 7),
    "break_minutes": ("break_minutes=9", 9),
    "focus_mode": ("focus_mode=true", True),
    "remind_minutes": ("remind_minutes=8", 8),
    "remind_title": ("remind_title=Draw now", "Draw now"),
    "remind_centered": ("remind_centered=true", True),
    "options": ("options=" + json.dumps(dump_options(CHOSEN)), CHOSEN),
}


@pytest.mark.parametrize("name", ["bar_size", "panel_size", "main_size"])
@pytest.mark.parametrize("other", OTHER)
def test_saving_a_size_reports_other_settings_that_the_file_changed(path, name, other):
    line, value = OTHER[other]
    path.parent.mkdir()
    path.write_text(content(*NAMES))
    settings = Settings(path)
    assert getattr(settings, other) != value
    # Automatic timing and its programs stay the same.
    path.write_text(content(*NAMES) + line + "\n")
    changes = []
    settings.changed.connect(
        lambda: changes.append((getattr(settings, other), getattr(settings, name)))
    )
    setattr(settings, name, QSize(900, 600))
    # Those who are told can already read the size too.
    assert changes == [(value, QSize(900, 600))]
    # Only once.
    setattr(settings, name, QSize(910, 600))
    assert len(changes) == 1
    assert getattr(settings, other) == value
    assert (settings.automatic_timing, settings.programs) == (True, NAMES)


@pytest.mark.parametrize("name", ["bar_size", "panel_size", "main_size"])
def test_saving_a_size_reports_categories_in_another_order(path, name):
    """They are shown in their order."""
    names = ["Sketch", "Color", "Ink"]
    path.parent.mkdir()
    option = "options=" + json.dumps(dump_options(Options(dict.fromkeys(names), ["x"])))
    path.write_text(content(*NAMES) + option + "\n")
    settings = Settings(path)
    assert [*settings.options.categories] == names
    # Nothing else is different. The other line is there because Qt only
    # reads a file again that has another size or time.
    names.reverse()
    option = "options=" + json.dumps(dump_options(Options(dict.fromkeys(names), ["x"])))
    path.write_text(content(*NAMES) + option + "\nunknown=1\n")
    changes = []
    settings.changed.connect(lambda: changes.append([*settings.options.categories]))
    setattr(settings, name, QSize(900, 600))
    assert changes == [["Ink", "Color", "Sketch"]]
    # Only once.
    setattr(settings, name, QSize(910, 600))
    assert len(changes) == 1


# The options before and after. The categories and their order are the same.
STEPS = {
    "more common steps": (
        Options({"Sketch": None, "Color": ["a"]}, ["x"]),
        Options({"Sketch": None, "Color": ["a"]}, ["x", "y"]),
    ),
    "common steps in another order": (
        Options({"Sketch": None, "Color": ["a"]}, ["x", "y"]),
        Options({"Sketch": None, "Color": ["a"]}, ["y", "x"]),
    ),
    "own steps instead of the common ones": (
        Options({"Sketch": None, "Color": None}, ["x"]),
        Options({"Sketch": None, "Color": ["a"]}, ["x"]),
    ),
    "common steps instead of own ones": (
        Options({"Sketch": ["a"], "Color": None}, ["x"]),
        Options({"Sketch": None, "Color": None}, ["x"]),
    ),
    "other own steps": (
        Options({"Sketch": None, "Color": ["a"]}, ["x"]),
        Options({"Sketch": None, "Color": ["b"]}, ["x"]),
    ),
}


@pytest.mark.parametrize("name", ["bar_size", "panel_size", "main_size"])
@pytest.mark.parametrize("case", STEPS)
def test_saving_a_size_reports_steps_that_the_file_changed(path, name, case):
    before, after = STEPS[case]
    assert [*before.categories] == [*after.categories]
    path.parent.mkdir()
    option = "options=" + json.dumps(dump_options(before))
    path.write_text(content(*NAMES) + option + "\n")
    settings = Settings(path)
    assert settings.options == before
    # The other line is there because Qt only reads a file again that has
    # another size or time.
    option = "options=" + json.dumps(dump_options(after))
    path.write_text(content(*NAMES) + option + "\nunknown=1\n")
    changes = []
    settings.changed.connect(lambda: changes.append(settings.options))
    setattr(settings, name, QSize(900, 600))
    assert changes == [after]
    # Only once.
    setattr(settings, name, QSize(910, 600))
    assert len(changes) == 1


@pytest.mark.parametrize("name", ["bar_size", "panel_size", "main_size"])
def test_saving_a_size_reports_nothing_if_the_file_reads_the_same(path, name):
    path.parent.mkdir()
    path.write_text(content(*NAMES) + "transparency=75\n")
    settings = Settings(path)
    settings.blur = False
    settings._file.sync()
    # Other text, and what GoDraw does not know or cannot use.
    path.write_text(
        content(*NAMES)
        + "blur=FALSE\ntransparency=abc\nmanual_timing=true\nunknown=1\n"
    )
    changes = []
    settings.changed.connect(lambda: changes.append(None))
    setattr(settings, name, QSize(900, 600))
    assert changes == []
    assert (settings.blur, settings.transparency, settings.manual_timing) == (
        False,
        75,
        True,
    )


def test_size_of_the_main_window_is_kept_like_the_others(settings, path):
    assert settings.main_size is None
    changes = []
    settings.changed.connect(lambda: changes.append(None))
    settings.main_size = QSize(1200, 800)
    assert settings.main_size == QSize(1200, 800)
    assert changes == []
    assert (settings.bar_size, settings.panel_size) == (None, None)
    settings._file.sync()
    lines = path.read_text().splitlines()
    assert "main_width=1200" in lines and "main_height=800" in lines
    settings.bar_size = QSize(300, 50)
    assert settings.main_size == QSize(1200, 800)


def test_size_of_the_main_window_is_read_from_the_file(path):
    path.parent.mkdir()
    path.write_text("[General]\nmain_width=900\nmain_height=600\n")
    settings = Settings(path)
    assert settings.main_size == QSize(900, 600)
    assert (settings.bar_size, settings.panel_size) == (None, None)


@pytest.mark.parametrize("text", ["", "0", "-5", "abc", "16777216"])
@pytest.mark.parametrize("side", ["width", "height"])
def test_invalid_size_of_the_main_window_is_unknown(path, text, side):
    path.parent.mkdir()
    sizes = {"width": "900", "height": "600"} | {side: text}
    lines = [f"main_{key}={value}" for key, value in sizes.items()]
    path.write_text("[General]\n" + "\n".join(lines) + "\n")
    assert Settings(path).main_size is None


# The window, which uses the sizes and reports new ones.

TWICE = QSize(388, 68)


def reported(window):
    """Return a list of the sizes that the window reports from now on."""
    sizes = []
    window.bar_size_chosen.connect(lambda size: sizes.append(("bar", size)))
    window.panel_size_chosen.connect(lambda size: sizes.append(("panel", size)))
    return sizes


def test_resizing_the_bar_reports_only_its_new_size(window):
    window.toggle()
    sizes = reported(window)
    drag_edges(window, RIGHT, QPoint(50, 0))
    assert sizes == [("bar", QSize(250, 40))]
    drag_edges(window, BOTTOM, QPoint(0, 20))
    assert sizes[1:] == [("bar", QSize(250, 60))]


def test_resizing_the_panel_reports_only_its_new_size(window):
    sizes = reported(window)
    drag_edges(window, LEFT, QPoint(-40, 0))
    assert sizes == [("panel", PANEL_SIZE + QSize(40, 0))]


def drag_out_and_back(window, edges):
    start = grab(window, edges)
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(30, 0))
    send_mouse(window, QEvent.Type.MouseMove, start)
    send_mouse(window, QEvent.Type.MouseButtonRelease, start)


def test_moving_clicking_or_dragging_back_reports_no_size(window):
    # Not the defaults, so that a change is not mistaken for one from those.
    window.set_sizes(QSize(250, 50), QSize(400, 500))
    sizes = reported(window)
    drag_window(window, QPoint(30, -40))
    drag_edges(window, RIGHT, QPoint(0, 0))
    drag_out_and_back(window, RIGHT)
    window.toggle()
    drag_window(window, QPoint(-30, 40))
    drag_out_and_back(window, RIGHT)
    assert window.size() == QSize(250, 50)
    # Too short for a drag, so it is a click, which expands the bar.
    drag_edges(window, RIGHT, QPoint(1, 0))
    drag_out_and_back(window, RIGHT)
    assert sizes == []
    assert window.size() == QSize(400, 500)


def test_size_is_reported_even_if_the_release_is_lost(window):
    window.toggle()
    sizes = reported(window)
    start = grab(window, RIGHT)
    send_mouse(window, QEvent.Type.MouseButtonPress, start)
    send_mouse(window, QEvent.Type.MouseMove, start + QPoint(30, 0))
    # The next move shows that the button is not down any more.
    send_mouse(window, QEvent.Type.MouseMove, start, Qt.MouseButton.NoButton)
    assert sizes == [("bar", QSize(230, 40))]


def test_sizes_are_used_before_the_window_is_shown(app):
    window = FloatingWindow()
    try:
        sizes = reported(window)
        window.set_sizes(TWICE, QSize(400, 500))
        area = window.available_area()
        assert window.geometry() == QRect(
            area.center() - QPoint(199, 249), QSize(400, 500)
        )
        # The hidden bar already has its size and text for later.
        assert window.bar.isHidden()
        assert (window.bar.time.font().pixelSize(), window.bar.today.font().pixelSize()) == (28, 24)
        window.show()
        window.toggle()
        assert window.size() == TWICE
        assert window.bar.size() == TWICE.shrunkBy(window.layout().contentsMargins())
        assert (window.bar.time.font().pixelSize(), window.bar.today.font().pixelSize()) == (28, 24)
        window.toggle()
        assert window.size() == QSize(400, 500)
        assert sizes == []
    finally:
        window.close()


def test_unknown_sizes_are_the_defaults(window):
    window.set_sizes(QSize(300, 50), QSize(400, 500))
    window.set_sizes(None, None)
    assert window.size() == PANEL_SIZE
    window.toggle()
    assert window.size() == BAR_SIZE


def test_sizes_are_never_smaller_than_the_least_ones(window):
    sizes = reported(window)
    window.set_sizes(QSize(100, 10), QSize(100, 100))
    assert window.size() == PANEL_MIN_SIZE
    window.toggle()
    assert window.size() == BAR_MIN_SIZE
    assert sizes == []


def test_smaller_screen_shows_but_does_not_keep_a_smaller_size(window, monkeypatch):
    sizes = reported(window)
    window.set_sizes(QSize(700, 100), QSize(700, 700))
    smaller = QRect(0, 0, 500, 400)
    monkeypatch.setattr(type(window), "available_area", lambda self: smaller)
    window.toggle()
    assert window.size() == QSize(500, 100)
    window.toggle()
    assert window.size() == QSize(500, 400)
    assert sizes == []
    monkeypatch.undo()
    window.toggle()
    window.toggle()
    assert window.size() == QSize(700, 700)
    window.toggle()
    assert window.size() == QSize(700, 100)
