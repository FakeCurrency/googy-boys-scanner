"""A real late-session move is not a share split (review finding, 2026-12-22).

THE DEFECT. `mark_sanity._split_ratio` compared the last accepted mark with the
vendor's CLOSE for the mark's own session and called any listed ratio a split.
That holds only when the mark WAS that session's close. A mark taken in
session, then a real halving later the same session, left the close a clean 2.0
from the mark with no history rewritten; when the move was accepted on a later
day the row was restated (entry, stop and targets halved, units doubled) and
the real loss left the track record and the loss guard.

THE RULE NOW. A ratio is a split only when the vendor's bar for the mark's own
session NO LONGER CONTAINS the mark. A real move leaves that bar alone, so the
mark is still a price of its day (Low <= mark <= High); a split moves the bar
a whole ratio away.

WHAT THIS FILE HOLDS
  * the three reproduced moves (-50%, +50%, -66.7% late in the mark's session)
    are booked as real: by the function, by `_mark_sanity`, and by a real
    `run_market` on a scratch book, where the loss guard sees the loss on the
    run that accepts it;
  * a true split or consolidation at EVERY ratio in config.VIVEK_SPLIT_RATIOS
    is still restated exactly as before (2:1, 3:1, 10:1 and 1:10 by name);
  * every input the new test cannot read (no High/Low, NaN, zero, a bar that
    contradicts itself, no bar for the mark's day ...) gives the answer the
    rule gave before it existed, never a refused split;
  * a dividend re-basing history after the mark does not hide a real move
    (the High-side allowance, config.VIVEK_SPLIT_REBASE_TOL);
  * the one shape that still fools it, stated: a true split whose eve itself
    spanned the ratio;
  * the rule differs from the old one ONLY where the mark's own bar holds the
    mark: a seeded differential run, and the frozen real bars under
    tests/fixtures/history/asx.

No test here reads the clock or the network: every `now` is passed in.
"""

import datetime as dt
import json
import math
import random
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner import data as sdata
from scanner import exchange_data
from scanner import vivek_journal as vj
from scanner.broker import mark_sanity as ms
from scanner.broker import vivek_run as vr

pytestmark = pytest.mark.risk

TOL = float(config.VIVEK_SPLIT_RATIO_TOL)          # Low side, and the ratio match
UP = float(config.VIVEK_SPLIT_REBASE_TOL)          # High side (a dividend re-base)
LIMIT = float(config.VIVEK_MARK_SANITY_PCT["asx"])
RATIOS = tuple(float(r) for r in config.VIVEK_SPLIT_RATIOS)

# Unit tests: three consecutive sessions. The mark is taken on TUE, the move is
# accepted on WED.
MON, TUE, WED = "2024-03-04", "2024-03-05", "2024-03-06"


@pytest.fixture(autouse=True)
def _quiet(stub_alerts):
    """Every path here reaches an alert (the 2nd refused print, a restated
    split); none may leave the test process or touch the alert state."""


def _bars(*rows):
    """A daily frame from (iso_date, open, high, low, close) rows: the shape
    data.download hands the runner (float OHLCV on a DatetimeIndex)."""
    idx = pd.DatetimeIndex([pd.Timestamp(r[0]) for r in rows])
    return pd.DataFrame({"Open": [float(r[1]) for r in rows],
                         "High": [float(r[2]) for r in rows],
                         "Low": [float(r[3]) for r in rows],
                         "Close": [float(r[4]) for r in rows],
                         "Volume": 1e6}, index=idx)


def _flat(day, px):
    return (day, px, px, px, px)


def _pos(symbol="AAA", market="asx", entry=100.0, stop=90.0, **kw):
    """A schema-complete OPEN long as the runner keeps one: A$2,500 at 100,
    stop 90 (1R = 10 = A$250), targets 120 / 140 / 160."""
    units = 2500.0 / entry
    p = {"id": f"{symbol}:long:1D:2024-02-01", "symbol": symbol, "name": symbol,
         "sector": "", "market": market, "direction": "long", "grade": "A+",
         "entry_type": "break", "timeframe": "1D",
         "entry": entry, "stop": stop, "risk": entry - stop, "rr": 3.0,
         "tp1": entry * 1.2, "tp2": entry * 1.4, "tp3": entry * 1.6,
         "scale": list(config.VIVEK_TP_SCALE_LONG), "trigger_bar": None,
         "entry_date": "2024-02-01", "opened_at": "2024-02-01T01:00:00+00:00",
         "status": "open", "tp1_hit": False, "tp2_hit": False, "tp3_hit": False,
         "booked_pct": 0.0, "realized_r": 0.0, "gross_r": 0.0, "cost_r": 0.0,
         "exits": [], "mae": entry, "mfe": entry, "mae_r": 0.0, "mfe_r": 0.0,
         "entry_type_label": "break", "units": units, "notional": 2500.0,
         "risk_usd": round(units * (entry - stop), 2), "risk_usd_basis": "fill",
         "sizing_mode": "fixed_notional", "signal_entry": entry,
         "last_mark": entry, "last_mark_day": TUE, "day_marks": {TUE: entry}}
    p.update(kw)
    return p


def _rule_before(pos, price, ref, frame, limit):
    """`_split_ratio` as it stood before this change (main at 2058c09d), kept
    word for word. Every "cannot tell" below must still give exactly this."""
    last_day = str(pos.get("last_mark_day") or "")
    cur_day = ms._last_bar_day(frame)
    if not cur_day or not last_day or last_day >= cur_day or ref <= 0:
        return None
    hist = ms._close_on_or_before(frame, last_day)
    if not hist:
        return None
    seen = ref / hist
    tol = float(config.VIVEK_SPLIT_RATIO_TOL)
    for r in config.VIVEK_SPLIT_RATIOS:
        r = float(r)
        if abs(seen / r - 1.0) <= tol and abs(price * r / ref - 1.0) <= limit:
            return r
    return None


def _both(frame, ref, price, mark_day=TUE, limit=LIMIT):
    """(the rule now, the rule before) for one accept-run question."""
    pos = {"symbol": "AAA", "last_mark_day": mark_day}
    return (ms._split_ratio(pos, price, ref, frame, limit),
            _rule_before(pos, price, ref, frame, limit))


