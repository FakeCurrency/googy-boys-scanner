"""Audit item 3 / S1 (2026-12-02; hc4-3 candidate, owner approval required):
intrabar High/Low stop and target testing for the LIVE paper bot, behind
config.VIVEK_BOT_INTRABAR_MARKS.

Flag True: a stop traded through between scans fills AT the stop, a gap
through it fills at the OPEN, a TP touch that fades is booked at the TP level,
an open gapped through a TP fills it AT THE OPEN -- causally, off `ohlc_seen`
(only extremes printed since the last look count). Owner ruling 2026-12-02
("conservative institutional ordering"): every stop test on a date uses the
stop live at the START of that date's bar (`ohlc_seen.stop`), so a stop moved
by a target or by the close mark applies from the NEXT date; the fill bar's
low is tested whole (VIVEK_BOT_INTRABAR_ENTRY_BAR "whole_bar") or only after
the fill ("post_fill").
Flag False: today's close-only marking, pinned byte-for-byte against a golden
book recorded from the pre-flag code (tests/fixtures/intrabar_flag_off_golden.json).
"""

import json
import pathlib

import pandas as pd
import pytest

from scanner import config
from scanner import vivek_journal as vj
from scanner.broker import vivek_run as vr

from tests.test_vivek_run import _aest, _enable, _mfile, _row

pytestmark = pytest.mark.risk

GOLDEN = pathlib.Path(__file__).parent / "fixtures" / "intrabar_flag_off_golden.json"
UNI = [{"symbol": "BHP", "yf": "BHP.AX"}]

# The fixture plan (tests.test_vivek_run._plan): stop 96, TP1 106, TP2 112,
# TP3 120. Every fill below is at the bar's close of 101 -> risk 5, BE 101.


def _bars(day: str, o: float, h: float, lo: float, c: float) -> pd.DataFrame:
    """Four flat filler sessions then `day`'s bar (the one intrabar reads)."""
    idx = pd.date_range(end=day, periods=5, freq="D")
    rows = [(100.0, 100.0, 100.0, 100.0)] * 4 + [(o, h, lo, c)]
    return pd.DataFrame({"Open": [r[0] for r in rows], "High": [r[1] for r in rows],
                         "Low": [r[2] for r in rows], "Close": [r[3] for r in rows],
                         "Volume": 1e6}, index=idx)


def _run(day, hh, mm, bar, results=()):
    y, m, d = (int(x) for x in day.split("-"))
    return vr.run_market("asx", list(results), {"BHP.AX": _bars(day, *bar)}, UNI,
                         now=_aest(y, m, d, hh, mm))


def _fill(tmp_path, monkeypatch, flag=True, bar=(100.0, 102.0, 99.0, 101.0),
          day="2024-01-02", hh=11, mm=0, entry_bar="whole_bar"):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", flag)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", entry_bar)
    bk = _run(day, hh, mm, bar, results=[_row()])
    assert [p["symbol"] for p in bk["open"]] == ["BHP"]
    pos = bk["open"][0]
    assert pos["entry"] == 101.0 and pos["stop"] == 96.0 and pos["tp1"] == 106.0
    return pos


def _only(bk):
    rows = bk["open"] + bk["closed"]
    assert len(rows) == 1
    return rows[0]


# ── the fill initialises the seen extremes ─────────────────────────────────────

def test_fill_stamps_the_fill_bars_extremes_as_seen(tmp_path, monkeypatch):
    # whole_bar (default): the low is left unseen below the 101 fill; the
    # high (pre-fill prints) counts as seen; the bar-start stop is stamped.
    pos = _fill(tmp_path, monkeypatch)
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 101.0, "high": 102.0,
                                "stop": 96.0}


def test_post_fill_stamps_the_whole_fill_bar_as_seen(tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch, entry_bar="post_fill")
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 99.0, "high": 102.0,
                                "stop": 96.0}


def test_the_entry_bar_default_is_the_owners_whole_bar():
    assert config.VIVEK_BOT_INTRABAR_ENTRY_BAR == "whole_bar"


def test_flag_off_stamps_no_intrabar_state(tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch, flag=False)
    assert "ohlc_seen" not in pos
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 95.0, 102.0))
    assert "ohlc_seen" not in _only(bk)


# ── stop side ──────────────────────────────────────────────────────────────────

def test_a_stop_traded_through_between_scans_closes_at_the_stop(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 95.0, 98.0))   # 95 printed, close 98
    assert bk["open"] == [] and len(bk["closed"]) == 1
    t = bk["closed"][0]
    assert t["exit_price"] == 96.0 and t["exit_reason"] == "stop"
    assert t["stop_slip_r"] == 0.0
    assert t["gross_r"] == pytest.approx(-1.0)
    assert t["exit_reason"] in config.VIVEK_BOT_RULES_EXITS


def test_flag_off_the_same_print_is_missed(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, flag=False)
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 95.0, 98.0))
    assert len(bk["open"]) == 1 and bk["closed"] == []          # the close-only blind spot


