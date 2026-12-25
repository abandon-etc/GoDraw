"""Manual (F8) and automatic (F1) timing that survive exits and crashes."""

import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from godraw.backup import back_up
from godraw.breakdown import Part, Span, breakdown, days_of
from godraw.days import day_of, day_start
from godraw.export import Kind, export
from godraw.heatmap import Day, days_of_year, heat
from godraw.records import (
    DamagedUnfinishedError,
    Record,
    RecordStore,
    Source,
    UnfinishedConflictError,
    new_session_id,
)
from godraw.timer import UNDO_MS, Label, Segments, State, Timer, system_clock
from godraw.totals import Totals, WeekTimes

# Save the running time every this many ticks, so about every 10 seconds.
SAVE_EVERY = 10
SAVE_ERRORS = OSError, sqlite3.Error, UnfinishedConflictError
# If there is more system time between two ticks, for example because of
# sleep, it is unknown whether the user was drawing.
MAX_DELAY_MS = 10_000
# After a longer break, also in system time, drawing is a new session.
DEFAULT_BREAK_MINUTES = 5
# After this long without drawing, the focus mode reminds the user.
DEFAULT_REMIND_MINUTES = 5
# How many automatic sessions can wait to be saved. More would need more memory,
# and an exit may not have enough time to try all of them.
MAX_UNSAVED = 10
# Before an exit, do not try more sessions once errors took this much time. If
# another program uses the file, each can take 1.5 seconds, and Windows may end
# the app if a shutdown has to wait for 5 seconds.
MAX_ERROR_SECONDS = 1
# The states of manual time that can follow the drawing.
FOLLOWING = State.RUNNING, State.PAUSED


class UnsavedSessionError(RuntimeError):
    """The session of a record can still be saved, which would replace it."""


