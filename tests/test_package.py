"""What a folder that build.py built has, that it starts, and what its
installer does (F25).

Only with GODRAW_PACKAGE set to the out folder that was given to
packaging/build.py, since building takes minutes. The installer is built
again for the tests, with names of their own, and installs into folders of
the tests. It adds an entry to the programs of the user while it is
installed, which the user agreed to.
"""

import ctypes
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import uuid
import winreg
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from godraw import autostart, running, strings
from godraw.file_lock import FileLock
from godraw.uninstall import find_uninstaller

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "src" / "godraw"
PACKAGE = os.environ.get("GODRAW_PACKAGE")
pytestmark = pytest.mark.skipif(not PACKAGE, reason="no GODRAW_PACKAGE")
kernel32 = ctypes.WinDLL("kernel32")
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
# Same as in build.py, which is not imported here, so that a change there
# cannot hide what the folder has.
LEFT_OUT = (
    "PySide6/opengl32sw.dll",
    "PySide6/Qt6OpenGL.dll",
    "PySide6/Qt6Pdf.dll",
    "PySide6/Qt6Qml.dll",
    "PySide6/Qt6Quick.dll",
    "PySide6/Qt6VirtualKeyboard.dll",
    "PySide6/plugins/generic",
    "PySide6/plugins/imageformats/qgif.dll",
    "PySide6/plugins/imageformats/qicns.dll",
    "PySide6/plugins/imageformats/qjpeg.dll",
    "PySide6/plugins/imageformats/qpdf.dll",
    "PySide6/plugins/imageformats/qtga.dll",
    "PySide6/plugins/imageformats/qtiff.dll",
    "PySide6/plugins/imageformats/qwbmp.dll",
    "PySide6/plugins/imageformats/qwebp.dll",
    "PySide6/plugins/networkinformation",
    "PySide6/plugins/platforminputcontexts",
    "PySide6/plugins/tls",
    "PySide6/translations",
    "libcrypto-3-x64.dll",
    "libssl-3-x64.dll",
)


@pytest.fixture
def folder():
    return Path(PACKAGE) / "dist" / "GoDraw"


def test_folder_has_every_file_that_godraw_reads(folder):
    files = [
        path
        for path in SOURCE.rglob("*")
        if path.is_file() and path.suffix != ".py" and "__pycache__" not in path.parts
    ]
    # Also the licenses of the fonts.
    assert {"logo.png", "icons.json", "ARPHICPL.TXT", "ZenKurenaido-OFL.txt"} <= {
        path.name for path in files
    }
    for path in files:
        copy = folder / "_internal" / "godraw" / path.relative_to(SOURCE)
        assert copy.read_bytes() == path.read_bytes(), path


def test_folder_has_only_the_plugins_of_qt_that_godraw_uses(folder):
    plugins = folder / "_internal" / "PySide6" / "plugins"
    found = {path.relative_to(plugins).as_posix() for path in plugins.rglob("*.dll")}
    # The others would need notices of their own.
    assert found == {
        "iconengines/qsvgicon.dll",
        "imageformats/qico.dll",
        "imageformats/qsvg.dll",
        "platforms/qwindows.dll",
        "styles/qmodernwindowsstyle.dll",
    }


def test_folder_has_the_licenses_as_they_are_in_the_project(folder):
    names = ["LICENSE", "THIRD-PARTY-NOTICES.md"]
    names += [f"licenses/{path.name}" for path in (PROJECT / "licenses").iterdir()]
    for name in names:
        assert (folder / name).read_bytes() == (PROJECT / name).read_bytes(), name


def test_folder_has_what_qt_needs_and_not_what_godraw_never_uses(folder):
    internal = folder / "_internal"
    for needed in ("Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Network.dll"):
        assert (internal / "PySide6" / needed).is_file(), needed
    assert (internal / "PySide6" / "plugins" / "platforms" / "qwindows.dll").is_file()
    for name in LEFT_OUT:
        assert not (internal / name).exists(), name


