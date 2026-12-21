"""When GoDraw looks for a newer release, and what it tells then (F26)."""

import hashlib
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import guard
import pytest
from PySide6.QtTest import QTest

import godraw
from fake_github import Answer, Download, Fetch, release
from godraw import updates
from godraw.settings import Settings
from godraw.updates import LATEST, Updates, installer_url


@pytest.fixture(autouse=True)
def this_godraw(monkeypatch):
    """The one that the GoDraw of these tests has."""
    monkeypatch.setattr(godraw, "__version__", "1.2.3")


@pytest.fixture(autouse=True)
def answers_are_seen_soon(monkeypatch):
    """So that the tests do not wait for each one."""
    assert updates.POLL_MS == 100
    monkeypatch.setattr(updates, "POLL_MS", 5)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "GoDraw" / "settings.ini"


@pytest.fixture
def settings(app, path):
    return Settings(path)


class Clock:
    """Seconds that only pass when a test says so."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


def make(settings, clock, *answers):
    fetch = Fetch(*answers)
    # Never among the temporary files of the user (conftest.py).
    folder = Path(settings._file.fileName()).parent / "temporary files"
    checker = Updates(settings, fetch, clock, folder=folder)
    checker.fetch = fetch
    checker.changes = []
    checker.changed.connect(
        lambda: checker.changes.append((checker.checking, checker.version, checker.outcome))
    )
    checker.told = []
    checker.found.connect(checker.told.append)
    return checker


def wait_for(done):
    start = time.monotonic()
    while not done() and time.monotonic() - start < 5:
        QTest.qWait(5)
    return done()


def finish(checker):
    """Wait until it has the answer."""
    assert wait_for(lambda: not checker.checking)


def tick(checker):
    """Let the time come at which it looks by itself."""
    assert checker._timer.isActive()
    checker._timer.timeout.emit()


# The settings.


def test_looking_by_itself_is_on_by_default_and_kept(settings, path):
    assert settings.update_check is True
    changes = []
    settings.changed.connect(lambda: changes.append(settings.update_check))
    settings.update_check = False
    assert changes == [False]
    settings._file.sync()
    assert "update_check=false" in path.read_text().splitlines()
    assert Settings(path).update_check is False
    settings.update_check = True
    assert changes == [False, True]
    settings._file.sync()
    assert Settings(path).update_check is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("true", True),
        ("false", False),
        ("FALSE", False),
        # It stays on unless it is turned off clearly.
        ("fal", True),
        ("0", True),
        ("", True),
        ("false, false", True),
        ("@Invalid()", True),
    ],
)
def test_looking_by_itself_is_only_turned_off_by_valid_text(path, text, expected):
    path.parent.mkdir()
    path.write_text(f"[General]\nupdate_check={text}\n")
    assert Settings(path).update_check is expected


def test_version_that_was_told_is_kept(settings, path):
    assert settings.update_notified == ""
    settings.update_notified = "1.3.0"
    assert settings.update_notified == "1.3.0"
    settings._file.sync()
    assert "update_notified=1.3.0" in path.read_text().splitlines()
    assert Settings(path).update_notified == "1.3.0"


def test_version_that_was_told_is_text(path):
    path.parent.mkdir()
    path.write_text("[General]\nupdate_notified=1.3.0, 1.4.0\n")
    # A list is none.
    assert Settings(path).update_notified == ""


# Asking.


def test_nothing_is_known_or_asked_before_a_check(settings, clock):
    checker = make(settings, clock)
    assert (checker.checking, checker.version, checker.outcome) == (False, None, None)
    QTest.qWait(250)
    assert checker.fetch.count == 0 and checker.changes == []
    assert not checker._timer.isActive() and not checker._poll.isActive()


def test_check_asks_in_another_thread_and_does_not_wait(settings, clock):
    checker = make(settings, clock, "1.3.0")
    checker.fetch.hold()
    checker.check()
    # Asking can take long, and the windows would not answer meanwhile.
    assert checker.checking and checker.version is None
    assert checker.changes == [(True, None, None)]
    assert wait_for(lambda: checker.fetch.count == 1)
    assert checker.fetch.threads[0] is not threading.current_thread()
    QTest.qWait(250)
    assert checker.checking and len(checker.changes) == 1
    checker.fetch.released.set()
    finish(checker)
    assert checker.changes[1:] == [(False, "1.3.0", "newer")]
    # It only looks for an answer while one is asked for.
    assert not checker._poll.isActive()
    QTest.qWait(50)
    assert len(checker.changes) == 2


def test_thread_that_asks_does_not_keep_godraw_open():
    script = guard.GUARD + (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from godraw.settings import Settings\n"
        "from godraw.updates import Updates\n"
        "app = QCoreApplication([])\n"
        "checker = Updates(Settings(Path(sys.argv[1])), lambda: time.sleep(60))\n"
        "checker.check()\n"
        "time.sleep(0.5)\n"
        "print('exits', checker.checking)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, "missing/settings.ini"],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert (result.returncode, result.stdout) == (0, "exits True\n"), result.stderr


@pytest.mark.parametrize(
    "found, version, outcome",
    [
        ("1.2.4", "1.2.4", "newer"),
        ("2.0.0", "2.0.0", "newer"),
        ("1.10.0", "1.10.0", "newer"),
        ("1.2.3", None, "current"),
        # Such as a release that was taken back.
        ("1.2.2", None, "current"),
        ("0.9.9", None, "current"),
    ],
)
def test_check_tells_whether_the_latest_release_is_newer(
    settings, clock, found, version, outcome
):
    checker = make(settings, clock, found)
    checker.check()
    finish(checker)
    assert (checker.version, checker.outcome) == (version, outcome)
    assert checker.changes == [(True, None, None), (False, version, outcome)]


@pytest.mark.parametrize(
    "error", [OSError("no network"), TimeoutError(), ValueError("no release")]
)
def test_check_tells_that_github_gave_no_answer(
    settings, clock, error, monkeypatch
):
    errors = []
    monkeypatch.setattr(threading, "excepthook", lambda a: errors.append(a.exc_value))
    checker = make(settings, clock, error)
    checker.check()
    finish(checker)
    assert (checker.version, checker.outcome) == (None, "failed")
    assert checker.changes == [(True, None, None), (False, None, "failed")]
    # It is no mistake in GoDraw, which would be reported.
    assert errors == []


def test_check_ends_even_if_asking_fails_in_a_way_that_is_not_expected(
    settings, clock, monkeypatch
):
    errors = []
    monkeypatch.setattr(threading, "excepthook", lambda a: errors.append(a.exc_value))
    error = RuntimeError("a mistake")
    checker = make(settings, clock, error, "1.3.0")
    checker.check()
    finish(checker)
    # The button would otherwise wait forever. And it is not hidden.
    assert (checker.version, checker.outcome) == (None, "failed")
    assert errors == [error]
    checker.check()
    finish(checker)
    assert checker.version == "1.3.0"


def test_only_one_check_runs_at_a_time(settings, clock):
    checker = make(settings, clock, "1.3.0", "1.4.0")
    checker.fetch.hold()
    checker.check()
    checker.check()
    checker.check()
    checker.fetch.released.set()
    finish(checker)
    QTest.qWait(250)
    assert checker.fetch.count == 1 and checker.version == "1.3.0"
    # And the next one asks again.
    checker.check()
    finish(checker)
    assert checker.fetch.count == 2 and checker.version == "1.4.0"


def test_new_check_forgets_how_the_last_one_ended(settings, clock):
    checker = make(settings, clock, OSError(), "1.2.3", "1.3.0", OSError(), "1.2.3")
    outcomes = []
    for _ in range(5):
        checker.fetch.hold()
        checker.check()
        # Not what the last one told, while this one asks.
        assert checker.outcome is None
        checker.fetch.released.set()
        finish(checker)
        outcomes.append((checker.version, checker.outcome))
    assert outcomes == [
        (None, "failed"),
        (None, "current"),
        ("1.3.0", "newer"),
        # What was found is still there, if it cannot be asked again.
        ("1.3.0", "failed"),
        (None, "current"),
    ]


def test_check_asks_github_itself_unless_it_is_given_something_else(
    settings, github
):
    github.answers[LATEST] = Answer(body=release("1.3.0"))
    checker = Updates(settings)
    checker.check()
    finish(checker)
    assert (checker.version, checker.outcome) == ("1.3.0", "newer")
    assert [request.url for request in github.requests] == [LATEST]


# Looking by itself.


def test_godraw_first_looks_by_itself_a_minute_after_it_started(settings, clock):
    assert (updates.FIRST_S, updates.AGAIN_S, updates.GOOD_S) == (60, 3600, 86400)
    checker = make(settings, clock, "1.3.0")
    checker.start()
    assert checker._timer.isActive() and checker._timer.interval() == 60_000
    QTest.qWait(250)
    assert checker.fetch.count == 0 and not checker.checking
    tick(checker)
    assert checker.checking
    finish(checker)
    assert checker.fetch.count == 1 and checker.version == "1.3.0"
    # Then every hour, to see whether it is time to ask again.
    assert checker._timer.isActive() and checker._timer.interval() == 3_600_000


def test_timer_really_lets_it_look(settings, clock, monkeypatch):
    monkeypatch.setattr(updates, "FIRST_S", 0.05)
    monkeypatch.setattr(updates, "AGAIN_S", 0.1)
    checker = make(settings, clock, OSError(), OSError(), "1.3.0")
    checker.start()
    assert wait_for(lambda: checker.version == "1.3.0")
    assert checker.fetch.count == 3


def test_what_it_finds_by_itself_is_told_once(settings, clock, path):
    checker = make(settings, clock, "1.3.0", "1.3.0", "1.4.0")
    checker.start()
    tick(checker)
    finish(checker)
    assert checker.told == ["1.3.0"]
    # It only says how a check ended that the user asked for.
    assert checker.changes == [(True, None, None), (False, "1.3.0", None)]
    assert settings.update_notified == "1.3.0"
    # Not again a day later, while it is still the latest one.
    clock.now += updates.GOOD_S
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 2 and checker.told == ["1.3.0"]
    # But the next one.
    clock.now += updates.GOOD_S
    tick(checker)
    finish(checker)
    assert checker.told == ["1.3.0", "1.4.0"]
    assert settings.update_notified == "1.4.0"
    # Nor after GoDraw was started again.
    settings._file.sync()
    again = make(Settings(path), clock, "1.4.0")
    again.start()
    tick(again)
    finish(again)
    assert again.version == "1.4.0" and again.told == []


def test_nothing_is_told_if_there_is_nothing_newer(settings, clock):
    checker = make(settings, clock, "1.2.3")
    checker.start()
    tick(checker)
    finish(checker)
    assert checker.told == [] and settings.update_notified == ""
    assert checker.changes == [(True, None, None), (False, None, None)]


def test_what_the_user_saw_after_asking_is_not_told_again(settings, clock):
    checker = make(settings, clock, "1.3.0", "1.3.0")
    checker.start()
    checker.check()
    finish(checker)
    # It is on the page, where the user asked.
    assert checker.outcome == "newer" and checker.told == []
    assert settings.update_notified == "1.3.0"
    clock.now += updates.GOOD_S
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 2 and checker.told == []


def test_it_asks_once_a_day_while_github_answers(settings, clock):
    checker = make(settings, clock, "1.2.3", "1.2.3", "1.3.0")
    checker.start()
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 1
    for _ in range(23):
        clock.now += 3600
        tick(checker)
        assert not checker.checking
    clock.now += 3600
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 2
    clock.now += updates.GOOD_S - 1
    tick(checker)
    assert not checker.checking
    clock.now += 1
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 3 and checker.told == ["1.3.0"]


def test_an_answer_that_the_user_asked_for_is_also_good_for_a_day(settings, clock):
    checker = make(settings, clock, "1.2.3", "1.2.3")
    checker.start()
    checker.check()
    finish(checker)
    tick(checker)
    assert not checker.checking and checker.fetch.count == 1
    clock.now += updates.GOOD_S
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 2


def test_it_tries_again_every_hour_until_github_answers(settings, clock):
    # Such as right after Windows started, before there is a network.
    checker = make(settings, clock, OSError(), ValueError(), OSError(), "1.3.0")
    checker.start()
    for count in (1, 2, 3):
        tick(checker)
        finish(checker)
        assert checker.fetch.count == count
        # Without a word, because the user did not ask.
        assert (checker.version, checker.outcome, checker.told) == (None, None, [])
        clock.now += 3600
    tick(checker)
    finish(checker)
    assert (checker.version, checker.told) == ("1.3.0", ["1.3.0"])


def test_it_does_not_look_by_itself_while_that_is_turned_off(settings, clock):
    settings.update_check = False
    checker = make(settings, clock, "1.3.0", "1.3.0")
    checker.start()
    for _ in range(3):
        tick(checker)
        assert not checker.checking
        clock.now += updates.GOOD_S
    assert checker.fetch.count == 0
    # The user can still ask.
    checker.check()
    finish(checker)
    assert checker.version == "1.3.0"
    # And it looks again once that is turned on, when it is time.
    settings.update_check = True
    clock.now += updates.GOOD_S
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 2


def test_it_does_not_look_by_itself_unless_it_was_started(settings, clock):
    # Like a GoDraw that was not installed, which cannot be updated.
    checker = make(settings, clock, "1.3.0")
    assert not checker._timer.isActive()
    checker.check()
    finish(checker)
    assert not checker._timer.isActive()


def test_it_does_not_look_by_itself_if_the_settings_cannot_be_read(
    path, clock, app
):
    path.parent.mkdir()
    # The user may have turned it off in them.
    path.write_bytes(bytes(200))
    settings = Settings(path)
    assert not settings.readable
    checker = make(settings, clock, "1.3.0")
    checker.start()
    tick(checker)
    assert not checker.checking and checker.fetch.count == 0
    # What the user asks for is not saved as told: that would save the
    # other settings as they are not.
    checker.check()
    finish(checker)
    assert checker.version == "1.3.0" and not settings.readable
    assert path.read_bytes() == bytes(200)


def test_check_of_the_user_takes_over_one_that_already_asks(settings, clock):
    checker = make(settings, clock, "1.2.3")
    checker.start()
    checker.fetch.hold()
    tick(checker)
    assert checker.checking
    # The user wants to know how it ends.
    checker.check()
    checker.fetch.released.set()
    finish(checker)
    assert checker.fetch.count == 1 and checker.outcome == "current"


def test_looking_by_itself_only_changes_what_was_told_if_github_answers(
    settings, clock
):
    checker = make(settings, clock, OSError(), OSError(), "1.2.3")
    checker.start()
    checker.check()
    finish(checker)
    assert checker.outcome == "failed"
    # The user still has no answer.
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 2 and checker.outcome == "failed"
    # Now it is not true any more that there is none.
    clock.now += 3600
    tick(checker)
    finish(checker)
    assert checker.fetch.count == 3
    assert (checker.version, checker.outcome) == (None, None)


# Downloading the installer of the newer version.


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "downloads"


def loading(settings, clock, folder, *errors, found="1.3.0"):
    """Return what has found this newer version, and downloads it like
    this."""
    checker = make(settings, clock, found)
    checker.load = checker._load = Download(*errors)
    checker._folder = folder
    checker.check()
    finish(checker)
    checker.changes.clear()
    checker.states = []
    checker.changed.connect(
        lambda: checker.states.append(
            (checker.downloading, checker.progress, checker.download_failed)
        )
    )
    checker.got = []
    checker.downloaded.connect(lambda *got: checker.got.append(got))
    return checker


def loaded(checker):
    """Wait until the download has ended."""
    assert wait_for(lambda: not checker.downloading)


def test_nothing_is_downloaded_before_the_user_asks_for_it(settings, clock, folder):
    checker = loading(settings, clock, folder)
    assert (checker.downloading, checker.progress, checker.download_failed) == (
        False,
        None,
        False,
    )
    QTest.qWait(50)
    assert checker.load.calls == [] and checker.got == [] and not folder.exists()


def test_installer_is_downloaded_in_another_thread(settings, clock, folder):
    checker = loading(settings, clock, folder)
    checker.load.hold()
    checker.download()
    # It takes long, and the windows would not answer meanwhile.
    assert checker.downloading and checker.states == [(True, None, False)]
    # How far it is, as it was last told.
    assert wait_for(lambda: checker.progress == (40, 100))
    assert checker.states[-1] == (True, (40, 100), False)
    assert checker.load.threads[0] is not threading.current_thread()
    assert checker.load.calls == [("1.3.0", folder)]
    count = len(checker.states)
    QTest.qWait(50)
    # Nothing new is told while nothing changes.
    assert len(checker.states) == count and checker.got == []
    checker.load.released.set()
    loaded(checker)
    assert checker.got == [("1.3.0", folder / "GoDraw-Setup-1.3.0.exe")]
    assert checker.states[-1] == (False, None, False)
    # It only looks for news while something goes on.
    assert not checker._poll.isActive()


@pytest.mark.parametrize(
    "error", [OSError("no network"), TimeoutError(), ValueError("another checksum")]
)
def test_download_that_fails_is_told_until_the_next_one(
    settings, clock, folder, error, monkeypatch
):
    errors = []
    monkeypatch.setattr(threading, "excepthook", lambda a: errors.append(a.exc_value))
    checker = loading(settings, clock, folder, error)
    checker.download()
    loaded(checker)
    assert checker.states[-1] == (False, None, True)
    assert checker.got == [] and errors == []
    # The newer version is still there, to try again.
    assert checker.version == "1.3.0"
    checker.load.hold()
    checker.download()
    assert checker.states[-1] == (True, None, False)
    checker.load.released.set()
    loaded(checker)
    assert checker.states[-1] == (False, None, False) and len(checker.got) == 1


def test_download_ends_even_if_it_fails_in_a_way_that_is_not_expected(
    settings, clock, folder, monkeypatch
):
    errors = []
    monkeypatch.setattr(threading, "excepthook", lambda a: errors.append(a.exc_value))
    error = RuntimeError("a mistake")
    checker = loading(settings, clock, folder, error)
    checker.download()
    loaded(checker)
    # And it is not hidden.
    assert checker.states[-1] == (False, None, True) and errors == [error]
    assert checker.got == []


def test_only_one_download_runs_at_a_time(settings, clock, folder):
    checker = loading(settings, clock, folder)
    checker.load.hold()
    checker.download()
    checker.download()
    checker.download()
    checker.load.released.set()
    loaded(checker)
    QTest.qWait(50)
    assert len(checker.load.calls) == 1 and len(checker.got) == 1


def test_next_download_does_not_begin_where_the_last_one_was(settings, clock, folder):
    checker = loading(settings, clock, folder)
    checker.download()
    loaded(checker)
    # This one tells nothing before it is held.
    checker.load.steps = [(5, None)]
    checker.load.hold()
    checker.download()
    QTest.qWait(50)
    assert checker.downloading and checker.progress is None
    checker.load.released.set()
    loaded(checker)
    assert len(checker.got) == 2


@pytest.mark.parametrize("found", ["1.2.3", OSError()])
def test_nothing_is_downloaded_without_a_newer_version(settings, clock, folder, found):
    checker = loading(settings, clock, folder, found=found)
    assert checker.version is None
    checker.download()
    QTest.qWait(50)
    assert not checker.downloading and checker.states == []
    assert checker.load.calls == [] and checker.got == []


def test_download_and_check_do_not_wait_for_each_other(settings, clock, folder):
    checker = loading(settings, clock, folder)
    checker.fetch.answers.append("1.4.0")
    checker.load.hold()
    checker.fetch.hold()
    checker.download()
    checker.check()
    assert checker.downloading and checker.checking
    # The check ends first, and finds one that is newer still.
    checker.fetch.released.set()
    finish(checker)
    assert checker.downloading and checker.version == "1.4.0"
    assert checker._poll.isActive()
    checker.load.released.set()
    loaded(checker)
    # What was being downloaded is the one that is there.
    assert checker.got == [("1.3.0", folder / "GoDraw-Setup-1.3.0.exe")]
    assert not checker._poll.isActive()
    # And the other way around.
    checker.fetch.answers.append("1.4.0")
    checker.load.hold()
    checker.fetch.hold()
    checker.check()
    checker.download()
    checker.load.released.set()
    loaded(checker)
    assert checker.checking and checker._poll.isActive()
    assert checker.got[-1] == ("1.4.0", folder / "GoDraw-Setup-1.4.0.exe")
    checker.fetch.released.set()
    finish(checker)
    assert not checker._poll.isActive()


def test_installers_go_among_the_temporary_files_unless_told_otherwise(
    settings, clock, tmp_path, monkeypatch
):
    # The real one, which the tests cannot use by mistake (conftest.py).
    folder = updates.default_folder.real()
    assert folder == Path(tempfile.gettempdir()) / "GoDraw-update"
    monkeypatch.setattr(updates, "default_folder", lambda: tmp_path / "temporary")
    checker = loading(settings, clock, None, OSError())
    checker.download()
    loaded(checker)
    assert checker.load.calls == [("1.3.0", tmp_path / "temporary")]
    # And those of before are removed there.
    old_installers(tmp_path / "temporary")
    checker.start()
    tick(checker)
    assert not (tmp_path / "temporary").exists()


def test_installer_is_really_downloaded_and_checked_unless_told_otherwise(
    settings, github, folder
):
    content = b"an installer" * 10_000
    url = installer_url("1.3.0")
    line = f"{hashlib.sha256(content).hexdigest()}  GoDraw-Setup-1.3.0.exe\n"
    github.answers[LATEST] = Answer(body=release("1.3.0"))
    github.answers[url] = Answer(body=content)
    github.answers[url + ".sha256"] = Answer(body=line.encode())
    checker = Updates(settings, folder=folder)
    got = []
    checker.downloaded.connect(lambda *found: got.append(found))
    checker.check()
    finish(checker)
    checker.download()
    loaded(checker)
    path = folder / "GoDraw-Setup-1.3.0.exe"
    assert got == [("1.3.0", path)] and path.read_bytes() == content
    assert not checker.download_failed
    # And not kept if it is another one.
    github.answers[url] = Answer(body=content + b"!")
    path.unlink()
    checker.download()
    loaded(checker)
    assert checker.download_failed and len(got) == 1
    assert list(folder.iterdir()) == []


def test_thread_that_downloads_does_not_keep_godraw_open(tmp_path):
    script = guard.GUARD + (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from godraw.settings import Settings\n"
        "from godraw.updates import Updates\n"
        "app = QCoreApplication([])\n"
        "checker = Updates(Settings(Path(sys.argv[1])), lambda: '99.0.0',\n"
        "    load=lambda *arguments: time.sleep(60), folder=Path('missing'))\n"
        "checker.check()\n"
        "end = time.monotonic() + 10\n"
        "while checker.checking and time.monotonic() < end:\n"
        "    app.processEvents()\n"
        "checker.download()\n"
        "time.sleep(0.5)\n"
        "print('exits', checker.version, checker.downloading)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "settings.ini")],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert (result.returncode, result.stdout) == (0, "exits 99.0.0 True\n"), result.stderr


# The installers of before.


def old_installers(folder):
    """Put what earlier downloads left into the folder."""
    (folder / "more").mkdir(parents=True)
    for name in ("GoDraw-Setup-1.2.3.exe", "GoDraw-Setup-1.3.0.exe.part", "more/file"):
        (folder / name).write_bytes(b"old")


@pytest.mark.parametrize("looks", [True, False])
def test_installers_of_before_are_removed_when_it_first_looks(
    settings, clock, folder, looks
):
    # Also by a GoDraw that does not look for a newer release by itself.
    settings.update_check = looks
    checker = make(settings, clock, "1.2.3")
    checker._folder = folder
    old_installers(folder)
    checker.start()
    QTest.qWait(30)
    # Not at once: the installer that opened this GoDraw may still run.
    assert len(list(folder.iterdir())) == 3
    tick(checker)
    assert not folder.exists()
    finish(checker)
    assert checker.fetch.count == looks


def test_installer_is_kept_while_it_is_downloaded_and_until_it_is_run(
    settings, clock, folder
):
    checker = loading(settings, clock, folder)
    old_installers(folder)
    checker.start()
    checker.load.hold()
    checker.download()
    tick(checker)
    assert len(list(folder.iterdir())) == 3
    checker.load.released.set()
    loaded(checker)
    assert len(checker.got) == 1
    # The one that is there now waits until GoDraw has ended.
    tick(checker)
    tick(checker)
    assert len(list(folder.iterdir())) == 3


def test_installers_are_removed_again_after_a_download_that_failed(
    settings, clock, folder
):
    checker = loading(settings, clock, folder, OSError())
    old_installers(folder)
    checker.start()
    checker.download()
    loaded(checker)
    assert checker.download_failed and folder.exists()
    tick(checker)
    assert not folder.exists()


def test_installer_that_is_still_used_is_left_until_the_next_time(
    settings, clock, folder
):
    checker = make(settings, clock, "1.2.3", "1.2.3")
    checker._folder = folder
    old_installers(folder)
    checker.start()
    used = folder / "GoDraw-Setup-1.2.3.exe"
    # Like one that still runs.
    with open(used, "rb"):
        checker._look()
        assert [path.name for path in folder.iterdir()] == [used.name]
    finish(checker)
    clock.now += updates.GOOD_S
    checker._look()
    assert not folder.exists()
    finish(checker)


def test_nothing_is_wrong_without_installers_of_before(settings, clock, folder):
    checker = make(settings, clock, "1.2.3")
    checker._folder = folder
    checker.start()
    checker._look()
    assert not folder.exists()
    finish(checker)
