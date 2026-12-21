"""The buttons at the top of the main window are in the colors of the look:
black or white in that of Windows, and those of the own look of GoDraw
there."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from godraw.main_window import MainWindow
from godraw.settings import Settings
from godraw.theme import OWN_ERROR, OWN_INK, ink, on_accent, use_dark
from helpers import contrast
from test_main_window import delete
from test_own_buttons import looks  # noqa: F401


def colors(button):
    return {
        "usual": (button.getNormalColor(), button.getNormalBackgroundColor()),
        "under the pointer": (button.getHoverColor(), button.getHoverBackgroundColor()),
        "pressed": (button.getPressedColor(), button.getPressedBackgroundColor()),
    }


def test_buttons_of_the_window_have_the_colors_of_the_own_look(app, dark, looks, tmp_path):
    window = MainWindow(Settings(tmp_path / "settings.ini"), lambda limit: [])
    bar = window.titleBar
    try:
        window.open()
        looks("godraw")
        window.restyle()
        QApplication.processEvents()
        text = QColor(OWN_INK[dark])
        for button in (bar.minBtn, bar.maxBtn):
            assert colors(button) == {
                "usual": (text, QColor(0, 0, 0, 0)),
                "under the pointer": (text, ink(dark, 6)),
                "pressed": (text, ink(dark, 10)),
            }
        # The one that closes is in the red of the look under the pointer.
        red, on_red = QColor(OWN_ERROR[dark]), on_accent(dark)
        fainter = QColor(red)
        fainter.setAlphaF(0.8)
        assert colors(bar.closeBtn) == {
            "usual": (text, QColor(0, 0, 0, 0)),
            "under the pointer": (on_red, red),
            "pressed": (on_red, fainter),
        }
        assert contrast(on_red, red) > 4.5
        # And they follow the theme there.
        use_dark(not dark)
        QApplication.processEvents()
        other = QColor(OWN_INK[not dark])
        assert colors(bar.minBtn)["under the pointer"] == (other, ink(not dark, 6))
        assert colors(bar.closeBtn)["under the pointer"][1] == OWN_ERROR[not dark]
        use_dark(dark)
        # In the look of Windows, they are black or white again.
        looks("windows")
        window.restyle()
        QApplication.processEvents()
        usual = QColor("white" if dark else "black")
        faint, less_faint = (QColor(*([255] * 3 if dark else [0] * 3), alpha) for alpha in (26, 51))
        for button in (bar.minBtn, bar.maxBtn):
            assert colors(button) == {
                "usual": (usual, QColor(0, 0, 0, 0)),
                "under the pointer": (usual, faint),
                "pressed": (usual, less_faint),
            }
        white = QColor("white")
        assert colors(bar.closeBtn) == {
            "usual": (usual, QColor(0, 0, 0, 0)),
            "under the pointer": (white, QColor(232, 17, 35)),
            "pressed": (white, QColor(241, 112, 122)),
        }
    finally:
        use_dark(False)
        delete(window)


def test_buttons_of_the_window_follow_the_look_at_once(app, looks, tmp_path):
    """Also before the pages are made again for it, and in every window."""
    windows = [
        MainWindow(Settings(tmp_path / f"settings{n}.ini"), lambda limit: [])
        for n in range(2)
    ]
    try:
        looks("windows")
        for style, dark in (("godraw", False), ("godraw", True), ("windows", True), ("windows", False)):
            looks(style)
            use_dark(dark)
            text = QColor(OWN_INK[dark]) if style == "godraw" else QColor("white" if dark else "black")
            red = QColor(OWN_ERROR[dark]) if style == "godraw" else QColor(232, 17, 35)
            for window in windows:
                bar = window.titleBar
                for button in (bar.minBtn, bar.maxBtn, bar.closeBtn):
                    assert button.getNormalColor() == text, (style, dark)
                assert bar.closeBtn.getHoverBackgroundColor() == red, (style, dark)
    finally:
        use_dark(False)
        for window in windows:
            delete(window)


def test_buttons_of_the_window_have_no_rules_of_the_library(app, looks, tmp_path):
    window = MainWindow(Settings(tmp_path / "settings.ini"), lambda limit: [])
    try:
        for style in ("windows", "godraw"):
            looks(style)
            bar = window.titleBar
            for widget in (bar, bar.minBtn, bar.maxBtn, bar.closeBtn):
                assert widget.styleSheet() == "", style
    finally:
        delete(window)


def test_window_made_in_the_own_look_has_its_buttons(app, looks, tmp_path):
    looks("godraw")
    use_dark(True)
    window = None
    try:
        window = MainWindow(Settings(tmp_path / "settings.ini"), lambda limit: [])
        bar = window.titleBar
        for button in (bar.minBtn, bar.maxBtn, bar.closeBtn):
            assert button.getNormalColor() == QColor(OWN_INK[True])
        assert bar.minBtn.getHoverBackgroundColor() == ink(True, 6)
    finally:
        use_dark(False)
        if window:
            delete(window)
