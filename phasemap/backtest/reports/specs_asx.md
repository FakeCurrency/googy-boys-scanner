# Specs backtest — ASX

Generated 2026-12-28 · engine scanner/spec.py (restored 2026-07-02) · universe 2063 (1847 had data) · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9760 | -1.3% | -1.3% | -1.2% | 30.1% | 31.3% | 38.6% | -17.9% |
| grade A+ | 2426 | +0.0% | +0.0% | +0.8% | 11.6% | 28.6% | 59.8% | -17.2% |
| grade A | 1791 | -0.3% | +0.0% | +0.9% | 14.1% | 37.7% | 48.2% | -16.1% |
| grade B | 5543 | -2.1% | -2.3% | -2.8% | 43.4% | 30.4% | 26.2% | -18.8% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9747 | 41.2% | +3998.9R | -4846.6R | **-847.6R** | -0.087R | $-227,983 |
| ALL SIGNALS, stop at the worst print | 9747 | 41.2% | +3998.9R | -5486.8R | **-1487.9R** | -0.153R | $-348,389 |
| grade A+ | 2425 | 34.3% | +1218.8R | -1272.1R | **-53.3R** | -0.022R | $-6,858 |
| grade A | 1786 | 34.8% | +1060.6R | -1030.5R | **+30.1R** | +0.017R | $+5,284 |
| grade B | 5536 | 46.4% | +1719.5R | -2543.9R | **-824.4R** | -0.149R | $-226,408 |

## Baseline
- Random entry on the same sub-$0.50 universe (9760 samples, seeded): fwd 5: +0.1% · fwd 10: +0.4% · fwd 20: +1.0%
