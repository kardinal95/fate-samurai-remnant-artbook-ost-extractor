"""G1T textures and the sprite records that crop them.

A G1T (v0600) holds one or more BCn textures; only the first is read. In ``.fdata``
archives each G1T entry is followed by a sprite record (``fdata.TYPE_SPRITE``)::

    u32 count, char name[0x5C] (NUL-padded), f32 u1, f32 v1, ...

``(u1, v1)`` is the sprite's bottom-right corner in the texture's UV space. Records with
a count other than 1 are UI atlases.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from PIL import Image

from ..errors import BadArchive

# G1T pixel format -> (BCn number for Pillow's "bcn" decoder, bytes per 4x4 block, output mode).
_FORMATS = {0x59: (1, 8, "RGB"), 0x5B: (3, 16, "RGBA")}
MAX_SIDE = 8192  # artbook pages are 4096 wide; anything past this is not a real page
MIN_SIDE = 4  # one BCn block
SPRITE_SIZE = 0x68  # count + name + (u1, v1)
MAX_SPRITE_RECORD = 0x1000  # single sprites are 0x6C bytes; the 2K archive's UI atlas is 0xAFC
HEADER_BYTES = 0x100  # enough of a G1T for header() on every artbook texture


@dataclass(frozen=True)
class Texture:
    """The first texture of a G1T, as its header describes it."""

    format: int  # G1T pixel format: 0x59 BC1, 0x5B BC3
    width: int
    height: int
    pixels: int  # offset of the pixel data
    size: int  # bytes of pixel data


def header(data: bytes, total: int | None = None) -> Texture:
    """Parse and check the first texture's header.

    ``data`` can be only the start of the G1T (``HEADER_BYTES`` is enough), with ``total``
    its full size. Raises ``BadArchive`` for a pixel format other than BC1/BC3, a side
    outside ``MIN_SIDE``..``MAX_SIDE``, or pixel data that runs past the end.
    """
    total = len(data) if total is None else total
    if data[:4] != b"GT1G" or len(data) < 20:
        raise BadArchive("not a G1T texture")
    table, = struct.unpack_from("<I", data, 12)
    if table + 4 > len(data):
        raise BadArchive("G1T texture table out of range")
    off = table + struct.unpack_from("<I", data, table)[0]
    if off + 12 > len(data):
        raise BadArchive("G1T texture header out of range")
    fmt, dims, ext = data[off + 1], data[off + 2], data[off + 7]
    if fmt not in _FORMATS:
        raise BadArchive(f"unsupported G1T pixel format 0x{fmt:02x}")
    w, h = 1 << (dims & 15), 1 << (dims >> 4)
    if w > MAX_SIDE or h > MAX_SIDE:
        raise BadArchive(f"G1T texture too large ({w}x{h})")
    if w < MIN_SIDE or h < MIN_SIDE:
        raise BadArchive(f"G1T texture too small ({w}x{h})")
    pix = off + 8 + (struct.unpack_from("<I", data, off + 8)[0] if ext else 0)
    n = w * h * _FORMATS[fmt][1] // 16
    if pix + n > total:
        raise BadArchive("G1T pixel data truncated")
    return Texture(fmt, w, h, pix, n)


def decode(data: bytes) -> Image.Image:
    """Decode the first texture of a G1T: BC1 as RGB, BC3 as RGBA.

    Raises ``BadArchive`` for anything ``header`` refuses, or pixel data Pillow cannot decode.
    """
    tex = header(data)
    bcn, _, mode = _FORMATS[tex.format]
    try:
        im = Image.frombytes("RGBA", (tex.width, tex.height), data[tex.pixels : tex.pixels + tex.size], "bcn", bcn)
    except ValueError as e:
        raise BadArchive(f"G1T pixel data unreadable: {e}") from None
    return im.convert(mode)


@dataclass(frozen=True)
class Sprite:
    name: str
    rect: tuple[float, float]  # (u1, v1) in the preceding texture

    def box(self, width: int, height: int) -> tuple[int, int, int, int]:
        """The sprite's crop box in a texture of this size. Raises ``BadArchive`` if it is under a pixel."""
        u1, v1 = self.rect
        right, bottom = round(u1 * width), round(v1 * height)
        if right < 1 or bottom < 1:
            raise BadArchive(f"sprite {self.name} is under one pixel")
        return 0, 0, right, bottom

    def crop(self, im: Image.Image) -> Image.Image:
        """The sprite's part of the decoded texture."""
        return im.crop(self.box(im.width, im.height))


def read_sprite(rec: bytes) -> Sprite | None:
    """Parse a single-sprite record; ``None`` for a multi-sprite atlas.

    Raises ``BadArchive`` for a truncated record, a name that is not NUL-terminated ASCII,
    or a rect outside the texture (each corner coordinate must be in (0, 1]).
    """
    if len(rec) < 4:
        raise BadArchive("truncated sprite record")
    count, = struct.unpack_from("<I", rec, 0)
    if count != 1:
        return None
    if len(rec) < SPRITE_SIZE:
        raise BadArchive("truncated sprite record")
    end = rec.find(0, 4, 0x60)  # the name field is NUL-padded
    if end < 0:
        raise BadArchive("sprite name is not NUL-terminated")
    try:
        name = rec[4:end].decode("ascii")
    except UnicodeDecodeError:
        raise BadArchive(f"sprite name is not ASCII: {rec[4:end]!r}") from None
    u1, v1 = struct.unpack_from("<ff", rec, 0x60)
    if not all(math.isfinite(c) and 0 < c <= 1 for c in (u1, v1)):
        raise BadArchive(f"sprite {name} has a rect outside its texture: ({u1}, {v1})")
    return Sprite(name, (u1, v1))
