import ctypes
import os
import stat
import sys
import tempfile

import pytest
from helpers import contrast
from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QCloseEvent, QColor, QImage, QPainter, QPalette
from PySide6.QtTest import QTest
from settings_files import (
    DAMAGED,
    PROBLEMS,
    after_restart,
    in_use,
    open_settings,
    read_only,
    says,
    wait_until_saved,
)

import godraw.backdrop
import godraw.floating_window
from godraw.backdrop import set_blur
from godraw.options import Options, load_options
from godraw.settings import DEFAULT_STYLE, DEFAULT_TRANSPARENCY, MAX_TITLE, STYLES, Settings
from godraw.strings import LANGUAGES, STRINGS
from godraw.theme import (
    BACKGROUND,
    SECONDARY_TEXT,
    accent,
    apply_color_scheme,
    background,
    is_dark,
    style,
    use_dark,
    use_style,
)


@pytest.mark.parametrize("backdrop", ["black", "white"])
def test_text_is_readable_at_full_transparency_over_any_backdrop(
    dark, window, backdrop
):
    # The theme is set first, because cards fade when it changes.
    window.set_appearance(100, False)
    shot = window.grab()
    ratio = shot.devicePixelRatio()
    shot.setDevicePixelRatio(1)
    image = QImage(shot.size(), QImage.Format.Format_RGB32)
    image.fill(QColor(backdrop))
    painter = QPainter(image)
    painter.drawPixmap(0, 0, shot)
    painter.end()

    panel = window.panel
    chip = panel.category_buttons[0]
    primary = QColor("white" if dark else "black")
    secondary = SECONDARY_TEXT[dark]
    # Places without text, next to the text they are for.
    for widget, position, colors in (
        (panel.title, QPoint(panel.title.width() + 30, 8), (primary, secondary)),
        (panel.time.parentWidget(), QPoint(6, 12), (primary, secondary)),
        (chip, QPoint(5, chip.height() // 2), (primary,)),
    ):
        point = widget.mapTo(window, position)
        behind = image.pixelColor(int(point.x() * ratio), int(point.y() * ratio))
        for color in colors:
            assert contrast(color, behind) >= 4.5


def test_background_uses_the_windows_colors_and_zero_is_opaque():
    # SolidBackgroundFillColorBase of WinUI
    assert background(True, 0).name() == "#202020"
    assert background(False, 0).name() == "#f3f3f3"
    assert background(True, DEFAULT_TRANSPARENCY).alpha() == 197
    assert background(False, DEFAULT_TRANSPARENCY).alpha() == 225
    for dark in (False, True):
        alphas = [background(dark, value).alpha() for value in range(101)]
        assert alphas[0] == 255
        assert alphas == sorted(alphas, reverse=True)
    # The settings window also uses these, and stays opaque.
    assert [color.alpha() for color in BACKGROUND] == [255, 255]


def test_window_is_drawn_with_the_chosen_transparency(window, dark):
    def alpha():
        image = window.grab().toImage()
        return image.pixelColor(image.width() // 2, 3).alpha()

    assert alpha() == background(dark, DEFAULT_TRANSPARENCY).alpha()
    window.set_appearance(0, False)
    assert alpha() == 255


def test_window_is_redrawn_at_once(app, window):
    class Counter(QObject):
        paints = 0

        def eventFilter(self, watched, event):
            self.paints += event.type() == QEvent.Type.Paint
            return False

    counter = Counter()
    window.installEventFilter(counter)
    # Until nothing of a new window is left to draw, which takes Qt several
    # steps.
    for _ in range(10):
        app.processEvents()
    counter.paints = 0
    app.processEvents()
    assert counter.paints == 0
    window.set_appearance(10, False)
    app.processEvents()
    assert counter.paints > 0
    window.removeEventFilter(counter)


def test_blur_is_only_used_with_real_windows(window, monkeypatch):
    calls = []
    monkeypatch.setattr(
        godraw.floating_window, "set_blur", lambda *args: calls.append(args)
    )
    window.set_appearance(50, True)
    assert calls == []
    monkeypatch.setattr(
        godraw.floating_window.QGuiApplication, "platformName", lambda: "windows"
    )
    # Changing only the transparency does not change the blur again.
    for transparency, blur in ((50, True), (60, True), (60, False), (70, False)):
        window.set_appearance(transparency, blur)
    assert calls == [(int(window.winId()), True), (int(window.winId()), False)]


def test_blur_works_and_reports_windows_that_do_not_exist():
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = ctypes.c_void_p
    # Not visible, and never shown.
    hidden = user32.CreateWindowExW(
        0, "STATIC", None, 0, 0, 0, 9, 9, None, None, None, None
    )
    assert hidden

    def corners():
        value = ctypes.c_int(-1)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            ctypes.c_void_p(hidden), 33, ctypes.byref(value), ctypes.sizeof(value)
        )
        return value.value

    try:
        assert set_blur(hidden, True)
        if sys.getwindowsversion().build >= 22000:  # Windows 11
            assert corners() == 2  # DWMWCP_ROUND
        assert set_blur(hidden, False)
        if sys.getwindowsversion().build >= 22000:
            assert corners() == 0  # DWMWCP_DEFAULT
    finally:
        user32.DestroyWindow(ctypes.c_void_p(hidden))
    assert not set_blur(0, True)


def test_blur_is_switched_on_and_off(monkeypatch):
    calls = []

    class User32:
        @staticmethod
        def SetWindowCompositionAttribute(window, data):
            policy = godraw.backdrop._AccentPolicy.from_address(data._obj.data)
            calls.append((data._obj.attribute, policy.state))
            return True

    class Windll:
        user32 = User32
        dwmapi = ctypes.windll.dwmapi

    monkeypatch.setattr(godraw.backdrop.ctypes, "windll", Windll)
    assert set_blur(0, True)
    assert set_blur(0, False)
    # WCA_ACCENT_POLICY with ACCENT_ENABLE_BLURBEHIND, then ACCENT_DISABLED
    assert calls == [(19, 3), (19, 0)]


def test_blur_does_nothing_if_windows_does_not_offer_it(monkeypatch):
    class Windll:
        user32 = object()

    monkeypatch.setattr(godraw.backdrop.ctypes, "windll", Windll)
    assert not set_blur(0, True)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new folder" / "settings.ini"


@pytest.fixture
def settings(path):
    return Settings(path)


def timing(settings):
    return (
        settings.manual_timing,
        settings.automatic_timing,
        settings.idle_seconds,
        settings.break_minutes,
    )


def set_timing(settings, manual, automatic, idle_seconds, break_minutes):
    settings.manual_timing = manual
    settings.automatic_timing = automatic
    settings.idle_seconds = idle_seconds
    settings.break_minutes = break_minutes


def test_settings_have_defaults(settings):
    assert timing(settings) == (True, True, 120, 5)
    assert (settings.transparency, settings.blur) == (DEFAULT_TRANSPARENCY, False)


def test_settings_are_reported_and_kept(settings, path):
    changes = []
    settings.changed.connect(
        lambda: changes.append((settings.transparency, settings.blur))
    )
    settings.transparency = 40
    settings.blur = True
    assert changes == [(40, False), (40, True)]
    settings._file.sync()  # Also happens by itself.
    assert "transparency=40" in path.read_text()
    again = Settings(path)
    assert (again.transparency, again.blur) == (40, True)
    again.blur = False
    again._file.sync()
    assert Settings(path).blur is False


@pytest.mark.parametrize("blur", [False, True])
def test_settings_are_read_from_the_file(path, blur):
    # After a restart, all values are text. Within a process, QSettings
    # remembers the values it wrote to a file.
    path.parent.mkdir()
    path.write_text(f"[General]\ntransparency=30\nblur={str(blur).lower()}\n")
    settings = Settings(path)
    assert (settings.transparency, settings.blur) == (30, blur)


@pytest.mark.parametrize(
    ("text", "transparency"),
    [
        ("-5", 0),
        ("101", 100),
        ("9" * 30, 100),
        ("1.5", 75),
        ("abc", 75),
        ("", 75),
        ("1, 2", 75),
        ("@Invalid()", 75),
        # QSettings reads this as an infinite number.
        (r"@Variant(\0\0\0\x6\x7f\xf0\0\0\0\0\0\0)", 75),
    ],
)
def test_invalid_settings_are_replaced(path, text, transparency):
    path.parent.mkdir()
    path.write_text(f"[General]\ntransparency={text}\nblur={text}\n")
    settings = Settings(path)
    assert settings.transparency == transparency
    assert settings.blur is False


def test_timing_is_reported_and_kept(settings, path):
    changes = []
    settings.changed.connect(lambda: changes.append(timing(settings)))
    set_timing(settings, False, False, 30, 120)
    assert changes == [
        (False, True, 120, 5),
        (False, False, 120, 5),
        (False, False, 30, 5),
        (False, False, 30, 120),
    ]
    settings._file.sync()
    lines = path.read_text().splitlines()
    assert {"manual_timing=false", "automatic_timing=false"} <= set(lines)
    assert timing(Settings(path)) == (False, False, 30, 120)
    set_timing(settings, True, True, 5, 1)
    assert timing(settings) == (True, True, 5, 1)


def test_older_files_use_the_default_timing(path):
    path.parent.mkdir()
    path.write_text("[General]\ntransparency=30\n")
    settings = Settings(path)
    assert timing(settings) == (True, True, 120, 5)
    settings.transparency = 40
    settings._file.sync()
    assert "automatic_timing=true" in path.read_text().splitlines()
    assert timing(settings) == (True, True, 120, 5)


INFINITE = r"@Variant(\0\0\0\x6\x7f\xf0\0\0\0\0\0\0)"


@pytest.mark.parametrize(
    # An older version saved the time without input in minutes, up to 30.
    ("text", "idle_seconds", "break_minutes"),
    [
        ("1", 60, 1),
        ("30", 1800, 30),
        ("31", 120, 31),
        ("120", 120, 120),
        ("121", 120, 5),
        ("0", 120, 5),
        ("-1", 120, 5),
        ("9" * 30, 120, 5),
        ("9" * 5000, 120, 5),
        ("1.5", 120, 5),
        ("abc", 120, 5),
        ("", 120, 5),
        ("1, 2", 120, 5),
        ("@Invalid()", 120, 5),
        (INFINITE, 120, 5),
    ],
)
def test_only_valid_minutes_are_used(path, text, idle_seconds, break_minutes):
    path.parent.mkdir()
    path.write_text(f"[General]\nidle_minutes={text}\nbreak_minutes={text}\n")
    assert timing(Settings(path)) == (True, True, idle_seconds, break_minutes)


def test_day_begins_at_midnight_by_default_and_the_hour_is_kept(settings, path):
    assert settings.day_start == 0
    changes = []
    settings.changed.connect(lambda: changes.append(True))
    settings.day_start = 5
    assert changes == [True]
    settings._file.sync()
    assert "day_start=5" in path.read_text().splitlines()
    assert Settings(path).day_start == 5


@pytest.mark.parametrize(
    ("text", "hour"),
    [
        ("0", 0),
        ("4", 4),
        ("12", 12),
        ("13", 0),
        ("24", 0),
        ("-1", 0),
        ("1.5", 0),
        ("abc", 0),
        ("", 0),
        ("9" * 5000, 0),
        ("@Invalid()", 0),
        (INFINITE, 0),
    ],
)
def test_only_hours_until_noon_begin_a_day(path, text, hour):
    path.parent.mkdir()
    path.write_text(f"[General]\nday_start={text}\n")
    assert Settings(path).day_start == hour


@pytest.mark.parametrize(
    ("lines", "seconds"),
    [
        ("idle_seconds=5", 5),
        ("idle_seconds=1800", 1800),
        ("idle_seconds=4", 120),
        ("idle_seconds=1801", 120),
        ("idle_seconds=0", 120),
        ("idle_seconds=-30", 120),
        ("idle_seconds=1.5", 120),
        # They count, not the minutes of an older version.
        ("idle_seconds=45\nidle_minutes=7", 45),
        ("idle_minutes=7\nidle_seconds=45", 45),
        ("idle_seconds=4\nidle_minutes=7", 120),
        ("idle_minutes=7", 420),
        # Not a number at all: as if they were not there.
        ("idle_seconds=abc\nidle_minutes=7", 420),
        ("idle_seconds=abc", 120),
        ("", 120),
    ],
)
def test_time_without_input_is_read_in_seconds(path, lines, seconds):
    path.parent.mkdir()
    path.write_text(f"[General]\n{lines}\n")
    assert Settings(path).idle_seconds == seconds


def test_time_without_input_is_saved_in_seconds(path):
    path.parent.mkdir()
    path.write_text("[General]\nidle_minutes=7\n")
    settings = Settings(path)
    assert settings.idle_seconds == 420
    settings.idle_seconds = 45
    assert settings.idle_seconds == 45
    settings._file.sync()
    lines = path.read_text().splitlines()
    # What an older version reads stays as it was.
    assert "idle_seconds=45" in lines and "idle_minutes=7" in lines
    assert Settings(path).idle_seconds == 45


@pytest.mark.parametrize(
    ("text", "manual", "automatic"),
    [
        ("true", True, True),
        ("True", True, True),
        ("false", False, False),
        ("FALSE", False, False),
        # Unlike manual timing, automatic timing has to be turned on clearly.
        ("fal", True, False),
        ("1", True, False),
        ("0", True, False),
        ("", True, False),
        ("true, true", True, False),
        ("@Invalid()", True, False),
        (INFINITE, True, False),
    ],
)
def test_timing_is_only_switched_by_valid_text(path, text, manual, automatic):
    path.parent.mkdir()
    path.write_text(f"[General]\nmanual_timing={text}\nautomatic_timing={text}\n")
    assert timing(Settings(path)) == (manual, automatic, 120, 5)


def test_expanding_by_hovering_is_on_by_default_and_kept(settings, path):
    assert settings.hover_expand is True
    changes = []
    settings.changed.connect(lambda: changes.append(settings.hover_expand))
    settings.hover_expand = False
    assert changes == [False]
    settings._file.sync()
    assert "hover_expand=false" in path.read_text().splitlines()
    assert Settings(path).hover_expand is False
    settings.hover_expand = True
    assert changes == [False, True]
    settings._file.sync()
    assert Settings(path).hover_expand is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("true", True),
        ("True", True),
        ("false", False),
        ("FALSE", False),
        # Like manual timing, it stays on unless it is turned off clearly.
        ("fal", True),
        ("1", True),
        ("0", True),
        ("", True),
        ("false, false", True),
        ("@Invalid()", True),
        (INFINITE, True),
    ],
)
def test_expanding_by_hovering_is_only_turned_off_by_valid_text(path, text, expected):
    path.parent.mkdir()
    path.write_text(f"[General]\nhover_expand={text}\n")
    assert Settings(path).hover_expand is expected


