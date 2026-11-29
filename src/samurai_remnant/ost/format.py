"""Audio output formats."""

from enum import StrEnum


class Format(StrEnum):
    """Audio output format: ``ogg`` copies the game's streams; ``flac``/``mp3`` are decoded with ffmpeg."""

    OGG = "ogg"
    FLAC = "flac"
    MP3 = "mp3"


FORMATS = tuple(Format)
