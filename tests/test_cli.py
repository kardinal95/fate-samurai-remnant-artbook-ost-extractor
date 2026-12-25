"""The fsr-extract commands end to end, run against the synthetic install from conftest."""

import io
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from typer.testing import CliRunner

from fakes import FAKE_OGG, RED_BC1, idrk, sprite, texture, write_artbook, write_stream
from samurai_remnant import __version__, artbook, cli, layout, ost
from samurai_remnant.errors import BadArchive
from samurai_remnant.formats.fdata import TYPE_G1T, TYPE_SPRITE


def test_info_reports_what_can_be_exported(fake_game: Path, runner: CliRunner) -> None:
    result = runner.invoke(cli.app, ["info", "--game", str(fake_game)])
    assert result.exit_code == 0, result.output
    assert "Digital Artbook & Soundtrack DLC: installed (4K pages)" in result.stdout
    assert "Artbook: 3 pages (Art Works 1, Characters 1, World 1) and 1 background\n" in result.stdout
    assert "Soundtrack: 1 of 94 tracks found; titles in ja, en, ko, zh-hans, zh-hant" in result.stdout


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("pdf", ["Fate Samurai Remnant - Digital Artbook.pdf"]),
        ("html", ["artbook/index.html", "artbook/pages/stl_artbook_bg_01.jpg", "artbook/thumbs/stl_04_World_000.jpg"]),
        ("png", ["artbook-pages/stl_01_ArtWorks_000.png", "artbook-pages/stl_04_World_000.png"]),
        ("jpg", ["artbook-pages/stl_02_Characters_0000_01.jpg"]),
    ],
)
def test_artbook_formats(fake_game: Path, tmp_path: Path, runner: CliRunner, fmt: str, expected: list[str]) -> None:
    out = tmp_path / "out"
    result = runner.invoke(cli.app, ["artbook", "--game", str(fake_game), "--out", str(out), "--format", fmt])
    assert result.exit_code == 0, result.output
    pages = 4 if fmt == "html" else 3  # the viewer also gets the background
    assert f"{pages}/{pages}" in result.stdout
    for name in expected:
        assert (out / name).is_file(), name
    if fmt == "html":
        index = (out / "artbook" / "index.html").read_text(encoding="utf-8")
        assert '"title": "Characters"' in index and "/*DATA*/" not in index


def test_ost_writes_tracks_cover_and_playlist(
    fake_game: Path, tmp_path: Path, runner: CliRunner, no_audio_tools: list[tuple[Any, ...]]
) -> None:
    out = tmp_path / "out"
    result = runner.invoke(cli.app, ["ost", "--game", str(fake_game), "--out", str(out)])
    assert result.exit_code == 0, result.output
    album = out / "Fate Samurai Remnant OST"
    # title taken from the game's English table; the default export copies the looped stream bit-exact
    assert (album / "Disc 1" / "01 en 4.ogg").read_bytes() == FAKE_OGG
    assert no_audio_tools == []
    assert (album / "playlist.m3u8").read_text(encoding="utf-8") == "#EXTM3U\nDisc 1/01 en 4.ogg\n"
    with Image.open(album / "cover.jpg") as cover:
        assert cover.size == (1000, 1000)
    assert "Wrote 1 track to" in result.stdout
    # one warning for all missing tracks, not one each
    assert "93 of 94 album tracks not found in the game files (1-02, 1-03, 1-04, 1-05, 1-06, ...)" in result.stdout
    assert result.stdout.count("not found in the game files") == 1


def test_ost_uses_a_given_cover_and_falls_back_to_japanese_titles(
    fake_game: Path, tmp_path: Path, runner: CliRunner, no_audio_tools: list[tuple[Any, ...]]
) -> None:
    (fake_game / layout.TEXT_ARCHIVE).unlink()
    Image.new("RGB", (40, 20), "blue").save(tmp_path / "art.png")
    out = tmp_path / "out"
    args = ["ost", "--game", str(fake_game), "--out", str(out), "--cover", str(tmp_path / "art.png")]
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    album = out / "Fate Samurai Remnant OST"
    first = ost.load_album()["tracks"][0]
    assert [p.name for p in (album / "Disc 1").iterdir()] == [f"01 {ost.writer.safe_name(first['title_ja'])}.ogg"]
    with Image.open(album / "cover.jpg") as cover:
        assert cover.getpixel((500, 500)) == pytest.approx((0, 0, 254), abs=2)