def _ratio_id(r):
    r = float(r)
    if abs(r - 1.5) < 1e-9:
        return "3-for-2"
    if abs(r - 2 / 3) < 1e-9:
        return "2-for-3"
    return f"{r:g}-for-1" if r > 1 else f"1-for-{1 / r:g}"


# ── 1. the three reproduced moves are real ───────────────────────────────────
#
# TUE: the bot marks 100 in session. Later that session the stock really moves;
# the vendor's TUE bar then spans both prices. WED: the print is refused twice
# and accepted on the third in-session run.

LATE_MOVES = {
    #                 TUE bar (o, h, l, c)            WED     what the old rule called it
    "halved":         ((100.0, 101.0, 49.0, 50.0),    50.0,   2.0),
    "up_by_half":     ((100.0, 151.0, 99.0, 150.0),   150.0,  2 / 3),
    "down_two_thirds": ((100.0, 101.0, 33.0, 33.3),   33.3,   3.0),
}


def _late_frame(tue, wed):
    return _bars((MON, 100.0, 101.0, 99.0, 100.0), (TUE, *tue), _flat(WED, wed))


@pytest.mark.parametrize("name", sorted(LATE_MOVES))
def test_a_real_move_late_in_the_marks_session_is_not_a_split(name):
    tue, wed, was = LATE_MOVES[name]
    now, before = _both(_late_frame(tue, wed), 100.0, wed)
    assert before == pytest.approx(was)        # the defect: a real move read as a split
    assert now is None                         # the mark is still a price of its own day


@pytest.mark.parametrize("name", sorted(LATE_MOVES))
def test_mark_sanity_accepts_the_real_move_and_restates_nothing(name, caplog):
    tue, wed, _ = LATE_MOVES[name]
    frame, pos = _late_frame(tue, wed), _pos()
    kept = {k: pos[k] for k in ("entry", "stop", "risk", "tp1", "tp2", "tp3", "units",
                                "notional", "risk_usd", "signal_entry")}
    assert vr._mark_sanity(pos, wed, "asx", frame=frame, day=WED) is None      # 1/3
    assert vr._mark_sanity(pos, wed, "asx", frame=frame, day=WED) is None      # 2/3
    with caplog.at_level("WARNING", logger="vivek_run"):
        assert vr._mark_sanity(pos, wed, "asx", frame=frame, day=WED) == wed   # accepted
    assert "splits" not in pos
    assert {k: pos[k] for k in kept} == kept
    assert pos["last_mark"] == wed and pos["last_mark_day"] == WED
    assert "suspect_price_runs" not in pos and "suspect_price" not in pos
    said = [r.getMessage() for r in caplog.records]
    assert any("NOT restated as a split" in m and "AAA" in m for m in said)
    assert any("ACCEPTING as real" in m for m in said)
    assert all(m.isascii() for m in said)
    # ...and the same run's mark books it as what it was
    vj._mark(pos, wed, WED, vj.costs_for("asx"))
    if wed < 100.0:
        assert pos["status"] == "closed" and pos["exit_reason"] == "stop"
        assert pos["exit_price"] == wed
        assert pos["realized_r"] == pytest.approx((wed - 100.0) / 10.0, abs=0.05)
    else:
        assert pos["status"] == "open" and pos["tp1_hit"] and pos["tp2_hit"]
        assert pos["entry"] == 100.0 and pos["units"] == 25.0


def test_a_move_seen_before_the_close_and_accepted_the_same_day_never_asked():
    """Unchanged: a mark and its move in one session cannot be checked against
    history at all (the mark's day is the frame's last bar): a real move."""
    frame = _bars((MON, 100.0, 101.0, 99.0, 100.0), (TUE, 100.0, 101.0, 49.0, 50.0))
    assert _both(frame, 100.0, 50.0) == (None, None)


def test_an_overnight_gap_is_a_real_move_as_before():
    """Unchanged: the mark WAS the close, history agrees with it, no ratio."""
    frame = _bars((MON, 100.0, 101.0, 99.0, 100.0), (TUE, 100.0, 101.0, 99.0, 100.0),
                  _flat(WED, 50.0))
    assert _both(frame, 100.0, 50.0) == (None, None)


# ── 2. a true split at every listed ratio is still restated ──────────────────

def _true_split(r, mark=101.0):
    """History rewritten by ratio r overnight TUE -> WED. In the old basis MON
    was 100/101/99/100 and TUE 100/102/98/101 (an ordinary 4% day); the row's
    last mark is `mark` (TUE's close unless a test moves it). The frame is the
    same history in the NEW basis, as auto_adjust serves it on WED. Returns
    (frame, WED price). 3-for-2 is -33%, inside the band, so its WED print is
    taken a further 5% down: only a challenged move ever reaches the test."""
    k = 1.0 / r
    wed = 101.0 * k * 1.01
    if not abs(wed / mark - 1.0) > LIMIT:
        wed = 101.0 * k * 0.95
    assert abs(wed / mark - 1.0) > LIMIT
    frame = _bars((MON, 100.0 * k, 101.0 * k, 99.0 * k, 100.0 * k),
                  (TUE, 100.0 * k, 102.0 * k, 98.0 * k, 101.0 * k),
                  (WED, wed, wed * 1.01, wed * 0.99, wed))
    return frame, wed


@pytest.mark.parametrize("r", RATIOS, ids=_ratio_id)
def test_every_listed_ratio_is_still_read_as_a_split(r):
    frame, wed = _true_split(r)
    now, before = _both(frame, 101.0, wed)
    assert before == r and now == r
    assert ms._own_bar_still_holds(frame, TUE, 101.0) is None


