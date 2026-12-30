"""BEST BUYS, the rules: each one held at its boundary, both sides.

The lens is a watchlist of the chart shapes the owner picks by eye
(docs/BEST_BUYS_BRIEF_2026-12-26.md). Its rules are his draft, word for word:
"at least", "above", "more than" and "from .. to" each mean one inequality,
and a flipped one changes which names he is shown without any error anywhere.
So every threshold is tried ON the line and just off it, on the figures
(`strong` / `coiled` / `retest` / `liquid` read one dict) and again on whole
frames through `screen_frame`.

Everything here is synthetic and deterministic: no network, no clock, no
random draw, nothing read from public/data.
"""
from __future__ import annotations

import ast
import pathlib

import numpy as np
import pandas as pd
import pytest

from scanner import config
from scanner.best_buys import engine as E
from scanner.indicators import atr, rsi, sma

ROOT = pathlib.Path(__file__).resolve().parents[1]
LENS = ROOT / "scanner" / "best_buys"
NAN = float("nan")


# ---------------------------------------------------------------------------
# frames
# ---------------------------------------------------------------------------

def cyc(pattern, n: int) -> np.ndarray:
    """`pattern` of daily log returns repeated to `n` bars."""
    return np.resize(np.asarray(pattern, dtype=float), n)


def frame(closes, vol=1_000_000.0, wick: float = 0.004, end: str = "2026-12-24") -> pd.DataFrame:
    """Daily bars for a close series: each opens at the last close, with a
    small wick either side."""
    c = np.asarray(closes, dtype=float)
    prev = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"Open": prev, "High": np.maximum(c, prev) * (1 + wick),
                         "Low": np.minimum(c, prev) * (1 - wick), "Close": c,
                         "Volume": vol}, index=pd.bdate_range(end=end, periods=len(c)))


def retest_closes() -> np.ndarray:
    """A steady climb to a closing high 3 bars ago, then about 2% back."""
    return 10 * np.exp(np.cumsum(np.r_[cyc([0.012, -0.008], 256),
                                       [0.012, -0.008, -0.006, -0.006]]))


def coiled_closes() -> np.ndarray:
    """A loud history, a run to a closing high 28 bars ago, a dip, then a
    month of small days a little under it."""
    return 10 * np.exp(np.cumsum(np.r_[cyc([0.03, -0.026], 200), np.full(8, 0.012),
                                       [-0.02, -0.014], cyc([0.003, -0.002], 26)]))


def falling_closes() -> np.ndarray:
    return 10 * np.exp(np.cumsum(cyc([0.008, -0.012], 260)))


def setup_of(df, market="nasdaq"):
    row, why = E.screen_frame(df, market)
    return (row or {}).get("setup"), why


# ---------------------------------------------------------------------------
# the numbers are the brief's
# ---------------------------------------------------------------------------

def test_the_rule_numbers_are_the_ones_he_marked_and_they_carry_a_version():
    """The draft he judged on 34 live charts. Moving one is a new ruleset: bump
    BEST_BUYS_RULESET_VERSION and this table in the same commit."""
    assert config.BEST_BUYS_RULESET_VERSION == "1.2.0"
    assert E.SETUPS == ("coiled", "retest")
    got = {n: getattr(config, "BEST_BUYS_" + n) for n in (
        "MIN_TURNOVER", "TURNOVER_LEN", "ZERO_VOL_LEN", "MAX_ZERO_VOL_DAYS",
        "SMA_FAST", "SMA_SLOW", "MIN_CLOSE_VS_FAST", "RANGE_LEN", "MIN_RANGE_POS",
        "RSI_LEN", "RSI_MIN", "RSI_MAX", "CHANGE_LEN", "COIL_MIN_CHANGE_PCT",
        "COIL_MIN_BARS_SINCE_HIGH", "COIL_MIN_BELOW_HIGH_PCT", "ATR_LEN",
        "COIL_MAX_ATR_RANK", "EMAS", "COIL_MAX_EMA_SPREAD_PCT",
        "RETEST_MIN_BARS_SINCE_HIGH", "RETEST_MAX_BARS_SINCE_HIGH",
        "RETEST_MIN_BELOW_HIGH_PCT", "RETEST_MAX_BELOW_HIGH_PCT")}
    assert got == {
        "MIN_TURNOVER": {"asx": 300_000.0, "nasdaq": 3_000_000.0},
        "TURNOVER_LEN": 20, "ZERO_VOL_LEN": 20, "MAX_ZERO_VOL_DAYS": 1,
        "SMA_FAST": 20, "SMA_SLOW": 50, "MIN_CLOSE_VS_FAST": 0.99,
        "RANGE_LEN": 60, "MIN_RANGE_POS": 0.55,
        "RSI_LEN": 14, "RSI_MIN": 48.0, "RSI_MAX": 72.0,
        "CHANGE_LEN": 5, "COIL_MIN_CHANGE_PCT": -1.0,
        "COIL_MIN_BARS_SINCE_HIGH": 10, "COIL_MIN_BELOW_HIGH_PCT": 2.0,
        "ATR_LEN": 14, "COIL_MAX_ATR_RANK": 0.50, "EMAS": (9, 26, 43),
        "COIL_MAX_EMA_SPREAD_PCT": 6.0,
        "RETEST_MIN_BARS_SINCE_HIGH": 1, "RETEST_MAX_BARS_SINCE_HIGH": 10,
        "RETEST_MIN_BELOW_HIGH_PCT": 1.0, "RETEST_MAX_BELOW_HIGH_PCT": 9.0}
    # no "too extended" cap on the retest half: no number separated his yes from his no
    assert not [n for n in dir(config) if n.startswith("BEST_BUYS_") and "EXTEND" in n]


