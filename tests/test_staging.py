from pathlib import Path

import pytest

from samurai_remnant.staging import staged, staged_file


def test_a_finished_export_replaces_its_files_and_keeps_the_rest(tmp_path: Path) -> None:
    dest = tmp_path / "album"
    (dest / "Disc 1").mkdir(parents=True)
    (dest / "Disc 1" / "01 old.ogg").write_text("old")
    (dest / "notes.txt").write_text("mine")
    with staged(dest) as tmp:
        (tmp / "Disc 1").mkdir()
        (tmp / "Disc 1" / "01 old.ogg").write_text("new")
        (tmp / "playlist.m3u8").write_text("list")
    assert (dest / "Disc 1" / "01 old.ogg").read_text() == "new"
    assert (dest / "notes.txt").read_text() == "mine"
    assert (dest / "playlist.m3u8").read_text() == "list"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["album"]  # no .partial folder left


def test_a_failed_export_leaves_the_destination_as_it_was(tmp_path: Path) -> None:
    dest = tmp_path / "album"
    dest.mkdir()
    (dest / "cover.jpg").write_text("old")
    with pytest.raises(RuntimeError), staged(dest) as tmp:
        (tmp / "cover.jpg").write_text("new")
        raise RuntimeError("ffmpeg died")
    assert (dest / "cover.jpg").read_text() == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["album"]
    with pytest.raises(RuntimeError), staged(tmp_path / "fresh"):
        raise RuntimeError
    assert not (tmp_path / "fresh").exists()


def test_a_file_is_replaced_only_once_it_is_complete(tmp_path: Path) -> None:
    pdf = tmp_path / "book.pdf"
    pdf.write_text("old")
    with pytest.raises(RuntimeError), staged_file(pdf) as partial:
        partial.write_text("half")
        raise RuntimeError
    assert pdf.read_text() == "old"
    with staged_file(pdf) as partial:
        partial.write_text("new")
    assert pdf.read_text() == "new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["book.pdf"]