class Session:
    """A timer whose unfinished time is kept in the store.

    It continues the time that was left there, paused. All changes are saved at
    once, and running time with every SAVE_EVERY ticks. A crash loses at most
    the time since the last save, or all time if it was restored by undo and
    not saved since. If saving fails, the timer is not affected: save_error is
    set, and every tick tries again with the latest time, until it works and
    save_error is None again.

    If finish() reports an error although the record was saved, finishing the
    same time again replaces it. If the time is reset instead, the record
    stays, because the user may want to keep it.

    While the timer is not running, drawing is recorded automatically with the
    same label. So the same time is never recorded twice. If it fails to find
    out whether there is drawing, there is none. Both kinds of timing can be
    turned off with set_timing().

    Manual timing can follow the drawing, see set_following(). Then it stops
    by itself while there is none, so the time until the check that found
    none counts, like automatic time. And all manual time that is paused
    continues by itself with drawing, also what the user paused, and what was
    left from before. So while there is such time, nothing is recorded
    automatically. A long break does not end it. Only time that was finished
    or reset does not start again.

    The reminder gets both kinds of timing as drawing. It only works while
    automatic timing is on, because nothing is checked otherwise.
    """

    def __init__(
        self,
        store: RecordStore,
        clock=system_clock,
        is_drawing: Callable[[], bool] = lambda: False,
    ):
        self._store = store
        self._clock = clock
        self._is_drawing = is_drawing
        # Only changed by set_timing().
        self.manual = self.automatic = True
        # Only changed by set_following().
        self.following = False
        self._times = WeekTimes(store, clock)
        self.auto = AutoRecorder(store, clock, self._times.set_session)
        self.reminder = Reminder(clock)
        # Whether it is wanted. Only changed by set_reminder().
        self._remind = False
        self.save_error: Exception | None = None
        # Why the last copy of the records could not be made, see back_up().
        self.backup_error: Exception | None = None
        # The day of the copy that the last try made or found, if it worked.
        self.backup_day: date | None = None
        self.damaged: DamagedUnfinishedError | None = None
        unfinished = None
        try:
            unfinished = store.load_unfinished()
        except DamagedUnfinishedError as error:
            self.damaged = error
        # Only changes when starting from zero, see start().
        self._session_id, segments = unfinished or (new_session_id(), ())
        self.timer = Timer(clock, segments, no_label=("", ""))
        # What the file contains, or None if this is unknown after an error.
        self._saved: Segments | None = segments
        self._ticks = 0

    def tick(self) -> None:
        """Update both timers, and save if needed. Call this about once a second."""
        self._ticks += 1
        if not self.manual and self.timer.state == State.RUNNING:
            # This failed when it was turned off.
            self.timer.pause()
        # First, so that the file is written only once.
        drawing = self._check()
        if self._follows():
            if drawing:
                if self.timer.state == State.PAUSED:
                    # Like the user would. It has no new time to save yet.
                    self._start()
            elif self.timer.snapshot():
                # Not before it has any time: without it, it would not be
                # paused, and would never continue.
                self.timer.pause()
        running = self.timer.state == State.RUNNING
        if running and self._ticks < SAVE_EVERY and not self.save_error:
            self.timer.update()
        else:
            self.save()
        # It could have changed during the check.
        self.auto.tick(drawing and self._can_record(), self.timer.label)
        self.reminder.tick(drawing or self.timer.state == State.RUNNING)

    def _check(self) -> bool:
        """Return whether there is drawing now, if a timer needs to know.

        Otherwise, nothing is checked, and there is none.
        """
        if not (self._can_record() or self._follows()):
            return False
        try:
            return self._is_drawing()
        except Exception:
            # This is not shown or saved anywhere, because it could contain
            # the name of the program in front.
            return False

    def _can_record(self) -> bool:
        return self.automatic and self.timer.state != State.RUNNING

    def _follows(self) -> bool:
        """Return whether manual time depends on drawing now: there is some
        that is not being saved."""
        state = self.timer.state
        return self.following and self.manual and state in FOLLOWING

    @property
    def changes(self) -> int:
        """A number that is different after the records could have changed."""
        return self._store.changes

    def load_records(self, limit: int) -> list[Record]:
        """Return this many of the saved records, with the latest first."""
        return self._store.load_records(limit)

    def today(self) -> date:
        """Return the day of the clock, see day_of()."""
        return day_of(self._clock().wall)

    def calendar_day(self) -> date:
        """Return the date of the clock, whenever the days begin. Copies and
        exports are named after it."""
        return datetime.fromtimestamp(self._clock().wall / 1000).date()

    def load_sums(self, span: Span) -> dict[tuple[str, str], int]:
        """Return the saved time of each category and step on these days,
        see RecordStore.load_sums(). Today is the day of the clock."""
        return self._store.load_sums(days_of(span, self.today()))

    def load_day_parts(self, day: date) -> list[Part]:
        """Return the saved time of each category and step of a day, the
        longest first, see breakdown()."""
        return breakdown(self._store.load_sums((day.isoformat(), day.isoformat())))

    def load_heat(self) -> list[list[Day]]:
        """Return the saved time of each day of the last year until the day
        of the clock, in weeks, see heat()."""
        today = self.today()
        return heat(self._store.load_day_times(*days_of_year(today)), today)

    def export(self, folder: Path, kind: Kind) -> Path:
        """Write everything that is saved now into a new file in the folder,
        named after the date of the clock, and return it, see export()."""
        return export(self._store, folder, kind, self.calendar_day())

    def back_up(self, settings: Path, folder: Path) -> None:
        """Copy the records and the file of the settings into the folder, if
        it has no copy for the date of the clock yet, see back_up().

        Never raises what copying can raise: backup_error then says why it
        failed, and nothing else is affected. Otherwise, backup_day is the
        day of the copy that the folder now has.
        """
        try:
            day = self.calendar_day()
            back_up(self._store, settings, folder, day)
            self.backup_error, self.backup_day = None, day
        except (OSError, sqlite3.Error) as error:
            self.backup_error, self.backup_day = error, None

    def change_record(self, record: Record, category: str, step: str) -> None:
        """Save another category and step for a record, see RecordStore.

        If it is of the automatic session that is going on, that is finished
        first, and nothing is selected any more, like when the user finishes
        it. So no later time is saved with what the record was.

        Raises UnsavedSessionError, and changes no record, while its session
        can still be saved again: automatic time that could not be saved or
        finished, and manual time that the timer still has or can restore.
        """
        self._finish_session_of(record)
        self._store.change_record(record, category, step)

    def delete_record(self, record: Record) -> None:
        """Remove a saved record, see RecordStore. Its session is finished
        first, or UnsavedSessionError raised, like for change_record().
        Afterwards, the totals no longer have its time."""
        self._finish_session_of(record)
        # Before, because even after an error, the file could have changed.
        self._times.forget(record.session_id)
        self._store.delete_record(record)

    def change_records(
        self, records: list[Record], category: str | None, step: str | None
    ) -> None:
        """Save another category and step for saved records, see RecordStore.
        None keeps each record's own. Their sessions are finished first like
        for change_record(), and if one of them raises UnsavedSessionError,
        no record changes."""
        for record in records:
            self._finish_session_of(record)
        self._store.change_records(records, category, step)

    def delete_records(self, records: list[Record]) -> None:
        """Remove saved records, see RecordStore. Their sessions are finished
        first, or UnsavedSessionError raised, like for change_records().
        Afterwards, the totals no longer have their time."""
        for record in records:
            self._finish_session_of(record)
        # Before, because even after an error, the file could have changed.
        for session_id in {record.session_id for record in records}:
            self._times.forget(session_id)
        self._store.delete_records(records)

    def edit_record(
        self,
        record: Record,
        category: str,
        step: str,
        start: int | None,
        duration: int | None,
    ) -> None:
        """Save what the user gave for a record, see RecordStore.edit_record().
        Its session is finished first, or UnsavedSessionError raised, like
        for change_record(). So a start or duration that is None includes
        what was finished. Afterwards, the totals have its time."""
        self._finish_session_of(record)
        # Before, because even after an error, the file could have changed.
        self._times.forget(record.session_id)
        self._store.edit_record(record, category, step, start, duration)

    def add_record(self, category: str, step: str, start: int, duration: int) -> Record:
        """Save a manual record that the user gave, see RecordStore.add_record().
        Afterwards, the totals have its time."""
        # Before, because even after an error, the file could have changed.
        self._times.read_again()
        return self._store.add_record(category, step, start, duration)

    def _finish_session_of(self, record: Record) -> None:
        """Make sure that the session of the record is never saved again, see
        change_record(), or raise UnsavedSessionError."""
        if self.auto.finish_session(record.session_id):
            self.set_label("", "")
        manual = record.session_id == self._session_id and (
            self.timer.state != State.IDLE or self.timer.can_undo_reset()
        )
        if manual or self.auto.will_save(record.session_id):
            raise UnsavedSessionError("The session of the record is not saved yet.")

    def totals(self) -> Totals | None:
        """Return the time of today and this week, or None if it is unknown.

        Automatic time counts until the last tick, even if it is not saved.
        Manual time counts when finish() has saved it.
        """
        try:
            return self._times.totals()
        except OSError:
            # The clock cannot be read, or Windows cannot convert a time that is
            # too far in the future to a local date.
            return None

    def set_timing(self, manual: bool, automatic: bool, break_minutes: int) -> None:
        """Turn each kind of timing on or off, and change the break limit.

        This never changes the time so far. Turning manual timing off pauses it,
        and start() then does nothing. Turning automatic timing off ends it at
        the last tick, and saves it. Nothing is checked any more, but tick()
        still tries to save what is left. The limit is used from the next tick.
        """
        turned_off = self.automatic and not automatic
        self.manual, self.automatic = manual, automatic
        self.auto.break_minutes = break_minutes
        self.set_reminder(self._remind, self.reminder.minutes)
        if turned_off:
            self.auto.pause()
            self.auto.save()
        if not manual and self.timer.state == State.RUNNING:
            self.pause()

    def set_following(self, enabled: bool) -> None:
        """Let manual timing follow the drawing or not, see the class.

        While it does, every tick checks whether there is drawing, also if
        automatic timing is off, but only while there is manual time. This
        never changes the timer itself: time that stopped stays paused.
        """
        self.following = enabled

    def set_reminder(self, enabled: bool, minutes: int) -> None:
        """Turn the reminder on or off, and change its minutes, see Reminder.

        While automatic timing is off, the reminder is off too.
        """
        self._remind = enabled
        self.reminder.set(enabled and self.automatic, minutes)

    def start(self) -> None:
        """Start or continue manual timing.

        Automatic time is finished first, without the time since the last tick.
        """
        if self.manual:
            self._start()
            self.save()

    def _start(self) -> None:
        self.auto.pause()
        self.auto.finish()
        is_new = self.timer.state == State.IDLE
        self.timer.start()
        if is_new:
            # A reset or finish() already removed all unfinished time from the
            # file, so none of it can be left there with the previous ID. Change
            # it before the first save, which may already contain some time.
            self._session_id = new_session_id()

    def pause(self) -> None:
        self.timer.pause()
        self.save()

    def set_label(self, category: str, step: str) -> None:
        """Set what new time is saved as. Both are empty if nothing is selected."""
        self.timer.set_label((category, step))
        self.save()

    def choose_label(self, category: str, step: str) -> None:
        """Like set_label(), but see Timer.choose_label() for earlier time.

        While manual timing is off, this is only for automatic timing, and the
        manual time cannot be seen. So it does not change.
        """
        if self.manual:
            self.timer.choose_label((category, step))
            self.save()
        else:
            self.set_label(category, step)

    def reset(self) -> bool:
        """Like Timer.reset(), but first remove the time from the file.

        If that fails, this raises an exception, and the timer is paused and
        keeps its time. So after a reset, a crash cannot bring the time back.
        """
        self.timer.pause()
        if self.timer.segments:
            self._write(())
        return self.timer.reset()

    def undo_reset(self) -> bool:
        if not self.timer.undo_reset():
            return False
        self.save()
        return True

    def finish(self) -> bool:
        """Like Timer.finish(), and remove the unfinished time."""

        def save(segments: Segments) -> None:
            self._saved = None
            # Even after an error, the file could have changed.
            self._times.read_again()
            self._store.add_session(
                Source.MANUAL, segments, session_id=self._session_id
            )

        if not self.timer.finish(save):
            return False
        self._saved = ()
        self.save_error = None
        return True

    def close(self) -> None:
        """Save a last time, even if a timer is running, and close the store."""
        self.save()
        self.auto.save(try_all=True)
        self._store.close()

    def save(self) -> None:
        """Save now if anything changed. Sets save_error if this fails."""
        # The store may just have replaced the unfinished time with a record.
        if self.timer.state == State.SAVING:
            return
        try:
            segments = self.timer.snapshot()
            if segments != self._saved:
                self._write(segments)
        except SAVE_ERRORS as error:
            self.save_error = error
        else:
            self.save_error = None

    def _write(self, segments: Segments) -> None:
        self._saved = None
        self._store.save_unfinished(self._session_id, segments)
        self._saved = segments
        self._ticks = 0
        self.save_error = None


