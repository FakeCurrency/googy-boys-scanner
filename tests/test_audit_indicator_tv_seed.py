"""Audit item 6 (2026-12-02): indicator seeding standardised to TradingView.

`config.INDICATOR_TV_SEED` (hc4-3 candidate, owner approval required) switches
scanner/indicators.py's ema / rsi / atr from pandas' first-value-seeded
ewm(adjust=False) to TradingView's SMA-seeded ta.ema / ta.rma, NaN before the
seed. These tests pin:

  * flag False == the old code, BIT-FOR-BIT (frozen copies below), including
    the supertrend that reads atr();
  * flag True == Pine-reference values on a 30-bar fixture
    (tests/fixtures/indicator_tv_seed_cases.json, also read by the JS suite),
    computed by hand-written loops from the Pine v5 ta.ema / ta.rma /
    ta.tr(true) / ta.rsi definitions -- NOT exported from TradingView; the
    external anchor for ema/rsi is the Momentum ELS pin through the shared
    kernel: NaN before the seed, the seed is the SMA, the next value follows
    the recursion;
  * ONE kernel: scanner/momentum/ema.py delegates to scanner/indicators.py,
    and the two agree bit-for-bit;
  * Ignition's ruleset version follows the flag (its ATR% moves with it).
"""

from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
import pytest

from scanner import config, indicators
from scanner.momentum import ema as mom

ROOT = pathlib.Path(__file__).resolve().parents[1]
FX = json.loads((ROOT / "tests" / "fixtures" / "indicator_tv_seed_cases.json")
                .read_text(encoding="utf-8"))


def _frame(bars=None):
    bars = bars if bars is not None else FX["bars"]
    a = np.asarray(bars, dtype="float64")
    return pd.DataFrame({"Open": a[:, 0], "High": a[:, 1], "Low": a[:, 2],
                         "Close": a[:, 3], "Volume": 1e6},
                        index=pd.date_range("2024-01-01", periods=len(a), freq="D"))


def _walk(n=400, seed=3):
    rs = np.random.RandomState(seed)
    c = 50 + np.cumsum(rs.normal(0, 1, n))
    return pd.DataFrame({"Open": c, "High": c + rs.uniform(0.1, 1, n),
                         "Low": c - rs.uniform(0.1, 1, n), "Close": c, "Volume": 1e6},
                        index=pd.date_range("2020-01-01", periods=n, freq="D"))


def _same(a: pd.Series, b: pd.Series) -> bool:
    return (a.index.equals(b.index) and str(a.dtype) == str(b.dtype)
            and np.array_equal(a.to_numpy(), b.to_numpy(), equal_nan=True))


def _nanlist(xs):
    return np.array([np.nan if x is None else x for x in xs], dtype="float64")


@pytest.fixture
def tv(monkeypatch):
    monkeypatch.setattr(config, "INDICATOR_TV_SEED", True)


@pytest.fixture
def old(monkeypatch):
    monkeypatch.setattr(config, "INDICATOR_TV_SEED", False)


# ── frozen copies of the pre-audit code (flag False must reproduce them) ──────

def _ema_old(series, span):
    return series.ewm(span=span, adjust=False).mean()


def _rsi_old(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    out = 100 - 100 / (1 + rs)
    return out.mask((avg_loss == 0) & (avg_gain > 0), 100.0)


def _atr_old(df, period=14):
    high, low, close = df["High"], df["Low"], df["Close"]
    prev_close = close.shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False).mean()


def _supertrend_old(df, period=14, mult=3.0):
    atr_ = _atr_old(df, period)
    hl2 = (df["High"] + df["Low"]) / 2
    upper = np.asarray(hl2 + mult * atr_, dtype="float64")
    lower = np.asarray(hl2 - mult * atr_, dtype="float64")
    close = np.asarray(df["Close"], dtype="float64")
    n = len(df)
    st = np.full(n, np.nan, dtype="float64")
    if n:
        fu, fl, up = upper[0], lower[0], True
        st[0] = fl
        for i in range(1, n):
            pc = close[i - 1]
            if upper[i] < fu or pc > fu:
                fu = upper[i]
            if lower[i] > fl or pc < fl:
                fl = lower[i]
            if up and close[i] < fl:
                up = False
            elif not up and close[i] > fu:
                up = True
            st[i] = fl if up else fu
    return pd.Series(st, index=df.index, dtype="float64")


# ── the flag ─────────────────────────────────────────────────────────────────

def test_the_flag_is_a_boolean_in_config_and_on_for_this_branch():
    assert isinstance(config.INDICATOR_TV_SEED, bool)
    assert config.INDICATOR_TV_SEED is True
    src = (ROOT / "scanner" / "config.py").read_text(encoding="utf-8")
    block = src.split("INDICATOR_TV_SEED = True")[0][-1600:]
    assert "Audit 2026-12-02 indicator seeding (hc4-3 candidates)" in block
    assert "owner approval required" in block and "item 6" in block


# ── flag False: bit-identical to the old code ────────────────────────────────