def test_version(runner: CliRunner) -> None:
    result = runner.invoke(cli.app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_a_missing_or_wrong_game_folder_exits_3(
    tmp_path: Path, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "find_game_dir", lambda: None)
    result = runner.invoke(cli.app, ["info"])
    assert result.exit_code == 3
    assert "error: Could not find Fate/Samurai Remnant" in result.stderr
    assert r'--game "D:\My Games\FateSamuraiRemnant"' in result.stderr
    result = runner.invoke(cli.app, ["info", "--game", str(tmp_path / "missing")])
    assert result.exit_code == 3
    assert "is not the Fate/Samurai Remnant game folder" in result.stderr
    assert "FSR_GAME_DIR" not in result.stderr
    monkeypatch.undo()
    monkeypatch.setenv("FSR_GAME_DIR", str(tmp_path / "missing"))
    result = runner.invoke(cli.app, ["info"])
    assert result.exit_code == 3
    assert "This folder comes from the FSR_GAME_DIR environment variable." in result.stderr


def test_exports_need_the_dlc_and_exit_4(fake_game: Path, tmp_path: Path, runner: CliRunner) -> None:
    (fake_game / layout.ARTBOOK_4K).unlink()
    for cmd in ("artbook", "ost"):
        result = runner.invoke(cli.app, [cmd, "--game", str(fake_game), "--out", str(tmp_path / "out")])
        assert result.exit_code == 4, cmd
        assert f"DLC is not installed in {fake_game}" in result.stderr
        assert "Properties > DLC" in result.stderr
        assert "https://store.steampowered.com/app/2426930/" in result.stderr
    assert not (tmp_path / "out").exists()


def test_info_without_the_dlc_offers_no_export(fake_game: Path, runner: CliRunner) -> None:
    (fake_game / layout.ARTBOOK_4K).unlink()
    result = runner.invoke(cli.app, ["info", "--game", str(fake_game)])
    assert result.exit_code == 0, result.output
    assert "NOT installed, so neither the artbook nor the soundtrack can be exported" in result.stdout
    assert "https://store.steampowered.com/app/2426930/" in result.stdout
    assert "tracks found" not in result.stdout


def test_a_tampered_artbook_exits_6_and_writes_nothing(fake_game: Path, tmp_path: Path, runner: CliRunner) -> None:
    write_artbook(fake_game / layout.ARTBOOK_4K, ["stl_01_ArtWorks_000", "stl_01_ArtWorks_x/../../evil"])
    out = tmp_path / "out"
    for fmt in ("pdf", "html", "png"):
        result = runner.invoke(cli.app, ["artbook", "--game", str(fake_game), "--out", str(out), "--format", fmt])
        assert result.exit_code == 6, fmt
        assert "unexpected sprite name 'stl_01_ArtWorks_x/../../evil'" in result.stderr
    assert sorted(p.name for p in tmp_path.iterdir()) == ["game"]  # neither out/ nor an escaped evil.* file


def test_a_corrupt_texture_exits_6_without_a_traceback(fake_game: Path, tmp_path: Path, runner: CliRunner) -> None:
    archive = fake_game / layout.ARTBOOK_4K
    tex = texture(0x59, RED_BC1, 6)[:-1]
    archive.write_bytes(b"PDRK0000" + bytes(8) + idrk(TYPE_G1T, tex) + idrk(TYPE_SPRITE, sprite("stl_01_ArtWorks_000")))
    result = runner.invoke(cli.app, ["artbook", "--game", str(fake_game), "--out", str(tmp_path / "out")])
    assert result.exit_code == 6
    assert f"{archive.name}, page stl_01_ArtWorks_000: G1T pixel data truncated" in result.stderr
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_export_failures_exit_5(
    fake_game: Path, tmp_path: Path, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    result = runner.invoke(cli.app, ["ost", "--game", str(fake_game), "--out", str(tmp_path), "--format", "flac"])
    assert result.exit_code == 5
    assert "error: ffmpeg was not found on PATH" in result.stderr
    assert result.stdout == ""  # no progress bar or data warnings before the error
    monkeypatch.setattr(ost, "plan_tracks", lambda *a: ([], []))
    result = runner.invoke(cli.app, ["ost", "--game", str(fake_game), "--out", str(tmp_path)])
    assert result.exit_code == 5
    assert "No soundtrack tracks found" in result.stderr


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["artbook", "--quality", "0"], "--quality"),
        (["artbook", "--format", "gif"], "--format"),
        (["ost", "--loops", "0"], "--loops"),
        (["ost", "--fade", "-1"], "--fade"),
        (["ost", "--cover", "missing.png"], "--cover"),
        (["ost", "--cover", "{readme}", "--no-cover"], "cannot be combined with --no-cover"),
        (["ost", "--cover", "{readme}"], "is not a readable image"),
        (["ost", "--out", "{game}/sub"], "refusing to write into the game folder"),
    ],
)
def test_bad_options_exit_2(fake_game: Path, runner: CliRunner, args: list[str], message: str) -> None:
    readme = Path(__file__).parents[1] / "README.md"
    args = [a.format(readme=readme, game=fake_game) for a in args]
    result = runner.invoke(cli.app, [*args, "--game", str(fake_game)])
    assert result.exit_code == 2, result.output
    assert message in result.stderr
    assert not (fake_game / "sub").exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["info", "--game", *r"D:\My Games\FSR copy".split()], r'in quotes: --game "D:\My Games\FSR copy"'),
        (["ost", "--out", *"D:\\My Games\\".split(), "--format", "mp3"], r'in quotes: --out "D:\My Games"'),
        (["ost", "mp3"], "unexpected extra argument(s) (mp3)"),
    ],
)
def test_an_unquoted_path_is_shown_with_quotes(runner: CliRunner, args: list[str], message: str) -> None:
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 2, result.output
    assert message in result.stderr
    assert ("in quotes" in result.stderr) == ("in quotes" in message)