class AutoRecorder:
    """Records drawing as sessions that do not have to be finished (F1).

    Time counts from each tick while drawing to the next one. A session is
    saved as a record with every SAVE_EVERY ticks, which replaces what was
    saved for it before. A crash loses at most the time since then.

    If saving fails, save_error is set, and the time is kept. Every tick tries
    again, with the same ID, until all of it is saved. Meanwhile, a long break
    still starts a new session. Only if MAX_UNSAVED sessions already wait, the
    last one continues instead, so no time is lost.

    finish() and reset() end a session before a break. changed() gets the ID
    and all time of a session whenever that changes, and the hour at which
    days begin for it.

    That is the hour when the session began, even if days begin at another
    one later, so that the days of its records never change.
    """

    def __init__(
        self,
        store: RecordStore,
        clock=system_clock,
        changed: Callable[[str, Segments, int], object] = lambda *_: None,
    ):
        self._store = store
        self._clock = clock
        self._changed = changed
        self.break_minutes = DEFAULT_BREAK_MINUTES
        self.save_error: Exception | None = None
        # The time of this session until the last tick.
        self._segments: Segments = ()
        # All time of each session that is not completely saved, by its ID.
        self._unsaved: dict[str, Segments] = {}
        # The hour at which days begin for these sessions and this one.
        self._hours: dict[str, int] = {}
        # The system time of the last tick while drawing. The timer only runs
        # from then to the next tick.
        self._drawn_at = 0
        # The ID, time and hour of the session that reset() removed, and the
        # awake time when undo expires. None once drawing continues.
        self._reset: tuple[str, Segments, int, int] | None = None
        self._start_session()

    @property
    def running(self) -> bool:
        return self._timer.state == State.RUNNING

    def elapsed_ms(self) -> int:
        """The time of this session until the last tick, so it never goes back."""
        return sum(end - start for start, end, *_ in self._segments)

    def tick(self, drawing: bool, label: Label) -> None:
        now = self._clock().wall
        passed = abs(now - self._drawn_at)
        if passed > MAX_DELAY_MS:
            self.pause()
        if drawing:
            self._reset = None
            if passed > self.break_minutes * 60_000:
                self._start_session()
            self._drawn_at = now
            self._timer.set_label(label)
            self._timer.start()
        else:
            self._timer.pause()
        segments = self._timer.snapshot()
        if segments != self._segments:
            self._segments = self._unsaved[self._session_id] = segments
            self._changed(self._session_id, segments, self._hours[self._session_id])
        self._ticks += 1
        if self._ticks >= SAVE_EVERY or self.save_error:
            self.save()

    def pause(self) -> None:
        """Stop until the next tick, without the time since the last one."""
        self._timer = Timer(self._clock, self._segments)

    def finish(self) -> bool:
        """End this session and save it, so drawing again starts a new one.

        Returns whether the time starts again from zero. It does not if there
        is none, or if too many sessions wait to be saved. Saving can fail like
        after a break. A reset can no longer be undone.
        """
        self._reset = None
        if not self._segments:
            return False
        self._start_session()
        return not self._segments

    def finish_session(self, session_id: str) -> bool:
        """Like finish(), but only if this is the ID of the session."""
        return session_id == self._session_id and self.finish()

    def is_going_on(self, session_id: str) -> bool:
        """Return whether this is the session that finish() would end. A
        record can only have its ID once it has time."""
        return session_id == self._session_id

    def will_save(self, session_id: str) -> bool:
        """Return whether a session can still be saved, which replaces its records."""
        return session_id in (self._session_id, *self._unsaved)

    def reset(self) -> bool:
        """Remove this session, also from the file, and start a new one.

        Returns whether there was any time. If removing it fails, this raises
        the exception, and the session keeps its time. It is saved again with
        the next tick, in case it was removed after all. Other sessions never
        change. undo_reset() can bring it back for UNDO_MS, without sleep, or
        until there is drawing again.
        """
        if not self._segments:
            return False
        until = self._clock().awake + UNDO_MS
        session_id, segments = self._session_id, self._segments
        try:
            self._store.delete_session(session_id)
        except BaseException:
            self._unsaved[session_id] = segments
            self._ticks = SAVE_EVERY
            raise
        self._unsaved.pop(session_id, None)
        if not self._unsaved:
            self.save_error = None
        hour = self._hours[session_id]
        self._reset = session_id, segments, hour, until
        self._changed(session_id, (), hour)
        self._new_session()
        return True

    def can_undo_reset(self) -> bool:
        return bool(self._reset) and self._clock().awake < self._reset[3]

    def undo_reset(self) -> bool:
        """Bring back what reset() removed, and save it before anything else.

        Returns whether that was still possible. If not, nothing changes. If
        saving fails, save_error is set, and it is tried again like any time.
        """
        if not self.can_undo_reset():
            return False
        self._session_id, self._segments, hour, _ = self._reset
        self._reset = None
        self._hours[self._session_id] = hour
        self._unsaved = {self._session_id: self._segments} | self._unsaved
        self.pause()
        self._changed(self._session_id, self._segments, hour)
        self.save()
        return True

    def save(self, try_all: bool = False) -> None:
        """Save what changed. Sets save_error if any of it could not be saved.

        By default, this stops at the first error, because each can take a
        while. With try_all, it continues until errors took MAX_ERROR_SECONDS.
        The next time, it first tries the other sessions.
        """
        error_seconds = 0
        for session_id, segments in list(self._unsaved.items()):
            started = time.monotonic()
            try:
                self._store.add_session(
                    Source.AUTO,
                    segments,
                    session_id=session_id,
                    hour=self._hours[session_id],
                )
            except SAVE_ERRORS as error:
                self.save_error = error
                self._unsaved[session_id] = self._unsaved.pop(session_id)
                error_seconds += time.monotonic() - started
                if not try_all or error_seconds >= MAX_ERROR_SECONDS:
                    return
            else:
                del self._unsaved[session_id]
        if not self._unsaved:
            self.save_error = None
            self._ticks = 0

    def _start_session(self) -> None:
        """Start a new session, unless too many are not saved yet."""
        self.save()
        if len(self._unsaved) < MAX_UNSAVED:
            self._new_session()

    def _new_session(self) -> None:
        self._session_id = new_session_id()
        self._hours = {
            session_id: hour
            for session_id, hour in self._hours.items()
            if session_id in self._unsaved
        }
        self._hours[self._session_id] = day_start()
        self._segments = ()
        self.pause()


