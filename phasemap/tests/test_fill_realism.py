"""Backtest fill realism: how PhaseMap's replay counts a purchase.

entry_mid is a resting limit order. It is bought only when price trades back to
it after the signal bar (2026-07-20, review H4 / ruleset 1.3.1), at the level,
or at the open of a bar that opens through it.

A signal whose price never comes back is no purchase at all (2026-12-23). Until
then it was booked at the signal bar's close, "the price a taker could really
get". But nobody knows on the day that it will never come back, and the ones
that never do are the ones that ran away: made-up prices with nothing in them
showed a gain of over 1% at 20 sessions that way (the last test).
"""

from types import SimpleNamespace

import numpy as np
import pytest

from phasemap.backtest.harness import _finalize, random_baseline, run_ticker
from phasemap.config import CONFIG
from scripts.alert_edge_report import clustered_se
from tests.made_up_market import market

W = CONFIG.stats_window_bars
BOTH = pytest.mark.parametrize("direction", ["bullish", "bearish"])


def _sig(i, direction="bullish", entry_mid=95.0, **outcome):
    return {"signal_index": i, "direction": direction, "entry_mid": entry_mid,
            "t1_consumed_bar": None, "dead_bar": None, "stalled_bar": None, **outcome}


def _ind(close, low, high, opens=None):
    """opens None = every bar opens where the last one closed (no gaps)."""
    opens = [close[0]] + list(close[:-1]) if opens is None else opens
    return SimpleNamespace(**{k: np.array(v, dtype=float) for k, v in
                              dict(open=opens, close=close, low=low, high=high).items()})


def _bars(moves, direction="bullish"):
    """A signal at 100 on bar 0, its order 5 below, then bars of (open, low,
    high, close) in points the signal's way: 7 = up 7 for a long, down 7 for a
    short, so one table tests both sides."""
    way = 1 if direction == "bullish" else -1
    o, lo, hi, c = np.array([(0, -1, 1, 0), *moves], dtype=float).T
    lo, hi = (100 + lo, 100 + hi) if way > 0 else (100 - hi, 100 - lo)
    return _ind(100 + way * c, lo, hi, 100 + way * o), 100 - way * 5


def _gain(paid, sold, direction):
    return pytest.approx((sold / paid - 1) * (1 if direction == "bullish" else -1), abs=1e-4)


# ── it came back ───────────────────────────────────────────────────────────

def test_retrace_into_the_band_fills_at_entry_mid():
    # price dips through 95 on bar 2 → the mid limit really fills, and the
    # 5-session horizon counts from THAT bar (REFINE200 #200): close[7].
    closes = [100,  99,  94, 100, 106, 112, 118, 121]
    lows   = [ 98,  96,  93,  98, 104, 110, 116, 119]
    highs  = [101, 100,  99, 101, 107, 113, 119, 122]
    sig = _sig(0, entry_mid=95.0)
    _finalize(sig, _ind(closes, lows, highs))
    assert sig["fill"] == "entry_mid" and sig["fill_price"] == pytest.approx(95.0)
    assert sig["fill_bar"] == 2
    assert sig["fwd_5"] == pytest.approx(121 / 95 - 1, abs=1e-4)    # from the mid, at the fill


def test_a_late_fill_is_not_credited_sessions_before_it_existed():
    """REFINE200 #200, the finder's probe: signal close 11, a rally to 12 for
    nine bars, the 10.5 mid first trades at bar 10. Measured from the signal
    bar, fwd_5 was +14.3% for a position that did not exist until bar 10 —
    and for a bull late fill that return is guaranteed positive."""
    closes = [11] + [12] * 9 + [10.6] + [11.0] * 10
    lows   = [10.9] + [11.9] * 9 + [10.4] + [10.8] * 10
    highs  = [11.1] + [12.1] * 9 + [10.9] + [11.1] * 10
    sig = _sig(0, entry_mid=10.5)
    _finalize(sig, _ind(closes, lows, highs))
    assert sig["fill"] == "entry_mid" and sig["fill_bar"] == 10
    assert sig["fwd_5"] == pytest.approx(11.0 / 10.5 - 1, abs=1e-4)
    assert sig["fwd_5"] != pytest.approx(12 / 10.5 - 1, abs=1e-4)


@BOTH
def test_a_bar_that_opens_through_the_level_fills_at_its_open(direction):
    """A buy limit gapped through gets the better price. Booked at the level it
    read as a loss nobody took: the gap from 5 below to 8 below."""
    ind, level = _bars([(2, 1, 3, 2), (-8, -10, -6, -7), *[(-7, -9, 0, -k) for k in range(6)]], direction)
    sig = _sig(0, direction, level)
    _finalize(sig, ind)
    opened = 92 if direction == "bullish" else 108
    assert (sig["fill"], sig["fill_price"], sig["fill_bar"]) == ("open", opened, 2)
    assert sig["fwd_5"] == _gain(opened, ind.close[7], direction)
    assert sig["mae"] == _gain(opened, 90 if direction == "bullish" else 110, direction)


@BOTH
def test_a_touch_to_the_tick_fills_and_a_tick_short_does_not(direction):
    for reach, fill in ((-5, "entry_mid"), (-4.99, "none")):
        ind, level = _bars([(0, reach, 1, 0)] * W, direction)
        sig = _sig(0, direction, level)
        _finalize(sig, ind)
        assert sig["fill"] == fill, reach


