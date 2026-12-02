# Decision-pack ablation: hc4-3 sign-off (audit 2026-12-02 pack)

Written 2026-12-02. Two reports follow in full, both from `scripts/decision_pack_diff.py`:
- **ASX:** every live-universe name (541 replayed), committed archive 2021-08 to 2026-12, run locally.
- **NASDAQ:** 286 live-universe names over 5 years, run in CI (`decision_pack_diff.yml`, run 46938169152), since Yahoo is unreachable from a cloud session.

A third run in CI (300 ASX names from the same archive) is a subsample of the ASX report, not independent data; it is quoted only where it disagrees.

## The rows (live intrabar ruler on rows 1-4; fill bar `whole_bar`)

Row 0 is today's main, kept for reference only. It differs from Row 1 in both the ruler (close-only) and the indicator seeding, so it is not an ablation step.

| | Row 0 legacy | Row 1 baseline | Row 2 +fresh pivot | Row 3 +HTF completed | Row 4 full pack |
|---|---:|---:|---:|---:|---:|
| **ASX** armed plans | 82,807 | 82,806 | 79,053 | 47,202 | 43,935 |
| ASX trades | 444 | 465 | 442 | 365 | 385 |
| ASX win rate | 46.6% | 49.5% | 48.9% | 50.4% | 50.4% |
| ASX avg R / trade | -0.031 | +0.002 | +0.020 | +0.059 | +0.032 |
| ASX total R | -13.75 | +1.04 | +8.68 | +21.70 | +12.29 |
| ASX max drawdown (R) | 38.70 | 29.99 | 28.81 | 20.01 | 23.90 |
| ASX vs Row 1 (rough 90% band) | -0.033 [-0.123, +0.060] | - | +0.017 [-0.070, +0.106] | +0.057 [-0.037, +0.160] | +0.030 [-0.064, +0.127] |
| **NASDAQ** armed plans | 48,196 | 48,199 | 46,547 | 26,548 | 25,077 |
| NASDAQ trades | 246 | 270 | 270 | 263 | 268 |
| NASDAQ win rate | 53.2% | 53.0% | 51.8% | 50.2% | 51.1% |
| NASDAQ avg R / trade | +0.120 | +0.108 | +0.109 | +0.038 | +0.032 |
| NASDAQ total R | +29.58 | +29.15 | +29.49 | +9.88 | +8.51 |
| NASDAQ max drawdown (R) | 15.07 | 15.88 | 16.04 | 18.44 | 16.03 |
| NASDAQ vs Row 1 (rough 90% band) | +0.012 [-0.125, +0.151] | - | +0.001 [-0.141, +0.136] | -0.070 [-0.208, +0.055] | -0.076 [-0.203, +0.051] |
| **Pooled** trades | 690 | 735 | 712 | 628 | 653 |
| Pooled avg R / trade | +0.023 | +0.041 | +0.054 | +0.050 | +0.032 |
| Pooled total R | +15.83 | +30.19 | +38.17 | +31.58 | +20.80 |

The pooled rows are trade-weighted sums of the two markets' rows. They have no drawdown figure, because the two books never shared slots.

## Two ways to read every R: open marks in, and closed trades only

Added 2 Dec 2026 after review. The tables above count a trade still open on the last bar at its last close. That R is a mark, not an exit, and those marks carry most of the positive total. The same books with those trades left out:

| | Row 0 legacy | Row 1 baseline | Row 2 +fresh pivot | Row 3 +HTF completed | Row 4 full pack |
|---|---:|---:|---:|---:|---:|
| **ASX (541 names, local)** marks in: trades / avg R / total R | 444 / -0.031 / -13.75 | 465 / +0.002 / +1.04 | 442 / +0.020 / +8.68 | 365 / +0.059 / +21.70 | 385 / +0.032 / +12.29 |
| still open at the end of data (total R of the marks) | 25 (+20.00) | 25 (+26.63) | 25 (+29.59) | 18 (+32.32) | 18 (+27.50) |
| **closed trades only**: trades / avg R / total R | 419 / -0.081 / -33.75 | 440 / -0.058 / -25.59 | 417 / -0.050 / -20.91 | 347 / -0.031 / -10.62 | 367 / -0.041 / -15.21 |
| **NASDAQ (286 names, CI run 46938169152)** marks in: trades / avg R / total R | 246 / +0.120 / +29.58 | 270 / +0.108 / +29.15 | 270 / +0.109 / +29.49 | 263 / +0.038 / +9.88 | 268 / +0.032 / +8.51 |
| still open at the end of data (total R of the marks) | 12 (+35.86) | 13 (+32.68) | 13 (+33.27) | 12 (+15.92) | 10 (+11.62) |
| **closed trades only**: trades / avg R / total R | 234 / -0.027 / -6.28 | 257 / -0.014 / -3.53 | 257 / -0.015 / -3.78 | 251 / -0.024 / -6.04 | 258 / -0.012 / -3.11 |
| **Pooled** marks in: trades / avg R / total R | 690 / +0.023 / +15.83 | 735 / +0.041 / +30.19 | 712 / +0.054 / +38.17 | 628 / +0.050 / +31.58 | 653 / +0.032 / +20.80 |
| still open at the end of data (total R of the marks) | 37 (+55.86) | 38 (+59.31) | 38 (+62.86) | 30 (+48.24) | 28 (+39.12) |
| **closed trades only**: trades / avg R / total R | 653 / -0.061 / -40.03 | 697 / -0.042 / -29.12 | 674 / -0.037 / -24.69 | 598 / -0.028 / -16.66 | 625 / -0.029 / -18.32 |

