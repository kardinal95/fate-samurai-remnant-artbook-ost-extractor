"""The pre-export analysis: errors for unreadable data, warnings for drift from the tested build."""

from pathlib import Path

import pytest

from fakes import FAKE_OGG, RED_BC1, idrk, sprite, texture, write_artbook, write_stream, write_titles
from samurai_remnant import __version__, analyze, layout
from samurai_remnant.errors import BadArchive
from samurai_remnant.formats.fdata import TYPE_G1T, TYPE_SPRITE
from samurai_remnant.install import open_install, steam_build

TESTED = layout.TESTED_BUILD


@pytest.fixture
def as_tested(monkeypatch: pytest.MonkeyPatch) -> None:
    """Expect exactly the fake game's artbook (3 pages, 1 background, 64x64), so a clean fake reports nothing."""
    monkeypatch.setattr(analyze, "EXPECTED_SECTIONS", {"01_ArtWorks": 1, "02_Characters": 1, "04_World": 1})
    monkeypatch.setattr(analyze, "EXPECTED_BACKGROUNDS", 1)
    monkeypatch.setattr(analyze, "PAGE_SIDE", {True: 64, False: 64})


def test_an_install_like_the_tested_one_reports_nothing(fake_game: Path, as_tested: None) -> None:
    report = analyze.analyze(open_install(fake_game))
    assert (report.errors, report.warnings) == ([], [])
    report.raise_errors()


def test_drift_from_the_tested_build_is_a_warning_that_says_what_differs(fake_game: Path) -> None:
    report = analyze.analyze(open_install(fake_game))
    assert report.errors == []
    assert report.warnings == [
        "0x8ac3603e.fdata: 3 artbook pages (01_ArtWorks: 1, 02_Characters: 1, 03_Enemies: 0, 04_World: 1); "
        f"build {TESTED} has 189 (01_ArtWorks: 6, 02_Characters: 117, 03_Enemies: 26, 04_World: 40)",
        f"0x8ac3603e.fdata: 1 viewer background; build {TESTED} has 5",
        "0x8ac3603e.fdata: 4 page textures not 4096x4096: "
        "stl_01_ArtWorks_000, stl_02_Characters_0000_01, stl_04_World_000, stl_artbook_bg_01",
    ]


def test_another_steam_build_is_named(fake_game: Path, as_tested: None) -> None:
    inst = open_install(fake_game)
    inst.build = TESTED + 1
    assert analyze.analyze(inst).warnings == [
        f"the game is Steam build {TESTED + 1}, not the one fsr-extract {__version__} was tested on ({TESTED}); "
        "if an export looks wrong, check for a newer fsr-extract"
    ]


def test_the_steam_build_comes_from_the_library_manifest(tmp_path: Path) -> None:
    game = tmp_path / "steamapps" / "common" / layout.GAME_FOLDER
    game.mkdir(parents=True)
    assert steam_build(game) is None
    manifest = tmp_path / "steamapps" / f"appmanifest_{layout.STEAM_APP_ID}.acf"
    manifest.write_text('"AppState"\n{\n\t"appid"\t\t"1902690"\n\t"buildid"\t\t"123"\n}\n', encoding="utf-8")
    assert steam_build(game) == 123


def test_every_error_is_listed_with_what_to_do(fake_game: Path, as_tested: None) -> None:
    good, short = texture(0x59, RED_BC1, 6), texture(0x59, RED_BC1, 6)[:-1]
    (fake_game / layout.ARTBOOK_4K).write_bytes(
        b"PDRK0000" + bytes(8)
        + idrk(TYPE_G1T, good) + idrk(TYPE_SPRITE, sprite("stl_01_ArtWorks_000"))
        + idrk(TYPE_G1T, short) + idrk(TYPE_SPRITE, sprite("stl_04_World_000"))
        + idrk(TYPE_G1T, short) + idrk(TYPE_SPRITE, sprite("stl_04_World_001", (1e-9, 0.5)))
    )
    write_stream(fake_game / layout.BGM_STREAMS[0], {"bgm004": 0}, ogg=b"RIFF" + FAKE_OGG[4:])
    inst = open_install(fake_game)
    report = analyze.analyze(inst)
    assert report.errors == [
        "0x8ac3603e.fdata, page stl_04_World_000: G1T pixel data truncated",
        "0x8ac3603e.fdata, page stl_04_World_001: G1T pixel data truncated",
        "0x272c6efb.file: cue bgm004 is not KOVS-wrapped Ogg",
    ]
    with pytest.raises(BadArchive) as caught:
        report.raise_errors()
    message = str(caught.value)
    assert message.startswith(f"fsr-extract {__version__} cannot read this game data:\n  - 0x8ac3603e.fdata")
    assert "otherwise have Steam verify the game files" in message
    inst.build = TESTED
    with pytest.raises(BadArchive, match="so the files are probably damaged: have Steam verify") as caught:
        analyze.analyze(inst).raise_errors()
    assert "newer fsr-extract" not in str(caught.value)
    inst.build = TESTED + 1
    with pytest.raises(BadArchive, match=f"This is Steam build {TESTED + 1} .* check for a newer fsr-extract"):
        analyze.analyze(inst).raise_errors()


