"""Locate the game install and detect which deluxe content is present."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .errors import DlcMissing, GameNotFound
from .fdata import read_rdx_groups

ENV_VAR = "FSR_GAME_DIR"
GAME_FOLDER = "FateSamuraiRemnant"  # folder name under steamapps/common
DATA_DIR = "b6e28c40"

# root.rdx group of the "Digital Artbook & Soundtrack" DLC (Steam app 2426930).
ARTBOOK_GROUP = 2
ARTBOOK_4K = "0x8ac3603e.fdata"  # 189 pages + 5 backgrounds, 4096x4096 G1T each
ARTBOOK_2K = "0x6327f8b4.fdata"  # same pages at 2048, after a UI atlas

# Base-game KTSR stream files that hold the music (cues bgm001-bgm096).
BGM_STREAMS = [
    "0x272c6efb.file",  # bgm001-bgm091 (main game)
    "0xad1d0010.file",  # bgm092-bgm093 (DLC chapters)
    "0xd66ce491.file",  # bgm094
    "0xffbcc912.file",  # bgm095-bgm096
]


@dataclass
class Install:
    """What was found in a game folder."""

    root: Path
    artbook_archive: Path | None = None
    artbook_is_4k: bool = False
    bgm_streams: list[Path] = field(default_factory=list)
    dlc_groups: dict[int, int] = field(default_factory=dict)  # group -> archives present

    def require_artbook(self) -> Path:
        """The artbook page archive. Raises ``DlcMissing`` when the DLC is not installed."""
        if self.artbook_archive is None:
            raise DlcMissing("The Digital Artbook & Soundtrack DLC is not installed in this game folder.")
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
            if (game / DATA_DIR / "root.rdx").is_file():
                return game
    return None


def open_install(root: Path) -> Install:
    """Inspect a game folder. Raises ``GameNotFound`` if it is not the game."""
    data_dir = root / DATA_DIR
    rdx = data_dir / "root.rdx"
    if not rdx.is_file():
        raise GameNotFound(f"{root} does not look like a Fate/Samurai Remnant install (missing {DATA_DIR}/root.rdx).")
    inst = Install(root=root)
    groups = read_rdx_groups(rdx)
    for name, group in groups.items():
        if group != 0xFF and (data_dir / name).is_file():
            inst.dlc_groups[group] = inst.dlc_groups.get(group, 0) + 1

    # Prefer the full-resolution page archive; fall back to the 2K copy.
    for name, is_4k in ((ARTBOOK_4K, True), (ARTBOOK_2K, False)):
        path = data_dir / name
        if path.is_file() and groups.get(name) == ARTBOOK_GROUP:
            inst.artbook_archive, inst.artbook_is_4k = path, is_4k
            break

    inst.bgm_streams = [p for name in BGM_STREAMS if (p := data_dir / "data" / name).is_file()]
    return inst


def describe(inst: Install) -> str:
    """A short human-readable report of what the install contains."""
    lines = [f"Game folder: {inst.root}"]
    if inst.artbook_archive:
        res = "4K" if inst.artbook_is_4k else "2K only"
        lines.append(f"Digital Artbook & Soundtrack DLC: installed ({res} pages in {inst.artbook_archive.name})")
    else:
        lines.append("Digital Artbook & Soundtrack DLC: NOT installed (no group-2 page archive found)")
    lines.append(
        f"Soundtrack streams: {len(inst.bgm_streams)}/{len(BGM_STREAMS)} base-game BGM files found"
        " (the DLC's music player plays these)"
    )
    other = {g: n for g, n in sorted(inst.dlc_groups.items()) if g != ARTBOOK_GROUP}
    if other:
        lines.append("Other DLC content groups present: " + ", ".join(f"{g} ({n} archives)" for g, n in other.items()))
    return "\n".join(lines)
