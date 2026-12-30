"""The Best buys rules. Pure: a frame of COMPLETED daily bars in, a row out.

No clock, no network, no files, and every number comes from scanner.config
(BEST_BUYS_*). The caller (run.py) drops forming bars and stale frames first.

A name is listed when it is liquid and STRONG and fits one of two shapes:

    coiled   still coiled: its 60-day closing high is more than 10 bars back,
             the close sits at least 2% under it, the daily range is in the
             quieter half of its own history and the 9/26/43 EMAs are bunched.
    retest   broke and retesting: it made a 60-day closing high 1 to 10 bars
             ago and has come back 1% to 9% from it.

The two cannot both be true (the closing high is either more than 10 bars back
or not). NaN discipline: every comparison is written so a NaN fails it.

TWO TIMEFRAMES (config.BEST_BUYS_TIMEFRAMES, owner 2026-12-29). The weekly
list is the same rules and the same numbers read in WEEKS, on the bars
`weekly()` makes out of the same completed daily bars; its newest bar is the
week so far. Liquidity is the one thing never read in weeks: `liquidity()`
always measures the daily bars.
"""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
import pandas as pd

from scanner import config
from scanner.indicators import atr, rsi, sma

SETUPS = ("coiled", "retest")
DAILY, WEEKLY = "1d", "1wk"
_COLS = ("Open", "High", "Low", "Close", "Volume")


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """OHLCV as float, sorted, de-duplicated, rows without a usable close
    dropped. A frame lacking a column comes back EMPTY, never guessed."""
    if df is None or len(df) == 0 or any(col not in df.columns for col in _COLS):
        return pd.DataFrame(columns=list(_COLS))
    out = df.loc[:, list(_COLS)].astype(float)
    out = out[~out.index.duplicated(keep="last")].sort_index()
    close = out["Close"].to_numpy()
    out = out[np.isfinite(close) & (close > 0)].copy()
    out["Volume"] = out["Volume"].fillna(0.0).clip(lower=0.0)
    for col in ("Open", "High", "Low"):       # a missing O/H/L reads as the close
        out[col] = out[col].where(np.isfinite(out[col]), out["Close"])
    return out


def day(idx) -> str:
    """A bar's date as YYYY-MM-DD."""
    return str(pd.Timestamp(idx).date())


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    """A CLEANED daily frame as weekly bars, oldest first: the first open, the
    highest high, the lowest low, the last close and the summed volume of each
    Monday-to-Sunday week, on the exchange's own dates.

    A bar keeps the index value of its LAST session, so a short week reads the
    day it really ended (Thursday before a Good Friday) and the newest bar
    reads the newest daily bar: THE WEEK SO FAR until its week is over, as on
    any weekly chart. Nothing is filled in: a week with no session has no bar.
    Never mutates its input."""
    if len(df) == 0:
        return df.loc[:, list(_COLS)].copy()
    idx = pd.DatetimeIndex(df.index)
    wall = idx.tz_localize(None) if idx.tz is not None else idx     # the exchange's wall dates
    monday = (wall.normalize() - pd.to_timedelta(wall.dayofweek, unit="D")).to_numpy()
    starts = np.flatnonzero(np.r_[True, monday[1:] != monday[:-1]])
    ends = np.r_[starts[1:], len(df)] - 1
    col = {name: df[name].to_numpy(dtype=float) for name in _COLS}
    return pd.DataFrame({"Open": col["Open"][starts],
                         "High": np.maximum.reduceat(col["High"], starts),
                         "Low": np.minimum.reduceat(col["Low"], starts),
                         "Close": col["Close"][ends],
                         "Volume": np.add.reduceat(col["Volume"], starts)},
                        index=df.index[ends])


def bucket(sector) -> str:
    """A raw sector label as its GICS-11 bucket ("" = none), read off the
    config table the rest of the site buckets with. A label the table does not
    know is kept as it is, lower case, exactly as the table's other readers do."""
    raw = str(sector or "").strip().lower()
    return str(config.VIVEK_BOT_SECTOR_GICS.get(raw, raw))


def sector_name(key: str) -> str:
    """What the page calls a bucket."""
    if not key:
        return config.BEST_BUYS_NO_SECTOR
    return config.BEST_BUYS_SECTOR_NAMES.get(key, key[:1].upper() + key[1:])


