"""Which program a shortcut starts, for adding it to the programs (F1).

Only the bytes of the shortcut are read, as Microsoft describes them in
[MS-SHLLINK]. Nothing is resolved, started or looked up on the network, so a
shortcut that Windows would have to resolve names no program.
"""

import struct

HEADER_SIZE = 0x4C
# 00021401-0000-0000-C000-000000000046, as it is stored.
LINK_CLSID = bytes.fromhex("0114020000000000c000000000000046")
HAS_ID_LIST = 0x1
HAS_LINK_INFO = 0x2
FORCE_NO_LINK_INFO = 0x100
HAS_DARWIN_ID = 0x1000
DIRECTORY = 0x10
# Of the LinkInfo.
LOCAL = 0x1
SMALL_HEADER = 0x1C
UNICODE_HEADER = 0x24


class Damaged(Exception):
    pass


def target_name(data: bytes) -> str | None:
    """Return the file name of what the shortcut starts, or None if it is unknown."""
    try:
        return _target_name(data)
    except (struct.error, UnicodeDecodeError, Damaged):
        return None


def _target_name(data: bytes) -> str | None:
    size, clsid, flags, attributes = struct.unpack_from("<I16sII", data)
    if size != HEADER_SIZE or clsid != LINK_CLSID:
        return None
    # Only Windows can find out where these point, or the LinkInfo is ignored.
    if flags & (FORCE_NO_LINK_INFO | HAS_DARWIN_ID) or not flags & HAS_LINK_INFO:
        return None
    if attributes & DIRECTORY:
        return None
    offset = HEADER_SIZE
    if flags & HAS_ID_LIST:
        (list_size,) = struct.unpack_from("<H", data, offset)
        offset += 2 + list_size
    info_size, header_size, info_flags, _, base, _, suffix = struct.unpack_from(
        "<7I", data, offset
    )
    info = data[offset : offset + info_size]
    # Every text must start after the header and end inside of the LinkInfo.
    if len(info) != info_size or header_size < SMALL_HEADER:
        raise Damaged
    wide_base = wide_suffix = 0
    if header_size >= UNICODE_HEADER:
        wide_base, wide_suffix = struct.unpack_from("<2I", info, SMALL_HEADER)
    # The suffix is added to the base path, so it has the file name if any.
    path = _text(info, header_size, wide_suffix, wide=True) if wide_suffix else ""
    path = path or _text(info, header_size, suffix)
    if not path and info_flags & LOCAL:
        if wide_base:
            path = _text(info, header_size, wide_base, wide=True)
        path = path or _text(info, header_size, base)
    return path.rsplit("\\", 1)[-1] or None


def _text(info: bytes, header_size: int, offset: int, wide: bool = False) -> str:
    """Return the text at this offset, which must end inside of the LinkInfo."""
    if not header_size <= offset < len(info):
        raise Damaged
    if not wide:
        end = info.find(b"\0", offset)
        if end < 0:
            raise Damaged
        # The ANSI code page of Windows.
        return info[offset:end].decode("mbcs")
    for end in range(offset, len(info) - 1, 2):
        if info[end : end + 2] == b"\0\0":
            return info[offset:end].decode("utf-16-le")
    raise Damaged
