import hashlib
import json
import os
import threading
from types import SimpleNamespace

import pytest

import godraw
from fake_github import OTHER, Answer, FakeGitHub, Raw, release
from godraw import updates
from godraw.updates import (
    LATEST,
    MAX_BYTES,
    download_installer,
    fetch_latest,
    installer_name,
    installer_url,
    is_newer,
    notes,
    parse_version,
    read_release,
    start_installer,
)


@pytest.mark.parametrize(
    "text, numbers",
    [("0.1.0", (0, 1, 0)), ("10.2.33", (10, 2, 33)), ("1.02.0", (1, 2, 0))],
)
def test_version_is_three_numbers(text, numbers):
    assert parse_version(text) == numbers


@pytest.mark.parametrize(
    "text",
    [
        "",
        "1",
        "1.0",
        "1.0.0.0",
        "v1.0.0",
        "1.0.0-beta",
        "1.0.0rc1",
        " 1.0.0",
        "1.0.0\n",
        "1..0",
        "-1.0.0",
        "1.0.x",
        # Digits, but not those that a version is written with.
        "１.0.0",
        "1.0.٣",
        # Too long to be a number for Python.
        "9" * 5000 + ".0.0",
        None,
        100,
        b"1.0.0",
        ["1.0.0"],
    ],
)
def test_anything_else_is_no_version(text):
    assert parse_version(text) is None


@pytest.mark.parametrize(
    "version, than, newer",
    [
        ("0.1.1", "0.1.0", True),
        ("0.2.0", "0.1.9", True),
        ("1.0.0", "0.9.9", True),
        # As numbers, not as text.
        ("0.10.0", "0.9.0", True),
        ("0.1.0", "0.1.0", False),
        ("0.1.00", "0.1.0", False),
        ("0.1.0", "0.1.1", False),
        ("0.9.0", "0.10.0", False),
        # Not known, so nothing is offered.
        ("new", "0.1.0", False),
        ("0.2.0", "old", False),
    ],
)
def test_only_a_higher_version_is_newer(version, than, newer):
    assert is_newer(version, than) is newer


def test_version_is_compared_with_the_one_of_this_godraw(monkeypatch):
    numbers = parse_version(godraw.__version__)
    assert numbers is not None
    major, minor, patch = numbers
    assert is_newer(f"{major}.{minor}.{patch + 1}")
    assert not is_newer(godraw.__version__)
    # Also once it has another one.
    monkeypatch.setattr(godraw, "__version__", f"{major}.{minor}.{patch + 2}")
    assert not is_newer(f"{major}.{minor}.{patch + 1}")


def test_release_tells_its_version():
    assert read_release(release("0.2.0")) == "0.2.0"
    assert read_release(release("12.0.3")) == "12.0.3"


def test_release_may_have_other_files_too():
    data = json.loads(release("0.2.0"))
    data["assets"].insert(0, {"name": "Source code.zip"})
    data["assets"].append({"name": "notes.txt"})
    assert read_release(json.dumps(data).encode()) == "0.2.0"