def test_a_gap_below_the_stop_closes_at_the_open_with_slip(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-03", 11, 0, (94.0, 97.0, 93.0, 96.5))    # opens through 96
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert t["exit_price"] == 94.0
    assert t["stop_slip_r"] == pytest.approx(0.4)               # (96 - 94) / 5
    assert t["stop_slip_r"] > 0


def test_post_fill_pre_fill_lows_on_the_entry_day_never_stop_the_trade(tmp_path, monkeypatch):
    # The day's low (94, under the 96 stop) printed BEFORE the 11:00 fill.
    _fill(tmp_path, monkeypatch, bar=(100.0, 102.0, 94.0, 101.0), entry_bar="post_fill")
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 94.0, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and t["stop"] == 96.0
    assert t["ohlc_seen"]["low"] == 94.0


def test_whole_bar_a_pre_fill_low_through_the_stop_stops_at_the_next_look(
        tmp_path, monkeypatch):
    # Same bar under the owner's whole_bar convention: the fill run books the
    # fill only; the next look tests the fill bar's 94 low (printed before the
    # fill) against the 96 stop -> filled AT the stop, dated the fill date.
    pos = _fill(tmp_path, monkeypatch, bar=(100.0, 102.0, 94.0, 101.0))
    assert pos["status"] == "open" and pos["ohlc_seen"]["low"] == 101.0
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 94.0, 100.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert t["exit_price"] == 96.0 and t["stop_slip_r"] == 0.0
    assert t["exit_date"] == "2024-01-02"
    assert t["mae"] == 96.0                                      # the fill, never the 94


def test_whole_bar_the_fill_bar_low_is_tested_on_the_next_date_too(tmp_path, monkeypatch):
    # No second look on the fill date: the next date's prior-bar leg reads the
    # complete fill bar and tests its 95 low (unseen under whole_bar).
    _fill(tmp_path, monkeypatch, bar=(100.0, 102.0, 95.0, 101.0))
    bk = _run2("2024-01-03", 11, 0, "2024-01-02", (100.0, 102.0, 95.0, 101.0),
               (101.0, 102.0, 100.0, 101.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_price"] == 96.0
    assert t["exit_date"] == "2024-01-02"


def test_whole_bar_pre_fill_highs_never_book_a_target(tmp_path, monkeypatch):
    # The fill bar printed 107 (through TP1 106) BEFORE the 101 fill: never booked.
    pos = _fill(tmp_path, monkeypatch, bar=(100.0, 107.0, 99.0, 101.0))
    assert pos["ohlc_seen"]["high"] == 107.0
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 99.0, 101.5))
    t = _only(bk)
    assert t["status"] == "open" and not t["tp1_hit"] and t["exits"] == []


def test_a_row_without_seen_state_only_initialises(tmp_path, monkeypatch):
    # A row filled before the flag: its first intrabar look tests nothing.
    _fill(tmp_path, monkeypatch, flag=False)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", True)
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 94.0, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and not t["tp1_hit"]
    assert t["ohlc_seen"] == {"date": "2024-01-02", "low": 94.0, "high": 107.0,
                              "stop": 96.0}


# ── target side ────────────────────────────────────────────────────────────────

def test_a_tp1_touch_that_fades_books_tp1_and_moves_to_break_even(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 99.0, 103.0))  # 107 printed, close 103
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and not t["tp2_hit"]
    assert t["stop"] == t["entry"] == 101.0
    tp1 = [e for e in t["exits"] if e["reason"] == "tp1"]
    assert len(tp1) == 1 and tp1[0]["price"] == 106.0
    assert t["mfe"] == 107.0                                     # the processed high


def test_flag_off_a_faded_touch_is_never_booked(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, flag=False)
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 99.0, 103.0))
    t = _only(bk)
    assert not t["tp1_hit"] and t["exits"] == []


