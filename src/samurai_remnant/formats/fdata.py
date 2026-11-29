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

from ..errors import BadArchive

IDRK = b"IDRK0000"
HEADER_SIZE = 0x30  # fixed part of an IDRK entry header; the payload sits at the end of the entry
# Deflate cannot expand data more than ~1032:1, so a larger declared size is a lie. Real entries
# reach about 320:1 (a base-game archive), which is why there is no tighter ratio cap.
MAX_RATIO = 1032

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
    """Yield every IDRK entry in an archive without reading payloads.

    Raises ``BadArchive`` for an entry whose sizes do not fit the file.
    """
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
            if len(head) < HEADER_SIZE:
                raise BadArchive(f"{path.name}: truncated entry at 0x{pos:x}")
            esize, stored, usize = struct.unpack_from("<QQQ", head, 8)
            if esize < HEADER_SIZE or pos + esize > size or stored > esize - HEADER_SIZE:
                raise BadArchive(f"{path.name}: bad entry sizes at 0x{pos:x}")
            if usize > stored * MAX_RATIO:
                raise BadArchive(f"{path.name}: implausible unpacked size at 0x{pos:x}")
            ktid, typ = struct.unpack_from("<II", head, 0x24)
            yield Entry(path, pos, ktid, typ, usize, stored, pos + esize - stored)
            pos += esize


def inflate(raw: bytes, usize: int) -> bytes:
    """Undo KT chunked zlib: chunks of ``u16 len, 8 bytes, len bytes``.

    Never produces more than ``usize`` bytes, however well a chunk compresses.
    """
    if len(raw) == usize:
        return raw
    out = bytearray()
    p = 0
    while p + 10 <= len(raw) and len(out) < usize:
        length = struct.unpack_from("<H", raw, p)[0]
        chunk = raw[p + 10 : p + 10 + length]
        try:
            out += zlib.decompressobj().decompress(chunk, usize - len(out))
        except zlib.error:
            out += chunk  # stored chunk
        p += length + 10
    return bytes(out[:usize])


def read_rdx_groups(rdx: Path) -> dict[str, int]:
    """Map ``0x%08x.fdata`` file names to their content group (0xFF = base game)."""
    data = rdx.read_bytes()
    groups: dict[str, int] = {}
    for i in range(0, len(data) - 7, 8):
        _, group, _, h = struct.unpack_from("<HBBI", data, i)
        groups[f"0x{h:08x}.fdata"] = group
    return groups
