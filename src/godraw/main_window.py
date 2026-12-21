from collections.abc import Callable
from datetime import date
from importlib.resources import files
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QRect,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QHideEvent,
    QIcon,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QHBoxLayout,
    QStackedWidget,
    QStyle,
    QVBoxLayout,
)
from qframelesswindow import FramelessWindow, TitleBarButton
from qframelesswindow.titlebar.title_bar_buttons import TitleBarButtonState

from godraw.autostart import Autostart
from godraw.backup import Backups
from godraw.breakdown import Part, Span
from godraw.controls import LookSlider, ScrollPage, Switch, setting_card
from godraw.icons import LookIcon, RoundedPicture
from godraw.export import Kind
from godraw.file_dialog import FileDialog
from godraw.focus import KeyboardFocus
from godraw.frame import (
    CAPTION,
    CLIENT,
    EDGES,
    MAXIMIZE,
    button_event,
    hit_point,
    menu_point,
    restored_size,
    show_system_menu,
    watch_leaving,
)
from godraw.general_page import GeneralPage
from godraw.heatmap import Day
from godraw.labels import BodyLabel, StrongBodyLabel
from godraw.navigation import ITEM_SIDE, TEXT_LEFT, TEXT_RIGHT, Navigation, PageButton
from godraw.options_page import OptionsPage
from godraw.records import Record
from godraw.records_page import ChangeAll, Edit, RecordsPage
from godraw.sections_list import SectionsList
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.texts_page import TextsPage
from godraw.theme import (
    accent,
    background,
    is_dark,
    look_events,
    own,
    window_button_colors,
)
from godraw.timing_page import TimingPage
from godraw.updates import Updates

# A placeholder. It may be replaced before the release.
LOGO = str(files("godraw").joinpath("logo.png"))
MAXIMIZED = Qt.WindowState.WindowMaximized
NAVIGATION_WIDTH = 140
LOGO_SIZE = QSize(32, 32)
# Wide enough for the whole year of the heat map.
DEFAULT_SIZE = QSize(1000, 680)


class FloatingPage(ScrollPage):
    """Settings of the floating window. Changes are applied at once."""

    def __init__(self, settings: Settings):
        super().__init__()
        self._settings = settings
        self.transparency = LookSlider()
        self.transparency.setRange(0, 100)
        self.transparency.setFixedWidth(140)
        self.transparency.setValue(settings.transparency)
        self.percent = BodyLabel()
        self.percent.setFixedWidth(44)
        self.percent.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._show_percent(settings.transparency)
        self.transparency.valueChanged.connect(self._show_percent)
        self.transparency.valueChanged.connect(self._choose_transparency)

        self.blur = Switch(STRINGS["settings.blur"])
        self.blur.setChecked(settings.blur)
        self.blur.checkedChanged.connect(
            lambda checked: setattr(settings, "blur", checked)
        )

        self.hover_expand = Switch(STRINGS["settings.hover_expand"])
        self.hover_expand.setChecked(settings.hover_expand)
        self.hover_expand.checkedChanged.connect(
            lambda checked: setattr(settings, "hover_expand", checked)
        )

        self.top_when_drawing = Switch(STRINGS["settings.top_when_drawing"])
        self.top_when_drawing.setChecked(settings.top_when_drawing)
        self.top_when_drawing.checkedChanged.connect(
            lambda checked: setattr(settings, "top_when_drawing", checked)
        )

        # The sections of its panel, in their order, and which are shown.
        self.sections = SectionsList()
        self.sections.set_sections(settings.sections)
        self.sections.changed.connect(
            lambda sections: setattr(settings, "sections", sections)
        )
        # They are also dragged in the panel itself, and the file can change.
        settings.changed.connect(self._update)

        layout = self.column
        layout.setSpacing(4)
        for name, icon, widgets in (
            ("transparency", "TRANSPARENT", [self.percent, self.transparency]),
            ("blur", "BACKGROUND_FILL", [self.blur]),
            ("hover_expand", "FULL_SCREEN", [self.hover_expand]),
            ("top_when_drawing", "PIN", [self.top_when_drawing]),
        ):
            layout.addWidget(setting_card(f"settings.{name}", icon, widgets))
        layout.addSpacing(12)
        layout.addWidget(StrongBodyLabel(STRINGS["sections.title"]))
        layout.addSpacing(4)
        layout.addWidget(self.sections)
        layout.addStretch()

    def _choose_transparency(self, value: int) -> None:
        # Not what is only shown here, because the settings have it already.
        if value != self._settings.transparency:
            self._settings.transparency = value

    def _update(self) -> None:
        """Show the settings, which can also change without the page."""
        # The slider needs its signal to move its handle.
        self.transparency.setValue(self._settings.transparency)
        # Only the user changes the settings here.
        with QSignalBlocker(self.blur):
            self.blur.setChecked(self._settings.blur)
        with QSignalBlocker(self.hover_expand):
            self.hover_expand.setChecked(self._settings.hover_expand)
        with QSignalBlocker(self.top_when_drawing):
            self.top_when_drawing.setChecked(self._settings.top_when_drawing)
        self.sections.set_sections(self._settings.sections)

    def set_accent(self, accent: QColor) -> None:
        self.transparency.setThemeColor(accent, accent)
        self.blur.setCheckedIndicatorColor(accent, accent)
        self.hover_expand.setCheckedIndicatorColor(accent, accent)
        self.top_when_drawing.setCheckedIndicatorColor(accent, accent)
        self.sections.set_accent(accent)

    def _show_percent(self, value: int) -> None:
        self.percent.setText(f"{value}%")


