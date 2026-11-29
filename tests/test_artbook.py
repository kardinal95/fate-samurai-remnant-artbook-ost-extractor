from pathlib import Path

import pikepdf
import pytest

from samurai_remnant import artbook, layout


def test_export_pdf_writes_one_page_per_book_page(fake_game: Path, tmp_path: Path) -> None:
    pages = artbook.scan_pages(fake_game / layout.ARTBOOK_4K)
    out = artbook.export_pdf(pages, tmp_path / "book.pdf")
    with pikepdf.open(out) as pdf:
        assert len(pdf.pages) == 3  # the background is not a book page
        assert [float(x) for x in pdf.pages[0].mediabox] == pytest.approx([0, 0, 15.36, 7.68])  # 64x32 px at 300 dpi