@pytest.mark.parametrize("r", RATIOS, ids=_ratio_id)
def test_every_listed_ratio_is_still_restated_with_r_unchanged(r):
    frame, wed = _true_split(r)
    pos = _pos(last_mark=101.0, mae=95.0, mfe=105.0, mae_r=-0.5, mfe_r=0.5,
               day_marks={MON: 100.0, TUE: 101.0})
    assert vr._mark_sanity(pos, wed, "asx", frame=frame, day=WED) is None
    assert vr._mark_sanity(pos, wed, "asx", frame=frame, day=WED) is None
    assert pos["entry"] == 100.0 and "splits" not in pos          # still challenged
    assert vr._mark_sanity(pos, wed, "asx", frame=frame, day=WED) == wed
    k = 1.0 / r
    (sp,) = pos["splits"]
    assert sp == {"date": WED, "ratio": round(r, 6), "mark_before": 101.0,
                  "mark_after": round(wed, 8)}
    for field, old in (("entry", 100.0), ("stop", 90.0), ("risk", 10.0), ("tp1", 120.0),
                       ("tp2", 140.0), ("tp3", 160.0), ("mae", 95.0), ("mfe", 105.0),
                       ("signal_entry", 100.0)):
        assert pos[field] == round(old * k, 8), field
    assert pos["units"] == round(25.0 * r, 8)
    assert pos["day_marks"] == {MON: round(100.0 * k, 8), TUE: round(101.0 * k, 8)}
    # nothing denominated in R or dollars moves
    assert (pos["notional"], pos["risk_usd"], pos["mae_r"], pos["mfe_r"]) == (2500.0, 250.0, -0.5, 0.5)
    assert pos["units"] * pos["entry"] == pytest.approx(2500.0, rel=1e-6)
    assert pos["units"] * pos["risk"] == pytest.approx(250.0, rel=1e-6)
    # ...and the same run's mark is an ordinary one, not a stop or a target
    vj._mark(pos, wed, WED, vj.costs_for("asx"))
    assert pos["status"] == "open" and pos["booked_pct"] == 0.0
    # the open gain in R is what the old-basis row would show at the same price
    assert (wed - pos["entry"]) / pos["risk"] == pytest.approx((wed * r - 100.0) / 10.0, abs=1e-6)


@pytest.mark.parametrize("r", (2.0, 3.0, 10.0, 0.1), ids=_ratio_id)
@pytest.mark.parametrize("off", (-0.025, 0.025), ids=("mark_2.5pct_under_close", "mark_2.5pct_over_close"))
def test_a_mark_taken_shortly_before_the_eves_close_still_restates(r, off):
    """The old tolerance for a mark that was not quite the close is kept: the
    rewritten bar is a whole ratio away either way."""
    mark = 101.0 * (1.0 + off)
    frame, wed = _true_split(r, mark=mark)
    assert _both(frame, mark, wed) == (r, r)


# The basis changes of split size that the repo's own ASX records hold since
# August 2026. data/alert_forward_returns.json froze each close in the OLD
# basis; data/history/asx has the same bars rewritten: ZIP and CMW exactly x5 (a
# 1-for-5 consolidation), EZL x0.5131 (about half its price paid out). The two
# bars are the stored, rewritten ones either side of the day the archive first
# met the new basis (`suspect_since`: 1 Dec, 20 Nov and 4 Dec 2026), and the
# mark is the first one's close put back into the old basis.
REAL_BASIS_CHANGES = {
    #       old = new x   the eve, rewritten (o, h, l, c)                      the next day's close  ratio
    "ZIP": (1 / 5,        (9.19999981, 9.23999977, 8.92000008, 9.23999977),    9.17000008,           0.2),
    "CMW": (1 / 5,        (1.74000001, 1.84500003, 1.74000001, 1.83000004),    1.80999994,           0.2),
    "EZL": (1 / 0.5131,   (0.64134612, 0.71061149, 0.64134612, 0.66699994),    0.55000001,           2.0),
}


@pytest.mark.parametrize("name", sorted(REAL_BASIS_CHANGES))
def test_the_real_basis_changes_on_record_are_still_restated(name):
    back, eve, nxt, ratio = REAL_BASIS_CHANGES[name]
    mark = eve[3] * back
    assert abs(nxt / mark - 1.0) > LIMIT                  # each one would be challenged
    frame = _bars((MON, *eve), (TUE, *eve), _flat(WED, nxt))
    assert _both(frame, mark, nxt) == (pytest.approx(ratio), pytest.approx(ratio))
    pos = _pos(symbol=name, entry=mark, stop=mark * 0.9, last_mark=mark, day_marks={TUE: mark})
    for _ in range(3):
        vr._mark_sanity(pos, nxt, "asx", frame=frame, day=WED)
    assert [s["ratio"] for s in pos["splits"]] == [ratio]
    assert pos["risk_usd"] == 250.0 and pos["units"] * pos["entry"] == pytest.approx(2500.0, rel=1e-6)


# ── 3. what it cannot read, it does not judge ────────────────────────────────
#
# One late halving (a bar that WOULD hold the mark), then each way the bar can
# be unreadable. The answer must be the old rule's, whatever that was.

HALVED = (TUE, 100.0, 101.0, 49.0, 50.0)


def _unreadable(kind):
    """(frame, mark_day) for one unreadable shape of the halved TUE bar."""
    base = _bars((MON, 100.0, 101.0, 99.0, 100.0), HALVED, _flat(WED, 50.0))
    day = TUE
    if kind == "close_only_frame":
        base = base[["Close"]]
    elif kind == "no_high_column":
        base = base.drop(columns=["High"])
    elif kind == "no_low_column":
        base = base.drop(columns=["Low"])
    elif kind == "high_nan":
        base.loc[pd.Timestamp(TUE), "High"] = float("nan")
    elif kind == "low_nan":
        base.loc[pd.Timestamp(TUE), "Low"] = float("nan")
    elif kind == "high_infinite":
        base.loc[pd.Timestamp(TUE), "High"] = float("inf")
    elif kind == "low_zero":
        base.loc[pd.Timestamp(TUE), "Low"] = 0.0
    elif kind == "low_negative":
        base.loc[pd.Timestamp(TUE), "Low"] = -49.0
    elif kind == "high_zero":
        base.loc[pd.Timestamp(TUE), "High"] = 0.0
    elif kind == "high_and_low_none":
        base = base.astype(object)
        base.loc[pd.Timestamp(TUE), "High"] = None
        base.loc[pd.Timestamp(TUE), "Low"] = None
    elif kind == "close_outside_its_own_bar":
        # High/Low still say 99..101 while the Close says 50: one of them is
        # in another basis, so the bar is no witness either way
        base.loc[pd.Timestamp(TUE), "High"] = 101.0
        base.loc[pd.Timestamp(TUE), "Low"] = 99.0
    elif kind == "no_bar_for_the_marks_day":
        # the mark is dated TUE but the vendor has no TUE bar: the close on or
        # before it is MON's, and MON's range says nothing about a TUE mark
        base = _bars((MON, 100.0, 101.0, 49.0, 50.0), _flat(WED, 50.0))
    elif kind == "mark_dated_on_a_weekend":
        base = _bars(("2024-03-01", 100.0, 101.0, 49.0, 50.0), _flat(MON, 50.0))
        day = "2024-03-02"
    elif kind == "two_rows_for_the_marks_day":
        # the Close is read from the LAST row for the day, so the bar is too:
        # an earlier row that would hold the mark must not be the witness
        base = _bars((MON, 100.0, 101.0, 99.0, 100.0), HALVED,
                     (TUE, 50.0, 50.5, 49.5, 50.0), _flat(WED, 50.0))
    else:
        raise AssertionError(kind)
    return base, day


