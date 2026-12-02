"""The exchange early-close calendar (owner ruling, 2026-12-02).

config.MARKET_EARLY_CLOSES + BAR_FINAL_BUFFER_MIN, read through the one
stdlib helper scanner.market_calendar (session_close / bar_final), and its two
readers: scan._bar_is_forming (under VIVEK_FORMING_UNTIL_BAR_FINAL) and
vivek_journal.market_open (under VIVEK_BOT_HOLIDAY_GATE). Flag off = the old
answers. Dates: 24, 25, 28 and 31 Dec 2026 on both stock markets.
"""
from __future__ import annotations

import ast
import datetime as dt
import pathlib
import sys
from zoneinfo import ZoneInfo

import pytest

from scanner import config, market_calendar as mc, scan
from scanner.vivek_journal import market_open

SYD, NY = ZoneInfo("Australia/Sydney"), ZoneInfo("America/New_York")
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _at(tz, iso_day, hh, mm, ss=0):
    d = dt.date.fromisoformat(iso_day)
    return dt.datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=tz)


# ── the tables ───────────────────────────────────────────────────────────────

def test_early_close_table_is_the_owner_ruling():
    assert config.MARKET_EARLY_CLOSES == {
        "asx": {"2026-12-24": "14:10", "2026-12-31": "14:10",
                "2027-12-24": "14:10", "2027-12-31": "14:10"},
        "nasdaq": {"2026-11-27": "13:00", "2026-12-24": "13:00",
                   "2027-11-26": "13:00"},
    }
    assert config.BAR_FINAL_BUFFER_MIN == {"asx": {"normal": 40, "early": 30},
                                           "nasdaq": {"normal": 30, "early": 30}}


def test_no_early_close_is_a_weekend_or_a_full_holiday():
    for m, days in config.MARKET_EARLY_CLOSES.items():
        for d in days:
            assert dt.date.fromisoformat(d).weekday() < 5, (m, d)
            assert d not in config.MARKET_HOLIDAYS[m], (m, d)
    # US 31 Dec is a NORMAL session; Fri 24 Dec 2027 is a full US holiday.
    assert "2026-12-31" not in config.MARKET_EARLY_CLOSES["nasdaq"]
    assert "2027-12-24" in config.MARKET_HOLIDAYS["nasdaq"]


@pytest.mark.parametrize("market,day", [("asx", "2026-12-02"), ("asx", "2027-06-02"),
                                        ("nasdaq", "2026-12-02"), ("nasdaq", "2027-06-02")])
def test_bar_final_table_equals_the_helper_on_a_normal_day(market, day):
    """BAR_FINAL stays the normal-day table and is DERIVED-equal to close + buffer."""
    assert mc.bar_final(market, day) == config.BAR_FINAL[market][1:]
    s = config.VIVEK_JOURNAL_SESSION[market]
    assert mc.session_close(market, day) == (s[2], s[3])


# ── session close + bar final on the four December dates ─────────────────────

CAL = [
    # market, day, session_close, bar_final
    ("asx", "2026-12-24", (14, 10), (14, 40)),
    ("asx", "2026-12-25", None, None),
    ("asx", "2026-12-28", None, None),
    ("asx", "2026-12-31", (14, 10), (14, 40)),
    ("nasdaq", "2026-12-24", (13, 0), (13, 30)),
    ("nasdaq", "2026-12-25", None, None),
    ("nasdaq", "2026-12-28", (16, 0), (16, 30)),
    ("nasdaq", "2026-12-31", (16, 0), (16, 30)),
    ("nasdaq", "2026-11-27", (13, 0), (13, 30)),
    ("nasdaq", "2026-11-26", None, None),
    ("asx", "2026-12-26", None, None),                 # Saturday
]


@pytest.mark.parametrize("market,day,close,final", CAL, ids=[f"{c[0]}-{c[1]}" for c in CAL])
def test_session_close_and_bar_final(market, day, close, final):
    assert mc.session_close(market, day) == close
    assert mc.bar_final(market, day) == final
    assert mc.session_close(market, dt.date.fromisoformat(day)) == close


def test_crypto_has_no_session():
    assert mc.session_close("crypto", "2026-12-24") is None
    assert mc.bar_final("crypto", "2026-12-24") is None


