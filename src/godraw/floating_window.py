from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QMargins,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QContextMenuEvent,
    QCursor,
    QEnterEvent,
    QGuiApplication,
    QHideEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QLayout, QVBoxLayout, QWidget

from godraw.backdrop import set_blur
from godraw.clicks import ClickFilter
from godraw.focus import KeyboardFocus
from godraw.geometry import (
    RESIZE_MARGIN,
    capsule_edges_at,
    edge_resized,
    edges_at,
    resized,
    snapped,
)
from godraw.menus import Menu
from godraw.settings import DEFAULT_TRANSPARENCY
from godraw.stacking import front, is_on_top, leave_top, put_below
from godraw.strings import STRINGS
from godraw.theme import (
    accent,
    background,
    block,
    is_dark,
    look_events,
    outline,
    own,
    written_language,
)
from godraw.views import BarView, PanelView

BAR_SIZE = QSize(200, 40)
BAR_MIN_SIZE = QSize(200, 32)
# The handwriting of the own look is wider than the fonts of Windows. How
# wide the bar is at first in each language: enough for each of the first
# names of steps beside the total of today, and for a text of the user.
# And its least width: enough for the total of today beside 1000 hours.
# Measured on Windows at 100%, where text is wider than at other scales
# of the screen, with one or two to spare.
OWN_BAR_WIDTHS = {"zh_CN": (246, 230), "en": (241, 216), "ja": (231, 212)}
PANEL_SIZE = QSize(384, 640)
# In the own look, the time is larger and the blocks are higher. How high
# the panel is at first there, in the fonts of Windows and in the
# handwriting of each language: enough to show the first of the recent
# records below the first names of categories and steps. Measured on
# Windows, at the scale of the screen where it needs the most.
OWN_PANEL_HEIGHT = 740
OWN_PANEL_HEIGHTS = {"zh_CN": 810, "en": 776, "ja": 788}
# Screens smaller than this shrink the panel further; its content scrolls.
PANEL_MIN_SIZE = QSize(280, 200)
# The least width of the panel in the handwriting of the languages whose
# content would not fit otherwise, with the first names of categories and
# steps. Measured on Windows too, where it is the same at every scale of
# the screen.
OWN_PANEL_MIN_WIDTHS = {"zh_CN": 308, "ja": 284}
CORNER_RADIUS = 8
# In the own look of GoDraw.
OWN_CORNER_RADIUS = 18
# A temporary panel that is dragged becomes the bar, which is held at least
# this far from its right and lower sides.
BAR_HOLD_INSET = QSize(14, 8)
HOVER_DELAY_MS = 400
# Checked at half this interval: two checks in a row must find the pointer
# outside, so the panel collapses after half to all of this time.
LEAVE_DELAY_MS = 300
# Microsoft uses 167, 250 or 333 ms for things that change their size on the
# screen, and the shortest one for things that leave.
EXPAND_MS = 250
COLLAPSE_MS = 167

NO_EDGE = Qt.Edge(0)
LEFT, RIGHT = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
TOP, BOTTOM = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
CURSORS = {
    NO_EDGE: Qt.CursorShape.ArrowCursor,
    LEFT: Qt.CursorShape.SizeHorCursor,
    RIGHT: Qt.CursorShape.SizeHorCursor,
    TOP: Qt.CursorShape.SizeVerCursor,
    BOTTOM: Qt.CursorShape.SizeVerCursor,
    LEFT | TOP: Qt.CursorShape.SizeFDiagCursor,
    RIGHT | BOTTOM: Qt.CursorShape.SizeFDiagCursor,
    RIGHT | TOP: Qt.CursorShape.SizeBDiagCursor,
    LEFT | BOTTOM: Qt.CursorShape.SizeBDiagCursor,
}


def wants_animations() -> bool:
    """False if animation effects are turned off in the settings of Windows."""
    # Otherwise PySide can delete the hints before they are read.
    hints = QGuiApplication.styleHints()
    preference = hints.accessibility().motionPreference()
    return preference != Qt.MotionPreference.ReducedMotion


