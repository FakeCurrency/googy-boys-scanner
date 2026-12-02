"""Technical indicators built on pandas OHLCV frames.

Frames are expected to have columns: Open, High, Low, Close, Volume.

THE CANONICAL RECURSIVE KERNELS live here (audit item 6, 2026-12-02):
``recursive_ma`` (Pine ta.ema / ta.rma), ``true_range_values`` (ta.tr(true))
and ``rsi_values`` (ta.rsi). scanner/momentum/ema.py calls them rather than
carrying a second copy; they were moved there verbatim, so the Momentum lens's
bit-identity against its Pine reference (tests/test_momentum_screen.py) still
holds. ``ema``/``rsi``/``atr`` below use them when
``config.INDICATOR_TV_SEED`` is on and keep today's pandas ewm(adjust=False)
first-value seed, bit-for-bit, when it is off.
"""

import numpy as np
import pandas as pd

from . import config


# ---------------------------------------------------------------------------
# canonical kernels (numpy in, numpy out; shared with scanner/momentum/ema.py)
# ---------------------------------------------------------------------------

def _first_valid(v: np.ndarray) -> int:
    """Index of the first non-NaN element, or -1."""
    ok = np.flatnonzero(~np.isnan(v))
    return int(ok[0]) if ok.size else -1


def recursive_ma(v: np.ndarray, period: int, alpha: float, seed: str,
                 rewarm: bool = False) -> np.ndarray:
    """Shared engine for ta.ema / ta.rma.

    Pine seeds both with the SMA of the first `period` values of the source,
    counting from the source's first non-na bar, and returns na before that.
    `seed="first"` reproduces pandas' ewm(adjust=False) instead: seed on the
    first value, no warm-up NaNs. See KNOWN LIMITS.

    An interior NaN (a bar with no price) does NOT poison what follows: the
    output is NaN on that bar only, and the first clean bar after it RESTARTS
    the average at its own raw value (no new warm-up, no carry of the
    pre-gap value). So right after a hole the "EMA" equals that bar's close,
    which can fabricate a fast/slow cross on a direct caller (audit S10).
    prepare_frame() drops such bars before anything is computed, so the
    Momentum screen never feeds this function a hole; any new caller must do
    the same.

    `rewarm=True` (audit item 6 repair, 2026-12-02; used only by the
    INDICATOR_TV_SEED path of ema/rsi/atr below, never by Momentum, whose
    default above is unchanged) is Pine's own rule instead: after a hole the
    average is na, and `na(sum[1]) ? ta.sma(src, length) : ...` re-seeds it
    with the SMA of the last `period` values, so the output stays NaN until
    `period` CONSECUTIVE clean bars have printed and then restarts at their
    mean -- no raw-value spike. Only meaningful with seed="sma".
    """
    n = v.size
    out = np.full(n, np.nan, dtype="float64")
    if period < 1 or n == 0:
        return out
    f = _first_valid(v)
    if f < 0:
        return out
    if seed == "first":
        start = f
        prev = v[f]
        out[f] = prev
    else:
        if n - f < period:
            return out
        start = f + period - 1
        window = v[f:f + period]
        if np.isnan(window).any():
            # A NaN inside the seed window: walk forward to the first clean one.
            for s in range(f, n - period + 1):
                w = v[s:s + period]
                if not np.isnan(w).any():
                    start = s + period - 1
                    window = w
                    break
            else:
                return out
        prev = float(window.mean())
        out[start] = prev
    for i in range(start + 1, n):
        x = v[i]
        if np.isnan(x):
            prev = np.nan
            out[i] = np.nan
            continue
        if np.isnan(prev):
            if rewarm:
                lo = i - period + 1
                w = v[lo:i + 1] if lo >= 0 else None
                if w is None or np.isnan(w).any():
                    out[i] = np.nan
                    continue
                prev = float(w.mean())
                out[i] = prev
                continue
            prev = x
            out[i] = x
            continue
        prev = alpha * x + (1.0 - alpha) * prev
        out[i] = prev
    return out