def assets(*names):
    return [{"name": name} for name in names]


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not found",
        b"\xff\xfe\xfd",
        b"[]",
        b'"v0.2.0"',
        b"null",
        # Too deep for Python to read.
        b"[" * 100_000,
        release("0.2.0", draft=True),
        release("0.2.0", prerelease=True),
        release("0.2.0", tag_name="0.2.0"),
        release("0.2.0", tag_name="V0.2.0"),
        release("0.2.0", tag_name="v0.2"),
        release("0.2.0", tag_name="v0.2.0-beta"),
        release("0.2.0", tag_name="latest"),
        release("0.2.0", tag_name=None),
        release("0.2.0", tag_name=["v0.2.0"]),
        # With files that have the same name, which is no version either.
        release("0.2"),
        release("0.2.0-beta"),
        release("0.2.0/../../0.1.0"),
        release("0.2.0?x"),
        release("0.2.0 "),
        # The files of another version, which would not be found.
        release("0.2.0", tag_name="v0.3.0"),
        release("0.2.0", assets=[]),
        release("0.2.0", assets=None),
        release("0.2.0", assets="GoDraw-Setup-0.2.0.exe"),
        release("0.2.0", assets={"name": "GoDraw-Setup-0.2.0.exe"}),
        release("0.2.0", assets=["GoDraw-Setup-0.2.0.exe"]),
        release("0.2.0", assets=assets("GoDraw-Setup-0.2.0.exe")),
        release("0.2.0", assets=assets("GoDraw-Setup-0.2.0.exe.sha256")),
        release("0.2.0", assets=assets("godraw-setup-0.2.0.exe", "godraw-setup-0.2.0.exe.sha256")),
        release("0.2.0", assets=assets("GoDraw-Setup-0.2.0.exe", "GoDraw-Setup-0.2.0.sha256")),
        release("0.2.0", assets=[{"name": None}, {"name": ["GoDraw-Setup-0.2.0.exe"]}]),
    ],
)
def test_what_is_no_release_with_an_installer_is_refused(data):
    with pytest.raises(ValueError):
        read_release(data)


def test_release_without_its_tag_or_files_is_refused():
    for name in ("tag_name", "assets"):
        data = json.loads(release("0.2.0"))
        del data[name]
        with pytest.raises(ValueError):
            read_release(json.dumps(data).encode())


def test_installer_has_the_name_that_the_build_gives_it():
    assert installer_name("0.2.0") == "GoDraw-Setup-0.2.0.exe"


def test_notes_are_on_the_page_of_the_release():
    assert notes("0.2.0") == "https://github.com/abandon-etc/GoDraw/releases/tag/v0.2.0"


def test_latest_release_is_asked_from_the_repository_of_godraw():
    assert LATEST == "https://api.github.com/repos/abandon-etc/GoDraw/releases/latest"


def test_fetching_returns_the_version_of_the_latest_release(github):
    github.answers[LATEST] = Answer(body=release("0.2.0"))
    assert fetch_latest() == "0.2.0"


def test_fetching_asks_once_and_tells_nothing_but_the_version_of_godraw(github):
    github.answers[LATEST] = Answer(body=release("0.2.0"))
    fetch_latest()
    (request,) = github.requests
    assert (request.method, request.url) == ("GET", LATEST)
    # Nothing about the user or the records, and nothing is sent after them.
    assert request.headers == {
        "Host": "api.github.com",
        "User-Agent": f"GoDraw/{godraw.__version__}",
        "Accept": "application/vnd.github+json",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }


@pytest.mark.parametrize("status", [301, 304, 403, 404, 429, 500, 503])
def test_fetching_fails_if_github_has_no_answer(github, status):
    # Such as 404 for a repository that is private, or has no release yet.
    github.answers[LATEST] = Answer(status, release("0.2.0"))
    with pytest.raises(OSError):
        fetch_latest()
    assert len(github.requests) == 1


def test_fetching_fails_if_the_answer_is_no_release(github):
    github.answers[LATEST] = Answer(body=b"<html>Sign in to the Wi-Fi</html>")
    with pytest.raises(ValueError):
        fetch_latest()


def test_fetching_reads_no_answer_that_is_too_long(github, monkeypatch):
    data = json.loads(release("0.2.0"))
    data["body"] = "." * MAX_BYTES
    github.answers[LATEST] = Answer(body=json.dumps(data).encode())
    with pytest.raises(ValueError, match="too long"):
        fetch_latest()
    # It is one that would be read otherwise.
    monkeypatch.setattr(updates, "MAX_BYTES", 2 * MAX_BYTES)
    assert fetch_latest() == "0.2.0"


def test_answer_can_be_as_long_as_the_limit(github, monkeypatch):
    data = release("0.2.0")
    github.answers[LATEST] = Answer(body=data)
    monkeypatch.setattr(updates, "MAX_BYTES", len(data))
    assert fetch_latest() == "0.2.0"
    monkeypatch.setattr(updates, "MAX_BYTES", len(data) - 1)
    with pytest.raises(ValueError, match="too long"):
        fetch_latest()


