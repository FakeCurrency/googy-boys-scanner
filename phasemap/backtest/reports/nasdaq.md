# PhaseMap backtest — NASDAQ

Generated 2026-12-13 · ruleset v1.3.1 · universe 1410 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1455 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 12527 | +0.7% | +1.5% | +2.0% | 41.0% | 9.7 | -8.7% |
| tier A+ | 1455 | +0.1% | +0.8% | +0.9% | 39.5% | 9.7 | -8.5% |
| tier A | 6940 | +0.7% | +1.6% | +2.1% | 40.7% | 9.9 | -8.8% |
| long | 5774 | +1.0% | +2.4% | +3.8% | 43.5% | 9.2 | -8.1% |
| short | 6753 | +0.4% | +0.8% | +0.5% | 38.9% | 10.1 | -9.2% |
| liquid | 11583 | +0.7% | +1.6% | +2.1% | 41.8% | 9.7 | -8.8% |
| illiquid | 944 | +0.4% | +0.7% | +1.2% | 31.4% | 9.7 | -7.6% |
| price >= $1 | 12489 | +0.7% | +1.5% | +2.0% | 41.0% | 9.7 | -8.6% |
| cents (<$1) | 38 | +3.6% | +1.5% | +5.1% | 42.1% | 7.4 | -23.7% |
| in-sample | 8588 | +0.8% | +1.8% | +2.5% | 41.7% | 9.8 | -8.3% |
| out-of-sample | 3939 | +0.4% | +0.9% | +1.0% | 39.5% | 9.3 | -9.4% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3948 | 54.0% | +1661.8R | -1575.7R | **+86.2R** | +0.022R | 1.05 | $+22,494 |
| long A+/A, stop at the worst print | 3948 | 54.0% | +1661.8R | -1872.7R | **-210.9R** | -0.053R | 0.89 | $-3,860 |
| long A+/A, engine-native close exits | 3948 | 56.5% | +1753.3R | -1628.5R | **+124.9R** | +0.032R | 1.08 | $+27,283 |
| long A+/A, liquid only | 3626 | 54.7% | +1536.1R | -1419.0R | **+117.1R** | +0.032R | 1.08 | $+23,759 |
| short A+/A | 4408 | 50.0% | +1731.9R | -2059.5R | **-327.6R** | -0.074R | 0.84 | $-37,003 |
| bullish A+ | 685 | 50.1% | +267.7R | -301.3R | **-33.6R** | -0.049R | 0.89 | $-1,627 |
| bullish A | 3263 | 54.9% | +1394.1R | -1274.4R | **+119.8R** | +0.037R | 1.09 | $+24,122 |
| bullish Watch | 1813 | 56.8% | +797.2R | -707.5R | **+89.7R** | +0.049R | 1.13 | $+13,560 |
| bearish A+ | 769 | 46.6% | +263.6R | -371.7R | **-108.2R** | -0.141R | 0.71 | $-8,538 |
| bearish A | 3639 | 50.8% | +1468.4R | -1687.8R | **-219.4R** | -0.060R | 0.87 | $-28,465 |
| bearish Watch | 2302 | 49.1% | +900.6R | -1064.5R | **-163.9R** | -0.071R | 0.85 | $-16,272 |
| exit: t1 | 5369 | 100.0% | +4506.0R | 0.0R | **+4506.0R** | +0.839R | — | $+490,484 |
| exit: stop | 4478 | 0.0% | +0.0R | -4831.3R | **-4831.3R** | -1.079R | 0.0 | $-489,981 |
| exit: engine_end | 2534 | 43.1% | +554.3R | -559.0R | **-4.7R** | -0.002R | 0.99 | $-19,695 |
| exit: eod | 90 | 41.1% | +31.3R | -16.9R | **+14.4R** | +0.160R | 1.85 | $+1,972 |

Not traded: signal on the last bar 3, stop_too_tight 53

## Baselines (same tickers, same window)
- Random entry, LONG only (11749 samples, seeded) — compare with the **long** cohort: fwd 5: +0.8% · fwd 10: +1.2% · fwd 20: +2.0%
- Random entry, signed to the signals' own mix (4996 long / 6753 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.3% · fwd 10: -0.4% · fwd 20: -0.6%
- Buy & hold (1320 tickers): +68.3% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 11344
- Saved capital (hard floor broke first after the stall): 3459
- Cut a winner (T1 was still consumed first): 4714
- Neither within the tracking window: 3171

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
