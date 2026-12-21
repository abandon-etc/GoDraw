"""Builds GoDraw into a folder that runs without Python, and its installer
(F25).

Usage: python -B packaging/build.py <out folder>

The out folder must not be in the project, so that building never changes
it. The result is <out>/dist/GoDraw/GoDraw.exe, with its files beside it,
and <out>/GoDraw-Setup-<version>.exe with its SHA-256 in a file beside it
(.sha256). The installer needs ISCC of Inno
Setup 7, where its installer puts it for the current user, or where
GODRAW_ISCC says.
"""

import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tomllib
from pathlib import Path, PurePath

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
LOGO = PROJECT / "src" / "godraw" / "logo.png"
# The license of GoDraw and those of what it brings along, which go beside
# GoDraw.exe, as they are in the project.
LEGAL = "LICENSE", "THIRD-PARTY-NOTICES.md", "licenses"
ICON_SIZES = (16, 24, 32, 48, 64, 256)
# What Qt brings that GoDraw never uses, where it is in the folder. Quick and
# QML only come with the virtual keyboard, OpenSSL with the TLS plugins. GoDraw
# only reads PNG, which Qt itself can, and SVG, and only runs on the platform
# of Windows. What is left out needs no notices either (THIRD-PARTY-NOTICES).
EXCLUDED = (
    "PySide6/opengl32sw.dll",
    "PySide6/Qt6OpenGL.dll",
    "PySide6/Qt6Pdf.dll",
    "PySide6/Qt6Qml",
    "PySide6/Qt6Quick",
    "PySide6/Qt6VirtualKeyboard.dll",
    "PySide6/plugins/generic/",
    "PySide6/plugins/imageformats/qgif.dll",
    "PySide6/plugins/imageformats/qicns.dll",
    "PySide6/plugins/imageformats/qjpeg.dll",
    "PySide6/plugins/imageformats/qpdf.dll",
    "PySide6/plugins/imageformats/qtga.dll",
    "PySide6/plugins/imageformats/qtiff.dll",
    "PySide6/plugins/imageformats/qwbmp.dll",
    "PySide6/plugins/imageformats/qwebp.dll",
    "PySide6/plugins/networkinformation/",
    "PySide6/plugins/platforminputcontexts/",
    "PySide6/plugins/platforms/qdirect2d.dll",
    "PySide6/plugins/platforms/qminimal.dll",
    "PySide6/plugins/platforms/qoffscreen.dll",
    "PySide6/plugins/tls/",
    "PySide6/translations/",
    "libcrypto-3-x64.dll",
    "libssl-3-x64.dll",
)


def version() -> str:
    """Return the version of GoDraw, as the project says."""
    with open(PROJECT / "pyproject.toml", "rb") as file:
        return tomllib.load(file)["project"]["version"]


def kept(entries: list[tuple]) -> list[tuple]:
    """Return the entries of PyInstaller that are not excluded. The first
    item of each is where it goes in the folder."""
    return [e for e in entries if not PurePath(e[0]).as_posix().startswith(EXCLUDED)]


def write_ico(png: Path, sizes: tuple[int, ...], out: Path) -> None:
    """Write an icon of Windows with the picture at each of these sizes."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage

    image = QImage(str(png))
    if image.isNull():
        raise ValueError(f"cannot read {png}")
    pictures = []
    for size in sizes:
        scaled = image.scaled(
            size,
            size,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        scaled.save(buffer, "PNG")
        pictures.append((size, bytes(data)))
    # The header, one entry for each picture, then the pictures. A size of
    # 256 is written as 0.
    offset = 6 + 16 * len(pictures)
    entries, data = b"", b""
    for size, picture in pictures:
        side = size % 256
        place = offset + len(data)
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(picture), place)
        data += picture
    out.write_bytes(struct.pack("<HHH", 0, 1, len(pictures)) + entries + data)


def pyinstaller_command(out: Path) -> list[str]:
    """Return how PyInstaller builds GoDraw into this folder."""
    out = out.resolve()
    if out.is_relative_to(PROJECT):
        raise ValueError(f"{out} is in the project")
    return [
        sys.executable,
        "-B",
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(out / "dist"),
        "--workpath",
        str(out / "work"),
        str(HERE / "godraw.spec"),
        "--",
        "--icon",
        str(out / "GoDraw.ico"),
    ]


def copy_legal(folder: Path) -> None:
    """Put the licenses into the folder that PyInstaller built."""
    for name in LEGAL:
        source, target = PROJECT / name, folder / name
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def write_checksum(setup: Path) -> None:
    """Write the SHA-256 of the installer beside it, as sha256sum does, for
    a release on GitHub (F26)."""
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    checksum = setup.with_name(setup.name + ".sha256")
    checksum.write_bytes(f"{digest}  {setup.name}\n".encode())


def find_iscc() -> Path:
    """Return where the compiler of Inno Setup is."""
    if "GODRAW_ISCC" in os.environ:
        return Path(os.environ["GODRAW_ISCC"])
    folder = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Inno Setup 7"
    return folder / "ISCC.exe"


def iscc_command(
    out: Path, defines: dict[str, str] | None = None, into: Path | None = None
) -> list[str]:
    """Return how Inno Setup builds the installer of what PyInstaller built
    into this folder, into that folder or another one. The tests give more
    defines."""
    out = out.resolve()
    values = {
        "Version": version(),
        "Source": str(out / "dist" / "GoDraw"),
        "Icon": str(out / "GoDraw.ico"),
        **(defines or {}),
    }
    return [
        str(find_iscc()),
        "/Q",
        f"/O{(into or out).resolve()}",
        *(f"/D{name}={value}" for name, value in values.items()),
        str(HERE / "godraw.iss"),
    ]


def main(arguments: list[str]) -> int:
    if len(arguments) != 2:
        print(__doc__)
        return 2
    out = Path(arguments[1])
    command = pyinstaller_command(out)
    if not find_iscc().is_file():
        print(f"Inno Setup 7 is not at {find_iscc()}")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    write_ico(LOGO, ICON_SIZES, out / "GoDraw.ico")
    code = subprocess.run(command).returncode
    if code:
        return code
    copy_legal(out / "dist" / "GoDraw")
    code = subprocess.run(iscc_command(out)).returncode
    if code:
        return code
    write_checksum(out / f"GoDraw-Setup-{version()}.exe")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
