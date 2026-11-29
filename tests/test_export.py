"""Exporter and CLI behaviour, tested with synthetic data (no game files needed)."""

import struct
import subprocess
from pathlib import Path
from typing import Any

import pikepdf
import pytest
from mutagen.id3 import ID3

from fakes import FAKE_OGG, RED_BC1, g1t, write_stream, write_titles
from fsr_deluxe import artbook, cli, gametext, install, ktsr, ost
from fsr_deluxe.errors import ExportError
from fsr_deluxe.fdata import read_rdx_groups


def _track(tmp_path: Path, loop_start: int = 0, number: int = 1) -> ost.Track:
    path = tmp_path / f"stream{number}.file"
    write_stream(path, {"bgm001": loop_start})
    (sound,) = ktsr.sounds(path)
    return ost.Track(disc=1, number=number, disc_total=1, track_total=2, cue="bgm001", title="Title",
                     artist="Artist feat. Singer", album="Album", sound=sound)


def test_cli_default_ost_export_is_bit_exact(tmp_path: Path, no_audio_tools: list[tuple[Any, ...]]) -> None:
    args = cli.build_parser().parse_args(["ost"])
    written = ost.export([_track(tmp_path, loop_start=48000)], tmp_path / "out", args.format, args.loops, args.fade)
    assert written[0].read_bytes() == FAKE_OGG
    assert no_audio_tools == []


def test_loops_render_only_tracks_with_a_loop_point(tmp_path: Path, no_audio_tools: list[tuple[Any, ...]]) -> None:
    plain, looped = _track(tmp_path, 0), _track(tmp_path, 48000, number=2)
    written = ost.export([plain, looped], tmp_path / "out", ost.Format.OGG, loops=2, fade=10.0)
    assert written[0].read_bytes() == FAKE_OGG
    assert no_audio_tools == [("ogg", 1.0, 100.0, 2, 10.0)]


def test_missing_ffmpeg_fails_before_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    with pytest.raises(ExportError):
        ost.export([_track(tmp_path)], tmp_path / "out", ost.Format.FLAC)
    assert not (tmp_path / "out").exists()


def test_render_builds_the_loop_filter_and_wraps_ffmpeg_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def run(cmd: list[str], check: bool) -> None:
        calls.append(cmd)
        if len(calls) > 1:
            raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(subprocess, "run", run)
    src, dst = tmp_path / "in.ogg", tmp_path / "out.flac"
    ost._render("ffmpeg", src, dst, ost.Format.FLAC, loop_start=2.0, length=10.0, passes=2, fade=5.0)
    graph = calls[0][calls[0].index("-filter_complex") + 1]
    assert "atrim=start=2.000000" in graph and "concat=n=2" in graph
    assert "afade=t=out:st=13.000000:d=5.000000" in graph  # 10 s + one 8 s loop body, minus the fade
    assert calls[0][-1] == str(dst)
    with pytest.raises(ExportError, match="out.flac"):
        ost._render("ffmpeg", src, dst, ost.Format.MP3, 0.0, 10.0, 1, 0.0)


def test_mp3_tags_are_written_as_id3(tmp_path: Path) -> None:
    path = tmp_path / "track.mp3"
    path.write_bytes(b"\0" * 128)
    cover = ost.cover_from_page(artbook.decode_page(g1t(0x59, RED_BC1), (1.0, 0.5)), size=16)
    ost._tag(path, ost.Format.MP3, _track(tmp_path), ost.load_album(), cover)
    tags = ID3(path)
    assert tags["TIT2"].text == ["Title"]
    assert tags["TCOM"].text == ["Artist"]  # composer is the artist without the featured singer
    assert tags["TRCK"].text == ["1/2"]
    assert tags["APIC:Cover"].data == cover