def test_staying_on_top_only_while_drawing_is_off_by_default_and_kept(settings, path):
    assert settings.top_when_drawing is False
    changes = []
    settings.changed.connect(lambda: changes.append(settings.top_when_drawing))
    settings.top_when_drawing = True
    assert changes == [True]
    settings._file.sync()
    assert "top_when_drawing=true" in path.read_text().splitlines()
    assert Settings(path).top_when_drawing is True
    settings.top_when_drawing = False
    assert changes == [True, False]
    settings._file.sync()
    assert Settings(path).top_when_drawing is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("false", False),
        # Like the blur, it stays off unless it is turned on clearly.
        ("tru", False),
        ("1", False),
        ("", False),
        ("true, true", False),
        ("@Invalid()", False),
        (INFINITE, False),
    ],
)
def test_staying_on_top_only_while_drawing_is_only_turned_on_by_valid_text(
    path, text, expected
):
    path.parent.mkdir()
    path.write_text(f"[General]\ntop_when_drawing={text}\n")
    assert Settings(path).top_when_drawing is expected


def test_own_look_is_used_unless_another_one_is_chosen_and_kept(settings, path):
    assert STYLES == ("windows", "godraw")
    assert settings.style == DEFAULT_STYLE == "godraw"
    changes = []
    settings.changed.connect(lambda: changes.append(settings.style))
    settings.style = "windows"
    assert changes == ["windows"]
    settings._file.sync()
    assert "style=windows" in path.read_text().splitlines()
    assert Settings(path).style == "windows"
    settings.style = "godraw"
    assert changes == ["windows", "godraw"]
    settings._file.sync()
    assert "style=godraw" in path.read_text().splitlines()
    assert Settings(path).style == "godraw"


