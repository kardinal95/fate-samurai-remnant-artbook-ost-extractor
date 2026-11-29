"""Readers for the KT engine containers used by Fate/Samurai Remnant.

All readers open game files read-only and never write next to them.

- ``.fdata`` archives: a ``PDRK0000`` header followed by ``IDRK0000`` entries.
- ``.file`` stream files in ``b6e28c40/data``: a single ``IDRK0000`` entry each.
- ``root.rdx``: 8-byte records ``u16 index, u8 group, u8 0xFF, u32 archive hash``.
"""

from __future__ import annotations

import os
import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

IDRK = b"IDRK0000"

# Entry type ids (KT type hashes).
TYPE_G1T = 0xAFBEC60C  # texture container
TYPE_SPRITE = 0xF20DE437  # sprite record: name + crop rect for the preceding G1T


@dataclass(frozen=True)
class Entry:
    path: Path
    offset: int
    ktid: int
    type: int
    size: int  # uncompressed size
    stored: int  # compressed (stored) size
    data_offset: int

    def read(self) -> bytes:
        with open(self.path, "rb") as fh:
            fh.seek(self.data_offset)
            raw = fh.read(self.stored)
        return inflate(raw, self.size)


def entries(path: Path) -> Iterator[Entry]:
    """Yield every IDRK entry in an archive without reading payloads."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        pos = fh.read(4096).find(IDRK)
        while 0 <= pos < size:
            fh.seek(pos)
            head = fh.read(0x30)
            if head[:8] != IDRK:
                # Entries can be padded: resync on the next marker.
                fh.seek(pos)
                j = fh.read(1 << 20).find(IDRK)
                if j < 0:
                    return
                pos += j
                continue
            esize, stored, usize = struct.unpack_from("<QQQ", head, 8)
            ktid, typ = struct.unpack_from("<II", head, 0x24)
            yield Entry(path, pos, ktid, typ, usize, stored, pos + esize - stored)
            pos += esize


def inflate(raw: bytes, usize: int) -> bytes:
    """Undo KT chunked zlib: chunks of ``u16 len, 8 bytes, len bytes``."""
    if len(raw) == usize:
        return raw
    out = bytearray()
    p = 0
    while p + 10 <= len(raw) and len(out) < usize:
        length = struct.unpack_from("<H", raw, p)[0]
        chunk = raw[p + 10 : p + 10 + length]
        try:
            out += zlib.decompress(chunk)
        except zlib.error:
            out += chunk  # stored chunk
        p += length + 10
    return bytes(out[:usize])


def kt_hash(name: str) -> int:
    """Case-insensitive KT name hash (``bgm001`` -> 0x74D17869)."""
    s = name.lower()
    h = ord(s[0]) * 31
    p = 31
    for c in s[1:]:
        p *= 31
        h += ord(c) * p
    return h & 0xFFFFFFFF


def read_rdx_groups(rdx: Path) -> dict[str, int]:
    """Map ``0x%08x.fdata`` file names to their content group (0xFF = base game)."""
    data = rdx.read_bytes()
    groups: dict[str, int] = {}
    for i in range(0, len(data) - 7, 8):
        _, group, _, h = struct.unpack_from("<HBBI", data, i)
        groups[f"0x{h:08x}.fdata"] = group
    return groups
