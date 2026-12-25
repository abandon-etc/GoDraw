"""How GoDraw is built into a folder that runs without Python, and its
installer (F25). What a built folder has, and what the installer does, is in
test_package.py."""

import importlib.util
import re
import struct
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QImage, QImageReader

from godraw import autostart, running, strings, uninstall, updates
from godraw.strings import STRINGS

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build", PROJECT / "packaging" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def test_version_is_the_one_of_the_project():
    with open(PROJECT / "pyproject.toml", "rb") as file:
        wanted = tomllib.load(file)["project"]["version"]
    assert build.version() == wanted
    assert re.fullmatch(r"\d+\.\d+\.\d+", build.version())
    # Which GoDraw knows too, to tell whether a release is newer (F26).
    import godraw

    assert godraw.__version__ == wanted


def test_icon_has_the_logo_at_every_size(app, tmp_path):
    out = tmp_path / "GoDraw.ico"
    build.write_ico(build.LOGO, build.ICON_SIZES, out)
    reader = QImageReader(str(out))
    assert reader.imageCount() == len(build.ICON_SIZES) == 6
    sizes = []
    for index in range(reader.imageCount()):
        assert reader.jumpToImage(index)
        image = reader.read()
        assert not image.isNull()
        sizes.append(image.width())
        assert image.height() == image.width()
    assert sizes == [16, 24, 32, 48, 64, 256]


def test_entries_of_the_icon_say_which_picture_is_which(app, tmp_path):
    # Windows chooses a picture by these, not by the pictures themselves.
    out = tmp_path / "GoDraw.ico"
    build.write_ico(build.LOGO, build.ICON_SIZES, out)
    data = out.read_bytes()
    assert struct.unpack_from("<HHH", data, 0) == (0, 1, 6)
    place = 6 + 16 * 6
    for index, size in enumerate((16, 24, 32, 48, 64, 256)):
        entry = struct.unpack_from("<BBBBHHII", data, 6 + 16 * index)
        width, height, colors, reserved, planes, bits, length, offset = entry
        # 0 means 256.
        assert (width, height) == (size % 256, size % 256)
        assert (colors, reserved, planes, bits) == (0, 0, 1, 32)
        # Each picture right after the one before.
        assert offset == place
        picture = data[offset : offset + length]
        assert picture.startswith(b"\x89PNG\r\n\x1a\n")
        image = QImage.fromData(picture, "PNG")
        assert image.width() == image.height() == size
        place += length
    assert place == len(data)


def test_icon_is_not_written_from_what_cannot_be_read(app, tmp_path):
    broken = tmp_path / "logo.png"
    broken.write_bytes(b"not a picture")
    with pytest.raises(ValueError):
        build.write_ico(broken, (16,), tmp_path / "GoDraw.ico")
    assert not (tmp_path / "GoDraw.ico").exists()


def test_only_what_godraw_never_uses_is_left_out():
    entries = [
        ("PySide6\\opengl32sw.dll", "", "BINARY"),
        ("PySide6\\Qt6Quick.dll", "", "BINARY"),
        ("PySide6\\plugins\\tls\\qschannelbackend.dll", "", "BINARY"),
        ("PySide6\\translations\\qtbase_zh_CN.qm", "", "DATA"),
        ("PySide6\\Qt6Core.dll", "", "BINARY"),
        ("PySide6\\plugins\\platforms\\qwindows.dll", "", "BINARY"),
        ("godraw\\fonts\\Schoolbell-Regular.ttf", "", "DATA"),
    ]
    assert [e[0] for e in build.kept(entries)] == [
        "PySide6\\Qt6Core.dll",
        "PySide6\\plugins\\platforms\\qwindows.dll",
        "godraw\\fonts\\Schoolbell-Regular.ttf",
    ]


def test_no_part_of_qt_that_godraw_imports_is_left_out():
    used = set()
    for path in (PROJECT / "src" / "godraw").glob("*.py"):
        used |= set(re.findall(r"PySide6\.Qt(\w+)", path.read_text(encoding="utf-8")))
    assert {"Core", "Gui", "Widgets", "Network"} <= used
    entries = [(f"PySide6\\Qt6{name}.dll", "", "BINARY") for name in sorted(used)]
    assert build.kept(entries) == entries


