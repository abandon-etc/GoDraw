"""Which program a shortcut starts, read only from its bytes ([MS-SHLLINK])."""

import random
import struct

import pytest

from godraw.programs import MAX_SHORTCUT, program_name
from godraw.shortcuts import target_name

CLSID = bytes.fromhex("0114020000000000c000000000000046")
HAS_ID_LIST = 0x1
HAS_LINK_INFO = 0x2
FORCE_NO_LINK_INFO = 0x100
HAS_DARWIN_ID = 0x1000
DIRECTORY = 0x10
LOCAL = 0x1
NETWORK = 0x2


def ansi(text):
    return text.encode("mbcs") + b"\0"


def wide(text):
    return text.encode("utf-16-le") + b"\0\0"


def link_info(base="", suffix="", unicode=None, network=None):
    """Return a LinkInfo structure. Unicode is (base, suffix) or None."""
    header_size = 0x24 if unicode is not None else 0x1C
    parts = [b"\x10\0\0\0" + bytes(12)]  # A VolumeID, which is not read.
    flags = 0
    offsets = {}

    def add(name, data):
        offsets[name] = header_size + sum(map(len, parts))
        parts.append(data)

    volume = header_size
    if network is None:
        flags |= LOCAL
        add("base", ansi(base))
    else:
        flags |= NETWORK
        add("network", b"\x14\0\0\0" + bytes(16) + ansi(network))
    add("suffix", ansi(suffix))
    if unicode is not None:
        if network is None:
            add("base_wide", wide(unicode[0]))
        add("suffix_wide", wide(unicode[1]))
    body = b"".join(parts)
    fields = [
        header_size + len(body),
        header_size,
        flags,
        volume if network is None else 0,
        offsets.get("base", 0),
        offsets.get("network", 0),
        offsets["suffix"],
    ]
    if unicode is not None:
        fields += [offsets.get("base_wide", 0), offsets["suffix_wide"]]
    return struct.pack(f"<{len(fields)}I", *fields) + body


def shortcut(info=None, flags=HAS_LINK_INFO, attributes=0, id_list=None, size=0x4C):
    """Return the bytes of a shortcut file, with some data after the LinkInfo."""
    if info is None:
        info = link_info("C:\\Tools\\paint.exe")
    header = struct.pack("<I16sII", size, CLSID, flags, attributes) + bytes(48)
    assert len(header) == 0x4C
    if id_list is not None:
        header += struct.pack("<H", len(id_list)) + id_list
        flags |= HAS_ID_LIST
        header = header[:20] + struct.pack("<I", flags) + header[24:]
    return header + info + wide("Starts it") + bytes(4)


@pytest.mark.parametrize(
    ("info", "name"),
    [
        (link_info("C:\\Tools\\paint.exe"), "paint.exe"),
        (link_info("D:\\paint.exe"), "paint.exe"),
        # The suffix is added to the base path, so it has the name if any.
        (link_info("C:\\Program Files\\", "Krita\\bin\\krita.exe"), "krita.exe"),
        (link_info("C:\\Tools\\", "paint.exe"), "paint.exe"),
        # Unicode, if there is any, because ANSI cannot hold every name.
        (link_info("C:\\??\\????.exe", "", ("C:\\画图\\画图工具.exe", "")), "画图工具.exe"),
        (link_info("C:\\a\\", "b.exe", ("C:\\a\\", "画图.exe")), "画图.exe"),
        (link_info("C:\\Tools\\old.exe", "", ("C:\\Tools\\new.exe", "")), "new.exe"),
        # A zero byte of one character and one of the next do not end it.
        (link_info("C:\\a\\", "b.exe", ("C:\\a\\", "x\u0100.exe")), "x\u0100.exe"),
        # On another computer.
        (link_info(suffix="Tools\\paint.exe", network="\\\\server\\share"), "paint.exe"),
        (link_info(suffix="", network="\\\\server\\share", unicode=("", "x.exe")), "x.exe"),
    ],
)
def test_shortcut_names_the_program_it_starts(info, name):
    assert target_name(shortcut(info)) == name


def test_ansi_text_uses_the_code_page_of_windows():
    # Not in ASCII, but in the code page of this computer. In 1252, the bytes
    # of "ž€" mean something else in Latin-1, and are no UTF-8.
    for name in ("画图.exe", "Жар.exe", "ž€.exe", "café.exe"):
        try:
            ansi(name)
        except UnicodeEncodeError:
            continue
        assert target_name(shortcut(link_info(f"C:\\{name}"))) == name
        return
    pytest.fail("No name could be tried.")


def test_list_of_items_before_the_link_info_is_skipped():
    data = shortcut(id_list=bytes(range(200)) * 3)
    assert target_name(data) == "paint.exe"
    assert target_name(shortcut(id_list=b"")) == "paint.exe"


@pytest.mark.parametrize(
    ("flags", "attributes"),
    [
        # Where it really points can only be found by asking Windows.
        (HAS_LINK_INFO | FORCE_NO_LINK_INFO, 0),
        (HAS_LINK_INFO | HAS_DARWIN_ID, 0),
        (0, 0),
        # A folder is never a program, whatever it is called.
        (HAS_LINK_INFO, DIRECTORY),
    ],
)
def test_shortcut_without_a_known_program_names_none(flags, attributes):
    assert target_name(shortcut(flags=flags, attributes=attributes)) is None


