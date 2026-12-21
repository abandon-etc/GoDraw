"""Asks GitHub which release of GoDraw is the latest, looks for a newer one
when the user asks, or by itself, downloads its installer and runs it (F26).

GitHub is only told the version of the GoDraw that asks. Of its answer,
only the version of the release is used, and whether the release has an
installer. An installer is only kept if it has the checksum that its
release has for it.
"""

import hashlib
import http.client
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

import godraw
from godraw.settings import Settings

REPOSITORY = "abandon-etc/GoDraw"
# GitHub answers this with its latest release that is no draft and no
# pre-release.
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
# Where the pages and the files of the releases are.
RELEASES = f"https://github.com/{REPOSITORY}/releases"
# For each part of asking, such as connecting.
TIMEOUT_S = 10
# What GitHub tells about a release is much shorter.
MAX_BYTES = 1_000_000
# A checksum is 64 letters, and the name of its file.
MAX_CHECKSUM = 1000
# The installer of a release is much smaller. And how much of it is read
# at a time.
MAX_INSTALLER = 500_000_000
CHUNK = 65536
# What GoDraw tells an installer that it runs to update itself: to ask
# nothing and show how far it is, not to let the user stop it halfway, and
# never to restart Windows. The last one lets it wait until GoDraw has
# ended, and open it again (packaging/godraw.iss).
UPDATE = "/SILENT", "/NOCANCEL", "/NORESTART", "/update=1"
# How long after its start GoDraw first looks by itself, how long after
# that it sees again whether it is time to ask, and how long an answer of
# GitHub is good for.
FIRST_S = 60
AGAIN_S = 3600
GOOD_S = 24 * 3600
# How often it looks whether the thread that asks has the answer.
POLL_MS = 100


def parse_version(text: object) -> tuple[int, int, int] | None:
    """Return the three numbers of a version like 0.1.0, or None for
    anything that is not written like that."""
    if not isinstance(text, str):
        return None
    if not re.fullmatch(r"\d+\.\d+\.\d+", text, re.ASCII):
        return None
    try:
        major, minor, patch = map(int, text.split("."))
    except ValueError:
        # Python reads no number that is this long.
        return None
    return major, minor, patch


def is_newer(version: str, than: str | None = None) -> bool:
    """Return whether this version is higher than that one, or than the one
    of this GoDraw. It is not if one of them is no version."""
    new = parse_version(version)
    old = parse_version(godraw.__version__ if than is None else than)
    return new is not None and old is not None and new > old


def installer_name(version: str) -> str:
    """Return the name that the installer of this version has in its
    release, which packaging/build.py gave it."""
    return f"GoDraw-Setup-{version}.exe"


def notes(version: str) -> str:
    """Return the page that says what is new in this version."""
    return f"{RELEASES}/tag/v{version}"


def installer_url(version: str) -> str:
    """Return where GitHub has the installer of this version. The checksum
    is there too, with .sha256 after it."""
    return f"{RELEASES}/download/v{version}/{installer_name(version)}"


def read_release(data: bytes) -> str:
    """Return the version of the release that GitHub tells this about.

    Raises ValueError if it is no release that GoDraw can install: one with
    a tag like v0.1.0 that is no draft and no pre-release, and that has the
    installer of this version and its checksum.
    """
    try:
        release = json.loads(data)
    except RecursionError as error:
        raise ValueError("too deep") from error
    if not isinstance(release, dict):
        raise ValueError("no release")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("no tag of a version")
    version = tag[1:]
    if parse_version(version) is None:
        raise ValueError("no version")
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("not released")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise ValueError("no files")
    # Not a set, because a name can be anything.
    names = [asset.get("name") for asset in assets if isinstance(asset, dict)]
    installer = installer_name(version)
    if installer not in names or installer + ".sha256" not in names:
        raise ValueError("no installer")
    return version


class _SecureRedirects(urllib.request.HTTPRedirectHandler):
    """Follows GitHub to another address only if that is as secure as the
    first one."""

    def redirect_request(self, request, file, code, message, headers, url):
        if not url.startswith("https://"):
            raise urllib.error.HTTPError(url, code, "not secure", headers, file)
        return super().redirect_request(request, file, code, message, headers, url)


def _open(url: str, accept: str | None = None) -> http.client.HTTPResponse:
    """Ask for what is at this address, and return the answer, which has to
    be closed. Only the version of this GoDraw is told."""
    headers = {"User-Agent": f"GoDraw/{godraw.__version__}"}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    # A new one each time, which has the proxy that Windows uses now.
    opener = urllib.request.build_opener(_SecureRedirects)
    return opener.open(request, timeout=TIMEOUT_S)