def test_nothing_is_built_into_the_project(tmp_path, monkeypatch):
    for inside in (PROJECT, PROJECT / "dist", PROJECT / "packaging" / "out"):
        with pytest.raises(ValueError):
            build.pyinstaller_command(inside)
    # Also when it is given from the folder of the project.
    monkeypatch.chdir(PROJECT)
    with pytest.raises(ValueError):
        build.pyinstaller_command(Path("out"))
    command = build.pyinstaller_command(tmp_path / "out")
    out = (tmp_path / "out").resolve()
    after = {command[i]: command[i + 1] for i in range(len(command) - 1)}
    assert after["--distpath"] == str(out / "dist")
    assert after["--workpath"] == str(out / "work")
    assert after["--icon"] == str(out / "GoDraw.ico")
    assert str(PROJECT / "packaging" / "godraw.spec") in command


ISS = (PROJECT / "packaging" / "godraw.iss").read_text(encoding="utf-8-sig")


def defined(name):
    """Return what the script of the installer defines for this name, if the
    tests do not."""
    (value,) = re.findall(rf'#ifndef {name}\n  #define {name} "(.*)"\n#endif', ISS)
    return value


def setting(name):
    (value,) = re.findall(rf"^{name}=(.*)$", ISS, re.MULTILINE)
    return value


def test_installer_knows_the_names_that_godraw_uses():
    assert defined("Mutex") == running.MUTEX
    assert defined("RunKey") == autostart.RUN_KEY
    assert defined("RunName") == autostart.NAME
    assert defined("Name") == STRINGS["app.name"] == "GoDraw"
    # What GoDraw tells the uninstaller when it starts it.
    assert "{param:records}" in ISS and "Records = 'discard'" in ISS
    # What GoDraw tells the installer when it updates itself.
    assert ISS.count("{param:update}") == 1 and "/update=1" in updates.UPDATE
    # What lets GoDraw.exe only move the records, instead of starting.
    assert ISS.count(f"'{uninstall.DISCARD}'") == 1
    # Like the ID that GoDraw gives itself, so that the taskbar groups them.
    assert ISS.count('AppUserModelID: "GoDraw"') == 2


def test_installer_is_for_the_user_beside_the_records():
    assert setting("PrivilegesRequired") == "lowest"
    assert setting("DefaultDirName") == "{#DefaultDir}"
    assert defined("DefaultDir") == r"{localappdata}\GoDraw\app"
    assert setting("DisableDirPage") == "no"
    assert setting("UsePreviousAppDir") == "yes"


def test_installer_never_closes_godraw():
    assert setting("AppMutex") == "{#Mutex}"
    assert setting("CloseApplications") == "no"
    assert setting("RestartApplications") == "no"


def test_installer_only_deletes_what_an_older_version_installed():
    section = ISS.split("[InstallDelete]")[1].split("\n[")[0]
    entries = [line for line in section.splitlines() if line and not line.startswith(";")]
    assert entries == [r'Type: filesandordirs; Name: "{app}\_internal"']
    assert "[UninstallDelete]" not in ISS


def test_installer_speaks_the_languages_of_godraw():
    section = ISS.split("[Languages]")[1].split("\n[")[0]
    files = re.findall(r'MessagesFile: "compiler:(.*?)"', section)
    assert files == ["Default.isl", r"Languages\ChineseSimplified.isl", r"Languages\Japanese.isl"]
    for language in ("en", "zh", "ja"):
        for name in ("StartMenuIcon", "KeepRecords", "Keep", "Recycle", "RecycleFailed"):
            assert f"\n{language}.{name}=" in ISS
        for name in ("ConfirmUninstall", "UninstalledAll", "UninstalledMost"):
            assert f"\n{language}.{name}=" in ISS
    # The language that Windows is shown in, not the one of its formats.
    assert setting("LanguageDetectionMethod") == "uilanguage"


def test_installer_is_built_from_what_pyinstaller_built(tmp_path, monkeypatch):
    monkeypatch.setenv("GODRAW_ISCC", r"C:\Inno\ISCC.exe")
    out = (tmp_path / "out").resolve()
    command = build.iscc_command(tmp_path / "out")
    assert command[0] == r"C:\Inno\ISCC.exe"
    assert f"/O{out}" in command
    assert f"/DVersion={build.version()}" in command
    assert f"/DSource={out / 'dist' / 'GoDraw'}" in command
    assert f"/DIcon={out / 'GoDraw.ico'}" in command
    assert command[-1] == str(PROJECT / "packaging" / "godraw.iss")
    other = build.iscc_command(tmp_path / "out", {"Name": "GoDraw Test"}, tmp_path / "setup")
    assert f"/O{(tmp_path / 'setup').resolve()}" in other and "/DName=GoDraw Test" in other