def test_look_that_was_never_chosen_is_not_written(settings, path):
    # So that it is the own look once that is the one to begin with,
    # also for a file from before.
    assert settings.style == "godraw"
    settings.transparency = 40
    settings._file.sync()
    assert not any(line.startswith("style") for line in path.read_text().splitlines())


def test_handwriting_of_the_own_look_is_on_by_default_and_kept(settings, path):
    assert settings.handwriting is True
    changes = []
    settings.changed.connect(lambda: changes.append(settings.handwriting))
    settings.handwriting = False
    assert changes == [False]
    settings._file.sync()
    assert "handwriting=false" in path.read_text().splitlines()
    assert Settings(path).handwriting is False
    settings.handwriting = True
    assert changes == [False, True]
    settings._file.sync()
    assert Settings(path).handwriting is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("false", False),
        ("FALSE", False),
        ("true", True),
        # It stays on unless it is turned off clearly.
        ("fals", True),
        ("0", True),
        ("", True),
        ("@Invalid()", True),
    ],
)
def test_handwriting_is_only_off_if_the_file_says_so(path, text, expected):
    path.parent.mkdir()
    path.write_text(f"[General]\nhandwriting={text}\n")
    assert Settings(path).handwriting is expected


@pytest.mark.parametrize(
    "text", ["GoDraw", "godraws", "", "1", "godraw, godraw", "@Invalid()", INFINITE]
)
def test_look_that_does_not_exist_is_the_own_look(path, text):
    path.parent.mkdir()
    path.write_text(f"[General]\nstyle={text}\n")
    assert Settings(path).style == "godraw"