def _num(x) -> Optional[float]:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) else None


def liquidity(df: pd.DataFrame) -> dict:
    """How much a name trades, at the last bar of a cleaned DAILY frame: the
    average turnover a day and the count of untraded days. Always daily bars,
    whichever timeframe the shapes are read on."""
    c, v = df["Close"], df["Volume"]
    n_turn = int(config.BEST_BUYS_TURNOVER_LEN)
    n_zero = int(config.BEST_BUYS_ZERO_VOL_LEN)
    return {"turnover": _num((c * v).iloc[-n_turn:].mean()) if len(df) >= n_turn else None,
            "zero_vol_days": int((v.iloc[-n_zero:] <= 0).sum()) if len(df) >= n_zero else None}


def measure(df: pd.DataFrame) -> dict:
    """Every figure the rules read, at the LAST bar of a cleaned frame. A value
    that cannot be worked out is None. No threshold is applied here. Every
    length is in bars of the frame it is handed (days, or `weekly()`'s weeks);
    the two liquidity figures are that frame's own too, so the weekly list
    replaces them with the daily frame's (`screen_frame`)."""
    c = df["Close"]
    close = float(c.iloc[-1])
    n_range = int(config.BEST_BUYS_RANGE_LEN)
    n_chg = int(config.BEST_BUYS_CHANGE_LEN)

    liq = liquidity(df)
    turnover, zero_days = liq["turnover"], liq["zero_vol_days"]

    fast = _num(sma(c, int(config.BEST_BUYS_SMA_FAST)).iloc[-1])
    slow = _num(sma(c, int(config.BEST_BUYS_SMA_SLOW)).iloc[-1])
    rsi_now = _num(rsi(c, int(config.BEST_BUYS_RSI_LEN)).iloc[-1])

    range_pos = high_close = bars_since = below_pct = None
    if len(df) >= n_range:
        w = df.iloc[-n_range:]
        hi, low = float(w["High"].max()), float(w["Low"].min())
        if hi > low:
            range_pos = (close - low) / (hi - low)
        closes = w["Close"].to_numpy()
        # The LATEST bar at the highest close: a tie is the fresher high.
        at = len(closes) - 1 - int(np.argmax(closes[::-1]))
        high_close = float(closes[at])
        bars_since = len(closes) - 1 - at
        if high_close > 0:
            below_pct = (1.0 - close / high_close) * 100.0

    change_pct = None
    if len(df) > n_chg:
        prev = float(c.iloc[-1 - n_chg])
        if prev > 0:
            change_pct = (close / prev - 1.0) * 100.0

    atr_pct = atr(df, int(config.BEST_BUYS_ATR_LEN)) / c
    rank = atr_pct.rolling(int(config.BEST_BUYS_ATR_RANK_WINDOW),
                           min_periods=int(config.BEST_BUYS_ATR_RANK_MIN_PERIODS)).rank(pct=True)
    emas = [float(c.ewm(span=int(n), adjust=False).mean().iloc[-1]) for n in config.BEST_BUYS_EMAS]
    ema_spread = (max(emas) - min(emas)) / close * 100.0 if close > 0 else None

    return {"close": close, "turnover": turnover, "zero_vol_days": zero_days,
            "sma_fast": fast, "sma_slow": slow, "rsi": rsi_now, "range_pos": range_pos,
            "high_close": high_close, "bars_since_high": bars_since, "below_high_pct": below_pct,
            "change_pct": change_pct, "atr_pct": _num(atr_pct.iloc[-1] * 100.0),
            "atr_rank": _num(rank.iloc[-1]), "ema_spread_pct": _num(ema_spread)}


def liquid(m: dict, market: str) -> Optional[str]:
    """None when the name trades enough, else why not."""
    floor = config.BEST_BUYS_MIN_TURNOVER[market]
    if m["turnover"] is None or not (m["turnover"] >= floor):
        return "turnover under the floor"
    if m["zero_vol_days"] is None or not (m["zero_vol_days"] <= config.BEST_BUYS_MAX_ZERO_VOL_DAYS):
        return "too many days with no trade"
    return None


