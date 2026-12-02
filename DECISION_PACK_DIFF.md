# Decision-pack diff: main-equivalent vs pack (audit 2026-12-02, hc4-3 candidates)

Generated 2026-12-02T08:39:53+00:00 by `scripts/decision_pack_diff.py`. Sample: 150 ASX names (sha1-sorted, of 543 eligible; 3 splice_suspect, 110 funds and 180 off-universe (ETFs etc.) skipped), 150 replayed, bars 2021-08-16 .. 2026-12-01 (median 1298 bars/name). Book caps at live slot pressure: 5 open / 1 per sector (share 0.0877). Runtime 520s with 4 workers (engine calls main 34230, pack 34230).

Arms: MAIN = every audit flag False (`INDICATOR_TV_SEED`, `VIVEK_BREAK_FRESH_PIVOT`, `VIVEK_HTF_COMPLETED_BINS`, `VIVEK_BOT_INTRABAR_MARKS`, `VIVEK_FORMING_UNTIL_BAR_FINAL`, `VIVEK_BOT_HOLIDAY_GATE`); PACK = all True. Same bars, same engine, flags set per spawned process.

Caveats: ASX only (the one multi-year corpus committed); the archive is survivor-biased (names delisted before it began are absent) and split/dividend ADJUSTED, so old prices are not the prints traded; one daily observation per bar, so the bar-final clock (B2) and the holiday gate (B4) cannot show here; the replay fills at the next open.

## 1. Signals (replay phase 1: armed A/A+ plans on every candidate bar)

| | main | pack | delta |
|---|---:|---:|---:|
| signal bars (A/A+, >=1 armed plan) | 17141 | 10707 | -6434 |
| armed plans | 22586 | 11654 | -10932 |
| cell 1W reclaim | 2298 | 592 | -1706 |
| cell 1W break | 144 | 10 | -134 |
| cell 3D reclaim | 2201 | 970 | -1231 |
| cell 1D break | 638 | 126 | -512 |
| cell other | 17305 | 9956 | -7349 |
| trigger break | 1275 | 218 | -1057 |
| trigger reclaim | 7173 | 4245 | -2928 |
| trigger retest | 14138 | 7191 | -6947 |

Matched by symbol + bar + timeframe: 11227 plans removed, 295 added, 11359 in both (549 with a moved entry, 1439 with only the stop/TP1 moved, 161 with a different trigger).
By timeframe/trigger: added 1D break 4, added 1D reclaim 28, added 1D retest 62, added 1W reclaim 3, added 1W retest 9, added 3D break 11, added 3D reclaim 56, added 3D retest 122, removed 1D break 516, removed 1D reclaim 19, removed 1D retest 40, removed 1W break 134, removed 1W reclaim 1718, removed 1W retest 4132, removed 3D break 419, removed 3D reclaim 1432, removed 3D retest 2817.

## 2. Trades (run_book, the decision replay's OHLC stop-first book)

| | main | pack | delta |
|---|---:|---:|---:|
| trades taken | 135 | 115 | -20 |
| win rate | 50.4% | 43.5% | -6.9 pp |
| mean realized_r | -0.044 | -0.148 | -0.104 |
| mean realized_r_house | -0.000 | -0.098 | -0.097 |
| total R | -5.92 | -16.99 | -11.07 |
| exits: stop | 20 | 18 | -2 |
| exits: time | 87 | 76 | -11 |
| exits: trail | 20 | 12 | -8 |
| exits: target | 3 | 3 | +0 |
| exits: eod | 5 | 6 | +1 |
| avg hold (calendar days) | 47.6 | 54.6 | +7.0 |

## 3. The live mark model (pack arm's taken trades, re-simulated)

