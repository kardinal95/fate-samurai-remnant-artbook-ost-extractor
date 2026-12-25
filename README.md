# Fate/Samurai Remnant — Deluxe DLC extractor

Exports the **Digital Artbook & Soundtrack** DLC (Steam app 2426930) from an installed
copy of Fate/Samurai Remnant (PC; tested on v1.3.2, and on Steam build 15597839):

- the **artbook** as one PDF, or as an offline HTML viewer laid out like the in-game
  artbook (category tabs, thumbnail grid, full-screen pages, keyboard navigation);
- the **soundtrack** as 94 tagged audio files in album order (5 discs: the 89-track
  OST plus the 5 DLC-chapter tracks), with titles, artists, disc/track numbers,
  album info and embedded cover art.

Game files are only read; the tool refuses to write into the game folder.
Run it on your own install, for your own use.

## Usage

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/) and
[Git](https://git-scm.com/downloads), which uv uses to fetch the tool; uv downloads Python
itself if needed. On Windows, both can be installed from PowerShell (open a new window
afterwards so they are found):

```powershell
winget install --id astral-sh.uv -e
winget install --id Git.Git -e
```

FLAC/MP3 output and album-style loops (`ost --format`, `ost --loops`) also need
[ffmpeg](https://ffmpeg.org/download.html), a free audio converter. On Windows (again, open
a new window afterwards):

```powershell
winget install --id Gyan.FFmpeg.Essentials -e
```

If you install it another way, `ffmpeg` has to be on `PATH`. Only `PATH` is searched, never
the current folder, and on Windows only `ffmpeg.exe` counts (not a `.bat` or `.cmd` wrapper).

Install the `fsr-extract` command straight from GitHub; no clone is needed. The second line
puts uv's tool folder on `PATH` if it is not there yet (again, open a new window afterwards):

```powershell
uv tool install git+https://github.com/kardinal95/fate-samurai-remnant-artbook-ost-extractor@v0.1.3
uv tool update-shell
```

Both exports, `artbook` and `ost`, need the Digital Artbook & Soundtrack DLC installed; the
base game alone is not enough. `info` shows whether it was found.

```powershell
fsr-extract info                      # detect the DLC, check the game data, count pages and tracks
fsr-extract artbook --format pdf      # -> output\Fate Samurai Remnant - Digital Artbook.pdf
fsr-extract artbook --format html     # -> output\artbook\index.html
fsr-extract ost                       # -> output\Fate Samurai Remnant OST\Disc N\NN Title.ogg
fsr-extract ost --format mp3          # -> output\Fate Samurai Remnant OST [MP3]\Disc N\NN Title.mp3
```

`@v0.1.3` pins the latest release; leave it off to install the current `main` instead. To
update, run the install command again with the new version, or with `--reinstall` for a newer
`main`. To run the tool once without installing it, use
`uvx --from git+https://github.com/kardinal95/fate-samurai-remnant-artbook-ost-extractor@v0.1.3 fsr-extract info`.

The game folder is found automatically: the Steam client's folder (from the Windows
registry, or the standard install folders) and every library in its `libraryfolders.vdf`.
If that fails, pass the folder with `--game`, in quotes if it has spaces:

```powershell
fsr-extract info --game "D:\My Games\FateSamuraiRemnant"
```

To avoid repeating it, set the `FSR_GAME_DIR` environment variable to that folder.

Before anything is written, every command checks the game data it is about to read, which
takes about a second. Data it cannot read stops it with exit code 6 and a list of every
problem. Data that is readable but differs from the tested install, for example after a
game update adds pages or music, gives a warning that says what differs, and the export
goes on. `info` shows the installed Steam build next to the one this version was tested on.
An export only lands in `--out` once it is complete, so a failure leaves no half-written
album or artbook behind.

Common options (they go after the command; `fsr-extract COMMAND --help` lists them all):