@pytest.mark.skipif(sys.platform != "win32", reason="a quote is a valid file name character elsewhere")
def test_a_backslash_before_the_closing_quote_is_understood(
    fake_game: Path, tmp_path: Path, runner: CliRunner
) -> None:
    game = fake_game.rename(tmp_path / "my game")
    args = ["artbook", "--game", f'{game}" --format png --out {tmp_path}\\out"']  # as Windows passes it on
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    assert (tmp_path / "out" / "artbook-pages" / "stl_01_ArtWorks_000.png").is_file()
    # A second path with spaces has lost its quotes: stop instead of guessing.
    result = runner.invoke(cli.app, ["artbook", "--game", f'{game}" --out {tmp_path}\\my', "art"])
    assert result.exit_code == 2, result.output
    assert "Leave out the backslash before a closing quote" in result.stderr
    assert not (tmp_path / "my").exists()


def test_stray_quotes_are_split_where_the_value_ended() -> None:
    split = cli._split_stray_quotes
    assert split(['--game=D:\\My Games" --loops 2']) == ["--game=D:\\My Games\\", "--loops", "2"]
    assert split(["--game", "D:\\My Games"]) == ["--game", "D:\\My Games"]
    (root,) = split(['D:"'])
    assert root.endswith("\\")  # a drive root needs its backslash back


def test_redirected_output_is_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    redirected = io.TextIOWrapper(raw, encoding="cp1252")  # a Windows console's code page, written to a file
    monkeypatch.setattr(sys, "stdout", redirected)
    cli._utf8_when_redirected()
    sys.stdout.write("英霊剣豪")
    redirected.flush()
    assert raw.getvalue().decode("utf-8") == "英霊剣豪"


def test_info_lists_unreadable_game_data_and_exits_6(fake_game: Path, runner: CliRunner) -> None:
    write_stream(fake_game / layout.BGM_STREAMS[0], {"bgm004": 0}, ogg=b"RIFF" + FAKE_OGG[4:])
    result = runner.invoke(cli.app, ["info", "--game", str(fake_game)])
    assert result.exit_code == 6
    assert "Steam build: unknown" in result.stdout
    assert "cannot read this game data:" in result.stderr
    assert "0x272c6efb.file: cue bgm004 is not KOVS-wrapped Ogg" in result.stderr
    assert "Artbook: " not in result.stdout


def test_unreadable_data_met_during_an_export_says_what_to_do(
    fake_game: Path, tmp_path: Path, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any) -> None:
        raise BadArchive("some.fdata: broken")

    monkeypatch.setattr(ost, "export", fail)
    monkeypatch.setattr(artbook, "export_pdf", fail)
    for cmd in ("artbook", "ost"):
        result = runner.invoke(cli.app, [cmd, "--game", str(fake_game), "--out", str(tmp_path / "out")])
        assert result.exit_code == 6, cmd
        assert "cannot read this game data:\n  - some.fdata: broken\n" in result.stderr
        assert "have Steam verify the game files" in result.stderr


def test_exports_warn_about_drift_and_go_on(fake_game: Path, tmp_path: Path, runner: CliRunner) -> None:
    result = runner.invoke(cli.app, ["artbook", "--game", str(fake_game), "--out", str(tmp_path / "out")])
    assert result.exit_code == 0, result.output
    assert "warning: 0x8ac3603e.fdata: 3 artbook pages" in result.stdout
    assert (tmp_path / "out" / "Fate Samurai Remnant - Digital Artbook.pdf").is_file()