@pytest.fixture
def look():
    """Change the look, until the test ends."""
    yield use_style
    use_style(STYLES[0])


def test_accent_is_that_of_windows_unless_the_own_look_is_used(dark, look, set_accent):
    assert style() == "windows"
    set_accent("#c04060")
    assert accent().name() == "#c04060"
    look("godraw")
    assert style() == "godraw"
    # Its own, which is lighter where the background is dark.
    assert accent().name() == ("#a5b09a" if dark else "#557a60")
    set_accent("#40a060")
    assert accent().name() == ("#a5b09a" if dark else "#557a60")
    # A copy, which can be changed.
    accent().setAlpha(0)
    assert accent().alpha() == 255
    look("windows")
    assert accent().name() == "#40a060"


def test_floating_window_has_the_accent_of_its_look(dark, look, set_accent, window):
    set_accent("#c04060")
    assert window.panel._accent.name() == "#c04060"
    look("godraw")
    # What is shown already is told.
    assert window.panel._accent.name() == "#c04060"
    window.restyle()
    own = "#a5b09a" if dark else "#557a60"
    assert window.panel._accent.name() == own
    # Not that of Windows again when it changes.
    set_accent("#40a060")
    assert window.panel._accent.name() == own
    look("windows")
    window.restyle()
    assert window.panel._accent.name() == "#40a060"


def reminding(settings):
    return settings.focus_mode, settings.remind_minutes


def test_focus_mode_is_off_by_default_and_kept(settings, path):
    assert reminding(settings) == (False, 5)
    changes = []
    settings.changed.connect(lambda: changes.append(reminding(settings)))
    settings.focus_mode = True
    settings.remind_minutes = 60
    assert changes == [(True, 5), (True, 60)]
    settings._file.sync()
    lines = path.read_text().splitlines()
    assert {"focus_mode=true", "remind_minutes=60"} <= set(lines)
    assert reminding(Settings(path)) == (True, 60)
    settings.focus_mode = False
    settings.remind_minutes = 1
    assert reminding(settings) == (False, 1)
    settings._file.sync()
    assert reminding(Settings(path)) == (False, 1)
    # The timing itself does not change.
    assert timing(settings) == timing(Settings(path)) == (True, True, 120, 5)


def test_older_files_do_not_remind(path):
    path.parent.mkdir()
    path.write_text("[General]\nautomatic_timing=true\nidle_minutes=30\n")
    assert reminding(Settings(path)) == (False, 5)


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("1", 1),
        ("60", 60),
        ("61", 5),
        ("0", 5),
        ("-1", 5),
        ("9" * 30, 5),
        ("9" * 5000, 5),
        ("1.5", 5),
        ("abc", 5),
        ("", 5),
        ("1, 2", 5),
        ("@Invalid()", 5),
        (INFINITE, 5),
    ],
)
def test_only_valid_minutes_are_used_to_remind(path, text, minutes):
    path.parent.mkdir()
    path.write_text(f"[General]\nfocus_mode=true\nremind_minutes={text}\n")
    assert reminding(Settings(path)) == (True, minutes)


@pytest.mark.parametrize(
    ("text", "focus_mode"),
    [
        ("true", True),
        ("True", True),
        ("false", False),
        ("FALSE", False),
        # It has to be turned on clearly.
        ("tru", False),
        ("1", False),
        ("0", False),
        ("", False),
        ("true, true", False),
        ("@Invalid()", False),
        (INFINITE, False),
    ],
)
def test_focus_mode_is_only_turned_on_by_valid_text(path, text, focus_mode):
    path.parent.mkdir()
    path.write_text(f"[General]\nfocus_mode={text}\nremind_minutes=7\n")
    assert reminding(Settings(path)) == (focus_mode, 7)


def test_manual_timing_does_not_follow_drawing_by_default_and_that_is_kept(
    settings, path
):
    assert not settings.manual_follows
    changes = []
    settings.changed.connect(lambda: changes.append(settings.manual_follows))
    settings.manual_follows = True
    assert changes == [True]
    settings._file.sync()
    assert "manual_follows=true" in path.read_text().splitlines()
    assert Settings(path).manual_follows
    settings.manual_follows = False
    assert not settings.manual_follows
    settings._file.sync()
    assert not Settings(path).manual_follows
    # Nothing else changes.
    assert timing(settings) == timing(Settings(path)) == (True, True, 120, 5)
    assert reminding(settings) == reminding(Settings(path)) == (False, 5)


def test_older_files_do_not_let_manual_timing_follow(path):
    path.parent.mkdir()
    path.write_text("[General]\nautomatic_timing=true\nfocus_mode=true\n")
    assert not Settings(path).manual_follows


@pytest.mark.parametrize(
    ("text", "follows"),
    [
        ("true", True),
        ("True", True),
        ("false", False),
        ("FALSE", False),
        # It has to be turned on clearly.
        ("tru", False),
        ("1", False),
        ("0", False),
        ("", False),
        ("true, true", False),
        ("@Invalid()", False),
        (INFINITE, False),
    ],
)
def test_manual_timing_only_follows_after_valid_text(path, text, follows):
    path.parent.mkdir()
    path.write_text(f"[General]\nmanual_follows={text}\n")
    assert Settings(path).manual_follows == follows


def test_language_is_that_of_windows_until_the_user_chooses_one(settings, path):
    assert settings.language == ""
    # Not known.
    assert settings.shown_language == ""
    for language in (*LANGUAGES, ""):
        settings.language = language
        assert settings.language == language
        settings.save()
        assert Settings(path).language == language
        assert f"language={language}" in path.read_text().splitlines()


@pytest.mark.parametrize("language", LANGUAGES)
def test_language_that_was_shown_is_kept(settings, path, language):
    settings.shown_language = language
    assert settings.shown_language == language
    # Not what the user chose.
    assert settings.language == ""
    settings.save()
    assert Settings(path).shown_language == language
    assert Settings(path).language == ""


