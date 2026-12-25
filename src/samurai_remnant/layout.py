"""Where things are in an installed Fate/Samurai Remnant (measured on game v1.3.2).

Paths are relative to the game folder. Only addresses live here: what the files hold
is up to the readers in ``formats`` and the exporters that use them.
"""

from pathlib import Path

GAME_FOLDER = "FateSamuraiRemnant"  # folder name under steamapps/common
STEAM_APP_ID = 1902690  # its Steam manifest, steamapps/appmanifest_1902690.acf, records the build
# The Steam build of the install the layout and analyze's expectations were checked on (2026-12-06).
TESTED_BUILD = 15597839
DATA_DIR = Path("b6e28c40")
ROOT_RDX = DATA_DIR / "root.rdx"  # content group of every .fdata archive
STREAM_DIR = DATA_DIR / "data"  # KTSR stream files

DLC_APP_ID = 2426930  # the "Digital Artbook & Soundtrack" DLC on Steam
ARTBOOK_GROUP = 2  # its group in root.rdx
ARTBOOK_4K = DATA_DIR / "0x8ac3603e.fdata"  # 189 pages + 5 backgrounds, 4096x4096 G1T each
ARTBOOK_2K = DATA_DIR / "0x6327f8b4.fdata"  # same pages at 2048, after a UI atlas

# Base-game KTSR stream files that hold the music (cues bgm001-bgm096).
BGM_STREAMS = [
    STREAM_DIR / "0x272c6efb.file",  # bgm001-bgm091 (main game)
    STREAM_DIR / "0xad1d0010.file",  # bgm092-bgm093 (DLC chapters)
    STREAM_DIR / "0xd66ce491.file",  # bgm094
    STREAM_DIR / "0xffbcc912.file",  # bgm095-bgm096
]

# ARCH archive of UI text that holds the music-player titles.
TEXT_ARCHIVE = Path("ebc8c781") / "170b1e1e.bin"
