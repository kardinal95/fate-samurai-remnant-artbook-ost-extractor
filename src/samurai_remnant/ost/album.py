"""The album: the bundled tracklist matched to the game's sounds and titles, and its cover."""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from PIL import Image

from .. import artbook
from ..formats.gametext import Lang, music_titles
from ..formats.ktsr import Sound, kt_hash, sounds
from ..install import Install

LISTED = 5  # missing tracks named in the warning before "..."
COVER_PAGE = "stl_01_ArtWorks_000"  # key art used as the default album cover

Album = dict[str, Any]  # the parsed data/ost.json


@dataclass
class Track:
    """One album track (or extra cue) matched to its game sound, with the tags to write."""

    disc: int
    number: int
    disc_total: int
    track_total: int
    cue: str
    title: str
    artist: str
    album: str
    sound: Sound
    extra: bool = False


def load_album() -> Album:
    """The bundled album map (``data/ost.json``): album names, artists and the tracklist by cue."""
    album: Album = json.loads(resources.files("samurai_remnant").joinpath("data/ost.json").read_text(encoding="utf-8"))
    return album


def game_title(table: list[str], cue: str) -> str | None:
    """The game's title for ``cue`` in one language's table; ``None`` if it has no usable one
    (missing, empty, dropped by the reader, or a placeholder such as ``bgm074``)."""
    idx = int(cue[3:])
    if idx < len(table) and table[idx] and not table[idx].startswith("bgm"):
        return table[idx]
    return None


def _find_sounds(streams: list[Path]) -> dict[int, Sound]:
    found: dict[int, Sound] = {}
    for path in streams:
        for s in sounds(path):
            found.setdefault(s.sound_id, s)
    return found


def plan_tracks(inst: Install, lang: Lang = Lang.EN, extras: bool = False) -> tuple[list[Track], list[str]]:
    """Resolve album tracks to game sounds and titles. Returns (tracks, warnings)."""
    album = load_album()
    found = _find_sounds(inst.bgm_streams)
    titles = music_titles(inst.text_archive) if inst.text_archive else {}
    table = titles.get(lang) or []
    warnings = []
    if not table:
        warnings.append(f"game text for '{lang}' not found; using the Japanese album titles")
    is_ja = lang == "ja" or not table
    album_name = album["album_ja"] if is_ja else album["album"]
    per_disc: dict[int, int] = {}
    for t in album["tracks"]:
        per_disc[t["disc"]] = per_disc.get(t["disc"], 0) + 1

    def title_for(cue: str, fallback: str) -> str:
        return game_title(table, cue) or fallback

    out: list[Track] = []
    missing: list[str] = []
    for t in album["tracks"]:
        sound = found.get(kt_hash(t["cue"]))
        if sound is None:
            missing.append(f"{t['disc']}-{t['track']:02d}")
            continue
        out.append(Track(
            disc=t["disc"], number=t["track"], disc_total=album["discs"], track_total=per_disc[t["disc"]],
            cue=t["cue"], title=title_for(t["cue"], t["title_ja"]),
            artist=t["artist_ja"] if is_ja else t["artist_en"], album=album_name, sound=sound,
        ))
    if missing:
        listed = ", ".join(missing[:LISTED]) + (", ..." if len(missing) > LISTED else "")
        warnings.append(f"{len(missing)} of {len(album['tracks'])} album tracks not found in the game files "
                        f"({listed}); if the game was updated recently, check for a newer fsr-extract; "
                        "otherwise have Steam verify the game files")
    if extras:
        for x in album["extras"]:
            sound = found.get(kt_hash(x["cue"]))
            if sound is None:
                continue
            base = title_for(x["cue"], "")
            if not base:
                base = "無題" if is_ja else "Untitled"
            suffix = x.get("suffix_ja" if is_ja else "suffix_en", "")
            out.append(Track(
                disc=0, number=0, disc_total=0, track_total=0, cue=x["cue"], title=base + suffix,
                artist="", album=album_name, sound=sound, extra=True,
            ))
    return out, warnings


def default_cover(inst: Install) -> Image.Image | None:
    """The artbook key art the album uses as its cover; ``None`` if that page is missing."""
    page = next((p for p in artbook.scan_pages(inst.require_artbook()) if p.name == COVER_PAGE), None)
    return page.image() if page else None
