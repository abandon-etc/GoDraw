"""Manual timer (F8), independent of the interface and of how time is saved."""

import ctypes
import time
from collections.abc import Callable, Iterable
from ctypes import wintypes
from enum import Enum, auto
from typing import NamedTuple

# How far the system time may drift from the awake time before the running
# segment is split.
MAX_DRIFT_MS = 1000

# How long a reset can be undone, without sleep.
UNDO_MS = 8000

# How long more choices can follow the first one, without sleep. Selecting both
# a category and a step takes two clicks.
CHOICE_MS = 10_000

type Label = tuple[str, ...]
# The start and end, followed by the label.
type Segment = tuple[int, int, *tuple[str, ...]]
type Segments = tuple[Segment, ...]

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.QueryUnbiasedInterruptTime.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
_kernel32.QueryUnbiasedInterruptTime.restype = wintypes.BOOL


class Moment(NamedTuple):
    """One point in time on two clocks, both in milliseconds."""

    wall: int  # System time since the epoch. Can be changed at any time.
    awake: int  # Since startup, without sleep. Never changed. Unlike this,
    # time.monotonic() keeps counting during sleep on Windows.


def system_clock() -> Moment:
    awake = ctypes.c_ulonglong()
    if not _kernel32.QueryUnbiasedInterruptTime(ctypes.byref(awake)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Moment(time.time_ns() // 1_000_000, awake.value // 10_000)


class State(Enum):
    IDLE = auto()
    RUNNING = auto()
    PAUSED = auto()
    SAVING = auto()


class SavingError(RuntimeError):
    """The timer cannot be used while its time is being saved."""


class Timer:
    """Measures time as segments of system time, separated by pauses.

    The length of a segment only depends on the awake clock, so it leaves out
    sleep and ignores changes to the system time. The system time only decides
    when a segment starts, and so which day it belongs to.

    Sleep and changes to the system time both make the two clocks disagree.
    The running segment then ends at the last update, and a new one starts
    that fits the current system time. It is unknown how much of the time
    since the last update came before the change, so all of it goes into the
    new segment. This never changes the total, but can move up to that much
    time to another day. Call update() about once a second to keep it short.

    Every segment has the label that was set at that time, for example what
    was drawn. Changing it while the timer is running starts a new segment.
    Only choose_label() can affect earlier time. finish() and reset() change it
    back to no_label, and undo_reset() restores it. It is not restored after a
    restart.

    If the clock cannot be read, methods raise its exception and change
    nothing.

    While finish() is saving, the state is SAVING and the time stands still.
    All methods that could change it, except update(), then raise SavingError
    and change nothing, so no time can be lost or saved twice. Disable their
    buttons meanwhile.

    To continue after a restart, save snapshot() regularly and pass the last
    one to the new timer, which is then paused. The awake clock is not saved,
    because it starts again with the computer.

    Only use a timer from one thread.
    """

    def __init__(
        self,
        clock: Callable[[], Moment] = system_clock,
        segments: Iterable[Segment] = (),
        no_label: Label = (),
    ):
        self._clock = clock
        self._segments = list(segments)
        self._no_label = self._label = no_label
        # The awake time until which choices belong to the first one.
        self._choice_until = 0
        # Start of the running segment, and the awake time of the last update.
        self._start: Moment | None = None
        self._updated_at = 0
        self._saving = False
        # What the last reset removed, and the awake time when undo expires.
        # Only kept while there is no new time.
        self._reset_segments: list[Segment] = []
        self._reset_label = no_label
        self._undo_until = 0

    @property
    def state(self) -> State:
        if self._saving:
            return State.SAVING
        if self._start:
            return State.RUNNING
        return State.PAUSED if self._segments else State.IDLE

    @property
    def segments(self) -> Segments:
        """The finished segments, without the one that is still running."""
        return tuple(self._segments)

    @property
    def label(self) -> Label:
        return self._label

    def set_label(self, label: Label) -> None:
        """Set the label from now on. Never changes earlier time."""
        self._check_not_saving()
        if self._start and label != self._label:
            now = self._clock()
            self._update(now)
            self._end_segment(now.awake)
            self._start = now
        self._label = label
        self._choice_until = 0

    def choose_label(self, label: Label) -> None:
        """Like set_label(), but the first choice is also used for earlier time.

        It is the first one if there already is time, but none of it has a
        label. For CHOICE_MS after that, other choices replace it. They can
        also remove the label again.
        """
        self._check_not_saving()
        segments = self.snapshot()
        if segments:
            now = self._clock().awake
            if all(segment[2:] == self._no_label for segment in segments):
                self._choice_until = now + CHOICE_MS
            if now < self._choice_until:
                # The running segment also gets it, because it has not ended.
                self._segments = [
                    (start, end, *label) for start, end, *_ in self._segments
                ]
                self._label = label
                return
        self.set_label(label)

    def snapshot(self) -> Segments:
        """Update, and return the segments as if the timer were paused now."""
        if not self._start:
            return self.segments
        now = self._clock()
        self._update(now)
        return self.segments + self._running_segment(now.awake)

    def elapsed_ms(self) -> int:
        elapsed = sum(end - start for start, end, *_ in self._segments)
        if self._start:
            elapsed += self._clock().awake - self._start.awake
        return elapsed

    def start(self) -> None:
        self._check_not_saving()
        if not self._start:
            self._start = self._clock()
            self._updated_at = self._start.awake
            self._reset_segments = []

    def pause(self) -> None:
        self._check_not_saving()
        if self._start:
            self._pause(self._clock())

    def update(self) -> None:
        if self._start:
            self._update(self._clock())

    def finish(self, save: Callable[[Segments], object]) -> bool:
        """Pause, save the time, and only then reset the timer.

        Returns whether there was any time to save. If save raises an
        exception, it is passed on, and the timer is paused and keeps its time.
        """
        self.pause()  # Also makes sure that nothing is being saved already.
        if not self._segments:
            return False
        self._saving = True
        try:
            save(self.segments)
            self._segments.clear()
            self._label = self._no_label
        finally:
            self._saving = False
        return True

    def reset(self) -> bool:
        """Stop and remove all time. Returns whether there was any.

        If there was, undo_reset() can restore it for UNDO_MS, or until the
        timer is started. Sleep and changes to the system time do not count
        towards UNDO_MS. Resetting without any time does not affect undo.
        """
        self._check_not_saving()
        now = self._clock()
        if self._start:
            self._pause(now)
        label, self._label = self._label, self._no_label
        # Otherwise, it could continue after undo. New time has a new first one.
        self._choice_until = 0
        if not self._segments:
            return False
        self._reset_segments, self._segments = self._segments, []
        self._reset_label = label
        self._undo_until = now.awake + UNDO_MS
        return True

    def can_undo_reset(self) -> bool:
        return bool(self._reset_segments) and self._clock().awake < self._undo_until

    def undo_reset(self) -> bool:
        """Restore what the last reset removed, and leave the timer paused.

        Returns whether that was still possible. If not, nothing changes.
        """
        self._check_not_saving()
        if not self.can_undo_reset():
            return False
        self._segments, self._reset_segments = self._reset_segments, []
        self._label = self._reset_label
        return True

    def _check_not_saving(self) -> None:
        if self._saving:
            raise SavingError("the time is being saved")

    def _pause(self, now: Moment) -> None:
        self._update(now)
        self._end_segment(now.awake)
        self._start = None

    def _update(self, now: Moment) -> None:
        expected_wall = self._start.wall + now.awake - self._start.awake
        if abs(now.wall - expected_wall) >= MAX_DRIFT_MS:
            self._end_segment(self._updated_at)
            since_update = now.awake - self._updated_at
            self._start = Moment(now.wall - since_update, self._updated_at)
        self._updated_at = now.awake

    def _end_segment(self, awake: int) -> None:
        self._segments += self._running_segment(awake)

    def _running_segment(self, awake: int) -> Segments:
        """The running segment until then, or nothing if it has no time."""
        start = self._start
        if awake <= start.awake:
            return ()
        return ((start.wall, start.wall + awake - start.awake, *self._label),)