def _easing() -> QEasingCurve:
    # The curve that Microsoft uses for things that change their size.
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.55, 0.55), QPointF(0, 1), QPointF(1, 1))
    return curve


def bar_sizes() -> tuple[QSize, QSize]:
    """Return the size that the bar has at first, and its least size, in
    the fonts that are used now."""
    widths = BAR_SIZE.width(), BAR_MIN_SIZE.width()
    first, least = OWN_BAR_WIDTHS.get(written_language(), widths)
    return QSize(first, BAR_SIZE.height()), QSize(least, BAR_MIN_SIZE.height())


def panel_size() -> QSize:
    """Return the size that the panel has at first, in the look and the
    fonts that are used now."""
    if not own():
        return QSize(PANEL_SIZE)
    height = OWN_PANEL_HEIGHTS.get(written_language(), OWN_PANEL_HEIGHT)
    return QSize(PANEL_SIZE.width(), height)


def panel_min_size() -> QSize:
    """Return the least size of the panel in the fonts that are used now."""
    width = OWN_PANEL_MIN_WIDTHS.get(written_language(), PANEL_MIN_SIZE.width())
    return QSize(width, PANEL_MIN_SIZE.height())


def _ancestors(widget: QWidget) -> int:
    """Return how many widgets this one is in, or belongs to."""
    count = 0
    while widget := widget.parentWidget():
        count += 1
    return count


