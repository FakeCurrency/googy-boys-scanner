# PhaseMap backtest — ASX

Generated 2026-12-23 · ruleset v1.4.0 · universe 2064 tickers (1848 had data) · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Only a provider with delisted data (Norgate/EODHD) would fix that.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: price has to trade back to the entry-zone midpoint within 20 sessions, and the price paid is that level, or the session's open when it opened through it. **Never filled** = it did not come back, so there was no purchase and there is no return: those are the signals that ran away, and nobody knows on the day which ones they will be. MAE is the worst print against the price paid, to the end of the same 20 sessions. n, the T1 hits and the stalls count every signal, filled or not (50 of them still waiting when the data ends). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1996 A+ signals showed A+ on that day's card.

| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 15535 | 13673 | 1812 | +0.9% | +1.1% | +1.0% | 30.4% | 9.7 | -12.6% |
| tier A+ | 1996 | 1748 | 241 | +0.5% | +0.4% | +0.4% | 30.2% | 10.1 | -11.7% |
| tier A | 8700 | 7660 | 1013 | +1.0% | +1.2% | +0.8% | 30.3% | 9.8 | -13.2% |
| long | 7819 | 7035 | 759 | +1.2% | +1.1% | +1.4% | 29.1% | 8.6 | -11.2% |
| short | 7716 | 6638 | 1053 | +0.7% | +1.0% | +0.5% | 31.7% | 10.8 | -14.1% |
| liquid | 4388 | 3733 | 639 | +0.4% | +0.6% | +0.7% | 41.5% | 9.0 | -9.2% |
| illiquid | 11147 | 9940 | 1173 | +1.2% | +1.2% | +1.1% | 26.0% | 10.2 | -13.9% |
| price >= $1 | 4926 | 4275 | 636 | +0.3% | +0.3% | +0.3% | 39.4% | 8.8 | -7.0% |
| cents (<$1) | 10609 | 9398 | 1176 | +1.2% | +1.4% | +1.2% | 26.2% | 10.4 | -15.2% |
| in-sample | 10700 | 9416 | 1284 | +1.1% | +1.3% | +1.2% | 30.7% | 9.8 | -11.9% |
| out-of-sample | 4835 | 4257 | 528 | +0.7% | +0.6% | +0.3% | 29.6% | 9.5 | -14.2% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 5306 | 38.4% | +1839.4R | -2656.2R | **-816.8R** | -0.154R | 0.69 | $-117,333 |
| long A+/A, stop at the worst print | 5306 | 38.4% | +1839.4R | -3082.1R | **-1242.7R** | -0.234R | 0.6 | $-165,602 |
| long A+/A, engine-native close exits | 5306 | 40.2% | +1922.5R | -2757.7R | **-835.2R** | -0.157R | 0.7 | $-116,292 |
| long A+/A, liquid only | 1287 | 52.7% | +503.5R | -526.9R | **-23.4R** | -0.018R | 0.96 | $-3,880 |
| short A+/A | 5349 | 48.0% | +1907.0R | -2492.8R | **-585.8R** | -0.110R | 0.77 | $-89,542 |
| bullish A+ | 945 | 39.0% | +287.5R | -475.1R | **-187.6R** | -0.199R | 0.61 | $-31,677 |
| bullish A | 4361 | 38.2% | +1551.9R | -2181.1R | **-629.2R** | -0.144R | 0.71 | $-85,656 |
| bullish Watch | 2488 | 38.7% | +962.3R | -1246.2R | **-283.9R** | -0.114R | 0.77 | $-49,205 |
| bearish A+ | 1045 | 47.4% | +346.6R | -471.1R | **-124.5R** | -0.119R | 0.74 | $-17,910 |
| bearish A | 4304 | 48.2% | +1560.4R | -2021.7R | **-461.4R** | -0.107R | 0.77 | $-71,632 |
| bearish Watch | 2331 | 47.4% | +868.3R | -1078.7R | **-210.4R** | -0.090R | 0.8 | $-24,194 |
| exit: t1 | 4959 | 100.0% | +4770.1R | 0.0R | **+4770.1R** | +0.962R | — | $+689,918 |
| exit: stop | 5757 | 0.0% | +0.0R | -6407.6R | **-6407.6R** | -1.113R | 0.0 | $-874,709 |
| exit: engine_end | 4597 | 36.0% | +780.5R | -1039.3R | **-258.8R** | -0.056R | 0.75 | $-95,540 |
| exit: eod | 161 | 38.5% | +26.4R | -26.9R | **-0.5R** | -0.003R | 0.98 | $+59 |

Not traded: signal on the last bar 8, stop_too_tight 53

## Baselines (same tickers, same window)
- The signals' own orders put down again on random later days (20 a signal, within 250 sessions of it, seeded: same share, side and distance from the close, filled by the same rule; 62379 of 303640 never filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +0.8% · fwd 10: +0.8% · fwd 20: +0.8%
- The long ones of those, to compare with the **long** cohort: fwd 5: +1.3% · fwd 10: +1.4% · fwd 20: +1.5%
- The short ones, to compare with the **short** cohort: fwd 5: +0.3% · fwd 10: +0.2% · fwd 20: +0.1%
- Bought at the close of a random day, LONG only (14955 samples, seeded), what these shares did by themselves: fwd 5: +1.4% · fwd 10: +1.3% · fwd 20: +1.3%
- Buy & hold (1788 tickers): +23.3% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 13803
- Saved capital (hard floor broke first after the stall): 4400
- Cut a winner (T1 was still consumed first): 2633
- Neither within the tracking window: 6770

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.
