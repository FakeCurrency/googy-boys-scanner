"""Audit 2026-12-02 items B2 and B4 (hc4-3 candidates, owner approval required).

Each behaviour change sits behind its own config flag, True on the pack
branch; with the flag False the old code path must give the old answer.

  * VIVEK_FORMING_UNTIL_BAR_FINAL (B2): "is today's daily bar still forming"
    in the VIVEK scan + bot path (scan._bar_is_forming, so vivek_run's
    _trigger_bar_forming and _enrich_adv) reads config.BAR_FINAL in the
    market's own timezone (ASX 16:40 Sydney, NASDAQ 16:30 New York), not the
    16:00 bell.
  * VIVEK_BOT_HOLIDAY_GATE (B4): market_open() is False on a
    config.MARKET_HOLIDAYS date; time_stop_due rolls off one; bot_rules.json
    publishes the table for journal.js timeStopOf.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner import scan
from scanner.broker import vivek_run as vr
from scanner.time_stop import time_stop_due
from scanner.vivek_journal import market_open
from tests.test_vivek_run import _enable, _mfile, _open_position, _write_market_book

SYD, NY = ZoneInfo("Australia/Sydney"), ZoneInfo("America/New_York")


def _at(tz, iso_day, hh, mm, ss=0):
    d = dt.date.fromisoformat(iso_day)
    return dt.datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=tz)


# ── B2: the bar-final clock ────────────────────────────────────────────────────

# (market, tz, date, hh, mm, forming with the flag, forming without it)
# The BAR_FINAL minute itself is FINAL: cron-job.org 8587590 fires the ASX
# closing scan at exactly 16:40 Sydney, so a `<=` there would drop the bar.
B2_EDGE_CASES = [
    # (market, tz, date, hh, mm, ss, forming with the flag)
    ("asx", SYD, "2026-12-02", 16, 39, 59, True),
    ("asx", SYD, "2026-12-02", 16, 40, 0, False),
    ("asx", SYD, "2027-06-02", 16, 39, 59, True),
    ("asx", SYD, "2027-06-02", 16, 40, 0, False),
    ("nasdaq", NY, "2026-12-02", 16, 29, 59, True),
    ("nasdaq", NY, "2026-12-02", 16, 30, 0, False),
    ("nasdaq", NY, "2027-06-02", 16, 29, 59, True),
    ("nasdaq", NY, "2027-06-02", 16, 30, 0, False),
]
B2_CASES = [
    # ASX, an AEDT date (UTC+11) and an AEST date (UTC+10)
    ("asx", SYD, "2026-12-02", 16, 5, True, False),
    ("asx", SYD, "2026-12-02", 16, 39, True, False),
    ("asx", SYD, "2026-12-02", 16, 41, False, False),
    ("asx", SYD, "2027-06-02", 16, 5, True, False),
    ("asx", SYD, "2027-06-02", 16, 39, True, False),
    ("asx", SYD, "2027-06-02", 16, 41, False, False),
    ("asx", SYD, "2026-12-02", 11, 30, True, True),
    # NASDAQ, an EST date and an EDT date
    ("nasdaq", NY, "2026-12-02", 16, 25, True, False),
    ("nasdaq", NY, "2026-12-02", 16, 31, False, False),
    ("nasdaq", NY, "2027-06-02", 16, 25, True, False),
    ("nasdaq", NY, "2027-06-02", 16, 31, False, False),
    ("nasdaq", NY, "2027-06-02", 15, 59, True, True),
]


@pytest.mark.parametrize("market,tz,day,hh,mm,on,off", B2_CASES,
                         ids=[f"{c[0]}-{c[2]}-{c[3]:02d}{c[4]:02d}" for c in B2_CASES])
def test_bar_is_forming_flag_on_reads_bar_final_off_reads_the_bell(monkeypatch, market, tz,
                                                                   day, hh, mm, on, off):
    now = _at(tz, day, hh, mm)
    today = now.date()
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", True)
    assert scan._bar_is_forming(market, today, now) is on
    assert scan._bar_is_forming(market, today - dt.timedelta(days=1), now) is False
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", False)
    assert scan._bar_is_forming(market, today, now) is off
    assert scan._bar_is_forming(market, today - dt.timedelta(days=1), now) is False


@pytest.mark.parametrize("market,tz,day,hh,mm,ss,on", B2_EDGE_CASES,
                         ids=[f"{c[0]}-{c[2]}-{c[3]:02d}{c[4]:02d}{c[5]:02d}" for c in B2_EDGE_CASES])
def test_the_bar_final_minute_itself_is_final(monkeypatch, market, tz, day, hh, mm, ss, on):
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", True)
    now = _at(tz, day, hh, mm, ss)
    assert config.BAR_FINAL[market][1:] == ((16, 40) if market == "asx" else (16, 30))
    assert scan._bar_is_forming(market, now.date(), now) is on
    # the same instant handed in UTC reads the same
    assert scan._bar_is_forming(market, now.date(), now.astimezone(dt.timezone.utc)) is on


def test_bar_final_is_read_in_the_markets_own_zone_whatever_clock_is_passed(monkeypatch):
    """A UTC instant of 16:39 Sydney is still forming; the date compared is
    Sydney's (05:39 UTC is the same day there)."""
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", True)
    syd = _at(SYD, "2026-12-02", 16, 39)
    utc = syd.astimezone(dt.timezone.utc)
    assert scan._bar_is_forming("asx", syd.date(), utc) is True
    assert scan._bar_is_forming("asx", syd.date(), utc + dt.timedelta(minutes=2)) is False


