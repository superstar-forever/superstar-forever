# SUPERSTAR WOOLLIM 3.12.2: differences from LOONA

The same codebase as LOONA 3.12.4 (Unity 2020.3.25f1, IL2CPP, same AES key, table format and API), a little
older: no prism cards or lobby bubbles, but it has Music Battle. File offset = VA, as in LOONA.

## Game data: the CDN is still online

The API server (`ssw-api-https.dalcomsoft.net`) is gone, but the CDN (`d1juqltevq6kb4.cloudfront.net`) and the
S3 bucket with the manifest and tables still answer, so SSW is set up like SSOMG/SSGF:
`games/ssw/cdn-files.aria2` (written by `tools/make-aria2.py` from a full mirror) downloads everything.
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
  packages. Offline, each unlocks after a number of different songs of that artist passed with 3 stars on any
  difficulty (`liveThemes.unlocks`: `{"theme", "groups", "songs"}`, checked by the server's
  `passed_group_songs`): Golden Child 0/4, Lovelyz 1/3, Rocket Punch 2/6/7, DRIPPIN 5/8, at 10, 20 and 30 songs.
- `table-overrides.json`: store reduced to card packs (2000/2001), RP exchange (3001), wallpapers (7000-7003)
  and artist packs (8001); real-money and pass tables emptied; the daily play time event hidden
  (AttendanceManagementData row 1).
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