UNREADABLE = ("close_only_frame", "no_high_column", "no_low_column", "high_nan", "low_nan",
              "high_infinite", "low_zero", "low_negative", "high_zero", "high_and_low_none",
              "close_outside_its_own_bar", "no_bar_for_the_marks_day",
              "mark_dated_on_a_weekend", "two_rows_for_the_marks_day")


def test_the_readable_bar_is_the_control():
    frame = _bars((MON, 100.0, 101.0, 99.0, 100.0), HALVED, _flat(WED, 50.0))
    assert ms._own_bar_still_holds(frame, TUE, 100.0) == (49.0, 101.0)
    assert _both(frame, 100.0, 50.0) == (None, 2.0)


@pytest.mark.parametrize("kind", UNREADABLE)
def test_an_unreadable_bar_keeps_the_old_answer(kind):
    frame, day = _unreadable(kind)
    assert ms._own_bar_still_holds(frame, day, 100.0) is None
    now, before = _both(frame, 100.0, 50.0, mark_day=day)
    assert before == 2.0          # the old rule restated here...
    assert now == 2.0             # ...and what cannot be read changes nothing


@pytest.mark.parametrize("why", ("no_frame", "empty_frame", "no_mark_day", "same_session",
                                 "text_index", "no_close_column"))
def test_what_could_not_be_checked_before_still_cannot(why):
    """The early exits are untouched: each is accepted as a real move."""
    frame = _bars((MON, 100.0, 101.0, 99.0, 100.0), HALVED, _flat(WED, 50.0))
    day = TUE
    if why == "no_frame":
        frame = None
    elif why == "empty_frame":
        frame = frame.iloc[0:0]
    elif why == "no_mark_day":
        day = ""
    elif why == "same_session":
        day = WED
    elif why == "text_index":
        frame = frame.set_axis([MON, TUE, WED], axis=0)
    elif why == "no_close_column":
        frame = frame.drop(columns=["Close"])
    assert _both(frame, 100.0, 50.0, mark_day=day) == (None, None)


def test_the_band_is_wider_above_the_bar_than_below_it():
    """Low x (1 - RATIO_TOL) .. High x (1 + REBASE_TOL), both ends included."""
    frame = _bars((MON, 60.0, 60.0, 60.0, 60.0), (TUE, 60.0, 100.0, 50.0, 60.0), _flat(WED, 30.0))
    holds = lambda ref: ms._own_bar_still_holds(frame, TUE, ref)  # noqa: E731
    lo_edge, hi_edge = 50.0 * (1.0 - TOL), 100.0 * (1.0 + UP)
    assert holds(lo_edge) == (50.0, 100.0) and holds(hi_edge) == (50.0, 100.0)
    assert holds(lo_edge * (1 - 1e-9)) is None and holds(hi_edge * (1 + 1e-9)) is None
    assert holds(75.0) == (50.0, 100.0)
    assert UP > TOL
    assert holds(100.0 * (1.0 + TOL) * 1.001) == (50.0, 100.0)   # past 3% over the High: held
    assert holds(50.0 * (1.0 - UP)) is None                       # 6% under the Low: not held
    assert holds(float("nan")) is None


def test_the_bar_must_be_a_possible_bar():
    """Asked directly: a High under its own Low, or a Close at or under zero,
    is no witness, however well the mark would fit."""
    def one(high, low, close):
        frame = _bars((MON, 100.0, 101.0, 99.0, 100.0), (TUE, close, high, low, close),
                      _flat(WED, 50.0))
        return ms._own_bar_still_holds(frame, TUE, 100.0)
    assert one(101.0, 99.0, 100.0) == (99.0, 101.0)            # the control
    assert one(97.0, 100.0, 98.0) is None                       # High under Low
    assert one(101.0, 99.0, 0.0) is None and one(101.0, 99.0, -100.0) is None


def test_the_band_can_never_swallow_a_listed_ratio():
    """On a flat bar (High = Low = Close) no listed ratio fits inside the band,
    and on an ordinary 10% day none does either: the allowances are far smaller
    than the nearest ratios (3-for-2 and 2-for-3)."""
    nearest_above = min(r for r in RATIOS if r > 1)
    nearest_below = max(r for r in RATIOS if r < 1)
    assert 1.10 * (1.0 + UP) < nearest_above * (1.0 - TOL)
    assert (1.0 - TOL) / 1.10 > nearest_below * (1.0 + TOL)
    # what the High side was sized for: every dividend re-base measured on the
    # ASX (the largest ordinary one x0.9545) with the mark AT the day's High...
    for f in (0.9755, 0.9591, 0.9545):
        assert 1.0 / f <= 1.0 + UP
    assert 1.0 / 0.9591 > 1.0 + TOL          # ...which the ratio tolerance did not hold


# ── 4. the frames the runner really passes ───────────────────────────────────

def test_a_timezone_aware_index_reads_the_same():
    frame = _late_frame(*LATE_MOVES["halved"][:2])
    aware = frame.set_axis(frame.index.tz_localize("Australia/Sydney"), axis=0)
    assert _both(aware, 100.0, 50.0) == (None, 2.0)
    split, wed = _true_split(2.0)
    aware = split.set_axis(split.index.tz_localize("America/New_York"), axis=0)
    assert _both(aware, 101.0, wed) == (2.0, 2.0)


def _klines(*rows):
    """A crypto frame built by the real exchange_data._frame from kline rows
    (open_ms, o, h, l, c, quote_vol): tz-naive UTC dates, float columns."""
    ms_of = lambda d: int(pd.Timestamp(d, tz="UTC").timestamp() * 1000)  # noqa: E731
    return exchange_data._frame([(ms_of(r[0]), r[1], r[2], r[3], r[4], 5e6) for r in rows],
                                "binance")


