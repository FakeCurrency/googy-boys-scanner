# PhaseMap backtest — ASX

Generated 2026-12-20 · ruleset v1.3.1 · universe 2066 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1987 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 15547 | +0.0% | +0.5% | +0.8% | 29.9% | 10.0 | -13.1% |
| tier A+ | 1987 | -0.2% | +0.1% | +0.4% | 29.1% | 10.4 | -12.0% |
| tier A | 8746 | -0.1% | +0.6% | +0.6% | 30.0% | 10.0 | -13.7% |
| long | 7805 | -0.1% | +0.3% | +0.8% | 28.7% | 8.7 | -11.9% |
| short | 7742 | +0.1% | +0.8% | +0.8% | 31.0% | 11.1 | -14.2% |
| liquid | 4401 | +1.0% | +1.6% | +2.2% | 41.0% | 9.2 | -8.4% |
| illiquid | 11146 | -0.4% | +0.1% | +0.2% | 25.5% | 10.5 | -14.9% |
| price >= $1 | 4924 | +0.5% | +0.8% | +1.1% | 38.6% | 9.0 | -6.7% |
| cents (<$1) | 10623 | -0.2% | +0.4% | +0.7% | 25.8% | 10.6 | -16.0% |
| in-sample | 10743 | +0.0% | +0.7% | +1.0% | 30.1% | 10.1 | -12.5% |
| out-of-sample | 4804 | -0.1% | +0.2% | +0.3% | 29.4% | 9.7 | -14.3% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 5323 | 38.2% | +1870.2R | -2683.8R | **-813.6R** | -0.153R | 0.7 | $-119,099 |
| long A+/A, stop at the worst print | 5323 | 38.2% | +1870.2R | -3125.7R | **-1255.5R** | -0.236R | 0.6 | $-168,307 |
| long A+/A, engine-native close exits | 5323 | 40.1% | +1949.0R | -2793.9R | **-845.0R** | -0.159R | 0.7 | $-118,611 |
| long A+/A, liquid only | 1309 | 52.9% | +531.4R | -536.6R | **-5.2R** | -0.004R | 0.99 | $-2,385 |
| short A+/A | 5376 | 47.7% | +1911.9R | -2520.0R | **-608.1R** | -0.113R | 0.76 | $-91,721 |
| bullish A+ | 938 | 38.8% | +297.3R | -475.3R | **-178.0R** | -0.190R | 0.63 | $-30,823 |
| bullish A | 4385 | 38.1% | +1572.8R | -2208.5R | **-635.6R** | -0.145R | 0.71 | $-88,276 |
| bullish Watch | 2450 | 38.2% | +946.9R | -1247.7R | **-300.8R** | -0.123R | 0.76 | $-50,032 |
| bearish A+ | 1047 | 47.0% | +338.8R | -468.1R | **-129.4R** | -0.124R | 0.72 | $-18,062 |
| bearish A | 4329 | 47.8% | +1573.1R | -2051.8R | **-478.7R** | -0.111R | 0.77 | $-73,659 |
| bearish Watch | 2336 | 47.1% | +864.0R | -1075.8R | **-211.7R** | -0.091R | 0.8 | $-23,252 |
| exit: t1 | 4909 | 100.0% | +4686.2R | 0.0R | **+4686.2R** | +0.955R | — | $+682,976 |
| exit: stop | 5800 | 0.0% | +0.0R | -6458.8R | **-6458.8R** | -1.114R | 0.0 | $-880,429 |
| exit: engine_end | 4613 | 36.0% | +845.7R | -1040.6R | **-194.8R** | -0.042R | 0.81 | $-91,047 |
| exit: eod | 163 | 41.7% | +61.0R | -27.8R | **+33.2R** | +0.204R | 2.19 | $+4,396 |

Not traded: signal on the last bar 14, stop_too_tight 48

## Baselines (same tickers, same window)
- Random entry, LONG only (14925 samples, seeded) — compare with the **long** cohort: fwd 5: +0.3% · fwd 10: +0.3% · fwd 20: +0.8%
- Random entry, signed to the signals' own mix (7183 long / 7742 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.1% · fwd 10: -0.0% · fwd 20: +0.0%
- Buy & hold (1788 tickers): +21.1% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 13859
- Saved capital (hard floor broke first after the stall): 4117
- Cut a winner (T1 was still consumed first): 4328
- Neither within the tracking window: 5414

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
