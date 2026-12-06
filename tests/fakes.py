"""Builders for synthetic game files, so tests never need the real game."""

import struct
from pathlib import Path

from samurai_remnant import layout
from samurai_remnant.formats import gametext
from samurai_remnant.formats.fdata import IDRK, TYPE_G1T, TYPE_SPRITE
from samurai_remnant.formats.ktsr import STREAM_RECORD, kt_hash

RED_BC1 = struct.pack("<HHI", 0xF800, 0xF800, 0)  # 4x4 block, both endpoints pure red
OPAQUE_BC3 = b"\xff\xff" + b"\0" * 6 + RED_BC1  # BC3 = alpha block + BC1 colour block
FAKE_OGG = b"OggS" + bytes(range(4, 250)) * 2


def texture(fmt: int, block: bytes, size_log2: int = 3) -> bytes:
    """A one-texture G1T (v0600) of 2**size_log2 square pixels filled with ``block``."""
    header = bytes([0x00, fmt, size_log2 << 4 | size_log2, 0, 0, 0, 0, 0])
    blocks = (1 << size_log2) // 4
    return b"GT1G0600" + struct.pack("<III", 0, 20, 1) + struct.pack("<I", 4) + header + block * blocks**2


def sprite(name: str, rect: tuple[float, float] = (1.0, 0.5)) -> bytes:
    return struct.pack("<I", 1) + name.encode("ascii").ljust(0x5C, b"\0") + struct.pack("<ff", *rect) + b"\0" * 8


def idrk(typ: int, payload: bytes) -> bytes:
    """An uncompressed IDRK entry with a 0x30-byte header."""
    sizes = struct.pack("<QQQ", 0x30 + len(payload), len(payload), len(payload))
    return IDRK + sizes + b"\0" * 4 + struct.pack("<II", 0, typ) + b"\0" * 4 + payload


def write_artbook(path: Path, names: list[str]) -> None:
    """An artbook archive with one 64x32 page per sprite name; ``stl_artbook_bg_*`` names get a BC3 texture."""
    body = b""
    for name in names:
        tex = texture(0x5B, OPAQUE_BC3, 6) if name.startswith("stl_artbook_bg_") else texture(0x59, RED_BC1, 6)
        body += idrk(TYPE_G1T, tex) + idrk(TYPE_SPRITE, sprite(name))
    path.write_bytes(b"PDRK0000" + b"\0" * 8 + body)


def write_stream(path: Path, cues: dict[str, int], ogg: bytes = FAKE_OGG) -> None:
    """A KTSR stream file holding one KOVS sound per cue name, with the given loop starts."""
    scrambled = bytearray(ogg)
    for i in range(min(0x100, len(scrambled))):
        scrambled[i] ^= i
    records = b""
    for cue, loop_start in cues.items():
        kovs = b"KOVS" + struct.pack("<III", len(ogg), loop_start, 0) + b"\0" * 16 + bytes(scrambled)
        head = struct.pack("<4I", STREAM_RECORD, 0x20 + len(kovs), kt_hash(cue), 0x20) + b"\0" * 16
        records += head + kovs
    path.write_bytes(b"\0" * 0x48 + b"KTSR" + b"\0" * 0x3C + records + b"\0" * 0x40)


def title_table(lang: str, overrides: dict[int, str] | None = None) -> bytes:
    """A 160-entry music-title table whose entry i reads ``"<lang> <i>"``, or ``overrides[i]``."""
    texts = [(overrides or {}).get(i, f"{lang} {i}") for i in range(gametext.TABLE_SIZE)]
    strings = [text.encode() + b"\0" for text in texts]
    offsets: list[int] = []
    pos = 16 + 4 * gametext.TABLE_SIZE
    for i, text in enumerate(strings):
        offsets.append(pos - (16 + 4 * i))  # each offset is relative to its own slot
        pos += len(text)
    header = struct.pack("<IIII", gametext.TABLE_SIZE, pos, 0, 0)
    return header + struct.pack(f"<{len(offsets)}I", *offsets) + b"".join(strings)


def write_titles(game: Path, langs: tuple[str, ...] = gametext.LANGS, overrides: dict[int, str] | None = None) -> None:
    """The title archive with one table per language; ``overrides`` replaces entries in every table."""
    archive = game / layout.TEXT_ARCHIVE
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(b"bgm_mv00\0" + b"".join(title_table(lang, overrides) for lang in langs))