class MainWindow(FramelessWindow):
    """The window of the app itself. The floating window works without it.

    It only has the page for starting with Windows if it is given what does
    that.
    """

    # Whether this window, or a message of it, is the one that is used now.
    used_changed = Signal(bool)

    def __init__(
        self,
        settings: Settings,
        load: Callable[[int], list[Record]],
        edit: Edit | None = None,
        autostart: Autostart | None = None,
        sums: Callable[[Span], dict[tuple[str, str], int]] | None = None,
        heat: Callable[[], list[list[Day]]] | None = None,
        backups: Backups | None = None,
        export: Callable[[Path, Kind], Path] | None = None,
        delete: Callable[[Record], object] | None = None,
        ends_timing: Callable[[Record], bool] | None = None,
        add: Callable[[str, str, int, int], object] | None = None,
        change_all: ChangeAll | None = None,
        delete_all: Callable[[list[Record]], object] | None = None,
        day_parts: Callable[[date], list[Part]] | None = None,
        uninstall: Callable[[bool], object] | None = None,
        updates: Updates | None = None,
    ):
        super().__init__()
        self._settings = settings
        self.setWindowTitle(STRINGS["app.name"])
        self.setWindowIcon(QIcon(LOGO))
        # The buttons at the top have the colors of the look and the theme.
        # They get those of another theme first: then the window is drawn
        # once for it, with them, and not again for them.
        self._color_window_buttons()
        look_events.dark_changed.connect(self._color_window_buttons)
        look_events.style_changed.connect(self._color_window_buttons)
        look_events.dark_changed.connect(self.update)
        for button in self.titleBar.findChildren(TitleBarButton):
            # Like the ones of Windows, which Tab does not reach.
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # The title bar would ask Windows itself to maximize the window,
        # also what is not a window of Windows.
        self.titleBar.maxBtn.clicked.disconnect()
        self.titleBar.maxBtn.clicked.connect(self._maximize_or_restore)

        # What the page of the records is given, each time it is made.
        self._records = (
            (load, settings, edit, sums, heat, export),
            (delete, ends_timing, add, change_all, delete_all, day_parts),
        )
        self._autostart, self._backups = autostart, backups
        self._uninstall = uninstall
        self._updates = updates
        # One window of Windows for all pages, so that only one is open at a
        # time. It can be closed before the app exits.
        self.file_dialog = FileDialog()
        # Tries again to write the pages while that window is open.
        self._again = QTimer(self, interval=200, singleShot=True)
        self._again.timeout.connect(self.retranslate)
        self.pages = QStackedWidget()
        self.navigation = Navigation()
        # Otherwise, the pages would move after the window has been shown.
        self.navigation.setFixedWidth(NAVIGATION_WIDTH)
        # The button for each page that there is, from the top. They stay
        # when the pages are made again.
        self._buttons: dict[str, PageButton] = {}
        group: list[PageButton] = []
        for name, icon, wanted in (
            ("records", "HISTORY", True),
            ("options", "TAG", True),
            ("timing", "STOP_WATCH", True),
            ("floating", "PIN", True),
            ("texts", "CHAT", True),
            ("general", "SETTING", bool(autostart and backups)),
        ):
            if not wanted:
                continue
            button = PageButton(group, LookIcon(icon), STRINGS[f"page.{name}"])
            self._buttons[name] = button
            self.navigation.add(
                name,
                button,
                lambda name=name: self.pages.setCurrentWidget(getattr(self, name)),
            )
        self._fit_navigation()
        self._make_pages("records")
        self.navigation.set_current("records")
        group[0].stop_here()

        # Larger than the icon that Windows had in its title bar.
        self.logo = RoundedPicture(LOGO, 6)
        self.logo.setFixedSize(LOGO_SIZE)
        corner = QHBoxLayout()
        # As far from the left edge as from the top.
        corner.setContentsMargins(16, 16, 0, 8)
        corner.addWidget(self.logo, alignment=Qt.AlignmentFlag.AlignLeft)
        side = QVBoxLayout()
        side.setSpacing(0)
        side.addLayout(corner)
        side.addWidget(self.navigation, 1)
        main = QVBoxLayout()
        # The row of the buttons is what Windows takes for the title bar.
        main.setContentsMargins(0, self.titleBar.height(), 0, 0)
        main.addWidget(self.pages)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # In this order, also for the Tab key, like in Windows.
        layout.addLayout(side)
        layout.addLayout(main, 1)
        self._limit_focus()
        self.keyboard = KeyboardFocus(self)
        area = self.available_area()
        size = (settings.main_size or DEFAULT_SIZE).boundedTo(area.size())
        # In the middle of what is free of the screen. Windows would place
        # the window for the size that it had when FramelessWindow made it.
        self.setGeometry(
            QStyle.alignedRect(
                Qt.LayoutDirection.LeftToRight, Qt.AlignmentFlag.AlignCenter, size, area
            )
        )
        # What the settings have, or need not have.
        self._kept = self.size()
        # Where the window was before it was maximized.
        self._restored: QRect | None = None
        # Whether Windows told that the mouse is on the button that maximizes.
        self._on_maximize_button = False
        self._update_accent()
        self._used = False
        QApplication.instance().focusWindowChanged.connect(self._update_used)

    def _make_pages(self, shown: str) -> None:
        """Make the pages, in the language that the texts are in now and in
        the look that is used now, and show the one of this name."""
        # The line of Windows moves to the name of the page that is opened.
        # The own look has no line, and shows the open page at once.
        self.navigation.animated = not own()
        first, rest = self._records
        dialog = self.file_dialog
        self.timing = TimingPage(self._settings, dialog)
        self.records = RecordsPage(*first, dialog, *rest)
        self.options = OptionsPage(self._settings)
        self.floating = FloatingPage(self._settings)
        self.texts = TextsPage(self._settings)
        self.general = None
        if self._autostart and self._backups:
            self.general = GeneralPage(
                self._autostart,
                self._backups,
                dialog,
                self._settings,
                self._uninstall,
                self._updates,
            )
        # The first one is shown at once, and reads what it shows.
        self.pages.addWidget(getattr(self, shown))
        for index, name in enumerate(self._buttons):
            if name != shown:
                self.pages.insertWidget(index, getattr(self, name))

    def _fit_navigation(self) -> None:
        """Make the navigation as wide as the longest name of a page needs,
        and not narrower than it is for the short names of Chinese."""
        buttons = list(self._buttons.values())
        metrics = buttons[0].fontMetrics()
        widest = max(metrics.horizontalAdvance(button.text()) for button in buttons)
        # With the room before and after a name, and that of the navigation
        # on both sides of the buttons.
        width = max(NAVIGATION_WIDTH, widest + TEXT_LEFT + TEXT_RIGHT + 2 * ITEM_SIDE)
        self.navigation.setFixedWidth(width)

    def _limit_focus(self) -> None:
        # Tab would also go to these, without showing it. A click still takes
        # the focus from a field, which then uses what was typed.
        for area in self.findChildren(QAbstractScrollArea):
            # Not those of menus, which are windows of their own.
            if area.window() is self:
                area.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def retranslate(self) -> None:
        """Write all pages again, in the language that the texts are in now.

        They are new pages: what was typed into one and not saved is lost,
        and what was opened in one is closed. The page that is shown stays
        where it was scrolled to, and the focus on the same control of it.
        """
        if self.file_dialog.shown:
            # The page that opened the window of Windows still waits for it,
            # and uses itself when the window closes.
            self._again.start()
            return
        old = self.pages.currentWidget()
        shown = next(name for name in self._buttons if getattr(self, name) is old)
        scrolled = old.verticalScrollBar().value() if isinstance(old, ScrollPage) else 0
        has_focus = QApplication.focusWidget()
        # Without one, not everything that a page does not have.
        parts = vars(old).items() if has_focus else ()
        focused = [name for name, part in parts if part is has_focus]
        while self.pages.count():
            page = self.pages.widget(0)
            # It is hidden now. If it had the focus, Qt gives that to the
            # name of a page: the one that the Tab key stops at.
            self.pages.removeWidget(page)
            page.deleteLater()
        self._make_pages(shown)
        for name, button in self._buttons.items():
            button.setText(STRINGS[f"page.{name}"])
        self._fit_navigation()
        self._limit_focus()
        self._update_accent()
        if scrolled:
            self.pages.currentWidget().verticalScrollBar().setValue(scrolled)
        for name in focused:
            getattr(self.pages.currentWidget(), name).setFocus()

    def records_changed(self) -> None:
        """Let the page of the records, which can be a new one, read them."""
        self.records.changed()

    def available_area(self) -> QRect:
        return self.screen().availableGeometry()

    def keep_size(self) -> None:
        """Remember the size for the next start, if it was changed."""
        size = self.restored().size()
        # On a small screen, the window was made as large as it has to be.
        if size != self._kept.expandedTo(self.minimumSize()):
            self._kept = size
            self._settings.main_size = size

    def restored(self) -> QRect:
        """Return where the window is when it is not maximized."""
        if self.isMaximized() and self._restored:
            return self._restored
        return self.normalGeometry()

    def _note_restored(self) -> None:
        """Note where the window, which was just maximized, was before."""
        area = self.normalGeometry()
        if QGuiApplication.platformName() == "windows":
            size = restored_size(int(self.winId()))
            size = QSize(*size) / self.devicePixelRatioF() if size else area.size()
            if size != area.size():
                # Qt has taken off the frame that the window only has while
                # it is maximized, so its size would get smaller every time.
                frame = self.geometry().topLeft() - self.frameGeometry().topLeft()
                area = QRect(area.topLeft() - frame, size)
        self._restored = area

    def open(self) -> None:
        if self.isHidden() and self.isMaximized():
            # Closing deleted the window of Windows. Create the new one with
            # the size to restore later.
            self.setGeometry(self.restored())
        # Unlike showNormal(), this keeps the window maximized.
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def open_page(self, name: str) -> None:
        """Open the window with this page, or as it is if it has no such
        page."""
        if name in self._buttons:
            # Like the user does.
            self._buttons[name].click()
        self.open()

    def _update_used(self) -> None:
        window = QApplication.activeWindow()
        while window not in (None, self):
            # A message of this window belongs to it.
            window = window.parentWidget()
        used = window is self
        if used != self._used:
            self._used = used
            self.used_changed.emit(used)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.keep_size()
        # Closed, which Windows does not tell, unlike minimizing: the window
        # opens again like the first time.
        if not event.spontaneous():
            self.texts.collapse()
        # Qt does not always say that another window is used now if it is
        # this one that closes.
        self._update_used()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.keyboard.watch()
        # Other platforms, like the one for tests, have no real window IDs.
        if QGuiApplication.platformName() == "windows":
            # What lets Windows resize, snap, animate and shade the window.
            # Closing deleted the window of Windows that had it.
            self.windowEffect.addWindowAnimation(self.winId())
            self.windowEffect.addShadowEffect(self.winId())

    def updateFrameless(self) -> None:
        # The window of Windows gets the rest when it is shown.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        # FramelessWindow needs it at once.
        self.create()

    def resizeEvent(self, event: QResizeEvent) -> None:
        # Unlike in FramelessWindow, the title bar is only as wide as its
        # buttons: Windows has the rest of their row.
        bar = self.titleBar
        width = bar.sizeHint().width()
        bar.setGeometry(self.width() - width, 0, width, bar.height())

    def _maximize_or_restore(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def hit(self, x: float, y: float) -> int:
        """Return what Windows is to find at this point of the window."""
        border = 0 if self.isMaximized() else self.BORDER_WIDTH
        row = (y >= self.height() - border) - (y < border)
        column = (x >= self.width() - border) - (x < border)
        if row or column:
            return EDGES[row, column]
        bar = self.titleBar.geometry()
        if y >= bar.height():
            return CLIENT
        if x < bar.left():
            # Windows moves the window that is dragged there, and maximizes
            # it for a double click.
            return CAPTION
        # Windows 11 offers its layouts where the mouse stays on this button.
        button = self.titleBar.maxBtn.geometry().translated(bar.topLeft())
        return MAXIMIZE if button.left() <= x < button.right() + 1 else CLIENT

    def nativeEvent(self, kind: object, message: object) -> object:
        address = int(message)
        point = hit_point(address)
        if point is not None:
            # FramelessWindow would ask where the mouse is, which Windows
            # refuses while another desktop has the input, like when the
            # screen is locked.
            ratio = self.devicePixelRatioF()
            found = self.hit(point[0] / ratio, point[1] / ratio)
            if found != MAXIMIZE:
                self._leave_maximize_button()
            return True, found
        clicked = menu_point(address)
        if clicked is not None:
            # Windows only does this for a title bar of its own.
            show_system_menu(int(self.winId()), *clicked, self.isMaximized())
            return True, 0
        # Windows knows the button that maximizes, so the button itself gets
        # nothing from the mouse.
        event = button_event(address)
        button = self.titleBar.maxBtn
        if event == "press":
            button.setState(TitleBarButtonState.PRESSED)
        elif event == "release":
            if button.isPressed():
                self._leave_maximize_button()
                self._maximize_or_restore()
        elif event == "leave":
            self._leave_maximize_button()
        elif event == "move" and not self._on_maximize_button:
            self._on_maximize_button = True
            # A click may come before Windows tells that the mouse moved.
            if not button.isPressed():
                button.setState(TitleBarButtonState.HOVER)
            # It only tells once.
            watch_leaving(int(self.winId()))
        if event in ("press", "release"):
            # Windows would draw its own old buttons while it waits for the
            # mouse button.
            return True, 0
        return super().nativeEvent(kind, message)

    def _leave_maximize_button(self) -> None:
        if self._on_maximize_button or self.titleBar.maxBtn.isPressed():
            self._on_maximize_button = False
            self.titleBar.maxBtn.setState(TitleBarButtonState.NORMAL)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._update_accent()
        elif event.type() == QEvent.Type.WindowStateChange:
            # Only now does Windows have it. For a window that is hidden
            # later, it has the size of the maximized window instead.
            if self.isMaximized() and not event.oldState() & MAXIMIZED:
                self._note_restored()

    def restyle(self) -> None:
        """Look like the style that is used now. The pages are made again,
        like by retranslate()."""
        self.retranslate()
        # The names of the pages, and the frame of the keyboard.
        self.update()

    def _color_window_buttons(self) -> None:
        bar = self.titleBar
        lines, close = window_button_colors(is_dark())
        for button, colors in ((bar.minBtn, lines), (bar.maxBtn, lines), (bar.closeBtn, close)):
            normal, hovered, pressed, hovered_behind, pressed_behind = colors
            button.setNormalColor(normal)
            button.setHoverColor(hovered)
            button.setPressedColor(pressed)
            button.setHoverBackgroundColor(hovered_behind)
            button.setPressedBackgroundColor(pressed_behind)

    def _update_accent(self) -> None:
        color = accent()
        for index in range(self.pages.count()):
            self.pages.widget(index).set_accent(color)
        self.navigation.set_accent(color)

    def paintEvent(self, event: QPaintEvent) -> None:
        QPainter(self).fillRect(self.rect(), background(is_dark(), 0))
