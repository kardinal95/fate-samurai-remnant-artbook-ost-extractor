"""Tags and cover art: Vorbis comments for ogg/flac, ID3v2.3 for mp3."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TPUB, TRCK
from mutagen.oggvorbis import OggVorbis
from PIL import Image

from .album import Album, Track
from .format import Format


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


def write(path: Path, fmt: Format, t: Track, album: Album, cover: bytes | None) -> None:
    """Replace the tags of the audio file at ``path`` with the track's, embedding ``cover`` if given."""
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
    id3.update_to_v23()  # TDRC is v2.4 only; this turns it into TYER, which v2.3 readers know
    id3.save(path, v2_version=3)