class Reminder:
    """Tells when the user has not been drawing for some minutes (F2).

    Call tick() about once a second. The time without drawing counts from one
    tick to the next, while it is enabled. Drawing and turning it off start it
    again from zero. So does more system time than MAX_DELAY_MS between two
    ticks, for example after sleep. After dismiss(), the time goes on, and it
    is due again when the minutes have passed once more.
    """

    def __init__(self, clock=system_clock):
        self._clock = clock
        # Only changed by set().
        self.enabled = False
        self.minutes = DEFAULT_REMIND_MINUTES
        # Whether to remind the user now.
        self.due = False
        self._idle_ms = 0
        # How much of it had passed when it was dismissed.
        self._dismissed_ms = 0
        # The system time of the last tick while it was enabled.
        self._ticked_at = 0

    def set(self, enabled: bool, minutes: int) -> None:
        """Turn it on or off. Other minutes are used from the next tick."""
        if enabled != self.enabled:
            self._restart()
        self.enabled, self.minutes = enabled, minutes

    @property
    def idle_minutes(self) -> int:
        """For how many whole minutes there was no drawing."""
        return self._idle_ms // 60_000

    def tick(self, drawing: bool) -> None:
        if not self.enabled:
            return
        now = self._clock().wall
        passed = abs(now - self._ticked_at)
        self._ticked_at = now
        if drawing or passed > MAX_DELAY_MS:
            self._restart()
        else:
            self._idle_ms += passed
            waited = self._idle_ms - self._dismissed_ms
            self.due = waited >= self.minutes * 60_000

    def dismiss(self) -> None:
        """Withdraw the reminder, until this much time passed again."""
        self._dismissed_ms = self._idle_ms
        self.due = False

    def _restart(self) -> None:
        self._idle_ms = self._dismissed_ms = 0
        self.due = False
