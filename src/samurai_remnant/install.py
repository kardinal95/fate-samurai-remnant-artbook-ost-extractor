"""Locate the game install and detect which deluxe content is present."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .errors import DlcMissing, GameNotFound
from .formats.fdata import read_rdx_groups
from .layout import (
    ARTBOOK_2K,
    ARTBOOK_4K,
    ARTBOOK_GROUP,
    BGM_STREAMS,
    DATA_DIR,
    DLC_APP_ID,
    GAME_FOLDER,
    ROOT_RDX,
    STEAM_APP_ID,
    TESTED_BUILD,
    TEXT_ARCHIVE,
)

ENV_VAR = "FSR_GAME_DIR"

# The game folder shows only that the DLC is not installed, not whether it is owned: cover both.
GET_DLC = (
    "If you own it (bought separately or with the Digital Deluxe Edition), turn it on in Steam: "
    "right-click the game > Properties > DLC.\n"
    f"If it is not listed there, it has to be bought: https://store.steampowered.com/app/{DLC_APP_ID}/"
)


@dataclass
class Install:
    """What was found in a game folder."""

    root: Path
    build: int | None = None  # Steam build id, when the game sits in a Steam library
    artbook_archive: Path | None = None
    artbook_is_4k: bool = False
    bgm_streams: list[Path] = field(default_factory=list)
    text_archive: Path | None = None
    dlc_groups: dict[int, int] = field(default_factory=dict)  # group -> archives present

    def require_artbook(self) -> Path:
        """The artbook page archive. Raises ``DlcMissing`` when the DLC is not installed."""
        if self.artbook_archive is None:
            raise DlcMissing(f"The Digital Artbook & Soundtrack DLC is not installed in {self.root}\n"
                             f"Both the artbook and the soundtrack export need it.\n{GET_DLC}")
        return self.artbook_archive


def _registry_steam_root() -> Path | None:
    """The Steam folder recorded by the Steam client in the Windows registry, if any."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            path, _ = winreg.QueryValueEx(key, "SteamPath")
    except OSError:
        return None
    return Path(path) if path else None


def _steam_roots() -> list[Path]:
    """Places where Steam itself is installed: the registry entry, then the standard folders."""
    registry = _registry_steam_root()
    roots = [registry] if registry else []
    roots += [Path(os.environ[v]) / "Steam" for v in ("ProgramFiles(x86)", "ProgramFiles") if os.environ.get(v)]
    home = Path.home()
    return roots + [home / ".steam" / "steam", home / ".local" / "share" / "Steam"]


def steam_libraries(steam_root: Path) -> list[Path]:
    """The Steam folder plus every library listed in its ``libraryfolders.vdf``."""
    libraries = [steam_root]
    vdf = steam_root / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        text = vdf.read_text(encoding="utf-8", errors="replace")
        libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libraries


def find_game_dir() -> Path | None:
    """The game folder from ``FSR_GAME_DIR``, or the first Steam library that has the game."""
    if os.environ.get(ENV_VAR):
        return Path(os.environ[ENV_VAR])
    for steam_root in _steam_roots():
        for library in steam_libraries(steam_root):
            game = library / "steamapps" / "common" / GAME_FOLDER
            if (game / ROOT_RDX).is_file():
                return game
    return None


def steam_build(root: Path) -> int | None:
    """The build id in the Steam manifest of a game in ``<library>/steamapps/common/``, if any."""
    manifest = root.parent.parent / f"appmanifest_{STEAM_APP_ID}.acf"
    try:
        text = manifest.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'"buildid"\s+"(\d+)"', text)
    return int(m.group(1)) if m else None


def open_install(root: Path) -> Install:
    """Inspect a game folder. Raises ``GameNotFound`` if it is not the game."""
    rdx = root / ROOT_RDX
    if not rdx.is_file():
        raise GameNotFound(f"{root} does not look like a Fate/Samurai Remnant install (missing {ROOT_RDX.as_posix()}).")
    inst = Install(root=root, build=steam_build(root))
    groups = read_rdx_groups(rdx)
    for name, group in groups.items():
        if group != 0xFF and (root / DATA_DIR / name).is_file():
            inst.dlc_groups[group] = inst.dlc_groups.get(group, 0) + 1

    # Prefer the full-resolution page archive; fall back to the 2K copy.
    for archive, is_4k in ((ARTBOOK_4K, True), (ARTBOOK_2K, False)):
        path = root / archive
        if path.is_file() and groups.get(archive.name) == ARTBOOK_GROUP:
            inst.artbook_archive, inst.artbook_is_4k = path, is_4k
            break

    inst.bgm_streams = [p for stream in BGM_STREAMS if (p := root / stream).is_file()]
    if (root / TEXT_ARCHIVE).is_file():
        inst.text_archive = root / TEXT_ARCHIVE
    return inst


def describe(inst: Install) -> str:
    """A short human-readable report of what the install contains."""
    lines = [f"Game folder: {inst.root}"]
    if inst.build is None:
        lines.append("Steam build: unknown (no Steam manifest next to the game folder)")
    elif inst.build == TESTED_BUILD:
        lines.append(f"Steam build: {inst.build} (the build this version was tested on)")
    else:
        lines.append(f"Steam build: {inst.build} (this version was tested on {TESTED_BUILD})")
    if inst.artbook_archive:
        res = "4K" if inst.artbook_is_4k else "2K only"
        lines.append(f"Digital Artbook & Soundtrack DLC: installed ({res} pages in {inst.artbook_archive.name})")
    else:
        lines.append("Digital Artbook & Soundtrack DLC: NOT installed, so neither the artbook nor the soundtrack "
                     "can be exported")
        lines += [f"  {line}" for line in GET_DLC.splitlines()]
    note = "the DLC's music player plays these" if inst.artbook_archive else "exporting them needs the DLC"
    lines.append(f"Soundtrack streams: {len(inst.bgm_streams)}/{len(BGM_STREAMS)} base-game BGM files found ({note})")
    other = {g: n for g, n in sorted(inst.dlc_groups.items()) if g != ARTBOOK_GROUP}
    if other:
        lines.append("Other DLC content groups present: " + ", ".join(f"{g} ({n} archives)" for g, n in other.items()))
    return "\n".join(lines)
