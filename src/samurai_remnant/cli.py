"""Command line: ``fsr-extract info | artbook | ost``."""

from __future__ import annotations

import io
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import takewhile
from pathlib import Path
from typing import Annotated, Any

import typer
from PIL import Image
from rich import progress as rp
from rich.console import Console
from rich.markup import escape
from rich.table import Column
from typer.core import TyperCommand, TyperGroup

from . import Progress, __version__, artbook, count, ost
from .analyze import analyze, unreadable
from .errors import BadArchive, ExportError, FsrError, GameNotFound
from .formats.gametext import Lang, music_titles
from .install import ENV_VAR, Install, describe, find_game_dir, open_install

DEFAULT_OUT = Path("output")
EXAMPLE_GAME = r'"D:\My Games\FateSamuraiRemnant"'  # with a space, to show the quotes
PATH_OPTIONS = ("--game", "--out", "--cover")

# soft_wrap: long paths and titles are never broken across lines.
console = Console(soft_wrap=True)
err_console = Console(stderr=True, soft_wrap=True)


def _utf8_when_redirected() -> None:
    """Write UTF-8 to redirected or piped output. Its default is the Windows code page
    (cp1252, say), which cannot encode the Japanese titles; a console needs no change."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


class _Group(TyperGroup):
    """Turns the expected failures into a one-line message and their exit code."""

    def invoke(self, ctx: Any) -> Any:
        _utf8_when_redirected()
        try:
            return super().invoke(ctx)
        except FsrError as e:
            err_console.print(f"[red]error:[/] {escape(str(e))}")
            raise typer.Exit(e.exit_code) from None


def _split_stray_quotes(args: list[str]) -> list[str]:
    """Undo what Windows makes of a backslash before a closing quote.

    ``--game "D:\\My Games\\" --format mp3`` arrives as one value, ``D:\\My Games" --format mp3``: the
    backslash escaped the quote. No Windows file name contains a quote, so one at the end of a value or
    before a space marks where the value ended.
    """
    fixed = []
    for arg in args:
        value, quote, rest = arg.partition('"')
        if quote and (not rest or rest[0].isspace()):
            words = [w[:-1] + "\\" if w.endswith('"') else w for w in rest.split()]
            fixed += [value + "\\", *words]
        else:
            fixed.append(arg)
    return fixed


def _quoted_path(args: list[str]) -> str | None:
    """The first path option in ``args`` whose value was split at its spaces, rewritten with quotes."""
    for i, arg in enumerate(args):
        if arg in PATH_OPTIONS:
            words = list(takewhile(lambda a: not a.startswith("--"), args[i + 1:]))
            if len(words) > 1:
                path = " ".join(words).rstrip("\\")  # a backslash before the closing quote would escape it
                return f'{arg} "{path}"'
    return None


class _Command(TyperCommand):
    """Explains leftover words: no command takes any, so they are usually a path typed without quotes."""

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        given = args
        if sys.platform == "win32":
            args = _split_stray_quotes(args)
        typed = list(args)
        repaired = typed != given
        ctx.allow_extra_args = True  # reported here instead of by the parser
        rest = super().parse_args(ctx, args)
        if ctx.args:
            message = f"Got unexpected extra argument(s) ({' '.join(ctx.args)})"
            if repaired:  # a later path in quotes has lost them, so its words cannot be told apart
                message += "\nLeave out the backslash before a closing quote: it hides the end of the path."
            elif fixed := _quoted_path(typed):
                message += f"\nA path with spaces has to be in quotes: {fixed}"
            ctx.fail(message)
        return rest


app = typer.Typer(
    cls=_Group,
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,
    pretty_exceptions_show_locals=False,
)

GameOpt = Annotated[
    Path | None,
    typer.Option(
        show_default=False,
        help=f"Game folder (default: the {ENV_VAR} environment variable, then the Steam libraries). "
             f"Put it in quotes if it has spaces: {EXAMPLE_GAME}",
    ),
]
OutOpt = Annotated[Path, typer.Option(file_okay=False, help="Output folder, in quotes if it has spaces.")]


@contextmanager
def _progress(label: str) -> Iterator[Progress]:
    """A progress bar fed by the exporters' callback; it reaches 100 % only once the work is done."""
    columns = (
        rp.TextColumn("{task.description}"),
        rp.BarColumn(),
        rp.MofNCompleteColumn(),
        rp.TimeElapsedColumn(),
        rp.TimeRemainingColumn(),
        rp.TextColumn("{task.fields[item]}", markup=False, table_column=Column(no_wrap=True, overflow="ellipsis")),
    )
    with rp.Progress(*columns, console=console) as bar:
        task = bar.add_task(label, total=None, item="")

        def update(index: int, total: int, name: str, /) -> None:
            # Called before item ``index`` starts, so only the items before it are complete.
            bar.update(task, total=total, completed=index - 1, item=name)

        yield update
        bar.update(task, completed=bar.tasks[0].total or 0, item="")


