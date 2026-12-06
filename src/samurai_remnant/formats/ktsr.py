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
RECORD_HEAD = 0x40  # what sounds() reads of each record; the KOVS header must fit in it
KOVS_HEADER = 0x20


@dataclass(frozen=True)
class Sound:
    path: Path
    sound_id: int
    kovs_offset: int
    ogg_size: int
    loop_start: int  # in samples; 0 = no loop point

    def head(self, n: int = 4) -> bytes:
        """The first ``n`` bytes of the Ogg stream, unscrambled (``b"OggS"`` for a real one)."""
        with open(self.path, "rb") as fh:
            fh.seek(self.kovs_offset + KOVS_HEADER)
            data = bytearray(fh.read(min(n, self.ogg_size)))
        for i in range(min(0x100, len(data))):
            data[i] ^= i
        return bytes(data)

    def ogg(self) -> bytes:
        """The original Ogg Vorbis stream, bit-exact (lossless)."""
        with open(self.path, "rb") as fh:
            fh.seek(self.kovs_offset + KOVS_HEADER)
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
    """Yield every KOVS sound in a KTSR stream file (nothing if it is not one).

    Raises ``BadArchive`` for a record that runs past the file, or a sound past its record.
    """
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(0x88)
        if head[0x48:0x4C] != b"KTSR":
            return
        p = 0x88
        while p + RECORD_HEAD <= size:
            fh.seek(p)
            rec = fh.read(RECORD_HEAD)
            typ, rsize, sid, hsize = struct.unpack_from("<4I", rec, 0)
            if rsize == 0:
                break
            if rsize < 0x10 or p + rsize > size:
                raise BadArchive(f"{path.name}: bad record size at 0x{p:x}")
            # hsize + 12: the KOVS magic, ogg size and loop start must lie inside the bytes read.
            if typ == STREAM_RECORD and hsize + 12 <= RECORD_HEAD and rec[hsize : hsize + 4] == b"KOVS":
                ogg_size, loop_start = struct.unpack_from("<II", rec, hsize + 4)
                if hsize + KOVS_HEADER + ogg_size > rsize:
                    raise BadArchive(f"{path.name}: sound {sid:08x} runs past its record")
                yield Sound(path, sid, p + hsize, ogg_size, loop_start)
            p += rsize
