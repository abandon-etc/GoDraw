"""Opening GoDraw again asks the one that is already running to show itself."""

import ctypes
import hashlib
import os
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

# The other GoDraw may still be starting.
TIMEOUT_MS = 3000
ANY_PROCESS = -1


def _server_name(folder: Path) -> str:
    """Return a name that only GoDraws with the same data folder share."""
    path = os.fsencode(os.path.normcase(folder))
    return "GoDraw-" + hashlib.sha256(path).hexdigest()


class ReopenServer(QLocalServer):
    """Only create this while holding the lock of the records.

    Windows would allow several servers with the same name. Requests wait until
    the event loop runs. If listening fails, opening GoDraw again only reports
    that it is already open.
    """

    reopened = Signal()

    def __init__(self, folder: Path):
        super().__init__()
        self.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.newConnection.connect(self._answer)
        self.listen(_server_name(folder))

    def _answer(self) -> None:
        socket = self.nextPendingConnection()
        socket.disconnected.connect(socket.deleteLater)
        self.reopened.emit()
        socket.write(b"1")


def reopen(folder: Path) -> bool:
    """Ask the running GoDraw to show itself. Return whether it answered."""
    # Windows only lets the program that was just opened take the focus, unless
    # it allows others to. This must happen before the other one is asked.
    ctypes.windll.user32.AllowSetForegroundWindow(ANY_PROCESS)
    socket = QLocalSocket()
    socket.connectToServer(_server_name(folder))
    return socket.waitForConnected(TIMEOUT_MS) and socket.waitForReadyRead(TIMEOUT_MS)
