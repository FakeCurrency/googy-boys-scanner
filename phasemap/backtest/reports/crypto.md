# PhaseMap backtest — CRYPTO

Generated 2026-11-29 · ruleset v1.3.1 · universe 201 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 259 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1878 | -77.8% | -49.2% | +41.7% | 44.3% | 8.6 | -113.5% |
| tier A+ | 259 | +2.0% | +6.9% | +63.4% | 47.1% | 7.9 | -25.1% |
| tier A | 1180 | -124.5% | -125.4% | +7.9% | 44.9% | 8.8 | -168.9% |
| long | 1020 | +2.4% | +55.8% | +222.8% | 47.0% | 7.3 | -13.4% |
| short | 858 | -172.8% | -173.9% | -173.0% | 41.1% | 10.3 | -232.4% |
| liquid | 1610 | +2.3% | +2.4% | +3.6% | 45.3% | 8.5 | -14.4% |
| illiquid | 268 | -560.0% | -359.4% | +269.6% | 38.4% | 9.3 | -708.3% |
| price >= $1 | 866 | +2.4% | +2.5% | +3.9% | 46.2% | 8.5 | -12.9% |
| cents (<$1) | 1012 | -146.5% | -93.6% | +74.1% | 42.7% | 8.7 | -199.5% |
| in-sample | 1213 | -121.8% | -77.8% | +61.6% | 44.7% | 8.9 | -156.5% |
| out-of-sample | 665 | +2.9% | +3.4% | +4.6% | 43.6% | 8.0 | -34.9% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 759 | 56.3% | +619.0R | -289.2R | **+329.9R** | +0.435R | 2.14 | $+154,849 |
| long A+/A, stop at the worst print | 759 | 56.3% | +619.0R | -355.0R | **+264.1R** | +0.348R | 1.74 | $+146,140 |
| long A+/A, engine-native close exits | 759 | 58.1% | +632.7R | -310.4R | **+322.3R** | +0.425R | 2.04 | $+154,786 |
| long A+/A, liquid only | 638 | 57.1% | +309.8R | -240.7R | **+69.0R** | +0.108R | 1.29 | $+8,971 |
| short A+/A | 680 | 55.3% | +259.4R | -276.1R | **-16.7R** | -0.025R | 0.94 | $-729,186 |
| bullish A+ | 134 | 58.2% | +293.0R | -50.5R | **+242.4R** | +1.809R | 5.8 | $+145,998 |
| bullish A | 625 | 55.8% | +326.1R | -238.6R | **+87.4R** | +0.140R | 1.37 | $+8,851 |
| bullish Watch | 261 | 45.6% | +2882.4R | -120.5R | **+2761.9R** | +10.582R | 23.93 | $+422,980 |
| bearish A+ | 125 | 57.6% | +51.2R | -46.3R | **+4.9R** | +0.039R | 1.11 | $+9 |
| bearish A | 555 | 54.8% | +208.3R | -229.8R | **-21.5R** | -0.039R | 0.91 | $-729,195 |
| bearish Watch | 178 | 59.6% | +78.6R | -62.1R | **+16.5R** | +0.093R | 1.27 | $+797 |
| exit: t1 | 871 | 100.0% | +3768.0R | 0.0R | **+3768.0R** | +4.326R | — | $+696,805 |
| exit: stop | 647 | 0.0% | +0.0R | -664.3R | **-664.3R** | -1.027R | 0.0 | $-838,247 |
| exit: engine_end | 350 | 42.6% | +68.7R | -82.5R | **-13.8R** | -0.039R | 0.83 | $-10,361 |
| exit: eod | 10 | 80.0% | +2.7R | -1.0R | **+1.8R** | +0.176R | 2.82 | $+1,243 |

## Baselines (same tickers, same window)
- Random entry, LONG only (1748 samples, seeded) — compare with the **long** cohort: fwd 5: +17.3% · fwd 10: +15.2% · fwd 20: +14.6%
- Random entry, signed to the signals' own mix (890 long / 858 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +15.4% · fwd 10: +12.9% · fwd 20: +10.6%
- Buy & hold (136 tickers): +2972.9% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 1743
- Saved capital (hard floor broke first after the stall): 524
- Cut a winner (T1 was still consumed first): 792
- Neither within the tracking window: 427

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
