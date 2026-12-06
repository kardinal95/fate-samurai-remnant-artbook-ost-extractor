"""Digital Artbook: decode pages and write a PDF or an in-game-style HTML viewer."""

from __future__ import annotations

import html
import json
import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path

import img2pdf
from PIL import Image

from . import Progress
from .errors import BadArchive, ExportError
from .formats import g1t
from .formats.fdata import TYPE_G1T, TYPE_SPRITE, Entry, entries
from .staging import staged, staged_file

# Section prefix in the sprite name -> display title (as in the in-game menu).
SECTIONS = {
    "01_ArtWorks": "Art Works",
    "02_Characters": "Characters",
    "03_Enemies": "Enemies",
    "04_World": "World",
}
BACKGROUND_PREFIX = "stl_artbook_bg_"
# Sprite names become file names and viewer data, so anything else is refused.
SAFE_NAME = re.compile(r"[A-Za-z0-9_]+")


class Format(StrEnum):
    """Artbook output: one PDF, an HTML viewer, or loose page images."""

    PDF = "pdf"
    HTML = "html"
    PNG = "png"
    JPG = "jpg"


@dataclass
class Page:
    """One artbook page or background; the image is decoded on demand."""

    name: str  # sprite name, e.g. stl_02_Characters_0000_01
    section: str  # key of SECTIONS, or "bg"
    order: tuple[int | str, ...]
    _tex: Entry
    _sprite: g1t.Sprite

    def image(self) -> Image.Image:
        try:
            return self._sprite.crop(g1t.decode(self._tex.read()))
        except BadArchive as e:
            raise BadArchive(f"{self._tex.path.name}, page {self.name}: {e}") from None

    def check(self) -> g1t.Texture:
        """Check the page's texture header and crop without unpacking its pixels.
        Raises ``BadArchive`` for what ``image`` would refuse on the same grounds."""
        try:
            tex = g1t.header(self._tex.read_head(g1t.HEADER_BYTES), self._tex.size)
            self._sprite.box(tex.width, tex.height)
        except BadArchive as e:
            raise BadArchive(f"{self._tex.path.name}, page {self.name}: {e}") from None
        return tex


def _order_key(name: str) -> tuple[int | str, ...]:
    return tuple(int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name))


@dataclass
class Scan:
    """What ``scan`` found in an artbook archive."""

    pages: list[Page]  # book pages and backgrounds, in book order
    skipped: list[str]  # sprite names outside the known sections, in archive order


def scan(archive: Path) -> Scan:
    """List artbook pages in book order. Each G1T is followed by its sprite record.

    Raises ``BadArchive`` for a sprite record ``g1t.read_sprite`` refuses or larger than
    ``g1t.MAX_SPRITE_RECORD``, a sprite name that is not plain letters, digits and
    underscores, or two sprites whose names differ only in case (they would share a file).
    """
    pages: list[Page] = []
    skipped: list[str] = []
    seen: set[str] = set()
    pending: Entry | None = None
    for e in entries(archive):
        if e.type == TYPE_G1T:
            pending = e
            continue
        if e.type != TYPE_SPRITE or pending is None:
            continue
        tex, pending = pending, None
        try:
            if e.size > g1t.MAX_SPRITE_RECORD:
                raise BadArchive(f"sprite record too large ({e.size} bytes)")
            sprite = g1t.read_sprite(e.read())
        except BadArchive as err:
            raise BadArchive(f"{archive.name}: entry at 0x{e.offset:x}: {err}") from None
        if sprite is None:
            continue  # the 2K archive starts with a multi-sprite UI atlas
        name = sprite.name
        if not SAFE_NAME.fullmatch(name):
            raise BadArchive(f"{archive.name}: unexpected sprite name {name!r}")
        if name.casefold() in seen:
            raise BadArchive(f"{archive.name}: sprite name {name!r} appears twice")
        seen.add(name.casefold())
        if name.startswith(BACKGROUND_PREFIX):
            section = "bg"
        else:
            m = re.match(r"stl_(\d\d_[A-Za-z]+)_", name)
            if not m or m.group(1) not in SECTIONS:
                skipped.append(name)
                continue
            section = m.group(1)
        pages.append(Page(name, section, _order_key(name), tex, sprite))
    pages.sort(key=lambda p: p.order)
    return Scan(pages, skipped)