def test_every_per_market_setting_names_exactly_the_lens_markets():
    assert config.BEST_BUYS_MARKETS == ("asx", "nasdaq"), "no crypto: he asked for these two"
    per_market = {n: v for n, v in vars(config).items()
                  if n.startswith("BEST_BUYS_") and isinstance(v, dict)
                  and n != "BEST_BUYS_SECTOR_NAMES"}
    assert "BEST_BUYS_MIN_TURNOVER" in per_market
    for name, table in per_market.items():
        assert set(table) == set(config.BEST_BUYS_MARKETS), name
    for market in config.BEST_BUYS_MARKETS:
        assert market in config.MARKETS and market in config.BAR_FINAL, market


# ---------------------------------------------------------------------------
# the figures: each rule ON its line and just off it
# ---------------------------------------------------------------------------

def figures(**over) -> dict:
    """Figures of a name that is liquid, strong and STILL COILED, every one
    well inside its rule."""
    m = {"close": 10.0, "turnover": 50_000_000.0, "zero_vol_days": 0,
         "sma_fast": 9.8, "sma_slow": 9.5, "rsi": 60.0, "range_pos": 0.8,
         "high_close": 10.5, "bars_since_high": 25, "below_high_pct": 4.0,
         "change_pct": 1.0, "atr_pct": 1.5, "atr_rank": 0.2, "ema_spread_pct": 2.0}
    m.update(over)
    return m


def retest_figures(**over) -> dict:
    return figures(**{"bars_since_high": 4, "below_high_pct": 3.0, **over})


C = config
EPS = 1e-9


def test_the_base_figures_are_what_they_claim():
    assert E.liquid(figures(), "asx") is None and E.liquid(figures(), "nasdaq") is None
    assert E.strong(figures()) and E.coiled(figures()) and not E.retest(figures())
    assert E.classify(figures()) == "coiled"
    assert E.strong(retest_figures()) and E.retest(retest_figures()) and not E.coiled(retest_figures())
    assert E.classify(retest_figures()) == "retest"


@pytest.mark.parametrize("market", config.BEST_BUYS_MARKETS)
def test_turnover_AT_the_floor_is_liquid_and_a_dollar_under_is_not(market):
    floor = config.BEST_BUYS_MIN_TURNOVER[market]
    assert E.liquid(figures(turnover=floor), market) is None
    assert E.liquid(figures(turnover=floor + 1), market) is None
    assert E.liquid(figures(turnover=floor - 1), market) == "turnover under the floor"


def test_each_market_has_its_own_floor():
    """A$300k is liquid on the ASX and far too thin for NASDAQ's US$3M."""
    asx, nas = (config.BEST_BUYS_MIN_TURNOVER[m] for m in ("asx", "nasdaq"))
    assert asx < nas
    assert E.liquid(figures(turnover=asx), "asx") is None
    assert E.liquid(figures(turnover=asx), "nasdaq") == "turnover under the floor"
    with pytest.raises(KeyError):
        E.liquid(figures(), "crypto")


def test_one_untraded_day_is_allowed_and_two_are_not():
    most = config.BEST_BUYS_MAX_ZERO_VOL_DAYS
    assert E.liquid(figures(zero_vol_days=most), "asx") is None
    assert E.liquid(figures(zero_vol_days=most + 1), "asx") == "too many days with no trade"


@pytest.mark.parametrize("bad", [None, NAN])
@pytest.mark.parametrize("field", ["turnover", "zero_vol_days"])
def test_a_liquidity_figure_that_cannot_be_read_is_not_liquid(field, bad):
    assert E.liquid(figures(**{field: bad}), "asx") is not None


STRONG_CASES = [
    # close ABOVE the 50-day: level with it is not above
    ("on the 50-day", dict(close=10.0, sma_slow=10.0), False),
    ("a hair over the 50-day", dict(close=10.0, sma_slow=10.0 - EPS), True),
    # close AT OR ABOVE 0.99 x the 20-day
    ("at 0.99 x the 20-day", dict(close=C.BEST_BUYS_MIN_CLOSE_VS_FAST * 10.05, sma_fast=10.05,
                                   sma_slow=9.0), True),
    ("under 0.99 x the 20-day", dict(close=C.BEST_BUYS_MIN_CLOSE_VS_FAST * 10.05 - 1e-6,
                                      sma_fast=10.05, sma_slow=9.0), False),
    # at least 0.55 up the 60-day range
    ("range position on the line", dict(range_pos=C.BEST_BUYS_MIN_RANGE_POS), True),
    ("range position under it", dict(range_pos=C.BEST_BUYS_MIN_RANGE_POS - EPS), False),
    # RSI from 48 to 72, both ends in
    ("RSI 48", dict(rsi=C.BEST_BUYS_RSI_MIN), True),
    ("RSI under 48", dict(rsi=C.BEST_BUYS_RSI_MIN - 1e-6), False),
    ("RSI 72", dict(rsi=C.BEST_BUYS_RSI_MAX), True),
    ("RSI over 72", dict(rsi=C.BEST_BUYS_RSI_MAX + 1e-6), False),
]