def strong(m: dict) -> bool:
    """The half both shapes share. Any figure missing = not strong."""
    if None in (m["sma_fast"], m["sma_slow"], m["range_pos"], m["rsi"]):
        return False
    return bool(m["close"] > m["sma_slow"]
                and m["close"] >= config.BEST_BUYS_MIN_CLOSE_VS_FAST * m["sma_fast"]
                and m["range_pos"] >= config.BEST_BUYS_MIN_RANGE_POS
                and config.BEST_BUYS_RSI_MIN <= m["rsi"] <= config.BEST_BUYS_RSI_MAX)


def coiled(m: dict) -> bool:
    if None in (m["sma_fast"], m["change_pct"], m["bars_since_high"], m["below_high_pct"],
                m["atr_rank"], m["ema_spread_pct"]):
        return False
    return bool(m["close"] > m["sma_fast"]
                and m["change_pct"] > config.BEST_BUYS_COIL_MIN_CHANGE_PCT
                and m["bars_since_high"] > config.BEST_BUYS_COIL_MIN_BARS_SINCE_HIGH
                and m["below_high_pct"] >= config.BEST_BUYS_COIL_MIN_BELOW_HIGH_PCT
                and m["atr_rank"] <= config.BEST_BUYS_COIL_MAX_ATR_RANK
                and m["ema_spread_pct"] <= config.BEST_BUYS_COIL_MAX_EMA_SPREAD_PCT)


def retest(m: dict) -> bool:
    if None in (m["bars_since_high"], m["below_high_pct"]):
        return False
    return bool(config.BEST_BUYS_RETEST_MIN_BARS_SINCE_HIGH <= m["bars_since_high"]
                <= config.BEST_BUYS_RETEST_MAX_BARS_SINCE_HIGH
                and config.BEST_BUYS_RETEST_MIN_BELOW_HIGH_PCT <= m["below_high_pct"]
                <= config.BEST_BUYS_RETEST_MAX_BELOW_HIGH_PCT)


def classify(m: dict) -> Optional[str]:
    """"coiled", "retest" or None for a liquid name's figures."""
    if not strong(m):
        return None
    if coiled(m):
        return "coiled"
    if retest(m):
        return "retest"
    return None


def screen_frame(frame: pd.DataFrame, market: str,
                 timeframe: str = DAILY) -> Tuple[Optional[dict], Optional[str]]:
    """(row, None) for a listed name, (None, reason) for a skipped one and
    (None, None) for a screened name that fits neither shape.

    The row holds the setup and the figures behind it; run.py adds the name
    and the sector. `timeframe` is one of config.BEST_BUYS_TIMEFRAMES: on the
    weekly one the shapes are read on `weekly(frame)` (a name needs the same
    count of WEEKLY bars), while the liquidity gate, and the row's turnover,
    stay the daily frame's."""
    if timeframe not in config.BEST_BUYS_TIMEFRAMES:
        raise ValueError(f"unknown Best buys timeframe: {timeframe!r}")
    df = clean(frame)
    if len(df) < int(config.BEST_BUYS_MIN_BARS):
        return None, "short history"
    if timeframe == DAILY:
        m = measure(df)
        why = liquid(m, market)
        if why:
            return None, why
    else:
        liq = liquidity(df)
        why = liquid(liq, market)
        if why:
            return None, why
        df = weekly(df)
        if len(df) < int(config.BEST_BUYS_MIN_BARS):
            return None, "short history"
        m = {**measure(df), **liq}
    setup = classify(m)
    if setup is None:
        return None, None
    row = {"setup": setup, "last_bar": day(df.index[-1]), "price": m["close"],
           "turnover": m["turnover"],
           "vs_sma_fast_pct": (m["close"] / m["sma_fast"] - 1.0) * 100.0,
           "vs_sma_slow_pct": (m["close"] / m["sma_slow"] - 1.0) * 100.0,
           "range_pos": m["range_pos"], "rsi": m["rsi"], "change_pct": m["change_pct"],
           "high_close": m["high_close"], "bars_since_high": m["bars_since_high"],
           "below_high_pct": m["below_high_pct"], "atr_pct": m["atr_pct"],
           "atr_rank": m["atr_rank"], "ema_spread_pct": m["ema_spread_pct"]}
    return row, None