def true_range_values(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Pine `ta.tr(true)`: max(high - low, |high - close[1]|, |low - close[1]|),
    and on the first bar (where close[1] is na) simply high - low."""
    prev = np.full(c.size, np.nan, dtype="float64")
    if c.size > 1:
        prev[1:] = c[:-1]
    hl = h - l
    with np.errstate(invalid="ignore"):
        a = np.abs(h - prev)
        b = np.abs(l - prev)
    return np.where(np.isnan(prev), hl, np.maximum(hl, np.maximum(a, b)))


def rsi_values(v: np.ndarray, period: int, seed: str,
               rewarm: bool = False) -> np.ndarray:
    """Pine `ta.rsi(source, length)` over a float64 array.

        u = max(change, 0); d = max(-change, 0); change NaN at bar 0
        rs = rma(u) / rma(d); rsi = 100 - 100 / (1 + rs)
        rma(d) == 0, rma(u) > 0  -> 100   (only gains)
        rma(u) == 0, rma(d) > 0  ->   0   (only losses)
        both 0 (a flat series)   -> NaN   (0/0; TOP100 #71)
    """
    period = int(period)
    change = np.full(v.size, np.nan, dtype="float64")
    if v.size > 1:
        change[1:] = v[1:] - v[:-1]
    up = np.where(np.isnan(change), np.nan, np.maximum(change, 0.0))
    dn = np.where(np.isnan(change), np.nan, np.maximum(-change, 0.0))
    ru = recursive_ma(up, period, 1.0 / period, seed, rewarm)
    rd = recursive_ma(dn, period, 1.0 / period, seed, rewarm)
    live = ~np.isnan(ru) & ~np.isnan(rd)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = np.where(live & (rd != 0.0), ru / np.where(rd == 0.0, np.nan, rd), np.nan)
        generic = 100.0 - 100.0 / (1.0 + rs)
    both_zero = live & (rd == 0.0) & (ru == 0.0)   # 0 / 0 -> NaN
    return np.where(both_zero, np.nan,
                    np.where(live & (rd == 0.0), 100.0,
                             np.where(live & (ru == 0.0), 0.0,
                                      np.where(live, generic, np.nan))))


def _f64(x) -> np.ndarray:
    return np.asarray(x, dtype="float64").copy() if not isinstance(x, pd.Series) \
        else x.to_numpy(dtype="float64", copy=True)


# ---------------------------------------------------------------------------
# the indicators the scanner reads
# ---------------------------------------------------------------------------

def ema(series: pd.Series, span: int) -> pd.Series:
    """Exponential moving average, alpha = 2 / (span + 1).

    INDICATOR_TV_SEED on (audit item 6): Pine `ta.ema` -- seeded with the SMA
    of the first `span` values, NaN before (first value at bar span-1); after
    an interior NaN it is NaN again until `span` clean bars re-seed it (Pine's
    na(sum[1]) rule). Off: pandas ewm(adjust=False), seeded on the FIRST value, from bar 0.
    """
    if config.INDICATOR_TV_SEED:
        span = int(span)
        out = recursive_ma(_f64(series), span, 2.0 / (span + 1.0), "sma", rewarm=True)
        return pd.Series(out, index=series.index, dtype="float64")
    return series.ewm(span=span, adjust=False).mean()


def sma(series: pd.Series, window: int) -> pd.Series:
    """Simple moving average."""
    return series.rolling(window).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI. NaN where RSI is genuinely undefined, rather than 100.

    TOP100 #71. The old tail was ``.fillna(100)``, and the division above sends
    THREE unrelated situations into that NaN — so all three came out of this
    function reading "maximally overbought", which is right for exactly one of
    them:

    * **warm-up** — ``series.diff()`` is NaN on the first bar, so both averages
      are NaN there. RSI does not exist yet. Reported 100.
    * **no losses in the window** (``avg_loss == 0``, ``avg_gain > 0``) — RSI
      really is 100. This is the one the fill was written for, and it is kept,
      but it is now stated as its own rule instead of arriving as a side effect
      of ``replace(0, nan)``.
    * **a flat or halted series** (``avg_loss == 0`` AND ``avg_gain == 0``) — a
      price that has not moved at all. Reported 100: the single most extreme
      reading the indicator can produce, for the least eventful thing a price
      can do. Now NaN.

    The mask is written on the AVERAGES rather than on the output because that
    is where the three cases are still distinguishable; by the time they are NaN
    in ``out`` they are indistinguishable, which is precisely how one fill came
    to cover all three.

    **No live behaviour changes** (verified, not assumed): the live consumer —
    ``spec.py`` (``reversal.py``, its twin, was deleted as dead code
    2026-10-14) — does ``rsi > rsi_ma``, ``rsi > rsi[-3]`` and
    ``lo <= rsi <= hi``, and every one of those is False against NaN just as it
    was against the old 100 (100 > 100 is False, and 100 is outside the band).
    A halted name failed the RSI chip before and fails it now. What changes is
    that a NaN can no longer be mistaken for a reading by something new that
    consumes this series later.
    """
    if config.INDICATOR_TV_SEED:
        # Audit item 6: TradingView ta.rsi, SMA-seeded RMA, first value at bar
        # `period`; the #71 cases above read the same (no-loss 100, flat NaN).
        # An interior NaN re-warms over `period` clean changes (Pine na rule).
        out = rsi_values(_f64(series), int(period), "sma", rewarm=True)
        return pd.Series(out, index=series.index, dtype="float64")
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    out = 100 - 100 / (1 + rs)
    return out.mask((avg_loss == 0) & (avg_gain > 0), 100.0)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range using Wilder's smoothing.

    INDICATOR_TV_SEED on (audit item 6): TradingView `ta.atr` = rma(ta.tr(true),
    period) -- TR[0] = High-Low, the RMA seeded with the SMA of the first
    `period` TRs, NaN before (first value at bar period-1); after an interior
    NaN bar it re-warms over `period` clean TRs like Pine. Off: the same TR
    smoothed by ewm(alpha=1/period, adjust=False), seeded on TR[0].
    """
    if config.INDICATOR_TV_SEED:
        period = int(period)
        tr = true_range_values(_f64(df["High"]), _f64(df["Low"]), _f64(df["Close"]))
        out = recursive_ma(tr, period, 1.0 / period, "sma", rewarm=True)
        return pd.Series(out, index=df.index, dtype="float64")
    high, low, close = df["High"], df["Low"], df["Close"]
    prev_close = close.shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False).mean()


def supertrend(df: pd.DataFrame, period: int = 14, mult: float = 3.0) -> pd.Series:
    """SuperTrend trailing line (used for the Phase-2 trailing-stop display).

    TOP100 #73. The bands below ARE vectorised; the trailing line is not, and
    cannot be. Each final band is a running min/max whose RESET CONDITION reads
    the running value itself (`close[i-1] > final_upper[i-1]`), and the direction
    latch reads both finished bands, so bar i is not computable without bar i-1.
    What made it cost 100 ms a frame was never the recurrence -- it was doing the
    recurrence through `Series.iat`, ~7 pandas element lookups a bar over 1,300
    bars for every name in the universe (~3.7 min of an ASX scan). It now runs
    over plain numpy scalars: the same operations in the same order on the same
    float64 values, so the output is BIT-IDENTICAL, which is the only acceptable
    outcome for a line that sets trailing stops.
    `tests/test_engine_truth.py` pins that against a frozen copy of the old loop.
    """
    atr_ = atr(df, period)
    hl2 = (df["High"] + df["Low"]) / 2
    upper = np.asarray(hl2 + mult * atr_, dtype="float64")
    lower = np.asarray(hl2 - mult * atr_, dtype="float64")
    close = np.asarray(df["Close"], dtype="float64")

    n = len(df)
    st = np.full(n, np.nan, dtype="float64")
    # Where the latch starts. 0 always under the old first-value-seeded ATR
    # (byte-for-byte the #73 loop). Under INDICATOR_TV_SEED (audit item 6,
    # 2026-12-02) the ATR is NaN for its first period-1 bars, and a NaN seed
    # band would fail every comparison below FOR EVER, so the trail starts on
    # the first bar both bands exist and is NaN before it (as on TradingView).
    s0 = 0
    if config.INDICATOR_TV_SEED:
        ok = np.flatnonzero(~np.isnan(upper) & ~np.isnan(lower))
        s0 = int(ok[0]) if ok.size else n
    if n > s0:
        # NaN fails every comparison below, exactly as it did through `.iat` --
        # a NaN band therefore carries the previous one forward and never flips
        # the latch, rather than raising or silently reversing the trail.
        final_upper = upper[s0]
        final_lower = lower[s0]
        going_up = True
        st[s0] = final_lower
        for i in range(s0 + 1, n):
            prev_close = close[i - 1]
            if upper[i] < final_upper or prev_close > final_upper:
                final_upper = upper[i]
            if lower[i] > final_lower or prev_close < final_lower:
                final_lower = lower[i]
            if going_up and close[i] < final_lower:
                going_up = False
            elif not going_up and close[i] > final_upper:
                going_up = True
            st[i] = final_lower if going_up else final_upper

    return pd.Series(st, index=df.index, dtype="float64")


def pivot_highs(df: pd.DataFrame, window: int = 3) -> pd.Series:
    """Local maxima of High: a bar whose High is >= the `window` bars on each side."""
    high = df["High"]
    cond = pd.Series(True, index=df.index)
    for k in range(1, window + 1):
        cond &= (high >= high.shift(k)) & (high >= high.shift(-k))
    return high[cond]


def pivot_lows(df: pd.DataFrame, window: int = 3) -> pd.Series:
    """Local minima of Low: a bar whose Low is <= the `window` bars on each side."""
    low = df["Low"]
    cond = pd.Series(True, index=df.index)
    for k in range(1, window + 1):
        cond &= (low <= low.shift(k)) & (low <= low.shift(-k))
    return low[cond]
