import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QSettings,
    QSize,
    QTimer,
    Signal,
)

from godraw.days import START_HOURS
from godraw.options import Options, dump_options, load_options
from godraw.programs import DEFAULT_PROGRAMS, dump_programs, load_programs
from godraw.sections import Sections, dump_sections, load_sections
from godraw.session import DEFAULT_BREAK_MINUTES, DEFAULT_REMIND_MINUTES
from godraw.strings import LANGUAGES
from godraw.texts import Texts, dump_texts, load_texts

# The looks that the user can choose from: that of Windows 11, and the
# own one of GoDraw.
STYLES = ("windows", "godraw")
# The look of an app that was never told which one to use.
DEFAULT_STYLE = STYLES[1]

DEFAULT_TRANSPARENCY = 75
DEFAULT_IDLE_SECONDS = 120
IDLE_SECONDS = range(5, 1801)
BREAK_MINUTES = range(1, 121)
REMIND_MINUTES = range(1, 61)
# Of the title of the reminder, in characters.
MAX_TITLE = 20
# Qt makes no window larger.
SIZES = range(1, 16_777_216)


def clean_title(title: str) -> str:
    """Return a title as one line that is short enough."""
    return " ".join(title.split())[:MAX_TITLE].rstrip()


class Settings(QObject):
    """Settings in a file. Invalid values in it are replaced by the defaults."""

    changed = Signal()

    def __init__(self, path: Path):
        super().__init__()
        # Whether automatic timing, or its programs, could be different
        # after a restart.
        self.unsaved = False
        self._retry = QTimer(self, interval=1000, singleShot=True)
        self._retry.timeout.connect(self.save)
        self._path = path
        self._file = QSettings(str(path), QSettings.Format.IniFormat)
        # GoDraw only creates it to save a setting. So without any, it is
        # damaged, or cannot be opened now. Qt only notices other damage, and
        # changes the status, when it reads the settings.
        self._unreadable = path.exists() and (
            not self._file.allKeys()
            or self._file.status() != QSettings.Status.NoError
        )
        # Not read from QSettings every time, because it can read the file again
        # at any time. None if they are unknown, but could still be in the file.
        self._programs = (
            DEFAULT_PROGRAMS if self._is_new() else self._read_programs()
        )

    @property
    def readable(self) -> bool:
        """Whether the settings are those of the file. If it could not be
        read, they are not until one is changed, which reads it again."""
        return not self._unreadable

    @property
    def transparency(self) -> int:
        """From 0 (opaque) to 100 (as transparent as readable text allows)."""
        return min(max(self._int("transparency", DEFAULT_TRANSPARENCY), 0), 100)

    @transparency.setter
    def transparency(self, value: int) -> None:
        self._set("transparency", value)

    @property
    def blur(self) -> bool:
        # The file contains text, and unsaved changes are still a bool.
        return str(self._file.value("blur", False)).lower() == "true"

    @blur.setter
    def blur(self, value: bool) -> None:
        self._set("blur", value)

    @property
    def hover_expand(self) -> bool:
        """Whether hovering the bar expands it. Clicking it always does."""
        return str(self._file.value("hover_expand", True)).lower() != "false"

    @hover_expand.setter
    def hover_expand(self, value: bool) -> None:
        self._set("hover_expand", value)

    @property
    def top_when_drawing(self) -> bool:
        """Whether the floating window is only above all others while a
        program to draw with, or GoDraw itself, is in front."""
        return str(self._file.value("top_when_drawing", False)).lower() == "true"

    @top_when_drawing.setter
    def top_when_drawing(self, value: bool) -> None:
        self._set("top_when_drawing", value)

    @property
    def style(self) -> str:
        """The look that the user chose, or the own look of GoDraw."""
        value = self._file.value("style", DEFAULT_STYLE)
        return value if value in STYLES else DEFAULT_STYLE

    @style.setter
    def style(self, value: str) -> None:
        self._set("style", value)

    @property
    def handwriting(self) -> bool:
        """Whether the own look of GoDraw writes in its handwriting. Else, in
        the fonts of the look of Windows."""
        return str(self._file.value("handwriting", True)).lower() != "false"

    @handwriting.setter
    def handwriting(self, value: bool) -> None:
        self._set("handwriting", value)

    @property
    def language(self) -> str:
        """The language that the user chose, or nothing for that of Windows."""
        return self._language("language")

    @language.setter
    def language(self, value: str) -> None:
        self._set("language", value)

    @property
    def shown_language(self) -> str:
        """The language that the texts were last in, or nothing if this is
        not known. The options that are not the user's own had their names
        in it."""
        return self._language("shown_language")

    @shown_language.setter
    def shown_language(self, value: str) -> None:
        self._set("shown_language", value)

    @property
    def options(self) -> Options:
        return load_options(self._file.value("options"))

    @options.setter
    def options(self, value: Options) -> None:
        self._set("options", dump_options(value))

    @property
    def texts(self) -> Texts:
        """What the user wrote for the states of the timing."""
        return load_texts(self._file.value("texts"))

    @texts.setter
    def texts(self, value: Texts) -> None:
        self._set("texts", dump_texts(value))

    @property
    def sections(self) -> Sections:
        """The order of the parts of the panel, and which are hidden."""
        return load_sections(self._file.value("sections"))

    @sections.setter
    def sections(self, value: Sections) -> None:
        self._set("sections", dump_sections(value))

    @property
    def manual_timing(self) -> bool:
        return str(self._file.value("manual_timing", True)).lower() != "false"

    @manual_timing.setter
    def manual_timing(self, value: bool) -> None:
        self._set("manual_timing", value)

    @property
    def automatic_timing(self) -> bool:
        """On by default, but not if the user may have turned it off."""
        value = self._file.value("automatic_timing", self._is_new())
        return str(value).lower() == "true"

    @automatic_timing.setter
    def automatic_timing(self, value: bool) -> None:
        self._set("automatic_timing", value)
        # Already used, even if this takes long.
        self.save()

    @property
    def programs(self) -> tuple[str, ...]:
        """The file names of the programs for drawing.

        There are some by default, but not if the user may have removed them.
        """
        return self._programs or ()

    @programs.setter
    def programs(self, value: tuple[str, ...]) -> None:
        text = dump_programs(value)
        self._keep_automatic_timing()
        self._programs = tuple(value)
        self._file.setValue("programs", text)
        self.changed.emit()
        # Already used, even if this takes long.
        self.save()

    def known_programs(self) -> tuple[str, ...] | None:
        """Return the programs, after reading them again if they are unknown.

        None if the file cannot be read now. Then programs that are added
        would replace those in it.
        """
        if self._programs is None:
            self._file.sync()
            self._programs = self._read_programs()
        if self._programs is None:
            # Its status() keeps old errors, and the file may have been in use
            # only while Qt read it.
            try:
                (text,) = self._read_copy("programs")
            except FileNotFoundError:
                # Then none are in it, because it was deleted.
                text = None
            except OSError:
                return None
            # If they are missing, it was damaged.
            self._programs = () if text is None else load_programs(text)
        return self._programs

    @property
    def idle_seconds(self) -> int:
        """How long drawing continues after the last input."""
        value = self._int("idle_seconds", None)
        if value is None:
            # Older versions saved it in minutes, which they still read.
            value = self._int("idle_minutes", 0) * 60
        return value if value in IDLE_SECONDS else DEFAULT_IDLE_SECONDS

    @idle_seconds.setter
    def idle_seconds(self, value: int) -> None:
        self._set("idle_seconds", value)

    @property
    def day_start(self) -> int:
        """The hour at which each day begins, see days. Midnight by default."""
        value = self._int("day_start", 0)
        return value if value in START_HOURS else 0

    @day_start.setter
    def day_start(self, value: int) -> None:
        self._set("day_start", value)

    @property
    def break_minutes(self) -> int:
        """After a longer break, drawing is a new session."""
        value = self._int("break_minutes", DEFAULT_BREAK_MINUTES)
        return value if value in BREAK_MINUTES else DEFAULT_BREAK_MINUTES

    @break_minutes.setter
    def break_minutes(self, value: int) -> None:
        self._set("break_minutes", value)

    @property
    def manual_follows(self) -> bool:
        """Whether manual timing stops and continues with the drawing."""
        return str(self._file.value("manual_follows", False)).lower() == "true"

    @manual_follows.setter
    def manual_follows(self, value: bool) -> None:
        self._set("manual_follows", value)

    @property
    def focus_mode(self) -> bool:
        """Whether to remind the user who has not been drawing for a while."""
        return str(self._file.value("focus_mode", False)).lower() == "true"

    @focus_mode.setter
    def focus_mode(self, value: bool) -> None:
        self._set("focus_mode", value)

    @property
    def remind_minutes(self) -> int:
        """After how long without drawing."""
        value = self._int("remind_minutes", DEFAULT_REMIND_MINUTES)
        return value if value in REMIND_MINUTES else DEFAULT_REMIND_MINUTES

    @remind_minutes.setter
    def remind_minutes(self, value: int) -> None:
        self._set("remind_minutes", value)

    @property
    def remind_title(self) -> str:
        """The title of the reminder, or nothing for its own title."""
        value = self._file.value("remind_title", "")
        # A list is not text.
        return clean_title(value) if isinstance(value, str) else ""

    @remind_title.setter
    def remind_title(self, value: str) -> None:
        self._set("remind_title", clean_title(value))

    @property
    def remind_centered(self) -> bool:
        """Whether the reminder is in the middle of the screen, not in its
        lower right corner."""
        return str(self._file.value("remind_centered", False)).lower() == "true"

    @remind_centered.setter
    def remind_centered(self, value: bool) -> None:
        self._set("remind_centered", value)

    @property
    def backup_folder(self) -> Path | None:
        """Where the copies of the records are kept, or None for the folder
        that GoDraw chooses."""
        value = self._file.value("backup_folder", "")
        # A list is not text. And only a whole path is the same folder,
        # wherever GoDraw is started.
        if isinstance(value, str) and Path(value).is_absolute():
            return Path(value)
        return None

    @backup_folder.setter
    def backup_folder(self, value: Path | None) -> None:
        self._set("backup_folder", str(value) if value else "")

    @property
    def backup_warned(self) -> str:
        """The day when the user was last told that a copy failed, or
        nothing."""
        value = self._file.value("backup_warned", "")
        # A list is not text.
        return value if isinstance(value, str) else ""

    @backup_warned.setter
    def backup_warned(self, value: str) -> None:
        self._set("backup_warned", value)

    @property
    def update_check(self) -> bool:
        """Whether GoDraw looks for a newer release by itself (F26). It
        does unless the user turned that off."""
        return str(self._file.value("update_check", True)).lower() != "false"

    @update_check.setter
    def update_check(self, value: bool) -> None:
        self._set("update_check", value)

    @property
    def update_notified(self) -> str:
        """The newer version that the user was last told about, or
        nothing."""
        value = self._file.value("update_notified", "")
        # A list is not text.
        return value if isinstance(value, str) else ""

    @update_notified.setter
    def update_notified(self, value: str) -> None:
        self._set("update_notified", value)

    @property
    def bar_size(self) -> QSize | None:
        """The size the bar was given, or None if it has its default size."""
        return self._size("bar")

    @bar_size.setter
    def bar_size(self, value: QSize) -> None:
        self._store_size("bar", value)

    @property
    def panel_size(self) -> QSize | None:
        """The same for the panel."""
        return self._size("panel")

    @panel_size.setter
    def panel_size(self, value: QSize) -> None:
        self._store_size("panel", value)

    @property
    def main_size(self) -> QSize | None:
        """The same for the main window."""
        return self._size("main")

    @main_size.setter
    def main_size(self, value: QSize) -> None:
        self._store_size("main", value)

    @property
    def bar_position(self) -> QPoint | None:
        """Where the bar was left, or None if it was never saved."""
        x, y = self._int("bar_x", None), self._int("bar_y", None)
        if x is None or y is None or max(abs(x), abs(y)) >= SIZES.stop:
            return None
        return QPoint(x, y)

    @bar_position.setter
    def bar_position(self, value: QPoint) -> None:
        # Not reported as a change, like the sizes.
        self._keep_automatic_timing()
        self._file.setValue("bar_x", value.x())
        self._file.setValue("bar_y", value.y())

    def save(self) -> None:
        """Save now. Until it worked, try again every second.

        This is only checked for automatic timing and its programs.
        """
        before = self._all(), self.unsaved
        self._keep_automatic_timing()
        # This makes QSettings save now. With sync(), it would still read the
        # file again later, without a change to save, and could forget it.
        QCoreApplication.sendPostedEvents(self._file, QEvent.Type.UpdateRequest.value)
        self.unsaved = not self._is_saved()
        self._retry.start() if self.unsaved else self._retry.stop()
        if (self._all(), self.unsaved) != before:
            self.changed.emit()

    def close(self) -> None:
        """Try a last time, if something is not saved yet."""
        if self.unsaved:
            self.save()
        self._retry.stop()

    def _is_new(self) -> bool:
        """Return whether the defaults for automatic timing can be used.

        It and its programs are saved together, unless these are unknown. So if
        only one is missing, the user may have changed it in a damaged file.
        """
        return not (
            self._unreadable
            or self._file.contains("automatic_timing")
            or self._file.contains("programs")
        )

    def _read_programs(self) -> tuple[str, ...] | None:
        if self._file.contains("programs"):
            return load_programs(self._file.value("programs"))
        return None

    def _is_saved(self) -> bool:
        try:
            automatic, programs = self._read_copy("automatic_timing", "programs")
        except OSError:
            return False
        return (
            automatic == str(self.automatic_timing).lower()
            and load_programs(programs) == self.programs
        )

    def _read_copy(self, *names: str) -> list[object]:
        """Return these values as they are in the file now, or None if missing.

        Raises OSError if it cannot be read. Its status() keeps old errors, and
        other QSettings with the same path would share changes that are not
        saved. So this reads a copy of the file.
        """
        with TemporaryDirectory(
            dir=self._path.parent, ignore_cleanup_errors=True
        ) as folder:
            copy = shutil.copyfile(self._path, Path(folder, "settings.ini"))
            file = QSettings(str(copy), QSettings.Format.IniFormat)
            return [file.value(name) for name in names]

    def _language(self, name: str) -> str:
        value = self._file.value(name, "")
        return value if value in LANGUAGES else ""

    def _int(self, name: str, default: int | None) -> int | None:
        try:
            return int(self._file.value(name, default))
        except (TypeError, ValueError, OverflowError):
            return default

    def _set(self, name: str, value: object) -> None:
        self._keep_automatic_timing()
        # QSettings writes the file soon after every change, when the event
        # loop runs again.
        self._file.setValue(name, value)
        self.changed.emit()

    def _size(self, name: str) -> QSize | None:
        width = self._int(f"{name}_width", 0)
        height = self._int(f"{name}_height", 0)
        return QSize(width, height) if width in SIZES and height in SIZES else None

    def _store_size(self, name: str, value: QSize) -> None:
        # Not reported as a change, because it comes from the window, and
        # nothing else uses it.
        before = self._all()
        self._keep_automatic_timing()
        differs = self._all() != before
        self._file.setValue(f"{name}_width", value.width())
        self._file.setValue(f"{name}_height", value.height())
        if differs:
            # The file had other settings, which are used now.
            self.changed.emit()

    def _all(self) -> list[object]:
        """Return every setting, as the others would read it now."""
        members = vars(Settings).items()
        values = [getattr(self, name) for name, member in members if isinstance(member, property)]
        # The categories are shown in their order, which a dict does not compare.
        return [*values, [*self.options.categories]]

    def _keep_automatic_timing(self) -> None:
        # Qt reads the file again before it saves, and forgets what is missing in
        # it now. So that automatic timing never turns itself on, and removed
        # programs never come back, always save these too. They stay off or
        # removed if they are here or in the file.
        automatic = self._unreadable or self.automatic_timing
        self._file.sync()
        # This is first, because its default depends on whether there are any
        # programs.
        self._file.setValue("automatic_timing", automatic and self.automatic_timing)
        saved = self._read_programs()
        if self._programs is None:
            self._programs = saved
        elif saved is not None:
            # Windows ignores the case.
            names = {name.lower() for name in saved}
            self._programs = tuple(
                name for name in self._programs if name.lower() in names
            )
        if self._programs is not None:
            self._file.setValue("programs", dump_programs(self._programs))
        self._unreadable = False
