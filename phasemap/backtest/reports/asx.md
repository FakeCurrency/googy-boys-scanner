# PhaseMap backtest — ASX

Generated 2026-12-06 · ruleset v1.3.1 · universe 2061 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1283 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9678 | -0.1% | +0.4% | +0.8% | 30.1% | 10.1 | -13.1% |
| tier A+ | 1283 | -0.1% | +0.1% | +0.8% | 30.1% | 9.9 | -11.4% |
| tier A | 5466 | -0.2% | +0.3% | +0.3% | 29.8% | 10.4 | -13.8% |
| long | 4834 | +0.1% | +0.3% | +0.8% | 29.3% | 8.6 | -11.9% |
| short | 4844 | -0.3% | +0.4% | +0.7% | 30.9% | 11.4 | -14.3% |
| liquid | 2619 | +1.2% | +1.7% | +2.3% | 41.2% | 9.2 | -8.6% |
| illiquid | 7059 | -0.6% | -0.1% | +0.2% | 26.0% | 10.6 | -14.8% |
| price >= $1 | 2934 | +0.4% | +0.7% | +0.9% | 38.3% | 9.0 | -6.8% |
| cents (<$1) | 6744 | -0.4% | +0.2% | +0.7% | 26.5% | 10.8 | -15.9% |
| in-sample | 6735 | -0.2% | +0.3% | +0.8% | 30.4% | 10.3 | -12.9% |
| out-of-sample | 2943 | +0.0% | +0.4% | +0.6% | 29.4% | 9.7 | -13.7% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3321 | 38.5% | +1238.8R | -1674.3R | **-435.5R** | -0.131R | 0.74 | $-58,564 |
| long A+/A, stop at the worst print | 3321 | 38.5% | +1238.8R | -1958.0R | **-719.2R** | -0.217R | 0.63 | $-90,427 |
| long A+/A, engine-native close exits | 3321 | 40.3% | +1283.5R | -1752.9R | **-469.4R** | -0.141R | 0.73 | $-60,408 |
| long A+/A, liquid only | 774 | 52.5% | +311.6R | -315.8R | **-4.2R** | -0.005R | 0.99 | $-1,096 |
| short A+/A | 3404 | 47.6% | +1194.7R | -1699.3R | **-504.6R** | -0.148R | 0.7 | $-79,248 |
| bullish A+ | 599 | 39.7% | +199.6R | -294.2R | **-94.7R** | -0.158R | 0.68 | $-18,269 |
| bullish A | 2722 | 38.2% | +1039.2R | -1380.1R | **-340.9R** | -0.125R | 0.75 | $-40,295 |
| bullish Watch | 1503 | 37.8% | +539.4R | -774.8R | **-235.4R** | -0.157R | 0.7 | $-30,326 |
| bearish A+ | 679 | 48.3% | +224.4R | -301.9R | **-77.4R** | -0.114R | 0.74 | $-11,283 |
| bearish A | 2725 | 47.4% | +970.2R | -1397.5R | **-427.2R** | -0.157R | 0.69 | $-67,965 |
| bearish Watch | 1416 | 47.5% | +532.7R | -650.1R | **-117.4R** | -0.083R | 0.82 | $-9,593 |
| exit: t1 | 3068 | 100.0% | +2960.2R | 0.0R | **+2960.2R** | +0.965R | — | $+447,049 |
| exit: stop | 3637 | 0.0% | +0.0R | -4136.1R | **-4136.1R** | -1.137R | 0.0 | $-572,248 |
| exit: engine_end | 2845 | 36.2% | +521.9R | -648.6R | **-126.7R** | -0.045R | 0.8 | $-55,315 |
| exit: eod | 94 | 43.6% | +23.4R | -13.8R | **+9.7R** | +0.103R | 1.7 | $+2,782 |

Not traded: signal on the last bar 2, stop_too_tight 32

## Baselines (same tickers, same window)
- Random entry, LONG only (9277 samples, seeded) — compare with the **long** cohort: fwd 5: -0.0% · fwd 10: +0.2% · fwd 20: +1.6%
- Random entry, signed to the signals' own mix (4433 long / 4844 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.1% · fwd 10: -0.2% · fwd 20: +1.1%
- Buy & hold (1116 tickers): +12.8% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 8666
- Saved capital (hard floor broke first after the stall): 2597
- Cut a winner (T1 was still consumed first): 2743
- Neither within the tracking window: 3326

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
