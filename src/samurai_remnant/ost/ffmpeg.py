"""ffmpeg: decode the game's Ogg streams to other formats and render album-style loops."""

from __future__ import annotations

import io
import os
import subprocess  # nosec B404
import sys
from pathlib import Path

from mutagen.oggvorbis import OggVorbisInfo

from ..errors import ExportError
from .format import Format


def find() -> str:
    """The ffmpeg executable on PATH. Raises ``ExportError`` when there is none.

    Only absolute PATH entries are searched, never the current folder: on Windows
    ``shutil.which`` looks there first, so a stray ffmpeg.bat in the folder the tool is
    run from would be executed. For the same reason only ffmpeg.exe counts on Windows.
    """
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = entry.strip('"')
        if not os.path.isabs(folder):  # empty, "." or relative entries resolve against the current folder
            continue
        exe = os.path.join(folder, name)
        if os.path.isfile(exe) and os.access(exe, os.X_OK):
            return exe
    raise ExportError(
        "ffmpeg is needed for flac/mp3 output and for --loops; install it or use --format ogg --loops 1."
    )


def stream_info(ogg: bytes) -> tuple[int, float]:
    """(sample rate, length in seconds) of an Ogg Vorbis stream."""
    info = OggVorbisInfo(io.BytesIO(ogg))
    return info.sample_rate, info.length


def render(exe: str, src_ogg: Path, dst: Path, fmt: Format, loop_start: float, length: float,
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
    cmd = [exe, "-v", "error", "-y", "-i", str(src_ogg), *filters, "-map_metadata", "-1", *codec, str(dst)]
    try:
        # An argument list with no shell: nothing in cmd is parsed by a shell, so bandit's B603 does not apply.
        subprocess.run(cmd, check=True)  # nosec B603
    except subprocess.CalledProcessError as e:
        raise ExportError(f"ffmpeg failed on {dst.name} (exit code {e.returncode}).") from e