def test_program_has_the_logo_as_its_icon(app, folder):
    shell32 = ctypes.WinDLL("shell32")
    shell32.ExtractIconExW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    user32 = ctypes.WinDLL("user32")
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    exe = str(folder / "GoDraw.exe")
    assert shell32.ExtractIconExW(exe, -1, None, None, 0) == 1
    icon = wintypes.HICON()
    assert shell32.ExtractIconExW(exe, 0, ctypes.byref(icon), None, 1) == 1
    try:
        image = QImage.fromHICON(icon.value).convertToFormat(QImage.Format.Format_RGB32)
    finally:
        user32.DestroyIcon(icon)
    logo = QImage(str(SOURCE / "logo.png")).scaled(
        image.size(),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_RGB32)
    # Not the icon of PyInstaller, which is used without one.
    differences = [
        abs(a - b)
        for x in range(image.width())
        for y in range(image.height())
        for a, b in zip(image.pixelColor(x, y).getRgb(), logo.pixelColor(x, y).getRgb())
    ]
    assert sum(differences) / len(differences) < 8


def test_program_opens_no_window_for_text(folder):
    # Like pythonw.exe: the subsystem in the header of the program is that of
    # Windows, not of the console.
    data = (folder / "GoDraw.exe").read_bytes()
    (header,) = struct.unpack_from("<I", data, 0x3C)
    assert data[header : header + 4] == b"PE\0\0"
    (subsystem,) = struct.unpack_from("<H", data, header + 4 + 20 + 68)
    assert subsystem == 2


def started_with_windows() -> bool:
    """Return whether Windows starts a GoDraw for the user, which is only
    read."""
    try:
        access = winreg.KEY_QUERY_VALUE
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY, 0, access) as key:
            winreg.QueryValueEx(key, autostart.NAME)
    except FileNotFoundError:
        return False
    return True


def test_program_starts_and_opens_again(folder, tmp_path):
    # A GoDraw that starts lets Windows start itself instead of the one that
    # Windows starts so far, which would then be this one of the tests. It
    # writes nothing if there is none.
    if started_with_windows():
        pytest.skip("Windows starts a GoDraw, which this one would replace")
    # Not only letters of English, like in the names of many users.
    root = tmp_path / "用户 Local"
    command = [
        sys.executable,
        str(Path(__file__).with_name("hidden_desktop.py")),
        sys.executable,
        str(Path(__file__).with_name("package_probe.py")),
        str(folder / "GoDraw.exe"),
        str(root),
    ]
    result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stderr
    assert not started_with_windows()
    lines = dict(line.split(" ", 1) for line in result.stdout.splitlines())
    # The floating window, and no message about a failed start.
    first = eval(lines["first"])
    assert ("Qt6120QWindowToolSaveBits", "GoDraw") in first, first
    assert not [window for window in first if window[0] == "#32770"], first
    # The second one only opened the main window of the first.
    assert lines["second"] == "0"
    assert ("Qt6120QWindowIcon", "GoDraw") in eval(lines["opened"])
    assert lines["running"] == "True"
    assert {"records.db", "settings.ini"} <= set(eval(lines["files"]))
    # It still reads nothing that the user does.
    settings = (root / "GoDraw" / "settings.ini").read_text(encoding="utf-8")
    assert "automatic_timing=false" in settings


# The installer. One of the tests, with names of its own, so that it never
# touches what a real GoDraw installed, nor what starts with Windows.
TEST_ID = "0E22E7CE-7110-4E53-B067-447691DC720E"
UNINSTALL = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{{{TEST_ID}}}_is1"
TEST_KEY = r"Software\GoDraw Tests"
TEST_RUN_KEY = TEST_KEY + r"\Run"
HIDDEN = Path(__file__).with_name("hidden_desktop.py")


