"""Soundtrack planning, rendering and tagging, with synthetic streams and stubbed audio tools."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3

from fakes import FAKE_OGG, RED_BC1, texture, write_stream
from samurai_remnant import install, ost
from samurai_remnant.errors import BadArchive, ExportError
from samurai_remnant.formats import g1t, ktsr


def _track(tmp_path: Path, loop_start: int = 0, number: int = 1) -> ost.Track:
    path = tmp_path / f"stream{number}.file"
    write_stream(path, {"bgm001": loop_start})
    (sound,) = ktsr.sounds(path)
    return ost.Track(disc=1, number=number, disc_total=1, track_total=2, cue="bgm001", title="Title",
                     artist="Artist feat. Singer", album="Album", sound=sound)


def test_album_table_is_complete() -> None:
    tracks = ost.load_album()["tracks"]
    assert len(tracks) == 94
    assert [sum(t["disc"] == d for t in tracks) for d in range(1, 6)] == [21, 23, 25, 20, 5]
    cues = [t["cue"] for t in tracks]
    assert len(set(cues)) == 94
    assert set(cues) | {"bgm002", "bgm090"} == {f"bgm{i:03d}" for i in range(1, 97)}


def test_default_cover_is_the_key_art(fake_game: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inst = install.open_install(fake_game)
    cover = ost.default_cover(inst)
    assert cover is not None and cover.size == (64, 32)
    monkeypatch.setattr(ost.album, "COVER_PAGE", "stl_missing")
    assert ost.default_cover(inst) is None


def test_loops_render_only_tracks_with_a_loop_point(tmp_path: Path, no_audio_tools: list[tuple[Any, ...]]) -> None:
    plain, looped = _track(tmp_path, 0), _track(tmp_path, 48000, number=2)
    written = ost.export([plain, looped], tmp_path / "out", ost.Format.OGG, loops=2, fade=10.0)
    assert written[0].read_bytes() == FAKE_OGG
    assert no_audio_tools == [("ogg", 1.0, 100.0, 2, 10.0)]


def test_missing_ffmpeg_fails_before_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    with pytest.raises(ExportError):
        ost.export([_track(tmp_path)], tmp_path / "out", ost.Format.FLAC)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("fmt", "loops", "purpose", "way_out"),
    [
        (ost.Format.MP3, 1, "needed to make MP3 files.", "leave out --format: you get the game's own .ogg files."),
        (ost.Format.OGG, 2, "needed to repeat looping tracks (--loops).", "leave out --loops: you get the tracks as"),
        (ost.Format.FLAC, 2, "make FLAC files and repeat looping tracks", "leave out --format and --loops: you get"),
    ],
)
def test_missing_ffmpeg_message_fits_the_options(
    monkeypatch: pytest.MonkeyPatch, fmt: ost.Format, loops: int, purpose: str, way_out: str
) -> None:
    monkeypatch.setenv("PATH", "")
    with pytest.raises(ExportError) as e:
        ost.ffmpeg.require(fmt, loops)
    message = str(e.value)
    assert purpose in message and way_out in message
    assert "https://ffmpeg.org/download.html" in message and "new terminal window" in message
    assert ("winget install" in message) == (sys.platform == "win32")
    assert ost.ffmpeg.require(ost.Format.OGG, 1) is None


def test_ffmpeg_is_looked_up_on_path_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    here, bindir = tmp_path / "here", tmp_path / "bin"
    for folder in (here, bindir):
        folder.mkdir()
    for planted in (name, "ffmpeg.bat", "ffmpeg.cmd"):  # what a downloaded folder could carry
        (here / planted).write_bytes(b"")
        (here / planted).chmod(0o755)
    monkeypatch.chdir(here)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "here"]))
    assert ost.ffmpeg.find() is None
    (bindir / "ffmpeg.bat").write_bytes(b"")
    exe = bindir / name
    exe.write_bytes(b"")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([".", f'"{bindir}"']))
    assert ost.ffmpeg.find() == str(exe)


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
    ost.ffmpeg.render("ffmpeg", src, dst, ost.Format.FLAC, loop_start=2.0, length=10.0, passes=2, fade=5.0)
    graph = calls[0][calls[0].index("-filter_complex") + 1]
    assert "atrim=start=2.000000" in graph and "concat=n=2" in graph
    assert "afade=t=out:st=13.000000:d=5.000000" in graph  # 10 s + one 8 s loop body, minus the fade
    assert calls[0][-1] == str(dst)
    with pytest.raises(ExportError, match="out.flac"):
        ost.ffmpeg.render("ffmpeg", src, dst, ost.Format.MP3, 0.0, 10.0, 1, 0.0)


def test_mp3_tags_are_written_as_id3(tmp_path: Path) -> None:
    path = tmp_path / "track.mp3"
    path.write_bytes(b"\0" * 128)
    cover = ost.cover_from_page(g1t.decode(texture(0x59, RED_BC1)), size=16)
    ost.tags.write(path, ost.Format.MP3, _track(tmp_path), ost.load_album(), cover)
    tags = ID3(path)
    assert tags["TIT2"].text == ["Title"]
    assert tags["TCOM"].text == ["Artist"]  # composer is the artist without the featured singer
    assert tags["TRCK"].text == ["1/2"]
    assert tags["APIC:Cover"].data == cover
    raw = path.read_bytes()
    assert raw.startswith(b"ID3\x03")
    assert b"TYER" in raw and b"TDRC" not in raw  # TDRC is v2.4 only; v2.3 readers would drop the date


def test_a_stream_mutagen_cannot_read_is_a_bad_archive_and_writes_nothing(tmp_path: Path) -> None:
    track = _track(tmp_path)  # FAKE_OGG starts with OggS but is no Vorbis stream
    with pytest.raises(BadArchive, match=r"stream1\.file: cue bgm001 is not a readable Ogg Vorbis stream"):
        ost.export([track], tmp_path / "out", ost.Format.OGG, cover=b"jpeg")
    assert not (tmp_path / "out").exists()
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".partial")]


def test_long_titles_are_cut_to_a_safe_file_name() -> None:
    name = ost.writer.safe_name("x" * 300)
    assert name == "x" * ost.writer.MAX_NAME
    assert ost.writer.safe_name("a" * 119 + " . b") == "a" * 119
