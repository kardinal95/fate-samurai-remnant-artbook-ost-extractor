"""Exporter and CLI behaviour, tested with synthetic data (no game files needed)."""

import struct
from pathlib import Path
from types import SimpleNamespace

import pikepdf
import pytest
from PIL import Image

from fsr_deluxe import artbook, cli, gametext, install, ktsr, ost


class FakeSound:
    def __init__(self, loop_start: int = 0):
        self.loop_start = loop_start

    def ogg(self) -> bytes:
        return b"OggS-original-stream"


def _track(loop_start: int = 0) -> ost.Track:
    return ost.Track(disc=1, number=1, disc_total=1, track_total=1, cue="bgm001", title="Title",
                     artist="Artist", album="Album", sound=FakeSound(loop_start))


@pytest.fixture
def no_audio_tools(monkeypatch):
    """Replace stream probing, tagging and ffmpeg; return the list of render calls."""
    rendered = []
    monkeypatch.setattr(ost, "_stream_info", lambda data: (48000, 100.0))
    monkeypatch.setattr(ost, "_tag", lambda *a: None)
    monkeypatch.setattr(ost, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(ost, "_render", lambda ffmpeg, src, dst, *a: (rendered.append(a), dst.write_bytes(b"x")))
    return rendered


def test_cli_default_ost_export_is_bit_exact(tmp_path, no_audio_tools):
    args = cli.build_parser().parse_args(["ost"])
    written = ost.export([_track(loop_start=48000)], tmp_path, args.format, args.loops, args.fade)
    assert written[0].read_bytes() == b"OggS-original-stream"
    assert no_audio_tools == []


def test_loops_render_only_tracks_with_a_loop_point(tmp_path, no_audio_tools):
    plain, looped = _track(0), _track(48000)
    looped.number = 2
    written = ost.export([plain, looped], tmp_path, "ogg", loops=2, fade=10.0)
    assert written[0].read_bytes() == b"OggS-original-stream"
    assert no_audio_tools == [("ogg", 1.0, 100.0, 2, 10.0)]


def test_missing_ffmpeg_fails_before_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(ost.shutil, "which", lambda name: None)
    with pytest.raises(ost.ExportError):
        ost.export([_track()], tmp_path / "out", "flac")
    assert not (tmp_path / "out").exists()


def test_game_option_works_before_and_after_the_subcommand():
    parse = cli.build_parser().parse_args
    assert parse(["--game", "X", "info"]).game == Path("X")
    assert parse(["ost", "--game", "X"]).game == Path("X")
    assert parse(["info"]).game is None


def test_find_game_dir_reads_steam_library_list(tmp_path, monkeypatch):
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


def test_out_dir_refuses_the_game_folder(tmp_path):
    with pytest.raises(SystemExit):
        cli._out_dir(tmp_path / "game" / "sub", tmp_path / "game")
    assert cli._out_dir(tmp_path / "out", tmp_path / "game") == (tmp_path / "out").resolve()


def test_ktsr_sound_is_found_and_unscrambled(tmp_path):
    ogg = b"OggS" + bytes(range(4, 250)) * 2
    scrambled = bytearray(ogg)
    for i in range(0x100):
        scrambled[i] ^= i
    kovs = b"KOVS" + struct.pack("<III", len(ogg), 4800, 0) + b"\0" * 16 + bytes(scrambled)
    record = struct.pack("<4I", ktsr.STREAM_RECORD, 0x20 + len(kovs), 0x74D17869, 0x20) + b"\0" * 16 + kovs
    path = tmp_path / "stream.file"
    path.write_bytes(b"\0" * 0x48 + b"KTSR" + b"\0" * 0x3C + record + b"\0" * 0x40)
    (sound,) = ktsr.sounds(path)
    assert (sound.sound_id, sound.loop_start) == (0x74D17869, 4800)
    assert sound.ogg() == ogg


def test_decode_page_crops_a_bc1_texture():
    red_block = struct.pack("<HHI", 0xF800, 0xF800, 0)  # both endpoints pure red
    header = bytes([0x00, 0x59, 0x33, 0, 0, 0, 0, 0])  # format BC1, 8x8, no extension
    g1t = b"GT1G0600" + struct.pack("<III", 0, 20, 1) + struct.pack("<I", 4) + header + red_block * 4
    im = artbook.decode_page(g1t, (0.5, 1.0))
    assert im.size == (4, 8) and im.mode == "RGB"
    assert im.getpixel((0, 0)) == (255, 0, 0)
    assert isinstance(im, Image.Image)


def _title_table(lang: str) -> bytes:
    strings = [f"{lang} {i}".encode() + b"\0" for i in range(gametext.TABLE_SIZE)]
    table_end = 16 + 4 * gametext.TABLE_SIZE
    offsets, pos = [], table_end
    for i, text in enumerate(strings):
        offsets.append(pos - (16 + 4 * i))  # each offset is relative to its own slot
        pos += len(text)
    header = struct.pack("<IIII", gametext.TABLE_SIZE, pos, 0, 0)
    return header + struct.pack(f"<{len(offsets)}I", *offsets) + b"".join(strings)


@pytest.mark.parametrize("count", [4, 5, 6])
def test_music_titles_need_exactly_one_table_per_language(tmp_path, count):
    archive = tmp_path / gametext.TEXT_ARCHIVE
    archive.parent.mkdir()
    archive.write_bytes(b"bgm_mv00\0" + b"".join(_title_table(f"t{i}") for i in range(count)))
    titles = gametext.music_titles(tmp_path)
    if count == len(gametext.LANGS):
        assert list(titles) == list(gametext.LANGS)
        assert titles["en"][1] == "t1 1"
    else:
        assert titles == {}


def test_export_pdf_writes_one_page_per_book_page(tmp_path):
    red = Image.new("RGB", (600, 300), "red")
    sections = ["01_ArtWorks", "bg", "02_Characters"]
    pages = [SimpleNamespace(name=f"p{i}", section=s, image=red.copy) for i, s in enumerate(sections)]
    out = artbook.export_pdf(pages, tmp_path / "book.pdf")
    with pikepdf.open(out) as pdf:
        assert len(pdf.pages) == 2
        assert [float(x) for x in pdf.pages[0].mediabox] == [0, 0, 144, 72]  # 600x300 px at 300 dpi
