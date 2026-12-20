# SUPERSTAR FNC 3.11.2: differences from SSLO

Same engine and code base as SSLO (Unity 2020.3.25f1, IL2CPP, same AES key, table format and API shape), so the
port follows SSLO's. Package `com.dalcomsoft.ssf`; the API servers (`ssf-login.dalcomsoft.net`), the CDN
(`d3escxvrra58ue.cloudfront.net`) and the S3 bucket (`superstar-fnc`, manifest and tables) are all gone.

## Game data: from the device cache only

Everything comes from a copy of the game's on-device cache (`tools/import-device-cache.py`, layout in
`games/ssfnc/device-cache.json`: SSLO's layout, plus LiveThemePackageData `ltp.bin`, MusicBattleCommonData `mbc.bin`
and DalcomStageRewardData `slr.bin`). The copy this port was made from had labels added to its folder names
(`asiudgasg (ss)`, `asodhsg (image)`), which the import ignores. Like for SSLO, there is no `cdn-files.aria2`.
- **Tables:** the cache has 73 of the 81 tables of its index (`re/captures/asset-context-3.11.2.json`, the cache's
  own `a.json`). Missing: ArenaInfoData, ArenaRewardData, CardGotchaData, DalcomStageMusicData, IntensifyEventData,
  MembershipData, AssetPackData, and CdnAddress (never downloaded). SSLO's cache lacks the same ones, so the game
  most likely loads them only when that feature opens. `build-server-data.py` serves them as empty tables.
  DalcomStageRewardData must not be empty: an empty one fails the table loading at the start ("Download / Retry");
  `slr.bin` is that table (same rows as in SSLO, with SSFNC's item codes).
- **Songs:** all 262 songs have their audio and all three charts; all 87 album covers are there.
- **Images:** 8,597 of the 8,682 files in the cache's URL map; what's missing is mostly store and event images
  (hidden offline). Two theme name images on `superstar-fnc.s3.ap-northeast-2.amazonaws.com` were never cached; the
  server answers them with its placeholder.
- **Live theme images:** all 100 live theme card images were cached byte-reversed (as in SSOMG's older cache); the
  import writes them back the right way round.
- **Manifest:** the original on S3 was already gone, so `games/ssfnc/manifest.json` is SSLO's with SSFNC's values:
  6 title backgrounds (`asodhsg/kswoks/bg0..5.i.bytes`, `v=22042001` from `url_version.bin`) under a made-up path
  on the CDN host. The manifest URL is in `global-metadata.dat`, as in SSGF and SSW.
- **Bundled data:** the loading screen's group logos (`assets/ss/image/emblem/loading.csv` in base.apk) point to the
  dead CDN; `build-apk.py` points them to the server. The tutorial song's data (Unity assets in base.apk) points
  there too, so the tutorial can't be played; `title-skip-tutorial-question` skips it.

## Server data

- `progression.json`: player "Superstar" (FNC's artists have no shared fan name). Packs, prices, first-clear and
  milestone rewards as in SSLO (same CardStoreData and MissionData values, other mission codes); record ladder from
  MyRecordData's last month (2023-11), same rewards at 1/9/17/25/33 songs; no prism cards.
- **Live themes:** three, each sold for a week in 2022 (LiveThemeData `saleLocaleName`). Their `groupID` is the
  artist, as in SSW, so they unlock with that artist's songs (three stars, Normal or Hard): P1Harmony's Follow Me (0)
  at 10 songs, Cherry Bullet's Broken (1) at 10 and My my my Boo (2) at 20.
- `table-overrides.json`: like in SSLO, store reduced to card packs (2000/2001), RP exchange (3001), wallpapers
  (7000-7002) and artist packs (8000/8001). Unlike in SSLO, the special voucher tabs (4000-4003) are open in the
  table and are removed too; the recommended tab 100 ("Everyday Sale Package") is new. The daily play time event is
  AttendanceManagementData row 1 here. Wallpaper limit (60010) 10 -> 100. The live theme tables are kept.
- `api-overrides.json`: the same as SSLO's.
- **API:** the same calls as SSLO (`re/api/catalog.md`), apart from the music battle ones (PvP, hidden offline)
  and `Player.musicBattleCode`; Card and CardData have no prism fields.

## Patches

`patches.json` is ported from SSLO's (`games/sslo/re/notes/01-port.md`, "Patches"); names are kept where the
patch is the same idea. Like in SSLO, file offset = VA. Differences:
- `no-ad-sdk`: SSFNC doesn't initialize ADX at startup; `InitADX` is only called from the reward-video flow
  (`ADAssist.<OpenDataOfBirthPopup>b__15_0`, after showing the loading indicator), so it isn't a `ret`: it
  takes its "already initialized" path and still calls its callback.
- `no-tapjoy` + `no-tapjoy-placements`: `TrackingControl.Open` also stores `versionString` and initializes
  Firebase (SSLO does that in `TitleScene.SetSDKInitialize`); only the Tapjoy parts are skipped.
- `hide-left-menu`, `hide-left-menu-arrow`: dropped. `LobbyView.InitMenus` doesn't exist in SSFNC (the fields
  `leftMenus`/`leftArrowOn`/`leftArrowOff` are still there, but no code uses them); the lobby goes through
  `LobbyScene.OnMyLobbyView` instead.
- Helpers in dead bodies: `TitleScene.SetStateTermsAndPolicy` (language helper, 0xDB6944),
  `InstallMusicAssist.OpenDownloadConfirmPopup` (hide-parent helpers, 0xF66F28-0xF66F8B).
- Not covered: `InstallMusicBattleAssist.OpenDownloadConfirmPopup(List<MusicControl.Data>, double)` (music
  battle, new in SSFNC) still asks before downloading songs.
- `song-download-no-data-warning` (SSFNC only): `InstallMusicAssist.Start` has an extra mobile-data branch
  (`GetNetworkType() == 2` -> `ViewControl.OpenDownloadByDataWarningPopup`, "Data usage might get charged under
  mobile data environments", locale 121603001); SSLO's Start goes to `GetDownloadSize` for any non-zero type.
  That popup is the prompt left after `skip-song-download-confirm`. The patch jumps to the Wi-Fi branch
  (`GetDownloadSize`) for every network type, which also skips the "network not connected" popup for type 0.
  The progress popup ("Complete 100%" + button, `<OpenInstallMusicPopup>b__3`/`b__4`) stays, as in SSLO.
- `title-skip-tutorial-question`: `TitleScene.SetStateTutorial` calls
  `TutorialControl.set_InGameTutorialDone(true)` in place of reading it, then falls through to
  `SetStateLoading`: the same as the question's Skip (`<SetStateTutorial>b__16_2(false)`; only PlayerPrefs
  `INGAME_TUTORIAL_DONE`, no server call). SSLO has the same code (0xB22988, `bl` to 0x14E6104).
- `hide-lobby-event-league` (from SSW): `LobbyMyLobbyView.Refresh` has the same eventBannerObj block (0xD5979C,
  branch past it to 0xD5980C) and the same field offsets (eventBannerObj 0xB8, leagueButtonObj 0x98). Refresh
  never sets the League button itself, only its text.
- `asset-patches.json` (from SSW, `game.json` "assetPatches"): the LobbyScene in `assets/bin/Data/level3` has
  the same objects and anchors as SSW's. Off: `Canvas/Padding/Buttons/BtnMission` (GameObject 94, with its EVENT
  tag `EventBadge`), `Canvas/Padding/MyLobby/SubMenus/League` (136) and `.../SubMenus/Event` (26). BtnInventory
  (RectTransform 412), BtnCollection (378) and BtnStore (482) get the anchors 0-0.263, 0.263-0.526, 0.526-0.789;
  BtnReady keeps 0.789-1. The Store's FREE tag (`BtnStore/FreeBadge`) stays. No script in the scene references
  BtnMission (only its own Button); LobbyView references `EventBadge`, which stays hidden with its parent.
- Watch Mode, as in SSW (`games/ssw/re/notes/01-port.md`):
  - `avpro-show-poster-frame` (next to `avpro-use-mediaplayer`): the live themes' Watch Mode opens its video paused
    and only shows it on AVPro's FirstFrameReady. Android's MediaPlayer draws no frame while paused unless AVPro's
    poster frame option is on, so the video stayed invisible; the patch turns that option on for every player.
  - `table-overrides.json` drops the `?v=` from LiveThemeGifData's video URLs: with a version, Watch Mode only
    counts a video as downloaded once `url_version.bin` has it, which the game saves only when it's backgrounded
    or quit, so it asked to download again after every restart.
  - `save-versionless-downloads`: without that version the game didn't save the downloaded videos, see SSW.

## Known quirks

- `PlaytimeAttendanceControl.Open` throws a NullReferenceException at load, as in SSLO and SSW (harmless so far).
- After a song's first download, the "Complete 100 %" popup waits for its button, as in the other games.
- The shop's "Drop Rate" button does nothing (its page, the manifest's ProbabilityUrl, is gone), as in SSLO.

## Testing a full song

As in SSLO: a temporary `nop` at 0x142AF6C in `IngameView.Load` (the `cbz` guarding `IsAutoPlay`) makes the game
play by itself. `build-apk.py` applies `patches.json`, so the patch has to be in the file while the APK is built.
