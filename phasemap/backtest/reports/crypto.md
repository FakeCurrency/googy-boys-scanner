# PhaseMap backtest — CRYPTO

Generated 2026-12-06 · ruleset v1.3.1 · universe 201 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 253 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1813 | -81.2% | -50.9% | +43.5% | 44.5% | 8.7 | -116.8% |
| tier A+ | 253 | +1.1% | +5.6% | +62.9% | 46.2% | 8.2 | -25.2% |
| tier A | 1139 | -129.6% | -129.6% | +8.5% | 45.6% | 8.9 | -174.4% |
| long | 981 | +2.2% | +59.0% | +232.2% | 47.1% | 7.4 | -13.3% |
| short | 832 | -179.9% | -180.8% | -180.1% | 41.3% | 10.4 | -238.5% |
| liquid | 1553 | +2.1% | +2.2% | +3.3% | 45.7% | 8.6 | -14.2% |
| illiquid | 260 | -579.6% | -371.0% | +284.7% | 37.3% | 9.9 | -731.1% |
| price >= $1 | 875 | +2.1% | +2.3% | +3.2% | 45.8% | 8.3 | -12.8% |
| cents (<$1) | 938 | -159.6% | -101.1% | +81.5% | 43.2% | 9.1 | -213.9% |
| in-sample | 1153 | -128.3% | -81.1% | +65.2% | 44.8% | 9.1 | -163.5% |
| out-of-sample | 660 | +2.6% | +3.1% | +4.3% | 43.8% | 8.0 | -34.8% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 732 | 56.3% | +628.3R | -278.1R | **+350.1R** | +0.478R | 2.26 | $+164,216 |
| long A+/A, stop at the worst print | 732 | 56.3% | +628.3R | -342.6R | **+285.7R** | +0.390R | 1.83 | $+155,841 |
| long A+/A, engine-native close exits | 732 | 58.3% | +642.0R | -297.1R | **+344.8R** | +0.471R | 2.16 | $+164,452 |
| long A+/A, liquid only | 613 | 57.3% | +304.1R | -228.7R | **+75.4R** | +0.123R | 1.33 | $+10,253 |
| short A+/A | 659 | 55.7% | +255.4R | -265.2R | **-9.8R** | -0.015R | 0.96 | $-728,668 |
| bullish A+ | 130 | 53.1% | +283.5R | -55.0R | **+228.4R** | +1.757R | 5.15 | $+144,142 |
| bullish A | 602 | 57.0% | +344.8R | -223.1R | **+121.7R** | +0.202R | 1.55 | $+20,074 |
| bullish Watch | 247 | 45.3% | +2875.1R | -116.8R | **+2758.3R** | +11.167R | 24.63 | $+422,964 |
| bearish A+ | 123 | 57.7% | +50.0R | -44.8R | **+5.2R** | +0.042R | 1.12 | $+25 |
| bearish A | 536 | 55.2% | +205.4R | -220.4R | **-15.1R** | -0.028R | 0.93 | $-728,693 |
| bearish Watch | 173 | 60.7% | +73.5R | -58.0R | **+15.5R** | +0.089R | 1.27 | $+423 |
| exit: t1 | 844 | 100.0% | +3763.1R | 0.0R | **+3763.1R** | +4.459R | — | $+700,990 |
| exit: stop | 620 | 0.0% | +0.0R | -637.4R | **-637.4R** | -1.028R | 0.0 | $-833,706 |
| exit: engine_end | 336 | 43.8% | +68.7R | -78.7R | **-10.0R** | -0.030R | 0.87 | $-9,022 |
| exit: eod | 11 | 45.5% | +0.4R | -2.0R | **-1.6R** | -0.148R | 0.2 | $+672 |

Not traded: signal on the last bar 2

## Baselines (same tickers, same window)
- Random entry, LONG only (1676 samples, seeded) — compare with the **long** cohort: fwd 5: +5.8% · fwd 10: +1.9% · fwd 20: +573.7%
- Random entry, signed to the signals' own mix (844 long / 832 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -5.4% · fwd 10: -1.3% · fwd 20: +564.6%
- Buy & hold (133 tickers): +2535.8% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 1681
- Saved capital (hard floor broke first after the stall): 497
- Cut a winner (T1 was still consumed first): 769
- Neither within the tracking window: 415

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
