# PhaseMap backtest — NASDAQ

Generated 2026-12-28 · ruleset v1.4.1 · universe 1401 tickers (1401 had data) · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Only a provider with delisted data (Norgate/EODHD) would fix that.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: price has to trade back to the entry-zone midpoint within 20 sessions, and the price paid is that level, or the session's open when it opened through it. **Never filled** = it did not come back, so there was no purchase and there is no return: those are the signals that ran away, and nobody knows on the day which ones they will be. MAE is the worst print against the price paid, to the end of the same 20 sessions. n, the T1 hits and the stalls count every signal, filled or not (30 of them still waiting when the data ends). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1440 A+ signals showed A+ on that day's card.

| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 12449 | 10754 | 1665 | +0.0% | +0.6% | +0.8% | 41.4% | 9.4 | -9.3% |
| tier A+ | 1440 | 1255 | 183 | -0.6% | -0.4% | -0.6% | 39.4% | 9.4 | -9.3% |
| tier A | 6873 | 5972 | 881 | +0.1% | +0.9% | +1.0% | 41.2% | 9.6 | -9.3% |
| long | 5760 | 4982 | 761 | +0.3% | +1.4% | +2.5% | 44.0% | 9.1 | -8.8% |
| short | 6689 | 5772 | 904 | -0.2% | -0.0% | -0.7% | 39.2% | 9.6 | -9.8% |
| liquid | 11521 | 9889 | 1605 | -0.1% | +0.6% | +0.7% | 42.2% | 9.4 | -9.6% |
| illiquid | 928 | 865 | 60 | +1.1% | +1.3% | +1.7% | 32.1% | 8.7 | -6.3% |
| price >= $1 | 12411 | 10723 | 1658 | +0.0% | +0.6% | +0.8% | 41.4% | 9.4 | -9.3% |
| cents (<$1) | 38 | 31 | 7 | +5.7% | +1.3% | +1.1% | 42.1% | 7.4 | -22.7% |
| in-sample | 8492 | 7313 | 1179 | +0.2% | +1.0% | +1.3% | 42.1% | 9.5 | -8.9% |
| out-of-sample | 3957 | 3441 | 486 | -0.4% | -0.2% | -0.5% | 40.1% | 9.2 | -10.2% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3909 | 54.7% | +1656.6R | -1532.8R | **+123.8R** | +0.032R | 1.08 | $+24,015 |
| long A+/A, stop at the worst print | 3909 | 54.7% | +1656.6R | -1820.4R | **-163.8R** | -0.042R | 0.91 | $-1,535 |
| long A+/A, engine-native close exits | 3909 | 57.2% | +1745.9R | -1580.2R | **+165.7R** | +0.042R | 1.1 | $+29,210 |
| long A+/A, liquid only | 3599 | 55.4% | +1531.7R | -1386.5R | **+145.2R** | +0.040R | 1.1 | $+25,007 |
| short A+/A | 4372 | 49.9% | +1717.1R | -2051.6R | **-334.5R** | -0.077R | 0.84 | $-38,561 |
| bullish A+ | 673 | 50.2% | +258.2R | -297.8R | **-39.5R** | -0.059R | 0.87 | $-2,660 |
| bullish A | 3236 | 55.6% | +1398.4R | -1235.0R | **+163.3R** | +0.050R | 1.13 | $+26,675 |
| bullish Watch | 1842 | 57.1% | +806.4R | -707.4R | **+99.0R** | +0.054R | 1.14 | $+15,461 |
| bearish A+ | 765 | 46.4% | +256.8R | -373.5R | **-116.7R** | -0.153R | 0.69 | $-8,623 |
| bearish A | 3607 | 50.7% | +1460.3R | -1678.1R | **-217.8R** | -0.060R | 0.87 | $-29,938 |
| bearish Watch | 2279 | 48.9% | +893.6R | -1057.3R | **-163.7R** | -0.072R | 0.85 | $-18,087 |
| exit: t1 | 5375 | 100.0% | +4554.8R | 0.0R | **+4554.8R** | +0.847R | — | $+493,011 |
| exit: stop | 4430 | 0.0% | +0.0R | -4774.9R | **-4774.9R** | -1.078R | 0.0 | $-485,424 |
| exit: engine_end | 2526 | 42.7% | +508.7R | -563.7R | **-55.0R** | -0.022R | 0.9 | $-24,358 |
| exit: eod | 71 | 45.1% | +10.3R | -10.6R | **-0.2R** | -0.003R | 0.98 | $-400 |

Not traded: stop_too_tight 47

## Baselines (same tickers, same window)
- The signals' own orders put down again on random later days (20 a signal, within 250 sessions of it, seeded: same share, side and distance from the close, filled by the same rule; 39339 of 243898 never filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +0.1% · fwd 10: +0.2% · fwd 20: +0.2%
- The long ones of those, to compare with the **long** cohort: fwd 5: +0.5% · fwd 10: +0.9% · fwd 20: +1.7%
- The short ones, to compare with the **short** cohort: fwd 5: -0.2% · fwd 10: -0.4% · fwd 20: -1.1%
- Bought at the close of a random day, LONG only (11671 samples, seeded), what these shares did by themselves: fwd 5: +0.4% · fwd 10: +0.9% · fwd 20: +1.7%
- Buy & hold (1313 tickers): +79.1% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 11238
- Saved capital (hard floor broke first after the stall): 3812
- Cut a winner (T1 was still consumed first): 2823
- Neither within the tracking window: 4603

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.
