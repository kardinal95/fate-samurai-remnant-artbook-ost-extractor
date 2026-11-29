"""The fsr-deluxe commands end to end, run against the synthetic install from conftest."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from fsr_deluxe import cli, install, ost


def test_info_reports_what_can_be_exported(fake_game: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--game", str(fake_game), "info"]) == 0
    out = capsys.readouterr().out
    assert "Digital Artbook & Soundtrack DLC: installed (4K pages" in out
    assert "Music titles in game text: ja, en, ko, zh-hans, zh-hant" in out
    assert "Artbook pages: 3 (01_ArtWorks: 1, 02_Characters: 1, 04_World: 1), 1 backgrounds" in out
    assert "Soundtrack tracks resolved: 1/94" in out


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("pdf", ["Fate Samurai Remnant - Digital Artbook.pdf"]),
        ("html", ["artbook/index.html", "artbook/pages/stl_artbook_bg_01.jpg", "artbook/thumbs/stl_04_World_000.jpg"]),
        ("png", ["artbook-pages/stl_01_ArtWorks_000.png", "artbook-pages/stl_04_World_000.png"]),
        ("jpg", ["artbook-pages/stl_02_Characters_0000_01.jpg"]),
    ],
)
def test_artbook_formats(fake_game: Path, tmp_path: Path, fmt: str, expected: list[str]) -> None:
    out = tmp_path / "out"
    assert cli.main(["artbook", "--game", str(fake_game), "--out", str(out), "--format", fmt]) == 0
    for name in expected:
        assert (out / name).is_file(), name
    if fmt == "html":
        index = (out / "artbook" / "index.html").read_text(encoding="utf-8")
        assert '"title": "Characters"' in index and "/*DATA*/" not in index


def test_ost_writes_tracks_cover_and_playlist(
    fake_game: Path, tmp_path: Path, no_audio_tools: list[tuple[Any, ...]], capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert cli.main(["ost", "--game", str(fake_game), "--out", str(out)]) == 0
    album = out / "Fate Samurai Remnant OST"
    assert (album / "Disc 1" / "01 en 4.ogg").is_file()  # title taken from the game's English table
    assert (album / "playlist.m3u8").read_text(encoding="utf-8") == "#EXTM3U\nDisc 1/01 en 4.ogg\n"
    with Image.open(album / "cover.jpg") as cover:
        assert cover.size == (1000, 1000)
    assert "cue bgm074 not found" in capsys.readouterr().out


def test_ost_uses_a_given_cover_and_falls_back_to_japanese_titles(
    fake_game: Path, tmp_path: Path, no_audio_tools: list[tuple[Any, ...]]
) -> None:
    (fake_game / "ebc8c781" / "170b1e1e.bin").unlink()
    Image.new("RGB", (40, 20), "blue").save(tmp_path / "art.png")
    out = tmp_path / "out"
    assert cli.main(["ost", "--game", str(fake_game), "--out", str(out), "--cover", str(tmp_path / "art.png")]) == 0
    album = out / "Fate Samurai Remnant OST"
    first = ost.load_album()["tracks"][0]
    assert [p.name for p in (album / "Disc 1").iterdir()] == [f"01 {ost._safe(first['title_ja'])}.ogg"]
    with Image.open(album / "cover.jpg") as cover:
        assert cover.getpixel((500, 500)) == pytest.approx((0, 0, 254), abs=2)


def test_exports_need_the_dlc(fake_game: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (fake_game / install.DATA_DIR / install.ARTBOOK_4K).unlink()
    for cmd in ("artbook", "ost"):
        assert cli.main([cmd, "--game", str(fake_game), "--out", str(tmp_path / "out")]) == 2
        assert "not installed" in capsys.readouterr().err


def test_main_reports_a_missing_or_wrong_game_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "find_game_dir", lambda: None)
    assert cli.main(["info"]) == 2
    assert "Could not find Fate/Samurai Remnant" in capsys.readouterr().err
    assert cli.main(["--game", str(tmp_path), "info"]) == 2
    assert "does not look like a Fate/Samurai Remnant install" in capsys.readouterr().err
