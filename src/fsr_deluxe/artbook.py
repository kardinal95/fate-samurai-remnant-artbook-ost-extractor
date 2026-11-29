"""Digital Artbook: decode pages and write a PDF or an in-game-style HTML viewer."""

from __future__ import annotations

import html
import json
import re
import struct
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path

import img2pdf
from PIL import Image

from . import Progress
from .fdata import TYPE_G1T, TYPE_SPRITE, Entry, entries

# Section prefix in the sprite name -> display title (as in the in-game menu).
SECTIONS = {
    "01_ArtWorks": "Art Works",
    "02_Characters": "Characters",
    "03_Enemies": "Enemies",
    "04_World": "World",
}
BACKGROUND_PREFIX = "stl_artbook_bg_"


class Format(StrEnum):
    """Artbook output: one PDF, an HTML viewer, or loose page images."""

    PDF = "pdf"
    HTML = "html"
    PNG = "png"
    JPG = "jpg"


# G1T pixel format -> (BCn number for Pillow's "bcn" decoder, bytes per 4x4 block, output mode).
_FORMATS = {0x59: (1, 8, "RGB"), 0x5B: (3, 16, "RGBA")}


@dataclass
class Page:
    """One artbook page or background; the image is decoded on demand."""

    name: str  # sprite name, e.g. stl_02_Characters_0000_01
    section: str  # key of SECTIONS, or "bg"
    order: tuple[int | str, ...]
    _tex: Entry
    _rect: tuple[float, float]

    def image(self) -> Image.Image:
        return decode_page(self._tex.read(), self._rect)


def decode_page(g1t: bytes, rect: tuple[float, float]) -> Image.Image:
    """Decode the first texture of a G1T (v0600) and crop it to the sprite rect."""
    if g1t[:4] != b"GT1G":
        raise ValueError("not a G1T texture")
    table, = struct.unpack_from("<I", g1t, 12)
    off = table + struct.unpack_from("<I", g1t, table)[0]
    fmt, dims, ext = g1t[off + 1], g1t[off + 2], g1t[off + 7]
    if fmt not in _FORMATS:
        raise ValueError(f"unsupported G1T pixel format 0x{fmt:02x}")
    bcn, block_bytes, mode = _FORMATS[fmt]
    w, h = 1 << (dims & 15), 1 << (dims >> 4)
    pix = off + 8 + (struct.unpack_from("<I", g1t, off + 8)[0] if ext else 0)
    n = w * h * block_bytes // 16
    im = Image.frombytes("RGBA", (w, h), g1t[pix : pix + n], "bcn", bcn)
    u1, v1 = rect
    return im.crop((0, 0, round(u1 * w), round(v1 * h))).convert(mode)


def _order_key(name: str) -> tuple[int | str, ...]:
    return tuple(int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name))


def scan_pages(archive: Path) -> list[Page]:
    """List artbook pages in book order. Each G1T is followed by its sprite record."""
    pages: list[Page] = []
    pending: Entry | None = None
    for e in entries(archive):
        if e.type == TYPE_G1T:
            pending = e
            continue
        if e.type != TYPE_SPRITE or pending is None:
            continue
        rec = e.read()
        tex, pending = pending, None
        count, = struct.unpack_from("<I", rec, 0)
        if count != 1:
            continue  # the 2K archive starts with a multi-sprite UI atlas
        name = rec[4 : rec.index(b"\0", 4)].decode("ascii")
        rect = struct.unpack_from("<ff", rec, 0x60)
        if name.startswith(BACKGROUND_PREFIX):
            section = "bg"
        else:
            m = re.match(r"stl_(\d\d_[A-Za-z]+)_", name)
            if not m or m.group(1) not in SECTIONS:
                continue
            section = m.group(1)
        pages.append(Page(name, section, _order_key(name), tex, rect))
    pages.sort(key=lambda p: p.order)
    return pages


def book_pages(pages: list[Page]) -> list[Page]:
    """The pages of the book itself, without the viewer backgrounds."""
    return [p for p in pages if p.section != "bg"]


def _iter_images(pages: list[Page], progress: Progress | None) -> Iterator[tuple[Page, Image.Image]]:
    for i, p in enumerate(pages, 1):
        if progress:
            progress(i, len(pages), p.name)
        yield p, p.image()


def export_pdf(pages: list[Page], out: Path, quality: int = 92, progress: Progress | None = None) -> Path:
    """Write all book pages, in order, into one PDF (JPEG-compressed pages at 300 dpi).

    Each page is written to a temporary JPEG as soon as it is decoded, and img2pdf embeds
    those files without re-encoding, so only one decoded page is held in memory at a time.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fsr-artbook-") as tmp:
        jpegs = []
        for i, (_, im) in enumerate(_iter_images(book_pages(pages), progress)):
            path = Path(tmp) / f"{i:04d}.jpg"
            im.convert("RGB").save(path, quality=quality, dpi=(300, 300))
            jpegs.append(str(path))
        with out.open("wb") as f:
            img2pdf.convert(
                jpegs, outputstream=f, title="Fate/Samurai Remnant Digital Artbook",
                author="KOEI TECMO GAMES / TYPE-MOON", subject="Digital Artbook",
            )
    return out


def export_images(pages: list[Page], out_dir: Path, fmt: Format = Format.PNG, quality: int = 92,
                  progress: Progress | None = None) -> list[Path]:
    """Write each book page as a loose ``png`` or ``jpg`` file named after its sprite."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for p, im in _iter_images(book_pages(pages), progress):
        path = out_dir / f"{p.name}.{fmt}"
        if fmt == "png":
            im.save(path, compress_level=6)
        else:
            im.convert("RGB").save(path, quality=quality)
        written.append(path)
    return written


def export_html(pages: list[Page], out_dir: Path, quality: int = 90, progress: Progress | None = None) -> Path:
    """Write an offline viewer modelled on the in-game artbook: section tabs,
    a thumbnail list, a full-screen page view with keyboard/mouse navigation."""
    img_dir, thumb_dir = out_dir / "pages", out_dir / "thumbs"
    img_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)
    data: dict[str, list[dict[str, str]]] = {k: [] for k in SECTIONS}
    backgrounds: list[str] = []
    for p, im in _iter_images(pages, progress):
        rgb = im.convert("RGB")
        rgb.save(img_dir / f"{p.name}.jpg", quality=quality, optimize=True)
        if p.section == "bg":
            backgrounds.append(f"pages/{p.name}.jpg")
            continue
        t = rgb.copy()
        t.thumbnail((480, 270))
        t.save(thumb_dir / f"{p.name}.jpg", quality=82, optimize=True)
        data[p.section].append({"name": p.name, "img": f"pages/{p.name}.jpg", "thumb": f"thumbs/{p.name}.jpg"})
    sections = [{"key": k, "title": SECTIONS[k], "pages": v} for k, v in data.items() if v]
    template = resources.files("fsr_deluxe").joinpath("data/viewer.html").read_text(encoding="utf-8")
    page = template.replace("/*DATA*/", json.dumps({"sections": sections, "backgrounds": backgrounds}))
    page = page.replace("{{TITLE}}", html.escape("Fate/Samurai Remnant — Digital Artbook"))
    index = out_dir / "index.html"
    index.write_text(page, encoding="utf-8")
    return index
