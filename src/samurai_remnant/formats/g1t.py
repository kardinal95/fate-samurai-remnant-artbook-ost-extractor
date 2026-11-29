"""G1T textures and the sprite records that crop them.

A G1T (v0600) holds one or more BCn textures; only the first is read. In ``.fdata``
archives each G1T entry is followed by a sprite record (``fdata.TYPE_SPRITE``)::

    u32 count, char name[0x5C] (NUL-padded), f32 u1, f32 v1, ...

``(u1, v1)`` is the sprite's bottom-right corner in the texture's UV space. Records with
a count other than 1 are UI atlases.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from PIL import Image

from ..errors import BadArchive

# G1T pixel format -> (BCn number for Pillow's "bcn" decoder, bytes per 4x4 block, output mode).
_FORMATS = {0x59: (1, 8, "RGB"), 0x5B: (3, 16, "RGBA")}
MAX_SIDE = 8192  # artbook pages are 4096 wide; anything past this is not a real page
SPRITE_SIZE = 0x68  # count + name + (u1, v1)


def decode(data: bytes) -> Image.Image:
    """Decode the first texture of a G1T: BC1 as RGB, BC3 as RGBA.

    Raises ``BadArchive`` for anything else, for a texture larger than ``MAX_SIDE``
    on either side, or for one whose pixel data runs past the end.
    """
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
    bcn, block_bytes, mode = _FORMATS[fmt]
    w, h = 1 << (dims & 15), 1 << (dims >> 4)
    if w > MAX_SIDE or h > MAX_SIDE:
        raise BadArchive(f"G1T texture too large ({w}x{h})")
    pix = off + 8 + (struct.unpack_from("<I", data, off + 8)[0] if ext else 0)
    n = w * h * block_bytes // 16
    if pix + n > len(data):
        raise BadArchive("G1T pixel data truncated")
    return Image.frombytes("RGBA", (w, h), data[pix : pix + n], "bcn", bcn).convert(mode)


@dataclass(frozen=True)
class Sprite:
    name: str
    rect: tuple[float, float]  # (u1, v1) in the preceding texture

    def crop(self, im: Image.Image) -> Image.Image:
        """The sprite's part of the decoded texture."""
        u1, v1 = self.rect
        return im.crop((0, 0, round(u1 * im.width), round(v1 * im.height)))


def read_sprite(rec: bytes) -> Sprite | None:
    """Parse a single-sprite record; ``None`` for a multi-sprite atlas.

    Raises ``BadArchive`` for a truncated record or a name that is not NUL-terminated ASCII.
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
    return Sprite(name, (u1, v1))
