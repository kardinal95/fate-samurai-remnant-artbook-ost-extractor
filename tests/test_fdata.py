import struct
import zlib
from pathlib import Path

from fakes import idrk
from samurai_remnant.formats.fdata import entries, inflate, read_rdx_groups


def test_entries_are_listed_in_order_and_read_back(tmp_path: Path) -> None:
    archive = tmp_path / "a.fdata"
    archive.write_bytes(b"PDRK0000" + b"\0" * 8 + idrk(1, b"first") + idrk(2, b"second"))
    found = list(entries(archive))
    assert [(e.type, e.read()) for e in found] == [(1, b"first"), (2, b"second")]


def test_inflate_chunks_with_padding() -> None:
    parts = [b"a" * 100, b"b" * 50]
    raw = b"".join(struct.pack("<H", len(c := zlib.compress(p))) + b"\0" * 8 + c for p in parts)
    assert inflate(raw + b"\0\0", 150) == b"a" * 100 + b"b" * 50


def test_rdx_groups_map_archive_names(tmp_path: Path) -> None:
    rdx = tmp_path / "root.rdx"
    rdx.write_bytes(struct.pack("<HBBI", 0, 2, 0xFF, 0x8AC3603E) + struct.pack("<HBBI", 1, 0xFF, 0xFF, 0x1))
    assert read_rdx_groups(rdx) == {"0x8ac3603e.fdata": 2, "0x00000001.fdata": 0xFF}
