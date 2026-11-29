"""Write the planned tracks as tagged audio files, with ``cover.jpg`` and a playlist."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from .. import Progress
from . import ffmpeg, tags
from .album import Track, load_album
from .format import FORMATS, Format


def safe_name(name: str) -> str:
    """``name`` with the characters Windows does not allow in file names replaced."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "untitled"


def track_path(out_dir: Path, t: Track, fmt: Format) -> Path:
    """Where a track is written: ``Disc N/NN Title.fmt``, or ``Extras/Title [cue].fmt``."""
    if t.extra:
        return out_dir / "Extras" / f"{safe_name(t.title)} [{t.cue}].{fmt}"
    return out_dir / f"Disc {t.disc}" / f"{t.number:02d} {safe_name(t.title)}.{fmt}"


def export(tracks: list[Track], out_dir: Path, fmt: Format = Format.OGG, loops: int = 1, fade: float = 0.0,
           cover: bytes | None = None, progress: Progress | None = None) -> list[Path]:
    """Write tagged audio files, ``cover.jpg`` and ``playlist.m3u8`` into ``out_dir``.

    A track goes through ffmpeg only when it has to: for flac/mp3, or when ``loops`` > 1
    and the cue has a loop point. Every other ogg track is the game's stream, bit-exact.
    """
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}")
    exe = ffmpeg.find() if fmt != "ogg" or loops > 1 else None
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
            rate, length = ffmpeg.stream_info(data)
            loop_start = t.sound.loop_start / rate
            passes = loops if 0 < loop_start < length else 1
            if fmt == "ogg" and passes == 1:
                dst.write_bytes(data)  # bit-exact game stream
            else:
                src = Path(tmp) / f"{t.cue}.ogg"
                src.write_bytes(data)
                ffmpeg.render(exe or ffmpeg.find(), src, dst, fmt, loop_start, length, passes, fade)
            tags.write(dst, fmt, t, album, cover)
            written.append(dst)
    main = [p for p, t in zip(written, tracks, strict=True) if not t.extra]
    playlist = out_dir / "playlist.m3u8"
    lines = [p.relative_to(out_dir).as_posix() for p in main]
    playlist.write_text("#EXTM3U\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return written
