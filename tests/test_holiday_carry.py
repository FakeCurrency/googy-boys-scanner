"""Holiday carry-forward day marks (owner ruling, 2026-12-02;
config.VIVEK_BOT_HOLIDAY_GATE).

On a MARKET_HOLIDAYS date a stock market's bot run still writes day_marks[day]
= the prior last_mark (a FLAT carry: zero P&L delta), flagged in the sibling
day_mark_flags[day] = {"holiday_carry": True}; the quote moves no last_mark /
unreal_* / MAE-MFE, unpriced_runs and the sanity counters stand still, the
loss guard and the kill switch read the holiday as exactly $0, and no fill,
stop, target or time stop happens. The time stop stays counted in CALENDAR
days and rolls to the next session. Everything below runs through real
run_market calls.
"""
from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner.broker import kill_switch, vivek_run as vr
from scanner.time_stop import time_stop_due
from tests.test_vivek_run import _enable, _mfile, _open_position, _write_market_book

SYD, NY = ZoneInfo("Australia/Sydney"), ZoneInfo("America/New_York")


def _at(tz, iso_day, hh, mm=0):
    d = dt.date.fromisoformat(iso_day)
    return dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)


def _frame(day, px):
    idx = pd.date_range(end=pd.Timestamp(day), periods=5, freq="D")
    return pd.DataFrame({"Open": px, "High": px, "Low": px, "Close": px,
                         "Volume": 1e6}, index=idx)


def _run(market, tz, sym, yf, day, px, hh=12, mm=0):
    now = _at(tz, day, hh, mm)
    return vr.run_market(market, [], {yf: _frame(day, px)},
                         [{"symbol": sym, "yf": yf}], now=now)


def _pos(bk, sym):
    for p in bk["open"] + bk["closed"]:
        if p["symbol"] == sym:
            return p
    raise AssertionError(sym)


def _setup(monkeypatch, tmp_path, market, sym, entry_date, flag=True):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_HOLD_DAYS", 28)
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", flag)
    pos = _open_position(sym, market)             # entry 100, stop 96, TP1 106, risk 4
    pos["entry_date"] = entry_date
    _write_market_book(tmp_path, market, open_=[pos])
    return pos


FROZEN = ("last_mark", "last_mark_day", "unreal_r", "unreal_usd", "mae", "mfe",
          "mae_r", "mfe_r", "stop", "status", "booked_pct")