@pytest.mark.parametrize("what, over, ok", STRONG_CASES, ids=[c[0] for c in STRONG_CASES])
def test_strong_at_each_boundary(what, over, ok):
    assert E.strong(figures(**over)) is ok, what
    # and the shape follows: a name that is not strong is on neither list
    if not ok:
        assert E.classify(figures(**over)) is None
        assert E.classify(retest_figures(**over)) is None


COILED_CASES = [
    # close ABOVE the 20-day (the strong half alone lets it sit 1% under)
    ("on the 20-day", dict(close=10.0, sma_fast=10.0), False),
    ("a hair over the 20-day", dict(close=10.0, sma_fast=10.0 - EPS), True),
    # five-day change ABOVE -1%
    ("five days exactly -1%", dict(change_pct=C.BEST_BUYS_COIL_MIN_CHANGE_PCT), False),
    ("five days a hair better", dict(change_pct=C.BEST_BUYS_COIL_MIN_CHANGE_PCT + EPS), True),
    # the closing high MORE than 10 bars ago
    ("high 10 bars ago", dict(bars_since_high=C.BEST_BUYS_COIL_MIN_BARS_SINCE_HIGH), False),
    ("high 11 bars ago", dict(bars_since_high=C.BEST_BUYS_COIL_MIN_BARS_SINCE_HIGH + 1), True),
    # close AT LEAST 2% under it
    ("2% under the high", dict(below_high_pct=C.BEST_BUYS_COIL_MIN_BELOW_HIGH_PCT), True),
    ("less than 2% under", dict(below_high_pct=C.BEST_BUYS_COIL_MIN_BELOW_HIGH_PCT - EPS), False),
    # ATR% in the lower half of its own history
    ("ATR rank on the half", dict(atr_rank=C.BEST_BUYS_COIL_MAX_ATR_RANK), True),
    ("ATR rank over the half", dict(atr_rank=C.BEST_BUYS_COIL_MAX_ATR_RANK + EPS), False),
    # the three EMAs within 6% of price of each other
    ("EMAs 6% apart", dict(ema_spread_pct=C.BEST_BUYS_COIL_MAX_EMA_SPREAD_PCT), True),
    ("EMAs over 6% apart", dict(ema_spread_pct=C.BEST_BUYS_COIL_MAX_EMA_SPREAD_PCT + EPS), False),
]


@pytest.mark.parametrize("what, over, ok", COILED_CASES, ids=[c[0] for c in COILED_CASES])
def test_coiled_at_each_boundary(what, over, ok):
    assert E.coiled(figures(**over)) is ok, what
    # (a high exactly 10 bars back, 4% under, is the other shape: a retest)
    other = "retest" if what == "high 10 bars ago" else None
    assert E.classify(figures(**over)) == ("coiled" if ok else other), what


RETEST_CASES = [
    # a closing high 1 to 10 bars ago: today's own high is not a retest
    ("the high is today", dict(bars_since_high=C.BEST_BUYS_RETEST_MIN_BARS_SINCE_HIGH - 1,
                               below_high_pct=0.0), False),
    ("the high is today, figure forced", dict(bars_since_high=0), False),
    ("high 1 bar ago", dict(bars_since_high=C.BEST_BUYS_RETEST_MIN_BARS_SINCE_HIGH), True),
    ("high 10 bars ago", dict(bars_since_high=C.BEST_BUYS_RETEST_MAX_BARS_SINCE_HIGH), True),
    ("high 11 bars ago", dict(bars_since_high=C.BEST_BUYS_RETEST_MAX_BARS_SINCE_HIGH + 1,
                              below_high_pct=1.5), False),
    # 1% to 9% under it, both ends in
    ("1% under", dict(below_high_pct=C.BEST_BUYS_RETEST_MIN_BELOW_HIGH_PCT), True),
    ("less than 1% under", dict(below_high_pct=C.BEST_BUYS_RETEST_MIN_BELOW_HIGH_PCT - EPS), False),
    ("9% under", dict(below_high_pct=C.BEST_BUYS_RETEST_MAX_BELOW_HIGH_PCT), True),
    ("more than 9% under", dict(below_high_pct=C.BEST_BUYS_RETEST_MAX_BELOW_HIGH_PCT + 1e-6), False),
]


@pytest.mark.parametrize("what, over, ok", RETEST_CASES, ids=[c[0] for c in RETEST_CASES])
def test_retest_at_each_boundary(what, over, ok):
    assert E.retest(retest_figures(**over)) is ok, what
    assert E.classify(retest_figures(**over)) == ("retest" if ok else None), what


def test_the_retest_half_asks_nothing_of_the_coiled_halfs_extras():
    """A loud, fast, stretched name can still be a retest: he said yes to the
    two most extended, and the brief ships no cap."""
    m = retest_figures(atr_rank=1.0, ema_spread_pct=40.0, change_pct=-8.0,
                       close=10.0, sma_fast=10.05, sma_slow=6.0)
    assert E.classify(m) == "retest"
    # and a figure only the coiled half reads may be missing altogether
    assert E.classify(retest_figures(atr_rank=None, ema_spread_pct=None, change_pct=None)) == "retest"


