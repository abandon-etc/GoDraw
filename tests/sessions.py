"""Random use of a session, also run by the processes that test crashes."""

import random
import sqlite3
from collections import Counter
from datetime import UTC, datetime

from godraw.records import MAX_TIME_MS, RecordStore
from godraw.session import Session
from godraw.timer import Moment, State

START = round(datetime(2026, 11, 28, 10, tzinfo=UTC).timestamp() * 1000)
# Possible (category, step).
LABELS = [("", ""), ("A", ""), ("", "x"), ("A", "x")]
# Invalid unfinished time: (session_id, started_at, ended_at).
DAMAGED = [
    "('a', 0, 1), ('b', 1, 2)",
    "('a', -1, 1)",
    f"('a', 0, {MAX_TIME_MS})",
    f"('a', 0, 1), ('a', 0, {2**62})",
    "('a', 5, 5)",
    "('a', 5, 4)",
    "('a', 0, 1), ('a', 5, 4)",
    "(CAST(x'ff' AS TEXT), 0, 1)",
]


class Clock:
    """Time that only passes when told to."""

    def __init__(self):
        self.wall = START
        self.awake = 5000

    def __call__(self):
        return Moment(self.wall, self.awake)

    def run(self, duration):
        self.wall += duration
        self.awake += duration


def flaky(method):
    def call(self, *args, **kwargs):
        if self.problem == "before":
            raise sqlite3.OperationalError("disk problem")
        result = method(self, *args, **kwargs)
        if self.problem == "after":
            raise sqlite3.OperationalError("disk problem")
        return result

    return call


class FlakyStore(RecordStore):
    """Can report an error before or after really saving."""

    problem = None
    save_unfinished = flaky(RecordStore.save_unfinished)
    add_session = flaky(RecordStore.add_session)
    delete_session = flaky(RecordStore.delete_session)


def disk(path):
    """Return the saved (records, unfinished segments)."""
    connection = sqlite3.connect(path)
    try:
        return tuple(
            connection.execute(f"SELECT {columns} ORDER BY id").fetchall()
            for columns in (
                "started_at, ended_at, duration_ms, category, step FROM records",
                "started_at, ended_at, category, step FROM unfinished",
            )
        )
    finally:
        connection.close()


def recorded(path):
    """Return the time of each label in the records."""
    times = Counter()
    for _, _, duration, *label in disk(path)[0]:
        times[tuple(label)] += duration
    return times


def play(store, seed, steps):
    """Use a session randomly, and yield (session, action, result) each time.

    Every step changes the file at most once. The same seed always does the
    same.
    """
    rng = random.Random(seed)
    clock = Clock()
    session = Session(store, clock)
    for _ in range(steps):
        store.problem = rng.choice([None] * 8 + ["before", "after"])
        action = rng.choice(
            ["tick"] * 12
            + ["start", "start", "pause", "finish", "reset"]
            + ["undo_reset", "undo_reset", "set_label"]
            + ["choose_label", "choose_label"]
        )
        arguments = rng.choice(LABELS) if action.endswith("_label") else ()
        if action == "tick":
            clock.run(1000)
        try:
            result = getattr(session, action)(*arguments)
        except sqlite3.OperationalError as error:
            result = error
        yield session, action, result


def play_auto(store, seed, steps):
    """Record drawing automatically, with random breaks. Yield after each tick.

    Like play(), every step changes the file at most once.
    """
    rng = random.Random(seed)
    clock = Clock()
    drawing = True
    session = Session(store, clock, lambda: drawing)
    for _ in range(steps):
        drawing = rng.random() < 0.8
        if rng.random() < 0.1:
            session.set_label(*rng.choice(LABELS))
        clock.run(1000)
        if rng.random() < 0.05:
            clock.wall += 600_000
        session.tick()
        yield session


def total(segments):
    return sum(end - start for start, end, *_ in segments)


def per_label(segments):
    times = Counter()
    for start, end, *label in segments:
        times[tuple(label)] += end - start
    return times


def is_running(session):
    return session.timer.state == State.RUNNING
