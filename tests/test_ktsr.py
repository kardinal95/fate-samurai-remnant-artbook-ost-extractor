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
