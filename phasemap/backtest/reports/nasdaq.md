# PhaseMap backtest — NASDAQ

Generated 2026-12-06 · ruleset v1.3.1 · universe 1412 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1446 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 12480 | +0.7% | +1.5% | +2.0% | 41.0% | 9.6 | -8.7% |
| tier A+ | 1446 | +0.2% | +0.8% | +0.9% | 39.5% | 9.5 | -8.5% |
| tier A | 6919 | +0.7% | +1.6% | +2.0% | 40.6% | 9.9 | -8.8% |
| long | 5756 | +1.0% | +2.4% | +3.9% | 43.5% | 9.1 | -8.1% |
| short | 6724 | +0.4% | +0.8% | +0.4% | 38.8% | 10.1 | -9.2% |
| liquid | 11541 | +0.7% | +1.6% | +2.1% | 41.8% | 9.6 | -8.8% |
| illiquid | 939 | +0.4% | +0.7% | +1.2% | 31.3% | 9.5 | -7.6% |
| price >= $1 | 12441 | +0.7% | +1.5% | +2.0% | 41.0% | 9.6 | -8.6% |
| cents (<$1) | 39 | +3.6% | +2.0% | +5.1% | 41.0% | 7.4 | -23.0% |
| in-sample | 8602 | +0.8% | +1.8% | +2.5% | 41.6% | 9.8 | -8.3% |
| out-of-sample | 3878 | +0.4% | +0.9% | +0.8% | 39.6% | 9.3 | -9.4% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3937 | 54.3% | +1675.0R | -1566.8R | **+108.2R** | +0.027R | 1.07 | $+23,040 |
| long A+/A, stop at the worst print | 3937 | 54.3% | +1675.0R | -1861.9R | **-186.8R** | -0.047R | 0.9 | $-3,243 |
| long A+/A, engine-native close exits | 3937 | 56.8% | +1764.7R | -1618.3R | **+146.4R** | +0.037R | 1.09 | $+27,801 |
| long A+/A, liquid only | 3617 | 55.0% | +1541.9R | -1412.1R | **+129.8R** | +0.036R | 1.09 | $+24,096 |
| short A+/A | 4393 | 49.8% | +1704.0R | -2062.3R | **-358.3R** | -0.082R | 0.83 | $-39,674 |
| bullish A+ | 682 | 50.7% | +266.3R | -298.9R | **-32.6R** | -0.048R | 0.89 | $-1,644 |
| bullish A | 3255 | 55.1% | +1408.7R | -1267.9R | **+140.8R** | +0.043R | 1.11 | $+24,685 |
| bullish Watch | 1807 | 57.1% | +797.7R | -699.0R | **+98.7R** | +0.055R | 1.14 | $+14,737 |
| bearish A+ | 762 | 46.3% | +256.3R | -368.2R | **-112.0R** | -0.147R | 0.7 | $-8,774 |
| bearish A | 3631 | 50.5% | +1447.7R | -1694.0R | **-246.3R** | -0.068R | 0.85 | $-30,900 |
| bearish Watch | 2292 | 49.3% | +898.5R | -1056.7R | **-158.2R** | -0.069R | 0.85 | $-15,531 |
| exit: t1 | 5338 | 100.0% | +4472.1R | 0.0R | **+4472.1R** | +0.838R | — | $+486,792 |
| exit: stop | 4461 | 0.0% | +0.0R | -4812.0R | **-4812.0R** | -1.079R | 0.0 | $-487,863 |
| exit: engine_end | 2513 | 43.2% | +548.9R | -554.7R | **-5.8R** | -0.002R | 0.99 | $-19,535 |
| exit: eod | 117 | 53.0% | +54.2R | -18.1R | **+36.1R** | +0.308R | 2.99 | $+3,178 |

Not traded: signal on the last bar 2, stop_too_tight 49

## Baselines (same tickers, same window)
- Random entry, LONG only (11634 samples, seeded) — compare with the **long** cohort: fwd 5: +0.4% · fwd 10: +0.8% · fwd 20: +1.7%
- Random entry, signed to the signals' own mix (4910 long / 6724 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.1% · fwd 10: -0.1% · fwd 20: -0.3%
- Buy & hold (1317 tickers): +69.8% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 11304
- Saved capital (hard floor broke first after the stall): 3441
- Cut a winner (T1 was still consumed first): 4682
- Neither within the tracking window: 3181

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
