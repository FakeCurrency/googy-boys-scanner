# Specs backtest — ASX

Generated 2026-12-23 · engine scanner/spec.py (restored 2026-07-02) · universe 2064 (1848 had data) · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9765 | -1.3% | -1.3% | -1.2% | 30.0% | 31.4% | 38.6% | -17.9% |
| grade A+ | 2423 | -0.0% | -0.0% | +0.9% | 11.6% | 28.6% | 59.8% | -17.2% |
| grade A | 1794 | -0.3% | +0.0% | +0.9% | 14.0% | 37.8% | 48.1% | -16.1% |
| grade B | 5548 | -2.1% | -2.3% | -2.8% | 43.3% | 30.5% | 26.2% | -18.8% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9749 | 41.2% | +3989.3R | -4861.4R | **-872.1R** | -0.089R | $-233,311 |
| ALL SIGNALS, stop at the worst print | 9749 | 41.2% | +3989.3R | -5502.6R | **-1513.3R** | -0.155R | $-354,010 |
| grade A+ | 2421 | 34.2% | +1211.5R | -1271.3R | **-59.8R** | -0.025R | $-8,237 |
| grade A | 1787 | 34.9% | +1064.0R | -1034.7R | **+29.3R** | +0.016R | $+5,087 |
| grade B | 5541 | 46.3% | +1713.8R | -2555.4R | **-841.6R** | -0.152R | $-230,160 |

## Baseline
- Random entry on the same sub-$0.50 universe (9765 samples, seeded): fwd 5: +1.6% · fwd 10: +2.5% · fwd 20: +4.5%
