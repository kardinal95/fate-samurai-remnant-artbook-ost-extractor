"""Music titles from the game's own text.

The music-player titles live in an ``ARCH`` archive that stores UI text uncompressed
(``layout.TEXT_ARCHIVE``). Each language has a table of 160 strings indexed by
cue number (index 1 = ``bgm001``)::

    u32 count (=160), u32 size, u32 0, u32 0,
    u32 offset[count]   # each relative to its own position
    char strings[]      # UTF-8, NUL-terminated

Five tables appear in this order: ja, en, ko, zh-Hans, zh-Hant.
"""

from __future__ import annotations

import re
import struct
from enum import StrEnum
from pathlib import Path

TABLE_SIZE = 160


class Lang(StrEnum):
    """Title language, in the order the game stores its tables."""

    JA = "ja"
    EN = "en"
    KO = "ko"
    ZH_HANS = "zh-hans"
    ZH_HANT = "zh-hant"


LANGS = tuple(Lang)
_ANCHOR = b"bgm_mv00\0"
# Control characters and bidi overrides: no real title has them, and in a title they could
# drive the terminal or disguise a file name. Such a title is dropped (read as empty).
_UNSAFE = re.compile("[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def _parse(data: bytes, pos: int) -> list[str] | None:
    count, = struct.unpack_from("<I", data, pos)
    if count != TABLE_SIZE:
        return None
    table = pos + 16
    out = []
    for i in range(count):
        p = table + 4 * i
        if p + 4 > len(data):
            return None
        off, = struct.unpack_from("<I", data, p)
        if not 0 < off < 0x10000:
            return None
        s = p + off
        e = data.find(b"\0", s, s + 512)
        if e < 0:
            return None
        try:
            text = data[s:e].decode("utf-8")
        except UnicodeDecodeError:
            return None
        out.append("" if _UNSAFE.search(text) else text)
    return out


def music_titles(archive: Path) -> dict[str, list[str]]:
    """Return {lang: [title by cue index]}; empty unless exactly one table per language is found."""
    data = archive.read_bytes()
    anchor = data.find(_ANCHOR)
    if anchor < 0:
        return {}
    lo, hi = max(0, anchor - 0x8000), min(len(data), anchor + 0x10000)
    tables: list[list[str]] = []
    pos = data.find(struct.pack("<I", TABLE_SIZE), lo, hi)
    while 0 <= pos < hi:
        t = _parse(data, pos)
        if t and t[1]:
            tables.append(t)
        pos = data.find(struct.pack("<I", TABLE_SIZE), pos + 1, hi)
    if len(tables) != len(LANGS):
        return {}  # the tables are matched to languages by order, so any other count is unsafe
    return dict(zip(LANGS, tables, strict=True))