def test_game_option_works_before_and_after_the_subcommand() -> None:
    parse = cli.build_parser().parse_args
    assert parse(["--game", "X", "info"]).game == Path("X")
    assert parse(["ost", "--game", "X"]).game == Path("X")
    assert parse(["info"]).game is None


def test_find_game_dir_reads_steam_library_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    steam, library = tmp_path / "Steam", tmp_path / "Lib"
    game = library / "steamapps" / "common" / install.GAME_FOLDER
    (game / install.DATA_DIR).mkdir(parents=True)
    (game / install.DATA_DIR / "root.rdx").write_bytes(b"")
    (steam / "steamapps").mkdir(parents=True)
    escaped = str(library).replace("\\", "\\\\")
    vdf = f'"libraryfolders"\n{{\n "0"\n {{\n  "path"\t\t"{escaped}"\n }}\n}}\n'
    (steam / "steamapps" / "libraryfolders.vdf").write_text(vdf)
    monkeypatch.delenv(install.ENV_VAR, raising=False)
    monkeypatch.setattr(install, "_steam_roots", lambda: [steam])
    assert install.find_game_dir() == game
    monkeypatch.setenv(install.ENV_VAR, str(tmp_path))
    assert install.find_game_dir() == tmp_path


def test_out_dir_refuses_the_game_folder(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        cli._out_dir(tmp_path / "game" / "sub", tmp_path / "game")
    assert cli._out_dir(tmp_path / "out", tmp_path / "game") == (tmp_path / "out").resolve()


def test_ktsr_sound_is_found_and_unscrambled(tmp_path: Path) -> None:
    path = tmp_path / "stream.file"
    write_stream(path, {"bgm001": 4800})
    (sound,) = ktsr.sounds(path)
    assert (sound.sound_id, sound.loop_start) == (0x74D17869, 4800)
    assert sound.ogg() == FAKE_OGG


def test_decode_page_crops_a_bc1_texture() -> None:
    im = artbook.decode_page(g1t(0x59, RED_BC1), (0.5, 1.0))
    assert im.size == (4, 8) and im.mode == "RGB"
    assert im.getpixel((0, 0)) == (255, 0, 0)


def test_decode_page_rejects_other_formats() -> None:
    with pytest.raises(ValueError, match="not a G1T"):
        artbook.decode_page(b"DDS " + b"\0" * 60, (1.0, 1.0))
    with pytest.raises(ValueError, match="0x01"):
        artbook.decode_page(g1t(0x01, RED_BC1), (1.0, 1.0))


@pytest.mark.parametrize("count", [4, 5, 6])
def test_music_titles_need_exactly_one_table_per_language(tmp_path: Path, count: int) -> None:
    write_titles(tmp_path, tuple(f"t{i}" for i in range(count)))
    titles = gametext.music_titles(tmp_path)
    if count == len(gametext.LANGS):
        assert list(titles) == list(gametext.LANGS)
        assert titles["en"][1] == "t1 1"
    else:
        assert titles == {}


def test_export_pdf_writes_one_page_per_book_page(fake_game: Path, tmp_path: Path) -> None:
    pages = artbook.scan_pages(fake_game / install.DATA_DIR / install.ARTBOOK_4K)
    out = artbook.export_pdf(pages, tmp_path / "book.pdf")
    with pikepdf.open(out) as pdf:
        assert len(pdf.pages) == 3  # the background is not a book page
        assert [float(x) for x in pdf.pages[0].mediabox] == pytest.approx([0, 0, 15.36, 7.68])  # 64x32 px at 300 dpi


def test_rdx_groups_map_archive_names(tmp_path: Path) -> None:
    rdx = tmp_path / "root.rdx"
    rdx.write_bytes(struct.pack("<HBBI", 0, 2, 0xFF, 0x8AC3603E) + struct.pack("<HBBI", 1, 0xFF, 0xFF, 0x1))
    assert read_rdx_groups(rdx) == {"0x8ac3603e.fdata": 2, "0x00000001.fdata": 0xFF}