@pytest.mark.parametrize(
    "text", ["fr", "zh", "zh-CN", "EN", "en, ja", "@Invalid()", "true", "1", INFINITE]
)
def test_language_that_does_not_exist_is_not_used(path, text):
    path.parent.mkdir()
    path.write_text(f"[General]\nlanguage={text}\nshown_language={text}\nblur=true\n")
    settings = Settings(path)
    assert settings.language == ""
    assert settings.shown_language == ""
    assert settings.blur


def test_settings_without_a_file_are_readable(path):
    # They are the defaults.
    assert Settings(path).readable


def test_settings_of_a_file_are_readable(path):
    path.parent.mkdir()
    path.write_text("[General]\nblur=true\nlanguage=ja\n")
    settings = Settings(path)
    assert settings.readable
    assert settings.language == "ja" and settings.blur


def test_settings_of_a_file_in_use_are_not_readable_until_one_is_changed(path):
    path.parent.mkdir()
    path.write_text("[General]\nblur=true\nlanguage=ja\n")
    with in_use(path):
        settings = Settings(path)
        assert not settings.readable
        assert settings.language == "" and not settings.blur
    # Not before something is written, which reads them again first.
    assert not settings.readable
    settings.transparency = 30
    assert settings.readable
    assert settings.language == "ja" and settings.blur


def test_settings_without_anything_in_the_file_are_not_readable(path):
    # GoDraw only makes the file to save a setting.
    path.parent.mkdir()
    path.write_bytes(b"")
    assert not Settings(path).readable


def test_changes_of_the_language_are_reported(settings):
    seen = []
    settings.changed.connect(lambda: seen.append(settings.language))
    settings.language = "ja"
    assert seen == ["ja"]


def popup(settings):
    return settings.remind_title, settings.remind_centered


# With what an INI file treats in a special way, and letters outside ASCII.
TITLE = 'a, "b"; \\ % = [\u753b]'


def test_reminder_has_its_own_title_in_the_corner_by_default_and_both_are_kept(
    settings, path
):
    assert popup(settings) == ("", False)
    assert MAX_TITLE // 2 < len(TITLE) <= MAX_TITLE
    changes = []
    settings.changed.connect(lambda: changes.append(popup(settings)))
    settings.remind_title = TITLE
    settings.remind_centered = True
    assert changes == [(TITLE, False), (TITLE, True)]
    settings._file.sync()
    assert popup(Settings(path)) == (TITLE, True)
    settings.remind_title = ""
    settings.remind_centered = False
    assert popup(settings) == ("", False)
    settings._file.sync()
    assert popup(Settings(path)) == ("", False)
    # Nothing else changes.
    assert reminding(settings) == reminding(Settings(path)) == (False, 5)
    assert timing(settings) == timing(Settings(path)) == (True, True, 120, 5)


@pytest.mark.parametrize(
    ("title", "kept"),
    [
        ("a", "a"),
        ("  a  b \n\tc ", "a b c"),
        (" \n ", ""),
        ("x" * MAX_TITLE, "x" * MAX_TITLE),
        ("x" * (MAX_TITLE + 1), "x" * MAX_TITLE),
        ("\u753b" * 50, "\u753b" * MAX_TITLE),
        # Not cut in the middle of a space that would then be at the end.
        ("x" * (MAX_TITLE - 1) + " y", "x" * (MAX_TITLE - 1)),
        # Spaces that are removed do not count.
        (" " * 10 + "x" * 15, "x" * 15),
    ],
)
def test_title_of_the_reminder_is_one_short_line(settings, path, title, kept):
    assert MAX_TITLE == 20
    settings.remind_title = title
    assert settings.remind_title == kept
    settings._file.sync()
    assert Settings(path).remind_title == kept


def test_title_of_the_reminder_is_saved_as_it_is_used(settings, path):
    settings.remind_title = "  a   b \n c  "
    settings._file.sync()
    assert "remind_title=a b c" in path.read_text().splitlines()
    # Without the space that is left where it was cut.
    settings.remind_title = "x" * (MAX_TITLE - 1) + " y"
    settings._file.sync()
    assert "remind_title=" + "x" * (MAX_TITLE - 1) in path.read_text().splitlines()


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("abc", "abc"),
        ('"a, b"', "a, b"),
        ("  a   b  ", "a b"),
        ("x" * 5000, "x" * 20),
        ("7", "7"),
        ("true", "true"),
        ("", ""),
        # A list, or nothing that can be shown.
        ("a, b", ""),
        ("@Invalid()", ""),
        ("@Size(3 4)", ""),
    ],
)
def test_only_text_in_the_file_is_the_title_of_the_reminder(path, text, title):
    path.parent.mkdir()
    path.write_text(f"[General]\nremind_title={text}\nremind_centered=true\n")
    assert popup(Settings(path)) == (title, True)


@pytest.mark.parametrize(
    ("text", "centered"),
    [
        ("true", True),
        ("True", True),
        ("false", False),
        ("tru", False),
        ("1", False),
        ("", False),
        ("true, true", False),
        ("@Invalid()", False),
        (INFINITE, False),
    ],
)
def test_reminder_is_only_centered_by_valid_text(path, text, centered):
    path.parent.mkdir()
    path.write_text(f"[General]\nremind_centered={text}\nremind_title=a\n")
    assert popup(Settings(path)) == ("a", centered)


@DAMAGED
def test_automatic_timing_stays_off_if_the_file_is_damaged(path, damaged):
    # The user may have turned it off.
    path.parent.mkdir()
    path.write_bytes(damaged)
    settings = Settings(path)
    assert timing(settings) == (True, False, 120, 5)
    settings.transparency = 40
    assert not settings.automatic_timing
    settings.automatic_timing = True
    assert settings.automatic_timing
    assert settings.transparency == 40


@DAMAGED
def test_automatic_timing_also_stays_off_after_the_next_start(path, damaged):
    path.parent.mkdir()
    path.write_bytes(damaged)
    settings = Settings(path)
    settings.transparency = 40
    settings._file.sync()
    # Without this, the file would be like one from before this setting existed.
    assert "automatic_timing=false" in path.read_text().splitlines()
    del settings
    assert not Settings(path).automatic_timing


