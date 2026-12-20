# PhaseMap backtest — CRYPTO

Generated 2026-12-20 · ruleset v1.3.1 · universe 201 tickers · history period 5y · zero-lookahead replay through the production SetupEngine.

> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance prototype feed, which has NO delisted-stock history. Every statistic below is computed on survivors only and is therefore optimistic. Do not publish these numbers; re-run on a provider with delisted data (Norgate/EODHD) first.

A **signal** is a displacement confirmation (state DISPLACED). Forward returns are measured from the FILL, counted from the session it filled: the entry-zone midpoint when price traded back through it within 20 sessions, otherwise the signal-bar close (a gapper nobody could buy at the mid). "T1 hit" means the first target zone was CONSUMED within 20 sessions before any hard invalidation.

Tier = the tier a card wears from its first RUNNING session. Anchor context (the A+ condition) is evaluated from the bar after displacement, so the displacement-day card shows A or Watch: 0 of 242 A+ signals showed A+ on that day's card.

| cohort | n | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1809 | -81.2% | -51.2% | +43.3% | 44.4% | 8.8 | -117.1% |
| tier A+ | 242 | -0.3% | +2.3% | +61.3% | 45.0% | 8.4 | -26.1% |
| tier A | 1144 | -128.7% | -128.8% | +8.7% | 45.5% | 9.0 | -173.8% |
| long | 982 | +2.3% | +58.4% | +233.0% | 46.9% | 7.4 | -13.3% |
| short | 827 | -179.7% | -180.6% | -180.9% | 41.5% | 10.5 | -240.1% |
| liquid | 1538 | +2.1% | +2.3% | +3.4% | 45.8% | 8.6 | -14.3% |
| illiquid | 271 | -552.2% | -352.9% | +268.7% | 36.5% | 9.8 | -699.7% |
| price >= $1 | 838 | +1.9% | +1.7% | +2.7% | 45.8% | 8.5 | -12.7% |
| cents (<$1) | 971 | -153.1% | -97.0% | +78.7% | 43.3% | 9.0 | -207.1% |
| in-sample | 1155 | -128.3% | -81.2% | +65.1% | 44.8% | 9.1 | -163.5% |
| out-of-sample | 654 | +2.7% | +2.4% | +3.4% | 43.9% | 8.2 | -34.9% |

## R model — what trading the signals earned

Entry = signal close; risk = entry to the INVALIDATION_HARD floor; house fill: the floor is a resting stop (filled at the floor or a gapped open); T1 consumed and the engine dropping the setup exit at that close; end of data marks at the last close; house costs, both legs market fills; second column: stops at the bar's worst print; reference: engine-native close-only exits (DEAD = a close through the floor). Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |
|---|---|---|---|---|---|---|---|---|
| **long A+/A (headline)** | 733 | 55.7% | +621.5R | -280.9R | **+340.6R** | +0.465R | 2.21 | $+161,880 |
| long A+/A, stop at the worst print | 733 | 55.7% | +621.5R | -344.9R | **+276.6R** | +0.377R | 1.8 | $+153,593 |
| long A+/A, engine-native close exits | 733 | 57.6% | +636.8R | -300.2R | **+336.6R** | +0.459R | 2.12 | $+162,389 |
| long A+/A, liquid only | 613 | 57.1% | +300.1R | -228.0R | **+72.1R** | +0.118R | 1.32 | $+10,273 |
| short A+/A | 652 | 55.4% | +248.2R | -262.9R | **-14.7R** | -0.023R | 0.94 | $-730,549 |
| bullish A+ | 124 | 52.4% | +280.4R | -52.3R | **+228.2R** | +1.840R | 5.36 | $+142,783 |
| bullish A | 609 | 56.3% | +341.0R | -228.6R | **+112.4R** | +0.185R | 1.49 | $+19,098 |
| bullish Watch | 247 | 46.2% | +2878.0R | -114.1R | **+2763.9R** | +11.190R | 25.23 | $+424,012 |
| bearish A+ | 118 | 55.9% | +47.3R | -46.1R | **+1.2R** | +0.010R | 1.03 | $-2,018 |
| bearish A | 534 | 55.2% | +200.9R | -216.8R | **-15.9R** | -0.030R | 0.93 | $-728,530 |
| bearish Watch | 175 | 60.0% | +73.7R | -59.9R | **+13.8R** | +0.079R | 1.23 | $-51 |
| exit: t1 | 842 | 100.0% | +3756.7R | 0.0R | **+3756.7R** | +4.462R | — | $+700,270 |
| exit: stop | 616 | 0.0% | +0.0R | -632.8R | **-632.8R** | -1.027R | 0.0 | $-833,393 |
| exit: engine_end | 334 | 41.9% | +62.8R | -81.9R | **-19.1R** | -0.057R | 0.77 | $-11,286 |
| exit: eod | 15 | 40.0% | +1.8R | -3.1R | **-1.2R** | -0.082R | 0.6 | $-299 |

Not traded: signal on the last bar 2

## Baselines (same tickers, same window)
- Random entry, LONG only (1692 samples, seeded) — compare with the **long** cohort: fwd 5: +0.6% · fwd 10: +31.4% · fwd 20: +40.7%
- Random entry, signed to the signals' own mix (865 long / 827 short) — compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: fwd 5: -0.3% · fwd 10: +29.9% · fwd 20: +32.4%
- Buy & hold (129 tickers): +2399.7% mean total return over the replay window

## The 50% rule, measured
- Signals that stalled (momentum zone touched): 1681
- Saved capital (hard floor broke first after the stall): 500
- Cut a winner (T1 was still consumed first): 765
- Neither within the tracking window: 416

In-sample = signals before 2025-07-01; out-of-sample = after. If a cohort doesn't beat the baselines out-of-sample, the spec says cut it and note it here.

Analysis only — not financial advice.
