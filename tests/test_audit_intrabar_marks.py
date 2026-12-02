"""Audit item 3 / S1 (2026-12-02; hc4-3 candidate, owner approval required):
intrabar High/Low stop and target testing for the LIVE paper bot, behind
config.VIVEK_BOT_INTRABAR_MARKS.

Flag True: a stop traded through between scans fills AT the stop, a gap
through it fills at the OPEN, a TP touch that fades is booked at the TP level
-- causally, off `ohlc_seen` (only extremes printed since the last look count).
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
          day="2024-01-02", hh=11, mm=0):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", flag)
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
    pos = _fill(tmp_path, monkeypatch)
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 99.0, "high": 102.0}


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


def test_pre_fill_lows_on_the_entry_day_never_stop_the_trade(tmp_path, monkeypatch):
    # The day's low (94, under the 96 stop) printed BEFORE the 11:00 fill.
    _fill(tmp_path, monkeypatch, bar=(100.0, 102.0, 94.0, 101.0))
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 94.0, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and t["stop"] == 96.0
    assert t["ohlc_seen"]["low"] == 94.0


def test_a_row_without_seen_state_only_initialises(tmp_path, monkeypatch):
    # A row filled before the flag: its first intrabar look tests nothing.
    _fill(tmp_path, monkeypatch, flag=False)
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", True)
    bk = _run("2024-01-02", 12, 0, (100.0, 107.0, 94.0, 100.0))
    t = _only(bk)
    assert t["status"] == "open" and not t["tp1_hit"]
    assert t["ohlc_seen"] == {"date": "2024-01-02", "low": 94.0, "high": 107.0}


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


def test_a_low_set_before_the_tp1_run_does_not_stop_the_moved_stop_later(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)                                  # day 1 fill
    # 11:10 day 2: open 102, then (order unknown) low 99 and high 107 -> TP1
    # books, the stop moves to BE 101, and is NOT re-tested against the 99.
    bk = _run("2024-01-03", 11, 10, (102.0, 107.0, 99.0, 104.0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    # 12:10: the day's low is still the 99 printed BEFORE 11:10 -> not new.
    bk = _run("2024-01-03", 12, 10, (102.0, 107.0, 99.0, 102.0))
    t = _only(bk)
    assert t["status"] == "open" and t["stop"] == 101.0
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 99.0, "high": 107.0}
    # 13:10: a NEW low under break-even is a trail stop, filled at the stop.
    bk = _run("2024-01-03", 13, 10, (102.0, 107.0, 98.0, 102.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 101.0 and t["stop_slip_r"] == 0.0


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
    assert t["ohlc_seen"]["low"] == 99.0


def test_an_extreme_outside_the_sanity_band_is_not_used(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch)
    bk = _run("2024-01-02", 12, 0, (100.0, 102.0, 40.0, 100.0))   # a 60% bad tick
    t = _only(bk)
    assert t["status"] == "open"
    assert t["ohlc_seen"]["low"] == 99.0                          # left unseen


def test_a_split_restates_the_seen_extremes():
    pos = {"symbol": "X", "entry": 100.0, "stop": 90.0, "risk": 10.0,
           "ohlc_seen": {"date": "2024-01-02", "low": 98.0, "high": 104.0}}
    vr._apply_split(pos, 2.0, "2024-01-03", 100.0, 50.0, "asx")
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 49.0, "high": 52.0}


# ── unit: the journal primitive ────────────────────────────────────────────────

def _trade(**kw):
    t = {"symbol": "X", "direction": "long", "entry": 101.0, "stop": 96.0, "risk": 5.0,
         "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "scale": config.VIVEK_TP_SCALE_LONG,
         "tp1_hit": False, "tp2_hit": False, "tp3_hit": False, "status": "open",
         "booked_pct": 0.0, "realized_r": 0.0, "gross_r": 0.0, "cost_r": 0.0, "exits": [],
         "mae": 101.0, "mfe": 101.0, "entry_date": "2024-01-02",
         "ohlc_seen": {"date": "2024-01-02", "low": 99.0, "high": 102.0}}
    t.update(kw)
    return t


def test_a_gap_up_through_tp1_books_at_the_tp_level():
    t = _trade()
    ev = vj._mark_intrabar(t, {"open": 108.0, "high": 109.0, "low": 107.0, "close": 108.5},
                           "2024-01-03")
    assert ev == "target" and t["tp1_hit"] and t["stop"] == 101.0
    assert t["exits"][0]["price"] == 106.0                       # the TP level, not the open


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
    got = run_scenario(tmp_path, monkeypatch)
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True)


def test_flag_on_moves_the_same_scenario(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_MARKS", True)
    got = run_scenario(tmp_path, monkeypatch)
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert got != want
    final = got["runs"][-1]
    t = (final["open"] + final["closed"])[0]
    # Run 2 books TP1 off the 107 high; run 3's 95 low then trails it out at BE.
    assert t["tp1_hit"] and t["status"] == "closed"
    assert t["exit_reason"] == "trail" and t["exit_price"] == 101.0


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


def test_a_gap_up_open_through_tp1_books_before_the_rest_of_the_bar():
    # Open 108 (through TP1 106) books TP1 and moves the stop to BE 101 FIRST;
    # the bar's later low of 100 then trails it out at 101. Without the
    # open-first booking the low would test the old 96 stop and the trade
    # would stay open with TP1 booked off the high.
    t = _trade()
    ev = vj._mark_intrabar(t, {"open": 108.0, "high": 109.0, "low": 100.0, "close": 100.5},
                           "2024-01-03")
    assert ev == "stop"
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 101.0
    assert [e["reason"] for e in t["exits"]] == ["tp1", "stop"]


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
    assert t["status"] == "open" and t["ohlc_seen"]["low"] == 99.0


# ── final review (2026-12-02): a close-mark stop move without a fresh bar ──────

def test_a_close_mark_tp_without_todays_bar_never_charges_older_lows_to_the_moved_stop(
        tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch)            # 2024-01-02: seen {99, 102}, stop 96
    assert pos["ohlc_seen"] == {"date": "2024-01-02", "low": 99.0, "high": 102.0}
    # 2024-01-03 11:00: no bar dated today yet; the frame's last bar (01-02,
    # now complete: low 97 printed BEFORE the rally to 107) gives the close
    # mark 107 -> TP1 books off the CLOSE and the stop moves to BE 101.
    bk = vr.run_market("asx", [], {"BHP.AX": _bars("2024-01-02", 100.0, 107.0, 97.0, 107.0)},
                       UNI, now=_aest(2024, 1, 3, 11, 0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    # The stale seen state is re-stamped for today with no extremes.
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": None, "high": None}
    # 12:00: today's bar arrives beside 01-02's. 01-02's low 97 never reached
    # the 96 stop that was live when it printed -> it must NOT trail the trade
    # out against the moved 101 (and no exit is dated before the TP1).
    bk = _run2("2024-01-03", 12, 0, "2024-01-02", (100.0, 107.0, 97.0, 107.0),
               (107.0, 108.0, 105.0, 107.0))
    t = _only(bk)
    assert t["status"] == "open" and t["tp1_hit"] and t["stop"] == 101.0
    assert t["ohlc_seen"] == {"date": "2024-01-03", "low": 105.0, "high": 108.0}
    # 13:00: a NEW low through break-even is still a trail stop at the stop.
    bk = _run2("2024-01-03", 13, 0, "2024-01-02", (100.0, 107.0, 97.0, 107.0),
               (107.0, 108.0, 100.0, 102.0))
    t = _only(bk)
    assert t["status"] == "closed" and t["exit_reason"] == "trail"
    assert t["exit_price"] == 101.0
    assert [e.get("date") for e in t["exits"]] == sorted(e.get("date") for e in t["exits"])
