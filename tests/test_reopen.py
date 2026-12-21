import subprocess
import sys
from pathlib import Path
from time import monotonic

import pytest
from helpers import REOPEN
from PySide6.QtCore import QEvent
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import godraw.reopen
from godraw.reopen import ReopenServer, reopen


@pytest.fixture
def server(app, tmp_path):
    server = ReopenServer(tmp_path)
    yield server
    server.close()
    server.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def reopen_elsewhere(folder):
    """Ask from another process, while the event loop of this one runs."""
    command = [sys.executable, "-c", REOPEN, str(folder)]
    other = subprocess.Popen(command, stdout=subprocess.PIPE, encoding="utf-8")
    deadline = monotonic() + 10
    while other.poll() is None and monotonic() < deadline:
        QTest.qWait(10)
    output = other.communicate(timeout=1)[0]
    assert "answered" in output
    return "answered True" in output


def test_every_request_is_reported_and_answered(server, tmp_path):
    requests = []
    server.reopened.connect(lambda: requests.append("reopened"))
    for count in (1, 2, 3):
        assert reopen_elsewhere(tmp_path)
        assert requests == ["reopened"] * count


def test_only_the_server_for_the_same_folder_is_used(server, tmp_path):
    requests = []
    server.reopened.connect(lambda: requests.append("reopened"))
    assert not reopen_elsewhere(tmp_path / "other")
    assert not reopen_elsewhere(tmp_path.parent)
    assert not reopen_elsewhere(tmp_path.with_name("other"))
    # Otherwise, tests could reach the GoDraw that is really used.
    assert not reopen_elsewhere(tmp_path / "other" / tmp_path.name)
    assert requests == []
    # Windows ignores the case of paths.
    assert reopen_elsewhere(Path(str(tmp_path).swapcase()))
    assert requests == ["reopened"]


def test_any_folder_name_can_be_used(app, tmp_path):
    folder = tmp_path / (chr(0x7ED8) + " " + chr(0x1F600) + "long" * 60)
    server = ReopenServer(folder)
    assert server.isListening()
    assert reopen_elsewhere(folder)
    server.close()


def test_request_fails_if_the_other_one_hangs(server, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args[1]))
    monkeypatch.setattr(godraw.reopen, "TIMEOUT_MS", 200)
    # The event loop does not run, so there is no answer.
    assert not reopen(tmp_path)

    # It handles the abandoned request later, and can still be asked again.
    QTest.qWait(100)
    assert reopen_elsewhere(tmp_path)
    QTest.qWait(100)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert errors == []
    assert server.findChildren(QLocalSocket) == []


def test_closed_server_does_not_answer(server, tmp_path):
    assert reopen_elsewhere(tmp_path)
    server.close()
    assert not reopen_elsewhere(tmp_path)


def test_other_users_cannot_connect(server):
    assert server.isListening()
    assert server.socketOptions() == QLocalServer.SocketOption.UserAccessOption


def test_answered_connections_do_not_pile_up(server, tmp_path):
    for _ in range(3):
        assert reopen_elsewhere(tmp_path)
    QTest.qWait(100)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert server.findChildren(QLocalSocket) == []
