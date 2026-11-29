"""Soundtrack: pull the music cues out of the game and write tagged audio files.

The music is stored as Ogg Vorbis (wrapped in KOVS) in base-game KTSR stream files.
``ogg`` output copies those streams bit-exact; ``flac``/``mp3`` decode them with ffmpeg.
Looped cues carry a loop start; ``loops`` > 1 renders them album-style (intro + loop
body repeated + fade out) with ffmpeg, which re-encodes them. Cues without a loop
point are never touched by ``loops``.
"""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess  # nosec B404
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Any

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TPUB, TRCK
from mutagen.oggvorbis import OggVorbis, OggVorbisInfo
from PIL import Image

from . import Progress
from .errors import ExportError
from .fdata import kt_hash
from .gametext import Lang, music_titles
from .install import Install
from .ktsr import Sound, sounds


class Format(StrEnum):
    """Audio output format: ``ogg`` copies the game's streams; ``flac``/``mp3`` are decoded with ffmpeg."""

    OGG = "ogg"
    FLAC = "flac"
    MP3 = "mp3"


FORMATS = tuple(Format)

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
    album: Album = json.loads(resources.files("fsr_deluxe").joinpath("data/ost.json").read_text(encoding="utf-8"))
    return album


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
        idx = int(cue[3:])
        if idx < len(table) and table[idx] and not table[idx].startswith("bgm"):
            return table[idx]
        return fallback

    out: list[Track] = []
    for t in album["tracks"]:
        sound = found.get(kt_hash(t["cue"]))
        if sound is None:
            warnings.append(f"{t['disc']}-{t['track']:02d} {t['title_ja']}: cue {t['cue']} not found in the game files")
            continue
        out.append(Track(
            disc=t["disc"], number=t["track"], disc_total=album["discs"], track_total=per_disc[t["disc"]],
            cue=t["cue"], title=title_for(t["cue"], t["title_ja"]),
            artist=t["artist_ja"] if is_ja else t["artist_en"], album=album_name, sound=sound,
        ))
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


