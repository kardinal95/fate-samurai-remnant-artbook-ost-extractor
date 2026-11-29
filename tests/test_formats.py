import json
import struct
import zlib
from importlib import resources

from fsr_deluxe.formats.fdata import inflate
from fsr_deluxe.formats.ktsr import kt_hash


def test_kt_hash_matches_game_cue_ids() -> None:
    assert kt_hash("bgm001") == 0x74D17869
    assert kt_hash("BGM091") == 0x842D1600


def test_inflate_chunks_with_padding() -> None:
    parts = [b"a" * 100, b"b" * 50]
    raw = b"".join(struct.pack("<H", len(c := zlib.compress(p))) + b"\0" * 8 + c for p in parts)
    assert inflate(raw + b"\0\0", 150) == b"a" * 100 + b"b" * 50


def test_album_table_is_complete() -> None:
    album = json.loads(resources.files("fsr_deluxe").joinpath("data/ost.json").read_text(encoding="utf-8"))
    tracks = album["tracks"]
    assert len(tracks) == 94
    assert [sum(t["disc"] == d for t in tracks) for d in range(1, 6)] == [21, 23, 25, 20, 5]
    cues = [t["cue"] for t in tracks]
    assert len(set(cues)) == 94
    assert set(cues) | {"bgm002", "bgm090"} == {f"bgm{i:03d}" for i in range(1, 97)}
