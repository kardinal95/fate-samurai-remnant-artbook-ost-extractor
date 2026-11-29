import struct

import pytest

from fakes import RED_BC1, sprite, texture
from samurai_remnant.formats import g1t


def test_decode_and_crop_a_bc1_texture() -> None:
    im = g1t.Sprite("page", (0.5, 1.0)).crop(g1t.decode(texture(0x59, RED_BC1)))
    assert im.size == (4, 8) and im.mode == "RGB"
    assert im.getpixel((0, 0)) == (255, 0, 0)


def test_decode_rejects_other_formats() -> None:
    with pytest.raises(ValueError, match="not a G1T"):
        g1t.decode(b"DDS " + b"\0" * 60)
    with pytest.raises(ValueError, match="0x01"):
        g1t.decode(texture(0x01, RED_BC1))


def test_read_sprite_skips_atlases() -> None:
    assert g1t.read_sprite(sprite("stl_04_World_000", (0.75, 0.5))) == g1t.Sprite("stl_04_World_000", (0.75, 0.5))
    assert g1t.read_sprite(struct.pack("<I", 2) + sprite("atlas")[4:]) is None