def test_a_sprite_under_one_pixel_is_an_error(fake_game: Path, as_tested: None) -> None:
    (fake_game / layout.ARTBOOK_4K).write_bytes(
        b"PDRK0000" + bytes(8)
        + idrk(TYPE_G1T, texture(0x59, RED_BC1, 6)) + idrk(TYPE_SPRITE, sprite("stl_01_ArtWorks_000", (1e-9, 0.5)))
    )
    assert analyze.analyze(open_install(fake_game)).errors == [
        "0x8ac3603e.fdata, page stl_01_ArtWorks_000: sprite stl_01_ArtWorks_000 is under one pixel"
    ]


@pytest.mark.parametrize("rect", [(float("nan"), 0.5), (float("inf"), 0.5), (-1.0, 0.5), (0.0, 0.5), (0.5, 40.0)])
def test_a_rect_outside_its_texture_is_an_error(fake_game: Path, as_tested: None, rect: tuple[float, float]) -> None:
    write_artbook(fake_game / layout.ARTBOOK_4K, [])
    archive = fake_game / layout.ARTBOOK_4K
    archive.write_bytes(archive.read_bytes() + idrk(TYPE_G1T, texture(0x59, RED_BC1, 6))
                        + idrk(TYPE_SPRITE, sprite("stl_01_ArtWorks_000", rect)))
    (error,) = analyze.analyze(open_install(fake_game)).errors
    assert error.startswith("0x8ac3603e.fdata: entry at 0x") and "has a rect outside its texture" in error


def test_new_content_and_missing_titles_are_warnings(fake_game: Path, as_tested: None) -> None:
    write_artbook(fake_game / layout.ARTBOOK_4K,
                  ["stl_02_Characters_0000_01", "stl_04_World_000", "stl_05_Music_000", "stl_artbook_bg_01"])
    write_stream(fake_game / layout.BGM_STREAMS[0], {"bgm004": 0, "bgm097": 0})
    write_titles(fake_game, overrides={4: "bgm004", 5: "T\x1b]0;spoofed\x07"})  # a placeholder and a dropped title
    report = analyze.analyze(open_install(fake_game))
    assert report.errors == []
    assert ("0x8ac3603e.fdata: skipping 1 image outside the known sections: stl_05_Music_000"
            in report.warnings)
    assert ("0x8ac3603e.fdata: page stl_01_ArtWorks_000, the soundtrack's default cover, is missing"
            in report.warnings)
    assert ("the music files hold 1 sound not on the album; "
            "a game update may have added music this version does not export") in report.warnings
    untitled = [w for w in report.warnings if w.startswith("game text has no usable")]
    assert len(untitled) == 5  # one per language
    assert untitled[1] == "game text has no usable en title for 2 cues (bgm004, bgm005); the album's titles are used"


def test_only_what_the_command_reads_is_checked(fake_game: Path, as_tested: None) -> None:
    write_stream(fake_game / layout.BGM_STREAMS[0], {"bgm004": 0}, ogg=b"RIFF" + FAKE_OGG[4:])
    write_artbook(fake_game / layout.ARTBOOK_4K, ["stl_01_ArtWorks_000", "stl_01_artworks_000"])
    inst = open_install(fake_game)
    assert analyze.analyze(inst, soundtrack=False).errors == [
        "0x8ac3603e.fdata: sprite name 'stl_01_artworks_000' appears twice"
    ]
    assert analyze.analyze(inst, pages=False).errors == ["0x272c6efb.file: cue bgm004 is not KOVS-wrapped Ogg"]