def test_low_through_stop_and_high_through_tp1_in_one_run_resolve_stop_first(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 95.0, 102.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert t["exit_price"] == 96.0 and not t["tp1_hit"]
    assert [e["reason"] for e in t["exits"]] == ["stop"]


def test_a_stop_moved_by_tp1_is_not_tested_again_the_same_date(tmp_path, monkeypatch):
    # Owner ruling 2026-12-02 (b), which CHANGED this test's 13:10 step: a stop
    # moved on a date applies from the NEXT date. The earlier version expected
    # a same-day trail-out at 13:10 on a new low under the moved 101 stop.
    _fill(tmp_path, monkeypatch)                                  # day 1 fill
    # 11:10 day 2: open 102, then (order unknown) low 99 and high 107 -> TP1
    # books, the stop moves to BE 101, and is NOT re-tested against the 99.
    bk = _run("2024-01-03", 11, 10, (102.0, 107.0, 99.0, 104.0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    assert t["ohlc_seen"]["stop"] == 96.0                         # day 2's bar-start stop
    # 12:10: the day's low is still the 99 printed BEFORE 11:10 -> not new.
    bk = _run("2024-01-03", 12, 10, (102.0, 107.0, 99.0, 102.0))
    t = _only(bk)
    assert t["status"] == "open" and t["stop"] == 101.0
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 99.0, "high": 107.0,
                              "stop": 96.0}
    # 13:10: a NEW low of 98 under the moved 101 stop, and a close of 100
    # under it -- but day 2's bar started with the stop at 96: no exit today.
    bk = _run("2024-01-03", 13, 10, (102.0, 107.0, 98.0, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and t["stop"] == 101.0
    assert t["ohlc_seen"]["low"] == 98.0 and t["mae"] == 98.0
    # Day 3: the moved stop is live from the bar's start -- a new low through
    # it trails the runner out AT the stop.
    bk = _run("2024-01-04", 11, 10, (103.0, 104.0, 100.0, 102.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 101.0 and t["stop_slip_r"] == 0.0
    assert t["exit_date"] == "2024-01-04"


def test_a_new_low_through_the_bar_start_stop_after_a_same_date_tp1_fills_there(
        tmp_path, monkeypatch):
    # TP1 at 11:10 moves the stop to 101 for tomorrow; at 13:10 a new low of
    # 95 trades through day 2's BAR-START stop (96): the remainder fills AT 96.
    _fill(tmp_path, monkeypatch)
    _run("2024-01-03", 11, 10, (102.0, 107.0, 99.0, 104.0))
    bk = _run("2024-01-03", 13, 10, (102.0, 107.0, 95.0, 97.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_price"] == 96.0
    assert t["exit_reason"] == "trail" and t["stop_slip_r"] == 0.0
    assert [e["reason"] for e in t["exits"]] == ["tp1", "stop"]
    assert t["mae"] == 96.0


def test_the_close_mark_on_the_tp_date_never_stops_against_the_moved_stop(
        tmp_path, monkeypatch):
    # Intrabar TP1 off the 107 high moves the stop to 101; the bar CLOSES at
    # 100 the same run (under 101, over the bar-start 96): the close mark
    # tests the bar-start stop, so the trade stays open into the next date.
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-03", 11, 10, (102.0, 107.0, 99.5, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    # Next date: the close of 100.5 under the now-live 101 stop exits there.
    bk = _run("2024-01-04", 11, 10, (101.5, 102.0, 101.2, 100.5))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 100.5 and t["exit_date"] == "2024-01-04"


def test_a_close_mark_tp_moves_the_stop_for_the_next_date_only(tmp_path, monkeypatch):
    # No intrabar bar today (the frame's last row is the fill date): the CLOSE
    # 107 books TP1 and moves the stop to 101. Later the same date, today's
    # bar arrives with a new low of 100 (under 101, over 96): no exit today.
    _fill(tmp_path, monkeypatch, entry_bar="post_fill")
    vr.run_market("asx", [], {"BHP.AX": _bars("2024-01-02", 100.0, 107.0, 99.0, 107.0)},
                  UNI, now=_aest(2024, 1, 3, 11, 0))
    bk = _run2("2024-01-03", 12, 0, "2024-01-02", (100.0, 107.0, 99.0, 107.0),
               (107.0, 108.0, 106.0, 107.0))
    bk = _run2("2024-01-03", 13, 0, "2024-01-02", (100.0, 107.0, 99.0, 107.0),
               (107.0, 108.0, 100.0, 100.5))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    assert t["ohlc_seen"]["stop"] == 96.0


# ── gates: closed sessions, stale frames, stale bars, bad ticks ────────────────

def test_a_weekend_run_does_nothing(tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-06", 12, 0, (95.0, 108.0, 90.0, 100.0))   # Saturday
    t = _only(bk)
    assert t["status"] == "open" and not t["tp1_hit"]
    assert t["ohlc_seen"] == pos["ohlc_seen"]


def test_a_holiday_session_does_nothing(tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch)
    if not hasattr(config, "VIVEK_BOT_HOLIDAY_GATE"):
        pytest.skip("holiday gate not on this tree")
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    hol = {k: dict(v) if isinstance(v, dict) else v
           for k, v in (config.MARKET_HOLIDAYS or {}).items()}
    hol["asx"] = {**(hol.get("asx") or {}), "2024-01-03": "test holiday"}
    monkeypatch.setattr(config, "MARKET_HOLIDAYS", hol)
    bk = _run("2024-01-03", 12, 0, (95.0, 108.0, 90.0, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and not t["tp1_hit"]
    assert t["ohlc_seen"] == pos["ohlc_seen"]


def test_a_frame_whose_last_bar_is_not_today_falls_back_to_close_only(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    # 2024-01-03 run, but the frame's newest bar is 2024-01-02 (low 90).
    bk = vr.run_market("asx", [], {"BHP.AX": _bars("2024-01-02", 100.0, 102.0, 90.0, 99.0)},
                       UNI, now=_aest(2024, 1, 3, 12, 0))
    t = _only(bk)
    assert t["status"] == "open"
    assert t["ohlc_seen"]["date"] == "2024-01-02"


def test_a_reused_cache_frame_is_never_read_intrabar(tmp_path, monkeypatch):
    from scanner import data
    _fill(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_MARK_AGE_H", 2.0)
    f = _bars("2024-01-02", 100.0, 102.0, 95.0, 99.0)
    f.attrs[data.CACHE_REUSED] = True
    f.attrs[data.FETCHED_AT] = "2024-01-02T00:30:00+00:00"   # 11:30 Sydney: 0.5h old
    bk = vr.run_market("asx", [], {"BHP.AX": f}, UNI, now=_aest(2024, 1, 2, 12, 0))
    t = _only(bk)
    assert t["status"] == "open"                                 # close 99 marked, 95 unread
    assert t["ohlc_seen"]["low"] == 101.0                        # the fill stamp, untouched


def test_an_extreme_outside_the_sanity_band_is_not_used(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 40.0, 100.0))   # a 60% bad tick
    t = _only(bk)
    assert t["status"] == "open"
    assert t["ohlc_seen"]["low"] == 101.0                         # left unseen


def test_a_split_restates_the_seen_extremes():
    pos = {"symbol": "X", "entry": 100.0, "stop": 90.0, "risk": 10.0,
           "ohlc_seen": {"date": "2024-01-02", "low": 98.0, "high": 104.0, "stop": 90.0}}
    vr._apply_split(pos, 2.0, "2024-01-03", 100.0, 50.0, "asx")
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 49.0, "high": 52.0,
                                "stop": 45.0}


def test_a_second_close_mark_move_the_same_date_keeps_the_first_bar_start_stop():
    pos = {"status": "open", "stop": 112.0,
           "ohlc_seen": {"date": "2024-01-03", "low": None, "high": None, "stop": 96.0}}
    vr._reset_seen_after_close_move(pos, "2024-01-03", 101.0)   # TP2 off a later close
    assert pos["ohlc_seen"] == {"date": "2024-01-03", "low": None, "high": None,
                                "stop": 96.0}
    stale = {"status": "open", "stop": 101.0,
             "ohlc_seen": {"date": "2024-01-02", "low": 99.0, "high": 102.0, "stop": 96.0}}
    vr._reset_seen_after_close_move(stale, "2024-01-03", 96.0)
    assert stale["ohlc_seen"] == {"date": "2024-01-03", "low": None, "high": None,
                                  "stop": 96.0}


# ── unit: the journal primitive ────────────────────────────────────────────────

def _trade(**kw):
    t = {"symbol": "X", "direction": "long", "entry": 101.0, "stop": 96.0, "risk": 5.0,
         "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "scale": config.VIVEK_TP_SCALE_LONG,
         "tp1_hit": False, "tp2_hit": False, "tp3_hit": False, "status": "open",
         "booked_pct": 0.0, "realized_r": 0.0, "gross_r": 0.0, "cost_r": 0.0, "exits": [],
         "mae": 101.0, "mfe": 101.0, "entry_date": "2024-01-02",
         "ohlc_seen": {"date": "2024-01-02", "low": 99.0, "high": 102.0, "stop": 96.0}}
    t.update(kw)
    return t


def test_a_gap_up_through_tp1_fills_at_the_open():
    # Owner ruling 2026-12-02 (a): a resting TP limit gapped through fills at
    # the OPEN (the better fill), not at its level.
    t = _trade()
    ev = vj._mark_intrabar(t, {"open": 108.0, "high": 109.0, "low": 107.0, "close": 108.5},
                           "2024-01-03")
    assert ev == "target" and t["tp1_hit"] and t["stop"] == 101.0
    assert t["exits"][0]["price"] == 108.0                       # the open, not the 106 level
    pct = t["exits"][0]["pct"]
    assert t["gross_r"] == pytest.approx(pct * (108.0 - 101.0) / 5.0)
    assert t["ohlc_seen"]["stop"] == 96.0                         # bar-start stop


def test_a_gap_up_through_tp1_and_tp2_fills_both_at_the_open():
    t = _trade()
    vj._mark_intrabar(t, {"open": 113.0, "high": 114.0, "low": 112.5, "close": 113.0},
                      "2024-01-03")
    assert [(e["reason"], e["price"]) for e in t["exits"]] == [("tp1", 113.0),
                                                               ("tp2", 113.0)]


def test_an_intrabar_high_through_tp1_still_books_at_the_level():
    t = _trade()
    vj._mark_intrabar(t, {"open": 103.0, "high": 109.0, "low": 102.5, "close": 104.0},
                      "2024-01-03")
    assert t["exits"][0]["price"] == 106.0


def test_no_new_extremes_is_a_no_op():
    t = _trade()
    before = json.dumps(t, sort_keys=True)
    assert vj._mark_intrabar(t, {"open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0},
                             "2024-01-02") is None
    assert json.dumps(t, sort_keys=True) == before


def test_intrabar_bar_rejects_bad_or_stale_rows():
    f = _bars("2024-01-02", 100.0, 102.0, 99.0, 101.0)
    assert vj.intrabar_bar(f, "2024-01-02") == {"open": 100.0, "high": 102.0,
                                                "low": 99.0, "close": 101.0}
    assert vj.intrabar_bar(f, "2024-01-03") is None
    assert vj.intrabar_bar(_bars("2024-01-02", 100.0, 102.0, float("nan"), 101.0),
                           "2024-01-02") is None
    assert vj.intrabar_bar(_bars("2024-01-02", 100.0, 99.0, 98.0, 101.0),
                           "2024-01-02") is None                 # close above the high
    assert vj.intrabar_bar(None, "2024-01-02") is None


# ── flag False: byte-identical to the pre-flag code ────────────────────────────

#: Runs that would act differently under the flag: a faded TP touch, a stop
#: traded through and recovered, a gap through the stop. (day, hh, mm, OHLC)
SCENARIO = [
    ("2024-01-02", 11, 0, (100.0, 102.0, 94.0, 101.0)),   # fill (pre-fill low 94)
    ("2024-01-02", 12, 0, (100.0, 107.0, 94.0, 103.0)),   # TP1 touch, fades
    ("2024-01-03", 11, 0, (103.0, 104.0, 95.0, 99.0)),    # through the stop, recovers
    ("2024-01-03", 13, 0, (103.0, 108.0, 95.0, 107.0)),   # TP1 on the close
    ("2024-01-04", 11, 0, (99.0, 100.0, 97.0, 98.0)),     # gaps under BE
]
_VOLATILE = ("opened_at", "updated_at", "generated_at")


def _canon(book: dict) -> dict:
    def strip(r):
        return {k: v for k, v in r.items() if k not in _VOLATILE}
    return {"open": [strip(r) for r in book.get("open") or []],
            "closed": [strip(r) for r in book.get("closed") or []]}


def run_scenario(tmp_path, monkeypatch) -> dict:
    _enable(monkeypatch, tmp_path)
    out = []
    for i, (day, hh, mm, bar) in enumerate(SCENARIO):
        _run(day, hh, mm, bar, results=[_row()] if i == 0 else [])
        out.append(_canon(json.loads(_mfile(tmp_path, "asx").read_text(encoding="utf-8"))))
    return {"runs": out}


def test_flag_off_is_byte_identical_to_the_pre_flag_book(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", False)
    # The golden was cut under hc4-2; the cycle tag is an audit stamp on new
    # rows, not part of what this flag changes, so it is held at that value.
    monkeypatch.setattr(config, "VIVEK_BOT_CYCLE_TAG", "hc4-2")
    got = run_scenario(tmp_path, monkeypatch)
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True)


def test_flag_on_moves_the_same_scenario(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", True)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", "post_fill")
    got = run_scenario(tmp_path, monkeypatch)
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert got != want
    final = got["runs"][-1]
    t = (final["open"] + final["closed"])[0]
    # Run 2 books TP1 off the 107 high (stop -> BE 101 from Jan 3); run 3's
    # 95 low on Jan 3 trades through BE at the bar-start-stop level -> trail.
    assert t["tp1_hit"] and t["status"] == "closed"
    assert t["exit_reason"] == "trail" and t["exit_price"] == 101.0


def test_flag_on_whole_bar_stops_the_scenario_on_the_pre_fill_low(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", True)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", "whole_bar")
    got = run_scenario(tmp_path, monkeypatch)
    t = (got["runs"][1]["open"] + got["runs"][1]["closed"])[0]
    # The fill bar's 94 low (before the fill) is tested at run 2: stopped at 96.
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert t["exit_price"] == 96.0 and not t["tp1_hit"]


# ── repair pass (2026-12-02): reviewer findings ────────────────────────────────

def _bars2(prior_day: str, prior: tuple, day: str, bar: tuple) -> pd.DataFrame:
    """Three flat fillers, then `prior_day`'s COMPLETE bar, then `day`'s bar."""
    idx = list(pd.date_range(end=prior_day, periods=4, freq="D")) + [pd.Timestamp(day)]
    rows = [(100.0, 100.0, 100.0, 100.0)] * 3 + [prior, bar]
    return pd.DataFrame({"Open": [r[0] for r in rows], "High": [r[1] for r in rows],
                         "Low": [r[2] for r in rows], "Close": [r[3] for r in rows],
                         "Volume": 1e6}, index=pd.DatetimeIndex(idx))


def _run2(day, hh, mm, prior_day, prior, bar):
    y, m, d = (int(x) for x in day.split("-"))
    return vr.run_market("asx", [], {"BHP.AX": _bars2(prior_day, prior, day, bar)}, UNI,
                         now=_aest(y, m, d, hh, mm))


def test_a_gap_stop_never_folds_the_later_close_into_mfe(tmp_path, monkeypatch):
    # Opens at 94 through the 96 stop, then rallies to close 109: the trade was
    # out at the open, so 109 (printed after the exit) is not its MFE.
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-03", 11, 0, (94.0, 110.0, 93.0, 109.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_price"] == 94.0
    assert t["mfe"] <= max(102.0, 94.0)                          # fill-bar high / exit
    assert t["mfe_r"] <= (102.0 - 101.0) / 5.0
    assert t["mae"] == 94.0


def test_a_through_stop_close_keeps_mae_at_the_stop_fill(tmp_path, monkeypatch):
    # Low 90 through the 96 stop, close 91: the fill is 96, never the 91 close.
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 90.0, 91.0))
    t = _only(bk)
    assert t["exit_price"] == 96.0 and t["exit_reason"] == "stop"
    assert t["mae"] == 96.0 and t["mae_r"] == pytest.approx(-1.0)


def test_flag_off_the_close_still_folds_into_mae(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, flag=False)
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 90.0, 97.0))
    t = _only(bk)
    assert t["status"] == "open" and t["mae"] == 97.0            # close-only, as before


def test_the_rest_of_the_prior_bar_is_tested_before_todays_open(tmp_path, monkeypatch):
    # Seen on Jan 2 to low 99; the COMPLETE Jan 2 bar later printed 95 (under
    # the 96 stop) after the last in-session look. The Jan 3 run stops it AT
    # the stop, dated Jan 2 -- the replay's whole-bar test.
    _fill(tmp_path, monkeypatch)
    bk = _run2("2024-01-03", 11, 0, "2024-01-02", (100.0, 102.0, 95.0, 100.0),
               (100.0, 101.0, 99.5, 100.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert t["exit_price"] == 96.0 and t["stop_slip_r"] == 0.0
    assert t["exit_date"] == "2024-01-02"


def test_flag_off_the_prior_bars_rest_is_never_read(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, flag=False)
    bk = _run2("2024-01-03", 11, 0, "2024-01-02", (100.0, 102.0, 95.0, 100.0),
               (100.0, 101.0, 99.5, 100.0))
    assert _only(bk)["status"] == "open"


def test_a_prior_bar_tp_then_todays_open_under_be_trails_out_at_the_open(tmp_path, monkeypatch):
    # The rest of Jan 2 touched 107 (TP1 -> stop to BE 101); Jan 3 opens 100.
    _fill(tmp_path, monkeypatch)
    bk = _run2("2024-01-03", 11, 0, "2024-01-02", (100.0, 107.0, 99.0, 104.0),
               (100.0, 101.0, 99.5, 100.5))
    t = _only(bk)
    tp1 = [e for e in t["exits"] if e["reason"] == "tp1"]
    assert len(tp1) == 1 and tp1[0]["price"] == 106.0 and tp1[0]["date"] == "2024-01-02"
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 100.0 and t["exit_date"] == "2024-01-03"


def test_a_prior_bar_outside_the_sanity_band_is_not_used(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run2("2024-01-03", 11, 0, "2024-01-02", (100.0, 102.0, 40.0, 100.0),
               (100.0, 101.0, 99.5, 100.0))
    assert _only(bk)["status"] == "open"


def test_intrabar_prior_bar_reads_only_the_seen_date():
    f = _bars2("2024-01-02", (100.0, 102.0, 95.0, 100.0), "2024-01-03",
               (100.0, 101.0, 99.5, 100.0))
    assert vj.intrabar_prior_bar(f, "2024-01-03", "2024-01-02") == {
        "open": 100.0, "high": 102.0, "low": 95.0, "close": 100.0}
    assert vj.intrabar_prior_bar(f, "2024-01-03", "2024-01-01") is None
    assert vj.intrabar_prior_bar(f, "2024-01-04", "2024-01-02") is None
    assert vj.intrabar_prior_bar(None, "2024-01-03", "2024-01-02") is None


def test_a_gap_up_open_through_tp1_books_at_the_open_and_the_bar_keeps_its_start_stop():
    # Owner ruling 2026-12-02 (a)+(b), which CHANGED this test: open 108
    # (through TP1 106) fills TP1 AT THE OPEN and moves the stop to BE 101
    # for the NEXT date. The bar's later low of 100 is tested against the
    # bar-start stop 96 (not the moved 101): the trade stays open. (The
    # earlier version trailed it out at 101 on the same bar.)
    t = _trade()
    ev = vj._mark_intrabar(t, {"open": 108.0, "high": 109.0, "low": 100.0, "close": 100.5},
                           "2024-01-03")
    assert ev == "target"
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    assert [(e["reason"], e["price"]) for e in t["exits"]] == [("tp1", 108.0)]
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 100.0, "high": 109.0, "stop": 96.0}
    # The next date: the moved stop is the bar-start stop; a low of 100.5 trails out.
    ev = vj._mark_intrabar(t, {"open": 102.0, "high": 102.5, "low": 100.5, "close": 101.5},
                           "2024-01-04")
    assert ev == "stop" and t["exit_reason"] == "trail" and t["exit_price"] == 101.0


def test_the_prior_bar_leg_uses_that_dates_bar_start_stop():
    # Jan 3 was seen to {99, 107} with TP1 booked (stop now 101 for Jan 4);
    # the complete Jan 3 bar later printed 98 (under 101, over Jan 3's
    # bar-start 96): the prior leg must not trail it out.
    t = _trade(tp1_hit=True, stop=101.0, booked_pct=config.VIVEK_TP_SCALE_LONG[0],
               ohlc_seen={"date": "2024-01-03", "low": 99.0, "high": 107.0, "stop": 96.0})
    assert vj._mark_intrabar(t, {"open": 102.0, "high": 107.0, "low": 98.0, "close": 103.0},
                             "2024-01-03") is None
    assert t["status"] == "open" and t["ohlc_seen"]["stop"] == 96.0
    # ...but a rest-of-bar low of 95 is through that bar-start stop: fills at 96.
    assert vj._mark_intrabar(t, {"open": 102.0, "high": 107.0, "low": 95.0, "close": 103.0},
                             "2024-01-03") == "stop"
    assert t["exit_price"] == 96.0 and t["exit_date"] == "2024-01-03"


def test_bar_start_stop_reads_seen_only_for_its_own_date():
    t = _trade(stop=101.0)
    assert vj.bar_start_stop(t, "2024-01-02") == 96.0
    assert vj.bar_start_stop(t, "2024-01-03") == 101.0
    t["ohlc_seen"].pop("stop")
    assert vj.bar_start_stop(t, "2024-01-02") == 101.0           # legacy row: current stop


def test_mark_with_no_stop_override_is_the_flag_off_path():
    a, b = _trade(stop=101.0, tp1_hit=True), _trade(stop=101.0, tp1_hit=True)
    vj._mark(a, 100.0, "2024-01-03")
    vj._mark(b, 100.0, "2024-01-03", stop=96.0)
    assert a["status"] == "closed" and a["exit_price"] == 100.0
    assert b["status"] == "open"


def test_a_reused_frame_stamped_in_the_future_is_still_never_read(tmp_path, monkeypatch):
    # mark_age_h clamps at 0 for a fetch stamp at/after `now` (clock skew, a
    # back-fill's earlier `now`): the reuse TAG alone must keep it unread.
    from scanner import data
    _fill(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_MARK_AGE_H", 2.0)
    f = _bars("2024-01-02", 100.0, 102.0, 95.0, 99.0)
    f.attrs[data.CACHE_REUSED] = True
    f.attrs[data.FETCHED_AT] = "2024-01-02T03:00:00+00:00"   # 14:00 Sydney, after `now`
    assert data.mark_age_h(f, _aest(2024, 1, 2, 12, 0)) == 0.0
    bk = vr.run_market("asx", [], {"BHP.AX": f}, UNI, now=_aest(2024, 1, 2, 12, 0))
    t = _only(bk)
    assert t["status"] == "open" and t["ohlc_seen"]["low"] == 101.0


# ── final review (2026-12-02): a close-mark stop move without a fresh bar ──────

def test_a_close_mark_tp_without_todays_bar_never_charges_older_lows_to_the_moved_stop(
        tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch)            # 2024-01-02: seen {101, 102}, stop 96
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 101.0, "high": 102.0,
                                "stop": 96.0}
    # 2024-01-03 11:00: no bar dated today yet; the frame's last bar (01-02,
    # now complete: low 97 printed BEFORE the rally to 107) gives the close
    # mark 107 -> TP1 books off the CLOSE and the stop moves to BE 101.
    bk = vr.run_market("asx", [], {"BHP.AX": _bars("2024-01-02", 100.0, 107.0, 97.0, 107.0)},
                       UNI, now=_aest(2024, 1, 3, 11, 0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    # The stale seen state is re-stamped for today with no extremes and the
    # bar-start stop (the move applies from the next date).
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": None, "high": None, "stop": 96.0}
    # 12:00: today's bar arrives beside 01-02's. 01-02's low 97 never reached
    # the 96 stop that was live when it printed -> it must NOT trail the trade
    # out against the moved 101 (and no exit is dated before the TP1).
    bk = _run2("2024-01-03", 12, 0, "2024-01-02", (100.0, 107.0, 97.0, 107.0),
               (107.0, 108.0, 105.0, 107.0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 105.0, "high": 108.0, "stop": 96.0}
    # 13:00: a NEW low through break-even on the SAME date (owner ruling (b),
    # which changed this step): Jan 3's bar started with the stop at 96, so
    # no exit today.
    bk = _run2("2024-01-03", 13, 0, "2024-01-02", (100.0, 107.0, 97.0, 107.0),
               (107.0, 108.0, 100.0, 102.0))
    t = _only(bk)
    assert t["status"] == "open" and t["stop"] == 101.0
    # Jan 4: the moved stop is live; a low through it trails out AT the stop,
    # dated after the TP (never before it).
    bk = _run2("2024-01-04", 11, 0, "2024-01-03", (107.0, 108.0, 100.0, 102.0),
               (102.0, 103.0, 100.5, 101.5))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 101.0 and t["exit_date"] == "2024-01-04"
    assert [e.get("date") for e in t["exits"]] == sorted(e.get("date") for e in t["exits"])


# ── ruling (c) whole_bar when the fill run has no bar dated the fill date ─────
# (repair, 2026-12-02 review): the frame's last row can still be yesterday's
# at the fill (the data-age gate allows it). The fill bar's low -- pre-fill
# prints included -- must still be tested at the next look, as when the bar
# was there at the fill; post_fill keeps "initialise, test nothing".

def _fill_without_todays_bar(tmp_path, monkeypatch, entry_bar="whole_bar"):
    # Fill run 2024-01-03 11:00; the frame's last bar is still 2024-01-02's
    # (close 101), so there is no bar dated the fill date.
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", True)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", entry_bar)
    bk = vr.run_market("asx", [_row()],
                       {"BHP.AX": _bars("2024-01-02", 100.0, 101.0, 100.0, 101.0)},
                       UNI, now=_aest(2024, 1, 3, 11, 0))
    assert [p["symbol"] for p in bk["open"]] == ["BHP"]
    pos = bk["open"][0]
    assert pos["entry"] == 101.0 and pos["stop"] == 96.0
    return pos


def test_whole_bar_a_fill_with_no_bar_stamps_the_fill_price(tmp_path, monkeypatch):
    pos = _fill_without_todays_bar(tmp_path, monkeypatch)
    assert pos["ohlc_seen"] == {"date": "2024-01-03", "low": None, "high": None,
                                "stop": 96.0, "fill": 101.0}


def test_post_fill_a_fill_with_no_bar_carries_no_fill_key(tmp_path, monkeypatch):
    pos = _fill_without_todays_bar(tmp_path, monkeypatch, entry_bar="post_fill")
    assert pos["ohlc_seen"] == {"date": "2024-01-03", "low": None, "high": None,
                                "stop": 96.0}


def test_whole_bar_no_bar_fill_then_a_same_date_low_through_the_stop_stops(
        tmp_path, monkeypatch):
    _fill_without_todays_bar(tmp_path, monkeypatch)
    # 12:00: the fill date's bar arrives; its 95 low (through the 96 stop) may
    # have printed before the 11:00 fill -- whole_bar charges it, AT the stop.
    bk = _run("2024-01-03", 12, 0, (100.0, 102.0, 95.0, 101.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert t["exit_price"] == 96.0 and t["stop_slip_r"] == 0.0
    assert t["exit_date"] == "2024-01-03"
    assert t["mae"] == 96.0                                      # the fill, never the 95


def test_post_fill_no_bar_fill_then_the_same_low_only_initialises(tmp_path, monkeypatch):
    _fill_without_todays_bar(tmp_path, monkeypatch, entry_bar="post_fill")
    bk = _run("2024-01-03", 12, 0, (100.0, 102.0, 95.0, 101.0))
    t = _only(bk)
    assert t["status"] == "open"
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 95.0, "high": 102.0,
                              "stop": 96.0}


def test_whole_bar_no_bar_fill_the_fill_bar_low_is_tested_on_the_next_date(
        tmp_path, monkeypatch):
    _fill_without_todays_bar(tmp_path, monkeypatch)
    # No second look on 01-03: 01-04's prior-bar leg reads the complete 01-03
    # bar (low 95) seeded from the fill and stops the trade dated 01-03.
    bk = _run2("2024-01-04", 11, 0, "2024-01-03", (100.0, 102.0, 95.0, 101.0),
               (101.0, 102.0, 100.0, 101.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_price"] == 96.0
    assert t["exit_reason"] == "stop" and t["exit_date"] == "2024-01-03"


def test_whole_bar_no_bar_fill_pre_fill_highs_never_book_a_target(tmp_path, monkeypatch):
    _fill_without_todays_bar(tmp_path, monkeypatch)
    bk = _run("2024-01-03", 12, 0, (100.0, 107.0, 99.0, 101.5))   # 107 through TP1 106
    t = _only(bk)
    assert t["status"] == "open" and not t["tp1_hit"] and t["exits"] == []
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 99.0, "high": 107.0,
                              "stop": 96.0}


def test_a_close_move_stamp_without_a_fill_key_is_never_seeded():
    # _reset_seen_after_close_move writes no `fill`: the next look on that
    # date initialises only (prints before the move: missed, never invented).
    t = _trade(ohlc_seen={"date": "2024-01-03", "low": None, "high": None, "stop": 96.0})
    assert vj._mark_intrabar(t, {"open": 100.0, "high": 102.0, "low": 95.0, "close": 101.0},
                             "2024-01-03") == "init"
    assert t["status"] == "open"


# ── whole_bar clips the stamped low into the bar's range ───────────────────────

def _frame1(day, o, h, lo, c):
    return pd.DataFrame({"Open": [o], "High": [h], "Low": [lo], "Close": [c]},
                        index=pd.to_datetime([day]))


def test_whole_bar_a_fill_above_the_bars_high_stamps_low_at_the_high(monkeypatch):
    # A live fill quote fresher than the delayed bar (101 > its 100.5 high):
    # seen.low is clipped to the bar's high, never above seen.high.
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", "whole_bar")
    t = _trade(ohlc_seen=None)
    vj.init_ohlc_seen(t, _frame1("2024-01-02", 100.0, 100.5, 99.5, 100.2), "2024-01-02")
    assert t["ohlc_seen"] == {"date": "2024-01-02", "low": 100.5, "high": 100.5,
                              "stop": 96.0}
    # A later same-date look: no print below 100.5 is new, so nothing moves.
    before = json.dumps(t, sort_keys=True)
    assert vj._mark_intrabar(t, {"open": 100.0, "high": 100.5, "low": 100.5,
                                 "close": 100.5}, "2024-01-02") is None
    assert json.dumps(t, sort_keys=True) == before
    # Only a print below the clipped 100.5 is a new low (folded into MAE).
    assert vj._mark_intrabar(t, {"open": 100.0, "high": 100.5, "low": 99.5,
                                 "close": 100.2}, "2024-01-02") is None
    assert t["ohlc_seen"]["low"] == 99.5 and t["mae"] == 99.5


def test_whole_bar_a_no_bar_fill_above_the_bars_high_seeds_low_at_the_high():
    t = _trade(ohlc_seen={"date": "2024-01-02", "low": None, "high": None,
                          "stop": 96.0, "fill": 101.0})
    assert vj._mark_intrabar(t, {"open": 100.0, "high": 100.5, "low": 100.5,
                                 "close": 100.5}, "2024-01-02") is None
    assert t["ohlc_seen"] == {"date": "2024-01-02", "low": 100.5, "high": 100.5,
                              "stop": 96.0}
    assert t["mae"] == 101.0                                     # nothing new folded


# ---- the fill-bar setting is validated, never guessed (2026-12-02) ----------
# The readers test `!= "post_fill"`, so any other string used to mean
# "whole_bar" without a word. A typo now raises at import and at every read.


def test_entry_bar_accepts_exactly_the_two_documented_values(monkeypatch):
    assert config.VIVEK_BOT_INTRABAR_ENTRY_BARS == ("whole_bar", "post_fill")
    for ok in config.VIVEK_BOT_INTRABAR_ENTRY_BARS:
        monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", ok)
        assert config.intrabar_entry_bar() == ok


@pytest.mark.parametrize("bad", ["postfill", "POST_FILL", "whole-bar", " whole_bar", "", None, 1, True])
def test_entry_bar_refuses_anything_else(monkeypatch, bad):
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", bad)
    with pytest.raises(ValueError, match="VIVEK_BOT_INTRABAR_ENTRY_BAR"):
        config.intrabar_entry_bar()


def test_a_bad_entry_bar_fails_at_import_of_config():
    """The module-level call is the startup check: a scan or bot run with a
    typo in config never gets as far as a fill."""
    import pathlib
    import subprocess
    import sys
    root = pathlib.Path(__file__).resolve().parents[1]
    src = (root / "scanner" / "config.py").read_text(encoding="utf-8")
    assert src.count('VIVEK_BOT_INTRABAR_ENTRY_BAR = "whole_bar"\n') == 1
    code = ("import sys, types; src = open(sys.argv[1], encoding='utf-8').read()"
            ".replace('VIVEK_BOT_INTRABAR_ENTRY_BAR = \"whole_bar\"\\n', "
            "'VIVEK_BOT_INTRABAR_ENTRY_BAR = \"postfill\"\\n'); "
            "m = types.ModuleType('cfg'); m.__file__ = sys.argv[1]; "
            "exec(compile(src, sys.argv[1], 'exec'), m.__dict__)")
    r = subprocess.run([sys.executable, "-c", code, str(root / "scanner" / "config.py")],
                       capture_output=True, text=True, cwd=str(root))
    assert r.returncode != 0 and "ValueError" in r.stderr and "postfill" in r.stderr


def test_the_journal_reads_the_entry_bar_through_the_validator(monkeypatch):
    """Both fill-bar readers go through config.intrabar_entry_bar(), so a bad
    value set at run time (the ablation tool, a test) raises at the fill."""
    import inspect
    from scanner import vivek_journal
    src = inspect.getsource(vivek_journal)
    assert src.count("config.intrabar_entry_bar()") == 2
    assert 'config.VIVEK_BOT_INTRABAR_ENTRY_BAR !=' not in src
    assert 'config.VIVEK_BOT_INTRABAR_ENTRY_BAR ==' not in src