def _install(game: Path | None) -> Install:
    """The install at ``game``, or the one found automatically."""
    root = game or find_game_dir()
    if root is None:
        raise GameNotFound("Could not find Fate/Samurai Remnant in the Steam libraries. Add the game's folder "
                           f"to the command, in quotes if it has spaces: --game {EXAMPLE_GAME}")
    try:
        return open_install(root)
    except GameNotFound as e:
        if game is None:  # a Steam library is only returned when it has the game, so this is the variable's folder
            raise GameNotFound(f"{e}\nThis folder comes from the {ENV_VAR} environment variable.") from None
        raise


def _warn(warnings: list[str]) -> None:
    for w in warnings:
        console.print(f"[yellow]warning:[/] {escape(w)}")


def _check(inst: Install, *, pages: bool, soundtrack: bool) -> None:
    """Run the analysis: print its warnings, and stop with exit code 6 on errors."""
    report = analyze(inst, pages=pages, soundtrack=soundtrack)
    _warn(report.warnings)
    report.raise_errors()


@contextmanager
def _reading(inst: Install) -> Iterator[None]:
    """Give unreadable data that ``_check`` let through (it reads headers only) the same message as the rest."""
    try:
        yield
    except BadArchive as e:
        raise unreadable(inst.build, [str(e)]) from None


def _out_dir(path: Path, game: Path) -> Path:
    """Resolve the output folder, refusing anything inside the game folder."""
    path = path.resolve()
    if path.is_relative_to(game.resolve()):
        raise typer.BadParameter(f"refusing to write into the game folder ({game}).", param_hint="--out")
    return path


def _version(value: bool) -> None:
    if value:
        console.print(__version__)
        raise typer.Exit()


@app.callback()
def _main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version and exit.")
    ] = False,
) -> None:
    """Export the Fate/Samurai Remnant Digital Artbook & Soundtrack DLC. Game files are only read."""


@app.command(cls=_Command)
def info(game: GameOpt = None) -> None:
    """Check the game data and show what can be exported."""
    inst = _install(game)
    console.print(escape(describe(inst)))
    _check(inst, pages=True, soundtrack=True)
    if not inst.artbook_archive:  # nothing can be exported, as describe() says
        return
    with _reading(inst):
        pages = artbook.scan_pages(inst.artbook_archive)
        tracks, warnings = ost.plan_tracks(inst)
        titles = music_titles(inst.text_archive) if inst.text_archive else {}
    book = artbook.book_pages(pages)
    sections = ", ".join(f"{artbook.SECTIONS[s]} {n}" for s, n in Counter(p.section for p in book).items())
    console.print(f"Artbook: {count(len(book), 'page')}" + (f" ({sections})" if sections else "")
                  + f" and {count(len(pages) - len(book), 'background')}")
    console.print(f"Soundtrack: {len(tracks)} of {len(ost.load_album()['tracks'])} tracks found"
                  + (f"; titles in {', '.join(titles)}" if titles else ""))
    _warn(warnings)


