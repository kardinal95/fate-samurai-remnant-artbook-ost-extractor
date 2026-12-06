import struct
import zlib
from pathlib import Path

import pytest

from fakes import idrk
from samurai_remnant.errors import BadArchive
from samurai_remnant.formats.fdata import IDRK, MAX_RATIO, MAX_UNPACKED, entries, inflate, read_rdx_groups


def test_entries_are_listed_in_order_and_read_back(tmp_path: Path) -> None:
    archive = tmp_path / "a.fdata"
    archive.write_bytes(b"PDRK0000" + b"\0" * 8 + idrk(1, b"first") + idrk(2, b"second"))
    found = list(entries(archive))
    assert [(e.type, e.read()) for e in found] == [(1, b"first"), (2, b"second")]


def test_inflate_chunks_with_padding() -> None:
    parts = [b"a" * 100, b"b" * 50]
    raw = b"".join(struct.pack("<H", len(c := zlib.compress(p))) + b"\0" * 8 + c for p in parts)
    assert inflate(raw + b"\0\0", 150) == b"a" * 100 + b"b" * 50


def raw_entry(esize: int, stored: int, usize: int) -> bytes:
    """An IDRK entry header with arbitrary sizes and no payload."""
    return IDRK + struct.pack("<QQQ", esize, stored, usize) + bytes(4) + struct.pack("<II", 0, 1) + bytes(4)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (raw_entry(0, 0, 0), "bad entry sizes"),  # used to yield the same entry forever
        (raw_entry(0x10, 0, 0), "bad entry sizes"),
        (raw_entry(0x1000, 0x10, 0x10), "bad entry sizes"),  # runs past the end of the file
        (raw_entry(0x40, 0x11, 0x11) + bytes(0x10), "bad entry sizes"),  # payload overlaps the header
        (raw_entry(0x40, 0x10, 0x10 * 1033) + bytes(0x10), "implausible unpacked size"),
        (IDRK + bytes(0x10), "truncated entry"),
    ],
)
def test_malformed_entries_are_a_bad_archive(tmp_path: Path, entry: bytes, message: str) -> None:
    archive = tmp_path / "a.fdata"
    archive.write_bytes(b"PDRK0000" + bytes(8) + idrk(1, b"ok") + entry)
    with pytest.raises(BadArchive, match=rf"a\.fdata: {message} at 0x"):
        list(entries(archive))


def test_inflate_stops_at_the_declared_size() -> None:
    chunk = zlib.compress(bytes(1 << 20))  # 1 MiB of zeros in about 1 KiB
    raw = struct.pack("<H", len(chunk)) + bytes(8) + chunk
    assert inflate(raw, 1000) == bytes(1000)


def test_rdx_groups_map_archive_names(tmp_path: Path) -> None:
    rdx = tmp_path / "root.rdx"
    rdx.write_bytes(struct.pack("<HBBI", 0, 2, 0xFF, 0x8AC3603E) + struct.pack("<HBBI", 1, 0xFF, 0xFF, 0x1))
    assert read_rdx_groups(rdx) == {"0x8ac3603e.fdata": 2, "0x00000001.fdata": 0xFF}


def test_an_entry_too_large_for_any_texture_is_a_bad_archive(tmp_path: Path) -> None:
    stored = MAX_UNPACKED // MAX_RATIO + 1  # passes the ratio check, so only the absolute cap stops it
    archive = tmp_path / "a.fdata"
    archive.write_bytes(b"PDRK0000" + bytes(8) + raw_entry(0x30 + stored, stored, MAX_UNPACKED + 1) + bytes(stored))
    with pytest.raises(BadArchive, match="implausible unpacked size"):
        list(entries(archive))


def test_read_head_unpacks_only_the_chunks_it_needs(tmp_path: Path) -> None:
    parts = [b"a" * 100, b"b" * 100]
    payload = b"".join(struct.pack("<H", len(c := zlib.compress(p))) + bytes(8) + c for p in parts)
    head = IDRK + struct.pack("<QQQ", 0x30 + len(payload), len(payload), 200) + bytes(4) + struct.pack("<II", 0, 1)
    archive = tmp_path / "a.fdata"
    archive.write_bytes(b"PDRK0000" + bytes(8) + head + bytes(4) + payload + idrk(2, b"plain"))
    packed, plain = entries(archive)
    assert packed.read_head(10) == b"a" * 10
    assert packed.read_head(150) == b"a" * 100 + b"b" * 50
    assert packed.read_head(1000) == packed.read() == b"a" * 100 + b"b" * 100
    assert plain.read_head(3) == b"pla"