def _read(url: str, limit: int, accept: str | None = None) -> bytes:
    """Return what is at this address, which is not read if it is longer
    than the limit."""
    try:
        with _open(url, accept) as response:
            data = response.read(limit + 1)
    except http.client.HTTPException as error:
        # What answered is no server, or it stopped in the middle.
        raise OSError("no answer") from error
    if len(data) > limit:
        raise ValueError("too long")
    return data


def fetch_latest() -> str:
    """Ask GitHub, and return the version of the latest release.

    Raises OSError if GitHub cannot be reached, or has no release to tell
    about, and ValueError if GoDraw cannot install what it tells about, see
    read_release. This can take long, so it is not for the thread of the
    windows.
    """
    return read_release(_read(LATEST, MAX_BYTES, "application/vnd.github+json"))


def read_checksum(data: bytes, name: str) -> str:
    """Return the SHA-256 that this says the file of this name has. It is
    one line as sha256sum writes it, like packaging/build.py does. Raises
    ValueError for anything else."""
    line = re.fullmatch(r"([0-9a-f]{64})  (.+?)\r?\n", data.decode("ascii"))
    if not line or line[2] != name:
        raise ValueError("no checksum of the file")
    return line[1]


def download_installer(
    version: str,
    folder: Path,
    progress: Callable[[int, int | None], object] = lambda done, total: None,
) -> Path:
    """Download the installer of this version into the folder, and return
    where it is. It is only there, under its name, if it has the checksum
    that its release has for it.

    Raises OSError if GitHub cannot be reached or does not have the files,
    or if the folder cannot be written, and ValueError if there is no
    checksum, if the installer has another one, or if it is too large.
    progress is told how many bytes there are so far, and how many there
    will be, if GitHub says so. This takes long, so it is not for the thread
    of the windows.
    """
    if parse_version(version) is None:
        raise ValueError("no version")
    name, url = installer_name(version), installer_url(version)
    # First, because the installer is of no use without it.
    wanted = read_checksum(_read(url + ".sha256", MAX_CHECKSUM), name)
    folder.mkdir(parents=True, exist_ok=True)
    # Under another name until it is whole and checked.
    part = folder / (name + ".part")
    digest = hashlib.sha256()
    try:
        with _open(url) as response, open(part, "wb") as file:
            done, total = 0, response.length
            if total is not None and total > MAX_INSTALLER:
                raise ValueError("too large")
            progress(done, total)
            while chunk := response.read(CHUNK):
                done += len(chunk)
                if done > MAX_INSTALLER:
                    raise ValueError("too large")
                file.write(chunk)
                digest.update(chunk)
                progress(done, total)
        if digest.hexdigest() != wanted:
            raise ValueError("another checksum")
        part.replace(folder / name)
    except http.client.HTTPException as error:
        raise OSError("no answer") from error
    finally:
        part.unlink(missing_ok=True)
    return folder / name


def start_installer(path: Path) -> None:
    """Run the installer of a newer version, which waits until GoDraw has
    ended, and opens the new one then. Raises OSError if it cannot be run."""
    # The GoDraw that it opens is not a part of this one (PyInstaller).
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([path, *UPDATE], cwd=path.anchor, env=environment)


def default_folder() -> Path:
    """Return where installers are downloaded to, unless told otherwise: a
    folder of GoDraw among the temporary files of the user."""
    return Path(tempfile.gettempdir()) / "GoDraw-update"


