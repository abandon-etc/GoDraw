"""The icons of the app: glyphs of the icon font of Windows in its look, and
lines drawn as by hand in the own look of GoDraw."""

import json
import math
import re
from importlib.resources import files

import pytest
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QRawFont
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

import godraw.icons
from godraw.icons import DRAWN, GLYPHS, PLACES, LookIcon
from godraw.settings import STYLES
from godraw.theme import OWN_ACCENT, on_accent, use_dark, use_style

OWN_INK = "#2b221b", "#f1e7da"
DATA = json.loads((files("godraw") / "icons.json").read_text(encoding="ascii"))
NUMBER = r"-?\d+(?:\.\d)?"
LINE = re.compile(rf"M{NUMBER} {NUMBER}(?:L{NUMBER} {NUMBER})+")


def points(line):
    """The points that a line goes through."""
    numbers = [float(number) for number in re.findall(NUMBER, line)]
    return list(zip(numbers[0::2], numbers[1::2], strict=True))


@pytest.fixture
def look(app):
    """Change the look, until the test ends."""
    yield use_style
    use_style(STYLES[0])


def drawn(icon, size=32, **given):
    """What an icon draws into a square, on nothing."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    icon.render(painter, QRectF(0, 0, size, size), **given)
    painter.end()
    return image


def solid(image):
    """The color of the points that the lines cover fully, if all of them
    have the same one, but for how it is rounded."""
    colors = [
        image.pixelColor(x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() == 255
    ]
    assert len(colors) > 20
    first = colors[0]
    for color in colors:
        pairs = zip(color.getRgb(), first.getRgb(), strict=True)
        assert all(abs(a - b) <= 1 for a, b in pairs), (color.name(), first.name())
    return first


def same(color, name):
    pairs = zip(color.getRgb(), QColor(name).getRgb(), strict=True)
    return all(abs(a - b) <= 1 for a, b in pairs)


def covered(image):
    """The points that anything is drawn on."""
    return {
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() > 0
    }


def test_every_icon_of_the_app_has_lines_and_no_other_has():
    source = files("godraw")
    named = set()
    for path in source.iterdir():
        if path.name.endswith(".py") and path.name != "icons.py":
            named |= set(re.findall(r'"([A-Z][A-Z_]+)"', path.read_text("utf-8")))
    # Each is named somewhere, and the app has only icons that have lines.
    assert len(DATA) == 30
    assert set(DATA) <= named
    assert list(DATA) == sorted(DATA)
    with pytest.raises(KeyError):
        LookIcon("ADD")


def test_every_icon_has_a_glyph_of_the_icon_font_of_windows_or_is_drawn():
    assert set(DRAWN) == {"BACKGROUND_FILL", "FONT", "TRANSPARENT", "UPDATE"}
    assert set(GLYPHS) | set(DRAWN) == set(DATA)
    assert not set(GLYPHS) & set(DRAWN)


@pytest.mark.parametrize("name", sorted(DATA))
def test_lines_of_an_icon_are_inside_what_is_shown_of_its_box(name):
    lines = DATA[name]
    assert lines and all(LINE.fullmatch(line) for line in lines)
    # 21 of the box of 24 is shown, from 1.25 and 1.5. Half of the width
    # of a line is 0.75: nothing of a line is cut off.
    for x, y in (point for line in lines for point in points(line)):
        assert 2 <= x <= 21.5, (x, y)
        assert 2.25 <= y <= 21.75, (x, y)


@pytest.mark.parametrize("name", sorted(DATA))
def test_icon_shows_the_lines_of_a_part_of_the_box(app, look, name):
    look("godraw")
    icon = LookIcon(name)
    paths = "".join(f'<path d="{line}"/>' for line in DATA[name])
    # Two points for each unit of what is shown of the box, where a line
    # is as wide as it was drawn. And 12 for its 21 units, where a line of
    # 1.5 would be thinner than a point: it is 1.03 points wide there.
    for size, wide in ((42, "1.5"), (12, f"{1.03 / (12 / 21):.3f}")):
        picture = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="1.25 1.5 21 21" '
            f'fill="none" stroke="#c04060" stroke-width="{wide}" '
            f'stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
        )
        expected = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        expected.fill(Qt.GlobalColor.transparent)
        painter = QPainter(expected)
        renderer = QSvgRenderer(QByteArray(picture.encode()))
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        assert len(covered(expected)) > 5
        assert drawn(icon, size, fill="#c04060") == expected, size


def test_arrow_of_the_sign_for_starting_again_is_clear_of_its_line():
    around, *arrow = (points(line) for line in DATA["UPDATE"])
    assert len(arrow) == 2
    end_x, end_y = around[-1]
    # Where the line around was, as far before its end as the arrow is long.
    long = min(math.dist(line[0], line[-1]) for line in arrow)
    assert long > 3
    before_x, before_y = next(
        point for point in reversed(around) if math.dist(point, around[-1]) >= long
    )
    coming = math.atan2(end_y - before_y, end_x - before_x)
    turns = []
    for line in arrow:
        # Both lines of the arrow end where the line around does: nearer
        # than a line is wide, so they touch.
        assert math.dist(line[-1], around[-1]) < 1
        (x, y), (last_x, last_y) = line[0], line[-1]
        turn = math.degrees(math.atan2(last_y - y, last_x - x) - coming)
        turns.append((turn + 180) % 360 - 180)
    # One to each side of the line around, and far from lying on it.
    assert min(turns) < 0 < max(turns)
    assert all(40 <= abs(turn) <= 75 for turn in turns), turns


def test_sign_for_starting_again_is_about_as_wide_as_that_for_saving():
    def wide(name):
        xs = [x for line in DATA[name] for x, _ in points(line)]
        return max(xs) - min(xs)

    assert 0.9 * wide("SAVE") <= wide("UPDATE") <= wide("SAVE")


def alphas(image):
    return [
        image.pixelColor(x, y).alpha()
        for y in range(image.height())
        for x in range(image.width())
    ]


@pytest.mark.parametrize("name", ["TRANSPARENT", "UPDATE"])
def test_drawn_icon_has_the_color_of_text_of_the_theme(dark, name):
    icon = LookIcon(name)
    usual = "#ffffff" if dark else "#000000"
    assert same(solid(drawn(icon, 64)), usual)
    assert same(solid(drawn(icon, 64, fill="#c04060")), "#c04060")
    assert same(solid(drawn(icon, 64, fill=QColor("#c04060"))), "#c04060")
    assert covered(drawn(icon, 64, fill="#c04060")) == covered(drawn(icon, 64))


def test_drawn_icon_fills_what_is_filled_in_the_color_too(app):
    # The middle of the star.
    image = drawn(LookIcon("TRANSPARENT"), 64, fill="#c04060")
    assert same(image.pixelColor(18, 22), "#c04060")
    # A color that lets through what is below it, as one: where lines
    # meet, it is not stronger.
    faint = drawn(LookIcon("TRANSPARENT"), 64, fill=QColor(192, 64, 96, 128))
    assert max(faint.pixelColor(x, y).alpha() for x, y in covered(faint)) in (127, 128)
    assert faint.pixelColor(18, 22).alpha() in (127, 128)


# How much of each part of an icon of the look of Windows is covered, at 64
# pixels: 8 by 8 parts of 8 pixels, row by row, each from 00 to ff. So that
# what changes the lines of a part, also of a small one, is seen.
INK = {
    "ARROW_DOWN": (
        "00000000000000000000000000000000214a0000000064070cc0540000849b01"
        "000dc054839b020000000dc29b02000000000003010000000000000000000000"
    ),
    "BACKGROUND_FILL": (
        "0000007900000000000075d4200000000074420f912000007443000006a10d00"
        "d4868080bb813f091f910641760f9e740020a176006f188600000d00003a8b89"
    ),
    "CAFE": (
        "0102020202010000ab7e7e7e7eac7a2580000000008008928000000000800592"
        "8300000000857d28801d00001d7f000008808383800700000000000000000000"
    ),
    "CHAT": (
        "077f83847d0700007f1e00001e7c00008300787800843a078300783900831e7e"
        "890000001e7e0083be8b83837e0700840000391f0000008a0000077e82838bbe"
    ),
    "CHEVRON_DOWN_MED": (
        "00000000000000002600000000000026d6750000000075d61bd975000075d91b"
        "001bd97575d91b0000001bd9d91b000000000013130000000000000000000000"
    ),
    "CHEVRON_RIGHT_MED": (
        "0026d51a00000000000075d91a00000000000075d91a00000000000075d91300"
        "0000000075d9130000000075d91a0000000075d91a0000000026d51a00000000"
    ),
    "DELETE": (
        "000011979711000071a780808080a7711b6500000000651b037e007878007e03"
        "008100808000810000800078780080000080000000008000005b848080845b00"
    ),
    "EDIT": (
        "00000000005b8a85000000005d9857880000005d5b00955f00005d5b00566100"
        "005d5b00566100004e5b0056610000008500566100000000ba85520000000000"
    ),
    "FIT_PAGE": (
        "0106060606060601997b7b79797b7b9980a337000037a3808035000000003580"
        "803c000000003c80809f390000399f8093808080808080930000000000000000"
    ),
    "FONT": (
        "0001020202020100728281818181827282003e81813e00828100394343390081"
        "8100004242000081820000595900008272828181818182720001020202020100"
    ),
    "FULL_SCREEN": (
        "000000008892a7fa000000000015a4a70000000015a4159200000015a4150088"
        "880015a4150000009215a41500000000a7a4150000000000faa7928800000000"
    ),
    "HISTORY": (
        "78288a828189280080850438000485283c80797f000004891900007f00000081"
        "8100003c803900818a0400000000038928840300000484280028898181892800"
    ),
    "LANGUAGE": (
        "0980aa7f09000000979b849b980000009a9e429e7a0c0c00b5b888589c908f9c"
        "46ad4d3a3978a039000a86853980c578000eb7b70e1c7e00003a23233a1c1300"
    ),
    "MORE": (
        "000000000000000000000000000000000000000000000000b961008d8d0061b9"
        "934a006f6e004a93000000000000000000000000000000000000000000000000"
    ),
    "PALETTE": (
        "002a8a7f8082160020860338180c901887060016086e0a8281000000000d6180"
        "8d6f844c0007347f031a0080073a2e8300000086072e35620000002d8e837901"
    ),
    "PAUSE": (
        "ab929600009692ab920092000092009292009200009200929200920000920092"
        "920092000092009292009200009200929200920000920092ab929600009692ab"
    ),
    "PENCIL_INK": (
        "0000000030929202000000308201810d0000308301606400003083015d7f6400"
        "2a83015d588e0e0085035d5801020000ba844b259297045d1280847604398a2a"
    ),
    "PIN": (
        "0000000da47b00000000006d22397d00000246860000397a4099450200002aa3"
        "0a951900158f630a0019c6196b1c000010961b94960000009611000a40000000"
    ),
    "PLAY": (
        "7b9f630300000000910044a14600000091000002619c2c0091000000000b7b68"
        "91000000000b7b6891000002619c2c00910044a2460000007b9f630300000000"
    ),
    "POWER_BUTTON": (
        "0000013c3c01000000763b40403b75004a4a004040004a4a8200001c1c000082"
        "81000000000000817910000000001179158f070000078f14001e878181871e00"
    ),
    "RETURN": (
        "0000000100000000000022640000000000236e0000000000219e3a3939393700"
        "1c982e2d2d2d2a00001c73010000000000001c64000000000000000000000000"
    ),
    "RINGER": (
        "000c848686840b00008b170000188b000c7a000000007c0c1a6b000000006c18"
        "1b6a000000006b1a5e3200000000335d5c8498969797845b0000149b9b130000"
    ),
    "SAVE": (
        "9ab1b19292d289029249490000923c89921fa192926c00949200000000000092"
        "9296929292929692929200000000929292920000000092929ad192929292d19a"
    ),
    "SAVE_COPY": (
        "001ba9d092b1c33c1b53498c4a7e45a4a95449124843029292494b7b92925492"
        "92496c72000096929230a9974949b2a9920030494954531b9a92929292a91b00"
    ),
    "SETTING": (
        "00000fa6a6100000298e8c33348c8d29900411606011048f3e6a603838606a3f"
        "3f6a603838606a3e8f04116060100491298d8c34348c8e28000010a6a60f0000"
    ),
    "STOP_WATCH": (
        "0000208080120800001b888181846b490b93084a2e1195096423004e32003f48"
        "8000004a2e00126d6423000000003f480b93080000109403001b888182841100"
    ),
    "SYNC": (
        "002c8882828b2d00327c020000037fb28a010000000080f30300000000000000"
        "0000000000000003f38000000000018ab27f030000027c32002d8b8282882c00"
    ),
    "TAG": (
        "0000007589848598000078430033218500784300004c33847543000000000089"
        "93000000000043755b60000000437800005c60004378000000005b9275000000"
    ),
    "TRANSPARENT": (
        "00075600080804010085e81d5a593696adffffe85500003630dcff8507000059"
        "0030ad00000000590005460000000036000197355a5936960000010408080401"
    ),
    "UPDATE": (
        "002b928d8d922b002b8b04333306952b92058f5d5dac6a928d0631003ba6488d"
        "8d48a63b0031068d926aac5d5d8f05922b95063333048b2b002b928d8d922b00"
    ),
}


def parts(image):
    """How much of each part of an image of 64 pixels is covered."""
    return [
        round(
            sum(
                image.pixelColor(left + x, top + y).alpha()
                for x in range(8)
                for y in range(8)
            )
            / 64
        )
        for top in range(0, 64, 8)
        for left in range(0, 64, 8)
    ]


@pytest.mark.parametrize("name", sorted(DATA))
def test_each_part_of_an_icon_of_the_look_of_windows_is_as_covered_as_it_was(app, name):
    assert set(INK) == set(DATA)
    found, kept = parts(drawn(LookIcon(name), 64)), bytes.fromhex(INK[name])
    # A twentieth of a part more or less, for how a glyph comes out.
    assert all(abs(a - b) <= 13 for a, b in zip(found, kept, strict=True)), name


def test_glyph_has_the_color_of_text_of_the_theme(dark):
    icon = LookIcon("PLAY")
    usual = "#ffffff" if dark else "#000000"
    assert same(solid(drawn(icon, 64)), usual)
    assert same(solid(drawn(icon, 64, fill="#c04060")), "#c04060")
    assert covered(drawn(icon, 64, fill="#c04060")) == covered(drawn(icon, 64))


def edges(image):
    """The left, top, right and bottom of what is drawn."""
    points = covered(image)
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def test_glyph_fills_its_square_as_far_as_it_can_in_the_middle(app):
    # Higher than wide, and wider than high.
    for name, high in (("PLAY", True), ("CAFE", False)):
        left, top, right, bottom = edges(drawn(LookIcon(name), 64))
        if high:
            assert (top, bottom) == (0, 64) and abs(left - (64 - right)) <= 1
        else:
            assert (left, right) == (0, 64) and abs(top - (64 - bottom)) <= 1
    # Those that are smaller.
    for name, place in PLACES.items():
        found = edges(drawn(LookIcon(name), 64))
        assert all(abs(a - 4 * b) <= 1 for a, b in zip(found, place, strict=True)), name
    # Also in a rectangle that is not at the corner.
    image = QImage(80, 70, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    LookIcon("PLAY").render(painter, QRectF(10, 5, 64, 64))
    painter.end()
    left, top, right, bottom = edges(image)
    assert (top, bottom) == (5, 69) and abs((left - 10) - (74 - right)) <= 1


def test_glyph_is_that_of_the_older_font_where_windows_has_no_new_one(app, monkeypatch):
    before = {name: drawn(LookIcon(name), 32) for name in ("PLAY", "SYNC")}
    monkeypatch.setattr(godraw.icons, "FLUENT_ICONS", "No Such Font")
    godraw.icons._outline.cache_clear()
    try:
        older = drawn(LookIcon("PLAY"), 32)
        assert len(covered(older)) > 50 and older != before["PLAY"]
        # This one was that of the older font already.
        assert drawn(LookIcon("SYNC"), 32) == before["SYNC"]
        # Without either, nothing.
        monkeypatch.setattr(godraw.icons, "MDL2_ASSETS", "No Such Font Either")
        godraw.icons._outline.cache_clear()
        assert covered(drawn(LookIcon("PLAY"), 32)) == set()
    finally:
        monkeypatch.undo()
        godraw.icons._outline.cache_clear()
    assert drawn(LookIcon("PLAY"), 32) == before["PLAY"]


def test_icon_is_lines_in_the_ink_of_the_own_look(dark, look):
    windows = {name: drawn(LookIcon(name), 48) for name in DATA}
    look("godraw")
    pictures = set()
    for name in DATA:
        image = drawn(LookIcon(name), 48)
        assert image != windows[name]
        assert same(solid(image), OWN_INK[dark])
        pictures.add(bytes(image.constBits()))
    # Each has its own lines.
    assert len(pictures) == 30


def test_icon_of_the_own_look_has_the_ink_of_the_theme(dark, look):
    look("godraw")
    icon = LookIcon("TAG")
    assert same(solid(drawn(icon, 48)), OWN_INK[dark])
    use_dark(not dark)
    try:
        assert same(solid(drawn(icon, 48)), OWN_INK[not dark])
    finally:
        use_dark(dark)


def test_color_that_is_given_draws_the_lines_and_fills_nothing(app, look):
    look("godraw")
    icon = LookIcon("PLAY")
    usual = drawn(icon, 48)
    red = drawn(icon, 48, fill="#c04060")
    assert same(solid(red), "#c04060")
    assert covered(red) == covered(usual)
    # The middle of the triangle stays empty.
    assert red.pixelColor(22, 24).alpha() == 0
    assert same(solid(drawn(icon, 48, fill=QColor("#c04060"))), "#c04060")
    # A color that lets through what is below it.
    faint = drawn(icon, 48, fill=QColor(192, 64, 96, 128))
    # But for the faintest of its points.
    assert covered(faint) <= covered(usual)
    assert len(covered(faint)) > 0.95 * len(covered(usual))
    assert max(faint.pixelColor(x, y).alpha() for x, y in covered(faint)) in (127, 128)


def test_lines_are_one_and_a_half_wide_in_the_box_of_24(app, look):
    look("godraw")
    # Two lines from top to bottom: at twice the size of what is shown of
    # the box, each covers three points of the row in the middle fully, or
    # two beside two halves.
    image = drawn(LookIcon("PAUSE"), 42)
    row = [image.pixelColor(x, 21).alpha() for x in range(42)]
    assert 4 <= sum(alpha == 255 for alpha in row) <= 6
    assert 5.5 <= sum(row) / 255 <= 6.5


def ink(image):
    """How many points the lines cover in all."""
    return sum(
        image.pixelColor(x, y).alpha()
        for x in range(image.width())
        for y in range(image.height())
    ) / 255


@pytest.mark.parametrize("size", [12, 16])
def test_lines_are_wider_than_a_point_of_the_screen_in_a_small_icon(
    app, look, size
):
    # Qt draws lines that are a point wide or less much fainter. The
    # lines would be that at 16, and less at 12.
    look("godraw")
    for name in DATA:
        icon = LookIcon(name)
        # As much of it is covered as of a larger one, or more. Lines
        # of a point cover 0.88 of that at most, and 0.57 of some.
        least = 0.97 * ink(drawn(icon, 32)) * (size / 32) ** 2
        assert ink(drawn(icon, size)) >= least, name
        if size == 16:
            # But hardly wider than a point.
            assert ink(drawn(icon, size)) <= least / 0.97 * 1.2, name


def test_lines_keep_their_width_where_a_point_has_more_pixels(app, look):
    look("godraw")
    icon = LookIcon("TAG")
    usual = drawn(icon, 32)
    # On a screen at 200%, and where everything is drawn twice as large.
    for ratio, scale in ((2.0, 1), (1.0, 2)):
        image = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.scale(scale, scale)
        icon.render(painter, QRectF(0, 0, 16, 16))
        painter.end()
        image.setDevicePixelRatio(1.0)
        assert image == usual, (ratio, scale)


@pytest.mark.parametrize(
    ("ratio", "scale", "side"), [(1.0, 2, 8), (1.0, 0.5, 32), (2.0, 1, 8)]
)
def test_lines_are_as_wide_at_16_pixels_however_they_come_about(
    app, look, ratio, scale, side
):
    look("godraw")
    icon = LookIcon("TAG")
    image = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.scale(scale, scale)
    icon.render(painter, QRectF(0, 0, side, side))
    painter.end()
    image.setDevicePixelRatio(1.0)
    assert image == drawn(icon, 16)


def test_lines_of_a_small_icon_are_as_wide_when_it_is_turned(app, look):
    look("godraw")
    icon = LookIcon("ARROW_DOWN")
    image = QImage(12, 12, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    # As the button that expands something draws its arrow.
    painter.translate(6, 6)
    painter.rotate(180)
    icon.render(painter, QRectF(-6, -6, 12, 12))
    painter.end()
    assert ink(image) >= 0.97 * ink(drawn(icon, 32)) * (12 / 32) ** 2


def test_icon_without_room_draws_nothing(app, look):
    look("godraw")
    image = QImage(8, 8, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    LookIcon("TAG").render(painter, QRectF(4, 4, 0, 0))
    painter.end()
    assert ink(image) == 0


def test_ends_of_the_lines_are_round(app, look):
    look("godraw")
    # Four times the size of what is shown of the box, so a line is 6 wide.
    image = drawn(LookIcon("PAUSE"), 84)

    def at(x, y):
        return image.pixelColor(round((x - 1.25) * 4), round((y - 1.5) * 4))

    for line in DATA["PAUSE"]:
        (x, y), (next_x, next_y) = points(line)[:2]
        length = math.hypot(next_x - x, next_y - y)
        # A third of the width of a line before the line begins.
        before_x = x - (next_x - x) / length * 0.5
        before_y = y - (next_y - y) / length * 0.5
        assert at(x, y).alpha() == 255
        assert at(before_x, before_y).alpha() > 200


def test_glyph_is_not_from_another_font_that_qt_gives_for_one_that_is_not_there(
    app, monkeypatch
):
    # From the older font, where its glyph is.
    monkeypatch.setattr(godraw.icons, "OLDER", {"RETURN"})
    godraw.icons._outline.cache_clear()
    older = drawn(LookIcon("RETURN"), 32)
    monkeypatch.undo()

    class Fonts:
        @staticmethod
        def fromFont(font):
            # For one that is not there, Qt gives another one: here, one
            # that has a glyph at the same place.
            if font.family() == "No Such Font":
                font = QFont("Segoe UI Symbol")
                font.setPixelSize(2048)
            return QRawFont.fromFont(font)

    monkeypatch.setattr(godraw.icons, "FLUENT_ICONS", "No Such Font")
    monkeypatch.setattr(godraw.icons, "QRawFont", Fonts)
    godraw.icons._outline.cache_clear()
    try:
        assert drawn(LookIcon("RETURN"), 32) == older
    finally:
        monkeypatch.undo()
        godraw.icons._outline.cache_clear()


def test_same_icon_follows_the_look(app, look):
    icon = LookIcon("SAVE")
    first = drawn(icon)
    look("godraw")
    assert drawn(icon) != first
    assert same(solid(drawn(icon, 48)), OWN_INK[0])
    look("windows")
    assert drawn(icon) == first


def shot(widget):
    """What a widget draws on gray, which shows through where the widget
    lets it, with one pixel for each of its points."""
    pixmap = widget.grab()
    image = QImage(widget.size(), QImage.Format.Format_RGB32)
    image.fill(QColor("#808080"))
    painter = QPainter(image)
    painter.drawPixmap(widget.rect(), pixmap)
    painter.end()
    return image


class Nothing:
    """An icon that draws nothing."""

    def render(self, *args, **kwargs):
        pass


NOTHING = Nothing()


def icon_points(button):
    """The colors of the points that the icon of a button changes, and
    what is there without the icon."""
    with_icon = shot(button)
    kept = button._icon
    # Another one that draws nothing, in the same place.
    button._icon = NOTHING
    without = shot(button)
    button._icon = kept
    assert with_icon.size() == without.size()
    points = []
    for x in range(with_icon.width()):
        for y in range(with_icon.height()):
            color, below = with_icon.pixelColor(x, y), without.pixelColor(x, y)
            if color != below:
                points.append((color, below))
    return points


def between(color, below, line):
    """Whether a color is that of a line over what is below it, however
    much of the point the line covers."""
    parts = []
    for got, start, end in zip(color.getRgb()[:3], below.getRgb()[:3], line.getRgb()[:3]):
        if abs(end - start) > 40:
            parts.append((got - start) / (end - start))
        elif abs(got - start) > 12 and abs(got - end) > 12:
            return False
    return bool(parts) and max(parts) - min(parts) < 0.12 and -0.05 < min(parts) and max(parts) < 1.05


def test_buttons_of_the_panel_have_icons_that_follow_the_look(window):
    panel = window.panel
    icons = {
        panel.pin_button: "PIN",
        panel.menu_button: "MORE",
        panel.start_button: "PLAY",
        panel.finish_button: "SAVE",
        panel.undo_button: "RETURN",
        panel.auto_finish_button: "SAVE",
        panel.auto_undo_button: "RETURN",
    }
    for button, library in icons.items():
        assert isinstance(button._icon, LookIcon)
        assert button._icon.name == library


def test_buttons_that_start_again_have_the_sign_of_windows_or_lines(window, look):
    panel = window.panel
    buttons = panel.reset_button, panel.auto_reset_button

    def shown():
        return [(button.text(), button._icon) for button in buttons]

    # A character of the font of Windows for icons, and no icon.
    sign = [("\ue72c", None)] * 2
    assert shown() == sign
    sizes = [button.size() for button in buttons]
    for _ in range(2):
        look("godraw")
        window.restyle()
        for text, icon in shown():
            assert text == ""
            assert isinstance(icon, LookIcon) and icon.name == "UPDATE"
        look("windows")
        window.restyle()
        assert shown() == sign
        assert [button.size() for button in buttons] == sizes


def test_icons_of_the_panel_are_lines_in_the_color_of_their_text(dark, window, look):
    panel = window.panel
    look("godraw")
    window.restyle()
    QApplication.processEvents()
    panel.set_pinned(False)
    ink = QColor(OWN_INK[dark])
    lines = (
        panel.finish_button,
        panel.auto_finish_button,
        panel.menu_button,
        panel.pin_button,
        panel.reset_button,
        panel.auto_reset_button,
    )
    for button in lines:
        points = icon_points(button)
        assert len(points) > 20
        assert all(between(color, below, ink) for color, below in points)
    # On the accent: the button that starts, and the pin while it is checked.
    panel.set_pinned(True)
    QApplication.processEvents()
    for button in (panel.start_button, panel.pin_button):
        points = icon_points(button)
        assert len(points) > 20
        # It is on the accent, in the color of text there.
        assert {below.name() for _, below in points} == {OWN_ACCENT[dark].name()}
        for color, below in points:
            assert between(color, below, on_accent(dark)), (color.name(), below.name())


def test_icon_is_not_that_of_the_library():
    for kind in LookIcon.__mro__:
        assert not kind.__module__.startswith("qfluentwidgets"), kind
