# PhaseMap backtest — NASDAQ

Generated 2026-11-29 · ruleset v1.3.1 · universe 1420 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 1449 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 12547 | +0.7% | +1.5% | +2.0% | 40.7% | 9.6 | -8.6% |
| tier A+ | 1449 | +0.2% | +0.9% | +1.0% | 39.4% | 9.7 | -8.5% |
| tier A | 6951 | +0.7% | +1.6% | +2.1% | 40.5% | 9.8 | -8.8% |
| long | 5806 | +1.0% | +2.4% | +3.9% | 43.3% | 9.2 | -8.1% |
| short | 6741 | +0.4% | +0.8% | +0.3% | 38.4% | 10.0 | -9.2% |
| liquid | 11599 | +0.7% | +1.6% | +2.0% | 41.4% | 9.6 | -8.7% |
| illiquid | 948 | +0.4% | +0.8% | +1.4% | 31.3% | 9.6 | -7.6% |
| price >= $1 | 12498 | +0.7% | +1.5% | +2.0% | 40.7% | 9.6 | -8.6% |
| cents (<$1) | 49 | +4.2% | +2.4% | +6.2% | 40.8% | 6.8 | -21.1% |
| in-sample | 8676 | +0.8% | +1.8% | +2.5% | 41.5% | 9.8 | -8.3% |
| out-of-sample | 3871 | +0.3% | +0.9% | +0.9% | 38.8% | 9.1 | -9.3% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 3951 | 54.3% | +1673.1R | -1565.3R | **+107.8R** | +0.027R | 1.07 | $+23,247 |
| long A+/A, stop at the worst print | 3951 | 54.3% | +1673.1R | -1859.1R | **-186.0R** | -0.047R | 0.9 | $-2,792 |
| long A+/A, engine-native close exits | 3951 | 56.8% | +1771.6R | -1611.9R | **+159.7R** | +0.040R | 1.1 | $+28,605 |
| long A+/A, liquid only | 3633 | 55.1% | +1541.0R | -1413.3R | **+127.7R** | +0.035R | 1.09 | $+24,213 |
| short A+/A | 4410 | 49.8% | +1694.2R | -2061.7R | **-367.5R** | -0.083R | 0.82 | $-39,109 |
| bullish A+ | 686 | 50.6% | +267.3R | -297.2R | **-29.9R** | -0.044R | 0.9 | $-531 |
| bullish A | 3265 | 55.1% | +1405.8R | -1268.1R | **+137.7R** | +0.042R | 1.11 | $+23,778 |
| bullish Watch | 1840 | 56.5% | +798.5R | -725.8R | **+72.7R** | +0.040R | 1.1 | $+11,197 |
| bearish A+ | 761 | 46.5% | +257.1R | -369.5R | **-112.4R** | -0.148R | 0.7 | $-8,544 |
| bearish A | 3649 | 50.5% | +1437.2R | -1692.2R | **-255.1R** | -0.070R | 0.85 | $-30,565 |
| bearish Watch | 2289 | 48.4% | +877.0R | -1065.9R | **-188.9R** | -0.083R | 0.82 | $-16,736 |
| exit: t1 | 5321 | 100.0% | +4444.6R | 0.0R | **+4444.6R** | +0.835R | — | $+486,684 |
| exit: stop | 4481 | 0.0% | +0.0R | -4836.3R | **-4836.3R** | -1.079R | 0.0 | $-490,483 |
| exit: engine_end | 2525 | 43.1% | +551.2R | -555.3R | **-4.2R** | -0.002R | 0.99 | $-18,813 |
| exit: eod | 163 | 49.1% | +47.1R | -27.0R | **+20.0R** | +0.123R | 1.74 | $+1,212 |

Not traded: signal on the last bar 2, stop_too_tight 55

## Baselines (same tickers, same window)
- Random entry, LONG only (11682 samples, seeded) — compare with the **long** cohort: fwd 5: +0.4% · fwd 10: +1.2% · fwd 20: +1.9%
- Random entry, signed to the signals' own mix (4941 long / 6741 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: +0.1% · fwd 10: +0.5% · fwd 20: +0.4%
- Buy & hold (1325 tickers): +67.9% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 11351
- Saved capital (hard floor broke first after the stall): 3448
- Cut a winner (T1 was still consumed first): 4654
- Neither within the tracking window: 3249

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