def test_a_name_is_never_on_both_lists():
    """The closing high is either more than 10 bars back or it is not."""
    assert (config.BEST_BUYS_COIL_MIN_BARS_SINCE_HIGH
            >= config.BEST_BUYS_RETEST_MAX_BARS_SINCE_HIGH), "the two windows overlap"
    for bars in range(0, config.BEST_BUYS_RANGE_LEN):
        for below in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 8.99, 9.0, 9.5, 20.0):
            m = figures(bars_since_high=bars, below_high_pct=below)
            assert not (E.coiled(m) and E.retest(m)), (bars, below)
            want = "coiled" if E.coiled(m) else "retest" if E.retest(m) else None
            assert E.classify(m) == want


@pytest.mark.parametrize("bad", [None, NAN])
@pytest.mark.parametrize("field", ["sma_fast", "sma_slow", "rsi", "range_pos", "bars_since_high",
                                   "below_high_pct", "change_pct", "atr_rank", "ema_spread_pct",
                                   "close"])
def test_a_figure_that_cannot_be_read_never_lists_a_name_and_never_raises(field, bad):
    """NaN discipline: every comparison is written so a NaN fails it. Only the
    fields a shape READS can unlist it (the retest half ignores three)."""
    if field == "close" and bad is None:
        return                                   # measure() always has a close
    coil, ret = figures(**{field: bad}), retest_figures(**{field: bad})
    assert E.classify(coil) is None, field
    if field in ("change_pct", "atr_rank", "ema_spread_pct"):
        assert E.classify(ret) == "retest"
    else:
        assert E.classify(ret) is None, field


# ---------------------------------------------------------------------------
# whole frames
# ---------------------------------------------------------------------------

def test_the_two_model_frames_land_on_their_lists_with_the_figures_behind_them():
    for closes, setup in ((coiled_closes(), "coiled"), (retest_closes(), "retest")):
        df = frame(closes)
        for market in config.BEST_BUYS_MARKETS:
            row, why = E.screen_frame(df, market)
            assert why is None and row["setup"] == setup, (setup, market, why)
        assert list(row) == ["setup", "last_bar", "price", "turnover", "vs_sma_fast_pct",
                             "vs_sma_slow_pct", "range_pos", "rsi", "change_pct", "high_close",
                             "bars_since_high", "below_high_pct", "atr_pct", "atr_rank",
                             "ema_spread_pct"]
        assert row["last_bar"] == "2026-12-24" and row["price"] == closes[-1]
        assert all(v is not None and (isinstance(v, str) or np.isfinite(v)) for v in row.values())
    assert setup_of(frame(falling_closes())) == (None, None), "screened, on neither list"


def test_measure_agrees_with_the_figures_worked_out_the_long_way():
    """Each figure against the plain definition in the brief, on a frame whose
    answers are not round."""
    df = frame(coiled_closes())
    c, h, lo, v = (df[k] for k in ("Close", "High", "Low", "Volume"))
    m = E.measure(E.clean(df))
    close = c.iloc[-1]
    assert m["close"] == close
    assert m["turnover"] == pytest.approx((c * v).iloc[-20:].mean())
    assert m["zero_vol_days"] == 0
    assert m["sma_fast"] == pytest.approx(c.iloc[-20:].mean())
    assert m["sma_slow"] == pytest.approx(c.iloc[-50:].mean())
    assert m["sma_fast"] == pytest.approx(sma(c, 20).iloc[-1])
    assert m["rsi"] == pytest.approx(rsi(c, 14).iloc[-1])
    hi60, lo60 = h.iloc[-60:].max(), lo.iloc[-60:].min()
    assert m["range_pos"] == pytest.approx((close - lo60) / (hi60 - lo60))
    assert m["high_close"] == c.iloc[-60:].max()
    assert m["bars_since_high"] == 28 == len(c) - 1 - int(np.argmax(c.to_numpy()))
    assert m["below_high_pct"] == pytest.approx((1 - close / c.iloc[-60:].max()) * 100)
    assert m["change_pct"] == pytest.approx((close / c.iloc[-6] - 1) * 100)
    atr_pct = atr(df, 14) / c
    assert m["atr_pct"] == pytest.approx(atr_pct.iloc[-1] * 100)
    hist = atr_pct.iloc[-config.BEST_BUYS_ATR_RANK_WINDOW:]
    assert m["atr_rank"] == pytest.approx((hist <= atr_pct.iloc[-1]).mean())
    emas = [c.ewm(span=n, adjust=False).mean().iloc[-1] for n in (9, 26, 43)]
    assert m["ema_spread_pct"] == pytest.approx((max(emas) - min(emas)) / close * 100)


@pytest.mark.parametrize("market", config.BEST_BUYS_MARKETS)
def test_the_turnover_floor_on_a_whole_frame(market):
    """Same chart, three volumes: just over the market's floor, just under, none."""
    closes = retest_closes()
    floor = config.BEST_BUYS_MIN_TURNOVER[market]
    per_share = floor / closes[-20:].mean()
    assert setup_of(frame(closes, vol=per_share * 1.001), market) == ("retest", None)
    assert setup_of(frame(closes, vol=per_share * 0.999), market) == (None, "turnover under the floor")
    assert setup_of(frame(closes, vol=0.0), market) == (None, "turnover under the floor")


