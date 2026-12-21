from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from godraw.floating_window import FloatingWindow
from godraw.main_window import MainWindow
from godraw.settings import Settings
from godraw.strings import STRINGS

# For whether automatic timing is running, and whether something is not saved.
TOOLTIPS = {
    (False, False): "app.name",
    (True, False): "tray.auto",
    (False, True): "tray.save_failed",
    (True, True): "tray.auto_save_failed",
}


class Tray(QSystemTrayIcon):
    """Qt adds the icon again if the taskbar restarts."""

    def __init__(
        self, window: FloatingWindow, main_window: MainWindow, settings: Settings
    ):
        super().__init__(main_window.windowIcon())
        self.set_state(False, False)
        self._window = window
        self._main_window = main_window
        self._settings = settings
        # The icon does not own its menu, so this keeps it.
        self._menu = QMenu()
        self._open = self._menu.addAction("", main_window.open)
        self._toggle = self._menu.addAction("", self._hide_or_show)
        self._focus = self._menu.addAction("")
        self._focus.setCheckable(True)
        # Only when the user chooses it, which also changes the check mark.
        self._focus.triggered.connect(
            lambda checked: setattr(settings, "focus_mode", checked)
        )
        self._exit = self._menu.addAction("", window.exit_requested.emit)
        self.retranslate()
        self._menu.aboutToShow.connect(self._update_menu)
        self.setContextMenu(self._menu)
        self.activated.connect(self._click)
        # Everything that it tells in a message is on that page.
        self.messageClicked.connect(lambda: main_window.open_page("general"))

    def retranslate(self) -> None:
        """Write the texts again, in the language that they are in now."""
        self._open.setText(STRINGS["menu.main_window"])
        self._focus.setText(STRINGS["timing.focus"])
        self._exit.setText(STRINGS["menu.exit"])
        # The fourth one is written whenever the menu opens.
        self.set_state(*self._state)

    def set_state(self, automatic: bool, save_failed: bool) -> None:
        self._state = automatic, save_failed
        # Qt only changes it in the taskbar if the text is different.
        self.setToolTip(STRINGS[TOOLTIPS[automatic, save_failed]])

    def tell_update(self, version: str) -> None:
        """Tell the user that there is this newer version."""
        text = STRINGS["tray.update"].format(version=version)
        self.showMessage(STRINGS["app.name"], text, self.MessageIcon.Information)

    def _update_menu(self) -> None:
        key = "menu.hide" if self._window.isVisible() else "menu.show"
        self._toggle.setText(STRINGS[key])
        self._focus.setChecked(self._settings.focus_mode)

    def _hide_or_show(self) -> None:
        self._window.setVisible(self._window.isHidden())

    def _click(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._main_window.open()
