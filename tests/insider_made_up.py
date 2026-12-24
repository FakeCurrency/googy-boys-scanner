"""A made-up US market with insiders in it, for proving the insider rule's exam (scanner/insider_trial.py) without
the network. Prices are tests/made_up_market.py's: there is nothing in them to find. The forms are drawn at random
and know nothing either. Not a test file: no test_ in its name.
"""
from __future__ import annotations

import gzip
import json
import pathlib
from collections.abc import Callable

import numpy as np
import pandas as pd

from scanner import config, data, insider_trial as it, universe
from scanner import vivek_backtest as vb
from scanner import vivek_parity as vp
from tests import made_up_market

SPLIT = "N0003"                 # had a 2-for-1 split ...
SPLIT_DAY = "2022-06-15"        # ... on this day, and paid dividends: what people saw is far from the adjusted price


def _listed(symbols) -> list[dict]:
    return [{"symbol": s, "name": f"{s} Inc. - Common Stock", "sector": "", "yf": s} for s in symbols]


def market(names: int = 60, days: int = 2520, seed: int = 3) -> dict:
    """{ticker: frame} of the long list, QQQ and SPY. The first two thirds are on NASDAQ (N...), half of those on the
    scanner's list; the rest is on NYSE (Y...)."""
    frames, qqq = made_up_market.market(names, days, seed, young=0.0)
    cut = names * 2 // 3
    frames = {(t if i < cut else "Y" + t[1:]): f for i, (t, f) in enumerate(frames.items())}
    for i in (300, 1200, 2000):                             # three false days in one share
        if i < days:
            frames["N0001"].iloc[i, :4] *= 10.0
    return {**frames, "QQQ": qqq, "SPY": qqq * 1.7}


def seen_of(ticker: str, frame: pd.DataFrame) -> pd.Series:
    """What people saw: the adjusted close, but in SPLIT, where it was a good deal higher."""
    if ticker != SPLIT:
        return frame["Close"]
    return frame["Close"] * 1.3 * np.where(frame.index < pd.Timestamp(SPLIT_DAY), 2.0, 1.0)


def lines_doc(frames: dict, per_company: int = 40, seed: int = 9) -> dict:
    """The list of insiders' purchases: company 1000 + n owns the n-th share, and one owns two of them."""
    rng = np.random.default_rng(seed)
    shares = [t for t in frames if t not in ("QQQ", "SPY")]
    tickers = [[t, 1000 + i, "Nasdaq"] for i, t in enumerate(shares)]
    tickers[-1][1] = tickers[0][1]                          # the last share belongs to the first company as well
    forms, n = [], 0
    for ticker, cik, _ in tickers[:-1]:
        seen = seen_of(ticker, frames[ticker])
        seen = seen[(seen.index >= "2018-10-01") & (seen.index <= config.INSIDER_TRIAL_TO)]
        at = np.sort(rng.integers(0, len(seen) - 1, per_company))
        at = np.sort(np.r_[at, np.minimum(at[::2] + rng.integers(0, 4, len(at[::2])), len(seen) - 2)])     # they come in twos
        for i in at:
            n += 1
            price = float(seen.iloc[i]) * float(rng.choice([0.97, 1.0, 1.02, 1.5], p=[.3, .4, .25, .05]))
            filers = [[int(rng.integers(1, 9)), 1]] + ([[int(rng.integers(9, 12)), 0]] if rng.random() < .3 else [])
            usd = float(np.exp(rng.uniform(np.log(3_000), np.log(400_000))))
            forms.append([cik, seen.index[i + 1].date().isoformat(), f"{n:010d}-20-000001", filers,
                          [[seen.index[i].date().isoformat(), round(usd / price), round(price, 4)]]])
    forms.append([1000, config.INSIDER_TRIAL_TO, "9999999999-26-000001", [[1, 1]], [[config.INSIDER_TRIAL_TO, 1, 1e6]]])
    forms.sort(key=lambda f: (f[0], f[1], f[2]))
    days = [f[1] for f in forms]
    return {"kind": "insider-lines", "schema": 1, "made_at": "2026-12-24T03:00:00Z", "quarters": ["2018q4", "2026q3"],
            "first_filing": min(days), "last_filing": max(days), "whole": True, "missing": [], "tickers": tickers, "forms": forms}


def write_lines(path: pathlib.Path, doc: dict) -> pathlib.Path:
    path.write_bytes(gzip.compress(json.dumps(doc).encode("ascii"), mtime=0))
    return path


def replaced(frames: dict, put: Callable) -> None:
    """Everything that would reach the network answered from ``frames``; ``put`` = setattr or monkeypatch.setattr."""
    shares = [t for t in frames if t not in ("QQQ", "SPY")]
    nasdaq = [t for t in shares if t[0] == "N"]
    fund = {"symbol": "NFUND", "name": "Some Income Fund", "sector": "", "yf": "NFUND"}
    put(universe, "_fetch_nasdaq_listed", lambda suffix, tiers="Q": _listed(nasdaq if tiers == "QGS" else nasdaq[::2]) + [fund])
    put(universe, "fetch_other_listed", lambda suffix="", exchanges="NA": _listed([t for t in shares if t[0] == "Y"]))
    put(universe, "_CACHE_MIN", {"nasdaq": 1})
    put(vp, "market_names", lambda mk, limit: (_listed(nasdaq[::2]), {}))
    put(vb, "fetch_market_frames", lambda mk, uni, period: (
        {u["yf"]: frames[u["yf"]].copy() for u in uni if u["yf"] in frames}, {"mode": "made up"}))
    put(data, "download_seen", lambda tickers, period: {t: seen_of(t, frames[t]) for t in tickers})
    put(it.rp, "code_commit", lambda: "abc1234")
    put(config, "INSIDER_TRIAL_LISTED_MIN", {"nasdaq": 5, "other": 5})
