# File formats used by the extractor

Measured on Fate/Samurai Remnant v1.3.2 (Steam), 2026-11-29. Offsets are little-endian.
The file locations below are in [`layout.py`](../src/samurai_remnant/layout.py); each section names its reader.

## Containers

Reader: [`formats/fdata.py`](../src/samurai_remnant/formats/fdata.py).

- `b6e28c40\root.rdx`: 8-byte records `u16 index, u8 group, u8 0xFF, u32 hash`. The archive is
  `0x%08x.fdata`. Group `0xFF` = base game; group 2 = Digital Artbook & Soundtrack DLC.
- `.fdata`: `PDRK0000` header, then `IDRK0000` entries. Entry header: `u64 entry size,
  u64 stored size, u64 uncompressed size` at +8, `u32 ktid` at +0x24, `u32 type` at +0x28.
  Payload = last `stored size` bytes of the entry, as chunks of `u16 len, 8 bytes, len bytes`
  (zlib, or stored if not zlib; trailing chunks are zero padding).
- `b6e28c40\data\*.file`: one IDRK entry each (type `0x0D34474D`), holding a KTSR stream.

## Artbook (group 2)

Reader: [`formats/g1t.py`](../src/samurai_remnant/formats/g1t.py) (textures and sprite records).

- `0x8ac3603e.fdata`: per page a G1T entry (`0xAFBEC60C`, one 4096² texture) followed by a
  sprite record (`0xF20DE437`): `u32 count` (1), NUL-padded name from +4, `f32 u1, v1` at
  +0x60 = crop rectangle `(0,0)–(u1·w, v1·h)`.
- Pages: 189 BC1 (G1T format 0x59) at 3840×2160 — `stl_01_ArtWorks_NNN` (6),
  `stl_02_Characters_<id>_NN` (117), `stl_03_Enemies_NNN` (26), `stl_04_World_NNN` (40);
  plus 5 BC3 (0x5B) backgrounds `stl_artbook_bg_0N` at 2200×2160.
- `0x6327f8b4.fdata`: the same pages at 2048², after a 27-sprite UI atlas.
- G1T v0600: `GT1G0600, u32 size, u32 table offset, u32 count`; texture header 8 bytes
  (`mips<<4`, format, `dims` = log2 w | log2 h << 4, …, ext flag); if ext flag, a `u32`
  extension length follows and pixel data comes after it.

## Music

Reader: [`formats/ktsr.py`](../src/samurai_remnant/formats/ktsr.py).

- The DLC has no audio. Its music player plays base-game cues `bgm001`–`bgm096`.
- Sound ids are the engine name hash, case-insensitive:
  `h = c0*31 + c1*31² + c2*31³ …  (mod 2³²)` over the lowercase name (`bgm001` → `0x74D17869`).
- KTSR stream file: IDRK (0x38) → `TSRS` (0x10) → `KTSR` header (0x40; type bytes
  `02 94 DD FC`) → records from file offset 0x88:
  `u32 0x15F4D409, u32 record size, u32 sound id, u32 header size (0x20), …`, then
  `KOVS, u32 ogg size, u32 loop start (samples), u32 flags, …` (0x20 bytes) and an Ogg
  Vorbis stream whose first 0x100 bytes are XOR-ed with their index.
- Loop end = end of stream. Verified by comparing PCM before the end and before the loop
  start (difference ~10× below a control offset).
- Where the cues live: `0x272c6efb.file` (bgm001–091), `0xad1d0010.file` (092–093),
  `0xd66ce491.file` (094), `0xffbcc912.file` (095–096). All 48 kHz stereo.
- The matching asset bank (KTSR `ASRS`, type `0xBBD39F2D`, ktid `0x3A160928` in
  `0x8baaa1ce.fdata`) lists the 91 main cues; not needed for export.

## Music-player titles

Reader: [`formats/gametext.py`](../src/samurai_remnant/formats/gametext.py).

- In `ebc8c781\170b1e1e.bin` (an `ARCH` archive of UI data; text is stored as plain UTF-8).
- Five tables near the string `bgm_mv00`, in order ja, en, ko, zh-Hans, zh-Hant. Each:
  `u32 count (160), u32 bytes, u32 0, u32 0, u32 offset[count]` where each offset is
  relative to its own position, then NUL-terminated strings. Index = cue number.
- Index 2 and 91 are both `残夜幻想 (feat.六花)`: `bgm002` (114 s) is the in-game edit,
  `bgm091` (303 s) the full song on the album. Index 90 is the placeholder `bgm090`.
- English titles in the game differ slightly from the album listing in places
  (for example "Wings of Mercy Descending" vs "Wing of Mercy Descending"); the tool uses
  the game's text.