def cover_from_page(page_image: Image.Image, size: int = 1000) -> bytes:
    """Square centre crop of an artbook page as a JPEG cover."""
    w, h = page_image.size
    side = min(w, h)
    left = (w - side) // 2
    im = page_image.convert("RGB").crop((left, (h - side) // 2, left + side, (h - side) // 2 + side))
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def _safe(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "untitled"


def track_path(out_dir: Path, t: Track, fmt: Format) -> Path:
    """Where a track is written: ``Disc N/NN Title.fmt``, or ``Extras/Title [cue].fmt``."""
    if t.extra:
        return out_dir / "Extras" / f"{_safe(t.title)} [{t.cue}].{fmt}"
    return out_dir / f"Disc {t.disc}" / f"{t.number:02d} {_safe(t.title)}.{fmt}"


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ExportError(
            "ffmpeg is needed for flac/mp3 output and for --loops; install it or use --format ogg --loops 1."
        )
    return exe


def _stream_info(ogg: bytes) -> tuple[int, float]:
    """(sample rate, length in seconds) of an Ogg Vorbis stream."""
    info = OggVorbisInfo(io.BytesIO(ogg))
    return info.sample_rate, info.length


def _render(ffmpeg: str, src_ogg: Path, dst: Path, fmt: Format, loop_start: float, length: float,
            passes: int, fade: float) -> None:
    """Encode ``src_ogg`` to ``fmt``. With ``passes`` > 1 the part after ``loop_start``
    (seconds) is played ``passes`` times in total and the end fades out."""
    filters = []
    if passes > 1:
        n = passes - 1  # extra passes of the loop body
        parts = [f"[0:a]asplit={n + 1}" + "".join(f"[s{i}]" for i in range(n + 1))]
        parts.append("[s0]anull[p0]")
        for i in range(1, n + 1):
            parts.append(f"[s{i}]atrim=start={loop_start:.6f},asetpts=PTS-STARTPTS[p{i}]")
        chain = "".join(f"[p{i}]" for i in range(n + 1)) + f"concat=n={n + 1}:v=0:a=1"
        total = length + n * (length - loop_start)
        if fade > 0:
            chain += f",afade=t=out:st={max(0.0, total - fade):.6f}:d={fade:.6f}"
        filters = ["-filter_complex", ";".join(parts) + ";" + chain + "[out]", "-map", "[out]"]
    codec = {"flac": ["-c:a", "flac", "-compression_level", "8"],
             "mp3": ["-c:a", "libmp3lame", "-b:a", "320k"],
             "ogg": ["-c:a", "libvorbis", "-q:a", "8"]}[fmt]
    cmd = [ffmpeg, "-v", "error", "-y", "-i", str(src_ogg), *filters, "-map_metadata", "-1", *codec, str(dst)]
    try:
        # No shell, and the executable comes from shutil.which, so bandit's B603 does not apply.
        subprocess.run(cmd, check=True)  # nosec B603
    except subprocess.CalledProcessError as e:
        raise ExportError(f"ffmpeg failed on {dst.name} (exit code {e.returncode}).") from e


def _picture(cover: bytes) -> Picture:
    pic = Picture()
    pic.type, pic.mime, pic.desc, pic.data = 3, "image/jpeg", "Cover", cover
    with Image.open(io.BytesIO(cover)) as im:
        pic.width, pic.height, pic.depth = im.width, im.height, 24
    return pic


def _vorbis_tags(t: Track, album: Album) -> dict[str, str]:
    tags = {"TITLE": t.title, "ALBUM": t.album, "ALBUMARTIST": album["album_artist"], "DATE": album["date"],
            "GENRE": "Soundtrack", "LABEL": album["label"], "CATALOGNUMBER": album["catalog"],
            "COMMENT": f"Extracted from Fate/Samurai Remnant (cue {t.cue})"}
    if t.artist:
        tags["ARTIST"] = t.artist
        tags["COMPOSER"] = re.sub(r"\s+feat\..*$", "", t.artist)
    if not t.extra:
        tags.update(TRACKNUMBER=str(t.number), TRACKTOTAL=str(t.track_total),
                    DISCNUMBER=str(t.disc), DISCTOTAL=str(t.disc_total))
    return tags


def _tag(path: Path, fmt: Format, t: Track, album: Album, cover: bytes | None) -> None:
    tags = _vorbis_tags(t, album)
    if fmt == "flac":
        flac = FLAC(path)
        flac.delete()
        flac.update(tags)
        if cover:
            flac.add_picture(_picture(cover))
        flac.save()
        return
    if fmt == "ogg":
        ogg = OggVorbis(path)
        ogg.delete()
        ogg.update(tags)
        if cover:
            ogg["METADATA_BLOCK_PICTURE"] = base64.b64encode(_picture(cover).write()).decode("ascii")
        ogg.save()
        return
    id3 = ID3()
    id3.add(TIT2(encoding=3, text=t.title))
    id3.add(TALB(encoding=3, text=t.album))
    id3.add(TPE2(encoding=3, text=album["album_artist"]))
    if t.artist:
        id3.add(TPE1(encoding=3, text=t.artist))
        id3.add(TCOM(encoding=3, text=tags["COMPOSER"]))
    id3.add(TDRC(encoding=3, text=album["date"]))
    id3.add(TCON(encoding=3, text="Soundtrack"))
    id3.add(TPUB(encoding=3, text=album["label"]))
    id3.add(COMM(encoding=3, lang="eng", desc="", text=tags["COMMENT"]))
    if not t.extra:
        id3.add(TRCK(encoding=3, text=f"{t.number}/{t.track_total}"))
        id3.add(TPOS(encoding=3, text=f"{t.disc}/{t.disc_total}"))
    if cover:
        id3.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
    id3.save(path, v2_version=3)


def export(tracks: list[Track], out_dir: Path, fmt: Format = Format.OGG, loops: int = 1, fade: float = 0.0,
           cover: bytes | None = None, progress: Progress | None = None) -> list[Path]:
    """Write tagged audio files, ``cover.jpg`` and ``playlist.m3u8`` into ``out_dir``.

    A track goes through ffmpeg only when it has to: for flac/mp3, or when ``loops`` > 1
    and the cue has a loop point. Every other ogg track is the game's stream, bit-exact.
    """
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}")
    ffmpeg = _ffmpeg() if fmt != "ogg" or loops > 1 else None
    album = load_album()
    out_dir.mkdir(parents=True, exist_ok=True)
    if cover:
        (out_dir / "cover.jpg").write_bytes(cover)
    written: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="fsr-ost-") as tmp:
        for i, t in enumerate(tracks, 1):
            if progress:
                progress(i, len(tracks), t.title)
            dst = track_path(out_dir, t, fmt)
            dst.parent.mkdir(parents=True, exist_ok=True)
            data = t.sound.ogg()
            rate, length = _stream_info(data)
            loop_start = t.sound.loop_start / rate
            passes = loops if 0 < loop_start < length else 1
            if fmt == "ogg" and passes == 1:
                dst.write_bytes(data)  # bit-exact game stream
            else:
                src = Path(tmp) / f"{t.cue}.ogg"
                src.write_bytes(data)
                _render(ffmpeg or _ffmpeg(), src, dst, fmt, loop_start, length, passes, fade)
            _tag(dst, fmt, t, album, cover)
            written.append(dst)
    main = [p for p, t in zip(written, tracks, strict=True) if not t.extra]
    playlist = out_dir / "playlist.m3u8"
    lines = [p.relative_to(out_dir).as_posix() for p in main]
    playlist.write_text("#EXTM3U\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return written
