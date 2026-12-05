# Note judgment (Good, Perfect, S-Perfect)

The games judge a tap in two different ways. SSOMG and SSLO judge by timing alone, with windows from the
game config. SSGF and SSW have their windows built into the code, and an S-Perfect there also needs the
touch close to the lane's centre. A touch delay that touch sync would correct therefore costs far more in
the timing-only games.

## Shared: the rate

`IngameView.GetRate` (and `GetRateLong`, `GetRateLongEnd` for long notes) turns the timing error into a rate:

```
rate = 1 - |tap time - note time| / window
```

`window` is `SEC_JUDGEMENT_FRONT` for early taps and `SEC_JUDGEMENT_REAR` for late ones (both the same in every
game). A perfectly timed tap has rate 1, a tap at the window's edge rate 0.
`IngameView.CheckJudgementByTiming(rate)` then finds the highest threshold in the static
`RATE_JUDGEMENTS` array that the rate reaches; no threshold reached means no hit (Miss once the note passes).

## SSOMG and SSLO: timing only, from the config

`IngameView.ApplyJudgeTimming` (called from `IngameView.Load`) reads GameConfigData:

| Code | Name | Value | Meaning |
|---|---|---|---|
| 15005 | `SEC_JUDGEMENT_DEFAULT` | 0.2 | Window: 200 ms early or late |
| 15006, 15007 | `SEC_JUDGEMENT_LONG_DEFAULT`, `_LONGEND_DEFAULT` | 0.2 | The same for long notes |
| 15008 | `RATE_JUDGEMENT_GOOD` | 0.0001 | Good: within 200 ms |
| 15009 | `RATE_JUDGEMENT_PERFECT` | 0.45 | Perfect: within 110 ms |
| 15010 | `RATE_JUDGEMENT_SPERFECT` | 0.65 | S-Perfect: within 70 ms |

`CheckJudgementByTiming` returns the threshold's index directly (1 Good, 2 Perfect, 3 S-Perfect).
Where the tap lands doesn't matter. SSOMG: `CheckJudgementByTiming` @ 0x1A5A548, `ApplyJudgeTimming` @ 0x1A5CF18.

These values are in the tables, so a table override could change them; we keep the original ones.

## SSGF and SSW: timing plus position, built in

The static constructor of `IngameView` sets the window to 0.3 s (`SEC_JUDGEMENT_FRONT/REAR`) and
`RATE_JUDGEMENTS` to two thresholds, 0.00001 and 0.5; GameConfigData has no judgment codes.
`CheckJudgementByTiming` returns the index + 1:

| Result | Condition |
|---|---|
| Good | within 300 ms |
| Perfect | within 150 ms |
| S-Perfect | Perfect, and `CheckJudgementByPosition` is true: the touch is less than 31.8 units from the lane's position |

`UpdateNoteJudgement` turns a Perfect into an S-Perfect (and sets the rate to 1) when the position check passes.
SSW: `CheckJudgementByTiming` @ 0x20BDC80, `CheckJudgementByPosition` @ 0x20BDD78 (tolerance at 0x281F4D0),
`UpdateNoteJudgement` @ 0x20C535C, `IngameView..cctor` @ 0x20C85A8. SSGF: `CheckJudgementByPosition` @ 0x136B138
(tolerance at 0x750AF4), `..cctor` @ 0x13747D0.

## In practice

S-Perfect needs 70 ms timing in SSOMG and SSLO but only 150 ms (plus aim) in SSGF and SSW. A constant touch
delay of 40–50 ms goes unnoticed in SSGF and SSW but turns most S-Perfects into Perfects in SSOMG and SSLO;
the game's touch sync fixes it.