def test_crypto_klines_a_real_collapse_inside_one_utc_day_is_real():
    """Crypto's band is 60%, so only -66.7% and beyond (or +100%) is ever asked.
    The mark at 21:22 UTC is 1.00; by midnight the coin is 0.333."""
    limit = float(config.VIVEK_MARK_SANITY_PCT["crypto"])
    frame = _klines((MON, 1.0, 1.02, 0.98, 1.0), (TUE, 1.0, 1.03, 0.32, 0.333),
                    (WED, 0.333, 0.34, 0.33, 0.335))
    assert frame.attrs["source"] == "binance" and frame.index.tz is None
    assert _both(frame, 1.0, 0.335, limit=limit) == (None, 3.0)


def test_crypto_klines_a_redenomination_is_still_restated():
    limit = float(config.VIVEK_MARK_SANITY_PCT["crypto"])
    frame = _klines((MON, 0.1, 0.102, 0.098, 0.1), (TUE, 0.1, 0.103, 0.097, 0.101),
                    (WED, 0.101, 0.104, 0.1, 0.102))
    assert _both(frame, 1.01, 0.102, limit=limit) == (10.0, 10.0)


def test_a_frame_reused_from_the_cache_is_read_like_a_fresh_one():
    late = _late_frame(*LATE_MOVES["halved"][:2])
    reused = sdata._as_reused(late)
    assert reused.attrs.get(sdata.CACHE_REUSED) is True
    assert _both(reused, 100.0, 50.0) == _both(late, 100.0, 50.0) == (None, 2.0)
    split, wed = _true_split(2.0)
    assert _both(sdata._as_reused(split), 101.0, wed) == (2.0, 2.0)


def test_a_forming_last_bar_changes_nothing():
    """The accept run reads WED's bar while it is still forming (a High and Low
    that will widen). Only the mark's own, finished, bar is the witness."""
    for wed_bar in ((WED, 50.0, 50.0, 50.0, 50.0), (WED, 52.0, 58.0, 44.0, 50.0)):
        frame = _bars((MON, 100.0, 101.0, 99.0, 100.0), HALVED, wed_bar)
        assert _both(frame, 100.0, 50.0) == (None, 2.0)
        k = 0.5
        split = _bars((MON, 100.0 * k, 101.0 * k, 99.0 * k, 100.0 * k),
                      (TUE, 100.0 * k, 102.0 * k, 98.0 * k, 101.0 * k), wed_bar)
        assert _both(split, 101.0, 50.0) == (2.0, 2.0)


# ── 5. a dividend re-basing history after the mark ───────────────────────────
#
# auto_adjust multiplies every earlier bar by f < 1 on an ex-date, so a mark
# taken before it sits ABOVE its own re-based bar. Factors are real ones: LFG
# x0.9755, PPM x0.9591 (in the book, Oct 2026), HZN x0.9545 (the largest
# ordinary one measured).

@pytest.mark.parametrize("f", (0.9755, 0.9591, 0.9545), ids=("LFG", "PPM", "HZN"))
def test_a_real_halving_on_the_eve_of_an_ex_date_is_still_real(f):
    # TUE: mark 100 AT the day's high (the worst place for it), close 51.
    frame = _bars((MON, 100.0 * f, 101.0 * f, 99.0 * f, 100.0 * f),
                  (TUE, 100.0 * f, 100.0 * f, 49.0 * f, 51.0 * f), _flat(WED, 49.0))
    assert 100.0 > 100.0 * f                       # the mark is now above its own bar
    now, before = _both(frame, 100.0, 49.0)
    assert before == 2.0 and now is None
    assert ms._own_bar_still_holds(frame, TUE, 100.0) == (49.0 * f, 100.0 * f)


def test_a_rebase_past_the_allowance_falls_back_to_the_old_answer():
    """Stated, not hidden: an 8% re-base (bigger than any measured) puts the
    mark outside the band, the bar is then no witness, and the old answer
    stands. It is the answer the book got before this change."""
    f = 0.92
    assert 1.0 / f > 1.0 + UP
    frame = _bars((MON, 100.0 * f, 101.0 * f, 99.0 * f, 100.0 * f),
                  (TUE, 100.0 * f, 100.0 * f, 49.0 * f, 54.0 * f), _flat(WED, 49.0))
    assert _both(frame, 100.0, 49.0) == (2.0, 2.0)


# ── 6. the one shape that still fools it ─────────────────────────────────────
#
# A TRUE split is taken for a move only when the rewritten bar of its eve still
# contains the old-basis mark, i.e. the eve itself spanned the ratio.

def _span_needed(r):
    """How far the eve's High must sit above its close (r > 1), or its close
    above its Low (r < 1), for the rewritten bar to still hold a mark that was
    the eve's close."""
    return r / (1.0 + UP) if r > 1 else (1.0 - TOL) / r


@pytest.mark.parametrize("r", RATIOS, ids=_ratio_id)
def test_how_wide_the_eve_must_be_before_a_true_split_is_missed(r):
    k = 1.0 / r                       # new-basis close of the eve, old close 100
    need = _span_needed(r)
    for width, missed in ((need * 0.999, False), (need * 1.001, True)):
        if r > 1:
            eve = (TUE, 100.0 * k, 100.0 * k * width, 99.0 * k, 100.0 * k)
        else:
            eve = (TUE, 100.0 * k, 101.0 * k, 100.0 * k / width, 100.0 * k)
        wed = 100.0 * k * (0.95 if abs(r - 1.5) < 1e-9 else 1.01)
        frame = _bars((MON, 100.0 * k, 101.0 * k, 99.0 * k, 100.0 * k), eve, _flat(WED, wed))
        now, before = _both(frame, 100.0, wed)
        assert before == r
        assert now == (None if missed else r), (width, missed)