def test_crypto_is_untouched_by_the_bar_final_flag(monkeypatch):
    now = dt.datetime(2026, 12, 2, 23, 59, tzinfo=dt.timezone.utc)
    for flag in (True, False):
        monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", flag)
        assert scan._bar_is_forming("crypto", now.date(), now) is True
        assert scan._bar_is_forming("crypto", now.date() - dt.timedelta(days=1), now) is False


def test_the_bot_fill_stamp_and_adv_follow_the_same_clock(monkeypatch):
    """vivek_run._trigger_bar_forming and _enrich_adv read scan._bar_is_forming,
    so a 16:05 Sydney fill sees today's 1D bar as forming only with the flag."""
    now = _at(SYD, "2026-12-02", 16, 5)
    idx = pd.date_range(end=pd.Timestamp("2026-12-02"), periods=25, freq="D")
    vol = [1000.0] * 24 + [1.0]                    # today's partial pre-auction volume
    df = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": vol},
                      index=idx)
    out = {}
    for flag in (True, False):
        monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", flag)
        rows = [{"symbol": "ABC"}]
        vr._enrich_adv(rows, {"T": df}, {"ABC": "T"}, "asx", now=now)
        out[flag] = (vr._trigger_bar_forming("asx", "1D", "2026-12-02", now), rows[0]["adv_usd"])
    assert out[True][0] is True and out[False][0] is False
    assert out[True][1] == pytest.approx(1000.0)            # the partial bar dropped
    assert out[False][1] < 1000.0                            # the old clock averaged it in


# ── B4: the holiday gate ──────────────────────────────────────────────────────

@pytest.mark.parametrize("market,tz,day", [
    ("asx", SYD, "2026-12-25"), ("asx", SYD, "2026-12-28"), ("asx", SYD, "2027-01-26"),
    ("nasdaq", NY, "2026-11-26"), ("nasdaq", NY, "2027-07-05"),
])
def test_market_open_is_shut_on_a_holiday_only_with_the_gate(monkeypatch, market, tz, day):
    assert day in config.MARKET_HOLIDAYS[market]
    now = _at(tz, day, 12, 0)
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    assert market_open(market, now) is False
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", False)
    assert market_open(market, now) is True                  # the old answer


def test_gate_leaves_ordinary_days_weekends_and_crypto_alone(monkeypatch):
    for flag in (True, False):
        monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", flag)
        assert market_open("asx", _at(SYD, "2026-12-24", 12, 0)) is True       # early close, not shut
        assert market_open("asx", _at(SYD, "2026-12-26", 12, 0)) is False      # Saturday
        assert market_open("nasdaq", _at(NY, "2026-11-27", 12, 0)) is True
        assert market_open("crypto", dt.datetime(2026, 12, 25, 12, tzinfo=dt.timezone.utc)) is True
        # the holiday is the MARKET's date: 25 Dec 10:30 Sydney is 24 Dec UTC
        assert market_open("asx", _at(SYD, "2026-12-25", 10, 30)) is (not flag)


