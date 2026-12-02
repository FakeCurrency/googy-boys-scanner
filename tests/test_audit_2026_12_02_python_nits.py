"""Audit 2026-12-02, the three Python items with no trade impact.

H7  sectorcache._yf_symbol / marketcaps._yf_sym derive the Yahoo suffix from
    config.MARKETS instead of a hand-typed ".AX" -- and give the IDENTICAL
    answer the literal gave, for every market and an unknown one.
B30 data._download_pass logs a count of the partly-NaN rows dropna() removes --
    and drops exactly the rows it always dropped.
S10 momentum.ema._recursive_ma's docstring says what an interior NaN really
    does (a restart at the raw value), and the behaviour it describes is pinned.
"""

import dataclasses
import logging

import numpy as np
import pandas as pd

from scanner import config, data, marketcaps, sectorcache
from scanner.momentum import ema


def _old_literal(market, symbol):
    """The pre-H7 body of both helpers, verbatim."""
    return symbol + ".AX" if market == "asx" else symbol


SYMBOLS = ["BHP", "CBA", "NVDA", "BRK-B", "BTC", "BTC-USD", "A2M", ""]


def test_h7_suffix_from_config_is_identical_to_the_old_literal():
    markets = list(config.MARKETS) + ["unknown", ""]
    assert "asx" in markets and "nasdaq" in markets and "crypto" in markets
    for fn in (sectorcache._yf_symbol, marketcaps._yf_sym):
        for m in markets:
            for s in SYMBOLS:
                assert fn(m, s) == _old_literal(m, s), (fn.__module__, m, s)


def test_h7_the_asx_suffix_really_comes_from_config(monkeypatch):
    # Mutation check: move the config suffix and both helpers follow it.
    asx = config.MARKETS["asx"]
    monkeypatch.setitem(config.MARKETS, "asx", dataclasses.replace(asx, suffix=".XA"))
    assert sectorcache._yf_symbol("asx", "BHP") == "BHP.XA"
    assert marketcaps._yf_sym("asx", "BHP") == "BHP.XA"


def _frame_with_holes(tickers):
    idx = pd.date_range("2024-01-01", periods=40, freq="D")
    cols = [(t, f) for t in tickers for f in ("Open", "High", "Low", "Close", "Volume")]
    arr = np.column_stack([np.linspace(10, 12, 40) for _ in cols])
    df = pd.DataFrame(arr, index=idx, columns=pd.MultiIndex.from_tuples(cols))
    df.loc[idx[5], (tickers[0], "Volume")] = np.nan          # a PARTIAL row: one field missing
    df.loc[idx[9], (tickers[0], "Close")] = np.nan           # another
    df.loc[idx[:3], [(tickers[1], f) for f in ("Open", "High", "Low", "Close", "Volume")]] = np.nan  # padding
    return df


def test_b30_dropna_is_counted_and_unchanged(monkeypatch, caplog):
    tickers = ["AAA.AX", "BBB.AX"]
    raw = _frame_with_holes(tickers)
    monkeypatch.setattr(data, "_fetch_batch", lambda *a, **k: raw.copy())
    monkeypatch.setattr(data.time, "sleep", lambda *a: None)
    with caplog.at_level(logging.INFO, logger=data.log.name):
        frames, failed = data._download_pass(tickers, "1y", "1d", 10, 0, [0], 0, "t")
    assert failed == []
    for t in tickers:
        pd.testing.assert_frame_equal(frames[t], raw[t].dropna())   # exactly the old rows
    assert len(frames["AAA.AX"]) == 38 and len(frames["BBB.AX"]) == 37
    lines = [r.getMessage() for r in caplog.records if "dropna removed" in r.getMessage()]
    assert lines == ["[t] batch 1/1: dropna removed 2 partly-NaN rows across 1 tickers"], lines
    for r in caplog.records:
        r.getMessage().encode("ascii")                               # rule 9: ASCII-only logs


def test_b30_a_clean_batch_logs_nothing(monkeypatch, caplog):
    tickers = ["AAA.AX"]
    idx = pd.date_range("2024-01-01", periods=10, freq="D")
    cols = pd.MultiIndex.from_tuples([("AAA.AX", f) for f in ("Open", "High", "Low", "Close", "Volume")])
    raw = pd.DataFrame(np.ones((10, 5)), index=idx, columns=cols)
    monkeypatch.setattr(data, "_fetch_batch", lambda *a, **k: raw.copy())
    with caplog.at_level(logging.INFO, logger=data.log.name):
        frames, _ = data._download_pass(tickers, "1y", "1d", 10, 0, [0], 0, "t")
    assert len(frames["AAA.AX"]) == 10
    assert not [r for r in caplog.records if "dropna removed" in r.getMessage()]


def test_s10_interior_nan_restarts_at_the_raw_value_as_documented():
    v = np.array([1.0, 2.0, 3.0, 4.0, np.nan, 10.0, 11.0])
    out = ema._recursive_ma(v, 3, 0.5, "pine")
    assert np.isnan(out[4]), "the hole itself is NaN"
    assert out[5] == 10.0, "the first bar after a hole restarts at its own raw value"
    assert out[6] == 0.5 * 11.0 + 0.5 * 10.0
    doc = ema._recursive_ma.__doc__
    assert "RESTARTS" in doc and "poisons everything after it" not in doc
