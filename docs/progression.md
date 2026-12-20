# Card progression for the offline game

Goal: cards are earned through gameplay only, in a way that feels rewarding but not trivial.
The game's own tables stay the basis; outside references (other games' drop rates) are only a
secondary anchor. Implemented in `server/src/progression.rs`; all numbers in
`games/<game>/progression.json` (SSGF, SSLO and SSW use the same system with their own tables).
The numbers, tables and patches below are SSOMG's, the game the system was designed on.

## The original economy (from the master data)

Reward item codes (`extra_resource` icons): 201 RP, 202 diamonds, 203–207 a card of grade
C/B/A/S/R, 208–211 normal packs of 1/5/10/30, 212–216 premium packs. Newer tables use item
types 2 = diamonds, 4 = RP.

| Source | Per month (approx., active free player) | Offline |
|---|---|---|
| Daily missions (`mission`, play 1/4/7/20 songs …) | ~4,500 RP + 1 B + 1 A card per day; some S cards, 10,000 RP, 50 diamonds | **Keep, as song-count milestones** |
| Record ladder (`myrecord`, records on 1–25+ songs per month) | up to 420 diamonds, 54,000 RP, normal 10-pack, premium 5/10/30-packs | **Keep, runs once (no monthly reset)** |
| Attendance (`attendance`, `attendance_consecutive`, playtime, comeback) | ~110 diamonds, ~74,000 RP, ~11 A cards, ~18 five-packs | Drop |
| Weekly league (`league_weekly_reward`) | 11–32 diamonds + 3,500–16,500 RP per week | Drop (maybe "songs of the week" later) |
| Star pass free track | 30 diamonds + 16,000 RP per ~29-day season | Drop |
| Collection achievements (200, one-time) | 5,645 diamonds + 2.1 M RP in total | **Keep as is** |
| RP per song | server-side; config has RP_BONUS 165, RP_BONUS_REVISION 15000, easy/normal/hard 18/45/90. Formula lost. | **Keep**, formula to be fitted |
| Tutorial | normal 30-card pack (`tutorialNormalCardPack30`); new players start with 0 cards | **Keep** |

Total ≈ 300,000+ RP, ~700 diamonds, 40+ A/B cards and several packs per month
(~2,000–2,500 RP-equivalent per song at 4–5 songs a day).

Per-song RP data point (SuperStar JYP, different constants): maxed deck, hard,
score 6,373,000 → 1,541 RP. So per-song RP was modest; most income came from missions,
attendance and the record ladder.

Prices: normal packs 5,000/10,000/30,000 RP for 5/10/30 cards; premium packs 50/90/240
diamonds; RP for diamonds 5,000 RP per 10; inventory slot 5 diamonds (200 slots at start);
nickname change 50; special store: theme exchanger, 100% power-up card, R/S card selectors.

## Decisions

- **Start:** 0 cards, the tutorial gives a normal 30-card pack.
- **RP from every song**, from the original constants (the formula itself is lost; a placeholder is used).
- **Missions → song-count milestones** (e.g. every 5 songs: RP + B card; every 20 songs:
  A card + 50 diamonds), amounts from the `mission` table.
- **Record ladder runs once**, cumulative over records set (tier rewards from `myrecord`).
- **Collection achievements unchanged** (one-time diamonds and RP).
- **First clear of a song** gives a card from that song's album/era (the song result has a
  `firstClearReward` field for this).
- **Diamonds stay**, earned only from these one-time milestones. Premium packs can be
  earned directly (record ladder) and stay rare, but collecting R cards must not become
  prohibitively grindy.
- **Packs:** game's own prices; fair odds with guarantees per pack size; dupes are power-up
  and grade-up material. Power-up and grade-up use the game's tables (`card_intensify`,
  `card_balance`, grade-up = two same-member same-grade cards).
- **Pacing:** relaxed. Target roughly the original's play-based income without
  attendance/league/pass. All numbers go in one config file.