@pytest.mark.parametrize("seed", [1, 2, 3])
def test_flag_off_is_bit_identical_to_the_old_ewm_code(old, seed):
    df = _walk(400, seed=seed)
    df.loc[df.index[100:103], ["High", "Low", "Close"]] = np.nan
    for frame in (df, _frame(), df.iloc[:5], df.iloc[:0]):
        c = frame["Close"]
        assert _same(indicators.ema(c, 10), _ema_old(c, 10))
        assert _same(indicators.ema(c, 200), _ema_old(c, 200))
        assert _same(indicators.rsi(c, 14), _rsi_old(c, 14))
        assert _same(indicators.atr(frame, 14), _atr_old(frame, 14))
        assert _same(indicators.supertrend(frame, 14, 3.0), _supertrend_old(frame, 14, 3.0))


# ── flag True: Pine-reference values ──────────────────────────────────

def _textbook_rec(v, n, alpha, first):
    """The plain loop, written from the Pine docs, independent of the kernel."""
    out = [np.nan] * len(v)
    seed = sum(v[first:first + n]) / n
    out[first + n - 1] = seed
    p = seed
    for i in range(first + n, len(v)):
        p = alpha * v[i] + (1 - alpha) * p
        out[i] = p
    return np.array(out, dtype="float64")


def test_flag_on_ema_is_pine_ta_ema(tv):
    c = _frame()["Close"]
    out = indicators.ema(c, 10).to_numpy()
    assert np.isnan(out[:9]).all(), "NaN before the seed"
    assert out[9] == pytest.approx(c.iloc[:10].mean(), abs=1e-12), "the seed is the SMA"
    assert out[10] == pytest.approx((2 / 11) * c.iloc[10] + (9 / 11) * out[9], abs=1e-12)
    np.testing.assert_allclose(out, _nanlist(FX["ema10"]), rtol=0, atol=1e-10)
    np.testing.assert_allclose(out, _textbook_rec(list(c), 10, 2 / 11, 0), rtol=0, atol=1e-10)


def test_flag_on_atr_is_pine_ta_atr(tv):
    df = _frame()
    out = indicators.atr(df, 14).to_numpy()
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
                          for i in range(1, len(c))]
    assert np.isnan(out[:13]).all(), "NaN before the seed; first value at bar N-1"
    assert out[13] == pytest.approx(sum(tr[:14]) / 14, abs=1e-12), "seed = SMA of TR incl. TR[0]=H-L"
    assert out[14] == pytest.approx(tr[14] / 14 + out[13] * 13 / 14, abs=1e-12)
    np.testing.assert_allclose(out, _nanlist(FX["atr14"]), rtol=0, atol=1e-10)


def test_flag_on_rsi_is_pine_ta_rsi(tv):
    c = _frame()["Close"]
    out = indicators.rsi(c, 14).to_numpy()
    ch = np.diff(c.to_numpy())
    up, dn = np.maximum(ch, 0), np.maximum(-ch, 0)
    assert np.isnan(out[:14]).all(), "NaN before the seed; first RSI at bar N"
    au, ad = up[:14].mean(), dn[:14].mean()
    assert out[14] == pytest.approx(100 - 100 / (1 + au / ad), abs=1e-10)
    au2, ad2 = (up[14] + 13 * au) / 14, (dn[14] + 13 * ad) / 14
    assert out[15] == pytest.approx(100 - 100 / (1 + au2 / ad2), abs=1e-10)
    np.testing.assert_allclose(out, _nanlist(FX["rsi14"]), rtol=0, atol=1e-10)


def test_flag_on_rsi_keeps_the_top100_71_masks(tv):
    assert indicators.rsi(pd.Series(np.linspace(100, 200, 60)), 14).iloc[-1] == 100.0
    assert np.isnan(indicators.rsi(pd.Series(np.full(60, 100.0)), 14).iloc[-1])
    assert indicators.rsi(pd.Series(np.linspace(200, 100, 60)), 14).iloc[-1] == 0.0


def test_flag_on_changes_the_early_values_and_converges_late(tv, monkeypatch):
    df = _walk(600, seed=5)
    new = indicators.atr(df, 14)
    monkeypatch.setattr(config, "INDICATOR_TV_SEED", False)
    oldv = indicators.atr(df, 14)
    assert np.isnan(new.iloc[0]) and not np.isnan(oldv.iloc[0])
    assert new.iloc[13] != oldv.iloc[13]
    assert new.iloc[-1] == pytest.approx(oldv.iloc[-1], rel=1e-9), "the seed decays"


def test_flag_on_supertrend_starts_when_the_atr_exists(tv):
    """A NaN seed band would fail every comparison for ever; the trail must
    start on the first bar both bands exist and follow the #73 loop after."""
    df = _walk(300, seed=7)
    st = indicators.supertrend(df, 14, 3.0).to_numpy()
    assert np.isnan(st[:13]).all() and np.isfinite(st[13:]).all()
    a = indicators.atr(df, 14).to_numpy()
    hl2 = ((df["High"] + df["Low"]) / 2).to_numpy()
    up_b, lo_b, close = hl2 + 3 * a, hl2 - 3 * a, df["Close"].to_numpy()
    fu, fl, up = up_b[13], lo_b[13], True
    ref = [fl]
    for i in range(14, len(df)):
        pc = close[i - 1]
        if up_b[i] < fu or pc > fu:
            fu = up_b[i]
        if lo_b[i] > fl or pc < fl:
            fl = lo_b[i]
        if up and close[i] < fl:
            up = False
        elif not up and close[i] > fu:
            up = True
        ref.append(fl if up else fu)
    assert np.array_equal(st[13:], np.array(ref))
    assert (st[13:] < close[13:]).any() and (st[13:] > close[13:]).any()


