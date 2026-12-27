# PhaseMap backtest — CRYPTO

Generated 2026-12-28 · ruleset v1.4.1 · universe 201 tickers (146 had data) · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Only a provider with delisted data (Norgate/EODHD) would fix that.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: price has to trade back to the entry-zone midpoint within 20 sessions, and the price paid is that level, or the session's open when it opened through it. **Never filled** = it did not come back, so there was no purchase and there is no return: those are the signals that ran away, and nobody knows on the day which ones they will be. MAE is the worst print against the price paid, to the end of the same 20 sessions. n, the T1 hits and the stalls count every signal, filled or not (0 of them still waiting when the data ends). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 254 A+ signals showed A+ on that day's card.

| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1870 | 1580 | 290 | -95.3% | -61.6% | +44.4% | 44.1% | 8.8 | -134.5% |
| tier A+ | 254 | 212 | 42 | -1.9% | +0.3% | +66.4% | 44.9% | 8.6 | -29.6% |
| tier A | 1177 | 985 | 192 | -152.0% | -152.7% | +4.5% | 45.3% | 9.0 | -202.3% |
| long | 1013 | 858 | 155 | -0.8% | +62.8% | +259.5% | 46.4% | 7.3 | -15.8% |
| short | 857 | 722 | 135 | -207.5% | -208.6% | -208.7% | 41.4% | 10.7 | -275.7% |
| liquid | 1576 | 1327 | 249 | -0.2% | -0.3% | -1.2% | 45.4% | 8.7 | -16.7% |
| illiquid | 294 | 253 | 41 | -594.0% | -382.0% | +281.8% | 37.4% | 9.8 | -752.5% |
| price >= $1 | 884 | 740 | 144 | +0.1% | -0.8% | -1.6% | 45.0% | 8.5 | -15.2% |
| cents (<$1) | 986 | 840 | 146 | -179.3% | -115.1% | +84.9% | 43.3% | 9.2 | -239.7% |
| in-sample | 1180 | 991 | 189 | -152.5% | -98.5% | +70.1% | 44.7% | 9.1 | -191.0% |
| out-of-sample | 690 | 589 | 101 | +1.0% | +0.9% | +0.0% | 43.0% | 8.4 | -39.6% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 758 | 55.3% | +630.0R | -292.7R | **+337.2R** | +0.445R | 2.15 | $+161,882 |
| long A+/A, stop at the worst print | 758 | 55.3% | +630.0R | -359.8R | **+270.1R** | +0.356R | 1.75 | $+153,013 |
| long A+/A, engine-native close exits | 758 | 57.0% | +643.1R | -317.3R | **+325.8R** | +0.430R | 2.03 | $+161,494 |
| long A+/A, liquid only | 631 | 56.9% | +306.8R | -234.6R | **+72.2R** | +0.114R | 1.31 | $+11,195 |
| short A+/A | 673 | 55.0% | +257.6R | -271.7R | **-14.2R** | -0.021R | 0.95 | $-730,452 |
| bullish A+ | 130 | 53.1% | +283.0R | -54.4R | **+228.6R** | +1.758R | 5.2 | $+143,248 |
| bullish A | 628 | 55.7% | +347.0R | -238.3R | **+108.7R** | +0.173R | 1.46 | $+18,634 |
| bullish Watch | 255 | 45.1% | +2876.9R | -118.3R | **+2758.6R** | +10.818R | 24.31 | $+422,824 |
| bearish A+ | 124 | 56.5% | +50.0R | -46.8R | **+3.2R** | +0.026R | 1.07 | $-1,299 |
| bearish A | 549 | 54.6% | +207.6R | -224.9R | **-17.3R** | -0.032R | 0.92 | $-729,153 |
| bearish Watch | 184 | 59.8% | +79.3R | -64.5R | **+14.8R** | +0.081R | 1.23 | $-344 |
| exit: t1 | 863 | 100.0% | +3775.9R | 0.0R | **+3775.9R** | +4.375R | — | $+704,299 |
| exit: stop | 642 | 0.0% | +0.0R | -659.3R | **-659.3R** | -1.027R | 0.0 | $-839,188 |
| exit: engine_end | 350 | 42.0% | +67.2R | -84.8R | **-17.6R** | -0.050R | 0.79 | $-10,483 |
| exit: eod | 15 | 26.7% | +0.6R | -3.2R | **-2.6R** | -0.172R | 0.2 | $-718 |

## Baselines (same tickers, same window)
- The signals' own orders put down again on random later days (20 a signal, within 250 sessions of it, seeded: same share, side and distance from the close, filled by the same rule; 6865 of 36742 never filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -48.6% · fwd 10: -60.6% · fwd 20: -24.6%
- The long ones of those, to compare with the **long** cohort: fwd 5: +38.0% · fwd 10: +61.6% · fwd 20: +146.2%
- The short ones, to compare with the **short** cohort: fwd 5: -158.2% · fwd 10: -216.0% · fwd 20: -239.7%
- Bought at the close of a random day, LONG only (1740 samples, seeded), what these shares did by themselves: fwd 5: +1.4% · fwd 10: +1.8% · fwd 20: +47276.8%
- Buy & hold (136 tickers): +2156.6% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 1742
- Saved capital (hard floor broke first after the stall): 593
- Cut a winner (T1 was still consumed first): 402
- Neither within the tracking window: 747

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.