@pytest.mark.parametrize(
    "info",
    [
        # The share itself.
        link_info(suffix="", network="\\\\server\\share"),
        link_info("C:\\", ""),
        link_info("", ""),
    ],
)
def test_shortcut_to_a_drive_or_share_names_none(info):
    assert target_name(shortcut(info)) is None


def test_base_path_is_read_only_if_the_flags_say_that_there_is_one():
    info = link_info(suffix="", network="\\\\server\\paint.exe")
    # LocalBasePathOffset must be zero here, but it points at a name instead.
    damaged = info[:16] + struct.pack("<I", info.index(b"\\\\server")) + info[20:]
    assert target_name(shortcut(damaged)) is None
    local = link_info("C:\\Tools\\paint.exe")
    assert target_name(shortcut(local)) == "paint.exe"


def test_other_files_are_not_shortcuts():
    assert target_name(shortcut(size=0x4D)) is None
    other = shortcut()
    assert target_name(other[:4] + bytes(16) + other[20:]) is None
    assert target_name(b"") is None
    assert target_name(b"[InternetShortcut]\r\nURL=https://example.com\r\n") is None


def replace(data, offset, value):
    return data[:offset] + struct.pack("<I", value) + data[offset + 4:]


INFO = 0x4C


@pytest.mark.parametrize(
    ("offset", "value"),
    [
        # LinkInfoSize, larger than the file or smaller than its header.
        (INFO, 10_000),
        (INFO, 0x1B),
        # LinkInfoHeaderSize.
        (INFO + 4, 0x1B),
        (INFO + 4, 10_000),
        # LocalBasePathOffset, inside the header or after the LinkInfo.
        (INFO + 16, 0x10),
        (INFO + 16, 5_000),
        # CommonPathSuffixOffset.
        (INFO + 24, 5_000),
    ],
)
def test_damaged_shortcut_names_none(offset, value):
    assert target_name(replace(shortcut(), offset, value)) is None


def test_text_must_end_inside_of_the_link_info():
    info = link_info("C:\\Tools\\paint.exe")
    # Without the zero at the end of the suffix, the next bytes would count.
    assert target_name(shortcut(info[:-1] + b"x")) is None
    unicode = link_info("C:\\a.exe", "", ("C:\\b.exe", ""))
    assert target_name(shortcut(unicode[:-2] + b"x\0")) is None


def test_unicode_that_cannot_be_text_names_none():
    info = link_info("C:\\a.exe", "", ("C:\\b.exe", ""))
    # A surrogate without its other half, instead of the "b".
    lone = "C:\\".encode("utf-16-le") + b"\x00\xd8" + wide(".exe")
    broken = info.replace(wide("C:\\b.exe"), lone)
    assert len(broken) == len(info)
    assert target_name(shortcut(broken)) is None


def test_damaged_or_random_bytes_never_cause_an_error():
    data = shortcut(
        link_info("C:\\a\\", "b.exe", ("C:\\a\\", "画图.exe")), id_list=bytes(30)
    )
    for end in range(len(data)):
        assert target_name(data[:end]) in (None, "画图.exe")
    generator = random.Random(1)
    for _ in range(3000):
        damaged = bytearray(data)
        for _ in range(generator.randint(1, 8)):
            damaged[generator.randrange(len(data))] = generator.randrange(256)
        name = target_name(bytes(damaged))
        assert name is None or isinstance(name, str)
    for _ in range(300):
        assert target_name(generator.randbytes(generator.randint(0, 400))) in (None,)


# The file that the user chose.


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("paint.exe", "paint.exe"),
        ("Paint Tool.EXE", "Paint Tool.EXE"),
        ("画图工具.exe", "画图工具.exe"),
        ("paint.bat", None),
        ("paint.exe.txt", None),
        ("paint.url", None),
        (".exe", None),
    ],
)
def test_program_file_is_used_by_its_name_only(tmp_path, name, expected):
    path = tmp_path / "some folder" / name
    # It is not even read, so it need not exist.
    assert program_name(str(path)) == expected


@pytest.mark.parametrize("extension", [".lnk", ".LNK"])
def test_shortcut_file_names_its_program(tmp_path, extension):
    path = tmp_path / f"Paint{extension}"
    path.write_bytes(shortcut(link_info("C:\\Tools\\paint.exe")))
    assert program_name(str(path)) == "paint.exe"


@pytest.mark.parametrize(
    "target",
    ["C:\\Tools\\paint.bat", "C:\\Tools\\read me.txt", "C:\\Tools\\a<b.exe", "C:\\Tools\\ .exe"],
)
def test_shortcut_to_something_else_names_no_program(tmp_path, target):
    path = tmp_path / "Other.lnk"
    path.write_bytes(shortcut(link_info(target)))
    assert program_name(str(path)) is None


def test_shortcut_that_cannot_be_read_names_no_program(tmp_path):
    assert program_name(str(tmp_path / "missing.lnk")) is None
    folder = tmp_path / "folder.lnk"
    folder.mkdir()
    assert program_name(str(folder)) is None


def test_overly_large_shortcut_is_not_read(tmp_path):
    data = shortcut()
    path = tmp_path / "Large.lnk"
    path.write_bytes(data + bytes(MAX_SHORTCUT - len(data)))
    assert program_name(str(path)) == "paint.exe"
    path.write_bytes(data + bytes(MAX_SHORTCUT - len(data) + 1))
    assert program_name(str(path)) is None
