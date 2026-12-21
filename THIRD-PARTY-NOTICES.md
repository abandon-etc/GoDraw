# Third-party notices

The installer of GoDraw puts these parts of other projects into its folder.
The texts of their licenses are in the folder `licenses`, here and in the
folder where GoDraw was installed. GoDraw itself is under the GNU Affero
General Public License, version 3 or later (`LICENSE`).

| Part | Version | License | Text |
| --- | --- | --- | --- |
| Python, its standard library and the libraries in its Windows build (bzip2, libffi, Zstandard and others), by the Python Software Foundation | 3.15.2 | Python Software Foundation License Version 2, and the licenses listed in it | `licenses/Python.txt` |
| OpenSSL, which comes with Python | 3.5.9 | Apache License 2.0 | `licenses/Apache-2.0.txt` |
| SQLite, which comes with Python | 3.53.4 | Public domain | |
| Qt, by The Qt Company | 6.12.0 | GNU Lesser General Public License v3 | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` |
| The code of others in the parts of Qt that GoDraw has (Qt Core, Qt GUI, Qt Network), such as zlib, PCRE2, FreeType, HarfBuzz and libpng | As the documentation of Qt 6.12 gives them | Their own licenses, each with its text | `licenses/Qt-third-party.txt` |
| PySide6 and Shiboken6, Qt for Python, by The Qt Company | 6.12.0 | GNU Lesser General Public License v3 | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` |
| PySideSix-Frameless-Window, by zhiyiYo, https://github.com/zhiyiYo/PyQt-Frameless-Window | 0.8.2 | GNU Lesser General Public License v3 | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` |
| pywin32, by Mark Hammond and others | 312 | PSF-style license | `licenses/pywin32.txt` |
| The bootloader of PyInstaller, which starts GoDraw.exe | 6.22.3 | GNU General Public License v2 or later, with the Bootloader Exception | `licenses/PyInstaller.txt` |
| The Microsoft Visual C++ runtime, which comes with Python and Qt | | Microsoft Distributable Code, see "Additional Conditions for this Windows binary build" in `licenses/Python.txt` | |
| The fonts of GoDraw's own look | | See `src/godraw/fonts/README.md`, which is in `_internal/godraw/fonts` where GoDraw was installed | `src/godraw/fonts` |

GoDraw leaves out the parts of Qt that it does not use, such as the plugins
for JPEG, TIFF and WebP, so their code is not in it.

Qt, PySide6, Shiboken6 and PySideSix-Frameless-Window are separate files in
the folder `_internal` of GoDraw, and can be replaced with other versions of
them. Their source code is at https://code.qt.io and
https://github.com/zhiyiYo/PyQt-Frameless-Window.

The installer itself is made with Inno Setup, by Jordan Russell and Martijn
Laan, https://jrsoftware.org.