def test_flag_on_interior_nan_rewarms_like_pine(tv):
    """Pine: a NaN source bar makes the average na; `na(sum[1]) ?
    ta.sma(src, length)` then keeps it na until `length` consecutive clean
    bars exist and re-seeds with their SMA. Never a restart at the raw value
    (which would print a single bar's TR as the ATR)."""
    df = _walk(80, seed=11).copy()
    hole = 40
    df.iloc[hole, df.columns.get_indexer(["High", "Low", "Close"])] = np.nan
    n = 14
    # ATR: TR at the hole is NaN; TR on the next bar is H-L (close[1] na).
    a = indicators.atr(df, n).to_numpy()
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    tr = indicators.true_range_values(h, l, c)
    assert np.isfinite(a[hole - 1]) and np.isnan(a[hole])
    assert np.isnan(a[hole + 1:hole + n]).all(), "na until N clean TRs"
    assert a[hole + n] == pytest.approx(tr[hole + 1:hole + n + 1].mean(), abs=1e-12)
    assert a[hole + n + 1] == pytest.approx(tr[hole + n + 1] / n + a[hole + n] * (n - 1) / n,
                                            abs=1e-12)
    # EMA on the close: same re-warm, span bars.
    e = indicators.ema(df["Close"], 10).to_numpy()
    assert np.isnan(e[hole:hole + 10]).all()
    assert e[hole + 10] == pytest.approx(c[hole + 1:hole + 11].mean(), abs=1e-12)
    # RSI: the change is NaN on the hole and the bar after; N clean changes on.
    r = indicators.rsi(df["Close"], n).to_numpy()
    assert np.isnan(r[hole:hole + n + 1]).all()
    ch = c[hole + 2:hole + n + 2] - c[hole + 1:hole + n + 1]
    au, ad = np.maximum(ch, 0).mean(), np.maximum(-ch, 0).mean()
    assert r[hole + n + 1] == pytest.approx(100 - 100 / (1 + au / ad), abs=1e-10)
    # Momentum's own kernel default is untouched (restart at the raw value).
    assert indicators.recursive_ma(tr, n, 1.0 / n, "sma")[hole + 1] == tr[hole + 1]


def test_flag_off_interior_nan_is_still_the_old_ewm(old):
    df = _walk(80, seed=11).copy()
    df.iloc[40, df.columns.get_indexer(["High", "Low", "Close"])] = np.nan
    assert _same(indicators.atr(df, 14), _atr_old(df, 14))
    assert _same(indicators.ema(df["Close"], 10), df["Close"].ewm(span=10, adjust=False).mean())


def test_flag_on_short_frames_are_nan_not_a_guess(tv):
    df = _walk(10)
    assert indicators.atr(df, 14).isna().all()
    assert indicators.rsi(df["Close"], 14).isna().all()
    assert indicators.supertrend(df, 14, 3.0).isna().all()
    assert indicators.atr(df.iloc[:0], 14).empty


# ── one kernel ───────────────────────────────────────────────────────────────

def test_momentum_delegates_to_the_one_kernel():
    assert mom._recursive_ma is indicators.recursive_ma
    src = (ROOT / "scanner" / "momentum" / "ema.py").read_text(encoding="utf-8")
    assert "def _recursive_ma" not in src and "np.maximum(change" not in src
    assert "_kernels.rsi_values" in src and "_kernels.true_range_values" in src


@pytest.mark.parametrize("seed", [1, 9])
def test_indicators_and_momentum_agree_bit_for_bit_under_the_flag(tv, seed):
    df = _walk(500, seed=seed)
    low = df.rename(columns=str.lower)
    c = df["Close"]
    assert np.array_equal(indicators.ema(c, 50).to_numpy(),
                          mom.ema_pine(c, 50, "sma").to_numpy(), equal_nan=True)
    assert np.array_equal(indicators.rsi(c, 14).to_numpy(),
                          mom.rsi_wilder(c, 14, "sma").to_numpy(), equal_nan=True)
    assert np.array_equal(indicators.atr(df, 14).to_numpy(),
                          mom.atr_wilder(low, 14, "sma").to_numpy(), equal_nan=True)


# ── Ignition's ruleset follows the flag ──────────────────────────────────────

def test_ignition_ruleset_version_follows_the_flag():
    from scanner import ignition
    assert config.IGNITION_RULESET_VERSION == ("1.1.0" if config.INDICATOR_TV_SEED else "1.0.0")
    assert ignition.RULESET_VERSION == config.IGNITION_RULESET_VERSION