def test_asx_christmas_stretch(tmp_path, monkeypatch):
    """Thu 24 Dec (early close, open) -> Fri 25 (holiday) -> Mon 28 (holiday)
    -> Tue 29 Dec 2026. Day 29 after a 26 Nov entry is 25 Dec; the time stop
    rolls to 29 Dec and fires there, and 29 Dec's window carries the gap."""
    _setup(monkeypatch, tmp_path, "asx", "TSC", "2026-11-26")
    pos = {"market": "asx", "entry_date": "2026-11-26", "tp1_hit": False}
    assert time_stop_due(pos, 28) == dt.date(2026, 12, 29)

    bk = _run("asx", SYD, "TSC", "TSC.AX", "2026-12-24", 101.0)
    p = _pos(bk, "TSC")
    assert p["status"] == "open" and p["last_mark"] == 101.0
    assert "day_mark_flags" not in p                  # an open session: no flag
    before = {k: p.get(k) for k in FROZEN}

    # 25 Dec: a price under the stop on a shut market -> nothing happens.
    bk = _run("asx", SYD, "TSC", "TSC.AX", "2026-12-25", 90.0)
    p = _pos(bk, "TSC")
    assert p["day_marks"]["2026-12-25"] == 101.0 == before["last_mark"]
    assert p["day_mark_flags"] == {"2026-12-25": {"holiday_carry": True}}
    assert {k: p.get(k) for k in FROZEN} == before
    for k in ("unpriced_runs", "suspect_price_runs", "suspect_price", "suspect_closed"):
        assert k not in p
    g = bk["guard"]["asx"]
    assert g["session_usd"] == 0.0 and not g["breached"] and g["unpriced"] == []
    assert bk["closed"] == []
    saved = json.loads(_mfile(tmp_path, "asx").read_text(encoding="utf-8"))
    assert saved["updated_at"]                       # the book still saves (watchdog)
    assert saved["open"][0]["day_mark_flags"] == {"2026-12-25": {"holiday_carry": True}}

    # 28 Dec (Boxing Day observed): a price through TP1 -> no target either.
    bk = _run("asx", SYD, "TSC", "TSC.AX", "2026-12-28", 130.0)
    p = _pos(bk, "TSC")
    assert p["day_marks"]["2026-12-28"] == 101.0
    assert set(p["day_mark_flags"]) == {"2026-12-25", "2026-12-28"}
    assert {k: p.get(k) for k in FROZEN} == before and not p.get("tp1_hit")
    assert bk["guard"]["asx"]["session_usd"] == 0.0
    assert bk["closed"] == []

    # The kill switch on the holiday reads $0 even off a live quote at 130.
    j = kill_switch._book_market_journal(bk, "asx", "2026-12-28",
                                         quotes={("TSC", "asx"): 130.0})
    assert j["session_usd"] == 0.0

    # 29 Dec: the first session. Time stop fires; the gap from the 24 Dec
    # mark (101) to 99 is charged to 29 Dec's window, not to a holiday.
    bk = _run("asx", SYD, "TSC", "TSC.AX", "2026-12-29", 99.0)
    t = _pos(bk, "TSC")
    assert t["status"] == "closed" and t["exit_reason"] == "time"
    assert t["exit_date"] == "2026-12-29"
    assert t["day_marks"]["2026-12-29"] == 101.0
    assert "2026-12-29" not in t["day_mark_flags"]
    risk_usd = t["risk_usd"]
    want = (99.0 - 101.0) / 4.0 * risk_usd           # -0.5R, before execution costs
    got = bk["guard"]["asx"]["session_usd"]
    assert want - 1.0 < got <= want                  # the gap + the exit's costs only


def test_flag_off_keeps_the_old_holiday_behaviour(tmp_path, monkeypatch):
    _setup(monkeypatch, tmp_path, "asx", "TSC", "2026-11-26", flag=False)
    _run("asx", SYD, "TSC", "TSC.AX", "2026-12-24", 101.0)
    bk = _run("asx", SYD, "TSC", "TSC.AX", "2026-12-25", 99.0)
    t = _pos(bk, "TSC")
    assert "day_mark_flags" not in t
    assert t["status"] == "closed" and t["exit_reason"] == "time"   # booked on the holiday


def test_unpriced_holiday_does_not_count_a_run(tmp_path, monkeypatch):
    _setup(monkeypatch, tmp_path, "asx", "TSC", "2026-12-10")
    _run("asx", SYD, "TSC", "TSC.AX", "2026-12-24", 101.0)
    bk = vr.run_market("asx", [], {}, [{"symbol": "TSC", "yf": "TSC.AX"}],
                       now=_at(SYD, "2026-12-25", 12))
    p = _pos(bk, "TSC")
    assert "unpriced_runs" not in p
    assert p["day_marks"]["2026-12-25"] == 101.0
    assert p["day_mark_flags"]["2026-12-25"] == {"holiday_carry": True}
    assert bk["guard"]["asx"]["session_usd"] == 0.0 and bk["guard"]["asx"]["unpriced"] == []


def test_suspect_price_on_a_holiday_spends_nothing(tmp_path, monkeypatch):
    _setup(monkeypatch, tmp_path, "asx", "TSC", "2026-12-10")
    _run("asx", SYD, "TSC", "TSC.AX", "2026-12-24", 101.0)
    bk = _run("asx", SYD, "TSC", "TSC.AX", "2026-12-25", 50.0)   # -50%: a split-like print
    p = _pos(bk, "TSC")
    for k in ("suspect_price_runs", "suspect_price", "suspect_closed"):
        assert k not in p
    assert p["last_mark"] == 101.0


