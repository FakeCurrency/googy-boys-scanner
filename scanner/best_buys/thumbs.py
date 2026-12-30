"""The Best buys page's mini charts: one small array set a listed name.

Display only. Same contract as the Ignition sidecar (a `<market>_charts.json`
beside the list, keyed by the Yahoo ticker, drawn only when its `generated_at`
equals the list's), written here again because lenses do not lean on each
other. What is drawn is what the owner judged his test charts on: candles, the
20- and 50-day simple averages and volume, on COMPLETED bars only. The weekly
list's sidecar is the same arrays on `engine.weekly()` bars: weekly candles,
the 20- and 50-week averages, and a newest candle that is the week so far.

    end   the last bar's date (the page draws a row only when it equals the
          row's own last_bar)
    o h l c   prices at config.BEST_BUYS_CHART_SIG_FIGS significant figures
    v     volume as 0..config.BEST_BUYS_CHART_VOL_SCALE of the window's loudest bar
    ma    one array per config.BEST_BUYS_CHART_SMAS, null in warm-up

Pure: no clock, no network, no files.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from scanner import config
from scanner.indicators import sma

from . import engine as E

SCHEMA_VERSION = 1


def sig(x) -> Optional[float]:
    """A chart price at significant figures, never fixed decimals (which zero
    a sub-cent price). Non-finite or unreadable -> None (null in the JSON)."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(x):
        return None
    return float(f"{x:.{int(config.BEST_BUYS_CHART_SIG_FIGS)}g}") + 0.0   # + 0.0: no "-0.0"


def series(done: pd.DataFrame, timeframe: str = E.DAILY) -> dict:
    """One name's arrays from its completed DAILY bars, drawn on `timeframe`.
    Raises on unusable input and never mutates it."""
    if timeframe not in config.BEST_BUYS_TIMEFRAMES:
        raise ValueError(f"unknown Best buys timeframe: {timeframe!r}")
    df = E.clean(done)
    if timeframe != E.DAILY:
        df = E.weekly(df)
    n = min(int(config.BEST_BUYS_CHART_BARS), len(df))
    if n < 2:
        raise ValueError("fewer than two bars")
    w = df.iloc[-n:]
    vol = w["Volume"].to_numpy(dtype=float)
    vol = np.where(np.isfinite(vol), vol, 0.0)
    vmax = float(vol.max())
    scale = int(config.BEST_BUYS_CHART_VOL_SCALE)
    return {"end": E.day(w.index[-1]),
            "o": [sig(x) for x in w["Open"]], "h": [sig(x) for x in w["High"]],
            "l": [sig(x) for x in w["Low"]], "c": [sig(x) for x in w["Close"]],
            "v": [int(round(scale * x / vmax)) if vmax > 0 else 0 for x in vol],
            # The whole frame first, THEN the window: a 50-day average needs its history.
            "ma": [[sig(x) for x in sma(df["Close"], int(p)).iloc[-n:]]
                   for p in config.BEST_BUYS_CHART_SMAS]}


def build(results: List[dict], frames: Dict[str, pd.DataFrame], *,
          on_error: Optional[Callable[[str, BaseException], None]] = None,
          timeframe: str = E.DAILY) -> Tuple[Dict[str, dict], List[str]]:
    """({yf: series}, sorted yf list of the rows no chart could be built for).
    One bad frame costs its own chart and nothing else; `on_error(yf, exc)`
    hears why."""
    rows: Dict[str, dict] = {}
    missing: List[str] = []
    for r in results:
        yf = r.get("yf")
        try:
            rows[yf] = series(frames[yf], timeframe)
        except Exception as exc:                          # noqa: BLE001 -- a chart never costs the list
            if on_error is not None:
                on_error(str(yf), exc)
            missing.append(str(yf))
    return rows, sorted(missing)


def payload(market: str, generated_at: str, rows: Dict[str, dict], missing: List[str],
            timeframe: str = E.DAILY) -> dict:
    """The sidecar body. `generated_at` is the SAME run's list stamp: the page
    draws only when the two match."""
    return {"schema_version": SCHEMA_VERSION, "lens": "best_buys", "market": market,
            "timeframe": timeframe,
            "generated_at": generated_at, "bars": int(config.BEST_BUYS_CHART_BARS),
            "smas": [int(p) for p in config.BEST_BUYS_CHART_SMAS], "rows": rows,
            "missing": sorted(missing)}
