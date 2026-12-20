# Specs backtest — ASX

Generated 2026-12-20 · engine scanner/spec.py (restored 2026-07-02) · universe 2066 · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9782 | -1.3% | -1.3% | -1.3% | 30.0% | 31.4% | 38.6% | -17.9% |
| grade A+ | 3661 | +0.1% | +0.2% | +0.9% | 12.4% | 32.1% | 55.5% | -16.9% |
| grade A | 822 | -1.3% | -1.2% | -0.3% | 14.7% | 37.5% | 47.8% | -15.3% |
| grade B | 5299 | -2.2% | -2.4% | -2.9% | 44.5% | 30.0% | 25.5% | -19.0% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 9769 | 41.1% | +3985.9R | -4877.1R | **-891.2R** | -0.091R | $-238,313 |
| ALL SIGNALS, stop at the worst print | 9769 | 41.1% | +3985.9R | -5517.1R | **-1531.3R** | -0.157R | $-358,671 |
| grade A+ | 3656 | 34.3% | +1950.5R | -1997.3R | **-46.7R** | -0.013R | $-2,470 |
| grade A | 819 | 35.7% | +482.2R | -468.6R | **+13.6R** | +0.017R | $-5,510 |
| grade B | 5294 | 46.6% | +1553.1R | -2411.2R | **-858.1R** | -0.162R | $-230,332 |

## Baseline
- Random entry on the same sub-$0.50 universe (9782 samples, seeded): fwd 5: +0.6% · fwd 10: +0.7% · fwd 20: +2.1%

Analysis only — not financial advice.
