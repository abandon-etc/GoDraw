# GoDraw

[简体中文](README.zh-CN.md)

GoDraw records how long you really draw. It is a small app for Windows that
counts the time while you work in your drawing programs, such as Clip Studio
Paint, Krita or Photoshop, and reminds you to come back when you drift off.

- **Automatic timing** while a drawing program that you added is in front and
  you are drawing.
- **Manual timing** with a timer that you start, pause and finish yourself.
  It can pause by itself while you are not drawing.
- **A small floating window** that shows the time, and stays out of the way.
- **Records** that you can edit, add, delete and export, with statistics and a
  heat map of every day.
- **Focus mode**, which reminds you to draw again when you stop.
- Simplified Chinese, English and Japanese; the look of Windows 11 or GoDraw's
  own hand-drawn look.

## Install

Download `GoDraw-Setup-<version>.exe` from
[Releases](https://github.com/abandon-etc/GoDraw/releases) and run it. It needs
Windows 10 or 11 (64-bit), and installs GoDraw for you only, without the
rights of an administrator. The installer is not signed, so Windows may warn
about it: choose **More info**, then **Run anyway**.

Your records and settings are kept in `%LOCALAPPDATA%\GoDraw`, and a copy of
the records is made every day.

## Uninstall

On the **General** page of GoDraw, or in **Installed apps** of Windows. Your
records and settings are kept unless you choose to move them to the Recycle
Bin.

## Privacy

Each record only has the date, the start, the end and the length of a piece
of time, whether it was timed automatically, and the category and the stage
that you chose. The settings keep what you set in GoDraw, such as the drawing
programs that you added, your own texts and where its windows are.

While automatic timing is on, GoDraw looks at which program is in front and
how long ago the keyboard or the mouse was last used, to tell whether you are
drawing. It keeps none of this. It never records your keystrokes or the
titles of windows. With **Auto-pause manual timing** on, it also looks while
there is manual time that is not finished.

A GoDraw that was installed with the installer looks for updates. A minute
after it starts, and once a day while it stays open, it asks GitHub
(api.github.com) for the version of the latest release, and tries again every
hour if it gets no answer. It sends nothing but its own version, and none of
your records or settings. As with any website, GitHub sees your IP address.
You can turn off "Check for updates automatically" on the General page. Then
GoDraw only asks when you click "Check for updates".

When there is a newer version and you click "Update now", GoDraw downloads its
installer from GitHub (github.com) and checks it against the checksum of the
release. Then it saves your timing, exits, installs the new version and opens
again. It uses the network for nothing else.

## Build from source

With Python 3.15 and [uv](https://docs.astral.sh/uv/) on Windows:

```
uv sync
uv run godraw
uv run pytest
```

To build the installer, install [Inno Setup 7](https://jrsoftware.org) and run
`uv run python -B packaging/build.py <out folder>`, with a folder outside the
project.

## License

Copyright (C) 2026 abandon-etc

GoDraw is free software: you can redistribute it and/or modify it under the
terms of the GNU Affero General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option) any
later version. It is distributed in the hope that it will be useful, but
WITHOUT ANY WARRANTY. See [LICENSE](LICENSE) for the details.

GoDraw uses other projects under their own licenses: see
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
