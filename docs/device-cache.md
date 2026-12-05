# Device cache

The game's download cache on the phone (`Android/data/<package>/files/`) uses obfuscated folder names
(the same in all games, from `AssetPathControl`):

| Folder | Contents | Format |
|---|---|---|
| `asiudgasg/dslkjfsdalhh/` | Song audio (`<code>.a.bytes`), previews in `asdlkasdqoweirypqwier/` | Plain OGG Vorbis |
| `asiudgasg/asodhsg/` | Cards, jackets, UI images | Plain PNG |
| `asiudgasg/asodhsg/zxczvxcvewg/awegawe/` | Live theme card images (`<card code>_<s\|l\|es\|el\|bg>.i.bytes`) | Encrypted |
| `asiudgasg/aweid/` | Note charts (`<code>_<4\|7\|13>.seq`) | Binary |
| `asiudgasg/soidhskd/` | Videos | WebM |
| `asiudgasg/sdisgkdc/` | Master data tables (`*.bin`) + `a.json` index | Like the CDN tables (`master-data.md`) |
| `il2cpp/` | Copy of `global-metadata.dat` + resources | Identical to the APK's |
| `Unity/` | Unity analytics cache | Not needed |

`tools/import-device-cache.py` rebuilds a CDN mirror from such a cache (used for SSLO, whose CDN is gone).

The game downloads the live theme card images up front and doesn't fetch them again while a cached
copy exists. SSOMG's mirror once had all 95 of them byte-reversed (from an older device cache), so
the game cached broken copies and showed the cards black; after fixing the files, the cached copies had
to be deleted on the phone.

## Asset cache index

The cache keeps these files next to the tables:

| File | Content |
|---|---|
| `url_shared_map.json` | CDN URL → local cache path (e.g. `asodhsg/bhfbfhbf/201.i.bytes`) |
| `url_version.json` | Local cache path `.ver` → version query (`v=...`) |
| `url_v2.json` | CDN URL → file size |
| `a.json` (plain JSON) | Table name → S3 URL + version (the asset context) |

## Songs

MusicData has a `code`, `sound`, and `seqEasy` / `seqNormal` / `seqHard` / `seqMusicBattle` URLs per song.
The `_4`, `_7` and `_13` suffixes on the charts are the difficulty.

Audio and charts are cached by code, not via `url_shared_map`:

| Path | Content |
|---|---|
| `dslkjfsdalhh/<code>.a.bytes` | Full song (OGG) |
| `dslkjfsdalhh/asdlkasdqoweirypqwier/<code>.a.bytes` | 12-second preview |
| `dslkjfsdalhh/hidhhz/*.a.bytes` | Artist pack voice previews |
| `aweid/<code>_<4\|7\|13>.seq` | Note charts |
