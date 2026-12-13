# PhaseMap backtest — ASX

Generated 2026-12-13 · ruleset v1.3.1 · universe 2061 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1899 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 14783 | +0.0% | +0.6% | +0.8% | 30.0% | 10.0 | -13.0% |
| tier A+ | 1899 | -0.3% | +0.2% | +0.4% | 28.6% | 10.2 | -11.8% |
| tier A | 8316 | -0.1% | +0.7% | +0.6% | 29.8% | 10.0 | -13.6% |
| long | 7423 | +0.0% | +0.4% | +0.9% | 28.9% | 8.7 | -11.8% |
| short | 7360 | +0.0% | +0.8% | +0.8% | 31.1% | 11.1 | -14.2% |
| liquid | 4175 | +1.1% | +1.6% | +2.2% | 41.0% | 9.1 | -8.4% |
| illiquid | 10608 | -0.4% | +0.2% | +0.2% | 25.6% | 10.5 | -14.8% |
| price >= $1 | 4689 | +0.5% | +0.7% | +1.0% | 38.8% | 8.9 | -6.7% |
| cents (<$1) | 10094 | -0.2% | +0.5% | +0.7% | 25.9% | 10.7 | -15.9% |
| in-sample | 10259 | +0.1% | +0.7% | +1.0% | 30.2% | 10.1 | -12.4% |
| out-of-sample | 4524 | -0.0% | +0.3% | +0.4% | 29.4% | 9.7 | -14.3% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 5058 | 38.2% | +1780.0R | -2530.2R | **-750.2R** | -0.148R | 0.7 | $-104,832 |
| long A+/A, stop at the worst print | 5058 | 38.2% | +1780.0R | -2947.1R | **-1167.0R** | -0.231R | 0.6 | $-151,220 |
| long A+/A, engine-native close exits | 5058 | 40.0% | +1861.3R | -2630.1R | **-768.8R** | -0.152R | 0.71 | $-104,093 |
| long A+/A, liquid only | 1227 | 52.5% | +493.1R | -501.7R | **-8.6R** | -0.007R | 0.98 | $-2,782 |
| short A+/A | 5128 | 47.3% | +1828.4R | -2427.5R | **-599.1R** | -0.117R | 0.75 | $-93,026 |
| bullish A+ | 904 | 38.1% | +282.4R | -461.4R | **-179.0R** | -0.198R | 0.61 | $-30,430 |
| bullish A | 4154 | 38.2% | +1497.6R | -2068.8R | **-571.2R** | -0.138R | 0.72 | $-74,402 |
| bullish Watch | 2342 | 38.9% | +873.4R | -1172.6R | **-299.2R** | -0.128R | 0.74 | $-46,140 |
| bearish A+ | 994 | 46.0% | +313.1R | -452.5R | **-139.3R** | -0.140R | 0.69 | $-18,391 |
| bearish A | 4134 | 47.6% | +1515.3R | -1975.1R | **-459.8R** | -0.111R | 0.77 | $-74,635 |
| bearish Watch | 2197 | 48.4% | +841.5R | -990.7R | **-149.2R** | -0.068R | 0.85 | $-14,630 |
| exit: t1 | 4677 | 100.0% | +4465.4R | 0.0R | **+4465.4R** | +0.955R | — | $+650,955 |
| exit: stop | 5497 | 0.0% | +0.0R | -6111.5R | **-6111.5R** | -1.112R | 0.0 | $-830,991 |
| exit: engine_end | 4391 | 36.3% | +804.7R | -988.0R | **-183.3R** | -0.042R | 0.81 | $-81,943 |
| exit: eod | 160 | 38.1% | +53.3R | -21.5R | **+31.7R** | +0.198R | 2.47 | $+3,351 |

Not traded: signal on the last bar 12, stop_too_tight 46

## Baselines (same tickers, same window)
- Random entry, LONG only (14255 samples, seeded) — compare with the **long** cohort: fwd 5: +0.4% · fwd 10: +1.6% · fwd 20: +1.9%
- Random entry, signed to the signals' own mix (6895 long / 7360 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.1% · fwd 10: -1.5% · fwd 20: +0.2%
- Buy & hold (1696 tickers): +17.9% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 13160
- Saved capital (hard floor broke first after the stall): 3912
- Cut a winner (T1 was still consumed first): 4125
- Neither within the tracking window: 5123

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
