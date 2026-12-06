import struct

import pytest

from fakes import RED_BC1, sprite, texture
from samurai_remnant.errors import BadArchive
from samurai_remnant.formats import g1t


def test_decode_and_crop_a_bc1_texture() -> None:
    im = g1t.Sprite("page", (0.5, 1.0)).crop(g1t.decode(texture(0x59, RED_BC1)))
    assert im.size == (4, 8) and im.mode == "RGB"
    assert im.getpixel((0, 0)) == (255, 0, 0)


def test_decode_rejects_other_formats() -> None:
    with pytest.raises(BadArchive, match="not a G1T"):
        g1t.decode(b"DDS " + b"\0" * 60)
    with pytest.raises(BadArchive, match="0x01"):
        g1t.decode(texture(0x01, RED_BC1))


def test_decode_rejects_oversized_textures() -> None:
    head = bytearray(texture(0x59, RED_BC1)[:32])  # file header, offset table, texture header at 24
    head[24 + 2] = 14 << 4 | 13  # 8192 wide (allowed), 16384 high
    with pytest.raises(BadArchive, match=r"too large \(8192x16384\)"):
        g1t.decode(bytes(head) + RED_BC1)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (texture(0x59, RED_BC1)[:-1], "pixel data truncated"),
        (texture(0x59, RED_BC1)[:30], "header out of range"),
        (b"GT1G0600" + struct.pack("<III", 0, 0xFFFF, 1), "table out of range"),
    ],
)
def test_decode_rejects_truncated_textures(data: bytes, message: str) -> None:
    with pytest.raises(BadArchive, match=message):
        g1t.decode(data)


def test_read_sprite_skips_atlases() -> None:
    assert g1t.read_sprite(sprite("stl_04_World_000", (0.75, 0.5))) == g1t.Sprite("stl_04_World_000", (0.75, 0.5))
    assert g1t.read_sprite(struct.pack("<I", 2) + sprite("atlas")[4:]) is None


@pytest.mark.parametrize(
    ("rec", "message"),
    [
        (b"\1\0", "truncated"),
        (sprite("page")[:0x40], "truncated"),
        (struct.pack("<I", 1) + b"x" * 0x5C + b"\0" * 12, "not NUL-terminated"),
        (struct.pack("<I", 1) + "stl_é".encode().ljust(0x5C, b"\0") + b"\0" * 12, "not ASCII"),
    ],
)
def test_read_sprite_rejects_malformed_records(rec: bytes, message: str) -> None:
    with pytest.raises(BadArchive, match=message):
        g1t.read_sprite(rec)


def test_header_checks_a_texture_from_its_first_bytes() -> None:
    data = texture(0x59, RED_BC1, 6)
    assert g1t.header(data[: g1t.HEADER_BYTES], len(data)) == g1t.header(data) == g1t.Texture(0x59, 64, 64, 32, 2048)
    with pytest.raises(BadArchive, match="truncated"):
        g1t.header(data[: g1t.HEADER_BYTES], len(data) - 1)


def test_decode_rejects_textures_under_one_block() -> None:
    with pytest.raises(BadArchive, match=r"too small \(2x2\)"):
        g1t.decode(texture(0x59, RED_BC1, 1) + bytes(8))  # a whole header, then one block of pixels


@pytest.mark.parametrize("rect", [(float("nan"), 0.5), (0.5, float("inf")), (-1.0, 0.5), (0.0, 0.5), (0.5, 1.5)])
def test_read_sprite_rejects_rects_outside_the_texture(rect: tuple[float, float]) -> None:
    with pytest.raises(BadArchive, match="rect outside its texture"):
        g1t.read_sprite(sprite("page", rect))


def test_a_sprite_under_one_pixel_cannot_be_cropped() -> None:
    with pytest.raises(BadArchive, match="under one pixel"):
        g1t.Sprite("page", (1e-9, 1.0)).crop(g1t.decode(texture(0x59, RED_BC1)))