def test_fetching_trusts_no_certificate_that_windows_does_not_trust(
    github, monkeypatch
):
    github.answers[LATEST] = Answer(body=release("0.2.0"))
    # Only what Windows trusts, which has not signed the one of the tests.
    monkeypatch.delenv("SSL_CERT_FILE")
    with pytest.raises(OSError, match="CERTIFICATE_VERIFY_FAILED"):
        fetch_latest()
    assert github.requests == []


def test_fetching_trusts_no_certificate_of_another_site(monkeypatch):
    other = FakeGitHub(OTHER)
    try:
        for name, value in other.environment.items():
            monkeypatch.setenv(name, value)
        other.answers[LATEST] = Answer(body=release("0.2.0"))
        with pytest.raises(OSError, match="CERTIFICATE_VERIFY_FAILED"):
            fetch_latest()
        assert other.requests == []
    finally:
        other.close()


def test_fetching_follows_github_to_another_secure_address(github):
    # Like for a repository that was renamed.
    moved = "https://api.github.com/repositories/1/releases/latest"
    github.answers[LATEST] = Answer(301, headers=(("Location", moved),))
    github.answers[moved] = Answer(body=release("0.2.0"))
    assert fetch_latest() == "0.2.0"
    assert [request.url for request in github.requests] == [LATEST, moved]


@pytest.mark.parametrize(
    "target",
    [
        "http://api.github.com/repos/abandon-etc/GoDraw/releases/latest",
        "HTTP://api.github.com/latest",
        "ftp://api.github.com/latest",
        "file:///C:/Windows/win.ini",
    ],
)
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_fetching_follows_nothing_that_is_not_secure(github, target, status):
    github.answers[LATEST] = Answer(status, headers=(("Location", target),))
    # It would be read, if it was asked for.
    github.answers[target] = Answer(body=release("0.2.0"))
    with pytest.raises(OSError):
        fetch_latest()
    assert [request.url for request in github.requests] == [LATEST]


def test_fetching_gives_up_when_nothing_answers_in_time(github, monkeypatch):
    github.answers[LATEST] = Raw(hangs=True)
    monkeypatch.setattr(updates, "TIMEOUT_S", 0.2)
    errors = []

    def fetch():
        try:
            fetch_latest()
        except OSError as error:
            errors.append(error)

    # Not here, where the test would wait as long as it does.
    thread = threading.Thread(target=fetch, daemon=True)
    thread.start()
    thread.join(10)
    assert not thread.is_alive()
    assert len(errors) == 1


def test_fetching_reads_no_more_of_an_answer_than_the_limit(github, monkeypatch):
    # The rest never comes. Waiting for it would end in another error.
    head = b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n"
    github.answers[LATEST] = Raw(head + b"." * 101, hangs=True)
    monkeypatch.setattr(updates, "MAX_BYTES", 100)
    monkeypatch.setattr(updates, "TIMEOUT_S", 0.5)
    with pytest.raises(ValueError, match="too long"):
        fetch_latest()