def load_build():
    spec = importlib.util.spec_from_file_location("build", PROJECT / "packaging" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    """The installer of the built folder, built for the tests."""
    build = load_build()
    into = tmp_path_factory.mktemp("setup")
    mutex = f"GoDraw-test-{uuid.uuid4()}"
    defines = {
        "AppId": "{{" + TEST_ID + "}",
        "Name": "GoDraw Test",
        "Mutex": mutex,
        "RunKey": TEST_RUN_KEY,
        "RunName": "GoDraw Test",
    }
    result = subprocess.run(
        build.iscc_command(Path(PACKAGE), defines, into), capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
    # For a GoDraw that the installer would start by mistake: it would keep
    # its records there instead of with the real ones.
    home = tmp_path_factory.mktemp("home")
    exe = into / f"GoDraw-Setup-{build.version()}.exe"
    yield SimpleNamespace(exe=exe, mutex=mutex, home=home)
    # What a test that failed left behind.
    for key in (UNINSTALL, TEST_KEY):
        subprocess.run(["reg", "delete", rf"HKCU\{key}", "/f"], capture_output=True)
    assert not (home / "GoDraw").exists()


def hidden(setup, *command):
    """Run it on a hidden desktop, where nobody sees a window that it might
    show, and return its exit code."""
    command = [sys.executable, str(HIDDEN), *map(str, command)]
    environment = dict(os.environ, LOCALAPPDATA=str(setup.home))
    return subprocess.run(command, capture_output=True, timeout=60, env=environment).returncode


def install(setup, folder, *options):
    # Without shortcuts, which would be in the real Start menu.
    options = "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/TASKS=", *options
    return hidden(setup, setup.exe, *options, f"/DIR={folder}")


def uninstall(setup, folder, tmp_path, *options, program="unins000.exe"):
    """Return whether it was uninstalled. The uninstaller starts a copy of
    itself, which does it, and ends before that."""
    log = tmp_path / f"uninstall-{uuid.uuid4()}.log"
    options = "/VERYSILENT", "/SUPPRESSMSGBOXES", f"/LOG={log}", *options
    code = hidden(setup, folder / program, *options)
    start = time.monotonic()
    while time.monotonic() - start < 30:
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        if "Log closed." in text:
            return code == 0 and "Uninstallation process succeeded." in text
        time.sleep(0.2)
    raise TimeoutError(log)


def registered():
    """Return where Windows says that the test GoDraw is installed, or None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL) as key:
            return winreg.QueryValueEx(key, "InstallLocation")[0]
    except FileNotFoundError:
        return None


def start_menu():
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def test_installer_puts_godraw_where_it_is_chosen(setup, tmp_path):
    folder = tmp_path / "程序 位置" / "app"
    assert install(setup, folder) == 0
    assert (folder / "GoDraw.exe").is_file()
    assert (folder / "_internal" / "godraw" / "logo.png").is_file()
    assert registered() == f"{folder}\\"
    assert not (start_menu() / "GoDraw Test.lnk").exists()
    assert uninstall(setup, folder, tmp_path)
    assert not folder.exists() and registered() is None


@pytest.mark.parametrize("place", ["beside the records", "with the records"])
def test_update_and_uninstall_leave_the_records(setup, tmp_path, place):
    data = tmp_path / "GoDraw"
    records = {
        "records.db": b"records",
        "settings.ini": b"[General]\n",
        "backups/2026-12-18/records.db": b"backup",
    }
    for name, content in records.items():
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_bytes(content)
    folder = data / "app" if place == "beside the records" else data
    assert install(setup, folder) == 0
    # A file of an older version, which this one does not have.
    (folder / "_internal" / "old.dll").write_bytes(b"old")
    assert install(setup, folder) == 0
    assert (folder / "GoDraw.exe").is_file()
    assert not (folder / "_internal" / "old.dll").exists()
    assert uninstall(setup, folder, tmp_path)
    assert not (folder / "GoDraw.exe").exists() and not (folder / "_internal").exists()
    for name, content in records.items():
        assert (data / name).read_bytes() == content, name


def test_installer_and_uninstaller_wait_until_godraw_has_quit(setup, tmp_path):
    folder = tmp_path / "app"
    handle = running.mark_running(setup.mutex)
    try:
        assert install(setup, folder) != 0
        assert not (folder / "GoDraw.exe").exists()
    finally:
        kernel32.CloseHandle(handle)
    assert install(setup, folder) == 0
    handle = running.mark_running(setup.mutex)
    try:
        assert not uninstall(setup, folder, tmp_path)
        assert (folder / "GoDraw.exe").is_file()
    finally:
        kernel32.CloseHandle(handle)
    assert uninstall(setup, folder, tmp_path)


@pytest.mark.parametrize("own", ["this copy", "this copy in other letters", "another copy"])
def test_uninstaller_only_stops_this_godraw_from_starting_with_windows(setup, tmp_path, own):
    folder = tmp_path / "app"
    assert install(setup, folder) == 0
    # As GoDraw writes it, also when it was started from a path that was typed
    # in other letters, or as another copy of GoDraw does.
    target = {
        "this copy": folder / "GoDraw.exe",
        "this copy in other letters": Path(str(folder / "GoDraw.exe").upper()),
        "another copy": Path(r"C:\Other\GoDraw-stable\GoDraw.pyw"),
    }[own]
    command = subprocess.list2cmdline([str(target)])
    subprocess.run(
        ["reg", "add", rf"HKCU\{TEST_RUN_KEY}", "/v", "GoDraw Test", "/d", command, "/f"],
        capture_output=True,
        check=True,
    )
    assert uninstall(setup, folder, tmp_path)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_RUN_KEY) as key:
            left = winreg.QueryValueEx(key, "GoDraw Test")[0]
    except FileNotFoundError:
        left = None
    assert left == (command if own == "another copy" else None)
    subprocess.run(["reg", "delete", rf"HKCU\{TEST_KEY}", "/f"], capture_output=True)


# What GoDraw keeps, with settings that let it read nothing, in case that it
# would start instead of only moving this.
RECORDS = {
    "records.db": b"records",
    "settings.ini": b'[General]\nautomatic_timing=false\nprograms="[]"\n',
    "backups/2026-12-19/records.db": b"copy",
}


@pytest.fixture
def records(setup):
    """The folder where GoDraw keeps its records, for the tests."""
    if started_with_windows():
        pytest.skip("Windows starts a GoDraw, which this one could replace")
    data = setup.home / "GoDraw"
    for name, content in RECORDS.items():
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_bytes(content)
    yield data
    shutil.rmtree(data, ignore_errors=True)
    taken_from_the_bin(data)


def files(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def taken_from_the_bin(folder):
    """Remove what was in this folder from the recycle bin of the user, and
    return it. Everything else in there stays, and is not looked at: only
    where each item was is read."""
    taken = {}
    for owner in Path(folder.drive + "/$Recycle.Bin").iterdir():
        try:
            infos = list(owner.glob("$I*"))
        except OSError:
            # The one of another user.
            continue
        for info in infos:
            data = info.read_bytes()
            (length,) = struct.unpack_from("<i", data, 24)
            path = Path(data[28 : 28 + 2 * length].decode("utf-16-le").rstrip("\0"))
            if path.parent != folder:
                continue
            item = info.with_name("$R" + info.name[2:])
            if item.is_dir():
                taken |= {f"{path.name}/{name}": c for name, c in files(item).items()}
                shutil.rmtree(item)
            else:
                taken[path.name] = item.read_bytes()
                item.unlink()
            info.unlink()
    return taken


def answer(setup, folder, tmp_path, answers, *options):
    """Uninstall it while somebody answers, and return what was asked, and
    whether it was uninstalled."""
    log = tmp_path / f"uninstall-{uuid.uuid4()}.log"
    probe = Path(__file__).with_name("uninstall_probe.py")
    command = [sys.executable, str(HIDDEN), sys.executable, str(probe), str(log)]
    command += [answers, str(folder / "unins000.exe"), f"/LOG={log}", *options]
    environment = dict(os.environ, LOCALAPPDATA=str(setup.home), PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        command, capture_output=True, encoding="utf-8", timeout=60, env=environment
    )
    assert result.returncode == 0, result.stderr
    *boxes, left = result.stdout.splitlines()
    assert left == "answers left 0", result.stdout
    text = log.read_text(encoding="utf-8", errors="replace")
    asked = [eval(box.removeprefix("box ")) for box in boxes]
    return asked, "Uninstallation process succeeded." in text


@pytest.mark.parametrize("options", [[], ["/records=keep"]])
def test_uninstaller_keeps_the_records_unless_told(setup, tmp_path, records, options):
    folder = tmp_path / "app"
    assert install(setup, folder) == 0
    assert uninstall(setup, folder, tmp_path, *options)
    assert not folder.exists()
    assert files(records) == RECORDS


@pytest.mark.parametrize("others", [{}, {"notes.txt": b"of the user"}])
@pytest.mark.parametrize("place", [".", "app"])
def test_uninstaller_moves_the_records_to_the_recycle_bin(
    setup, tmp_path, records, place, others
):
    # With the program in the same folder, or in it, where it usually is.
    for name, content in others.items():
        (records / name).write_bytes(content)
    folder = records / place
    assert install(setup, folder) == 0
    assert uninstall(setup, folder, tmp_path, "/records=discard")
    assert taken_from_the_bin(records) == RECORDS
    # The folder goes too, if nothing else is in it.
    assert records.exists() == bool(others)
    assert not others or files(records) == others
    assert not (records / "app").exists()


def test_uninstaller_waits_for_the_godraw_that_started_it(setup, tmp_path, records):
    folder = tmp_path / "app"
    assert install(setup, folder) == 0
    handle = running.mark_running(setup.mutex)
    # Long after it has started.
    end = threading.Timer(3, kernel32.CloseHandle, [handle])
    end.start()
    start = time.monotonic()
    assert uninstall(setup, folder, tmp_path, "/records=keep")
    assert time.monotonic() - start > 2.5
    end.join()


# The IDs of the buttons. A box with only OK has the one of Cancel. Those for
# the records have texts of their own.
OK = CANCEL = "2"
YES, NO = "6", "7"
KEEP, RECYCLE = "保留", "移到回收站"


def test_nothing_happens_while_the_godraw_that_started_it_still_runs(
    setup, tmp_path, records
):
    folder = tmp_path / "app"
    assert install(setup, folder, "/LANG=zh") == 0
    handle = running.mark_running(setup.mutex)
    options = "/SILENT", "/records=discard"
    start = time.monotonic()
    try:
        asked, done = answer(setup, folder, tmp_path, CANCEL, *options)
    finally:
        kernel32.CloseHandle(handle)
    # It waits, and then asks the user to quit GoDraw.
    assert time.monotonic() - start > 10
    (texts,) = asked
    assert any("GoDraw Test 当前正在运行" in text for text in texts), texts
    assert not done and registered() == f"{folder}\\"
    assert (folder / "GoDraw.exe").is_file()
    assert files(records) == RECORDS
    assert uninstall(setup, folder, tmp_path)


@pytest.mark.parametrize("kept", [True, False])
def test_windows_lets_the_user_keep_the_records_or_not(setup, tmp_path, records, kept):
    folder = tmp_path / "app"
    assert install(setup, folder, "/LANG=zh") == 0
    answers = f"{YES},{KEEP if kept else RECYCLE},{OK}"
    (first, second, last), done = answer(setup, folder, tmp_path, answers)
    assert done and not folder.exists()
    assert "卸载 GoDraw Test？" in first
    # The question itself is not in a window of its own. The Enter key keeps
    # them.
    assert {KEEP, RECYCLE} <= set(second) and second[0] == KEEP
    assert "GoDraw Test 已卸载" in last
    assert taken_from_the_bin(records) == ({} if kept else RECORDS)
    assert (files(records) if records.exists() else {}) == (RECORDS if kept else {})


def test_nothing_happens_if_the_user_does_not_uninstall_it(setup, tmp_path, records):
    folder = tmp_path / "app"
    assert install(setup, folder) == 0
    asked, done = answer(setup, folder, tmp_path, NO)
    assert len(asked) == 1 and not done
    assert (folder / "GoDraw.exe").is_file()
    assert files(records) == RECORDS
    assert uninstall(setup, folder, tmp_path)


@pytest.mark.parametrize("started_by", ["GoDraw", "Windows"])
def test_user_is_told_if_the_records_could_not_be_moved(
    setup, tmp_path, records, started_by
):
    folder = tmp_path / "app"
    assert install(setup, folder, "/LANG=zh") == 0
    # Another GoDraw uses them.
    lock = FileLock(records / "records.db.lock")
    if started_by == "GoDraw":
        # Which has asked the rest.
        answers, options = [], ["/SILENT", "/records=discard"]
    else:
        answers, options = [YES, RECYCLE], []
    try:
        every = ",".join([*answers, OK, OK])
        asked, done = answer(setup, folder, tmp_path, every, *options)
    finally:
        lock.release()
    failed, last = asked[len(answers) :]
    text = f"移到回收站失败\r\n\r\n文件可能被其他程序占用，仍在：{records}"
    assert text in failed
    assert "GoDraw Test 已卸载" in last
    assert done and not folder.exists()
    assert taken_from_the_bin(records) == {}
    assert files(records) == RECORDS | {"records.db.lock": b""}


def test_installed_godraw_finds_its_own_uninstaller(setup, tmp_path):
    folder = tmp_path / "apps of the user"
    folder.mkdir()
    # Another program has been there before, with an installer of this kind.
    others = {"unins000.exe": b"another program", "unins000.dat": b"its files"}
    for name, content in others.items():
        (folder / name).write_bytes(content)
    assert install(setup, folder) == 0
    program = str(folder / "GoDraw.exe")
    assert find_uninstaller(program, True) == folder / "unins001.exe"
    assert uninstall(setup, folder, tmp_path, program="unins001.exe")
    assert files(folder) == others
    assert find_uninstaller(program, True) is None


@pytest.mark.parametrize("answer", ["keep", "discard"])
def test_installed_godraw_uninstalls_itself(setup, tmp_path, records, answer):
    # It does not wait for this GoDraw, which has the mutex of a real one, and
    # not that of the tests. Another test lets it wait.
    folder = tmp_path / "app"
    assert install(setup, folder, "/LANG=en") == 0
    # One that it can open. Each look has a question of its own.
    (records / "records.db").unlink()
    style = {"keep": b"windows", "discard": b"godraw"}[answer]
    with open(records / "settings.ini", "ab") as file:
        file.write(b"language=en\nstyle=" + style + b"\n")
    script = Path(__file__).with_name("uninstall_itself.ps1")
    texts = strings.load("en")
    names = "page.general", "general.uninstall", "general.uninstall_button"
    command = [sys.executable, str(HIDDEN), "powershell", "-NoProfile"]
    command += ["-ExecutionPolicy", "Bypass", "-File", str(script)]
    command += [str(folder / "GoDraw.exe"), str(records / "records.db"), answer]
    command += [texts[name] for name in (*names, "general.uninstall_discard")]
    environment = dict(os.environ, LOCALAPPDATA=str(setup.home))
    # Its windows are real.
    environment.pop("QT_QPA_PLATFORM")
    result = subprocess.run(
        command, capture_output=True, encoding="utf-8", timeout=60, env=environment
    )
    assert result.returncode == 0, result.stdout + result.stderr
    ended, box = result.stdout.splitlines()
    assert ended == "godraw 0" and "GoDraw Test was uninstalled" in box
    assert not folder.exists() and registered() is None
    discarded = taken_from_the_bin(records)
    kept, gone = (files(records), discarded) if answer == "keep" else (discarded, {})
    assert {"records.db", *list(RECORDS)[1:]} <= kept.keys() and gone == {}
    assert records.exists() == (answer == "keep")
