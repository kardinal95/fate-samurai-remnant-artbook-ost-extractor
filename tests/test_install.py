from pathlib import Path

import pytest

from samurai_remnant import install, layout


def test_find_game_dir_reads_steam_library_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    steam, library = tmp_path / "Steam", tmp_path / "Lib"
    game = library / "steamapps" / "common" / layout.GAME_FOLDER
    (game / layout.DATA_DIR).mkdir(parents=True)
    (game / layout.ROOT_RDX).write_bytes(b"")
    (steam / "steamapps").mkdir(parents=True)
    escaped = str(library).replace("\\", "\\\\")
    vdf = f'"libraryfolders"\n{{\n "0"\n {{\n  "path"\t\t"{escaped}"\n }}\n}}\n'
    (steam / "steamapps" / "libraryfolders.vdf").write_text(vdf)
    monkeypatch.delenv(install.ENV_VAR, raising=False)
    monkeypatch.setattr(install, "_steam_roots", lambda: [steam])
    assert install.find_game_dir() == game
    monkeypatch.setenv(install.ENV_VAR, str(tmp_path))
    assert install.find_game_dir() == tmp_path


def test_open_install_finds_the_dlc_streams_and_titles(fake_game: Path) -> None:
    inst = install.open_install(fake_game)
    assert inst.artbook_archive == fake_game / layout.ARTBOOK_4K and inst.artbook_is_4k
    assert inst.bgm_streams == [fake_game / layout.BGM_STREAMS[0]]
    assert inst.text_archive == fake_game / layout.TEXT_ARCHIVE
    (fake_game / layout.TEXT_ARCHIVE).unlink()
    assert install.open_install(fake_game).text_archive is None