- **Drop:** attendance, events, real-money store, ads, star pass, headphones/stamina (hide,
  or keep the balance very high if they can't be hidden).

## Implementation

**Client contract** (from the IL2CPP code):
- Rewards are `RecentProvide {tag, item, quantity, context, providableItemCode}`, which the
  client applies itself.
  - `item` is a PaymentCategory: 10 = free RP, 9 = free diamonds, 0 / 1 = normal / premium
    pack with the cards in `context` (a `List<Card>`).
  - Costs come back as negative provides (power-up returns one `provide`; there is no
    RP-sync invoke).
- Song result (`Game.stageComplete`): the result scene applies `reward` provides by tag:
  `music_play` (RP), `clearReward`, `tutorialNormalCardPack30`, plus bonus tags.
  `firstClearReward {cardID, level, grade}` (card 0 hangs the game) switches the result screen to
  the first-clear reroll flow (`CardRefreshControl.ProcessCardRefresh`): a face-down card with a
  3-second countdown, then `Game.getGotchaCard(gotchaCardObjectID)` delivers a `gotchaCard`
  provide, and `Game.refreshFirstClearCard` rerolls (limit: GameConfig `CARD_REFRESH_MAX_COUNT`,
  missing from our data). Offline the face-down card never reacted to taps, so the server sends
  `firstClearReward: null`. Without it, `ResultScene.SetStateResultReward` opens the `clearReward`
  provides with the normal card popup (`ProvideControl.Open`), which carries the first-clear card.
- `stageComplete` args: playID, score, miss, good, perfect, sPerfect, combo,
  leaderCardObjectID, …
- Stars (song list): the client counts them itself (`IngameScene.WriteResultData`): miss rate =
  miss / (miss + good + perfect + sPerfect) * 100 against MusicData `three/two/oneStarMaxMiss`
  (0 / 5 / 100 for every song). After a restart they come from `getStageStatus` records:
  `easy/normal/hardScoreGrade` = difficulty * 3 + stars - 1, plus `…AllPerfect`. The server
  keeps the best star count per song and difficulty.

**Starter pack:** a new save has 0 cards. After the tutorial
question (played or skipped), the profile picker sends `Game.tutorialStepComplete(1)`; its
reward list is opened by the client (`TutorialAssist.<OpenChangeProfilePopup>b__8_1` →
`ProvideControl.Open`), so the server returns the normal 30-pack there (tag
`tutorialNormalCardPack30`, once per save, `claimed.starterPack`) and you get the pack
opening. The end-of-tutorial dialog "Do you wish to proceed? (Reset Nickname & Cards /
Proceed)" is patched out (`skip-tutorial-proceed-dialog`): its reroll path logs in again
and hangs with our server. A save past the tutorial without cards gets the pack on load.

**Server side:**