@app.command("artbook", cls=_Command)
def export_artbook(
    game: GameOpt = None,
    out: OutOpt = DEFAULT_OUT,
    fmt: Annotated[artbook.Format, typer.Option(
        "--format",
        help="pdf: one document; html: in-game-style viewer (folder with index.html); png/jpg: loose pages.",
    )] = artbook.Format.PDF,
    quality: Annotated[int, typer.Option(min=1, max=100, help="JPEG quality of pdf/html/jpg pages.")] = 92,
) -> None:
    """Export the artbook as a PDF, an HTML viewer or page images."""
    inst = _install(game)
    archive = inst.require_artbook()
    dest = _out_dir(out, inst.root)
    _check(inst, pages=True, soundtrack=False)
    pages = artbook.scan_pages(archive)
    with _reading(inst), _progress("Pages") as progress:
        if fmt == artbook.Format.PDF:
            path = artbook.export_pdf(pages, dest / "Fate Samurai Remnant - Digital Artbook.pdf", quality, progress)
        elif fmt == artbook.Format.HTML:
            path = artbook.export_html(pages, dest / "artbook", quality, progress)
        else:
            path = dest / "artbook-pages"
            artbook.export_images(pages, path, fmt, quality, progress)
    console.print(f"Wrote {escape(str(path))}")


def _cover(inst: Install, cover: Path | None, no_cover: bool) -> bytes | None:
    """The cover art to embed: ``--cover``, else the album's default, unless ``--no-cover``."""
    if no_cover:
        return None
    if not cover:
        im = ost.default_cover(inst)
        return ost.cover_from_page(im) if im else None
    try:
        with Image.open(cover) as im:
            return ost.cover_from_page(im)
    except OSError as e:  # includes PIL.UnidentifiedImageError
        raise typer.BadParameter(f"{cover} is not a readable image.", param_hint="--cover") from e


@app.command("ost", cls=_Command)
def export_ost(
    game: GameOpt = None,
    out: OutOpt = DEFAULT_OUT,
    fmt: Annotated[ost.Format, typer.Option(
        "--format", help="ogg: the game's own audio, unchanged; flac/mp3: converted from it with ffmpeg.",
    )] = ost.Format.OGG,
    lang: Annotated[Lang, typer.Option(help="Title language (from the game's text).")] = Lang.EN,
    loops: Annotated[int, typer.Option(
        min=1, help="Play the looping part of a track N times, then fade out (needs ffmpeg; 1 = as stored).",
    )] = 1,
    fade: Annotated[float, typer.Option(min=0, help="Fade-out seconds for tracks looped by --loops.")] = 10.0,
    extras: Annotated[bool, typer.Option(
        "--extras", help="Also export 2 tracks not on the album (the in-game edit of the theme and an untitled one).",
    )] = False,
    cover: Annotated[Path | None, typer.Option(
        exists=True, dir_okay=False, readable=True, show_default=False,
        help="Image to use as cover art instead of the artbook key art.",
    )] = None,
    no_cover: Annotated[bool, typer.Option("--no-cover", help="Do not embed cover art.")] = False,
) -> None:
    """Export the soundtrack with tags and cover art.

    Needs the Digital Artbook & Soundtrack DLC installed; the base game alone is not enough.
    """
    if cover and no_cover:
        raise typer.BadParameter("cannot be combined with --no-cover.", param_hint="--cover")
    inst = _install(game)
    # The music is base-game data, but the album is what this DLC sells: export it only for owners.
    inst.require_artbook()
    dest = _out_dir(out, inst.root)
    ost.ffmpeg.require(fmt, loops)  # fail now, not under a progress bar
    _check(inst, pages=cover is None and not no_cover, soundtrack=True)  # the default cover is an artbook page
    tracks, warnings = ost.plan_tracks(inst, lang, extras)
    _warn(warnings)
    if not tracks:
        raise ExportError("No soundtrack tracks found.")
    suffix = "" if fmt == ost.Format.OGG else f" [{fmt.upper()}]"
    folder = dest / f"Fate Samurai Remnant OST{suffix}"
    with _reading(inst):
        art = _cover(inst, cover, no_cover)
        with _progress("Tracks") as progress:
            written = ost.export(tracks, folder, fmt, loops, fade, art, progress)
    console.print(f"Wrote {count(len(written), 'track')} to {escape(str(folder))}")


if __name__ == "__main__":
    app()
