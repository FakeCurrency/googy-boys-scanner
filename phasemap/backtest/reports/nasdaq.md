# PhaseMap backtest — NASDAQ

Generated 2026-12-23 · ruleset v1.4.0 · universe 1401 tickers (1401 had data) · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Only a provider with delisted data (Norgate/EODHD) would fix that.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: price has to trade back to the entry-zone midpoint within 20 sessions, and the price paid is that level, or the session's open when it opened through it. **Never filled** = it did not come back, so there was no purchase and there is no return: those are the signals that ran away, and nobody knows on the day which ones they will be. MAE is the worst print against the price paid, to the end of the same 20 sessions. n, the T1 hits and the stalls count every signal, filled or not (35 of them still waiting when the data ends). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1449 A+ signals showed A+ on that day's card.

| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 12457 | 10762 | 1660 | +0.0% | +0.6% | +0.8% | 41.3% | 9.4 | -9.3% |
| tier A+ | 1449 | 1263 | 183 | -0.6% | -0.4% | -0.5% | 39.8% | 9.3 | -9.3% |
| tier A | 6896 | 5992 | 880 | +0.1% | +0.9% | +1.0% | 41.1% | 9.6 | -9.3% |
| long | 5757 | 4982 | 753 | +0.3% | +1.4% | +2.5% | 43.9% | 9.1 | -8.8% |
| short | 6700 | 5780 | 907 | -0.2% | -0.0% | -0.7% | 39.2% | 9.6 | -9.8% |
| liquid | 11523 | 9888 | 1602 | -0.1% | +0.6% | +0.7% | 42.1% | 9.4 | -9.6% |
| illiquid | 934 | 874 | 58 | +1.1% | +1.3% | +1.8% | 32.1% | 8.7 | -6.3% |
| price >= $1 | 12419 | 10731 | 1653 | +0.0% | +0.6% | +0.8% | 41.3% | 9.4 | -9.3% |
| cents (<$1) | 38 | 31 | 7 | +6.2% | +1.8% | +1.7% | 42.1% | 7.4 | -22.6% |
| in-sample | 8501 | 7324 | 1177 | +0.2% | +1.0% | +1.4% | 42.1% | 9.5 | -8.9% |
| out-of-sample | 3956 | 3438 | 483 | -0.4% | -0.2% | -0.5% | 39.8% | 9.2 | -10.2% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3924 | 54.6% | +1659.8R | -1542.6R | **+117.2R** | +0.030R | 1.08 | $+23,922 |
| long A+/A, stop at the worst print | 3924 | 54.6% | +1659.8R | -1831.4R | **-171.6R** | -0.044R | 0.91 | $-1,737 |
| long A+/A, engine-native close exits | 3924 | 57.1% | +1749.1R | -1590.8R | **+158.3R** | +0.040R | 1.1 | $+28,977 |
| long A+/A, liquid only | 3610 | 55.4% | +1536.1R | -1393.2R | **+142.9R** | +0.040R | 1.1 | $+25,105 |
| short A+/A | 4386 | 50.1% | +1729.1R | -2044.9R | **-315.8R** | -0.072R | 0.85 | $-37,157 |
| bullish A+ | 683 | 50.8% | +263.8R | -298.9R | **-35.0R** | -0.051R | 0.88 | $-2,382 |
| bullish A | 3241 | 55.4% | +1396.0R | -1243.7R | **+152.3R** | +0.047R | 1.12 | $+26,304 |
| bullish Watch | 1820 | 57.0% | +793.1R | -701.9R | **+91.2R** | +0.050R | 1.13 | $+14,714 |
| bearish A+ | 764 | 46.6% | +257.5R | -367.7R | **-110.2R** | -0.144R | 0.7 | $-8,287 |
| bearish A | 3622 | 50.8% | +1471.6R | -1677.2R | **-205.6R** | -0.057R | 0.88 | $-28,870 |
| bearish Watch | 2276 | 48.9% | +898.6R | -1059.0R | **-160.3R** | -0.070R | 0.85 | $-17,779 |
| exit: t1 | 5375 | 100.0% | +4556.9R | 0.0R | **+4556.9R** | +0.848R | — | $+492,689 |
| exit: stop | 4429 | 0.0% | +0.0R | -4773.1R | **-4773.1R** | -1.078R | 0.0 | $-485,317 |
| exit: engine_end | 2522 | 42.8% | +511.8R | -559.9R | **-48.1R** | -0.019R | 0.91 | $-23,089 |
| exit: eod | 80 | 46.2% | +12.0R | -15.3R | **-3.3R** | -0.042R | 0.78 | $-584 |

Not traded: signal on the last bar 4, stop_too_tight 47

## Baselines (same tickers, same window)
- The signals' own orders put down again on random later days (20 a signal, within 250 sessions of it, seeded: same share, side and distance from the close, filled by the same rule; 39470 of 244247 never filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +0.2% · fwd 10: +0.2% · fwd 20: +0.1%
- The long ones of those, to compare with the **long** cohort: fwd 5: +0.6% · fwd 10: +0.9% · fwd 20: +1.6%
- The short ones, to compare with the **short** cohort: fwd 5: -0.1% · fwd 10: -0.4% · fwd 20: -1.2%
- Bought at the close of a random day, LONG only (11670 samples, seeded), what these shares did by themselves: fwd 5: +0.4% · fwd 10: +0.9% · fwd 20: +1.7%
- Buy & hold (1313 tickers): +82.4% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 11246
- Saved capital (hard floor broke first after the stall): 3812
- Cut a winner (T1 was still consumed first): 2819
- Neither within the tracking window: 4615

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.
