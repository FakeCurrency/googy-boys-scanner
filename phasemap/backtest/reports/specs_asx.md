# Specs backtest — ASX

Generated 2026-12-06 · engine scanner/spec.py (restored 2026-07-02) · universe 2061 · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1619 | -0.8% | -1.1% | -1.8% | 30.4% | 31.5% | 38.1% | -17.7% |
| grade A+ | 602 | +0.8% | +1.0% | +0.1% | 14.3% | 30.4% | 55.3% | -16.2% |
| grade A | 152 | -2.6% | -4.1% | -6.0% | 13.2% | 39.5% | 47.4% | -17.6% |
| grade B | 865 | -1.6% | -2.0% | -2.4% | 44.6% | 30.9% | 24.5% | -18.7% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1618 | 41.0% | +685.4R | -790.1R | **-104.7R** | -0.065R | $-33,780 |
| ALL SIGNALS, stop at the worst print | 1618 | 41.0% | +685.4R | -889.0R | **-203.6R** | -0.126R | $-52,867 |
| grade A+ | 602 | 34.4% | +345.7R | -301.1R | **+44.6R** | +0.074R | $+5,837 |
| grade A | 151 | 35.8% | +79.2R | -92.0R | **-12.8R** | -0.085R | $-5,468 |
| grade B | 865 | 46.6% | +260.5R | -397.0R | **-136.5R** | -0.158R | $-34,149 |

## Baseline
- Random entry on the same sub-$0.50 universe (1619 samples, seeded): fwd 5: +0.3% · fwd 10: +0.3% · fwd 20: +0.7%

Analysis only — not financial advice.