def scan_pages(archive: Path) -> list[Page]:
    """The pages and backgrounds of ``scan``, in book order."""
    return scan(archive).pages


def book_pages(pages: list[Page]) -> list[Page]:
    """The pages of the book itself, without the viewer backgrounds."""
    return [p for p in pages if p.section != "bg"]


def _require_book(pages: list[Page]) -> list[Page]:
    """The book pages; raises ``ExportError`` when there are none, before anything is written."""
    book = book_pages(pages)
    if not book:
        raise ExportError("No artbook pages found.")
    return book


def _iter_images(pages: list[Page], progress: Progress | None) -> Iterator[tuple[Page, Image.Image]]:
    for i, p in enumerate(pages, 1):
        if progress:
            progress(i, len(pages), p.name)
        yield p, p.image()


def export_pdf(pages: list[Page], out: Path, quality: int = 92, progress: Progress | None = None) -> Path:
    """Write all book pages, in order, into one PDF (JPEG-compressed pages at 300 dpi).

    Each page is written to a temporary JPEG as soon as it is decoded, and img2pdf embeds
    those files without re-encoding, so only one decoded page is held in memory at a time.
    ``out`` is replaced only once the PDF is complete.
    """
    book = _require_book(pages)
    with tempfile.TemporaryDirectory(prefix="fsr-artbook-") as tmp, staged_file(out) as partial:
        jpegs = []
        for i, (_, im) in enumerate(_iter_images(book, progress)):
            path = Path(tmp) / f"{i:04d}.jpg"
            im.convert("RGB").save(path, quality=quality, dpi=(300, 300))
            jpegs.append(str(path))
        with partial.open("wb") as f:
            img2pdf.convert(
                jpegs, outputstream=f, title="Fate/Samurai Remnant Digital Artbook",
                author="KOEI TECMO GAMES / TYPE-MOON", subject="Digital Artbook",
            )
    return out


def export_images(pages: list[Page], out_dir: Path, fmt: Format = Format.PNG, quality: int = 92,
                  progress: Progress | None = None) -> list[Path]:
    """Write each book page as a loose ``png`` or ``jpg`` file named after its sprite.
    The files reach ``out_dir`` only once every page is written."""
    book = _require_book(pages)
    with staged(out_dir) as tmp:
        for p, im in _iter_images(book, progress):
            path = tmp / f"{p.name}.{fmt}"
            if fmt == "png":
                im.save(path, compress_level=6)
            else:
                im.convert("RGB").save(path, quality=quality)
    return [out_dir / f"{p.name}.{fmt}" for p in book]


def export_html(pages: list[Page], out_dir: Path, quality: int = 90, progress: Progress | None = None) -> Path:
    """Write an offline viewer modelled on the in-game artbook: section tabs,
    a thumbnail list, a full-screen page view with keyboard/mouse navigation.
    The files reach ``out_dir`` only once the whole viewer is written."""
    _require_book(pages)
    with staged(out_dir) as tmp:
        _write_html(pages, tmp, quality, progress)
    return out_dir / "index.html"


def _write_html(pages: list[Page], out_dir: Path, quality: int, progress: Progress | None) -> None:
    img_dir, thumb_dir = out_dir / "pages", out_dir / "thumbs"
    img_dir.mkdir()
    thumb_dir.mkdir()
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
    template = resources.files("samurai_remnant").joinpath("data/viewer.html").read_text(encoding="utf-8")
    # Escaping "<" keeps the data from closing the <script> element it is spliced into.
    data_js = json.dumps({"sections": sections, "backgrounds": backgrounds}).replace("<", r"\u003c")
    page = template.replace("/*DATA*/", data_js)
    page = page.replace("{{TITLE}}", html.escape("Fate/Samurai Remnant — Digital Artbook"))
    (out_dir / "index.html").write_text(page, encoding="utf-8")