class FloatingWindow(QWidget):
    """A bar that expands into a panel.

    Hovering the bar expands it until the pointer leaves. Clicking the title
    bar of that panel keeps it expanded, and so does clicking the bar itself.
    Clicking the title bar of a panel that stays expanded collapses it. The
    pin button of the title bar shows whether the panel stays expanded, and
    clicking it does what clicking the title bar does. Both can be moved by
    dragging them, but a panel that is only expanded until the pointer leaves
    collapses when it is dragged, and the bar is moved instead. The edges of
    both resize them, so hovering those of the bar does nothing. Hovering can
    be turned off, so that only a click expands the bar. Something that is
    used beside the panel can keep it expanded meanwhile, see keep_expanded().

    The panel opens under the pointer. Until the pointer has moved, a click
    is still one on the bar, and nothing in the panel gets it: after
    hovering, it keeps the panel expanded. After a click on the bar, either
    one, another click does nothing for as long as it could be the second one
    of a double click.
    """

    main_window_requested = Signal()
    exit_requested = Signal()
    # A new size, after an edge was dragged.
    bar_size_chosen = Signal(QSize)
    panel_size_chosen = Signal(QSize)

    def __init__(self):
        super().__init__()
        first = bar_sizes()[0]
        size = first.shrunkBy(QMargins(*[RESIZE_MARGIN] * 4))
        # The setting of Windows is read whenever its text changes.
        self.bar = BarView(size, lambda: wants_animations())
        self.panel = PanelView()
        self.setWindowTitle(STRINGS["app.name"])
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        # Lets paintEvent draw a translucent background with rounded corners.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        look_events.dark_changed.connect(self.update)

        layout = QVBoxLayout(self)
        # The margin belongs to the window itself, so it can be grabbed to resize.
        layout.setContentsMargins(*[RESIZE_MARGIN] * 4)
        # Window sizes are set explicitly instead of following the content.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        for view in (self.bar, self.panel):
            # Otherwise the content inherits the resize cursor of the window.
            view.setCursor(Qt.CursorShape.ArrowCursor)
            layout.addWidget(view)
        # Nothing in the bar uses the mouse. The window gets it there, also
        # without a button, to show where the round ends of the own look
        # resize it: they reach over the bar.
        self.bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.bar.hide()

        # It is not deleted when it closes, so one instance is reused.
        self.menu = Menu(parent=self)
        # What it offers, each with the name of its text.
        self._actions: dict[str, QAction] = {}
        for key, slot in (
            ("menu.main_window", self.main_window_requested),
            ("menu.hide", self.hide),
            ("menu.exit", self.exit_requested),
        ):
            action = QAction(STRINGS[key], self.menu)
            action.triggered.connect(slot)
            self.menu.addAction(action)
            self._actions[key] = action
        self.panel.menu_button.clicked.connect(self._show_menu_below_button)
        self.panel.pin_button.clicked.connect(self._pin_or_collapse)
        # A second quick click on the pin button would undo the first one.
        self._clicks = ClickFilter(self)
        self.panel.pin_button.installEventFilter(self._clicks)
        # Shows which control the keyboard uses, like in the main window.
        self.keyboard = KeyboardFocus(self)

        self._transparency = DEFAULT_TRANSPARENCY
        self.panel.set_transparency(self._transparency)
        self._blur = False
        self._hover_expand = True
        self._press_position: QPoint | None = None
        self._press_geometry = QRect()
        self._press_edges = NO_EDGE
        # The sizes of the bar and the panel when the edge was pressed.
        self._press_sizes = QSize(), QSize()
        self._dragging = False
        # The press is the second one of a double click.
        self._repeated = False
        # The press came while clicks were still left to the bar.
        self._press_for_bar = False
        # The window that this one is just below, while that one is used.
        self._below: QWidget | None = None
        # Whether it is above all windows otherwise.
        self._on_top = True
        # The sizes of the bar and of the panel that the user chose, if
        # there are any. They are shown wider while the fonts need more.
        self._chosen_bar: QSize | None = None
        self._chosen_panel: QSize | None = None
        # These are copies, because _resize() changes them.
        self._bar_size = first
        self._panel_size = panel_size()
        # Screen area and the bar position to return to when collapsing. Set by
        # expanding or resizing, and cleared by moving.
        self._collapse_to: tuple[QRect, QPoint] | None = None

        # Expanded by hovering, so it collapses when the pointer leaves.
        self._peeking = False
        # But not while this is set, see keep_expanded().
        self._kept_expanded = False
        self._checks_outside = 0
        # The pointer must leave the bar before hovering expands it again.
        self._hover_blocked = False
        self._hover_timer = QTimer(self, singleShot=True, interval=HOVER_DELAY_MS)
        self._hover_timer.timeout.connect(self._peek)
        # Where the pointer was when the bar expanded under it, by hovering
        # or by a click. Until it has moved away from there, a click is left
        # to the bar: the content of the panel does not take the mouse, so
        # the window gets it instead of a button that is now under the pointer.
        self._expanded_under: QPoint | None = None
        # After a click on the bar, that also ends once another click could
        # no longer be the second one of a double click.
        self._repeat_timer = QTimer(self, singleShot=True)
        self._repeat_timer.timeout.connect(self._give_mouse_to_panel)
        # Expanding and collapsing change the size of the window step by step.
        self._animation = QVariantAnimation(self)
        self._animation.setEasingCurve(_easing())
        self._animation.valueChanged.connect(self._show_frame)
        # The last frame already put the content where the layout would.
        self._animation.finished.connect(lambda: self.layout().setEnabled(True))
        # Leave events are unreliable around menus, drags and size changes, so
        # the pointer is checked regularly while its position matters.
        self.pointer_timer = QTimer(self, interval=LEAVE_DELAY_MS // 2)
        self.pointer_timer.timeout.connect(self._check_pointer)

        self._update_accent()
        self._center_panel()

    def set_sizes(self, bar: QSize | None, panel: QSize | None) -> None:
        """Use sizes that were chosen before, or the defaults for None.

        Use this before the window is shown. The sizes are never smaller than
        the least ones, and are only shown smaller on a smaller screen.
        """
        self._chosen_bar = QSize(bar) if bar else None
        self._chosen_panel = QSize(panel) if panel else None
        self._use_sizes()
        self._center_panel()

    def _use_sizes(self) -> None:
        """Give the bar and the panel the sizes that were chosen for them,
        or their first ones, but as wide as the fonts that are used now
        need them."""
        panel = self._chosen_panel or panel_size()
        self._panel_size = panel.expandedTo(panel_min_size())
        first, least = bar_sizes()
        size = (self._chosen_bar or first).expandedTo(least)
        margins = self.layout().contentsMargins()
        self.bar.set_size(size.shrunkBy(margins), first.shrunkBy(margins))
        self._bar_size = size

    def _keep_place(self, old: QSize) -> None:
        """Stay where the window is with other sizes, after the bar had
        this one."""
        if self._collapse_to:
            # It collapses to the edge of the screen that the bar was at.
            area, corner = self._collapse_to
            # It is made as small as the screen when it is used.
            bar = resized(QRect(corner, old), self._bar_size, area)
            self._collapse_to = (area, bar.topLeft())
        start = self._final_geometry()
        area = self.available_area()
        size = self._bar_size
        if not self.panel.isHidden():
            # As toggle() expands it.
            size = size.expandedTo(self._panel_size)
        size = size.boundedTo(area.size())
        # Otherwise, it is not moved onto the screen either.
        if size != start.size():
            if not self._collapse_to or self._collapse_to[0] != area:
                # Like when an edge is dragged: a larger panel can be put
                # against an edge of the screen, where the bar does not
                # belong then. It is made as small as the screen when it
                # is used.
                bar = resized(start, self._bar_size, area)
                self._collapse_to = (area, bar.topLeft())
            self._stop_animation()
            self.setGeometry(resized(start, size, area))

    def set_position(self, bar: QPoint | None) -> None:
        """Put the bar where it was before, and expand it there.

        Use this before the window is shown, after set_sizes(). For None, or
        if no screen is there any more, the panel stays in the middle.
        """
        area = None
        # Not "if bar": the upper left corner is a position too.
        if bar is not None:
            area = self.area_at(QRect(bar, self._bar_size).center())
        if area is None:
            self._center_panel()
            return
        # Both are moved onto the screen when they are used.
        self._collapse_to = (area, QPoint(bar))
        size = self._bar_size.expandedTo(self._panel_size).boundedTo(area.size())
        self.setGeometry(resized(QRect(bar, self._bar_size), size, area))

    def bar_position(self) -> QPoint:
        """Return where the bar is, or will be when the panel collapses."""
        start = self._final_geometry()
        if self.panel.isHidden():
            return start.topLeft()
        return self._collapsed(start, self.available_area()).topLeft()

    def _collapsed(self, panel: QRect, area: QRect) -> QRect:
        """Return where the bar belongs when this panel collapses."""
        # Expanding or resizing may have put the panel against a screen
        # edge. Only moving it there counts as a snap.
        if self._collapse_to and self._collapse_to[0] == area:
            panel = QRect(self._collapse_to[1], self._bar_size)
        return resized(panel, self._bar_size.boundedTo(area.size()), area)

    def _center_panel(self) -> None:
        area = self.available_area()
        geometry = QRect(QPoint(), self._panel_size.boundedTo(area.size()))
        geometry.moveCenter(area.center())
        self.setGeometry(geometry)

    def available_area(self) -> QRect:
        return self.screen().availableGeometry()

    def area_at(self, point: QPoint) -> QRect | None:
        """Return the area of the screen at this point, if there is one."""
        screen = QGuiApplication.screenAt(point)
        return screen.availableGeometry() if screen else None

    def cursor_position(self) -> QPoint:
        return QCursor.pos()

    def set_appearance(self, transparency: int, blur: bool) -> None:
        self._transparency = transparency
        self.panel.set_transparency(transparency)
        self.update()
        # Other platforms, like the one for tests, have no real window IDs.
        if blur != self._blur and QGuiApplication.platformName() == "windows":
            self._blur = blur
            set_blur(int(self.winId()), blur)

    def set_hover_expand(self, enabled: bool) -> None:
        """Let hovering expand the bar, or only a click on it."""
        self._hover_expand = enabled
        if not enabled:
            # Also not for a pointer that is already on the bar.
            self._hover_timer.stop()

    def keep_expanded(self, keep: bool) -> None:
        """Do not collapse the panel when the pointer leaves, while keep is
        True. Afterwards, it collapses if it was only expanded until the
        pointer leaves, and the pointer is outside."""
        # The pointer is checked all the time while it is only expanded
        # until the pointer leaves.
        self._kept_expanded = keep

    def retranslate(self) -> None:
        """Write the texts of the window itself again, in the language that
        the texts are in now."""
        for key, action in self._actions.items():
            action.setText(STRINGS[key])
        self.panel.retranslate()

    def restyle(self) -> None:
        """Look like the style that is used now."""
        self._update_accent()
        self.panel.restyle()
        self.bar.restyle()
        old = QSize(self._bar_size), QSize(self._panel_size)
        self._use_sizes()
        if (self._bar_size, self._panel_size) != old:
            self._keep_place(old[0])
        self.update()

    def stay_below(self, window: QWidget | None) -> None:
        """Stay just below this window, or where the window is otherwise."""
        self._below = window
        self._place()

    def stay_on_top(self, on_top: bool) -> None:
        """Be above all windows, or leave that to the window in front, which
        can then cover this one. Windows that come in front later can too."""
        if on_top != self._on_top:
            self._on_top = on_top
            self._place()

    def _place(self) -> None:
        # Other platforms, like the one for tests, have no real window IDs.
        if QGuiApplication.platformName() != "windows":
            return
        own = int(self.winId())
        if self._below:
            put_below(own, int(self._below.winId()))
        elif self._on_top:
            put_below(own, None)
            # Its menu, and the other windows that are above all others,
            # would be below it now. Those that belong to another, like the
            # question of the window for a record, go above that one last.
            for other in sorted(QApplication.topLevelWidgets(), key=_ancestors):
                if other is not self and other.isVisible():
                    other_id = int(other.winId())
                    if is_on_top(other_id):
                        put_below(other_id, None)
        else:
            leave_top(own, front())

    def toggle(self) -> None:
        """Expand the bar, or collapse the panel."""
        self._hover_timer.stop()
        self._set_peeking(False)
        self._give_mouse_to_panel()
        shown = self.geometry()
        # Where a running animation would have ended counts, not where it is.
        start = self._stop_animation()
        area = self.available_area()
        expanding = self.panel.isHidden()
        if expanding:
            self._collapse_to = (area, start.topLeft())
            # Cover the bar, or the pointer could be outside of the panel.
            size = self._bar_size.expandedTo(self._panel_size)
            target = resized(start, size.boundedTo(area.size()), area)
        else:
            target = self._collapsed(start, area)
            self._collapse_to = None
        self.bar.setVisible(not expanding)
        self.panel.setVisible(expanding)
        # In the own look, the bar is drawn in another way, also if the
        # window stays as large.
        self.update()
        self._animate(shown, target, EXPAND_MS if expanding else COLLAPSE_MS)
        # The bar leaves how the pointer looks to the window, which is only
        # told where the pointer is when it moves.
        self.setCursor(CURSORS[self._edges_under(self.cursor_position())])
        self._block_hover_until_outside()

    def _animate(self, shown: QRect, target: QRect, duration: int) -> None:
        if shown == target or not self.isVisible() or not wants_animations():
            self.setGeometry(target)
            return
        # The content stays where it ends, so it is neither moved nor squeezed.
        self.layout().setEnabled(False)
        self._animation.setDuration(duration)
        self._animation.setStartValue(shown)
        self._animation.setEndValue(target)
        self._animation.start()
        self._show_frame(shown)

    def _show_frame(self, rect: QRect) -> None:
        if self._animation.state() != QAbstractAnimation.State.Running:
            # Setting the start or end values also reports a value, which can
            # be the end of the previous animation.
            return
        end = self._animation.endValue()
        self.setGeometry(rect)
        view = self.bar if self.panel.isHidden() else self.panel
        content = QRect(end.topLeft() - rect.topLeft(), end.size())
        view.setGeometry(content.marginsRemoved(self.layout().contentsMargins()))

    def _stop_animation(self) -> QRect:
        """Stop animating, and return where the window would have ended."""
        if self._animation.state() == QAbstractAnimation.State.Stopped:
            return self.geometry()
        end = self._animation.endValue()
        self._animation.stop()
        self.layout().setEnabled(True)
        return end

    def _finish_animation(self) -> None:
        """Jump to the end of a running animation."""
        self.setGeometry(self._stop_animation())

    def _final_geometry(self) -> QRect:
        """Where the window is, or will be at the end of the animation."""
        if self._animation.state() == QAbstractAnimation.State.Running:
            return self._animation.endValue()
        return self.geometry()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.keyboard.watch()

    def hideEvent(self, event: QHideEvent) -> None:
        self._finish_animation()
        super().hideEvent(event)

    def enterEvent(self, event: QEnterEvent) -> None:
        if self._hover_expand and self.panel.isHidden() and not self._hover_blocked:
            self._hover_timer.start()

    def leaveEvent(self, event: QEvent) -> None:
        if not self._contains_cursor():
            self._hover_blocked = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._update_accent()

    def closeEvent(self, event: QCloseEvent) -> None:
        # Alt+F4 only hides it. Really closing it would delete the window of
        # Windows and its blur. The app can only exit if its own closes work.
        if event.spontaneous():
            event.ignore()
            self.hide()

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = is_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # In the own look, the bar is like a block.
        fill = block if own() and not self.bar.isHidden() else background
        painter.setBrush(fill(dark, self._transparency))
        painter.setPen(outline(dark))
        line = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._is_capsule():
            # While it shrinks to the bar, already as round as the bar is.
            size = self._final_geometry().size()
            radius = min(size.width(), size.height()) / 2
        elif own() and not self._blur:
            radius = OWN_CORNER_RADIUS
        else:
            radius = CORNER_RADIUS
        painter.drawRoundedRect(line, radius, radius)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu.exec(event.globalPos())

    def wheelEvent(self, event: QWheelEvent) -> None:
        # The panel still scrolls while its content does not take the mouse.
        # Qt does not pass events that are sent like this on to parent
        # widgets, so it cannot come back here.
        if self._expanded_under is not None:
            QApplication.sendEvent(self.panel.scroll.viewport(), event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # It can still start a drag. But as a click, it would undo the first
        # one, which put the title bar or the bar under the pointer.
        self.mousePressEvent(event)
        self._repeated = True

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Dragging and resizing start from where the window ends.
        self._finish_animation()
        self._hover_timer.stop()
        self._repeated = False
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_position = event.globalPosition().toPoint()
            self._press_geometry = self.geometry()
            self._press_sizes = QSize(self._bar_size), QSize(self._panel_size)
            self._press_edges = self._edges_under(self._press_position)
            self._dragging = False
            # The press decides whether the click is left to the bar. It can
            # also be the first sign that the pointer has moved.
            self._give_mouse_to_panel_if_moved(self._press_position)
            self._press_for_bar = self._expanded_under is not None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = event.globalPosition().toPoint()
        self._give_mouse_to_panel_if_moved(position)
        # The release event can get lost, so also check the button is still down.
        left_down = event.buttons() & Qt.MouseButton.LeftButton
        if self._press_position is None or not left_down:
            if self._press_position is not None and self._press_edges:
                self._report_size()
            self._press_position = None
            self.setCursor(CURSORS[self._edges_under(position)])
            return
        offset = position - self._press_position
        if offset.manhattanLength() >= QApplication.startDragDistance():
            self._dragging = True
        if self._press_edges:
            self._resize(offset)
        elif self._dragging:
            self._collapse_to = None
            if self._peeking:
                self._drag_as_bar(offset)
            else:
                self.move(self._press_geometry.topLeft() + offset)

    def _drag_as_bar(self, offset: QPoint) -> None:
        """Collapse the temporary panel that is being dragged, at once, and
        go on as if the bar had been pressed where the panel was."""
        self._set_peeking(False)
        self._give_mouse_to_panel()
        self.bar.show()
        self.panel.hide()
        # As in toggle().
        self.update()
        # It is moved, wherever the pointer came in.
        self.setCursor(Qt.CursorShape.ArrowCursor)
        size = self._bar_size.boundedTo(self.available_area().size())
        held = self._press_position - self._press_geometry.topLeft()
        # Further right or down, the pointer would not be on the bar.
        held.setX(min(held.x(), size.width() - BAR_HOLD_INSET.width()))
        held.setY(min(held.y(), size.height() - BAR_HOLD_INSET.height()))
        self._press_geometry = QRect(self._press_position - held, size)
        # In one step, so that the bar is never shown where the panel was.
        self.setGeometry(self._press_geometry.translated(offset))

    def _resize(self, offset: QPoint) -> None:
        collapsed = self.panel.isHidden()
        # The edges are a large part of the bar, so clicking them must work.
        if collapsed and not self._dragging:
            return
        area = self.available_area()
        if self._collapse_to is None or self._collapse_to[0] != area:
            bar = resized(self._press_geometry, self._bar_size, area)
            self._collapse_to = (area, bar.topLeft())
        minimum = bar_sizes()[1] if collapsed else panel_min_size()
        old = self.size()
        self.setGeometry(
            edge_resized(
                self._press_geometry,
                self._press_edges,
                offset,
                minimum.boundedTo(area.size()),
                area,
            )
        )
        # A side that did not change can be limited by the screen, or larger
        # to cover the bar, so only keep what really changed.
        size = self._bar_size if collapsed else self._panel_size
        if self.width() != old.width():
            size.setWidth(self.width())
        if self.height() != old.height():
            size.setHeight(self.height())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press_position is None:
            return
        pressed, self._press_position = self._press_position, None
        if self._press_edges:
            self._report_size()
        if self._press_edges and not self.panel.isHidden():
            return
        if self._dragging:
            if not self._press_edges:
                area = self.available_area()
                self.move(snapped(self.geometry(), area).topLeft())
            self._block_hover_until_outside()
        elif not self._repeated:
            self._click(pressed)

    def _report_size(self) -> None:
        """Report a size that dragging an edge changed."""
        bar, panel = self._press_sizes
        if self.panel.isHidden():
            if self._bar_size != bar:
                self._chosen_bar = QSize(self._bar_size)
                self.bar_size_chosen.emit(QSize(self._bar_size))
        elif self._panel_size != panel:
            self._chosen_panel = QSize(self._panel_size)
            self.panel_size_chosen.emit(QSize(self._panel_size))

    def _contains_cursor(self) -> bool:
        return self._final_geometry().contains(self.cursor_position())

    def _in_use(self) -> bool:
        # mouseButtons() also covers presses on widgets inside the window.
        return (
            self._press_position is not None
            or QApplication.mouseButtons() != Qt.MouseButton.NoButton
            or self.menu.isVisible()
            or self._kept_expanded
        )

    def _click(self, position: QPoint) -> None:
        """Handle a click at this position on the screen, which no widget
        inside took and which was not on an edge of the panel."""
        if self.panel.isHidden():
            # Unlike after hovering, it stays expanded.
            self.toggle()
            self._leave_mouse_to_bar()
            self._repeat_timer.start(QApplication.doubleClickInterval())
        elif self._press_for_bar:
            # Still a click on the bar. After hovering, it keeps the panel
            # expanded, like a click on the bar does, and so the next one can
            # be its second one too. After a click on the bar, it is a second
            # one, which does not count.
            if self._peeking:
                self._set_peeking(False)
                self._repeat_timer.start(QApplication.doubleClickInterval())
        elif self.panel.header.geometry().contains(self.panel.mapFromGlobal(position)):
            self._pin_or_collapse()

    def _pin_or_collapse(self) -> None:
        """Handle a click on the title bar, or on its pin button."""
        if self._peeking:
            # It stays expanded when the pointer leaves, and the next click
            # is one on the panel.
            self._set_peeking(False)
            self._give_mouse_to_panel()
        else:
            self.toggle()

    def _set_peeking(self, peeking: bool) -> None:
        self._peeking = peeking
        self.panel.set_pinned(not peeking)

    def _peek(self) -> None:
        # The pointer may have left while the hover timer was running. The bar
        # is also not visible if the whole window is hidden.
        if self.bar.isVisible() and self._contains_cursor() and not self._in_use():
            if self._edges_under(self.cursor_position()):
                # Wait until it moves away from the edge.
                self._hover_timer.start()
                return
            self.toggle()
            self._set_peeking(True)
            self._checks_outside = 0
            # This also starts to check the pointer, which shows when it leaves.
            self._leave_mouse_to_bar()

    def _block_hover_until_outside(self) -> None:
        self._hover_blocked = self.panel.isHidden() and self._contains_cursor()
        if self._hover_blocked:
            # Also not for an enter event that came during the drag.
            self._hover_timer.stop()
            self.pointer_timer.start()

    def _leave_mouse_to_bar(self) -> None:
        """Count a click as one on the bar, which has just expanded under
        the pointer, until the pointer moves."""
        self._expanded_under = self.cursor_position()
        self.panel.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # The window gets the mouse moves now, but they can be missing, for
        # example while a menu is open.
        self.pointer_timer.start()

    def _give_mouse_to_panel(self) -> None:
        """Let the content of the panel take the mouse again, if it did not."""
        self._expanded_under = None
        self._repeat_timer.stop()
        transparent = Qt.WidgetAttribute.WA_TransparentForMouseEvents
        self.panel.setAttribute(transparent, False)

    def _give_mouse_to_panel_if_moved(self, position: QPoint) -> None:
        """Stop leaving clicks to the bar if the pointer, which is here on
        the screen, has moved as far from where it was as it takes to drag."""
        if self._expanded_under is None:
            return
        offset = position - self._expanded_under
        if offset.manhattanLength() >= QApplication.startDragDistance():
            self._give_mouse_to_panel()

    def _check_pointer(self) -> None:
        self._give_mouse_to_panel_if_moved(self.cursor_position())
        inside = self._contains_cursor()
        if not inside:
            self._hover_blocked = False
        if self._peeking:
            outside = not inside and not self._in_use()
            self._checks_outside = self._checks_outside + 1 if outside else 0
            if self._checks_outside == 2:
                self.toggle()
        left_to_bar = self._expanded_under is not None
        if not (self._peeking or self._hover_blocked or left_to_bar):
            self.pointer_timer.stop()

    def _is_capsule(self) -> bool:
        """Whether its shorter sides are half circles: the bar of the own
        look. Not while it blurs, because Windows rounds what it blurs itself,
        and only like its own windows."""
        return own() and not self._blur and not self.bar.isHidden()

    def _edges_under(self, position: QPoint) -> Qt.Edge:
        geometry = self._final_geometry()
        find = capsule_edges_at if self._is_capsule() else edges_at
        return find(position - geometry.topLeft(), geometry.size())

    def _show_menu_below_button(self) -> None:
        button = self.panel.menu_button
        top = button.mapToGlobal(QPoint()).y()
        self.menu.exec(button.mapToGlobal(button.rect().bottomLeft()), above=top)

    def _update_accent(self) -> None:
        self.panel.set_accent(accent())
        self.bar.set_accent(accent())