@DAMAGED
def test_automatic_timing_can_be_turned_on_if_the_file_was_damaged(path, damaged):
    path.parent.mkdir()
    path.write_bytes(damaged)
    settings = Settings(path)
    changes = []
    settings.changed.connect(lambda: changes.append(settings.automatic_timing))
    settings.automatic_timing = True
    assert changes == [True]
    settings._file.sync()
    assert "automatic_timing=true" in path.read_text().splitlines()


@pytest.mark.parametrize("automatic", [False, True])
def test_automatic_timing_stays_off_while_the_file_cannot_be_read(path, automatic):
    path.parent.mkdir()
    path.write_text(f"[General]\nautomatic_timing={str(automatic).lower()}\n")
    with in_use(path):
        settings = Settings(path)
        assert timing(settings) == (True, False, 120, 5)
    # Qt reads it again later, for example before it saves something.
    settings._file.sync()
    assert settings.automatic_timing == automatic


@pytest.mark.parametrize("automatic", [False, True])
def test_saved_automatic_timing_is_kept_if_the_file_was_only_in_use(path, automatic):
    path.parent.mkdir()
    path.write_text(f"[General]\nautomatic_timing={str(automatic).lower()}\n")
    with in_use(path):
        settings = Settings(path)
        assert not settings.automatic_timing
    changes = []
    settings.changed.connect(lambda: changes.append(settings.automatic_timing))
    settings.transparency = 40
    assert changes == [automatic]
    settings._file.sync()
    del settings
    assert Settings(path).automatic_timing == automatic


@pytest.mark.parametrize("automatic", [None, False, True])
def test_automatic_timing_never_turns_itself_on_if_the_file_stays_in_use(
    path, automatic
):
    path.parent.mkdir()
    line = "" if automatic is None else f"automatic_timing={str(automatic).lower()}\n"
    path.write_text(f"[General]\n{line}blur=true\n")
    with in_use(path):
        settings = Settings(path)
        settings.transparency = 40
        settings._file.sync()
        assert not settings.automatic_timing
    # Now it is saved, with the other settings of the file.
    settings._file.sync()
    assert (settings.automatic_timing, settings.blur) == (False, True)
    del settings
    again = Settings(path)
    assert (again.automatic_timing, again.transparency) == (False, 40)
    assert again.blur


# Two values for each setting that is reported, except for the programs.
OTHER_CHANGES = {
    "transparency": (40, 41),
    "blur": (False, True),
    "hover_expand": (False, True),
    "top_when_drawing": (True, False),
    "style": ("godraw", "windows"),
    "handwriting": (False, True),
    "options": (Options({"a": ["b"]}, []), Options({}, ["c"])),
    "manual_timing": (False, True),
    "idle_seconds": (30, 40),
    "break_minutes": (6, 7),
    "focus_mode": (True, False),
    "remind_minutes": (6, 7),
    "remind_title": ("a", "b"),
    "remind_centered": (True, False),
    "update_check": (False, True),
    "update_notified": ("1.3.0", "1.4.0"),
}


@pytest.mark.parametrize("name", OTHER_CHANGES)
@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize(
    "content",
    [None, b"", bytes(200), bytes(range(128, 256)), b"[General]\ntransparency=50\n"],
)
def test_automatic_timing_stays_off_if_the_file_is_lost_or_damaged_later(
    path, content, earlier, name
):
    path.parent.mkdir()
    line = "automatic_timing=false\n" if earlier else ""
    path.write_text(f"[General]\n{line}blur=true\n")
    settings = Settings(path)
    if not earlier:
        settings.automatic_timing = False
        settings._file.sync()
    path.unlink() if content is None else path.write_bytes(content)
    changes = []
    settings.changed.connect(lambda: changes.append(settings.automatic_timing))
    # Qt reads the file again before it saves the first change.
    for value in OTHER_CHANGES[name]:
        setattr(settings, name, value)
        assert getattr(settings, name) == value
        settings._file.sync()
    assert changes == [False, False]
    del settings
    assert not Settings(path).automatic_timing


def test_an_unreadable_file_at_the_start_does_not_matter_after_a_change(path):
    path.parent.mkdir()
    path.write_bytes(b"")
    settings = Settings(path)
    settings.automatic_timing = True
    settings._file.sync()
    path.unlink()
    settings.transparency = 40
    assert settings.automatic_timing
    settings.automatic_timing = False
    settings._file.sync()
    path.write_text("[General]\nautomatic_timing=true\n")
    settings.transparency = 41
    assert not settings.automatic_timing


@pytest.mark.parametrize("before, after", [("true", "false"), ("false", "true")])
def test_automatic_timing_is_off_if_it_is_off_here_or_in_the_file(path, before, after):
    path.parent.mkdir()
    path.write_text(f"[General]\nautomatic_timing={before}\n")
    settings = Settings(path)
    # For example, the user changes it by hand.
    path.write_text(f"[General]\nautomatic_timing={after}\n")
    changes = []
    settings.changed.connect(lambda: changes.append(settings.automatic_timing))
    settings.transparency = 40
    assert changes == [False]
    settings._file.sync()
    del settings
    assert not Settings(path).automatic_timing


@pytest.mark.parametrize("content", [None, b"", b"[General]\nautomatic_timing=false\n"])
def test_turning_automatic_timing_on_replaces_what_the_file_says(path, content):
    path.parent.mkdir()
    path.write_text("[General]\nautomatic_timing=false\nblur=true\n")
    settings = Settings(path)
    path.unlink() if content is None else path.write_bytes(content)
    changes = []
    settings.changed.connect(lambda: changes.append(settings.automatic_timing))
    settings.automatic_timing = True
    # It also stays on when something else is saved later.
    settings.transparency = 40
    settings._file.sync()
    settings.transparency = 41
    assert changes == 3 * [True]
    settings._file.sync()
    assert "automatic_timing=true" in path.read_text().splitlines()


def record(settings):
    """Return a list of all changes, with what was already saved."""
    changes = []
    settings.changed.connect(
        lambda: changes.append((settings.automatic_timing, settings.unsaved))
    )
    return changes


