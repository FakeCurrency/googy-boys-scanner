# PhaseMap backtest — ASX

Generated 2026-11-29 · ruleset v1.3.1 · universe 2058 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1292 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9932 | +0.0% | +0.6% | +0.8% | 30.3% | 10.0 | -13.2% |
| tier A+ | 1292 | -0.1% | +0.2% | +1.1% | 29.8% | 10.1 | -11.3% |
| tier A | 5585 | -0.1% | +0.6% | +0.3% | 30.0% | 10.4 | -13.9% |
| long | 4997 | +0.1% | +0.5% | +1.0% | 29.3% | 8.6 | -11.8% |
| short | 4935 | -0.1% | +0.6% | +0.6% | 31.2% | 11.4 | -14.5% |
| liquid | 2725 | +1.1% | +1.7% | +2.3% | 41.1% | 9.2 | -8.7% |
| illiquid | 7207 | -0.4% | +0.2% | +0.2% | 26.2% | 10.5 | -14.9% |
| price >= $1 | 3052 | +0.5% | +0.7% | +0.9% | 38.2% | 9.0 | -6.9% |
| cents (<$1) | 6880 | -0.2% | +0.5% | +0.8% | 26.8% | 10.7 | -16.0% |
| in-sample | 7001 | +0.0% | +0.6% | +1.1% | 30.5% | 10.2 | -12.6% |
| out-of-sample | 2931 | -0.0% | +0.5% | +0.2% | 29.7% | 9.6 | -14.5% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3419 | 38.3% | +1231.3R | -1721.1R | **-489.8R** | -0.143R | 0.72 | $-63,976 |
| long A+/A, stop at the worst print | 3419 | 38.3% | +1231.3R | -2019.4R | **-788.1R** | -0.231R | 0.61 | $-96,210 |
| long A+/A, engine-native close exits | 3419 | 40.1% | +1277.1R | -1816.4R | **-539.3R** | -0.158R | 0.7 | $-66,293 |
| long A+/A, liquid only | 807 | 52.2% | +313.9R | -336.8R | **-22.8R** | -0.028R | 0.93 | $-2,345 |
| short A+/A | 3433 | 47.6% | +1214.3R | -1631.8R | **-417.5R** | -0.122R | 0.74 | $-68,510 |
| bullish A+ | 600 | 40.5% | +199.1R | -293.0R | **-93.9R** | -0.156R | 0.68 | $-17,292 |
| bullish A | 2819 | 37.8% | +1032.2R | -1428.1R | **-395.9R** | -0.140R | 0.72 | $-46,685 |
| bullish Watch | 1561 | 38.5% | +611.4R | -795.3R | **-183.8R** | -0.118R | 0.77 | $-24,694 |
| bearish A+ | 690 | 47.8% | +227.8R | -299.4R | **-71.6R** | -0.104R | 0.76 | $-10,834 |
| bearish A | 2743 | 47.6% | +986.5R | -1332.4R | **-345.9R** | -0.126R | 0.74 | $-57,676 |
| bearish Watch | 1480 | 47.4% | +543.3R | -676.4R | **-133.1R** | -0.090R | 0.8 | $-14,472 |
| exit: t1 | 3164 | 100.0% | +3059.5R | 0.0R | **+3059.5R** | +0.967R | — | $+458,850 |
| exit: stop | 3712 | 0.0% | +0.0R | -4142.5R | **-4142.5R** | -1.116R | 0.0 | $-573,442 |
| exit: engine_end | 2920 | 35.9% | +517.1R | -664.0R | **-146.9R** | -0.050R | 0.78 | $-58,900 |
| exit: eod | 97 | 34.0% | +23.7R | -18.1R | **+5.6R** | +0.058R | 1.31 | $+1,839 |

Not traded: signal on the last bar 8, stop_too_tight 31

## Baselines (same tickers, same window)
- Random entry, LONG only (9503 samples, seeded) — compare with the **long** cohort: fwd 5: +0.2% · fwd 10: +0.2% · fwd 20: +0.6%
- Random entry, signed to the signals' own mix (4568 long / 4935 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.1% · fwd 10: -0.2% · fwd 20: -0.1%
- Buy & hold (1133 tickers): +8.3% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 8885
- Saved capital (hard floor broke first after the stall): 2651
- Cut a winner (T1 was still consumed first): 2821
- Neither within the tracking window: 3413

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