def test_the_stated_residual_a_two_for_one_whose_eve_nearly_halved():
    """WA1, 3 Nov 2022: High 2.92, Low 1.42, close 1.50 -- the one bar in
    630,792 the bot could have held whose own range would hide a 2-for-1. Had
    a true 2-for-1 taken effect the next morning, the row's mark (3.00 in the
    old basis) is still inside that bar, and the split is booked as a move.
    Pinned so that nobody mistakes it for covered."""
    eve = (TUE, 2.20, 2.92, 1.42, 1.50)
    frame = _bars((MON, 2.2, 2.3, 2.1, 2.2), eve, _flat(WED, 1.52))
    assert _both(frame, 3.00, 1.52) == (None, 2.0)
    # the same eve with a High of 2.80 (1.87x the close) is restated
    frame = _bars((MON, 2.2, 2.3, 2.1, 2.2), (TUE, 2.20, 2.80, 1.42, 1.50), _flat(WED, 1.52))
    assert _both(frame, 3.00, 1.52) == (2.0, 2.0)


def test_the_stated_residual_a_bar_rewritten_except_its_high():
    """The other way to the same wrong answer: a true 2-for-1 whose eve the
    vendor rewrote except for its High. The bar reads like a day that fell from
    101 to 50 and nothing in it says otherwise. Never seen (the real re-bases
    above moved whole); pinned for the same reason. A bar whose Close alone
    moved contradicts itself, is no witness, and is still restated."""
    mon = (MON, 50.0, 50.5, 49.5, 50.0)
    frame = _bars(mon, (TUE, 50.0, 101.0, 49.5, 50.0), _flat(WED, 50.5))
    assert _both(frame, 100.0, 50.5) == (None, 2.0)
    frame = _bars(mon, (TUE, 50.0, 101.0, 99.0, 50.0), _flat(WED, 50.5))
    assert _both(frame, 100.0, 50.5) == (2.0, 2.0)


# ── 7. it differs from the old rule ONLY where the bar holds the mark ────────

_IDX3 = pd.DatetimeIndex([pd.Timestamp(MON), pd.Timestamp(TUE), pd.Timestamp(WED)])
_DAMAGE = (None, None, None, None, "nan_high", "nan_low", "no_high", "no_low", "zero_low",
           "neg_low", "inf_high", "no_row", "odd_close")


def _fuzz_case(rng):
    """One accept-run question, and the answer to "does the mark's own bar hold
    the mark?" worked out here from the raw numbers, not by the code under test.
    Three families: a real late-session ratio move (the mark inside its own
    bar), a true split on an ordinary eve (the mark a ratio outside it), and
    anything at all. A third of the bars are then damaged in one way."""
    r = rng.choice(RATIOS + (1.0, 1.7, 0.8))
    close = math.exp(rng.uniform(math.log(0.05), math.log(500.0)))
    family = rng.random()
    if family < 0.30:                                   # a real move inside TUE
        ref = r * close * (1.0 + rng.uniform(-0.035, 0.035))
        high = max(ref, close) * (1.0 + rng.uniform(0.0, 0.05))
        low = min(ref, close) * (1.0 - rng.uniform(0.0, 0.05))
        price = close * (1.0 + rng.uniform(-0.3, 0.3))
    elif family < 0.60:                                 # a true split, ordinary eve
        ref = r * close * (1.0 + rng.uniform(-0.035, 0.035))
        high = close * (1.0 + rng.uniform(0.0, 0.08))
        low = close * (1.0 - rng.uniform(0.0, 0.08))
        price = close * (1.0 + rng.uniform(-0.3, 0.3))
    else:                                               # anything
        span = rng.choice((1.0, 1.02, 1.1, 1.45, 1.6, 2.2, 3.5, 12.0))
        share = rng.random()
        high, low = close * span ** share, close / span ** (1.0 - share)
        ref = rng.choice((rng.uniform(low, high), high * (1.0 + rng.uniform(0.0, 0.09)),
                          low * (1.0 - rng.uniform(0.0, 0.06)),
                          r * close * (1.0 + rng.uniform(-0.04, 0.04))))
        price = ref * rng.choice((0.01, 0.1, 0.33, 0.5, 0.64, 0.9, 1.5, 2.0, 3.0, 10.0))
    cols = {"Open": [close, close, price], "High": [close * 1.01, high, price],
            "Low": [close * 0.99, low, price], "Close": [close, close, price]}
    damage = rng.choice(_DAMAGE)
    if damage == "nan_high":
        cols["High"][1] = float("nan")
    elif damage == "nan_low":
        cols["Low"][1] = float("nan")
    elif damage == "no_high":
        del cols["High"]
    elif damage == "no_low":
        del cols["Low"]
    elif damage == "zero_low":
        cols["Low"][1] = 0.0
    elif damage == "neg_low":
        cols["Low"][1] = -low
    elif damage == "inf_high":
        cols["High"][1] = float("inf")
    elif damage == "odd_close":                         # a bar that cannot contain its own Close
        cols["High"][1], cols["Low"][1] = close * 0.5, close * 0.4
    if damage == "no_row":                              # no bar for the mark's day at all
        frame = pd.DataFrame({k: [v[0], v[2]] for k, v in cols.items()}, index=_IDX3[[0, 2]])
    else:
        frame = pd.DataFrame(cols, index=_IDX3)
    holds = damage is None and low * (1.0 - TOL) <= ref <= high * (1.0 + UP)
    return frame, ref, price, holds, damage is not None


def test_the_rule_differs_from_the_old_one_only_where_the_bar_holds_the_mark():
    rng = random.Random(20261222)
    seen = {"same_ratio": 0, "same_none": 0, "now_real": 0, "unreadable_ratio": 0}
    for _ in range(1500):
        frame, ref, price, holds, damaged = _fuzz_case(rng)
        now, before = _both(frame, ref, price)
        assert (ms._own_bar_still_holds(frame, TUE, ref) is not None) == holds
        if before is not None and holds:
            assert now is None
            seen["now_real"] += 1
        else:
            assert now == before
            seen["same_ratio" if before is not None else "same_none"] += 1
            seen["unreadable_ratio"] += bool(damaged and before is not None)
    # the run is not vacuous: every branch was reached many times
    assert min(seen.values()) >= 60, seen          # 118 / 509 / 623 / 759 when written


# ── 8. real bars: the frozen corpus under tests/fixtures/history/asx ─────────

CORPUS = Path(__file__).resolve().parent / "fixtures" / "history" / "asx"