class Updates(QObject):
    """Looks for a release that is newer than this GoDraw: when the user
    asks, and by itself once it was started, while the settings allow that.

    By itself, it first looks a minute after the start, so that GoDraw and
    Windows can start first. If GitHub does not answer, it tries again
    every hour, and says nothing. An answer is good for a day.

    version is the newer version that is known, if there is one. outcome
    says how the last check that the user asked for ended: "newer",
    "current" or "failed", or None while it asks, and once GitHub has
    answered a later look.

    It also downloads the installer of the newer version, when it is asked
    to, and removes those of before. progress is how many bytes of it are
    there, and how many there will be, if that is known. download_failed
    says that the last download did not give an installer.
    """

    # It began or ended to ask or to download, or knows something else now.
    changed = Signal()
    # It found, by itself, a newer version that the user was not told about.
    found = Signal(str)
    # The installer of this version is there, checked, at this path.
    downloaded = Signal(str, object)

    def __init__(
        self,
        settings: Settings,
        fetch: Callable[[], str] = fetch_latest,
        clock: Callable[[], float] = time.monotonic,
        load: Callable[..., Path] = download_installer,
        folder: Path | None = None,
    ):
        super().__init__()
        self._settings = settings
        self._fetch = fetch
        self._clock = clock
        self._load = load
        self._folder = folder
        self.downloading = False
        self.progress: tuple[int, int | None] | None = None
        self.download_failed = False
        # How far the thread that downloads is, and what it ended with: the
        # version, and where its installer is, or None if there is none.
        self._so_far: tuple[int, int | None] | None = None
        # Whether an installer is there that waits to be run.
        self._ready = False
        self._loads: queue.SimpleQueue[tuple[str, Path | None]] = queue.SimpleQueue()
        self.checking = False
        self.version: str | None = None
        self.outcome: str | None = None
        # Whether the user waits for the answer.
        self._asked = False
        # When GitHub last answered, if it has.
        self._answered: float | None = None
        # What the thread found: a version, or None if it found none. Not a
        # signal, which a thread would send to what may be gone at the end.
        self._answers: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        self._poll = QTimer(self, interval=POLL_MS)
        self._poll.timeout.connect(self._take)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._look)

    def start(self) -> None:
        """Look by itself from now on."""
        self._timer.start(round(FIRST_S * 1000))

    def check(self) -> None:
        """Ask GitHub now, for the user. This does not wait for the answer:
        changed tells when it is there."""
        self._asked = True
        self.outcome = None
        self._ask()

    def download(self) -> None:
        """Download the installer of the newer version, if one is known.
        This does not wait for it: changed tells how far it is, and
        downloaded that it is there."""
        if self.version is None or self.downloading:
            return
        folder = self._folder or default_folder()
        self.downloading = True
        self.download_failed = False
        self.progress = self._so_far = None
        threading.Thread(
            target=self._download, args=(self.version, folder), daemon=True
        ).start()
        self._poll.start()
        self.changed.emit()

    def _download(self, version: str, folder: Path) -> None:
        path = None
        try:
            path = self._load(version, folder, self._note)
        except (OSError, ValueError):
            pass
        finally:
            self._loads.put((version, path))

    def _note(self, done: int, total: int | None) -> None:
        self._so_far = (done, total)

    def _look(self) -> None:
        self._timer.start(round(AGAIN_S * 1000))
        self._tidy()
        settings = self._settings
        # Settings that could not be read are not the user's, who may have
        # turned this off.
        if not (settings.readable and settings.update_check):
            return
        last = self._answered
        if last is None or self._clock() - last >= GOOD_S:
            self._ask()

    def _tidy(self) -> None:
        """Remove the installers of before. The one that opened this GoDraw
        has ended by the time GoDraw first looks. One that is still used
        stays until the next time."""
        # Not the one that is being downloaded, or that waits to be run.
        if not (self.downloading or self._ready):
            shutil.rmtree(self._folder or default_folder(), ignore_errors=True)

    def _ask(self) -> None:
        if not self.checking:
            self.checking = True
            # Not in this thread: the windows would not answer meanwhile.
            # And it does not keep GoDraw from exiting.
            threading.Thread(target=self._run, daemon=True).start()
            self._poll.start()
        self.changed.emit()

    def _run(self) -> None:
        version = None
        try:
            version = self._fetch()
        except (OSError, ValueError):
            pass
        finally:
            # Also after a mistake in the code, which is still reported.
            self._answers.put(version)

    def _take(self) -> None:
        self._take_answer()
        self._take_installer()
        if not (self.checking or self.downloading):
            self._poll.stop()

    def _take_installer(self) -> None:
        if not self.downloading:
            return
        try:
            version, path = self._loads.get_nowait()
        except queue.Empty:
            if self.progress != self._so_far:
                self.progress = self._so_far
                self.changed.emit()
            return
        self.downloading = False
        self.progress = None
        self.download_failed = path is None
        self._ready = path is not None
        self.changed.emit()
        if path:
            self.downloaded.emit(version, path)

    def _take_answer(self) -> None:
        try:
            latest = self._answers.get_nowait()
        except queue.Empty:
            return
        self.checking = False
        asked, self._asked = self._asked, False
        if latest is None:
            if asked:
                self.outcome = "failed"
        else:
            self._answered = self._clock()
            self.version = latest if is_newer(latest) else None
            self.outcome = None
            if asked:
                self.outcome = "newer" if self.version else "current"
            self._tell(asked)
        self.changed.emit()

    def _tell(self, asked: bool) -> None:
        """Note that the user is told about the newer version, and tell it
        if the user did not ask, and is not told on the page."""
        settings = self._settings
        if self.version is None or self.version == settings.update_notified:
            return
        # Saving a setting also saves the others, which are not the user's
        # if they could not be read.
        if settings.readable:
            settings.update_notified = self.version
        if not asked:
            self.found.emit(self.version)
