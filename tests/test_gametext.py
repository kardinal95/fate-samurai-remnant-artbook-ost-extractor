from pathlib import Path

import pytest

from fakes import write_titles
from samurai_remnant import layout
from samurai_remnant.formats import gametext


@pytest.mark.parametrize("count", [4, 5, 6])
def test_music_titles_need_exactly_one_table_per_language(tmp_path: Path, count: int) -> None:
    write_titles(tmp_path, tuple(f"t{i}" for i in range(count)))
    titles = gametext.music_titles(tmp_path / layout.TEXT_ARCHIVE)
    if count == len(gametext.LANGS):
        assert list(titles) == list(gametext.LANGS)
        assert titles["en"][1] == "t1 1"
    else:
        assert titles == {}


def test_titles_with_control_characters_are_dropped(tmp_path: Path) -> None:
    spoof = "T" + chr(0x1B) + "]0;spoofed" + chr(7)
    bidi = "evil" + chr(0x202E) + "gpj.exe"
    write_titles(tmp_path, overrides={4: spoof, 5: bidi, 6: "Fate — 英霊剣豪"})
    en = gametext.music_titles(tmp_path / layout.TEXT_ARCHIVE)["en"]
    assert en[4:8] == ["", "", "Fate — 英霊剣豪", "en 7"]
