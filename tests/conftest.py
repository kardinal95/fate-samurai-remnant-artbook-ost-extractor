"""Shared fixtures: a tiny synthetic game install and stubbed-out audio tools."""

import struct
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from fakes import write_artbook, write_stream, write_titles
from samurai_remnant import layout, ost


@pytest.fixture
def fake_game(tmp_path: Path) -> Path:
    """A game folder with the artbook DLC (3 pages, 1 background), cue bgm004 and the title tables."""
    game = tmp_path / "game"
    (game / layout.STREAM_DIR).mkdir(parents=True)
    archive_hash = int(layout.ARTBOOK_4K.stem, 16)
    (game / layout.ROOT_RDX).write_bytes(struct.pack("<HBBI", 0, layout.ARTBOOK_GROUP, 0xFF, archive_hash))
    pages = ["stl_01_ArtWorks_000", "stl_02_Characters_0000_01", "stl_04_World_000", "stl_artbook_bg_01"]
    write_artbook(game / layout.ARTBOOK_4K, pages)
    write_stream(game / layout.BGM_STREAMS[0], {"bgm004": 48000})  # album disc 1, track 1
    write_titles(game)
    return game


@pytest.fixture
def no_audio_tools(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Replace stream probing, tagging and ffmpeg; return the list of render calls."""
    rendered: list[tuple[Any, ...]] = []

    def render(exe: str, src: Path, dst: Path, *args: Any) -> None:
        rendered.append(args)
        dst.write_bytes(b"x")

    monkeypatch.setattr(ost.ffmpeg, "stream_info", lambda data: (48000, 100.0))
    monkeypatch.setattr(ost.tags, "write", lambda *a: None)
    monkeypatch.setattr(ost.ffmpeg, "find", lambda: "ffmpeg")
    monkeypatch.setattr(ost.ffmpeg, "render", render)
    return rendered


@pytest.fixture
def runner() -> CliRunner:
    """Invokes the CLI with a wide, colourless terminal so output lines are not wrapped or styled."""
    return CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1"})
