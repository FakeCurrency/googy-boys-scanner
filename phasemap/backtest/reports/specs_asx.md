# Specs backtest — ASX

Generated 2026-11-29 · engine scanner/spec.py (restored 2026-07-02) · universe 2058 · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1310 | -0.9% | -0.4% | -0.3% | 34.2% | 31.1% | 34.7% | -17.9% |
| grade A+ | 458 | -0.8% | +0.7% | -0.6% | 11.6% | 37.1% | 51.3% | -17.8% |
| grade A | 90 | +0.2% | +1.0% | +4.7% | 12.2% | 37.8% | 50.0% | -14.8% |
| grade B | 762 | -1.1% | -1.2% | -0.6% | 50.4% | 26.6% | 23.0% | -18.4% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1310 | 43.1% | +505.8R | -641.0R | **-135.2R** | -0.103R | $-23,880 |
| ALL SIGNALS, stop at the worst print | 1310 | 43.1% | +505.8R | -723.0R | **-217.2R** | -0.166R | $-40,817 |
| grade A+ | 458 | 30.6% | +217.9R | -282.3R | **-64.4R** | -0.141R | $-7,935 |
| grade A | 90 | 30.0% | +41.8R | -51.7R | **-9.9R** | -0.111R | $-2,058 |
| grade B | 762 | 52.2% | +246.1R | -306.9R | **-60.8R** | -0.080R | $-13,886 |

## Baseline
- Random entry on the same sub-$0.50 universe (1310 samples, seeded): fwd 5: +0.3% · fwd 10: +0.8% · fwd 20: +1.7%

Analysis only — not financial advice.
