"""Check the game data before anything is exported.

The readers in ``formats`` refuse data they cannot read safely. ``analyze`` runs the cheap,
header-level part of that reading over everything an export will touch, before any output
is written, so every problem is reported at once. It also compares what it finds with the
install this version was tested on (``layout.TESTED_BUILD``): when a game update changes
the data, the user is told what differs instead of getting an export that silently comes
out different.

- Errors: data the exporters cannot read. The command stops with exit code 6.
- Warnings: readable data that differs from the tested build. The export goes on.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from . import __version__, artbook, count
from .errors import BadArchive
from .formats.gametext import music_titles
from .formats.ktsr import kt_hash, sounds
from .install import Install
from .layout import TESTED_BUILD
from .ost.album import COVER_PAGE, game_title, load_album

# Measured on TESTED_BUILD: book pages per section, viewer backgrounds, page texture side.
EXPECTED_SECTIONS = {"01_ArtWorks": 6, "02_Characters": 117, "03_Enemies": 26, "04_World": 40}
EXPECTED_BACKGROUNDS = 5
PAGE_SIDE = {True: 4096, False: 2048}  # by Install.artbook_is_4k
LISTED = 5  # names shown in a warning before "..."


@dataclass
class Report:
    """What ``analyze`` found."""

    build: int | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def raise_errors(self) -> None:
        """Raise ``BadArchive`` listing every error, with what to do about them; nothing if none."""
        if self.errors:
            raise unreadable(self.build, self.errors)


def unreadable(build: int | None, errors: list[str]) -> BadArchive:
    """The error for game data that cannot be read: the problems, and what to do about them."""
    problems = "\n".join(f"  - {e}" for e in errors)
    if build is None:
        cause = ("If the game was updated recently, check for a newer fsr-extract; "
                 "otherwise have Steam verify the game files.")
    elif build == TESTED_BUILD:
        cause = (f"This is the Steam build fsr-extract {__version__} was tested on, so the files are probably damaged: "
                 "have Steam verify the game files.")
    else:
        cause = (f"This is Steam build {build} and fsr-extract {__version__} was tested on {TESTED_BUILD}, "
                 "so a game update has probably changed these files: check for a newer fsr-extract.")
    return BadArchive(f"fsr-extract {__version__} cannot read this game data:\n{problems}\n{cause}")


def analyze(inst: Install, *, pages: bool = True, soundtrack: bool = True) -> Report:
    """Check what the artbook export (``pages``) and the soundtrack export would read."""
    report = Report(build=inst.build)
    if inst.build is not None and inst.build != TESTED_BUILD:
        report.warnings.append(
            f"the game is Steam build {inst.build}, not the one fsr-extract {__version__} was tested on "
            f"({TESTED_BUILD}); if an export looks wrong, check for a newer fsr-extract"
        )
    if pages and inst.artbook_archive:
        _check_artbook(inst, report)
    if soundtrack:
        _check_soundtrack(inst, report)
    return report


def _names(names: list[str]) -> str:
    return ", ".join(names[:LISTED]) + (", ..." if len(names) > LISTED else "")


def _check_artbook(inst: Install, report: Report) -> None:
    archive = inst.require_artbook()
    try:
        found = artbook.scan(archive)
    except BadArchive as e:
        report.errors.append(str(e))
        return
    side = PAGE_SIDE[inst.artbook_is_4k]
    resized = []
    for page in found.pages:
        try:
            tex = page.check()
        except BadArchive as e:
            report.errors.append(str(e))
            continue
        if (tex.width, tex.height) != (side, side):
            resized.append(page.name)

    book = artbook.book_pages(found.pages)
    counts = dict(Counter(p.section for p in book))
    if counts != EXPECTED_SECTIONS:
        have = ", ".join(f"{s}: {counts.get(s, 0)}" for s in EXPECTED_SECTIONS)
        want = ", ".join(f"{s}: {n}" for s, n in EXPECTED_SECTIONS.items())
        report.warnings.append(f"{archive.name}: {count(len(book), 'artbook page')} ({have}); "
                               f"build {TESTED_BUILD} has {sum(EXPECTED_SECTIONS.values())} ({want})")
    backgrounds = len(found.pages) - len(book)
    if backgrounds != EXPECTED_BACKGROUNDS:
        report.warnings.append(f"{archive.name}: {count(backgrounds, 'viewer background')}; "
                               f"build {TESTED_BUILD} has {EXPECTED_BACKGROUNDS}")
    if found.skipped:
        report.warnings.append(f"{archive.name}: skipping {count(len(found.skipped), 'image')} "
                               f"outside the known sections: {_names(found.skipped)}")
    if resized:
        report.warnings.append(f"{archive.name}: {count(len(resized), 'page texture')} not {side}x{side}: "
                               f"{_names(resized)}")
    if all(p.name != COVER_PAGE for p in found.pages):
        report.warnings.append(f"{archive.name}: page {COVER_PAGE}, the soundtrack's default cover, is missing")


def _check_soundtrack(inst: Install, report: Report) -> None:
    album = load_album()
    tracks = [t["cue"] for t in album["tracks"]]
    known = {kt_hash(c): c for c in tracks + [x["cue"] for x in album["extras"]]}
    unknown = 0
    for path in inst.bgm_streams:
        try:
            found = list(sounds(path))
        except BadArchive as e:
            report.errors.append(str(e))
            continue
        for s in found:
            if s.sound_id not in known:
                unknown += 1
            elif s.head() != b"OggS":
                report.errors.append(f"{path.name}: cue {known[s.sound_id]} is not KOVS-wrapped Ogg")
    if unknown:
        report.warnings.append(f"the music files hold {count(unknown, 'sound')} not on the album; "
                               "a game update may have added music this version does not export")
    # Missing cues and a missing title archive are reported by ost.plan_tracks.
    # The extras are left out: one of them is untitled in the game too.
    titles = music_titles(inst.text_archive) if inst.text_archive else {}
    for lang, table in titles.items():
        untitled = [c for c in tracks if game_title(table, c) is None]
        if untitled:
            report.warnings.append(f"game text has no usable {lang} title for {count(len(untitled), 'cue')} "
                                   f"({_names(untitled)}); the album's titles are used")