| Option | Meaning |
|---|---|
| `--game DIR` | game folder, on any command (default: the `FSR_GAME_DIR` environment variable, then the Steam libraries) |
| `--out DIR` | where `artbook` and `ost` write (default `output`) |
| `artbook --format pdf\|html\|png\|jpg` | PDF, HTML viewer, or loose page images |
| `artbook --quality 92` | JPEG quality of PDF/HTML/JPG pages |
| `ost --format ogg\|flac\|mp3` | `ogg` copies the game's Ogg Vorbis streams bit-exact (default) |
| `ost --lang en\|ja\|ko\|zh-hans\|zh-hant` | title language, read from the game's own music-player text |
| `ost --loops 2 --fade 10` | render looping tracks album-style: intro + loop × N, then fade. These tracks are re-encoded; tracks without a loop point are still copied bit-exact |
| `ost --extras` | also export the in-game edit of the theme and one untitled cue |
| `ost --cover FILE` / `--no-cover` | cover art override (default: the artbook's key art); not both at once |

Exit codes:

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | unexpected error (with a traceback) |
| 2 | bad command line: unknown option, value out of range, `--out` inside the game folder, unreadable `--cover` |
| 3 | game folder not found, or not a Fate/Samurai Remnant install |
| 4 | the Digital Artbook & Soundtrack DLC is not installed |
| 5 | export failed: ffmpeg missing or failing, no tracks found |
| 6 | game data this version cannot read: corrupt, tampered with, or changed by a game update (the message lists every problem) |

## How it works

See [docs/FORMATS.md](docs/FORMATS.md) for the file formats.

- **Detection:** `b6e28c40\root.rdx` assigns each `.fdata` archive to a content group;
  group 2 is this DLC. Its page archive `0x8ac3603e.fdata` holds 189 pages (3840×2160,
  BC1) and 5 backgrounds as G1T textures, each followed by a sprite record with the
  page name and crop rectangle.
- **Soundtrack:** the DLC has no audio; its music player plays base-game music cues
  `bgm001`–`bgm096` stored as KOVS-wrapped Ogg Vorbis in KTSR stream files under
  `b6e28c40\data`. Cue ids are the engine's name hash of `bgmNNN`. `ost` still
  requires the DLC to be installed, because the album is what the DLC sells.
- **Titles:** the music player's titles, in five languages, are a 160-entry table
  indexed by cue number inside `ebc8c781\170b1e1e.bin`.
- **Album order and credits** ([`data/ost.json`](src/samurai_remnant/data/ost.json)): from
  the official track list on gamecity.ne.jp and MusicBrainz release
  `83bb2f70-f00d-4339-9ca6-25178a4b82e0`, matched to cues by the game's Japanese titles.
  `残夜幻想 (feat.六花)` is the full version (`bgm091`); `bgm002` is the shorter in-game
  edit and is exported only with `--extras`.

Album-style lengths are an approximation: the official album masters differ per track,
so `--loops 2` will not match the album durations exactly.

## Development

The tests use small synthetic game files, so they need no game install.

```powershell
uv sync                   # dev tools, including tox and tox-uv
uv run tox                # every check below
uv run tox -e 3.14        # one check; arguments after -- go to pytest or ruff
git config core.hooksPath .githooks   # once per clone: enable the commit hooks below
```

The hooks refuse staged lines, file names and commit messages that look like local paths,
refuse binary files (game data and exports never belong in the repo), run gitleaks when it is
installed, and then run lint, mypy and the locked tests. The tests check the working tree, not
only the staged changes; `git commit --no-verify` skips the hooks.

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:

- the locked and unlocked tests on Windows and Linux, for 3.14 and 3.15;
- lint, mypy and the security env;
- the hooks' path, game-file and commit-message checks on the pushed commits, so commits made
  with `--no-verify` or in a clone without the hooks are still checked;
- gitleaks over the whole history.

| tox env | What it runs |
|---|---|
| `3.14`, `3.15` | pytest with coverage on the versions in `uv.lock`; fails under 70 % |
| `unlocked-3.14`, `unlocked-3.15` | the same tests on the newest dependencies `pyproject.toml` allows, which is what an install from GitHub gets; needs network |
| `mypy` | `mypy --strict` over `src` and `tests` |
| `lint` | `ruff check` |
| `security` | bandit and pip-audit (locked runtime dependencies); reports only, never fails the run |

### Code layout

```
src/samurai_remnant/
  cli.py          the fsr-extract commands: options, progress bars, error messages
  analyze.py      the checks run before every command: errors, and warnings for drift from the tested build
  artbook.py      artbook pages: naming, book order, PDF / HTML viewer / image export
  ost/            soundtrack export
    album.py        tracklist (data/ost.json) matched to game sounds and titles; default cover
    writer.py       export(): files, cover.jpg, playlist
    ffmpeg.py       decoding and album-style loop rendering
    tags.py         Vorbis comments, ID3 and cover art
    format.py       the audio output formats
  staging.py      exports are written to a temporary folder and moved into place when complete
  install.py      find the game (Steam libraries, FSR_GAME_DIR), its Steam build, and what is installed
  layout.py       where files sit in the game folder
  formats/        readers for the engine's files (see docs/FORMATS.md)
    fdata.py        .fdata archives, IDRK entries, root.rdx
    g1t.py          G1T textures and sprite records
    ktsr.py         KTSR stream files, KOVS sounds, the name hash
    gametext.py     music-title tables
  errors.py       expected failures and their exit codes
  data/           ost.json (album map), viewer.html (artbook viewer template)
```

Imports point downward: `cli` → `analyze` → `ost` → `artbook`, `install` → `layout`, `formats`; `formats/`
and `layout.py` import nothing else from the package. Two rules keep it that way:

- Readers in `formats/` take a file path or bytes and know nothing about the install or the DLC.
- `layout.py` is the only place that knows where files sit in the game folder.

Tests are one flat file per module (`test_ost.py` covers the `ost` package); `tests/fakes.py`
builds the synthetic game files and `tests/conftest.py` the fake install.

## Licence

The code is MIT-licensed (see [LICENSE](LICENSE)). It ships no game data; everything it
exports stays the property of KOEI TECMO GAMES and TYPE-MOON, for personal use by owners
of the DLC.
