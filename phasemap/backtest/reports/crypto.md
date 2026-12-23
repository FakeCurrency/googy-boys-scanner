# PhaseMap backtest — CRYPTO

Generated 2026-12-23 · ruleset v1.4.0 · universe 201 tickers (147 had data) · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Only a provider with delisted data (Norgate/EODHD) would fix that.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: price has to trade back to the entry-zone midpoint within 20 sessions, and the price paid is that level, or the session's open when it opened through it. **Never filled** = it did not come back, so there was no purchase and there is no return: those are the signals that ran away, and nobody knows on the day which ones they will be. MAE is the worst print against the price paid, to the end of the same 20 sessions. n, the T1 hits and the stalls count every signal, filled or not (3 of them still waiting when the data ends). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 257 A+ signals showed A+ on that day's card.

| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1895 | 1596 | 296 | -94.5% | -61.1% | +44.2% | 44.3% | 8.8 | -133.2% |
| tier A+ | 257 | 213 | 44 | -1.9% | +0.3% | +66.4% | 45.1% | 8.5 | -29.3% |
| tier A | 1194 | 998 | 194 | -150.3% | -150.8% | +4.4% | 45.3% | 9.0 | -199.8% |
| long | 1028 | 868 | 158 | -0.8% | +62.0% | +257.6% | 46.5% | 7.3 | -15.5% |
| short | 867 | 728 | 138 | -205.8% | -207.0% | -208.2% | 41.8% | 10.5 | -273.5% |
| liquid | 1600 | 1342 | 255 | -0.1% | -0.4% | -1.1% | 45.6% | 8.6 | -16.5% |
| illiquid | 295 | 254 | 41 | -591.7% | -380.6% | +282.0% | 37.6% | 9.7 | -749.6% |
| price >= $1 | 896 | 748 | 147 | +0.2% | -0.6% | -1.1% | 45.2% | 8.4 | -14.7% |
| cents (<$1) | 999 | 848 | 149 | -178.1% | -114.5% | +84.4% | 43.5% | 9.1 | -237.7% |
| in-sample | 1190 | 998 | 192 | -151.4% | -97.9% | +69.5% | 44.8% | 9.1 | -189.9% |
| out-of-sample | 705 | 598 | 104 | +1.1% | +0.9% | +0.4% | 43.5% | 8.3 | -38.6% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 770 | 54.9% | +635.0R | -301.6R | **+333.4R** | +0.433R | 2.11 | $+160,692 |
| long A+/A, stop at the worst print | 770 | 54.9% | +635.0R | -368.5R | **+266.5R** | +0.346R | 1.72 | $+151,918 |
| long A+/A, engine-native close exits | 770 | 56.9% | +650.3R | -323.4R | **+326.8R** | +0.424R | 2.01 | $+160,771 |
| long A+/A, liquid only | 643 | 56.5% | +311.9R | -243.5R | **+68.3R** | +0.106R | 1.28 | $+10,005 |
| short A+/A | 681 | 55.7% | +262.5R | -270.8R | **-8.2R** | -0.012R | 0.97 | $-729,966 |
| bullish A+ | 132 | 53.0% | +283.6R | -55.7R | **+227.9R** | +1.726R | 5.09 | $+143,470 |
| bullish A | 638 | 55.3% | +351.4R | -245.9R | **+105.5R** | +0.165R | 1.43 | $+17,222 |
| bullish Watch | 258 | 46.5% | +2878.9R | -117.3R | **+2761.5R** | +10.704R | 24.53 | $+423,653 |
| bearish A+ | 125 | 57.6% | +51.7R | -46.5R | **+5.2R** | +0.042R | 1.11 | $-1,035 |
| bearish A | 556 | 55.2% | +210.8R | -224.2R | **-13.5R** | -0.024R | 0.94 | $-728,931 |
| bearish Watch | 186 | 59.7% | +79.9R | -65.7R | **+14.2R** | +0.077R | 1.22 | $+228 |
| exit: t1 | 878 | 100.0% | +3786.1R | 0.0R | **+3786.1R** | +4.312R | — | $+705,539 |
| exit: stop | 649 | 0.0% | +0.0R | -666.9R | **-666.9R** | -1.028R | 0.0 | $-838,908 |
| exit: engine_end | 352 | 42.9% | +69.7R | -83.7R | **-14.0R** | -0.040R | 0.83 | $-10,756 |
| exit: eod | 16 | 25.0% | +0.5R | -4.7R | **-4.2R** | -0.266R | 0.1 | $-1,267 |

## Baselines (same tickers, same window)
- The signals' own orders put down again on random later days (20 a signal, within 250 sessions of it, seeded: same share, side and distance from the close, filled by the same rule; 6895 of 37276 never filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +73.2% · fwd 10: -13.4% · fwd 20: -102.9%
- The long ones of those, to compare with the **long** cohort: fwd 5: +193.4% · fwd 10: +42.8% · fwd 20: +95.8%
- The short ones, to compare with the **short** cohort: fwd 5: -80.0% · fwd 10: -84.6% · fwd 20: -352.3%
- Bought at the close of a random day, LONG only (1767 samples, seeded), what these shares did by themselves: fwd 5: +1.4% · fwd 10: +2.4% · fwd 20: +48262.9%
- Buy & hold (137 tickers): +2063.4% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 1760
- Saved capital (hard floor broke first after the stall): 599
- Cut a winner (T1 was still consumed first): 408
- Neither within the tracking window: 753

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.
