"""Command line: ``fsr-deluxe info | artbook | ost``."""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

from PIL import Image

from . import Progress, __version__, artbook, ost
from .gametext import LANGS, music_titles
from .install import ENV_VAR, Install, InstallError, describe, find_game_dir, open_install

COVER_PAGE = "stl_01_ArtWorks_000"  # key art used as the default album cover
DLC_MISSING = "The Digital Artbook & Soundtrack DLC is not installed in this game folder."


def _progress(label: str) -> Progress:
    """A progress callback that rewrites one console line."""
    start = time.monotonic()

    def show(i: int, n: int, name: str) -> None:
        sys.stdout.write(f"\r{label} {i}/{n}  {name[:60]:<60}")
        sys.stdout.flush()
        if i == n:
            print(f"\n{label}: done in {time.monotonic() - start:.0f}s")

    return show


def _out_dir(out: Path, game: Path) -> Path:
    """Resolve the output folder, refusing anything inside the game folder."""
    out = out.resolve()
    if out.is_relative_to(game.resolve()):
        raise SystemExit(f"Refusing to write into the game folder ({game}); choose another --out.")
    return out


def _artbook_archive(inst: Install) -> Path:
    """The artbook page archive; exits with a message when the DLC is not installed."""
    if inst.artbook_archive is None:
        raise SystemExit(DLC_MISSING)
    return inst.artbook_archive


def cmd_info(args: argparse.Namespace, inst: Install) -> None:
    """Print what the install contains and what can be exported."""
    print(describe(inst))
    titles = music_titles(inst.root)
    print("Music titles in game text: " + (", ".join(titles) if titles else "not found"))
    if inst.artbook_archive:
        pages = artbook.scan_pages(inst.artbook_archive)
        book = artbook.book_pages(pages)
        counts = ", ".join(f"{section}: {n}" for section, n in Counter(p.section for p in book).items())
        print(f"Artbook pages: {len(book)} ({counts}), {len(pages) - len(book)} backgrounds")
    if inst.bgm_streams:
        tracks, warnings = ost.plan_tracks(inst.root, inst.bgm_streams)
        print(f"Soundtrack tracks resolved: {len(tracks)}/{len(ost.load_album()['tracks'])}")
        for w in warnings:
            print("  warning:", w)


def cmd_artbook(args: argparse.Namespace, inst: Install) -> None:
    """Export the artbook as a PDF, an HTML viewer or loose images."""
    pages = artbook.scan_pages(_artbook_archive(inst))
    out = _out_dir(args.out, inst.root)
    progress = _progress("Pages")
    if args.format == "pdf":
        path = artbook.export_pdf(pages, out / "Fate Samurai Remnant - Digital Artbook.pdf", args.quality, progress)
    elif args.format == "html":
        path = artbook.export_html(pages, out / "artbook", args.quality, progress)
    else:
        path = out / "artbook-pages"
        artbook.export_images(pages, path, args.format, args.quality, progress)
    print(f"Wrote {path}")


def _cover(args: argparse.Namespace, inst: Install) -> bytes | None:
    if args.no_cover:
        return None
    if args.cover:
        with Image.open(args.cover) as im:
            return ost.cover_from_page(im)
    page = next((p for p in artbook.scan_pages(_artbook_archive(inst)) if p.name == COVER_PAGE), None)
    return ost.cover_from_page(page.image()) if page else None


def cmd_ost(args: argparse.Namespace, inst: Install) -> None:
    """Export the soundtrack as tagged audio files."""
    # The music is base-game data, but the album is what this DLC sells: export it only for owners.
    _artbook_archive(inst)
    out = _out_dir(args.out, inst.root)
    tracks, warnings = ost.plan_tracks(inst.root, inst.bgm_streams, args.lang, args.extras)
    for w in warnings:
        print("warning:", w)
    if not tracks:
        raise SystemExit("No soundtrack tracks found.")
    suffix = "" if args.format == "ogg" else f" [{args.format.upper()}]"
    folder = out / f"Fate Samurai Remnant OST{suffix}"
    written = ost.export(tracks, folder, args.format, args.loops, args.fade, _cover(args, inst), _progress("Tracks"))
    print(f"Wrote {len(written)} files to {folder}")


def build_parser() -> argparse.ArgumentParser:
    game_help = f"game folder (default: ${ENV_VAR}, then the Steam libraries)"
    # --game is accepted before or after the subcommand; SUPPRESS keeps the
    # subcommand's missing value from overwriting one given before it.
    game = argparse.ArgumentParser(add_help=False)
    game.add_argument("--game", type=Path, default=argparse.SUPPRESS, help=game_help)
    export = argparse.ArgumentParser(add_help=False, parents=[game])
    export.add_argument("--out", type=Path, default=Path("output"), help="output folder (default: output)")

    ap = argparse.ArgumentParser(
        prog="fsr-deluxe",
        description="Export the Fate/Samurai Remnant Digital Artbook & Soundtrack DLC. Game files are only read.",
    )
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--game", type=Path, default=None, help=game_help)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("info", parents=[game], help="detect the DLC and show what can be exported")

    a = sub.add_parser("artbook", parents=[export], help="export the Digital Artbook")
    a.add_argument("--format", choices=["pdf", "html", "png", "jpg"], default="pdf",
                   help="pdf: one document; html: in-game-style viewer (folder with index.html); png/jpg: loose pages")
    a.add_argument("--quality", type=int, default=92, help="JPEG quality of pdf/html/jpg pages (default 92)")

    o = sub.add_parser("ost", parents=[export], help="export the soundtrack with tags and cover art")
    o.add_argument("--format", choices=ost.FORMATS, default="ogg",
                   help="ogg: bit-exact copy of the game's streams (default); flac/mp3: decoded with ffmpeg")
    o.add_argument("--lang", choices=LANGS, default="en", help="title language (from the game's text)")
    o.add_argument("--loops", type=int, default=1,
                   help="play looping tracks N times, album-style (needs ffmpeg; default 1 = as stored)")
    o.add_argument("--fade", type=float, default=10.0,
                   help="fade-out seconds for tracks looped by --loops (default 10)")
    o.add_argument("--extras", action="store_true",
                   help="also export the 2 cues not on the album (in-game theme edit, untitled cue)")
    o.add_argument("--cover", type=Path, help="image to use as cover art instead of the artbook key art")
    o.add_argument("--no-cover", action="store_true", help="do not embed cover art")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    game = args.game or find_game_dir()
    if game is None:
        print(f"Could not find Fate/Samurai Remnant in the Steam libraries; pass --game DIR or set {ENV_VAR}.",
              file=sys.stderr)
        return 2
    try:
        inst = open_install(game)
        {"info": cmd_info, "artbook": cmd_artbook, "ost": cmd_ost}[args.cmd](args, inst)
    except (InstallError, ost.ExportError) as e:
        print(e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