def test_compiler_is_where_its_installer_puts_it_for_the_user(monkeypatch, tmp_path):
    monkeypatch.delenv("GODRAW_ISCC", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert build.find_iscc() == tmp_path / "Programs" / "Inno Setup 7" / "ISCC.exe"


def test_shortcuts_are_only_made_if_chosen():
    section = ISS.split("[Icons]")[1].split("\n[")[0]
    lines = [line for line in section.splitlines() if line.startswith("Name:")]
    # And not again by a GoDraw that updates itself: the user may have
    # removed them.
    assert [line.split("; ", 3)[3] for line in lines] == [
        "Tasks: startmenu; Check: not Updating",
        "Tasks: desktop; Check: not Updating",
    ]
    # Where they are, unless the tests say otherwise.
    assert [line.split("; ")[0] for line in lines] == [
        r'Name: "{#Programs}\{#Name}"',
        r'Name: "{autodesktop}\{#Name}"',
    ]
    assert defined("Programs") == "{autoprograms}"
    assert re.search(r'^Name: "desktop";.*Flags: unchecked$', ISS, re.MULTILINE)
    # The one in the Start menu is chosen at first.
    assert re.search(r'^Name: "startmenu"; Description: "[^"]*"$', ISS, re.MULTILINE)


def test_godraw_starts_after_installing_only_if_the_user_chooses_it():
    section = ISS.split("[Run]")[1].split("\n[")[0]
    line, update = [line for line in section.splitlines() if line.startswith("Filename:")]
    flags = line.split("; Flags: ")[1].split()
    # A box at the end, and nothing when it installs silently, like for the
    # tests, where GoDraw would otherwise start with the real records.
    assert {"postinstall", "skipifsilent"} <= set(flags)
    # A GoDraw that updates itself is opened again, without a box.
    assert update == r'Filename: "{app}\GoDraw.exe"; Flags: nowait; Check: Updating'


@pytest.fixture
def commands(monkeypatch):
    """What build.main() runs, with what each returns, PyInstaller first."""
    runs = SimpleNamespace(commands=[], codes=[0, 0])

    def run(command):
        runs.commands.append(command)
        return SimpleNamespace(returncode=runs.codes[len(runs.commands) - 1])

    monkeypatch.setattr(build, "subprocess", SimpleNamespace(run=run))
    return runs


def test_nothing_is_built_without_inno_setup(tmp_path, monkeypatch, capsys, commands):
    monkeypatch.setenv("GODRAW_ISCC", str(tmp_path / "missing" / "ISCC.exe"))
    assert build.main(["build.py", str(tmp_path / "out")]) == 1
    assert commands.commands == []
    assert not (tmp_path / "out").exists()
    assert "Inno Setup 7" in capsys.readouterr().out


@pytest.mark.parametrize(
    "codes", [[0, 0], [1, 0], [0, 1]], ids=["built", "godraw failed", "installer failed"]
)
def test_installer_is_only_built_after_godraw_was(app, tmp_path, monkeypatch, commands, codes):
    iscc = tmp_path / "ISCC.exe"
    iscc.write_bytes(b"")
    monkeypatch.setenv("GODRAW_ISCC", str(iscc))
    commands.codes = codes
    out = tmp_path / "out"
    # What ISCC would write, or an older one.
    setup = out / updates.installer_name(build.version())
    setup.parent.mkdir()
    setup.write_bytes(b"installer")
    assert build.main(["build.py", str(out)]) == (1 if 1 in codes else 0)
    # Otherwise it would pack what an earlier build left there.
    built = codes[0] == 0
    expected = [build.pyinstaller_command(out)]
    assert commands.commands == expected + ([build.iscc_command(out)] if built else [])
    assert (out / "GoDraw.ico").is_file()
    # Only into what was built.
    assert (out / "dist" / "GoDraw" / "LICENSE").is_file() == built
    # With what the installer of a release is checked against (F26).
    assert (setup.with_name(setup.name + ".sha256")).is_file() == (codes == [0, 0])


def test_readmes_say_that_the_switch_of_manual_timing_also_looks_for_drawing():
    # With the name that the switch has there, where they say what is read.
    for readme, language, words in (
        ("README.md", "en", "it also looks while there is manual time"),
        ("README.zh-CN.md", "zh_CN", "也会这样判断"),
    ):
        text = " ".join((PROJECT / readme).read_text(encoding="utf-8").split())
        name = strings.load(language)["timing.follow"]
        assert name in text and words in text, readme
        assert text.index(name) < text.index(words)


def test_readmes_say_what_godraw_uses_the_network_for():
    # In each, with the names that the switch and the button have there.
    for readme, language in (("README.md", "en"), ("README.zh-CN.md", "zh_CN")):
        text = " ".join((PROJECT / readme).read_text(encoding="utf-8").split())
        texts = strings.load(language)
        assert "api.github.com" in text, readme
        for name in ("general.update_auto", "general.update_check", "page.general"):
            assert texts[name] in text, (readme, name)
        # And where the installer of a newer version comes from, once the
        # user wants it.
        site = "(github.com)" if language == "en" else "（github.com）"
        assert texts["general.update_button"] in text and site in text
        # Not what was true before it looked for updates (F26).
        assert "sends nothing over the network" not in text
        assert "也不联网" not in text


def test_installer_has_the_name_that_godraw_looks_for_in_a_release():
    # With the version as the script of the installer writes it.
    name = updates.installer_name("{#Version}")
    assert name.endswith(".exe")
    assert f"OutputBaseFilename={name.removesuffix('.exe')}\n" in ISS


LICENSES = PROJECT / "licenses"


def test_godraw_is_under_the_agpl_version_3_or_later():
    with open(PROJECT / "pyproject.toml", "rb") as file:
        project = tomllib.load(file)["project"]
    assert project["license"] == "AGPL-3.0-or-later"
    # As the Free Software Foundation gives it, unchanged.
    text = (PROJECT / "LICENSE").read_bytes()
    assert text.startswith(b"                    GNU AFFERO GENERAL PUBLIC LICENSE\n")
    assert b"Version 3, 19 November 2007" in text and len(text) == 34523
    for readme in ("README.md", "README.zh-CN.md"):
        words = (PROJECT / readme).read_text(encoding="utf-8")
        assert "Affero" in words and "(LICENSE)" in words and "(THIRD-PARTY-NOTICES.md)" in words
    assert "any\nlater version" in (PROJECT / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "name, heading",
    [
        ("GPL-3.0.txt", "GNU GENERAL PUBLIC LICENSE"),
        ("LGPL-3.0.txt", "GNU LESSER GENERAL PUBLIC LICENSE"),
        ("Apache-2.0.txt", "Apache License"),
        ("Python.txt", "A. HISTORY OF THE SOFTWARE"),
        ("PyInstaller.txt", "Bootloader Exception"),
        ("pywin32.txt", "Mark Hammond"),
        ("Qt-third-party.txt", "PCRE2, version"),
    ],
)
def test_each_license_that_godraw_brings_along_is_there(name, heading):
    assert heading in (LICENSES / name).read_text(encoding="utf-8")


def test_notices_name_each_license_and_nothing_else():
    notices = (PROJECT / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`licenses/([^`]+)`", notices))
    assert named == {path.name for path in LICENSES.iterdir()}
    # And who made the parts of Qt that GoDraw imports, and the others.
    for part in ("Python", "OpenSSL", "Qt", "PySide6", "PySideSix-Frameless-Window"):
        assert f"| {part}" in notices, part
    assert "pywin32" in notices and "PyInstaller" in notices


def test_licenses_go_beside_godraw_as_they_are(tmp_path):
    folder = tmp_path / "dist" / "GoDraw"
    build.copy_legal(folder)
    build.copy_legal(folder)
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
        assert (folder / name).read_bytes() == (PROJECT / name).read_bytes()
    for path in LICENSES.iterdir():
        assert (folder / "licenses" / path.name).read_bytes() == path.read_bytes()


def test_installer_says_who_publishes_godraw():
    assert "AppPublisher=abandon-etc\n" in ISS
    assert "AppPublisherURL=https://github.com/abandon-etc/GoDraw\n" in ISS


def test_font_as_given_is_kept_but_not_installed():
    # The Arphic Public License lets GoDraw change it if the change is told;
    # the font as it was given cannot be had again elsewhere.
    given = PROJECT / "font-sources" / "XiguanTi-7838.otf"
    assert given.read_bytes()[:4] == b"OTTO"
    readme = (PROJECT / "src" / "godraw" / "fonts" / "README.md").read_text(encoding="utf-8")
    assert "`font-sources`" in readme
    # Only what is in the package of GoDraw is installed.
    assert not given.is_relative_to(PROJECT / "src")


def test_checksum_says_what_the_installer_is(tmp_path):
    setup = tmp_path / "GoDraw-Setup-1.2.3.exe"
    setup.write_bytes(b"installer")
    build.write_checksum(setup)
    text = (tmp_path / "GoDraw-Setup-1.2.3.exe.sha256").read_bytes()
    # As sha256sum writes it, so that it can check the file.
    import hashlib

    digest = hashlib.sha256(b"installer").hexdigest()
    assert text == f"{digest}  GoDraw-Setup-1.2.3.exe\n".encode()