def test_helper_is_stdlib_only():
    """A bare-Python job may import it: only stdlib + scanner.config."""
    tree = ast.parse((ROOT / "scanner" / "market_calendar.py").read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            mods.add((node.module or "").split(".")[0])
    third = {m for m in mods if m not in sys.stdlib_module_names and m != "__future__"}
    assert third <= {"scanner"}, third


# ── _bar_is_forming at the boundary seconds ──────────────────────────────────

FORMING = [
    ("asx", SYD, "2026-12-24", 14, 39, 59, True),
    ("asx", SYD, "2026-12-24", 14, 40, 0, False),
    ("asx", SYD, "2026-12-31", 14, 39, 59, True),
    ("asx", SYD, "2026-12-31", 14, 40, 0, False),
    ("nasdaq", NY, "2026-12-24", 13, 29, 59, True),
    ("nasdaq", NY, "2026-12-24", 13, 30, 0, False),
    ("nasdaq", NY, "2026-12-31", 16, 29, 59, True),
    ("nasdaq", NY, "2026-12-31", 16, 30, 0, False),
    ("nasdaq", NY, "2026-12-28", 16, 29, 59, True),
    ("nasdaq", NY, "2026-12-28", 16, 30, 0, False),
    # A closed day (holiday / weekend) whose frame carries a stray bar dated
    # that same day: bar_final() is None there, so the normal table answers
    # (and nothing raises).
    ("asx", SYD, "2026-12-25", 12, 0, 0, True),
    ("asx", SYD, "2026-12-25", 16, 39, 59, True),
    ("asx", SYD, "2026-12-25", 16, 40, 0, False),
    ("asx", SYD, "2026-12-28", 16, 39, 59, True),
    ("asx", SYD, "2026-12-28", 16, 40, 0, False),
    ("asx", SYD, "2026-12-26", 16, 39, 59, True),     # a Saturday
    ("asx", SYD, "2026-12-26", 16, 40, 0, False),
    ("nasdaq", NY, "2026-12-25", 16, 29, 59, True),
    ("nasdaq", NY, "2026-12-25", 16, 30, 0, False),
    ("nasdaq", NY, "2026-12-26", 16, 29, 59, True),   # a Saturday
    ("nasdaq", NY, "2026-12-26", 16, 30, 0, False),
]


def test_closed_days_really_have_no_bar_final():
    """The closed-day FORMING cases above exercise the fallback only while
    bar_final() is None on them."""
    for market, day in (("asx", "2026-12-25"), ("asx", "2026-12-28"),
                        ("asx", "2026-12-26"), ("nasdaq", "2026-12-25"),
                        ("nasdaq", "2026-12-26")):
        assert mc.bar_final(market, dt.date.fromisoformat(day)) is None


@pytest.mark.parametrize("market,tz,day,hh,mm,ss,want", FORMING,
                         ids=[f"{c[0]}-{c[2]}-{c[3]:02d}{c[4]:02d}{c[5]:02d}" for c in FORMING])
def test_bar_is_forming_reads_the_days_own_bar_final(monkeypatch, market, tz, day,
                                                    hh, mm, ss, want):
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", True)
    now = _at(tz, day, hh, mm, ss)
    assert scan._bar_is_forming(market, now.date(), now) is want
    # and from a UTC clock (the runner's)
    assert scan._bar_is_forming(market, now.date(), now.astimezone(dt.timezone.utc)) is want


def test_bar_is_forming_flag_off_keeps_the_bell(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", False)
    now = _at(SYD, "2026-12-24", 15, 0)             # past the early bar-final, before 16:00
    assert scan._bar_is_forming("asx", now.date(), now) is True
    now = _at(NY, "2026-12-24", 15, 0)
    assert scan._bar_is_forming("nasdaq", now.date(), now) is True
    monkeypatch.setattr(config, "VIVEK_FORMING_UNTIL_BAR_FINAL", True)
    assert scan._bar_is_forming("nasdaq", now.date(), now) is False


# ── market_open on an early-close day ────────────────────────────────────────

@pytest.mark.parametrize("market,tz,day,hh,mm,on,off", [
    ("asx", SYD, "2026-12-24", 14, 20, True, True),
    ("asx", SYD, "2026-12-24", 14, 25, True, True),     # 14:10 + 15-min feed delay
    ("asx", SYD, "2026-12-24", 14, 26, False, True),
    ("asx", SYD, "2026-12-24", 14, 30, False, True),
    ("asx", SYD, "2026-12-31", 14, 30, False, True),
    ("asx", SYD, "2026-12-30", 14, 30, True, True),     # a normal day
    ("nasdaq", NY, "2026-12-24", 13, 10, True, True),
    ("nasdaq", NY, "2026-12-24", 13, 20, False, True),
    ("nasdaq", NY, "2026-11-27", 13, 20, False, True),
    ("nasdaq", NY, "2026-12-31", 16, 10, True, True),   # US 31 Dec is a normal day
    ("nasdaq", NY, "2026-12-28", 16, 10, True, True),
    ("asx", SYD, "2026-12-28", 12, 0, False, True),     # Boxing Day observed
])
def test_market_open_ends_at_the_early_close(monkeypatch, market, tz, day, hh, mm, on, off):
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", True)
    assert market_open(market, _at(tz, day, hh, mm)) is on
    monkeypatch.setattr(config, "VIVEK_BOT_HOLIDAY_GATE", False)
    assert market_open(market, _at(tz, day, hh, mm)) is off
