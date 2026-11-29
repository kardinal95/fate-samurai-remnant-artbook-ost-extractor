"""KTSR stream files (``b6e28c40/data/*.file``) and the KOVS sounds inside them.

Layout measured on game v1.3.2:

- file = IDRK entry (0x38 bytes) -> ``TSRS`` (0x10) -> ``KTSR`` header (0x40, type 0x0294DDFC = stream)
- then records from 0x88: ``u32 type 0x15F4D409, u32 record size, u32 sound id,
  u32 header size (0x20), u32 KOVS size, ...``; the KOVS block starts at record + header size.
- KOVS: ``"KOVS", u32 ogg size, u32 loop start (samples), u32 flags, ...`` (0x20 bytes),
  then an Ogg Vorbis file whose first 0x100 bytes are XOR-ed with their offset.

The sound id is ``kt_hash(cue name)``; music cues are named ``bgm001``... ``bgm096``.
"""

from __future__ import annotations

import os
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ..errors import BadArchive

STREAM_RECORD = 0x15F4D409


@dataclass(frozen=True)
class Sound:
    path: Path
    sound_id: int
    kovs_offset: int
    ogg_size: int
    loop_start: int  # in samples; 0 = no loop point

    def ogg(self) -> bytes:
        """The original Ogg Vorbis stream, bit-exact (lossless)."""
        with open(self.path, "rb") as fh:
            fh.seek(self.kovs_offset + 0x20)
            data = bytearray(fh.read(self.ogg_size))
        for i in range(min(0x100, len(data))):
            data[i] ^= i
        if data[:4] != b"OggS":
            raise BadArchive(f"{self.path.name}: sound {self.sound_id:08x} is not KOVS-wrapped Ogg")
        return bytes(data)


def kt_hash(name: str) -> int:
    """Case-insensitive KT name hash (``bgm001`` -> 0x74D17869)."""
    s = name.lower()
    h = ord(s[0]) * 31
    p = 31
    for c in s[1:]:
        p *= 31
        h += ord(c) * p
    return h & 0xFFFFFFFF


def sounds(path: Path) -> Iterator[Sound]:
    """Yield every KOVS sound in a KTSR stream file (nothing if it is not one)."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(0x88)
        if head[0x48:0x4C] != b"KTSR":
            return
        p = 0x88
        while p + 0x40 <= size:
            fh.seek(p)
            rec = fh.read(0x40)
            typ, rsize, sid, hsize = struct.unpack_from("<4I", rec, 0)
            if rsize == 0:
                break
            if typ == STREAM_RECORD and rec[hsize : hsize + 4] == b"KOVS":
                ogg_size, loop_start = struct.unpack_from("<II", rec, hsize + 4)
                yield Sound(path, sid, p + hsize, ogg_size, loop_start)
            p += rsize
