import os

# Must come before anything that uses ctypes.
import guard

# Must be set before any Qt import so tests never open real windows.
# The screen is higher than the usual 800, so that the default panel of the
# window of the tests fits where it is. The path must have no colon.
SCREEN = os.path.relpath(os.path.join(os.path.dirname(__file__), "screen.json"))
os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=" + SCREEN
# The offscreen platform has no fonts of its own, which distorts text sizes.
os.environ["QT_QPA_FONTDIR"] = os.path.join(os.environ["SystemRoot"], "Fonts")

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from godraw import days, floating_window, strings
from godraw.floating_window import FloatingWindow
from godraw.strings import STRINGS
from godraw.theme import use_dark


@pytest.fixture(autouse=True)
def nothing_the_user_does_is_read():
    yield
    calls = guard.blocked[:]
    guard.blocked.clear()
    assert calls == []


@pytest.fixture(autouse=True)
def days_begin_at_midnight_again():
    """Tests that choose another hour for the start of a day leave it."""
    yield
    days.use_day_start(0)


@pytest.fixture
def use_language():
    """Change the language of the texts, until the test ends."""
    yield strings.use
    strings.use(strings.LANGUAGES[0])


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=[False, True], ids=["light", "dark"])
def dark(app, request):
    use_dark(request.param)
    yield request.param
    use_dark(False)


@pytest.fixture
def set_accent(app):
    original = QApplication.palette()

    def set_accent(name):
        palette = QPalette(original)
        palette.setColor(QPalette.ColorRole.Accent, QColor(name))
        QApplication.setPalette(palette)
        QApplication.processEvents()

    yield set_accent
    QApplication.setPalette(original)


@pytest.fixture(autouse=True)
def no_animations():
    """Most tests check where the window is right after it changed.

    This has its own patch, so that tests can still undo all of theirs.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(floating_window, "wants_animations", lambda: False)
        yield


@pytest.fixture
def window(app):
    widget = FloatingWindow()
    # In the app, the controller does this.
    for row, key in enumerate(("picker.categories", "picker.steps")):
        widget.panel.set_options(row, STRINGS[key])
    widget.move(200, 200)
    widget.show()
    yield widget
    widget.close()
    widget.deleteLater()
    # Without a running event loop, old windows would pile up across tests.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
