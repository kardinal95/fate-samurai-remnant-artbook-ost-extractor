from pathlib import Path

import pikepdf
import pytest

from fakes import RED_BC1, idrk, sprite, texture, write_artbook
from samurai_remnant import artbook, layout
from samurai_remnant.errors import BadArchive, ExportError
from samurai_remnant.formats import g1t
from samurai_remnant.formats.fdata import TYPE_G1T, TYPE_SPRITE

UNSAFE_NAMES = [
    "stl_01_ArtWorks_x/../evil",  # a book page escaping the output folder
    "stl_artbook_bg_01/../../evil",  # backgrounds skip the section check, so they need the gate too
    "stl_01_ArtWorks_</script><script>alert(1)</script>",
    "stl_01_ArtWorks_x\\..\\evil",
]


@pytest.mark.parametrize("name", UNSAFE_NAMES)
def test_scan_pages_refuses_unsafe_sprite_names(tmp_path: Path, name: str) -> None:
    archive = tmp_path / "artbook.fdata"
    write_artbook(archive, ["stl_01_ArtWorks_000", name])
    with pytest.raises(BadArchive, match="unexpected sprite name"):
        artbook.scan_pages(archive)


def test_scan_pages_skips_unknown_sections(tmp_path: Path) -> None:
    archive = tmp_path / "artbook.fdata"
    write_artbook(archive, ["stl_01_ArtWorks_000", "stl_99_Unknown_000", "ui_atlas"])
    assert [p.name for p in artbook.scan_pages(archive)] == ["stl_01_ArtWorks_000"]


def test_html_viewer_data_cannot_close_its_script(
    fake_game: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(artbook.SECTIONS, "01_ArtWorks", "</script><script>alert(1)</script>")
    pages = artbook.scan_pages(fake_game / layout.ARTBOOK_4K)
    index = artbook.export_html(pages, tmp_path / "artbook")
    text = index.read_text(encoding="utf-8")
    assert text.count("</script>") == 1  # only the template's own closing tag
    assert "\\u003c/script>\\u003cscript>alert(1)" in text


def test_export_pdf_writes_one_page_per_book_page(fake_game: Path, tmp_path: Path) -> None:
    pages = artbook.scan_pages(fake_game / layout.ARTBOOK_4K)
    out = artbook.export_pdf(pages, tmp_path / "book.pdf")
    with pikepdf.open(out) as pdf:
        assert len(pdf.pages) == 3  # the background is not a book page
        assert [float(x) for x in pdf.pages[0].mediabox] == pytest.approx([0, 0, 15.36, 7.68])  # 64x32 px at 300 dpi


@pytest.mark.parametrize("fmt", ["pdf", "html", "png"])
def test_an_artbook_without_book_pages_writes_nothing(tmp_path: Path, fmt: str) -> None:
    archive = tmp_path / "artbook.fdata"
    write_artbook(archive, ["stl_artbook_bg_01", "stl_99_Unknown_000"])
    pages = artbook.scan_pages(archive)
    out = tmp_path / "out"
    with pytest.raises(ExportError, match="No artbook pages found"):
        if fmt == "pdf":
            artbook.export_pdf(pages, out / "book.pdf")
        elif fmt == "html":
            artbook.export_html(pages, out / "artbook")
        else:
            artbook.export_images(pages, out / "pages")
    assert not (tmp_path / "out").exists()


def test_scan_refuses_names_that_would_share_a_file(tmp_path: Path) -> None:
    archive = tmp_path / "artbook.fdata"
    write_artbook(archive, ["stl_01_ArtWorks_a", "stl_01_ArtWorks_A"])
    with pytest.raises(BadArchive, match="'stl_01_ArtWorks_A' appears twice"):
        artbook.scan(archive)


def test_scan_refuses_an_oversized_sprite_record(tmp_path: Path) -> None:
    archive = tmp_path / "artbook.fdata"
    record = sprite("stl_01_ArtWorks_000") + bytes(g1t.MAX_SPRITE_RECORD)
    archive.write_bytes(b"PDRK0000" + bytes(8) + idrk(TYPE_G1T, texture(0x59, RED_BC1)) + idrk(TYPE_SPRITE, record))
    with pytest.raises(BadArchive, match="sprite record too large"):
        artbook.scan(archive)


def test_scan_lists_the_sprites_it_skips(tmp_path: Path) -> None:
    archive = tmp_path / "artbook.fdata"
    write_artbook(archive, ["stl_01_ArtWorks_000", "stl_99_Unknown_000", "ui_atlas"])
    assert artbook.scan(archive).skipped == ["stl_99_Unknown_000", "ui_atlas"]