def test_untraded_days_on_a_whole_frame():
    closes = retest_closes()
    n = config.BEST_BUYS_ZERO_VOL_LEN

    def with_zero(*back):
        vol = np.full(len(closes), 5_000_000.0)
        for b in back:
            vol[-b] = 0.0
        return setup_of(frame(closes, vol=vol), "asx")

    assert with_zero(3) == ("retest", None), "one untraded day in 20 is allowed"
    assert with_zero(3, 9) == (None, "too many days with no trade")
    assert with_zero(1, n) == (None, "too many days with no trade"), "the 20th bar back counts"
    assert with_zero(3, n + 1) == ("retest", None), "the 21st does not"
    # a NaN volume is a day with no trade, never a guess
    vol = np.full(len(closes), 5_000_000.0)
    vol[[-2, -4]] = np.nan
    assert setup_of(frame(closes, vol=vol), "asx") == (None, "too many days with no trade")


def test_a_tie_at_the_closing_high_counts_from_the_fresher_bar():
    """The coiled model's high is 28 bars back. Close at exactly that price 5
    bars ago and the high is 5 bars old: the same chart is a retest, not a coil."""
    closes = coiled_closes()
    assert E.measure(E.clean(frame(closes)))["bars_since_high"] == 28
    tied = closes.copy()
    tied[-6] = closes[-29]
    assert tied[-6] == tied[-60:].max() == tied[-29]
    m = E.measure(E.clean(frame(tied)))
    assert m["bars_since_high"] == 5 and m["high_close"] == tied[-29]
    assert setup_of(frame(tied)) == ("retest", None)
    assert setup_of(frame(closes)) == ("coiled", None)


def test_the_closing_high_is_of_closes_and_of_the_last_60_bars_only():
    closes = coiled_closes()
    old = closes.copy()
    old[-61] = closes.max() * 3                    # a spike just outside the window
    assert E.measure(E.clean(frame(old)))["high_close"] == closes[-60:].max()
    df = frame(closes)
    df.iloc[-2, df.columns.get_loc("High")] = closes.max() * 1.5   # a wick, not a close
    m = E.measure(E.clean(df))
    assert m["high_close"] == closes[-60:].max() and m["bars_since_high"] == 28


def test_the_high_bars_window_edges_on_whole_frames():
    """A rise to a high k bars ago, then a 3% step down held flat: a retest for
    k = 1..10, and never one at k = 0 or beyond 10."""
    def shape(k):
        up = 10 * np.exp(np.cumsum(cyc([0.012, -0.008], (260 - k) | 1)))   # ends on an up day
        return np.r_[up, np.full(k, up[-1] * 0.97)] if k else up

    seen = {}
    for k in range(0, 14):
        df = frame(shape(k))
        m = E.measure(E.clean(df))
        assert m["bars_since_high"] == k
        seen[k] = E.retest(m)
    assert seen == {k: 1 <= k <= 10 for k in range(0, 14)}


def test_short_history_is_not_screened():
    closes = retest_closes()
    need = config.BEST_BUYS_MIN_BARS
    assert setup_of(frame(closes[-need:]))[1] is None
    assert setup_of(frame(closes[-(need - 1):])) == (None, "short history")
    # bars without a usable close do not count towards the history
    df = frame(closes[-need:])
    df.iloc[5, df.columns.get_loc("Close")] = np.nan
    assert setup_of(df) == (None, "short history")
    assert need >= max(config.BEST_BUYS_RANGE_LEN, config.BEST_BUYS_SMA_SLOW,
                       config.BEST_BUYS_ATR_RANK_MIN_PERIODS + config.BEST_BUYS_ATR_LEN)


def _halted():
    c = retest_closes()
    df = frame(np.r_[c[:-30], np.full(30, c[-31])])
    df.iloc[-30:, df.columns.get_loc("Volume")] = 0.0
    for col in ("Open", "High", "Low"):
        df.iloc[-30:, df.columns.get_loc(col)] = c[-31]
    return df


def _all_nan():
    df = frame(retest_closes())
    df.loc[:, :] = np.nan
    return df


def _sprinkled():
    df = frame(coiled_closes())
    df.iloc[::7, df.columns.get_loc("High")] = np.nan
    df.iloc[3::11, df.columns.get_loc("Volume")] = np.inf
    df.iloc[40, df.columns.get_loc("Close")] = -1.0
    df.iloc[41, df.columns.get_loc("Close")] = np.inf
    return df


AWKWARD = {
    "None": lambda: None,
    "empty": lambda: pd.DataFrame(),
    "no rows": lambda: frame(retest_closes()).iloc[:0],
    "a column missing": lambda: frame(retest_closes()).drop(columns=["Volume"]),
    "lower-case columns": lambda: frame(retest_closes()).rename(columns=str.lower),
    "every value NaN": _all_nan,
    "one bar": lambda: frame(retest_closes()).iloc[-1:],
    "flat for ever": lambda: frame(np.full(260, 5.0), wick=0.0),
    "flat with volume zero": lambda: frame(np.full(260, 5.0), wick=0.0, vol=0.0),
    "halted for 30 days": _halted,
    "zero prices": lambda: frame(np.zeros(260)),
    "NaN and inf sprinkled": _sprinkled,
    "a sub-cent price": lambda: frame(retest_closes() * 1e-4, vol=1e12),
    "huge numbers": lambda: frame(retest_closes() * 1e12, vol=1e15),
}
# The awkward frames that still hold a real chart: listed is fine, a crash is not.
_MAY_LIST = {"NaN and inf sprinkled", "a sub-cent price", "huge numbers"}