def _corpus_pairs():
    """(symbol, bar, next bar) for every clean bar that has a next one; a bar
    is [iso_date, open, high, low, close, volume]."""
    for f in sorted(CORPUS.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        bars = d["bars"]
        for a, b in zip(bars, bars[1:]):
            if min(a[1:5]) > 0 and a[2] >= a[3] and b[4] > 0:
                yield d["symbol"], a, b


def _pair_frame(a, b):
    return _bars(tuple(a[:5]), tuple(b[:5]))


def test_real_one_session_ratio_moves_in_the_corpus_are_no_longer_splits():
    """Every real bar whose own open, high or low sits a listed ratio from its
    own close: a row marked there in session was 'split' the next day under
    the old rule. They are real moves, every one (sub-cent names, where one
    tick is 50%, and a handful of ordinary ones: AI1 on 24 Apr 2026 opened
    0.13 and closed 0.20)."""
    was_split = 0
    for sym, a, b in _corpus_pairs():
        day, o, h, l, c = a[:5]
        for mark in {o, h, l}:
            if not abs(b[4] / mark - 1.0) > LIMIT:       # never challenged
                continue
            frame = _pair_frame(a, b)
            pos = {"symbol": sym, "last_mark_day": day}
            if _rule_before(pos, b[4], mark, frame, LIMIT) is None:
                continue
            was_split += 1
            assert ms._split_ratio(pos, b[4], mark, frame, LIMIT) is None, (sym, day, mark)
    assert was_split >= 10          # 17 when written: the old defect, on real bars


def test_true_splits_simulated_on_real_bars_are_missed_only_on_a_wide_eve():
    """Take a real bar as the EVE of a true split: the stored series is the
    new basis, the row's last mark is ratio x that bar's close. The new rule
    may differ from the old one only where that bar's own range spans the
    ratio; on every other real shape (flat bars, one-tick bars, gaps) the
    split is restated as before."""
    restated = missed = 0
    wide = [(s, a, b) for s, a, b in _corpus_pairs() if a[2] / a[3] >= 1.25]
    rest = [p for i, p in enumerate(_corpus_pairs()) if i % 40 == 0]
    for sym, a, b in wide + rest:
        day, o, h, l, c = a[:5]
        frame = None
        for r in (2.0, 3.0, 10.0, 0.1, 1.5, 2 / 3, 0.5):
            mark = r * c
            if not abs(b[4] / mark - 1.0) > LIMIT:
                continue
            frame = _pair_frame(a, b) if frame is None else frame
            pos = {"symbol": sym, "last_mark_day": day}
            before = _rule_before(pos, b[4], mark, frame, LIMIT)
            now = ms._split_ratio(pos, b[4], mark, frame, LIMIT)
            if now == before:
                restated += before is not None
                continue
            missed += 1
            assert before == pytest.approx(r) and now is None, (sym, day, r)
            if r > 1:
                assert h / c >= _span_needed(r) * (1 - 1e-9), (sym, day, r)
            else:
                assert c / l >= _span_needed(r) * (1 - 1e-9), (sym, day, r)
            assert r in (2.0, 1.5, 2 / 3, 0.5), (sym, day, r)   # never 3:1, 10:1 or 1:10
    assert restated >= 3000 and missed >= 1, (restated, missed)     # 4,819 and 25 when written


# ── 9. through the real runner, on a scratch book ────────────────────────────

SYD = ZoneInfo("Australia/Sydney")
R_MON, R_TUE, R_WED = "2026-12-14", "2026-12-15", "2026-12-16"    # three ordinary ASX sessions
UNI = [{"symbol": "AAA", "yf": "AAA.AX"}]


def _at(day, hh, mm):
    y, m, d = (int(x) for x in day.split("-"))
    return dt.datetime(y, m, d, hh, mm, tzinfo=SYD)


def _scratch_book(monkeypatch, folder, pos):
    """Point the runner at an empty folder and seed one open position, the way
    tests/test_vivek_run.py does."""
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(vr, "BOOK_DIR", folder)
    monkeypatch.setattr(vr, "BOOK_FILE", folder / "vivek_bot_book.json")
    monkeypatch.setattr(vr, "UNASSIGNED_FILE", folder / "vivek_bot_book.unassigned.json")
    monkeypatch.setattr(vr, "PUBLIC_FILE", folder / "public_book.json")
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", True)
    monkeypatch.setattr(config, "VIVEK_BOT_DRY_RUN", False)
    (folder / "vivek_bot_book.asx.json").write_text(json.dumps(
        {"version": 2, "mode": "paper", "market": "asx", "open": [pos], "closed": []}),
        encoding="utf-8")


def _run(frame, now):
    bk = vr.run_market("asx", [], {"AAA.AX": frame}, UNI, now=now)
    return bk, bk["guard"]["asx"]


def _held_row():
    return _pos(entry_date="2026-12-01", opened_at="2026-12-01T01:00:00+00:00",
                id="AAA:long:1D:2026-12-01", last_mark_day=R_MON, day_marks={R_MON: 100.0})


R_MON_BAR = (R_MON, 100.0, 101.0, 99.0, 100.0)
R_TUE_QUIET = (R_TUE, 100.0, 101.0, 99.0, 100.0)


@pytest.mark.parametrize("name", sorted(LATE_MOVES))
def test_run_market_books_the_real_move_and_the_loss_guard_sees_it(name, tmp_path, monkeypatch):
    """TUE 15:10 the bot marks 100. The stock moves before the close; the 16:40
    closing scan sees it with the market shut (frozen, no budget spent). WED
    11:10 and 12:10 refuse the print; 13:10 accepts it. Before this change the
    row was restated there and the guard read nothing."""
    tue, wed, _ = LATE_MOVES[name]
    _scratch_book(monkeypatch, tmp_path, _held_row())
    quiet = _bars(R_MON_BAR, R_TUE_QUIET)
    moved = _bars(R_MON_BAR, (R_TUE, *tue))
    next_day = _bars(R_MON_BAR, (R_TUE, *tue), _flat(R_WED, wed))

    bk, guard = _run(quiet, _at(R_TUE, 15, 10))
    assert bk["open"][0]["last_mark"] == 100.0 and bk["open"][0]["last_mark_day"] == R_TUE
    bk, guard = _run(moved, _at(R_TUE, 16, 40))
    assert bk["open"][0]["suspect_closed"] is True and "suspect_price_runs" not in bk["open"][0]
    for n, hh in ((1, 11), (2, 12)):
        bk, guard = _run(next_day, _at(R_WED, hh, 10))
        (row,) = bk["open"]
        assert row["suspect_price_runs"] == n and row["last_mark"] == 100.0
        assert guard["session_usd"] == 0.0 and guard["week_usd"] == 0.0     # a refused print is no loss yet
    bk, guard = _run(next_day, _at(R_WED, 13, 10))                           # the accept run

    dollars = 25.0 * (wed - 100.0)                   # 25 units, never restated
    if wed < 100.0:
        assert bk["open"] == []
        (row,) = bk["closed"]
        assert row["exit_reason"] == "stop" and row["exit_price"] == wed
        assert row["exit_date"] == R_WED
        assert row["realized_r"] == pytest.approx((wed - 100.0) / 10.0, abs=0.05)
        assert guard["session_usd"] == pytest.approx(dollars, abs=5.0)       # -1,250 / -1,667
        assert guard["week_usd"] == pytest.approx(dollars, abs=5.0)
    else:
        assert bk["closed"] == []
        (row,) = bk["open"]
        assert row["tp1_hit"] and row["tp2_hit"] and not row["tp3_hit"]
        assert row["booked_pct"] == pytest.approx(0.75)
        assert row["last_mark"] == wed and row["realized_r"] > 2.0
        assert guard["session_usd"] > 900.0                                  # banked + open gain
    assert not row.get("splits")
    assert (row["entry"], row["units"], row["notional"]) == (100.0, 25.0, 2500.0)


def test_run_market_accepts_it_first_thing_next_morning_when_two_runs_saw_it(tmp_path, monkeypatch):
    """The shortest path: the halving is seen at 15:10 and 16:10 on TUE (two
    refusals, in session), so WED's first run is the third and accepts."""
    _scratch_book(monkeypatch, tmp_path, _held_row())
    tue = LATE_MOVES["halved"][0]
    _run(_bars(R_MON_BAR, R_TUE_QUIET), _at(R_TUE, 14, 10))
    for hh in (15, 16):
        bk, guard = _run(_bars(R_MON_BAR, (R_TUE, *tue)), _at(R_TUE, hh, 10))
        assert guard["session_usd"] == 0.0
    assert bk["open"][0]["suspect_price_runs"] == 2
    bk, guard = _run(_bars(R_MON_BAR, (R_TUE, *tue), _flat(R_WED, 50.0)), _at(R_WED, 11, 10))
    (row,) = bk["closed"]
    assert row["exit_reason"] == "stop" and row["exit_price"] == 50.0 and not row.get("splits")
    assert row["realized_r"] == pytest.approx(-5.0, abs=0.05)
    assert guard["session_usd"] == pytest.approx(-1250.0, abs=5.0)


def test_run_market_still_restates_a_true_two_for_one_with_r_unchanged(tmp_path, monkeypatch):
    """A true 2-for-1 overnight TUE -> WED: every earlier bar is rewritten. The
    row is restated on the accept run and is, in R and in dollars, exactly the
    position a twin book holds through the same three runs with no split."""
    # the twin: no split, WED trades 102 (old basis)
    _scratch_book(monkeypatch, tmp_path / "plain", _held_row())
    _run(_bars(R_MON_BAR, R_TUE_QUIET), _at(R_TUE, 16, 40))
    plain_frame = _bars(R_MON_BAR, R_TUE_QUIET, (R_WED, 101.0, 102.0, 100.0, 102.0))
    for hh in (11, 12, 13):
        plain, plain_guard = _run(plain_frame, _at(R_WED, hh, 10))
    (twin,) = plain["open"]

    # the split book: the same history served in the new basis on WED
    _scratch_book(monkeypatch, tmp_path / "split", _held_row())
    bk, guard = _run(_bars(R_MON_BAR, R_TUE_QUIET), _at(R_TUE, 16, 40))
    assert bk["open"][0]["last_mark"] == 100.0 and bk["open"][0]["last_mark_day"] == R_TUE
    adjusted = _bars((R_MON, 50.0, 50.5, 49.5, 50.0), (R_TUE, 50.0, 50.5, 49.5, 50.0),
                     (R_WED, 50.5, 51.0, 50.0, 51.0))
    for n, hh in ((1, 11), (2, 12)):
        bk, guard = _run(adjusted, _at(R_WED, hh, 10))
        assert bk["open"][0]["suspect_price_runs"] == n and bk["open"][0]["entry"] == 100.0
        assert guard["session_usd"] == 0.0
    bk, guard = _run(adjusted, _at(R_WED, 13, 10))
    assert bk["closed"] == []
    (row,) = bk["open"]
    assert [s["ratio"] for s in row["splits"]] == [2.0]
    assert (row["entry"], row["stop"], row["risk"], row["units"]) == (50.0, 45.0, 5.0, 50.0)
    assert (row["tp1"], row["tp2"], row["tp3"]) == (60.0, 70.0, 80.0)
    assert row["last_mark"] == 51.0 and row["last_mark_day"] == R_WED
    # R and dollars: identical to the twin that never split
    for k in ("unreal_r", "realized_r", "gross_r", "cost_r", "mae_r", "mfe_r", "booked_pct",
              "notional", "risk_usd"):
        assert row[k] == pytest.approx(twin[k], abs=1e-6), k
    assert row["unreal_usd"] == pytest.approx(twin["unreal_usd"], abs=0.01)
    assert row["unreal_r"] == pytest.approx(0.2, abs=1e-3)
    assert guard["session_usd"] == pytest.approx(plain_guard["session_usd"], abs=0.01) == pytest.approx(50.0, abs=0.01)
    for k in ("entry", "stop", "risk", "tp1", "tp2", "tp3", "last_mark"):
        assert row[k] == pytest.approx(twin[k] / 2.0), k
    assert row["units"] == pytest.approx(twin["units"] * 2.0)


# ── 10. the rule says what it does ───────────────────────────────────────────

def test_the_docstring_no_longer_claims_a_crash_cannot_be_misread():
    doc = " ".join((ms._split_ratio.__doc__ or "").split())
    assert "NO LONGER CONTAINS the mark" in doc
    assert "which a crash never does" not in doc
    assert "VIVEK_SPLIT_REBASE_TOL" in " ".join((ms._own_bar_still_holds.__doc__ or "").split())
