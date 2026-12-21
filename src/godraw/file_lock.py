"""A lock that only one process can hold, to protect data on disk."""

import errno
import msvcrt
from pathlib import Path
from time import monotonic, sleep

# Windows releases the lock of a process that crashed, but this can take a
# moment.
TIMEOUT_S = 1


class AlreadyLockedError(RuntimeError):
    """Something else holds the lock, most likely another GoDraw."""


class FileLock:
    """Locks a file until it is released or the process ends.

    The file itself means nothing and is never deleted, so a file that is left
    after a crash does not block anything.
    """

    def __init__(self, path: Path):
        self._file = path.open("ab", buffering=0)
        try:
            self._lock(path)
        except BaseException:
            self._file.close()
            raise

    def _lock(self, path: Path) -> None:
        deadline = monotonic() + TIMEOUT_S
        while True:
            # Always lock the first byte, whatever the file contains.
            self._file.seek(0)
            try:
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError as error:
                if error.errno != errno.EACCES:
                    raise
            if monotonic() >= deadline:
                raise AlreadyLockedError(f"{path} is locked.")
            sleep(0.05)

    def release(self) -> None:
        """Can be called more than once."""
        if not self._file.closed:
            try:
                # Closing also unlocks the file, but maybe not at once.
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                self._file.close()
