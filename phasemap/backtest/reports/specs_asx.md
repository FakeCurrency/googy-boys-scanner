# Specs backtest — ASX

Generated 2026-12-13 · engine scanner/spec.py (restored 2026-07-02) · universe 2061 · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 5583 | -1.1% | -1.1% | -1.1% | 30.5% | 30.9% | 38.6% | -17.8% |
| grade A+ | 2087 | -0.1% | +0.1% | +0.9% | 12.7% | 31.6% | 55.7% | -17.0% |
| grade A | 508 | -0.9% | -0.8% | -1.1% | 15.0% | 37.8% | 47.2% | -15.2% |
| grade B | 2988 | -1.8% | -2.0% | -2.4% | 45.5% | 29.2% | 25.2% | -18.7% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 5576 | 41.8% | +2342.8R | -2751.0R | **-408.2R** | -0.073R | $-109,228 |
| ALL SIGNALS, stop at the worst print | 5576 | 41.8% | +2342.8R | -3127.3R | **-784.5R** | -0.141R | $-177,389 |
| grade A+ | 2085 | 35.3% | +1143.8R | -1122.2R | **+21.6R** | +0.010R | $+9,390 |
| grade A | 506 | 34.6% | +302.0R | -293.9R | **+8.2R** | +0.016R | $-5,091 |
| grade B | 2985 | 47.6% | +897.0R | -1335.0R | **-438.0R** | -0.147R | $-113,526 |

## Baseline
- Random entry on the same sub-$0.50 universe (5583 samples, seeded): fwd 5: +0.1% · fwd 10: +9.2% · fwd 20: +9.4%

Analysis only — not financial advice.
