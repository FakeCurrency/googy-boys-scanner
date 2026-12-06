# Specs backtest — NASDAQ

Generated 2026-12-06 · engine scanner/spec.py (restored 2026-07-02) · universe 1412 · period 5y · zero-lookahead slice replay, one signal per fire-streak.

> **LIMITATION — SURVIVORSHIP BIAS:** yfinance has no delisted history. Sub-$0.50 specs delist *constantly* — this cohort is missing its casualties and every number below is optimistic. Directional use only.

A **signal** = the first day a fire-streak passes every mandatory gate (3× volume spike, beaten-down base, breakout, rising 9-SMA, not over-extended). Entry at the signal close; stop/target from the engine's own levels; a bar tagging both counts as a stop (pessimistic).

| cohort | n | fwd 5 | fwd 10 | fwd 20 | target first | stopped | still open | MAE |
|---|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1 | +12.5% | -10.4% | -18.8% | 100.0% | 0.0% | 0.0% | -23.6% |
| grade B | 1 | +12.5% | -10.4% | -18.8% | 100.0% | 0.0% | 0.0% | -23.6% |

## R model — what trading the signals earned

Entry at the signal close, the engine's stop, its one target booked in full (resting limit), stop gap-aware, closed at the close after 40 bars if neither; house costs; a stop under the house minimum is not a trade. Dollars at a flat $1,000 per position.

| cohort | trades | win | R won | R lost | net R | per trade | net $ |
|---|---|---|---|---|---|---|---|
| ALL SIGNALS | 1 | 100.0% | +0.8R | 0.0R | **+0.8R** | +0.760R | $+180 |
| ALL SIGNALS, stop at the worst print | 1 | 100.0% | +0.8R | 0.0R | **+0.8R** | +0.760R | $+180 |
| grade B | 1 | 100.0% | +0.8R | 0.0R | **+0.8R** | +0.760R | $+180 |

## Baseline
- Random entry on the same sub-$0.50 universe (200 samples, seeded): fwd 5: +13.9% · fwd 10: +31.1% · fwd 20: +81.1%

Analysis only — not financial advice.
