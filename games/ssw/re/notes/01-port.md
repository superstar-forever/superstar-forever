# SUPERSTAR WOOLLIM 3.12.2: differences from LOONA

The same codebase as LOONA 3.12.4 (Unity 2020.3.25f1, IL2CPP, same AES key, table format and API), a little
older: no prism cards or lobby bubbles, but it has Music Battle. File offset = VA, as in LOONA.

## Game data: from the CDN, now offline

The API server (`ssw-api-https.dalcomsoft.net`) was already gone, while the CDN (`d1juqltevq6kb4.cloudfront.net`)
and the S3 bucket with the manifest and tables still answered, so SSW is set up like SSOMG/SSGF:
`games/ssw/cdn-files.aria2` (written by `tools/make-aria2.py` from a full mirror) lists everything.
In December 2026 the CDN went offline (its host no longer resolves) and the S3 bucket returns 403, like
SSOMG's and SSGF's, so the existing mirror is the only copy.
- About 5,750 URLs the tables list return 403 (old shop, event and mission images); none of them are in the
  size index (`url2.bin`), so they were already gone before the shutdown. The server answers missing images
  with a placeholder.
- The 7 title backgrounds (`title_background/title_0..6.png`) come from the manifest
  (`TitleBackgroundUrl`, `TitleBackgroundCount`), not from a table; they are in the list too.
- `re/captures/asset-context-562.json` is the device cache's `sdisgkdc/a.json` (table index, version 562),
  the starting point for `build-server-data.py`.

## Server data

- `progression.json`: player "Player". LOONA's structure, with SSW's record ladder (MyRecordData) and song codes.
  `start.player` sets `musicBattleCode` to -1: Music Battle is already off in the tables (GameConfigData 60017
  `ENABLE_MUSIC_BATTLE` false), but `MusicBattleControl.IsReqeustReward` doesn't check that flag and asks for
  rewards whenever the code is set.
- **Groups**: in SSW, `MusicData.groupData` is the artist (1001 INFINITE, 5001 Lovelyz, 7001 Golden Child with
  the sub-units 14001/16001, 8001 Rocket Punch, 11001 DRIPPIN, plus the soloists), not the album.
- **Live themes**: 9 themes for 4 artists (`LiveThemeData.groupID`), originally sold in real-money theme
  packages. Offline, a theme unlocks once you've passed enough of its artist's songs with three stars on Normal
  or Hard (the `groups` + `songs` rule, `docs/progression.md` → Live themes): each artist's themes come at 10, 20
  and 30 songs, in release order. Songs by Golden Child's sub-units AURA (14001) and Feel me (16001) count for
  Golden Child too.

  | Code | Theme | Artist (group) | Songs |
  |---|---|---|---|
  | 0 | HEART | Golden Child (7001) | 10 |
  | 4 | Boarding School | Golden Child (7001) | 20 |
  | 1 | SPORTY SUMMER | Lovelyz (5001) | 10 |
  | 3 | Office Mood | Lovelyz (5001) | 20 |
  | 2 | X-Mas | Rocket Punch (8001) | 10 |
  | 6 | Spring Blossoms | Rocket Punch (8001) | 20 |
  | 7 | One Summer Night | Rocket Punch (8001) | 30 |
  | 5 | After School | DRIPPIN (11001) | 10 |
  | 8 | Vampire | DRIPPIN (11001) | 20 |

- `table-overrides.json`: store reduced to card packs (2000/2001), RP exchange (3001), wallpapers (7000-7003)
  and artist packs (8001); real-money and pass tables emptied; the daily play time event hidden
  (AttendanceManagementData row 1).
- **ALEX** (DRIPPIN), who left the group, is artist type 4: hidden, and his 26 cards neither appear nor can be
  equipped or used. The server's card pools include every card, so `ArtistTypeData` row 4 is set to behave like
  current members (type 1). That also brings back his profile pictures, his two live theme cards (DRIPPIN's
  themes 5 and 8) and his artist pack.
- `api-overrides.json`: LOONA's league, limited-buy and news entries. `LeagueWeekly.takeLeagueGiftAll` answers
  `[]`: the lobby calls it at load and an unknown reply crashed the lobby with a NullReferenceException. The API
  catalog has the wrong RPC name for it (`gaegfadfa`, a nearby string literal), so it got no generated default.
- API: 182 calls, LOONA's 180 with identical signatures, minus `Account.changeMyMember`, plus
  `MusicBattle.getList`, `getMyRankAndReward` and `startSearch` (unused: Music Battle stays off).

## Patches

All 53 patches are LOONA's, at SSW's addresses (`hide-left-menu` and its arrow don't exist in SSW). Differences:
- `no-tapjoy` branches past the Tapjoy part of `TrackingControl.Open` (`b 0x2170850` at 0x21707D4) instead of
  returning, so Firebase still initializes.
- `hide-settings-dalcom-id` uses the shared hide-parent helper at 0x1E51260 (LOONA has a separate one).
- `avpro-show-poster-frame` (next to `avpro-use-mediaplayer`): the live themes' Watch Mode opens its video paused
  and only shows it on AVPro's FirstFrameReady. Android's MediaPlayer draws no frame while paused unless AVPro's
  poster frame option is on, so the video stayed invisible; the patch turns that option on for every player.
- `table-overrides.json` drops the `?v=` from LiveThemeGifData's video URLs: with a version, Watch Mode only
  counts a video as downloaded once `url_version.bin` has it, which the game saves only when it's backgrounded
  or quit, so it asked to download again after every restart.
- `save-versionless-downloads`: without a version, the game downloads a file but doesn't save it (noSave in
  `WWWFile.Location.CreateAuto`), so on a fresh install the videos never reached storage and Watch Mode failed
  (`soidhskd/uhvyxz/` missing) and downloaded everything again on each tap. The patch always saves.
  `build-server-data.py` gives our banner URLs a content hash as `?v=`, so a redrawn banner isn't kept cached.

## Emulator: table loading fails, phones are fine

On the x86_64 Android 17 emulator (arm64 code through `libndk_translation`), SSW often fails at the first table
load: "Padding is invalid", a JsonParseError near the end of ArtistData or EventMissionData, once an invalid
Base-64 string. It happens with only `grant-all-permissions` applied, too. The game decrypts its tables on
parallel tasks that share the static `AssetControl.OpenStorageDecryptTransform`/`EncryptTransform` (0x88/0x80);
SSW's tables are much larger than LOONA's. Giving each call its own transform made it rarer but not gone.
On a Pixel 5, 17 cold starts with and without those patches loaded cleanly, so none are in `patches.json`;
test SSW on a phone.

## Testing a full song

Temporary autoplay patch (not in `patches.json`): `nop` at 0x20B8A14 in `IngameView.Load` (orig `28030034`).

## Known quirks

- `PlaytimeAttendanceControl.Open` throws a NullReferenceException at the end of loading, as in LOONA; loading
  continues.
- The title asks whether to play the tutorial song ("Skip" works), as in LOONA.