@pytest.mark.parametrize("name", sorted(AWKWARD))
@pytest.mark.parametrize("market", config.BEST_BUYS_MARKETS)
def test_awkward_frames_never_raise_and_broken_ones_are_never_listed(name, market):
    row, why = E.screen_frame(AWKWARD[name](), market)
    if name not in _MAY_LIST:
        assert row is None, (name, row)
    if row is not None:
        assert all(isinstance(v, str) or np.isfinite(v) for v in row.values()), row
    assert why is None or isinstance(why, str)


def test_why_each_broken_frame_was_left_out():
    assert setup_of(AWKWARD["None"]())[1] == "short history"
    assert setup_of(AWKWARD["a column missing"]())[1] == "short history"
    assert setup_of(AWKWARD["every value NaN"]())[1] == "short history"
    assert setup_of(AWKWARD["zero prices"]())[1] == "short history"
    assert setup_of(AWKWARD["halted for 30 days"]())[1] == "turnover under the floor"
    # a flat line trades but has no RSI and no range: screened, on neither list
    assert setup_of(AWKWARD["flat for ever"](), "asx") == (None, None)
    m = E.measure(E.clean(AWKWARD["flat for ever"]()))
    assert m["rsi"] is None and m["range_pos"] is None
    # the scale of the price changes nothing
    assert setup_of(AWKWARD["a sub-cent price"]()) == ("retest", None)
    assert setup_of(AWKWARD["huge numbers"]()) == ("retest", None)


# ---------------------------------------------------------------------------
# clean()
# ---------------------------------------------------------------------------