def test_carry_flags_trim_with_day_marks(tmp_path, monkeypatch):
    pos = {"last_mark": 10.0, "day_marks": {f"2026-12-{d:02d}": 10.0 for d in range(1, 10)},
           "day_mark_flags": {"2026-12-01": {"holiday_carry": True},
                              "2026-12-05": {"holiday_carry": True}}}
    vr._stamp_day_ref(pos, "2026-12-10", 10.0)
    assert "2026-12-01" not in pos["day_marks"]
    assert pos["day_mark_flags"] == {"2026-12-05": {"holiday_carry": True}}


def test_nasdaq_thanksgiving_then_the_early_close(tmp_path, monkeypatch):
    _setup(monkeypatch, tmp_path, "nasdaq", "TGV", "2026-11-20")
    _run("nasdaq", NY, "TGV", "TGV", "2026-11-25", 101.0)
    bk = _run("nasdaq", NY, "TGV", "TGV", "2026-11-26", 90.0)        # Thanksgiving
    p = _pos(bk, "TGV")
    assert p["status"] == "open" and p["last_mark"] == 101.0
    assert p["day_marks"]["2026-11-26"] == 101.0
    assert p["day_mark_flags"] == {"2026-11-26": {"holiday_carry": True}}
    assert bk["guard"]["nasdaq"]["session_usd"] == 0.0
    # Fri 27 Nov, early close 13:00: 13:20 New York is after the session ->
    # no stop on a sub-stop print; 13:10 is in session -> the stop fills.
    bk = _run("nasdaq", NY, "TGV", "TGV", "2026-11-27", 90.0, hh=13, mm=20)
    assert _pos(bk, "TGV")["status"] == "open"
    assert "2026-11-27" not in (_pos(bk, "TGV").get("day_mark_flags") or {})
    bk = _run("nasdaq", NY, "TGV", "TGV", "2026-11-27", 90.0, hh=13, mm=10)
    t = _pos(bk, "TGV")
    assert t["status"] == "closed" and t["exit_date"] == "2026-11-27"
    assert bk["guard"]["nasdaq"]["session_usd"] < 0        # the gap lands on the 27th


def test_nasdaq_christmas(tmp_path, monkeypatch):
    _setup(monkeypatch, tmp_path, "nasdaq", "XMS", "2026-12-10")
    _run("nasdaq", NY, "XMS", "XMS", "2026-12-24", 101.0, hh=12)
    bk = _run("nasdaq", NY, "XMS", "XMS", "2026-12-25", 130.0)
    p = _pos(bk, "XMS")
    assert p["status"] == "open" and not p.get("tp1_hit") and p["last_mark"] == 101.0
    assert p["day_mark_flags"] == {"2026-12-25": {"holiday_carry": True}}
    assert bk["guard"]["nasdaq"]["session_usd"] == 0.0
    bk = _run("nasdaq", NY, "XMS", "XMS", "2026-12-28", 103.0)
    p = _pos(bk, "XMS")
    assert p["last_mark"] == 103.0 and p["day_marks"]["2026-12-28"] == 101.0
    assert set(p["day_mark_flags"]) == {"2026-12-25"}
    assert bk["guard"]["nasdaq"]["session_usd"] == pytest.approx(
        (103.0 - 101.0) / 4.0 * p["risk_usd"], abs=0.01)


def test_crypto_is_never_a_holiday(tmp_path, monkeypatch):
    assert vr._is_holiday_carry_day("crypto", "2026-12-25", False) is False
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    assert vr._is_holiday_carry_day("asx", "2026-12-25", False) is True
    assert vr._is_holiday_carry_day("asx", "2026-12-26", False) is False   # a weekend
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", False)
    assert vr._is_holiday_carry_day("asx", "2026-12-25", False) is False


def test_decision_pack_audit_skips_flagged_carries():
    from scripts.decision_pack import holiday_marks
    rows = [{"market": "asx", "symbol": "A", "day_marks": {"2026-12-25": 1.0},
             "day_mark_flags": {"2026-12-25": {"holiday_carry": True}}},
            {"market": "asx", "symbol": "B", "day_marks": {"2026-12-25": 1.0}}]
    assert holiday_marks(rows) == {("asx", "2026-12-25"): ["B"]}
