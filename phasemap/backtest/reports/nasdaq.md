# PhaseMap backtest — NASDAQ

Generated 2026-12-20 · ruleset v1.3.1 · universe 1407 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1458 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 12499 | +0.7% | +1.5% | +2.0% | 41.0% | 9.7 | -8.7% |
| tier A+ | 1458 | +0.1% | +0.8% | +0.8% | 39.3% | 9.6 | -8.5% |
| tier A | 6928 | +0.7% | +1.6% | +2.1% | 40.8% | 9.9 | -8.8% |
| long | 5785 | +1.0% | +2.4% | +3.8% | 43.5% | 9.2 | -8.1% |
| short | 6714 | +0.3% | +0.8% | +0.4% | 38.8% | 10.1 | -9.2% |
| liquid | 11553 | +0.7% | +1.6% | +2.1% | 41.8% | 9.7 | -8.8% |
| illiquid | 946 | +0.4% | +0.7% | +1.2% | 31.0% | 9.8 | -7.5% |
| price >= $1 | 12460 | +0.6% | +1.5% | +2.0% | 41.0% | 9.7 | -8.6% |
| cents (<$1) | 39 | +4.1% | +1.9% | +5.5% | 41.0% | 7.4 | -23.3% |
| in-sample | 8542 | +0.8% | +1.8% | +2.5% | 41.7% | 9.8 | -8.4% |
| out-of-sample | 3957 | +0.3% | +0.9% | +1.0% | 39.4% | 9.4 | -9.4% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3958 | 54.4% | +1676.6R | -1569.5R | **+107.1R** | +0.027R | 1.07 | $+25,596 |
| long A+/A, stop at the worst print | 3958 | 54.4% | +1676.6R | -1867.7R | **-191.0R** | -0.048R | 0.9 | $-740 |
| long A+/A, engine-native close exits | 3958 | 56.8% | +1768.3R | -1623.6R | **+144.8R** | +0.037R | 1.09 | $+30,347 |
| long A+/A, liquid only | 3639 | 55.2% | +1558.7R | -1412.0R | **+146.7R** | +0.040R | 1.1 | $+27,166 |
| short A+/A | 4390 | 49.9% | +1713.4R | -2054.2R | **-340.8R** | -0.078R | 0.83 | $-38,352 |
| bullish A+ | 684 | 50.6% | +263.9R | -300.4R | **-36.5R** | -0.053R | 0.88 | $-1,926 |
| bullish A | 3274 | 55.2% | +1412.7R | -1269.1R | **+143.6R** | +0.044R | 1.11 | $+27,523 |
| bullish Watch | 1814 | 56.7% | +795.5R | -706.1R | **+89.4R** | +0.049R | 1.13 | $+13,891 |
| bearish A+ | 773 | 46.3% | +259.2R | -373.9R | **-114.7R** | -0.148R | 0.69 | $-8,730 |
| bearish A | 3617 | 50.7% | +1454.2R | -1680.2R | **-226.0R** | -0.062R | 0.87 | $-29,621 |
| bearish Watch | 2284 | 48.8% | +891.9R | -1061.9R | **-170.1R** | -0.074R | 0.84 | $-17,775 |
| exit: t1 | 5351 | 100.0% | +4489.5R | 0.0R | **+4489.5R** | +0.839R | — | $+489,308 |
| exit: stop | 4461 | 0.0% | +0.0R | -4811.9R | **-4811.9R** | -1.079R | 0.0 | $-488,497 |
| exit: engine_end | 2543 | 42.9% | +554.2R | -561.1R | **-6.8R** | -0.003R | 0.99 | $-19,738 |
| exit: eod | 91 | 48.4% | +33.6R | -18.7R | **+14.9R** | +0.164R | 1.8 | $+2,287 |

Not traded: signal on the last bar 3, stop_too_tight 50

## Baselines (same tickers, same window)
- Random entry, LONG only (11716 samples, seeded) — compare with the **long** cohort: fwd 5: +0.4% · fwd 10: +0.9% · fwd 20: +1.5%
- Random entry, signed to the signals' own mix (5002 long / 6714 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.1% · fwd 10: -0.2% · fwd 20: -0.3%
- Buy & hold (1318 tickers): +78.0% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 11313
- Saved capital (hard floor broke first after the stall): 3449
- Cut a winner (T1 was still consumed first): 4698
- Neither within the tracking window: 3166

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