Same fills (next open). Close-only = `_mark` on each daily close (main's live model at DAILY resolution; live runs hourly, so this approximates it). Intrabar = `_mark_intrabar` on each day's new extremes (`ohlc_seen`, fill bar counted as seen), then the close mark. Live time stop (pre-TP1, held > 28 calendar days, at the close); end of data closes at the last close.

| | replay OHLC | close-only daily | intrabar daily |
|---|---:|---:|---:|
| trades | 115 | 115 | 115 |
| exits: stop | 18 | 15 | 18 |
| exits: time | 76 | 80 | 76 |
| exits: trail | 12 | 10 | 12 |
| exits: target | 3 | 4 | 3 |
| exits: eod | 6 | 6 | 6 |
| win rate | 43.5% | 44.4% | 43.5% |
| mean R | -0.148 | -0.097 | -0.098 |
| mean R, replay house stop fill | -0.098 | - | - |
| total R | -16.99 | -11.19 | -11.22 |
| avg hold | 54.6 | 61.6 | 54.6 |

Intrabar events: gap_stop 5, stop 25, target 25 (gap_stop = the open gapped through the stop; stop = a new low at/through it).

## 4. Indicator seeding (INDICATOR_TV_SEED), old vs new

Warm-up = bars N..N+50 from each series start (N = the period); mature = bars >= 300. Relative = |new-old| / |new|.

| indicator | window | n | max abs | p99 abs | max rel | p99 rel |
|---|---|---:|---:|---:|---:|---:|
| ATR14 | warmup | 7650 | 0.838 | 0.123 | 70.3% | 32.4% |
| ATR14 | mature | 141496 | 5.23e-10 | 2.71e-12 | 0.0% | 0.0% |
| RSI14 | warmup | 7599 | 40.8 | 25.5 | 162.1% | 62.3% |
| RSI14 | mature | 141496 | 9.95e-08 | 6.18e-09 | 0.0% | 0.0% |
| EMA20 | warmup | 7650 | 1.31 | 0.292 | 9.1% | 2.9% |
| EMA20 | mature | 141496 | 8.88e-13 | 3.51e-15 | 0.0% | 0.0% |

Last-bar plan distances (|level - entry| on the daily and weekly plans, only INDICATOR_TV_SEED toggled, n = names with both plans): max relative change 1D stop 2.85e-08, 1D tp1 0.00e+00, 1D tp2 0.00e+00, 1D tp3 0.00e+00, 1W stop 6.04e-03, 1W tp1 1.51e-10, 1W tp2 2.95e-04, 1W tp3 6.04e-03; largest 1W stop.

## 5. Bar-final clock (B2) and holiday gate (B4)

Not measurable in a daily-bar replay: every bar here is complete and there are no bars on closed days. Sample bar dates on MARKET_HOLIDAYS: 0 (of 7123 sample bars inside the table's coverage 2026-09-01 .. 2027-12-31; its first ASX closure is 2026-12-25, after the archive ends). Sanity over every year: 0 sample bars dated 25 Dec, 26 Dec or 1 Jan. Live, B2 stops a 16:00-16:40 Sydney scan reading the pre-auction print as final (the 16:10 hourly ASX job); B4 stops fills, marks, stops and time stops at the prior close on a holiday (next listed: 2026-12-25, 2026-12-28, 2027-01-01).

## What this says

- Signals: the pack removes 11227 and adds 295 armed plans (net -10932 of 22586) and moves the entry of 549; this run does not split the change by flag.
- Book: 135 -> 115 trades, mean R -0.044 -> -0.148 (house -0.000 -> -0.098), total R -5.92 -> -16.99; one ASX sample, no significance test or noise band, so this is not a verdict.
- Live marks, same trades: stop exits 15 close-only vs 18 intrabar, mean R -0.097 vs -0.098 (replay OHLC -0.148 worst print, -0.098 house fill). The gap is how far the close-only paper book can read from a resting-stop simulation, at daily resolution.
- Seeding: warm-up ATR differs by up to 70.3% (RSI 162.1%); from bar 300 the largest relative difference is 1.6e-09 (ATR), and the engine needs >= 220 bars, so its plans read the mature window.
- B2/B4 cannot show in daily bars; they change what a live scan sees between 16:00 and the bar-final time, and on exchange holidays.