def test_clean_sorts_dedups_and_drops_bars_without_a_usable_close():
    df = frame(retest_closes()[-10:])
    last = df.index[-1]
    dup = df.iloc[[-1]].copy()
    dup["Close"] = 123.0
    messy = pd.concat([df.iloc[::-1], dup])        # descending, then a second copy of the last day
    messy.iloc[2, messy.columns.get_loc("Close")] = np.nan
    messy.iloc[3, messy.columns.get_loc("Close")] = 0.0
    messy.iloc[4, messy.columns.get_loc("Close")] = np.inf
    messy["Extra"] = "x"
    before = messy.copy(deep=True)
    out = E.clean(messy)
    pd.testing.assert_frame_equal(messy, before)   # the input is never touched
    assert list(out.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert out.index.is_monotonic_increasing and out.index.is_unique
    assert len(out) == 10 - 3
    assert out.loc[last, "Close"] == 123.0, "of two bars for one day the later one is kept"
    assert (out.dtypes == float).all() and np.isfinite(out.to_numpy()).all()
    assert (out["Close"] > 0).all()


def test_clean_reads_a_missing_volume_as_zero_and_a_missing_high_or_low_as_the_close():
    df = frame(retest_closes()[-6:])
    df.iloc[1, df.columns.get_loc("Volume")] = np.nan
    df.iloc[2, df.columns.get_loc("Volume")] = -50.0
    df.iloc[3, df.columns.get_loc("High")] = np.nan
    df.iloc[3, df.columns.get_loc("Low")] = np.inf
    df.iloc[4, df.columns.get_loc("Open")] = np.nan
    out = E.clean(df)
    assert len(out) == 6
    assert out["Volume"].iloc[1] == 0.0 and out["Volume"].iloc[2] == 0.0
    assert out["High"].iloc[3] == out["Low"].iloc[3] == out["Close"].iloc[3]
    assert out["Open"].iloc[4] == out["Close"].iloc[4]


@pytest.mark.parametrize("bad", [None, pd.DataFrame(), pd.DataFrame({"Close": [1.0, 2.0]})])
def test_clean_hands_back_an_empty_frame_never_a_guess(bad):
    out = E.clean(bad)
    assert len(out) == 0 and list(out.columns) == ["Open", "High", "Low", "Close", "Volume"]


def test_a_shuffled_frame_screens_exactly_as_the_sorted_one():
    df = frame(coiled_closes())
    shuffled = df.iloc[np.random.default_rng(0).permutation(len(df))]
    assert E.screen_frame(shuffled, "asx") == E.screen_frame(df, "asx")


def test_the_rules_are_deterministic_and_leave_the_frame_alone():
    for closes in (coiled_closes(), retest_closes(), falling_closes()):
        df = frame(closes)
        before = df.copy(deep=True)
        first = E.screen_frame(df, "nasdaq")
        assert E.screen_frame(df, "nasdaq") == first == E.screen_frame(before, "nasdaq")
        pd.testing.assert_frame_equal(df, before)


def test_only_the_bars_handed_in_are_read():
    """Completed bars only is the caller's job (run.py drops the forming one);
    the engine's part is to read the LAST bar it is given as the day. Cut the
    frame back and the answer is the shorter frame's own."""
    df = frame(retest_closes())
    row, _ = E.screen_frame(df.iloc[:-1], "asx")
    m = E.measure(E.clean(df.iloc[:-1]))
    assert m["close"] == df["Close"].iloc[-2]
    assert row is None or row["last_bar"] == E.day(df.index[-2])
    assert E.day(pd.Timestamp("2026-12-24 16:40", tz="Australia/Sydney")) == "2026-12-24"


# ---------------------------------------------------------------------------
# sectors
# ---------------------------------------------------------------------------

def test_every_bucket_has_a_display_name_and_every_name_a_bucket():
    buckets = {v for v in config.VIVEK_BOT_SECTOR_GICS.values() if v}
    assert buckets == set(config.BEST_BUYS_SECTOR_NAMES), (
        buckets ^ set(config.BEST_BUYS_SECTOR_NAMES))
    assert len(buckets) == 11, "GICS has eleven sectors"
    for key, name in config.BEST_BUYS_SECTOR_NAMES.items():
        assert name and name.lower() == key and name[0].isupper(), (key, name)
    assert config.BEST_BUYS_NO_SECTOR == "No sector listed"
    assert config.BEST_BUYS_NO_SECTOR not in config.BEST_BUYS_SECTOR_NAMES.values()


@pytest.mark.parametrize("label, want", sorted(config.VIVEK_BOT_SECTOR_GICS.items()))
def test_bucket_and_sector_name_over_every_label_the_site_buckets(label, want):
    for spelt in (label, label.upper(), label.title(), f"  {label}  "):
        assert E.bucket(spelt) == want, spelt
    name = E.sector_name(E.bucket(label))
    if want:
        assert name == config.BEST_BUYS_SECTOR_NAMES[want]
    else:
        assert name == config.BEST_BUYS_NO_SECTOR
    # a bucket's own name is a label too, and lands on itself
    assert E.bucket(want) == want


def test_the_labels_the_two_lists_really_carry_all_land_in_a_bucket():
    """Yahoo's eleven (the saved sector map, NASDAQ) and a few of the ASX's
    industry groups: none may fall through as an unknown label."""
    yahoo = ("Technology", "Healthcare", "Financial Services", "Consumer Cyclical",
             "Industrials", "Communication Services", "Consumer Defensive", "Real Estate",
             "Basic Materials", "Energy", "Utilities")
    assert {E.bucket(s) for s in yahoo} == set(config.BEST_BUYS_SECTOR_NAMES)
    for asx in ("Capital Goods", "Materials", "Banks", "Software & Services"):
        assert E.bucket(asx) in config.BEST_BUYS_SECTOR_NAMES, asx
    for none in ("Not Applic", "Class Pend", "", "   ", None):
        assert E.bucket(none) == "" and E.sector_name(E.bucket(none)) == "No sector listed"


def test_a_label_the_table_does_not_know_is_kept_and_named_as_it_is():
    assert E.bucket("Space Mining") == "space mining"
    assert E.sector_name("space mining") == "Space mining"
    assert E.sector_name(None) == E.sector_name("") == config.BEST_BUYS_NO_SECTOR
    assert E.bucket(0) == "" and E.bucket(float("nan")) == "nan"   # odd, never a crash


# ---------------------------------------------------------------------------
# config first: no number typed into the rules
# ---------------------------------------------------------------------------

RULE_FUNCS = ("weekly", "liquidity", "measure", "liquid", "strong", "coiled", "retest", "classify",
              "screen_frame")
THRESHOLD_FUNCS = ("liquid", "strong", "coiled", "retest", "classify")
ENGINE_FILES = ("engine.py", "thumbs.py")


def _functions(path: pathlib.Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _numbers(node):
    return [n for n in ast.walk(node) if isinstance(n, ast.Constant)
            and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)]


def test_the_rule_functions_carry_no_number_of_their_own():
    """0 and 1 are structure (`iloc[-1]`, `1.0 - close / high`), and the float
    100.0 is the percent unit. Anything else in a rule function is a threshold
    typed in instead of read from config.BEST_BUYS_*, which a retune of config
    would then silently not move. The functions that compare a figure against
    a threshold may hold no number AT ALL."""
    fns = _functions(LENS / "engine.py")
    assert [n for n in RULE_FUNCS if n not in fns] == [], "rule functions renamed or moved"
    offenders = []
    for name in RULE_FUNCS:
        for node in _numbers(fns[name]):
            ok = float(node.value) in (0.0, 1.0) or (isinstance(node.value, float) and node.value == 100.0)
            if name in THRESHOLD_FUNCS or not ok:
                offenders.append(f"{name}:{node.lineno}: bare literal {node.value!r}")
    assert offenders == [], "read it from config.BEST_BUYS_*:\n  " + "\n  ".join(offenders)


def test_every_threshold_comparison_reads_config():
    """In the functions that decide, every comparison is a figure against a
    config.BEST_BUYS_* number, a figure against another figure (close against
    its averages), or the `None in (...)` guard."""
    fns = _functions(LENS / "engine.py")
    n_config = 0
    for name in ("liquid", "strong", "coiled", "retest"):
        compares = [n for n in ast.walk(fns[name]) if isinstance(n, ast.Compare)]
        assert compares, name
        for cmp in compares:
            text = ast.unparse(cmp)
            if "config.BEST_BUYS_" in text:
                n_config += 1
                continue
            assert text.startswith("None in ") or " is None" in text or \
                text in ("m['close'] > m['sma_slow']", "m['close'] > m['sma_fast']",
                         "m['turnover'] >= floor"), \
                f"{name}: {text} compares against something that is not config"
    assert n_config == 11, n_config   # 1 liquidity + 3 strong + 5 coiled + 2 retest
    assert "floor = config.BEST_BUYS_MIN_TURNOVER[market]" in ast.unparse(fns["liquid"])


def _best_buys_numbers() -> set:
    out = set()

    def add(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            out.add(float(x))
        elif isinstance(x, dict):
            for v in x.values():
                add(v)
        elif isinstance(x, (tuple, list)):
            for v in x:
                add(v)
    for name in dir(config):
        if name.startswith("BEST_BUYS_"):
            add(getattr(config, name))
    return out


def test_no_config_value_is_retyped_in_the_engine_or_the_chart_builder():
    """The whole-module sweep (values of 10 and over; 100 is the percent unit).
    Signature defaults are exempt by node identity."""
    tunables = {v for v in _best_buys_numbers() if v >= 10 and v != 100.0}
    assert {20.0, 50.0, 60.0, 14.0, 48.0, 72.0, 200.0, 120.0, 90.0, 300_000.0} <= tunables
    offenders = []
    for fname in ENGINE_FILES:
        tree = ast.parse((LENS / fname).read_text(encoding="utf-8"))
        exempt = set()
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for d in list(fn.args.defaults) + [k for k in fn.args.kw_defaults if k]:
                    exempt.update(id(x) for x in ast.walk(d))
        for node in _numbers(tree):
            if float(node.value) in tunables and id(node) not in exempt:
                offenders.append(f"{fname}:{node.lineno}: bare {node.value} is a config value")
    assert offenders == [], "\n  ".join(offenders)


def test_every_config_name_the_lens_reads_exists_and_the_rules_borrow_nobody_elses():
    """The engine reads BEST_BUYS_* and the one shared sector table. A bot or
    scan threshold read here would tie a watchlist rule to a trading one."""
    missing, borrowed, read = [], [], set()
    for path in sorted(LENS.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                    and node.value.id == "config":
                read.add(node.attr)
                if not hasattr(config, node.attr):
                    missing.append(f"{path.name}:{node.lineno}: config.{node.attr}")
                if path.name in ENGINE_FILES and not (
                        node.attr.startswith("BEST_BUYS_") or node.attr == "VIVEK_BOT_SECTOR_GICS"):
                    borrowed.append(f"{path.name}:{node.lineno}: config.{node.attr}")
            if isinstance(node, ast.ImportFrom) and node.module == "scanner.config":
                for a in node.names:
                    read.add(a.name)
                    if not hasattr(config, a.name):
                        missing.append(f"{path.name}:{node.lineno}: {a.name}")
    assert missing == [] and borrowed == [], (missing, borrowed)
    # run.py's own borrowings, each for a stated reason: the bar-final table,
    # the market registry (its timezone) -- and nothing of the bot's.
    others = {n for n in read if not n.startswith("BEST_BUYS_")}
    # products.py: the shared product-name patterns (funds and trusts are left out).
    assert others == {"VIVEK_BOT_SECTOR_GICS", "BAR_FINAL", "MARKETS",
                      "PRODUCT_NAME_PATTERNS", "VIVEK_BOT_LIC_PATTERNS", "VIVEK_BOT_LIC_SECTORS",
                      "VIVEK_BOT_PRODUCT_CLASS_PATTERNS", "VIVEK_BOT_REFUSE_SYMBOLS"}, others
    # and nothing in config's block is dead weight
    declared = {n for n in dir(config) if n.startswith("BEST_BUYS_")}
    assert declared - read == set(), f"declared, never read by the lens: {declared - read}"


def test_every_indicator_call_passes_its_config_length():
    """`rsi(c)` would be a 14-bar RSI because that is the helper's default, not
    because config said so."""
    calls = []
    for fname in ENGINE_FILES:
        tree = ast.parse((LENS / fname).read_text(encoding="utf-8"))
        calls += [(fname, n) for n in ast.walk(tree) if isinstance(n, ast.Call)
                  and getattr(n.func, "id", None) in ("sma", "rsi", "atr")]
    assert len(calls) >= 5, "the indicator calls vanished - is the gate still aimed?"
    for fname, n in calls:
        assert len(n.args) + len(n.keywords) >= 2, f"{fname}:{n.lineno} omits its length"
        length = n.args[1] if len(n.args) >= 2 else n.keywords[0].value
        text = ast.unparse(length)
        assert not _numbers(length) and ("config.BEST_BUYS_" in text or text == "int(p)"), \
            f"{fname}:{n.lineno}: {ast.unparse(n)}"


def test_the_engine_reads_each_length_from_config_at_call_time(monkeypatch):
    """Not a copy taken at import: move a config number and the rule moves."""
    df = frame(retest_closes())
    assert setup_of(df) == ("retest", None)
    monkeypatch.setattr(config, "BEST_BUYS_RETEST_MAX_BELOW_HIGH_PCT", 1.5)
    assert setup_of(df) == (None, None)
    monkeypatch.undo()
    monkeypatch.setattr(config, "BEST_BUYS_MIN_BARS", 10_000)
    assert setup_of(df) == (None, "short history")
    monkeypatch.undo()
    monkeypatch.setitem(config.BEST_BUYS_MIN_TURNOVER, "nasdaq", 1e12)
    assert setup_of(df) == (None, "turnover under the floor")
    monkeypatch.undo()
    monkeypatch.setattr(config, "BEST_BUYS_RANGE_LEN", 30)
    assert E.measure(E.clean(frame(coiled_closes())))["bars_since_high"] == 28
    monkeypatch.setattr(config, "BEST_BUYS_RANGE_LEN", 20)
    assert E.measure(E.clean(frame(coiled_closes())))["bars_since_high"] < 20
