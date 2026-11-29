"""Soundtrack: pull the music cues out of the game and write tagged audio files.

The music is stored as Ogg Vorbis (wrapped in KOVS) in base-game KTSR stream files.
``ogg`` output copies those streams bit-exact; ``flac``/``mp3`` decode them with ffmpeg.
Looped cues carry a loop start; ``loops`` > 1 renders them album-style (intro + loop
body repeated + fade out) with ffmpeg, which re-encodes them. Cues without a loop
point are never touched by ``loops``.
"""

from .album import Track, default_cover, load_album, plan_tracks
from .format import FORMATS, Format
from .tags import cover_from_page
from .writer import export

__all__ = ["FORMATS", "Format", "Track", "cover_from_page", "default_cover", "export", "load_album", "plan_tracks"]