@BOTH
def test_the_order_rests_for_the_window_and_no_longer(direction):
    quiet, touch = (3, 2, 4, 3), (3, -6, 4, 3)
    for bar, fill in ((W, "entry_mid"), (W + 1, "none")):
        ind, level = _bars([touch if k == bar else quiet for k in range(1, W + 30)], direction)
        sig = _sig(0, direction, level)
        _finalize(sig, ind)
        assert sig["fill"] == fill and sig["fill_bar"] == (W if fill == "entry_mid" else None)
        # bought on the window's last bar it still has its 20 sessions ahead of it
        assert sig["fwd_20"] == (_gain(level, ind.close[W + 20], direction) if fill == "entry_mid" else None)


@BOTH
def test_mae_is_the_worst_print_of_the_window_against_the_price_paid(direction):
    down = {3: -5, 4: -9, W: -12, W + 1: -40}          # bought on bar 3; the last one is outside
    ind, level = _bars([(0, down.get(k, -1), 1, 0) for k in range(1, W + 10)], direction)
    sig = _sig(0, direction, level)
    _finalize(sig, ind)
    assert sig["fill_bar"] == 3
    assert sig["mae"] == _gain(level, 88 if direction == "bullish" else 112, direction)


# ── it never did ───────────────────────────────────────────────────────────

@BOTH
def test_a_signal_whose_price_never_came_back_is_no_purchase(direction):
    """It ran straight away. The old way booked +20% at the close of a day on
    which nobody could know the order would never fill."""
    ind, level = _bars([(4 * k, 4 * k - 1, 4 * k + 5, 4 * k + 4) for k in range(W)], direction)
    sig = _sig(0, direction, level, t1_consumed_bar=6, stalled_bar=4)
    _finalize(sig, ind)
    assert sig["fill"] == "none"
    assert [sig[k] for k in ("fill_price", "fill_bar", "fwd_5", "fwd_10", "fwd_20", "mae")] == [None] * 6
    # the setup's own outcome does not ask whether anyone got in
    assert (sig["t1_hit"], sig["time_to_t1"], sig["stall_class"]) == (True, 6, "cut_winner")


@BOTH
def test_a_window_the_data_cut_short_is_waiting_not_never(direction):
    for bars, fill in ((W, "none"), (W - 1, "waiting")):
        ind, level = _bars([(0, -1, 1, 0)] * bars, direction)
        sig = _sig(0, direction, level)
        _finalize(sig, ind)
        assert sig["fill"] == fill and sig["fill_price"] is None and sig["fwd_5"] is None


# ── what it comes to ───────────────────────────────────────────────────────

def _as_it_was(sig, ind, h):
    """fwd_<h> as it was booked until 2026-12-23: at the level whatever the bar
    opened at, and at the signal day's close when price never came back."""
    i, level, bull = sig["signal_index"], sig["entry_mid"], sig["direction"] == "bullish"
    back = [k for k in range(i + 1, min(len(ind.close), i + W + 1))
            if (ind.low[k] <= level if bull else ind.high[k] >= level)]
    at, paid = (back[0], level) if back else (i, ind.close[i])
    if at + h >= len(ind.close):
        return None
    return (1 if bull else -1) * (ind.close[at + h] / paid - 1)


@pytest.mark.slow
def test_on_prices_with_nothing_in_them_the_gain_is_zero():
    """Eight made-up markets of 30 shares and five years. Every step of every
    price is a fair bet, so whatever the replay prints is its own doing. The
    signals of one month of one market win and lose together, so the errors
    count months, not signals."""
    now, was, days = ({h: {} for h in CONFIG.fwd_return_bars} for _ in range(3))
    fills = {}
    for seed in range(8):
        frames = {t: f.reset_index(names="Date") for t, f in market(30, 1250, seed=seed)[0].items()}
        signals = []
        for t, df in frames.items():
            ind = SimpleNamespace(**{c.lower(): df[c].to_numpy() for c in ("Low", "High", "Close")})
            for s in run_ticker(t, df, "nasdaq"):
                signals.append(s)
                fills[s["fill"]] = fills.get(s["fill"], 0) + 1
                for h in CONFIG.fwd_return_bars:
                    month = (seed, s["signal_date"][:7])
                    now[h].setdefault(month, []).append(s[f"fwd_{h}"])
                    was[h].setdefault(month, []).append(_as_it_was(s, ind, h))
        line = random_baseline(frames, signals)["matched"]
        for h in CONFIG.fwd_return_bars:
            days[h][seed] = [line[f"fwd_{h}"]]

    def errors_from_zero(by):
        rows = [v for g in by.values() for v in g if v is not None]
        return sum(rows) / len(rows) / clustered_se(by.values())
    assert fills["none"] > 400 and fills["open"] > 400          # both rules were at work
    for h in CONFIG.fwd_return_bars:
        assert abs(errors_from_zero(now[h])) < 2, h
        assert abs(errors_from_zero(days[h])) < 2, h            # and so is the line beside it
        assert errors_from_zero(was[h]) > 3, h                  # the old way saw a gain in nothing
