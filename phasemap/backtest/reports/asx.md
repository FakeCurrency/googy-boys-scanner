# PhaseMap backtest — ASX

Generated 2026-12-28 · ruleset v1.4.1 · universe 2063 tickers (1847 had data) · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Only a provider with delisted data (Norgate/EODHD) would fix that.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: price has to trade back to the entry-zone midpoint within 20 sessions, and the price paid is that level, or the session's open when it opened through it. **Never filled** = it did not come back, so there was no purchase and there is no return: those are the signals that ran away, and nobody knows on the day which ones they will be. MAE is the worst print against the price paid, to the end of the same 20 sessions. n, the T1 hits and the stalls count every signal, filled or not (47 of them still waiting when the data ends). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1989 A+ signals showed A+ on that day's card.

| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 15504 | 13655 | 1802 | +0.9% | +1.0% | +0.9% | 30.1% | 9.9 | -12.7% |
| tier A+ | 1989 | 1737 | 246 | +0.4% | +0.3% | +0.3% | 29.3% | 10.4 | -11.8% |
| tier A | 8712 | 7669 | 1019 | +1.0% | +1.2% | +0.8% | 30.3% | 9.9 | -13.2% |
| long | 7793 | 7013 | 755 | +1.2% | +1.1% | +1.3% | 28.9% | 8.6 | -11.2% |
| short | 7711 | 6642 | 1047 | +0.7% | +0.9% | +0.4% | 31.3% | 11.0 | -14.2% |
| liquid | 4381 | 3747 | 621 | +0.4% | +0.6% | +0.7% | 41.1% | 9.1 | -9.2% |
| illiquid | 11123 | 9908 | 1181 | +1.1% | +1.2% | +1.0% | 25.8% | 10.4 | -14.0% |
| price >= $1 | 4884 | 4253 | 618 | +0.3% | +0.3% | +0.3% | 39.0% | 8.9 | -7.0% |
| cents (<$1) | 10620 | 9402 | 1184 | +1.2% | +1.3% | +1.2% | 26.0% | 10.5 | -15.2% |
| in-sample | 10663 | 9393 | 1270 | +1.1% | +1.2% | +1.1% | 30.4% | 10.0 | -12.0% |
| out-of-sample | 4841 | 4262 | 532 | +0.7% | +0.6% | +0.3% | 29.4% | 9.7 | -14.1% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 5306 | 38.7% | +1861.2R | -2643.8R | **-782.5R** | -0.147R | 0.7 | $-115,289 |
| long A+/A, stop at the worst print | 5306 | 38.7% | +1861.2R | -3068.7R | **-1207.4R** | -0.228R | 0.61 | $-163,372 |
| long A+/A, engine-native close exits | 5306 | 40.6% | +1942.8R | -2746.9R | **-804.0R** | -0.152R | 0.71 | $-114,201 |
| long A+/A, liquid only | 1290 | 53.3% | +514.7R | -521.5R | **-6.8R** | -0.005R | 0.99 | $-3,376 |
| short A+/A | 5359 | 47.8% | +1896.2R | -2505.4R | **-609.2R** | -0.114R | 0.76 | $-92,007 |
| bullish A+ | 942 | 39.0% | +288.8R | -472.6R | **-183.8R** | -0.195R | 0.61 | $-31,198 |
| bullish A | 4364 | 38.7% | +1572.4R | -2171.2R | **-598.8R** | -0.137R | 0.72 | $-84,091 |
| bullish Watch | 2460 | 38.0% | +940.0R | -1257.8R | **-317.8R** | -0.129R | 0.75 | $-52,167 |
| bearish A+ | 1044 | 46.5% | +338.8R | -476.1R | **-137.2R** | -0.131R | 0.71 | $-18,390 |
| bearish A | 4315 | 48.1% | +1557.4R | -2029.3R | **-471.9R** | -0.109R | 0.77 | $-73,618 |
| bearish Watch | 2318 | 47.2% | +868.4R | -1071.0R | **-202.6R** | -0.087R | 0.81 | $-24,929 |
| exit: t1 | 4933 | 100.0% | +4758.9R | 0.0R | **+4758.9R** | +0.965R | — | $+688,088 |
| exit: stop | 5752 | 0.0% | +0.0R | -6410.4R | **-6410.4R** | -1.114R | 0.0 | $-876,724 |
| exit: engine_end | 4598 | 35.8% | +782.2R | -1042.5R | **-260.3R** | -0.057R | 0.75 | $-96,827 |
| exit: eod | 160 | 40.6% | +24.8R | -25.1R | **-0.3R** | -0.002R | 0.99 | $+1,072 |

Not traded: signal on the last bar 7, stop_too_tight 54

## Baselines (same tickers, same window)
- The signals' own orders put down again on random later days (20 a signal, within 250 sessions of it, seeded: same share, side and distance from the close, filled by the same rule; 62458 of 302788 never filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +0.8% · fwd 10: +0.8% · fwd 20: +0.7%
- The long ones of those, to compare with the **long** cohort: fwd 5: +1.2% · fwd 10: +1.3% · fwd 20: +1.3%
- The short ones, to compare with the **short** cohort: fwd 5: +0.3% · fwd 10: +0.2% · fwd 20: -0.0%
- Bought at the close of a random day, LONG only (14895 samples, seeded), what these shares did by themselves: fwd 5: +1.4% · fwd 10: +0.9% · fwd 20: +1.3%
- Buy & hold (1787 tickers): +23.1% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 13767
- Saved capital (hard floor broke first after the stall): 4391
- Cut a winner (T1 was still consumed first): 2623
- Neither within the tracking window: 6753

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.
