# PhaseMap backtest — CRYPTO

Generated 2026-12-13 · ruleset v1.3.1 · universe 201 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 253 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1804 | -81.2% | -51.3% | +43.7% | 44.5% | 8.8 | -117.1% |
| tier A+ | 253 | +1.2% | +5.8% | +63.1% | 46.2% | 8.2 | -25.2% |
| tier A | 1128 | -130.3% | -131.2% | +8.4% | 45.4% | 9.0 | -175.8% |
| long | 978 | +2.3% | +59.3% | +233.7% | 47.1% | 7.5 | -13.2% |
| short | 826 | -180.1% | -182.1% | -181.3% | 41.3% | 10.4 | -240.2% |
| liquid | 1536 | +2.2% | +2.2% | +3.3% | 45.6% | 8.6 | -14.3% |
| illiquid | 268 | -558.0% | -357.0% | +276.2% | 37.7% | 9.8 | -706.5% |
| price >= $1 | 873 | +2.2% | +2.3% | +3.3% | 45.6% | 8.4 | -12.9% |
| cents (<$1) | 931 | -159.4% | -101.7% | +81.9% | 43.4% | 9.1 | -214.9% |
| in-sample | 1160 | -127.5% | -80.7% | +64.8% | 44.9% | 9.1 | -162.5% |
| out-of-sample | 644 | +2.6% | +3.1% | +4.4% | 43.6% | 8.1 | -35.4% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 729 | 55.7% | +623.0R | -277.8R | **+345.2R** | +0.474R | 2.24 | $+163,917 |
| long A+/A, stop at the worst print | 729 | 55.7% | +623.0R | -340.2R | **+282.8R** | +0.388R | 1.83 | $+155,861 |
| long A+/A, engine-native close exits | 729 | 57.5% | +636.2R | -298.6R | **+337.7R** | +0.463R | 2.13 | $+163,755 |
| long A+/A, liquid only | 609 | 56.5% | +298.7R | -228.4R | **+70.4R** | +0.116R | 1.31 | $+9,503 |
| short A+/A | 652 | 55.5% | +254.5R | -262.0R | **-7.5R** | -0.011R | 0.97 | $-728,142 |
| bullish A+ | 129 | 54.3% | +282.9R | -52.7R | **+230.2R** | +1.785R | 5.37 | $+144,101 |
| bullish A | 600 | 56.0% | +340.1R | -225.0R | **+115.0R** | +0.192R | 1.51 | $+19,816 |
| bullish Watch | 249 | 46.2% | +2878.1R | -114.9R | **+2763.2R** | +11.097R | 25.05 | $+423,531 |
| bearish A+ | 124 | 58.9% | +51.5R | -43.8R | **+7.8R** | +0.063R | 1.18 | $+602 |
| bearish A | 528 | 54.7% | +203.0R | -218.2R | **-15.2R** | -0.029R | 0.93 | $-728,743 |
| bearish Watch | 174 | 60.3% | +75.3R | -58.8R | **+16.5R** | +0.095R | 1.28 | $+368 |
| exit: t1 | 843 | 100.0% | +3765.8R | 0.0R | **+3765.8R** | +4.467R | — | $+701,156 |
| exit: stop | 611 | 0.0% | +0.0R | -627.9R | **-627.9R** | -1.028R | 0.0 | $-831,859 |
| exit: engine_end | 332 | 42.8% | +64.7R | -79.3R | **-14.6R** | -0.044R | 0.82 | $-9,119 |
| exit: eod | 18 | 16.7% | +0.5R | -6.2R | **-5.8R** | -0.321R | 0.08 | $-504 |

## Baselines (same tickers, same window)
- Random entry, LONG only (1663 samples, seeded) — compare with the **long** cohort: fwd 5: +1.3% · fwd 10: +216.5% · fwd 20: +219.5%
- Random entry, signed to the signals' own mix (837 long / 826 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.4% · fwd 10: -212.4% · fwd 20: -187.3%
- Buy & hold (130 tickers): +2193.8% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 1679
- Saved capital (hard floor broke first after the stall): 496
- Cut a winner (T1 was still consumed first): 770
- Neither within the tracking window: 413

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
