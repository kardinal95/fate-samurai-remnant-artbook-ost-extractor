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
