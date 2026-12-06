import struct
from pathlib import Path

import pytest

from fakes import FAKE_OGG, write_stream
from samurai_remnant.errors import BadArchive
from samurai_remnant.formats import ktsr


def test_kt_hash_matches_game_cue_ids() -> None:
    assert ktsr.kt_hash("bgm001") == 0x74D17869
    assert ktsr.kt_hash("BGM091") == 0x842D1600


def test_sound_is_found_and_unscrambled(tmp_path: Path) -> None:
    path = tmp_path / "stream.file"
    write_stream(path, {"bgm001": 4800})
    (sound,) = ktsr.sounds(path)
    assert (sound.sound_id, sound.loop_start) == (0x74D17869, 4800)
    assert sound.ogg() == FAKE_OGG


def test_a_sound_that_is_not_ogg_is_a_bad_archive(tmp_path: Path) -> None:
    path = tmp_path / "stream.file"
    write_stream(path, {"bgm001": 0}, ogg=b"RIFF" + FAKE_OGG[4:])
    (sound,) = ktsr.sounds(path)
    with pytest.raises(BadArchive, match="not KOVS-wrapped Ogg"):
        sound.ogg()


def _patched(path: Path, offset: int, value: bytes) -> Path:
    data = bytearray(path.read_bytes())
    data[offset : offset + len(value)] = value
    path.write_bytes(bytes(data))
    return path


RECORD = 0x88  # the first record; its header is u32 type, size, sound id, header size


def test_a_record_past_the_end_of_the_file_is_a_bad_archive(tmp_path: Path) -> None:
    write_stream(path := tmp_path / "stream.file", {"bgm001": 0})
    _patched(path, RECORD + 4, struct.pack("<I", 1 << 30))
    with pytest.raises(BadArchive, match="bad record size at 0x88"):
        list(ktsr.sounds(path))


def test_a_sound_past_its_record_is_a_bad_archive(tmp_path: Path) -> None:
    write_stream(path := tmp_path / "stream.file", {"bgm001": 0})
    _patched(path, RECORD + 0x20 + 4, struct.pack("<I", 0xFFFFFFFF))  # the KOVS ogg size
    with pytest.raises(BadArchive, match="runs past its record"):
        list(ktsr.sounds(path))


def test_a_kovs_header_past_the_record_head_is_not_read(tmp_path: Path) -> None:
    write_stream(path := tmp_path / "stream.file", {"bgm001": 0})
    _patched(path, RECORD + 12, struct.pack("<I", 0x3C))
    _patched(path, RECORD + 0x3C, b"KOVS")  # used to end in struct.error
    assert list(ktsr.sounds(path)) == []


def test_head_is_the_unscrambled_start_of_the_stream(tmp_path: Path) -> None:
    write_stream(path := tmp_path / "stream.file", {"bgm001": 0})
    (sound,) = ktsr.sounds(path)
    assert sound.head() == b"OggS" and sound.head(8) == FAKE_OGG[:8]