@pytest.mark.parametrize("automatic", [False, True])
def test_automatic_timing_is_saved_at_once(path, automatic):
    old = str(not automatic).lower()
    settings = open_settings(path, f"[General]\nautomatic_timing={old}\n")
    assert not settings.unsaved
    changes = record(settings)
    # It was already turned off when it is saved, in case this takes long.
    settings.changed.connect(lambda: changes.append(says(path, automatic)))
    settings.automatic_timing = automatic
    # The event loop did not run.
    assert says(path, automatic)
    assert changes == [(automatic, False), False]
    assert not settings.unsaved
    assert after_restart(path)[0] == automatic


def test_first_change_of_automatic_timing_is_also_saved_at_once(settings, path):
    settings.automatic_timing = False
    assert says(path, False)
    assert not settings.unsaved
    assert not after_restart(path)[0]


@pytest.mark.parametrize("content", [None, b"", bytes(200), b"[General]\nblur=true\n"])
def test_automatic_timing_stays_off_if_the_file_changes_right_after_it_was_saved(
    app, settings, path, content
):
    settings.automatic_timing = False
    path.unlink() if content is None else path.write_bytes(content)
    # Qt must not read the file again now, because nothing would be changed.
    app.processEvents()
    assert not settings.automatic_timing


@PROBLEMS
@pytest.mark.parametrize("automatic", [False, True])
def test_automatic_timing_is_saved_as_soon_as_possible(
    app, path, problem, automatic
):
    old = str(not automatic).lower()
    content = f"[General]\nautomatic_timing={old}\nblur=true\n"
    settings = open_settings(path, content)
    changes = record(settings)
    with problem(path):
        settings.automatic_timing = automatic
        # It is already used.
        assert changes == [(automatic, False), (automatic, True)]
        settings.transparency = 40
        QTest.qWait(200)
        assert changes == [(automatic, False), (automatic, True), (automatic, True)]
        assert settings.unsaved
    assert says(path, not automatic)
    wait_until_saved(settings)
    assert changes[3:] == [(automatic, False)]
    assert says(path, automatic)
    assert after_restart(path) == (automatic, 40, True)

    # It is not saved again and again.
    path.unlink()
    QTest.qWait(200)
    assert not path.exists()
    assert not settings.unsaved and len(changes) == 4


@PROBLEMS
@pytest.mark.parametrize(
    "content",
    [None, b"", bytes(200), b"not settings\n", b"[General]\nautomatic_timing=true\n"],
)
def test_automatic_timing_stays_off_if_the_file_changes_before_it_is_saved(
    app, path, problem, content
):
    settings = open_settings(path, "[General]\nautomatic_timing=true\n")
    with problem(path):
        settings.automatic_timing = False
        assert settings.unsaved
    path.unlink() if content is None else path.write_bytes(content)
    changes = record(settings)
    wait_until_saved(settings)
    assert changes == [(False, False)]
    assert says(path, False)
    assert not after_restart(path)[0]


@pytest.mark.parametrize(
    "content, blur",
    [
        (None, False),
        (b"", False),
        (bytes(200), False),
        (b"[General]\nblur=true\n", True),
        (b"automatic_timing=true\n", False),
    ],
)
def test_automatic_timing_stays_off_when_it_is_saved_again(
    settings, path, content, blur
):
    settings.automatic_timing = False
    changes = record(settings)
    # For Qt, there is nothing more to save. For example, the file could not be
    # checked, and then it changed.
    path.unlink() if content is None else path.write_bytes(content)
    settings.save()
    assert not settings.automatic_timing
    # Only another setting that the file changed is reported.
    assert settings.blur == blur
    assert changes == ([(False, False)] if blur else [])
    assert says(path, False)
    assert not after_restart(path)[0]


@PROBLEMS
def test_automatic_timing_that_was_not_saved_can_be_changed_back(app, path, problem):
    settings = open_settings(path, "[General]\nautomatic_timing=true\n")
    with problem(path):
        settings.automatic_timing = False
        assert settings.unsaved
        changes = record(settings)
        settings.automatic_timing = True
        if problem == in_use:
            # The file cannot be read either.
            assert changes == [(True, True)]
        else:
            assert changes == [(True, True), (True, False)]
        assert settings._retry.isActive() == settings.unsaved
    wait_until_saved(settings)
    assert settings.automatic_timing
    assert says(path, True)


@PROBLEMS
def test_automatic_timing_is_saved_when_it_closes(path, problem):
    settings = open_settings(path, "[General]\nautomatic_timing=true\n")
    with problem(path):
        settings.automatic_timing = False
        settings.close()
        assert settings.unsaved
    settings.close()
    assert not settings.unsaved
    assert says(path, False)
    assert not after_restart(path)[0]


@PROBLEMS
def test_nothing_is_saved_any_more_after_it_closed(app, path, problem):
    settings = open_settings(path, "[General]\nautomatic_timing=true\n")
    with problem(path):
        settings.automatic_timing = False
        settings.close()
    changes = record(settings)
    QTest.qWait(200)
    assert not changes and settings.unsaved
    assert says(path, True)


def test_nothing_is_written_outside_of_the_folder_of_the_settings(
    settings, path, tmp_path, monkeypatch
):
    # It would contain the options of the user, and stay there after a crash.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing"))
    settings.automatic_timing = False
    assert not settings.unsaved
    assert says(path, False)
    assert os.listdir(path.parent) == ["settings.ini"]


def test_closing_does_not_change_the_file_if_everything_is_saved(settings, path):
    settings.close()
    assert not path.exists()
    settings.automatic_timing = False
    path.write_text("[General]\nother=1\n")
    settings.close()
    assert path.read_text() == "[General]\nother=1\n"


