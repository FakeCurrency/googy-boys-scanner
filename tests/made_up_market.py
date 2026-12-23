"""Made-up share prices with nothing in them, for proving the four-way test
(scanner/lens_trial_rules.py, lens_trial_score.py) and PhaseMap's replay.

Every step of every price is a fair bet: whatever happened before, the expected
gain of the next step is exactly 0%. The prices still LOOK like shares: a common
market move, busy and quiet stretches, fat-tailed days, gaps overnight, volume
that swells on big days, young listings and trading halts. So a rule that shows
a gain on them is being flattered by the way it is measured, and by nothing else.

Highs and lows are drawn from the exact law of a price moving continuously
between two known points (a Brownian bridge), so a stop or a limit order filled
AT its level is a fair bet too. Taking the highest of a few sampled steps instead
would leave every stop a little too kind. Not a test file: no test_ in its name.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

STEPS = 6                     # steps inside one session


def _bridge_extremes(a, b, sd, rng):
    """(highest, lowest) log price of a continuous path from a to b."""
    gap = (b - a) ** 2
    hi = (a + b + np.sqrt(gap - 2 * sd**2 * np.log(rng.random(a.shape)))) / 2
    lo = (a + b - np.sqrt(gap - 2 * sd**2 * np.log(rng.random(a.shape)))) / 2
    return hi, lo


def market(n_names: int = 60, n_days: int = 900, seed: int = 1, *, end: str = "2026-12-18",
           prefix: str = "N", suffix: str = "", fund: str = "FUND", dollars: float = 3e6,
           halts: bool = True, young: float = 0.15) -> tuple[dict, pd.DataFrame]:
    """({ticker: daily OHLCV frame}, the fund's frame). Same arguments, same prices."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(end=end, periods=n_days)
    # how busy each day is: one slow swing for the whole market, one of each share's own
    def swing(size, keep, kick):
        x = np.zeros((n_days, size))
        z = rng.standard_normal((n_days, size)) * kick
        for t in range(1, n_days):
            x[t] = keep * x[t - 1] + z[t]
        return x
    calm = np.exp(swing(1, 0.98, 0.07))
    own = np.exp(swing(n_names, 0.97, 0.09))
    shock = np.exp(rng.normal(0, 0.40, (n_days, n_names)) - 0.08)       # a few very big days
    level = np.exp(rng.uniform(np.log(0.010), np.log(0.040), n_names))  # a day's usual move
    beta = rng.uniform(0.4, 1.6, n_names)
    mkt_sd = 0.008 * calm[:, 0]
    own_sd = level * calm * own * shock
    # one overnight step and STEPS steps in the session; the shares of the day's variance
    share = np.r_[0.25, np.full(STEPS, 0.75 / STEPS)]
    zm = rng.standard_normal((n_days, STEPS + 1)) * mkt_sd[:, None] * np.sqrt(share)
    fund_steps = zm - (mkt_sd[:, None] ** 2) * share / 2                # fair in simple returns
    frames = {}
    for j in range(n_names):
        sd = own_sd[:, j][:, None] * np.sqrt(share)
        z = rng.standard_normal((n_days, STEPS + 1)) * sd + beta[j] * zm
        var = sd**2 + (beta[j] * mkt_sd[:, None]) ** 2 * share
        path = np.cumsum((z - var / 2).ravel()).reshape(n_days, STEPS + 1)
        o = path[:, 0]                                                  # after the overnight step
        a = path[:, :-1]
        hi, lo = _bridge_extremes(a, path[:, 1:], np.sqrt(var[:, 1:]), rng)
        c = path[:, -1]
        start = float(np.exp(rng.uniform(np.log(0.4), np.log(60.0))))
        usual = dollars * float(np.exp(rng.normal(0, 1.1))) / start
        busy = np.abs(c - np.r_[0.0, c[:-1]]) / np.sqrt(var.sum(1))
        v = usual * np.exp(rng.normal(0, 0.45, n_days)) * (0.5 + busy) ** 1.3
        v *= np.where(rng.random(n_days) < 0.01, rng.uniform(3, 8, n_days), 1.0)
        f = pd.DataFrame({"Open": np.exp(o), "High": np.exp(np.maximum(hi.max(1), o)),
                          "Low": np.exp(np.minimum(lo.min(1), o)), "Close": np.exp(c)},
                         index=days) * start
        f["Volume"] = np.round(v)
        first = 0
        if rng.random() < young:
            first = int(rng.integers(1, max(2, n_days // 2)))
        if halts and rng.random() < 0.3 and n_days > 60:
            # Yahoo's halt: flat bars at the last close with no volume, then the gap
            h0 = int(rng.integers(first + 30, n_days - 12)) if first + 30 < n_days - 12 else None
            if h0:
                h1 = h0 + int(rng.integers(1, 9))
                f.iloc[h0:h1, :4] = float(f["Close"].iloc[h0 - 1])
                f.iloc[h0:h1, 4] = 0.0
        frames[f"{prefix}{j:04d}{suffix}"] = f.iloc[first:]
    fp = np.cumsum(fund_steps.ravel()).reshape(n_days, STEPS + 1)
    fhi, flo = _bridge_extremes(fp[:, :-1], fp[:, 1:], mkt_sd[:, None] * np.sqrt(share[1:]), rng)
    ff = pd.DataFrame({"Open": np.exp(fp[:, 0]), "High": np.exp(np.maximum(fhi.max(1), fp[:, 0])),
                       "Low": np.exp(np.minimum(flo.min(1), fp[:, 0])), "Close": np.exp(fp[:, -1])},
                      index=days) * 100.0
    ff["Volume"] = 1e6
    ff.name = fund
    return frames, ff