How to read it:
- **Row 1 (the locked hc4-3 config) is slightly negative on closed trades in both markets**: ASX -0.058R a trade over 440, NASDAQ -0.014R over 257, pooled -0.042R over 697. The pooled +0.041R headline is carried by 38 open marks worth +59.31R.
- The closed-only figure leans the other way: winners that are still running are left out while every stopped loser is counted. The honest reading is that the realized record sits between the two, and neither supports a claim of edge.
- Closed-only figures here are derived from the report rows (total R minus the open marks' R, trades minus open trades), so they carry the rows' 2-decimal rounding. From this commit the tool prints the closed-only line itself, with its own win rate in the raw JSON.
- Against Row 1, the ASX differences keep their sign on closed trades but shrink (Row 2 +0.008R, Row 3 +0.027R, Row 4 +0.017R). On NASDAQ the completed-HTF penalty nearly disappears (Row 3 -0.010R, Row 4 +0.002R against -0.070R and -0.076R with marks in): it came from open marks, not exits. Both flags stay OFF either way.

### The CI run on the locked config (`ccd2326`, run 46958864930)

Finished 2 Dec 2026 ~21:00 UTC, both jobs green. ASX is the workflow's 300-name subsample of the same archive (not independent of the 541-name report); NASDAQ is the same 286-name sample as above, re-fetched.

| | Row 0 legacy | Row 1 baseline | Row 2 +fresh pivot | Row 3 +HTF completed | Row 4 full pack |
|---|---:|---:|---:|---:|---:|
| **ASX (300 names)** marks in: trades / avg R / total R | 195 / +0.014 / +2.77 | 233 / +0.031 / +7.18 | 201 / +0.083 / +16.59 | 179 / +0.026 / +4.71 | 160 / +0.046 / +7.30 |
| still open at the end of data (total R of the marks) | 11 (+12.23) | 9 (+10.75) | 10 (+13.89) | 10 (+17.30) | 9 (+17.79) |
| **closed trades only**: trades / avg R / total R | 184 / -0.051 / -9.46 | 224 / -0.016 / -3.57 | 191 / +0.014 / +2.70 | 169 / -0.074 / -12.59 | 151 / -0.069 / -10.49 |
| **NASDAQ (286 names)** marks in: trades / avg R / total R | 246 / +0.120 / +29.53 | 270 / +0.108 / +29.08 | 270 / +0.109 / +29.47 | 264 / +0.034 / +8.86 | 268 / +0.032 / +8.49 |
| still open at the end of data (total R of the marks) | 12 (+35.86) | 13 (+32.61) | 13 (+33.26) | 12 (+15.96) | 10 (+11.65) |
| **closed trades only**: trades / avg R / total R | 234 / -0.027 / -6.33 | 257 / -0.014 / -3.53 | 257 / -0.015 / -3.79 | 252 / -0.028 / -7.10 | 258 / -0.012 / -3.16 |
| **Pooled** marks in: trades / avg R / total R | 441 / +0.073 / +32.30 | 503 / +0.072 / +36.26 | 471 / +0.098 / +46.06 | 443 / +0.031 / +13.57 | 428 / +0.037 / +15.79 |
| still open at the end of data (total R of the marks) | 23 (+48.09) | 22 (+43.36) | 23 (+47.15) | 22 (+33.26) | 19 (+29.44) |
| **closed trades only**: trades / avg R / total R | 418 / -0.038 / -15.79 | 481 / -0.015 / -7.10 | 448 / -0.002 / -1.09 | 421 / -0.047 / -19.69 | 409 / -0.033 / -13.65 |

NASDAQ rows 0, 1, 2 and 4 match the earlier run to within 0.07R of total (a re-fetch moves a few bars); Row 3 took one more trade and reads 1.02R lower. The ASX subsample reads better than the full universe on Row 1 (+0.031R against +0.002R with marks in; -0.016R against -0.058R closed only), which is why the full-universe run is the one quoted.

## What it says

1. **No signal rule shows an edge.** Every difference against Row 1, in either market, sits inside a rough 90% band that spans zero.
   - Completed HTF bins (Row 3) is the largest effect, and its sign **flips between markets**: +0.057R on ASX, -0.070R on NASDAQ.
   - Fresh pivot (Row 2) is +0.017R on ASX and +0.001R on NASDAQ. On the 300-name ASX subsample it read +0.052R, with HTF at -0.004R.
   - The full pack (Row 4) is not better than Row 1 when the two markets are pooled (+0.032 vs +0.041R).
2. **HTF completed bins removes 43-45% of armed plans** (ASX 43%, NASDAQ 45%), and arms each 1W/3D trigger on its completion day only.
3. **The ruler is not what moved the old -0.04R vs -0.15R gap.** That comparison used the replay's own OHLC book in both arms (see the correction in each report). Here the same trades are managed under each ruler (section 4 of each report):
   - On ASX, the live intrabar ruler gives -0.010R, close-only -0.039R and the replay's worst-print OHLC -0.052R.
   - On NASDAQ: +0.108R, +0.104R and +0.068R in the same order.
   - So the honest intrabar ruler (gaps at the open, stop moves from bar+1) is no harsher than close-only marking. It mainly turns slow time-stop bleeds into earlier stops and trails.
4. **Entry bar: `whole_bar` and `post_fill` give identical results in both markets.** This is a property of the sample, not a bug. Replay fills are at the next open, the median stop is 14% below the fill (2.5% at the narrowest), and no fill-day low came within 2% of its stop. The rule only matters on narrow-stop live fills.
5. **Bar-final clock, holiday gate and early closes cannot act on completed daily bars.** They are correctness fixes for the live scan and bot clock. Seeding changes warm-up bars only, and differs by less than 1e-9 from bar 300.

**hc4-3 config: LOCKED by the owner, Wed 2 Dec 2026** (set as the defaults in `scanner/config.py` on this branch; live only when this PR merges at the hc4-3 cycle boundary).
- **ON (correctness; no edge needed):** `VIVEK_BOT_INTRABAR_MARKS` (fill bar `whole_bar`), `INDICATOR_TV_SEED` (engine and chart agree), `VIVEK_FORMING_UNTIL_BAR_FINAL` with the ASX/US early-close calendar, and `VIVEK_BOT_HOLIDAY_GATE` with the flat holiday carry. This is Row 1 above.
- **OFF:** `VIVEK_BREAK_FRESH_PIVOT` and `VIVEK_HTF_COMPLETED_BINS`. Neither shows an edge; HTF changes sign by market and cuts the 1W/3D signal flow by over 40%. Both flags stay wired, tested both ways and documented here, so a future research pass (or an hc4-3 shadow line) can turn them on without new code.

---

## Decision-pack ablation, ASX: the four-row test of the 2026-12-02 pack (hc4-3 candidates)

Generated 2026-12-02T19:16:10+00:00 by `scripts/decision_pack_diff.py`. Sample: 543 ASX names from the committed archive (sha1-sorted, of 543 eligible live-universe names; 3 splice_suspect, 110 funds and 180 off-universe (ETFs etc.) skipped); 541 replayed, bars 2021-08-16 .. 2026-12-01 (median 1296 bars/name). Book caps at live slot pressure: 19 open / 2 per sector (share 0.3174). Runtime 3549s with 4 workers.

Caveats: split/dividend ADJUSTED daily bars, and a SURVIVOR-BIASED sample (names delisted before the data began are absent); every fill is the replay's, at the NEXT OPEN after the signal bar; one observation per day, so the live bot's hourly marks are approximated by the daily bar. Bootstrap bands resample trades (2000 draws, seed 20261202); the difference band resamples each row on its own (paired by nothing), so it is a ROUGH band, wider than a paired one. None of this is a verdict.

**Correction to the first diff report.** Its trades section ran the replay's own OHLC stop-first book (`vivek_parity._mark_bar`) in BOTH arms: `VIVEK_BOT_INTRABAR_MARKS` changes only the LIVE bot, so the close-only vs intrabar difference was not in that row. Here the yardstick is explicit and the same across rows 1-4: the book's exits come from the live bot's own functions at daily resolution (Row 0: `vivek_journal._mark` on each close; rows 1-4: `init_ohlc_seen`, `_mark_intrabar` on each bar, then the close mark against `bar_start_stop`), the live 28-calendar-day pre-TP1 time stop at the close, and run_book's cooldown / one-per-company / sector / slot rules. The replay's OHLC model is kept as a reference table.

Rows: 0 = every audit flag off (today's main; reference only: it differs from Row 1 in BOTH the ruler and the indicator seeding, so it is confounded by design); 1 = honest baseline (INTRABAR + TV_SEED); 2 = 1 + FRESH_PIVOT; 3 = 1 + HTF_BINS; 4 = 1 + both. Rows 1-4 also hold VIVEK_FORMING_UNTIL_BAR_FINAL and VIVEK_BOT_HOLIDAY_GATE on; neither can act on completed daily bars (no forming bar, no bar on a closed day), so they move nothing here.

### 1. The ablation, live ruler (fill bar: `whole_bar`)

| | Row 0 | Row 1 | Row 2 | Row 3 | Row 4 |
|---|---:|---:|---:|---:|---:|
| flags on | none | TV_SEED INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT INTRABAR FORMING HOLIDAY | TV_SEED HTF_BINS INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT HTF_BINS INTRABAR FORMING HOLIDAY |
| ruler | close_only | intrabar | intrabar | intrabar | intrabar |
| armed signal bars (A/A+, >=1 armed plan) | 64700 | 64701 | 63251 | 42818 | 40626 |
| armed plans | 82807 | 82806 | 79053 | 47202 | 43935 |
| trades | 444 | 465 | 442 | 365 | 385 |
| win rate | 46.6% | 49.5% | 48.9% | 50.4% | 50.4% |
| avg R / trade | -0.031 | +0.002 | +0.020 | +0.059 | +0.032 |
| bootstrap 90% band of avg R | [-0.098, +0.034] | [-0.059, +0.061] | [-0.045, +0.080] | [-0.018, +0.140] | [-0.040, +0.105] |
| total R | -13.75 | +1.04 | +8.68 | +21.70 | +12.29 |
| max drawdown (R) | 38.70 | 29.99 | 28.81 | 20.01 | 23.90 |
| avg hold (calendar days) | 57.2 | 54.5 | 57.3 | 66.2 | 61.5 |
| exits: eod | 17 | 14 | 13 | 7 | 8 |
| exits: stop | 56 | 65 | 59 | 54 | 59 |
| exits: target | 18 | 16 | 17 | 17 | 15 |
| exits: time | 324 | 326 | 309 | 250 | 263 |
| exits: trail | 29 | 44 | 44 | 37 | 40 |
| still open at the end of data (marked, not realized; total R) | 25 (+20.00) | 25 (+26.63) | 25 (+29.59) | 18 (+32.32) | 18 (+27.50) |
| avg R minus Row 1 | -0.033 | - | +0.017 | +0.057 | +0.030 |
| rough 90% band of that difference | [-0.123, +0.060] | - | [-0.070, +0.106] | [-0.037, +0.160] | [-0.064, +0.127] |

End of data: a trade still open on the last bar is closed at the last close (`vivek_backtest._force_close`), so its R is a MARK, not a realized exit, and it is counted in the win rate, avg R, total R and drawdown above. `_force_close` labels a runner already past TP1 `trail` (`target` after TP3), so `exits: eod` counts only the pre-TP1 ones; the 'still open at the end of data' line counts them all. (The decision replay writes these as OPEN rows.)

Reading: Row 2 - Row 1 is the fresh-pivot rule alone, Row 3 - Row 1 the completed-HTF-bins rule alone, Row 4 - Row 1 both; every one of rows 1-4 is measured with the same live intrabar ruler, so the ruler cannot explain a difference between them.

#### Reference: the replay's own OHLC book on the same rows

`run_book` with no hook: `_mark_bar` stop-first on the whole bar, a stop filling at the bar's worst print (a long's LOW; the house line re-prices it at the stop, or the open on a gap).

| | Row 0 | Row 1 | Row 2 | Row 3 | Row 4 |
|---|---:|---:|---:|---:|---:|
| flags on | none | TV_SEED INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT INTRABAR FORMING HOLIDAY | TV_SEED HTF_BINS INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT HTF_BINS INTRABAR FORMING HOLIDAY |
| ruler | replay OHLC | replay OHLC | replay OHLC | replay OHLC | replay OHLC |
| trades | 471 | 472 | 440 | 365 | 385 |
| win rate | 46.3% | 46.4% | 46.8% | 49.0% | 49.9% |
| avg R / trade | -0.053 | -0.052 | -0.030 | +0.010 | -0.019 |
| bootstrap 90% band of avg R | [-0.116, +0.011] | [-0.114, +0.008] | [-0.095, +0.033] | [-0.069, +0.090] | [-0.093, +0.056] |
| avg R, house stop fill | -0.013 | -0.013 | +0.008 | +0.050 | +0.023 |
| total R | -24.98 | -24.57 | -13.14 | +3.69 | -7.47 |
| max drawdown (R) | 52.26 | 51.85 | 44.95 | 34.65 | 40.72 |
| avg hold (calendar days) | 53.7 | 53.6 | 57.6 | 66.2 | 61.5 |
| exits: eod | 15 | 15 | 14 | 7 | 8 |
| exits: stop | 68 | 69 | 60 | 54 | 59 |
| exits: target | 15 | 15 | 15 | 17 | 15 |
| exits: time | 329 | 327 | 306 | 250 | 263 |
| exits: trail | 44 | 46 | 45 | 37 | 40 |
| still open at the end of data (marked, not realized; total R) | 25 (+23.21) | 25 (+23.21) | 25 (+26.37) | 18 (+30.47) | 18 (+25.66) |
| avg R minus Row 1 | -0.001 | - | +0.022 | +0.062 | +0.033 |
| rough 90% band of that difference | [-0.090, +0.087] | - | [-0.070, +0.107] | [-0.036, +0.164] | [-0.064, +0.129] |

### 2. The fill bar: whole_bar vs post_fill (rows 1 and 4)

| | Row 1 whole_bar | Row 1 post_fill | Row 4 whole_bar | Row 4 post_fill |
|---|---:|---:|---:|---:|
| trades | 465 | 465 | 385 | 385 |
| win rate | 49.5% | 49.5% | 50.4% | 50.4% |
| avg R / trade | +0.002 | +0.002 | +0.032 | +0.032 |
| total R | +1.04 | +1.04 | +12.29 | +12.29 |
| max drawdown (R) | 29.99 | 29.99 | 23.90 | 23.90 |
| exits: stop | 65 | 65 | 59 | 59 |

- Row 1: post_fill minus whole_bar avg R +0.000, rough 90% band [-0.082, +0.089] -> not material (rule: |difference| >= 0.05R or the band excludes 0).
- Row 4: post_fill minus whole_bar avg R +0.000, rough 90% band [-0.104, +0.101] -> not material (rule: |difference| >= 0.05R or the band excludes 0).

### 3. Signals: each row vs Row 1 (replay phase 1, matched by symbol + bar + timeframe)

A level counts as moved past a 1e-9 relative tolerance; INDICATOR_TV_SEED (Row 0 vs Row 1) moves early-series ATR/RSI by small amounts (section 5), which can show here as stop/TP1 moves of no practical size.

| | Row 0 | Row 1 | Row 2 | Row 3 | Row 4 |
|---|---:|---:|---:|---:|---:|
| cell 1W reclaim | 8138 | 8137 | 8137 | 2024 | 2024 |
| cell 1W break | 589 | 589 | 136 | 314 | 73 |
| cell 3D reclaim | 8173 | 8173 | 8174 | 3690 | 3689 |
| cell 1D break | 2368 | 2368 | 469 | 2417 | 477 |
| cell other | 63539 | 63539 | 62137 | 38757 | 37672 |
| trigger break | 4763 | 4763 | 999 | 4124 | 854 |
| trigger reclaim | 26470 | 26468 | 26472 | 15909 | 15909 |
| trigger retest | 51574 | 51575 | 51582 | 27169 | 27172 |

- Row 0 vs Row 1: 5 plans removed, 6 added, 82801 in both (0 with a moved entry, 26102 with only the stop/TP1 moved, 0 with a different trigger): added 1D reclaim 1, added 1D retest 1, added 1W reclaim 1, added 1W retest 1, added 3D retest 2, removed 1W retest 3, removed 3D retest 2.
- Row 2 vs Row 1: 3793 plans removed, 40 added, 79013 in both (0 with a moved entry, 0 with only the stop/TP1 moved, 0 with a different trigger): added 1D reclaim 9, added 1D retest 2, added 1W retest 11, added 3D break 1, added 3D reclaim 5, added 3D retest 12, removed 1D break 1899, removed 1D reclaim 6, removed 1D retest 3, removed 1W break 453, removed 1W retest 12, removed 3D break 1413, removed 3D reclaim 4, removed 3D retest 3.
- Row 3 vs Row 1: 36711 plans removed, 1107 added, 46095 in both (2057 with a moved entry, 11 with only the stop/TP1 moved, 595 with a different trigger): added 1D break 68, added 1D reclaim 96, added 1D retest 136, added 1W break 1, added 1W reclaim 6, added 1W retest 25, added 3D break 180, added 3D reclaim 197, added 3D retest 398, removed 1D break 19, removed 1D reclaim 59, removed 1D retest 116, removed 1W break 279, removed 1W reclaim 6153, removed 1W retest 14066, removed 3D break 631, removed 3D reclaim 5157, removed 3D retest 10231.
- Row 4 vs Row 1: 39798 plans removed, 927 added, 43008 in both (2011 with a moved entry, 6 with only the stop/TP1 moved, 549 with a different trigger): added 1D break 15, added 1D reclaim 101, added 1D retest 138, added 1W reclaim 6, added 1W retest 26, added 3D break 46, added 3D reclaim 197, added 3D retest 398, removed 1D break 1906, removed 1D reclaim 63, removed 1D retest 116, removed 1W break 517, removed 1W reclaim 6155, removed 1W retest 14066, removed 3D break 1542, removed 3D reclaim 5175, removed 3D retest 10258.

### 4. Same trades, three rulers (Row 1's replay-book trades)

Each of Row 1's replay-book trades re-opened at the same fill and managed close-only (`_mark` on each close) and intrabar (`manage_live`), beside the replay's OHLC result: the RULER alone, on identical entries.

| | replay OHLC | close-only daily | intrabar daily |
|---|---:|---:|---:|
| trades | 472 | 472 | 472 |
| exits: eod | 15 | 16 | 15 |
| exits: stop | 69 | 55 | 69 |
| exits: target | 15 | 17 | 15 |
| exits: time | 327 | 351 | 328 |
| exits: trail | 46 | 33 | 45 |
| still open at the end of data (marked, not realized; total R) | 25 (+23.21) | 26 (+22.71) | 25 (+24.47) |
| win rate | 46.4% | 46.6% | 47.9% |
| avg R | -0.052 | -0.039 | -0.010 |
| avg R, replay house stop fill | -0.013 | - | - |
| total R | -24.57 | -18.33 | -4.51 |
| max drawdown (R) | 51.85 | 46.78 | 33.20 |

Intrabar events: gap_stop 25, stop 94, target 99 (gap_stop = the open gapped through the stop; stop = a new low at/through it).

### 5. Indicator seeding (INDICATOR_TV_SEED), old vs new

Warm-up = bars N..N+50 from each series start (N = the period); mature = bars >= 300. Relative = |new-old| / |new|.

| indicator | window | n | max abs | p99 abs | max rel | p99 rel |
|---|---|---:|---:|---:|---:|---:|
| ATR14 | warmup | 27693 | 1.77 | 0.133 | 143.9% | 40.1% |
| ATR14 | mature | 516092 | 1.1e-09 | 3.39e-12 | 0.0% | 0.0% |
| RSI14 | warmup | 27613 | 47.6 | 25.3 | 195.3% | 57.7% |
| RSI14 | mature | 516092 | 5.37e-05 | 6.94e-09 | 0.0% | 0.0% |
| EMA20 | warmup | 27693 | 1.31 | 0.158 | 9.1% | 2.3% |
| EMA20 | mature | 516092 | 8.88e-13 | 3.55e-15 | 0.0% | 0.0% |

Last-bar plan distances (|level - entry| on the daily and weekly plans, only INDICATOR_TV_SEED toggled, n = names with both plans): max relative change 1D stop 2.85e-08, 1D tp1 0.00e+00, 1D tp2 0.00e+00, 1D tp3 0.00e+00, 1W stop 6.04e-03, 1W tp1 1.80e-05, 1W tp2 4.11e-03, 1W tp3 6.04e-03; largest 1W stop.

### 6. Bar-final clock (B2) and holiday gate (B4)

Not measurable in a daily-bar replay: every bar here is complete and there are no bars on closed days. Sample bar dates on MARKET_HOLIDAYS: 0 (of 25890 sample bars inside the table's coverage 2026-09-01 .. 2027-12-31; its first ASX closure is 2026-12-25, after the archive ends). Sanity over every year: 0 sample bars dated 25 Dec, 26 Dec or 1 Jan. Live, B2 stops a 16:00-16:40 Sydney scan reading the pre-auction print as final (the 16:10 hourly ASX job); B4 stops fills, marks, stops and time stops at the prior close on a holiday (next listed: 2026-12-25, 2026-12-28, 2027-01-01).

### What this says

- Row 1 (honest baseline, live intrabar ruler): 465 trades, avg R +0.002 (90% band [-0.059, +0.061]), total R +1.04, max drawdown 29.99R.
- Row 2 (Row 1 + fresh pivot): 442 trades, avg R +0.020, +0.017 vs Row 1 (rough band [-0.070, +0.106]).
- Row 3 (Row 1 + completed HTF bins): 365 trades, avg R +0.059, +0.057 vs Row 1 (rough band [-0.037, +0.160]).
- Row 4 (full pack (Row 1 + both)): 385 trades, avg R +0.032, +0.030 vs Row 1 (rough band [-0.064, +0.127]).
- Row 0 (reference, close-only, every flag off): 444 trades, avg R -0.031; not an ablation step (ruler and seeding both differ).
- One sample, one market, adjusted survivor-biased bars, next-open fills: a band that straddles 0 is no evidence either way. B2/B4 cannot show in daily bars.

---

## Decision-pack ablation, NASDAQ: the four-row test of the 2026-12-02 pack (hc4-3 candidates)

Generated 2026-12-02T19:41:43+00:00 by `scripts/decision_pack_diff.py`. Sample: 300 NASDAQ names from the live universe (the decision replay's even-stride sample of 1362 eligible, funds/REITs out), priced through data.fetch over 5y; 300 priced; 286 replayed, bars 2021-12-02 .. 2026-12-02 (median 1255 bars/name). Book caps at live slot pressure: 13 open / 1 per sector (share 0.2203). Runtime 4950s with 4 workers.

Caveats: split/dividend ADJUSTED daily bars, and a SURVIVOR-BIASED sample (names delisted before the data began are absent); every fill is the replay's, at the NEXT OPEN after the signal bar; one observation per day, so the live bot's hourly marks are approximated by the daily bar. Bootstrap bands resample trades (2000 draws, seed 20261202); the difference band resamples each row on its own (paired by nothing), so it is a ROUGH band, wider than a paired one. None of this is a verdict.

**Correction to the first diff report.** Its trades section ran the replay's own OHLC stop-first book (`vivek_parity._mark_bar`) in BOTH arms: `VIVEK_BOT_INTRABAR_MARKS` changes only the LIVE bot, so the close-only vs intrabar difference was not in that row. Here the yardstick is explicit and the same across rows 1-4: the book's exits come from the live bot's own functions at daily resolution (Row 0: `vivek_journal._mark` on each close; rows 1-4: `init_ohlc_seen`, `_mark_intrabar` on each bar, then the close mark against `bar_start_stop`), the live 28-calendar-day pre-TP1 time stop at the close, and run_book's cooldown / one-per-company / sector / slot rules. The replay's OHLC model is kept as a reference table.

Rows: 0 = every audit flag off (today's main; reference only: it differs from Row 1 in BOTH the ruler and the indicator seeding, so it is confounded by design); 1 = honest baseline (INTRABAR + TV_SEED); 2 = 1 + FRESH_PIVOT; 3 = 1 + HTF_BINS; 4 = 1 + both. Rows 1-4 also hold VIVEK_FORMING_UNTIL_BAR_FINAL and VIVEK_BOT_HOLIDAY_GATE on; neither can act on completed daily bars (no forming bar, no bar on a closed day), so they move nothing here.

### 1. The ablation, live ruler (fill bar: `whole_bar`)

| | Row 0 | Row 1 | Row 2 | Row 3 | Row 4 |
|---|---:|---:|---:|---:|---:|
| flags on | none | TV_SEED INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT INTRABAR FORMING HOLIDAY | TV_SEED HTF_BINS INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT HTF_BINS INTRABAR FORMING HOLIDAY |
| ruler | close_only | intrabar | intrabar | intrabar | intrabar |
| armed signal bars (A/A+, >=1 armed plan) | 36713 | 36714 | 36049 | 24078 | 23106 |
| armed plans | 48196 | 48199 | 46547 | 26548 | 25077 |
| trades | 246 | 270 | 270 | 263 | 268 |
| win rate | 53.2% | 53.0% | 51.8% | 50.2% | 51.1% |
| avg R / trade | +0.120 | +0.108 | +0.109 | +0.038 | +0.032 |
| bootstrap 90% band of avg R | [+0.016, +0.221] | [+0.019, +0.209] | [+0.015, +0.212] | [-0.044, +0.125] | [-0.049, +0.117] |
| total R | +29.58 | +29.15 | +29.49 | +9.88 | +8.51 |
| max drawdown (R) | 15.07 | 15.88 | 16.04 | 18.44 | 16.03 |
| avg hold (calendar days) | 64.0 | 57.4 | 57.0 | 48.1 | 44.5 |
| exits: eod | 1 | 3 | 2 | 6 | 6 |
| exits: stop | 26 | 39 | 38 | 43 | 45 |
| exits: target | 13 | 13 | 13 | 11 | 9 |
| exits: time | 187 | 185 | 188 | 170 | 173 |
| exits: trail | 19 | 30 | 29 | 33 | 35 |
| still open at the end of data (marked, not realized; total R) | 12 (+35.86) | 13 (+32.68) | 13 (+33.27) | 12 (+15.92) | 10 (+11.62) |
| avg R minus Row 1 | +0.012 | - | +0.001 | -0.070 | -0.076 |
| rough 90% band of that difference | [-0.125, +0.151] | - | [-0.141, +0.136] | [-0.208, +0.055] | [-0.203, +0.051] |

End of data: a trade still open on the last bar is closed at the last close (`vivek_backtest._force_close`), so its R is a MARK, not a realized exit, and it is counted in the win rate, avg R, total R and drawdown above. `_force_close` labels a runner already past TP1 `trail` (`target` after TP3), so `exits: eod` counts only the pre-TP1 ones; the 'still open at the end of data' line counts them all. (The decision replay writes these as OPEN rows.)

Reading: Row 2 - Row 1 is the fresh-pivot rule alone, Row 3 - Row 1 the completed-HTF-bins rule alone, Row 4 - Row 1 both; every one of rows 1-4 is measured with the same live intrabar ruler, so the ruler cannot explain a difference between them.

#### Reference: the replay's own OHLC book on the same rows

`run_book` with no hook: `_mark_bar` stop-first on the whole bar, a stop filling at the bar's worst print (a long's LOW; the house line re-prices it at the stop, or the open on a gap).

| | Row 0 | Row 1 | Row 2 | Row 3 | Row 4 |
|---|---:|---:|---:|---:|---:|
| flags on | none | TV_SEED INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT INTRABAR FORMING HOLIDAY | TV_SEED HTF_BINS INTRABAR FORMING HOLIDAY | TV_SEED FRESH_PIVOT HTF_BINS INTRABAR FORMING HOLIDAY |
| ruler | replay OHLC | replay OHLC | replay OHLC | replay OHLC | replay OHLC |
| trades | 270 | 270 | 270 | 263 | 268 |
| win rate | 51.5% | 51.5% | 50.4% | 48.7% | 49.2% |
| avg R / trade | +0.069 | +0.068 | +0.070 | -0.017 | -0.021 |
| bootstrap 90% band of avg R | [-0.021, +0.171] | [-0.021, +0.171] | [-0.028, +0.177] | [-0.105, +0.075] | [-0.105, +0.069] |
| avg R, house stop fill | +0.107 | +0.107 | +0.106 | +0.033 | +0.028 |
| total R | +18.48 | +18.48 | +18.78 | -4.40 | -5.50 |
| max drawdown (R) | 23.99 | 23.99 | 22.12 | 28.68 | 28.29 |
| avg hold (calendar days) | 57.4 | 57.4 | 57.0 | 48.1 | 44.5 |
| exits: eod | 3 | 3 | 2 | 6 | 6 |
| exits: stop | 39 | 39 | 38 | 43 | 45 |
| exits: target | 13 | 13 | 13 | 11 | 9 |
| exits: time | 185 | 185 | 188 | 170 | 173 |
| exits: trail | 30 | 30 | 29 | 33 | 35 |
| still open at the end of data (marked, not realized; total R) | 13 (+32.51) | 13 (+32.51) | 13 (+33.07) | 12 (+15.78) | 10 (+11.49) |
| avg R minus Row 1 | +0.000 | - | +0.001 | -0.085 | -0.089 |
| rough 90% band of that difference | [-0.143, +0.138] | - | [-0.147, +0.137] | [-0.226, +0.046] | [-0.221, +0.042] |

### 2. The fill bar: whole_bar vs post_fill (rows 1 and 4)

| | Row 1 whole_bar | Row 1 post_fill | Row 4 whole_bar | Row 4 post_fill |
|---|---:|---:|---:|---:|
| trades | 270 | 270 | 268 | 268 |
| win rate | 53.0% | 53.0% | 51.1% | 51.1% |
| avg R / trade | +0.108 | +0.108 | +0.032 | +0.032 |
| total R | +29.15 | +29.15 | +8.51 | +8.51 |
| max drawdown (R) | 15.88 | 15.88 | 16.03 | 16.03 |
| exits: stop | 39 | 39 | 45 | 45 |

- Row 1: post_fill minus whole_bar avg R +0.000, rough 90% band [-0.139, +0.136] -> not material (rule: |difference| >= 0.05R or the band excludes 0).
- Row 4: post_fill minus whole_bar avg R +0.000, rough 90% band [-0.117, +0.116] -> not material (rule: |difference| >= 0.05R or the band excludes 0).

### 3. Signals: each row vs Row 1 (replay phase 1, matched by symbol + bar + timeframe)

A level counts as moved past a 1e-9 relative tolerance; INDICATOR_TV_SEED (Row 0 vs Row 1) moves early-series ATR/RSI by small amounts (section 5), which can show here as stop/TP1 moves of no practical size.

| | Row 0 | Row 1 | Row 2 | Row 3 | Row 4 |
|---|---:|---:|---:|---:|---:|
| cell 1W reclaim | 4965 | 4965 | 4965 | 1242 | 1242 |
| cell 1W break | 212 | 212 | 42 | 134 | 32 |
| cell 3D reclaim | 4788 | 4788 | 4787 | 2228 | 2228 |
| cell 1D break | 1052 | 1052 | 170 | 1062 | 174 |
| cell other | 37179 | 37182 | 36583 | 21882 | 21401 |
| trigger break | 2047 | 2047 | 396 | 1827 | 354 |
| trigger reclaim | 15467 | 15467 | 15469 | 9177 | 9179 |
| trigger retest | 30682 | 30685 | 30682 | 15544 | 15544 |

- Row 0 vs Row 1: 3 plans removed, 0 added, 48196 in both (0 with a moved entry, 18214 with only the stop/TP1 moved, 0 with a different trigger): removed 1D retest 1, removed 1W retest 1, removed 3D retest 1.
- Row 2 vs Row 1: 1659 plans removed, 7 added, 46540 in both (0 with a moved entry, 0 with only the stop/TP1 moved, 0 with a different trigger): added 1D reclaim 3, added 1D retest 1, added 1W retest 1, added 3D break 1, added 3D retest 1, removed 1D break 882, removed 1D retest 1, removed 1W break 170, removed 1W retest 3, removed 3D break 600, removed 3D reclaim 1, removed 3D retest 2.
- Row 3 vs Row 1: 22239 plans removed, 588 added, 25960 in both (1256 with a moved entry, 4 with only the stop/TP1 moved, 361 with a different trigger): added 1D break 21, added 1D reclaim 49, added 1D retest 66, added 1W break 1, added 1W reclaim 6, added 1W retest 12, added 3D break 56, added 3D reclaim 97, added 3D retest 280, removed 1D break 11, removed 1D reclaim 56, removed 1D retest 63, removed 1W break 79, removed 1W reclaim 3747, removed 1W retest 8743, removed 3D break 226, removed 3D reclaim 2957, removed 3D retest 6357.
- Row 4 vs Row 1: 23653 plans removed, 531 added, 24546 in both (1237 with a moved entry, 2 with only the stop/TP1 moved, 342 with a different trigger): added 1D break 7, added 1D reclaim 50, added 1D retest 67, added 1W reclaim 6, added 1W retest 12, added 3D break 12, added 3D reclaim 97, added 3D retest 280, removed 1D break 885, removed 1D reclaim 55, removed 1D retest 63, removed 1W break 180, removed 1W reclaim 3747, removed 1W retest 8743, removed 3D break 646, removed 3D reclaim 2964, removed 3D retest 6370.

### 4. Same trades, three rulers (Row 1's replay-book trades)

Each of Row 1's replay-book trades re-opened at the same fill and managed close-only (`_mark` on each close) and intrabar (`manage_live`), beside the replay's OHLC result: the RULER alone, on identical entries.

| | replay OHLC | close-only daily | intrabar daily |
|---|---:|---:|---:|
| trades | 270 | 270 | 270 |
| exits: eod | 3 | 3 | 3 |
| exits: stop | 39 | 31 | 39 |
| exits: target | 13 | 13 | 13 |
| exits: time | 185 | 204 | 185 |
| exits: trail | 30 | 19 | 30 |
| still open at the end of data (marked, not realized; total R) | 13 (+32.51) | 14 (+38.06) | 13 (+32.68) |
| win rate | 51.5% | 52.6% | 53.0% |
| avg R | +0.068 | +0.104 | +0.108 |
| avg R, replay house stop fill | +0.107 | - | - |
| total R | +18.48 | +28.04 | +29.15 |
| max drawdown (R) | 23.99 | 21.69 | 15.88 |

Intrabar events: gap_stop 14, stop 58, target 77 (gap_stop = the open gapped through the stop; stop = a new low at/through it).

### 5. Indicator seeding (INDICATOR_TV_SEED), old vs new

Warm-up = bars N..N+50 from each series start (N = the period); mature = bars >= 300. Relative = |new-old| / |new|.

| indicator | window | n | max abs | p99 abs | max rel | p99 rel |
|---|---|---:|---:|---:|---:|---:|
| ATR14 | warmup | 15300 | 1.75e+05 | 4.28 | 241.9% | 54.4% |
| ATR14 | mature | 257834 | 0.000109 | 7.23e-11 | 0.0% | 0.0% |
| RSI14 | warmup | 15300 | 44.2 | 24.7 | 112.1% | 55.1% |
| RSI14 | mature | 257834 | 4.51e-07 | 9.01e-09 | 0.0% | 0.0% |
| EMA20 | warmup | 15300 | 1.37e+05 | 2.77 | 16.6% | 1.8% |
| EMA20 | mature | 257834 | 9.17e-08 | 6.39e-14 | 0.0% | 0.0% |

Last-bar plan distances (|level - entry| on the daily and weekly plans, only INDICATOR_TV_SEED toggled, n = names with both plans): max relative change 1D stop 3.94e-03, 1D tp1 3.94e-03, 1D tp2 3.94e-03, 1D tp3 3.94e-03, 1W stop 4.82e-02, 1W tp1 1.25e-02, 1W tp2 2.51e-02, 1W tp3 2.51e-02; largest 1W stop.

### 6. Bar-final clock (B2) and holiday gate (B4)

Not measurable in a daily-bar replay: every bar here is complete and there are no bars on closed days. Sample bar dates on MARKET_HOLIDAYS: 0 (of 18589 sample bars inside the table's coverage 2026-09-01 .. 2027-12-31; its first NASDAQ closure is 2026-09-07, inside the archive's span). Sanity over every year: 830 sample bars dated 25 Dec, 26 Dec or 1 Jan. Live, B2 stops a scan before the 16:30 New York bar-final time reading the forming bar as final; B4 stops fills, marks, stops and time stops at the prior close on a holiday (next listed: 2026-12-25, 2027-01-01, 2027-01-18).

### What this says

- Row 1 (honest baseline, live intrabar ruler): 270 trades, avg R +0.108 (90% band [+0.019, +0.209]), total R +29.15, max drawdown 15.88R.
- Row 2 (Row 1 + fresh pivot): 270 trades, avg R +0.109, +0.001 vs Row 1 (rough band [-0.141, +0.136]).
- Row 3 (Row 1 + completed HTF bins): 263 trades, avg R +0.038, -0.070 vs Row 1 (rough band [-0.208, +0.055]).
- Row 4 (full pack (Row 1 + both)): 268 trades, avg R +0.032, -0.076 vs Row 1 (rough band [-0.203, +0.051]).
- Row 0 (reference, close-only, every flag off): 246 trades, avg R +0.120; not an ablation step (ruler and seeding both differ).
- One sample, one market, adjusted survivor-biased bars, next-open fills: a band that straddles 0 is no evidence either way. B2/B4 cannot show in daily bars.