@pytest.mark.parametrize(
    "data",
    [
        # The connection is closed at once.
        b"",
        b"nonsense\r\n\r\n",
        b"HTTP/1.1 200 OK\r\n",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\n{",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nz\r\n{}\r\n",
        b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{",
        b"HTTP/1.1 200 OK\r\n" + b"X: " + b"." * 100_000 + b"\r\n\r\n{}",
        b"HTTP/1.1 200 OK\r\n" + b"X: y\r\n" * 1000 + b"\r\n{}",
    ],
)
def test_fetching_fails_if_the_answer_is_cut_off_or_no_answer_of_a_server(
    github, data
):
    github.answers[LATEST] = Raw(data)
    # Nothing else, which what asks would not expect.
    with pytest.raises((OSError, ValueError)):
        fetch_latest()


def test_fetching_waits_ten_seconds_at_most():
    assert updates.TIMEOUT_S == 10


def test_fetching_uses_the_proxy_that_is_set_when_it_asks(github, monkeypatch):
    # GoDraw can run for days, and the user can turn a proxy on meanwhile.
    github.answers[LATEST] = Answer(body=release("0.2.0"))
    assert fetch_latest() == "0.2.0"
    other = FakeGitHub()
    try:
        other.answers[LATEST] = Answer(body=release("0.3.0"))
        for name, value in other.environment.items():
            monkeypatch.setenv(name, value)
        assert fetch_latest() == "0.3.0"
    finally:
        other.close()
    assert len(github.requests) == 1


# Downloading the installer of a release, and checking it.

INSTALLER = "https://github.com/abandon-etc/GoDraw/releases/download/v0.2.0/GoDraw-Setup-0.2.0.exe"
CHECKSUM = INSTALLER + ".sha256"
# Not text, and more than is read at once.
CONTENT = bytes(range(256)) * 1000 + b"\r\n\x1a end"


def checksum(content=CONTENT, name="GoDraw-Setup-0.2.0.exe"):
    """What packaging/build.py writes beside the installer."""
    return f"{hashlib.sha256(content).hexdigest()}  {name}\n".encode()


@pytest.fixture
def release_files(github):
    """A release 0.2.0 with its installer and the checksum of that."""
    github.answers[INSTALLER] = Answer(body=CONTENT)
    github.answers[CHECKSUM] = Answer(body=checksum())
    return github


def test_installer_is_at_the_address_that_github_gives_the_files_of_a_release():
    assert installer_url("0.2.0") == INSTALLER


def test_download_saves_the_installer_that_has_the_checksum(release_files, tmp_path):
    folder = tmp_path / "new folder"
    path = download_installer("0.2.0", folder)
    assert path == folder / "GoDraw-Setup-0.2.0.exe"
    assert path.read_bytes() == CONTENT
    # Nothing else is left there.
    assert list(folder.iterdir()) == [path]
    # The small file first, without which the large one is of no use.
    assert [request.url for request in release_files.requests] == [CHECKSUM, INSTALLER]
    for request in release_files.requests:
        assert request.method == "GET"
        assert request.headers == {
            "Host": "github.com",
            "User-Agent": f"GoDraw/{godraw.__version__}",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }


def test_download_follows_github_to_where_the_file_is(release_files, tmp_path):
    # Like GitHub, which keeps the files of the releases at another site.
    elsewhere = "https://release-assets.githubusercontent.com/files/1?key=abc"
    release_files.answers[INSTALLER] = Answer(302, headers=(("Location", elsewhere),))
    release_files.answers[elsewhere] = Answer(body=CONTENT)
    assert download_installer("0.2.0", tmp_path).read_bytes() == CONTENT
    urls = [request.url for request in release_files.requests]
    assert urls == [CHECKSUM, INSTALLER, elsewhere]


def test_download_follows_nothing_that_is_not_secure(release_files, tmp_path):
    elsewhere = "http://release-assets.githubusercontent.com/files/1"
    release_files.answers[INSTALLER] = Answer(302, headers=(("Location", elsewhere),))
    release_files.answers[elsewhere] = Answer(body=CONTENT)
    with pytest.raises(OSError):
        download_installer("0.2.0", tmp_path)
    assert [request.url for request in release_files.requests] == [CHECKSUM, INSTALLER]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "content",
    [
        CONTENT[:-1],
        CONTENT + b"\0",
        CONTENT.replace(b"end", b"END"),
        b"",
        b"<html>Sign in to the Wi-Fi</html>",
    ],
)
def test_installer_with_another_checksum_is_not_kept(release_files, tmp_path, content):
    release_files.answers[INSTALLER] = Answer(body=content)
    with pytest.raises(ValueError, match="checksum"):
        download_installer("0.2.0", tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "text",
    [
        b"",
        b"\n",
        b"not found",
        hashlib.sha256(CONTENT).hexdigest().encode(),
        checksum()[:-1],
        checksum() + b"\n",
        checksum().replace(b"  ", b" "),
        checksum().replace(b"  ", b" *"),
        # Of another file.
        checksum(name="GoDraw-Setup-0.2.1.exe"),
        checksum(name="godraw-setup-0.2.0.exe"),
        checksum(name="C:\\GoDraw-Setup-0.2.0.exe"),
        checksum().upper().replace(b"GODRAW-SETUP-0.2.0.EXE", b"GoDraw-Setup-0.2.0.exe"),
        b"0" + checksum(),
        checksum()[1:],
        b"g" + checksum()[1:],
        checksum() + checksum(),
        b"\xff\xfe" + checksum(),
        "\uff10".encode() + checksum()[1:],
        checksum() + b"x" * 2000,
    ],
)
def test_installer_is_not_asked_for_without_a_checksum_of_it(
    release_files, tmp_path, text
):
    release_files.answers[CHECKSUM] = Answer(body=text)
    with pytest.raises(ValueError):
        download_installer("0.2.0", tmp_path)
    assert [request.url for request in release_files.requests] == [CHECKSUM]
    assert list(tmp_path.iterdir()) == []


def test_checksum_may_end_like_a_file_of_windows(release_files, tmp_path):
    release_files.answers[CHECKSUM] = Answer(body=checksum().replace(b"\n", b"\r\n"))
    assert download_installer("0.2.0", tmp_path).read_bytes() == CONTENT


@pytest.mark.parametrize("missing", [CHECKSUM, INSTALLER])
@pytest.mark.parametrize("status", [403, 404, 500])
def test_download_fails_if_github_does_not_have_a_file(
    release_files, tmp_path, missing, status
):
    release_files.answers[missing] = Answer(status, b"no")
    with pytest.raises(OSError):
        download_installer("0.2.0", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_download_tells_how_far_it_is(release_files, tmp_path):
    steps = []
    download_installer("0.2.0", tmp_path, lambda done, total: steps.append((done, total)))
    size = len(CONTENT)
    assert steps[0] == (0, size) and steps[-1] == (size, size)
    done = [step[0] for step in steps]
    assert done == sorted(set(done)) and len(steps) > 3
    assert {step[1] for step in steps} == {size}


def test_download_tells_how_far_it_is_without_knowing_the_size(release_files, tmp_path):
    head = b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"
    release_files.answers[INSTALLER] = Raw(head + CONTENT)
    steps = []
    path = download_installer("0.2.0", tmp_path, lambda done, total: steps.append((done, total)))
    assert path.read_bytes() == CONTENT
    assert steps[0] == (0, None) and steps[-1] == (len(CONTENT), None)


def test_download_refuses_an_installer_that_says_it_is_too_large(
    release_files, tmp_path, monkeypatch
):
    monkeypatch.setattr(updates, "MAX_INSTALLER", len(CONTENT) - 1)
    steps = []
    with pytest.raises(ValueError, match="too large"):
        download_installer("0.2.0", tmp_path, lambda done, total: steps.append(done))
    # Before any of it is read.
    assert steps == [] and list(tmp_path.iterdir()) == []
    monkeypatch.setattr(updates, "MAX_INSTALLER", len(CONTENT))
    assert download_installer("0.2.0", tmp_path).read_bytes() == CONTENT


def test_download_stops_when_an_installer_gets_too_large(
    release_files, tmp_path, monkeypatch
):
    # It does not say how large it is.
    head = b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"
    release_files.answers[INSTALLER] = Raw(head + CONTENT)
    monkeypatch.setattr(updates, "MAX_INSTALLER", len(CONTENT) - 1)
    steps = []
    with pytest.raises(ValueError, match="too large"):
        download_installer("0.2.0", tmp_path, lambda done, total: steps.append(done))
    assert max(steps) < len(CONTENT) and list(tmp_path.iterdir()) == []


def test_limit_of_the_installer_is_far_above_its_size():
    assert updates.MAX_INSTALLER == 500_000_000


@pytest.mark.parametrize(
    "data",
    [
        b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(CONTENT) + CONTENT[:1000],
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3e8\r\n" + CONTENT[:900],
        b"nonsense\r\n\r\n",
        b"",
    ],
)
def test_download_that_is_cut_off_leaves_nothing(release_files, tmp_path, data):
    release_files.answers[INSTALLER] = Raw(data)
    with pytest.raises((OSError, ValueError)):
        download_installer("0.2.0", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_download_gives_up_when_nothing_comes_in_time(
    release_files, tmp_path, monkeypatch
):
    head = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(CONTENT)
    release_files.answers[INSTALLER] = Raw(head + CONTENT[:1000], hangs=True)
    monkeypatch.setattr(updates, "TIMEOUT_S", 0.3)
    errors = []

    def run():
        try:
            download_installer("0.2.0", tmp_path)
        except OSError as error:
            errors.append(error)

    # Not here, where the test would wait as long as it does.
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(10)
    assert not thread.is_alive() and len(errors) == 1
    assert list(tmp_path.iterdir()) == []


def test_download_replaces_what_an_earlier_one_left(release_files, tmp_path):
    name = "GoDraw-Setup-0.2.0.exe"
    (tmp_path / name).write_bytes(b"old")
    (tmp_path / (name + ".part")).write_bytes(b"a part that is longer than it" * 100_000)
    other = tmp_path / "GoDraw-Setup-0.1.9.exe"
    other.write_bytes(b"another one")
    path = download_installer("0.2.0", tmp_path)
    assert path.read_bytes() == CONTENT
    # Only what has its names.
    assert sorted(tmp_path.iterdir()) == [other, path]
    assert other.read_bytes() == b"another one"


def test_installer_that_fails_leaves_the_one_of_an_earlier_download_alone(
    release_files, tmp_path
):
    kept = tmp_path / "GoDraw-Setup-0.2.0.exe"
    kept.write_bytes(CONTENT)
    release_files.answers[INSTALLER] = Answer(body=b"another")
    with pytest.raises(ValueError, match="checksum"):
        download_installer("0.2.0", tmp_path)
    # It was checked when it was saved. Nothing is there under its name
    # that was not.
    assert list(tmp_path.iterdir()) == [kept] and kept.read_bytes() == CONTENT


@pytest.mark.parametrize("version", ["0.2", "v0.2.0", "0.2.0/../x", "", "latest"])
def test_nothing_is_downloaded_for_what_is_no_version(release_files, tmp_path, version):
    with pytest.raises(ValueError):
        download_installer(version, tmp_path)
    assert release_files.requests == [] and list(tmp_path.iterdir()) == []


def test_download_fails_if_the_folder_cannot_be_written(release_files, tmp_path):
    (tmp_path / "taken").write_bytes(b"a file")
    with pytest.raises(OSError):
        download_installer("0.2.0", tmp_path / "taken" / "folder")
    assert (tmp_path / "taken").read_bytes() == b"a file"


# Running the installer.


def test_installer_is_run_as_an_update_that_asks_nothing(tmp_path, monkeypatch):
    started = []

    def start(command, **options):
        started.append((command, options))

    monkeypatch.setattr(updates, "subprocess", SimpleNamespace(Popen=start))
    path = tmp_path / "GoDraw-update" / "GoDraw-Setup-1.3.0.exe"
    start_installer(path)
    ((command, options),) = started
    # It shows how far it is, cannot be stopped halfway, and never restarts
    # Windows. The last one lets it wait for GoDraw, and open it again
    # (packaging/godraw.iss).
    assert command == [path, "/SILENT", "/NOCANCEL", "/NORESTART", "/update=1"]
    assert command[1:] == list(updates.UPDATE)
    # Not in a folder that would be kept by that.
    assert options.pop("cwd") == tmp_path.anchor
    environment = options.pop("env")
    # Or the GoDraw that it opens would take itself for a part of this one.
    assert environment.pop("PYINSTALLER_RESET_ENVIRONMENT") == "1"
    assert environment == dict(os.environ)
    assert options == {}


def test_installer_that_cannot_be_run_is_an_error(tmp_path):
    with pytest.raises(OSError):
        start_installer(tmp_path / "missing" / "GoDraw-Setup-1.3.0.exe")