def test_past_the_table_fails_open_with_one_warning(monkeypatch, caplog):
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    monkeypatch.setattr(market_open, "holiday_table_warned", set(), raising=False)
    past = _at(SYD, "2028-01-04", 12, 0)                     # a Tuesday past 2027-12-31
    with caplog.at_level(logging.WARNING, logger="scanner.vivek_journal"):
        assert market_open("asx", past) is True
        assert market_open("asx", past + dt.timedelta(hours=1)) is True
    warns = [r for r in caplog.records if "past the holiday table" in r.getMessage()]
    assert len(warns) == 1
    assert all(r.getMessage().isascii() for r in warns)


def test_time_stop_due_rolls_holidays_only_with_the_gate(monkeypatch):
    pos = {"market": "asx", "entry_date": "2026-11-26", "tp1_hit": False}   # day 29 = 25 Dec
    us = {"market": "nasdaq", "entry_date": "2026-10-28", "tp1_hit": False}  # day 29 = Thanksgiving
    cr = {"market": "crypto", "entry_date": "2026-11-26", "tp1_hit": False}
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    assert time_stop_due(pos, 28) == dt.date(2026, 12, 29)
    assert time_stop_due(us, 28) == dt.date(2026, 11, 27)
    assert time_stop_due(cr, 28) == dt.date(2026, 12, 25)
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", False)
    assert time_stop_due(pos, 28) == dt.date(2026, 12, 25)               # the old answer
    assert time_stop_due(us, 28) == dt.date(2026, 11, 26)
    assert time_stop_due(cr, 28) == dt.date(2026, 12, 25)
    # an explicit table is read whatever the flag (the decision pack's hook)
    assert time_stop_due(pos, 28, config.MARKET_HOLIDAYS) == dt.date(2026, 12, 29)


def test_bot_rules_publishes_the_table_only_with_the_gate(monkeypatch):
    from scanner import run
    monkeypatch.setattr(run, "_capacity", lambda *a, **k: None)
    monkeypatch.setattr(run, "_skips", lambda *a, **k: None)
    monkeypatch.setattr(run, "_evidence_by_market", lambda *a, **k: None)
    monkeypatch.setattr(run, "_entry_quality", lambda *a, **k: None)
    monkeypatch.setattr(run, "_book_counts", lambda *a, **k: {"open_total": 0, "closed_total": 0})
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", False)
    off = run.bot_rules_payload()
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    on = run.bot_rules_payload()
    assert "market_holidays" not in off
    assert on.pop("market_holidays") == config.MARKET_HOLIDAYS
    assert json.dumps(on, sort_keys=True, default=str) == json.dumps(off, sort_keys=True, default=str)


@pytest.mark.parametrize("flag,closes", [(True, False), (False, True)])
def test_run_market_on_christmas_time_stops_only_without_the_gate(tmp_path, monkeypatch,
                                                                  flag, closes):
    """Day 29 on an ASX holiday: the old engine booked the time stop at the
    stale close on a shut market; with the gate it waits for the session."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_HOLD_DAYS", 28)
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", flag)
    pos = _open_position("TSC", "asx")
    pos["entry_date"] = "2026-11-26"
    _write_market_book(tmp_path, "asx", open_=[pos])
    now = _at(SYD, "2026-12-25", 12, 0)
    idx = pd.date_range(end=pd.Timestamp(now.date()), periods=5, freq="D")
    df = pd.DataFrame({"Open": 104.0, "High": 104.0, "Low": 104.0, "Close": 104.0,
                       "Volume": 1e6}, index=idx)
    bk = vr.run_market("asx", [], {"TSC.AX": df}, [{"symbol": "TSC", "yf": "TSC.AX"}], now=now)
    closed = [t for t in bk["closed"] if t["symbol"] == "TSC"]
    assert bool(closed) is closes
    if closes:
        assert closed[0]["exit_reason"] == "time"
    saved = json.loads(_mfile(tmp_path, "asx").read_text(encoding="utf-8"))
    assert len(saved["closed"]) == (1 if closes else 0)