@pytest.mark.parametrize(
    "content, saved",
    [
        ("[General]\nautomatic_timing=false\n", True),
        ("[General]\nblur=true\nautomatic_timing=false\n[Other]\nx=1\n", True),
        ("[General]\nautomatic_timing=true\n", False),
        ("[General]\nautomatic_timing=abc\n", False),
        ("[General]\n;automatic_timing=false\nblur=true\n", False),
        ("[General]\nnot_automatic_timing=false\n", False),
        ("[General]\nblur=true\n", False),
        ("[General]\nblur=true\n\n[Other]\nautomatic_timing=false\n", False),
        ("[Other]\nautomatic_timing=false\n[General]\nblur=true\n", False),
        ("[Other]\nautomatic_timing=false\n", False),
        ("[General]\nautomatic_timing\n", False),
        ("", False),
        # Qt also finds it here.
        ("automatic_timing=false\n", True),
        ("\xff[General]\nautomatic_timing=false\n", True),
        # For Qt, only the first of these lines is a setting.
        ("[General]\nautomatic_timing=true\nautomatic_timing: false\n", False),
        # For Qt, these are the same section.
        (
            "[General]\nautomatic_timing=false\n"
            "[general]\nautomatic_timing=true\n",
            False,
        ),
    ],
)
def test_only_the_file_shows_if_automatic_timing_is_saved(path, content, saved):
    settings = open_settings(path, content)
    with read_only(path):
        settings.automatic_timing = False
        assert settings.unsaved != saved
        assert not (saved and after_restart(path)[0])


@pytest.mark.parametrize(
    "content",
    [
        "[General]\n=5\n",
        "[Other]\n=\nautomatic_timing=abc\n",
        "[%General]\nautomatic_timing=abc\n",
        "[]\nx=1\n[a=b]\n#x=1\n",
        "[General]\n\xe9=1\nx=\xe9\n x = 1\n\x00=\x00\n",
        "[General]\nx=@Variant(\\0\\0)\ny=@ByteArray(\\xe9)\n",
    ],
)
def test_other_content_of_the_file_does_not_matter(path, content):
    settings = open_settings(path, content)
    for automatic in False, True, False:
        settings.automatic_timing = automatic
        assert not settings.unsaved
        assert says(path, automatic)
    assert not after_restart(path)[0]


def test_automatic_timing_also_turns_off_if_the_file_says_so_when_it_is_saved(path):
    settings = open_settings(path, "[General]\nautomatic_timing=true\n")
    changes = record(settings)
    settings.save()
    assert not changes
    # For example, the user changes it by hand.
    path.write_text("[General]\nautomatic_timing=false\n")
    settings.save()
    assert changes == [(False, False)]
    settings.save()
    assert len(changes) == 1
    assert says(path, False)


def test_automatic_timing_is_not_saved_without_a_usable_folder(app, tmp_path):
    # Neither can be created, until there is no file any more.
    path = tmp_path / "file" / "settings.ini"
    path.parent.write_text("")
    settings = open_settings(path)
    settings.automatic_timing = False
    assert settings.unsaved and not settings.automatic_timing
    path.parent.unlink()
    wait_until_saved(settings)
    assert says(path, False)


def assert_usable(settings):
    assert (settings.transparency, settings.blur) == (DEFAULT_TRANSPARENCY, False)
    assert settings.options == load_options(None)
    changes = []
    settings.changed.connect(lambda: changes.append(settings.transparency))
    settings.transparency = 40
    settings._file.sync()
    # Even if it cannot be saved, it is used until the app exits.
    assert changes == [40]
    assert settings.transparency == 40
    settings.options = options = Options({"a": ["b"]}, [])
    for new in ((False, True, 30, 120), (True, False, 5, 1)):
        set_timing(settings, *new)
        settings._file.sync()
        assert timing(settings) == new
    assert reminding(settings) == (False, 5)
    settings.focus_mode, settings.remind_minutes = True, 60
    settings._file.sync()
    assert reminding(settings) == (True, 60)
    assert settings.options == options


def test_damaged_file_is_replaced_by_the_defaults(path):
    path.parent.mkdir()
    path.write_bytes(bytes(range(256)) * 20)
    assert_usable(Settings(path))


def test_settings_still_work_if_the_file_cannot_be_used(path):
    path.mkdir(parents=True)
    assert_usable(Settings(path))


def test_read_only_settings_still_work_and_stay_unchanged(path):
    path.parent.mkdir()
    content = "[General]\nother=1\n"
    path.write_text(content)
    path.chmod(stat.S_IREAD)
    try:
        assert_usable(Settings(path))
        assert path.read_text() == content
    finally:
        path.chmod(stat.S_IWRITE)


def test_a_crash_while_saving_cannot_damage_the_file(settings):
    # Qt then writes a new file first, and only replaces the old one at the end.
    assert settings._file.isAtomicSyncRequired()


def test_menu_opens_the_main_window_hides_this_one_or_exits(window):
    requests = []
    window.main_window_requested.connect(lambda: requests.append("main window"))
    window.exit_requested.connect(lambda: requests.append("exit"))
    actions = window.menu.actions()
    assert [action.text() for action in actions] == [
        STRINGS["menu.main_window"],
        STRINGS["menu.hide"],
        STRINGS["menu.exit"],
    ]
    actions[0].trigger()
    assert requests == ["main window"]
    assert window.isVisible()
    window_id = window.winId()
    actions[1].trigger()
    assert requests == ["main window"]
    assert not window.isVisible()
    window.show()
    # A new window would not be blurred.
    assert window.winId() == window_id
    actions[2].trigger()
    assert requests == ["main window", "exit"]


def test_only_users_cannot_really_close_the_window(window):
    class ByUser(QCloseEvent):
        def spontaneous(self):
            return True

    window_id = window.winId()
    event = ByUser()
    window.closeEvent(event)
    assert not event.isAccepted()
    assert not window.isVisible()
    window.show()
    # A new window would not be blurred.
    assert window.winId() == window_id
    # If it refused this, the app could not always exit.
    assert window.close()
    assert not window.isVisible()


@pytest.mark.parametrize(
    ("scheme", "dark"),
    [
        (Qt.ColorScheme.Dark, True),
        (Qt.ColorScheme.Light, False),
        # Windows says nothing: like before, the light one.
        (Qt.ColorScheme.Unknown, False),
    ],
)
def test_color_scheme_of_windows_chooses_the_theme(app, scheme, dark):
    use_dark(not dark)
    try:
        apply_color_scheme(scheme)
        assert is_dark() is dark
    finally:
        use_dark(False)