| Call | Behavior |
|---|---|
| `Store.buyCardPack(code)` | CardStoreData row (codes 0–2 premium for diamonds, 3–5 normal for RP); pack odds and guarantees from the config; returns [pack provide, negative cost provide] |
| `CardInventory.intensify` | Wire order (the wrapper's object[], not its signature): target, materials (a JSON string), probRate, priceRate. Returns one CardIntensifyResult per material (0 success, 1 failed; a wrong order gave an empty list and crashed the result popup). The client removes one material per result and deducts the RP itself, ignoring `provide`. Per material: success chance from CardIntensifyData[level code of target][material grade+level]; +1 level per success (max 5, R max 50); materials consumed; stats re-rolled from CardBalanceData. Price: each material's `<column>Price` from the target's starting row, with a price rate other than 1 read as a percentage discount, truncated (`InventoryControl.Intensify_Step_2`). Missing, locked or equipped materials and too little RP are refused before anything changes |
| `CardInventory.upgrade` | Wire order: request, target, priceRate. Grade-up: same member, grade (CardGradeBonusValue) and level, material neither equipped nor locked (client `InventoryControl.HasUpgradeCard`) → the request card is upgraded in place: same objectID (the client looks it up after the reply; replacing it hung the game) and same card ID (the client never reloads a card's picture and theme, so a new one would only appear after a restart), next grade, level 1; only the material is used up. Price: the power-up price of the material on the request card, as for power-up. Refusals of either call answer with a negative ResponseCode (-7000 no card, -7001 equipped, -7009 other member, -7016 locked, -6004 too little RP, else -1000), so the client shows its error and changes nothing; an OK with a placeholder result failed silently |
| `CardInventory.sell / sells` | CardSellData price per grade as RP; locked cards are skipped |
| `lock / multiLock / equip / unequip / multi…` | Card flags. A deck holds one card per artist (one member in one album, `InventoryControl.GetEquippedCard(artistCode)`); swapping sends only the new card, so equipping unequips the card of the same artist. Saves from before that fix are cleaned up on load, keeping the newest card per artist |
| `CardBook.getList / regist / getReward` | Best grade per card ID; collection achievements pay out once. `cardRewardCode` / `themeRewardCode` are the next quest to claim on each track (the lowest unclaimed code, -1 when all are claimed): the client shows the row with that code, and one it can't find marks the whole track as completed. `themePointList` (also the reply to `regist`): one entry per complete theme, i.e. every member of the theme has a card of it (normal or prism) in the card book; the theme's grade is its members' lowest best grade, and it earns every grade up to that one (CollectionPointData: C 3, B 5, A 7, S 10, R 15, so up to 40). The help text asks for full sets; the client only adds the entries up, and an album/theme pair that doesn't exist in CardData crashes it. `totalBuff` stays 0 (nothing in the client raises it) |
| `Game.stageComplete` | RP (placeholder formula), first-clear card per song and difficulty (from the song's group) plus `firstClear.rhythmPoint` RP, song-count milestones, record ladder. The RP matters: the result screen stayed blank when a song's rewards were only card packs |

**Data details:**
- Level codes: C1..S5 = 0..19, R1.. = 20.. (rows of CardBalanceData / CardIntensifyData;
  material columns "C1".."R100").
- Pack pool: all non-material cards, equal weight, except albums the game no longer shows (GroupData display window over: SSGF's event album 1999, SSW's placeholder album 9999); their cards aren't in the card book, so no reward hands them out. The grade is rolled separately.
- Save version 2 (version-1 saves, with everything unlocked, are moved to `*.v1.json` and replaced).

**Simulated pace** (100 songs on normal, ~500k score):
- ~206k RP (~2,050 per song; original ~2,000–2,500), i.e. ~41 normal 5-packs.
- 670 diamonds, i.e. 2 premium 30-packs.
- 100 first-clear cards, plus 20 B / 5 A / 2 S milestone cards.
- R cards: ~3–4 within the first 25 songs (ladder), then ~1.7 per premium 30-pack plus
  grade-ups.

`tools/save.py` (server `GET/PUT /save/full`) backs up, edits or restores the save on a phone.

**Open:**
- Fit the RP formula to real result screens.
- Card selectors and the special store are not wired up.

## Live themes

Live themes (`LiveThemeData`) are card sets with their own artwork, moving photos and voices
(`LiveThemeCardData`, `LiveThemeGifData`, `LiveThemeSoundData`). Originally they were sold or given out in
events; offline they are earned by playing, configured in `progression.json` → `liveThemes`:
- A song counts once it has `minStars` (3: no miss) on `minDifficulty` or higher (1: Normal or Hard);
  `minScore` can add a score requirement.
- Each entry in `unlocks` grants one theme, once, by one of two rules:
  - `{"theme", "albums"}`: the theme unlocks once `albums` albums are complete, i.e. every song on them
    counts.
  - `{"theme", "groups", "songs"}`: the theme unlocks once `songs` songs from the given `MusicData.groupData`
    groups count (`passed_group_songs`). A group is an album in SSOMG and SSGF and an artist in SSW.
- The server checks the unlocks after every song and at login. A theme comes as provides 57/58/59
  (its cards, moving photos and voices, each switched on). The result screen ignores these provides; the
  client reads `LiveThemeBook.getList` at login, so a new theme shows up after the next start.
- `LiveThemeBook.setLeader` (main theme), `equipCard` and `equipBackground` are stored in the save.

SSOMG's three themes were sold as real-money packages (`RecommendStoreData`, e.g. "Homebody Edition").
Each belongs to one album (`LiveThemeData.groupID`), so it unlocks once that album is complete
(`groups` + `songs` = the album's song count):

| Theme | Album | Songs | Cards |
|---|---|---|---|
| 0 Fresher Edition | PINK OCEAN (3001) | 8 | 7, with voices and moving photos |
| 1 Homebody Edition | Real Love (15001) | 18 | 6, with voices and moving photos |
| 2 Summer Dance Edition | Golden Hourglass (16001) | 11 | 6, moving photos only (no voices in the data) |

The other games' rules: SSGF and SSW in their `01-port.md`. SSLO has no live themes of its own: its tables only
hold a leftover copy of SSOMG's Fresher Edition (with OH MY GIRL's members), so they are emptied.

## Store without real money

`games/ssomg/table-overrides.json` empties the real-money and ad tables (`RecommendStoreData`,
`DiamondStoreData`, `WeeklyStoreData`, `PopupStoreData`, `StarPassStoreData`,
`AdStoreData`, `HeadphoneStoreData`) and the store home banners, and removes every store tab
of those kinds plus the store home (tab 0, whose banners were all real-money offers).

**Crash fix for missing tab types** (libil2cpp patches):
- `StoreMenuControl.Open` builds a static `Dictionary<short,short>` store type → code of the
  first unlocked tab (rows with `unLock` false are skipped entirely).
- `StoreAssist.Start(type, code = -1)` looked the type up with `get_Item`, which throws
  `KeyNotFoundException` when no tab of that type exists. The game opens types 0 (lobby),
  1, 2, 5 and 16 from elsewhere, e.g. "not enough diamonds". Patch
  `store-missing-tab-no-crash` calls `TryGetValue` instead (code 0 when missing).
- `StorePopup.SetState(short code)` and `SetState(TYPE)` already fall back to the first tab
  of type 0 when the code or type is missing. Patches `store-fallback-card-packs-*` change
  that fallback to type 3, so any missing tab opens the card packs.

**Play time event and buffs:**
- The daily play time rewards (5–60 minutes per day, reset at midnight KST) are hidden via
  `AttendanceManagementData` row 2 (`playtimeAttendanceCode` → null). The play time is
  counted on the phone, so a non-daily variant isn't possible without patching the timer.
- The lobby's buff button is hidden by the patch `hide-buff-button` (buff tickets and
  events don't exist offline).
- The left lobby menu (Mission and Event: missions, post box events and event banners are
  empty offline; song-count milestones on the server replace the missions) is hidden by
  `hide-left-menu` + `hide-left-menu-arrow`: LobbyView.InitMenus always starts it closed and
  deactivates its arrow button. The Message button in the top bar is hidden by
  `hide-message-button`.

**Other tabs and owned items:**
- Removed tabs: burning tickets (4004) and level transfer tickets (4005), which were event items
  that can't be bought; My Store (6000; it polled `getMyStoreInfo` forever); inventory
  expansion (9000; the inventory size is 9999 from `games/ssomg/progression.json`, applied to every
  save on load); the pop-up shop (10000; its fixed button is hidden by
  `hide-popup-shop-button`).
- Lobby wallpapers (330) and artist packs (13) are all owned: `getMyLobbyBgList` and
  `getMyArtistPack` list everything. The store's wallpaper and artist pack tabs double as the
  inventory: Apply/Remove there, stored in `equipedLobbyBgList` and `artistPack`.
- An equipped artist pack whose files aren't all cached made the startup hang (step 23 tries a
  download it can't confirm); `no-artist-pack-download-at-login` skips that.
- Table versions go up whenever the overridden content changes (`games/<game>/table-versions.json`), so
  installed games download the changed tables again.
- The lobby news banners are our own (`Promotion.getNewsData`, drawn by `tools/news_banner.py`): "SUPER STAR
  Forever" with the game's logo opens the project's repository in the phone's browser, "Back up your save" the
  server's save page.

Kept: card packs (2000/2001), RP exchange (3001), lobby wallpapers, artist packs.
