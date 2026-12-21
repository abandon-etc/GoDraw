# Fonts of GoDraw's own look

The handwriting that draws the text in the own look of GoDraw, one font for
each language. The look of Windows does not use them. Every file here is as
its maker gave it, with only the names of some files changed, but for the
Chinese font: its outlines were merged, as said below.

| File | Font | For | License | License file |
| --- | --- | --- | --- | --- |
| `XiguanTi-7838-Merged.otf` | Xiguan Ti 7838 Merged (吸管体 7838 合并): Xiguan Ti 7838 (吸管体 7838), from the project Renzhen Ti (认真体), bycat.cn, given as `吸管体-7838.otf`, modified on 2026-12-14 as said below. | The characters of Chinese, in every language | Arphic Public License | `ARPHICPL.TXT` |
| `Schoolbell-Regular.ttf` | Schoolbell, Copyright (c) 2010 Font Diner, Inc. From Google Fonts. | English, and the letters and digits of the other languages | Apache License 2.0 | `Schoolbell-LICENSE.txt` (given as `LICENSE.txt`) |
| `ZenKurenaido-Regular.ttf` | Zen Kurenaido, Copyright 2021 The Zen Kurenaido Project Authors (https://github.com/googlefonts/zen-kurenaido). From Google Fonts. | The characters of Japanese | SIL Open Font License 1.1 | `ZenKurenaido-OFL.txt` (given as `OFL.txt`) |

`XiguanTi-7838.txt` is the note that came with Xiguan Ti 7838 (given as
`说明.txt`). It says what the font has and where its shapes are from: the
strokes of Make Me a Hanzi, which come from the Arphic PL KaitiM fonts, and
the letters and digits of Hershey Simplex. This copy of the font was written
on 2026-12-04 and has the number 7838.

`XiguanTi-7838-Merged.otf` is a modified version of that font, changed on
2026-12-14 for GoDraw. In the file as given, every glyph is many closed
contours that overlap, one for each piece of a stroke. The font engines of
Windows draw such outlines with holes where the contours overlap. In this
file, the contours of each glyph are merged into outlines that do not
overlap. They are made of straight pieces that stay within about one unit of the
outlines as given, where a thousand units are as high as a character. No
glyph was drawn anew, and the characters and their widths are the same. The
name of the font was changed to Xiguan Ti 7838 Merged, and the description
inside the file says what was changed and when. It was made with fontTools
and Qt. Like the font as given, it is under the Arphic Public License. The
file as given, `XiguanTi-7838.otf`, is in the folder `font-sources` of this
repository. GoDraw does not use it, and it is not installed with GoDraw.

What a font does not have is drawn by the fonts that the look of Windows
uses: Segoe UI, Microsoft YaHei, and Yu Gothic UI for Japanese.

The tests check the size and the SHA-256 of each file, so that none of them
changes by accident.
