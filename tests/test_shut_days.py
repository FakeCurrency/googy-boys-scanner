"""SHUT DAYS -- the bot books nothing on a day its exchange has no session
(owner, 2026-12-22: "stop the bot trading on days the market's shut").

Until this ruling the session gate knew weekends only. The scan clock is a
weekday schedule, so a scan still ran on an exchange holiday, Yahoo answered
with the last session's close, and the bot traded at it: on Thanksgiving,
Thu 26 Nov 2026, it opened four NASDAQ rows (GLBE, GRFS, HSTM, WFRD) and
time-stopped four more (DORM, IMCR, OCFC, TYRA) with the exchange shut.

What is pinned here:

  * scanner.time_stop.no_session is the ONE definition of a shut day: a
    weekend, or a full-day closure in config.MARKET_HOLIDAYS; crypto has none;
  * vivek_journal.market_open -- the gate every fill, stop, target, trail and
    time stop sits behind -- is False at every quarter hour of every listed
    closure, and is the ordinary session on the days either side;
  * a real run_market on a closure, at an hour inside the ordinary session:
    no fill, no stop, no target, no time stop, no day-14 or horizon stamp and
    no skip record, while the book is still priced, guarded and SAVED (the
    freshness alarms read its updated_at). The same run with the table
    emptied books every one of them, so the table is the only thing holding
    them; and the next session books them with the table in place;
  * an emergency hand close is the owner's act and still books on a closure;
    the slot it frees waits for the next session;
  * bot_rules.json publishes the table as it stands (journal.js rolls its
    time-stop countdown past the same days; tests/test_time_stop_cases.py and
    test/time_stop_cases.test.js hold the two to one case table);
  * the table's years are consecutive and each market's ends on its December
    closures: the clock-free half of the lapse guard (the dated half is the
    watchdog's `holiday_table` alarm, tests/test_watchdog.py).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config, time_stop
from scanner import run as scanner_run
from scanner import vivek_journal as vj
from scanner.broker import vivek_run as vr
from scanner.time_stop import no_session, time_stop_due
from tests.test_decision_pack import dp as decision_pack
from tests.test_vivek_run import _enable, _mfile, _open_position, _row, _write_market_book

pytestmark = pytest.mark.risk

STOCKS = ("asx", "nasdaq")


def _at(market: str, day: str, hh: int, mm: int) -> dt.datetime:
    y, m, d = (int(x) for x in day.split("-"))
    return dt.datetime(y, m, d, hh, mm, tzinfo=ZoneInfo(config.MARKETS[market].timezone))


def _closures():
    return [(m, day) for m in STOCKS for day in config.MARKET_HOLIDAYS[m]]


# -- the one definition --------------------------------------------------------------

def test_a_shut_day_is_a_weekend_or_a_listed_closure_and_crypto_has_none():
    for market, day in _closures():
        d = dt.date.fromisoformat(day)
        assert no_session(market, d), (market, day)
        assert not no_session("crypto", d), day
    for market in STOCKS:
        assert no_session(market, dt.date(2026, 12, 26)) and no_session(market, dt.date(2026, 12, 27))  # Sat, Sun
        assert not no_session(market, dt.date(2026, 12, 23))                # an ordinary Wednesday
        assert not no_session(market, dt.date(2026, 12, 24))                # Christmas Eve: a half day IS a session
    assert not no_session("crypto", dt.date(2026, 12, 26))
    # one market's closure is not the other's
    assert no_session("nasdaq", dt.date(2026, 11, 26)) and not no_session("asx", dt.date(2026, 11, 26))
    assert no_session("asx", dt.date(2026, 12, 28)) and not no_session("nasdaq", dt.date(2026, 12, 28))
    # a market with no table keeps the weekend rule and nothing else
    assert no_session("lse", dt.date(2026, 12, 26)) and not no_session("lse", dt.date(2026, 12, 25))
    assert no_session(None, dt.date(2026, 12, 27)) and not no_session(None, dt.date(2026, 12, 25))


def test_a_row_with_no_market_keeps_the_weekend_rule_only():
    """No market, no closure table to read: the day rolls a weekend and nothing
    else (today's callers always hand the market in)."""
    assert time_stop_due({"entry_date": "2026-11-26"}, 28) == dt.date(2026, 12, 25)      # Christmas, a Friday
    assert time_stop_due({"entry_date": "2026-11-27"}, 28) == dt.date(2026, 12, 28)      # Sat 26 -> Mon 28


def test_the_session_gate_and_the_time_stop_day_read_that_one_definition():
    """One predicate, two readers: were either to grow its own weekend or
    holiday test, the journal could count to a day the engine cannot act on.
    The source check below is a tripwire beside the behaviour tests (the
    quarter-hour sweep and the sessions either side), not a substitute."""
    assert vj.no_session is time_stop.no_session
    import inspect
    gate = inspect.getsource(vj.market_open)
    assert "no_session(market_key, now.date())" in gate
    assert "weekday()" not in gate and "MARKET_HOLIDAYS[" not in gate and "MARKET_HOLIDAYS.get" not in gate
    due = inspect.getsource(time_stop.time_stop_due) + inspect.getsource(time_stop._run_day)
    assert "no_session(market, day)" in due and "weekday()" not in due


@pytest.mark.parametrize("market,day", _closures(), ids=[f"{m} {d}" for m, d in _closures()])
def test_the_market_is_shut_at_every_quarter_hour_of_a_closure(market, day):
    for minute in range(0, 24 * 60, 15):
        now = _at(market, day, minute // 60, minute % 60)
        assert vj.market_open(market, now) is False, f"{market} reads open at {now.isoformat()}"
    assert vj.market_open("crypto", dt.datetime.fromisoformat(day + "T12:00:00+00:00")) is True


def test_the_sessions_either_side_of_a_closure_are_ordinary():
    # NASDAQ: Christmas Eve (a half day), Christmas Day, then Monday 28 Dec
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-24", 12, 0)) is True
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-25", 12, 0)) is False
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-28", 12, 0)) is True
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-28", 9, 0)) is False      # before the open, as ever
    # ASX: Christmas Eve, Christmas Day, Boxing Day (observed) on the Monday, then Tuesday
    assert vj.market_open("asx", _at("asx", "2026-12-24", 12, 0)) is True
    assert vj.market_open("asx", _at("asx", "2026-12-25", 12, 0)) is False
    assert vj.market_open("asx", _at("asx", "2026-12-28", 12, 0)) is False
    assert vj.market_open("asx", _at("asx", "2026-12-29", 12, 0)) is True
    # the date is the MARKET's: 2026-12-24 23:30 UTC is already Christmas morning in Sydney
    utc = dt.datetime(2026, 12, 24, 23, 30, tzinfo=dt.timezone.utc)
    assert vj.market_open("asx", utc.astimezone(ZoneInfo("Australia/Sydney"))) is False
    # ... and the other way round: Tue 29 Dec 10:30 Sydney is 23:30 UTC on Mon 28 Dec, the
    # listed Boxing Day, and Wed 27 Jan 10:30 is still Australia Day in UTC. Both are OPEN:
    # a gate that also asked the UTC date would cost the first 45 minutes of the session.
    for day, utc_day in (("2026-12-29", "2026-12-28"), ("2027-01-27", "2027-01-26")):
        now = _at("asx", day, 10, 30)
        assert now.astimezone(dt.timezone.utc).date().isoformat() == utc_day
        assert utc_day in config.MARKET_HOLIDAYS["asx"] and day not in config.MARKET_HOLIDAYS["asx"]
        assert vj.market_open("asx", now) is True, day
    # New York's session never straddles a UTC date (09:45-16:15 is 13:45-21:15 UTC at the latest)
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-25", 19, 30)) is False


def test_shut_all_day_names_the_closure_only_while_it_holds_the_market_shut(monkeypatch, freeze_now):
    """vivek_run.shut_all_day -- what run_market's log line and the scan's
    printed bot line say on a closure (tests/test_run_bot_failure.py pins the
    print). The closure's name at any hour of the day; None on any other day,
    for the other market, for crypto, and with the session gate switched off
    (nothing is held back then, so nothing may claim to be)."""
    for market, day in _closures():
        name = config.MARKET_HOLIDAYS[market][day].split(" (")[0]
        assert vr.shut_all_day(market, _at(market, day, 12, 0)) == name
        assert vr.shut_all_day(market, _at(market, day, 0, 5)) == name
        assert vr.shut_all_day(market, _at(market, day, 23, 55)) == name
    assert vr.shut_all_day("nasdaq", _at("nasdaq", "2026-12-24", 12, 0)) is None     # the session before
    assert vr.shut_all_day("nasdaq", _at("nasdaq", "2026-12-26", 12, 0)) is None     # a weekend is not a closure
    assert vr.shut_all_day("nasdaq", _at("nasdaq", "2026-12-28", 12, 0)) is None     # ... nor is the ASX's Monday
    assert vr.shut_all_day("asx", _at("asx", "2026-11-26", 12, 0)) is None           # ... nor NASDAQ's Thursday
    assert vr.shut_all_day("crypto", dt.datetime(2026, 12, 25, 12, 0, tzinfo=dt.timezone.utc)) is None
    # the short name: the table's "(observed; ...)" note never reaches a sentence
    assert config.MARKET_HOLIDAYS["asx"]["2026-12-28"].startswith("Boxing Day (observed")
    assert vr.shut_all_day("asx", _at("asx", "2026-12-28", 12, 0)) == "Boxing Day"
    # the date is the market's own: 23:30 UTC on Christmas Eve is Christmas morning in Sydney
    utc = dt.datetime(2026, 12, 24, 23, 30, tzinfo=dt.timezone.utc)
    assert vr.shut_all_day("asx", utc.astimezone(ZoneInfo("Australia/Sydney"))) == "Christmas Day"
    assert vr.shut_all_day("nasdaq", utc.astimezone(ZoneInfo("America/New_York"))) is None
    # with no clock handed in it reads the market's own DATE. The clock is PINNED (this line
    # once read the real one and would have gone red on 18 Jun and 5 Jul 2027): Fri 21:00 in
    # New York is already Saturday in UTC and in Sydney
    freeze_now(vr, _at("nasdaq", "2027-06-18", 21, 0))
    assert vr.shut_all_day("nasdaq") == "Juneteenth"
    assert vr.shut_all_day("asx") is None and vr.shut_all_day("crypto") is None
    freeze_now(vr, _at("nasdaq", "2027-06-17", 12, 0))
    assert vr.shut_all_day("nasdaq") is None
    # the DATE being listed is what shuts the market, as in the gate: a closure
    # listed with an empty name, or none, is still said, never silently booked-nothing
    for blank in ("", None):
        monkeypatch.setitem(config.MARKET_HOLIDAYS["nasdaq"], "2026-12-25", blank)
        assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-25", 12, 0)) is False
        assert vr.shut_all_day("nasdaq", _at("nasdaq", "2026-12-25", 12, 0)) == "exchange closure"
    monkeypatch.setattr(config, "VIVEK_JOURNAL_MARKET_HOURS", False)
    assert vr.shut_all_day("nasdaq", _at("nasdaq", "2026-12-25", 12, 0)) is None


def test_the_session_switch_still_switches_the_whole_gate_off(monkeypatch):
    """VIVEK_JOURNAL_MARKET_HOURS False has always meant "no session gate at
    all" (weekends included). The shut-day rule lives inside that gate, not
    beside it."""
    monkeypatch.setattr(config, "VIVEK_JOURNAL_MARKET_HOURS", False)
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-25", 12, 0)) is True
    assert vj.market_open("nasdaq", _at("nasdaq", "2026-12-26", 12, 0)) is True


# -- the engine ------------------------------------------------------------------------

PRICES = {"STOPME": 95.0,     # through the 96 stop
          "TPME": 107.0,      # past TP1 at 106
          "OLDROW": 104.0,    # +1R, nowhere near a stop or a target: only the time stop can close it
          "NEWCO": 101.0}     # an armed A+ break the bot takes at this price


def _frame(day: dt.date, close: float) -> pd.DataFrame:
    idx = pd.date_range(end=pd.Timestamp(day), periods=5, freq="D")
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": 1e6}, index=idx)


def _book_rows(market: str, shut: str):
    """Three held rows, each with one rule waiting on it at PRICES."""
    day = dt.date.fromisoformat(shut)
    rows = []
    for sym, entered in (("STOPME", day - dt.timedelta(days=5)),
                         ("TPME", day - dt.timedelta(days=5)),
                         ("OLDROW", day - dt.timedelta(days=config.VIVEK_BOT_MAX_HOLD_DAYS + 1))):
        pos = _open_position(sym, market)
        pos["entry_date"] = entered.isoformat()
        pos["last_mark"] = 100.0                       # the mark it carried in (its entry)
        rows.append(pos)
    return rows


def _run(market, tmp_path, monkeypatch, now, seed=True):
    """One real run_market at `now` over the three held rows and one new
    candidate. Returns (combined book, this market's saved file)."""
    monkeypatch.setattr(vr, "_earnings_within", lambda *a, **k: False)   # NASDAQ's lookup is a network call
    if seed:
        _write_market_book(tmp_path, market, open_=_book_rows(market, now.strftime("%Y-%m-%d")))
    suffix = config.MARKETS[market].suffix
    uni = [{"symbol": s, "yf": s + suffix} for s in PRICES]
    frames = {s + suffix: _frame(now.date(), px) for s, px in PRICES.items()}
    bk = vr.run_market(market, [_row(symbol="NEWCO")], frames, uni, now=now)
    return bk, json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))


def _by_symbol(rows):
    return {r["symbol"]: r for r in rows}


# (market, a full-day closure, the next session) -- each closure is an ordinary
# session on the OTHER market, so neither table can stand in for the other.
SHUT = [("nasdaq", "2026-11-26", "2026-11-27"),     # Thanksgiving, the day the book really traded on
        ("nasdaq", "2026-12-25", "2026-12-28"),
        ("asx", "2026-12-28", "2026-12-29"),        # Boxing Day (observed) on a Monday
        ("asx", "2027-01-26", "2027-01-27")]
SHUT_IDS = [f"{m} {d}" for m, d, _ in SHUT]


@pytest.mark.parametrize("market,shut,_next", SHUT, ids=SHUT_IDS)
def test_a_run_on_a_shut_day_books_nothing_but_still_prices_and_saves(market, shut, _next, tmp_path,
                                                                     monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(vr, "LAST_SKIPS", {})
    now = _at(market, shut, 12, 0)                     # midday: inside the ordinary session window
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        bk, saved = _run(market, tmp_path, monkeypatch, now)

    assert bk["closed"] == [] and saved["closed"] == [], "a stop or a time stop was booked on a shut market"
    held = _by_symbol(saved["open"])
    assert sorted(held) == ["OLDROW", "STOPME", "TPME"], "a position was opened on a shut market"
    for sym, pos in held.items():
        assert pos["status"] == "open" and "exit_reason" not in pos and not pos.get("exits"), sym
        assert not pos.get("tp1_hit") and not pos.get("booked_pct"), f"{sym}: a target was booked on a shut market"
        assert pos["stop"] == 96.0, f"{sym}: the stop moved on a shut market"
        assert "d14" not in pos and "horizon" not in pos, f"{sym}: a report stamp was written out of session"
        # ... while the book is still PRICED: the mark, the guard's day reference and the open R
        assert pos["last_mark"] == PRICES[sym], sym
        assert pos["day_marks"] == {shut: 100.0}, sym
        assert pos["unreal_r"] == pytest.approx((PRICES[sym] - 100.0) / 4.0, abs=0.02), sym
    # ... GUARDED and SAVED (the watchdog and /api/health read updated_at)
    assert saved["guard"][market]["breached"] is False
    assert saved["updated_at"] and saved["market"] == market
    # nothing is recorded as "not taken": no decision was acted on
    assert market not in vr.LAST_SKIPS
    name = config.MARKET_HOLIDAYS[market][shut].split(" (")[0]
    said = [r.getMessage() for r in caplog.records if "shut all day" in r.getMessage()]
    assert len(said) == 1 and f"shut all day ({name}) - " in said[0] and shut in said[0] and said[0].isascii()


@pytest.mark.parametrize("market,shut,_next", SHUT, ids=SHUT_IDS)
def test_the_table_is_the_only_thing_holding_those_trades_back(market, shut, _next, tmp_path, monkeypatch):
    """The control: the SAME run at the SAME instant with the closure table
    emptied books all four. So the rows above were tradeable, and nothing but
    the shut-day rule kept them off the book."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "MARKET_HOLIDAYS", {})
    bk, saved = _run(market, tmp_path, monkeypatch, _at(market, shut, 12, 0))
    closed, held = _by_symbol(saved["closed"]), _by_symbol(saved["open"])
    assert closed["STOPME"]["exit_reason"] == "stop" and closed["STOPME"]["exit_date"] == shut
    assert closed["OLDROW"]["exit_reason"] == "time" and closed["OLDROW"]["exit_date"] == shut
    assert held["TPME"]["tp1_hit"] is True and held["TPME"]["booked_pct"] > 0
    assert held["NEWCO"]["entry_date"] == shut and held["NEWCO"]["entry"] == PRICES["NEWCO"]


@pytest.mark.parametrize("market,shut,nxt", SHUT, ids=SHUT_IDS)
def test_the_next_session_books_what_the_shut_day_held(market, shut, nxt, tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(vr, "LAST_SKIPS", {})
    _run(market, tmp_path, monkeypatch, _at(market, shut, 12, 0))                    # the shut day: nothing
    bk, saved = _run(market, tmp_path, monkeypatch, _at(market, nxt, 12, 0), seed=False)
    closed, held = _by_symbol(saved["closed"]), _by_symbol(saved["open"])
    assert sorted(closed) == ["OLDROW", "STOPME"] and sorted(held) == ["NEWCO", "TPME"]
    assert closed["STOPME"]["exit_reason"] == "stop" and closed["STOPME"]["exit_date"] == nxt
    assert closed["OLDROW"]["exit_reason"] == "time" and closed["OLDROW"]["exit_date"] == nxt
    held_days = (dt.date.fromisoformat(nxt) - dt.date.fromisoformat(shut)).days + config.VIVEK_BOT_MAX_HOLD_DAYS + 1
    assert closed["OLDROW"]["hold_days"] == held_days
    assert held["TPME"]["tp1_hit"] is True
    assert held["NEWCO"]["entry_date"] == nxt
    assert market in vr.LAST_SKIPS                    # an in-session run records its decisions again
    # the journal's day for OLDROW was the day the engine closed it on
    assert time_stop_due({"market": market, "entry_date": closed["OLDROW"]["entry_date"]},
                         config.VIVEK_BOT_MAX_HOLD_DAYS).isoformat() == nxt


def test_a_dry_run_on_a_shut_day_says_closed_session(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path, dry_run=True)
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        _write_market_book(tmp_path, "nasdaq", open_=_book_rows("nasdaq", "2026-12-25"))
        monkeypatch.setattr(vr, "_earnings_within", lambda *a, **k: False)
        uni = [{"symbol": s, "yf": s} for s in PRICES]
        vr.run_market("nasdaq", [_row(symbol="NEWCO")],
                      {s: _frame(dt.date(2026, 12, 25), px) for s, px in PRICES.items()}, uni,
                      now=_at("nasdaq", "2026-12-25", 12, 0))
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "closed-session | would add 0, close 0" in text


def _said_shut(caplog):
    return [r.getMessage() for r in caplog.records if "shut all day" in r.getMessage()]


def test_an_ordinary_closed_session_is_not_called_a_closure(tmp_path, monkeypatch, caplog):
    """The log line is for a listed closure only: a weekend run and an
    after-hours run book nothing either, and say nothing about a shut day."""
    _enable(monkeypatch, tmp_path)
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        _run("nasdaq", tmp_path, monkeypatch, _at("nasdaq", "2026-12-26", 12, 0))     # a Saturday
        _run("nasdaq", tmp_path, monkeypatch, _at("nasdaq", "2026-12-23", 20, 0))     # after the close
    assert _said_shut(caplog) == []


def test_with_the_session_switch_off_nothing_claims_the_bot_stood_down(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_JOURNAL_MARKET_HOURS", False)
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        _bk, saved = _run("nasdaq", tmp_path, monkeypatch, _at("nasdaq", "2026-12-25", 12, 0))
    assert [r["symbol"] for r in saved["closed"]]            # it traded (the switch is the owner's)
    assert _said_shut(caplog) == []


def test_the_shut_day_log_line_reads_the_markets_own_date(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        # 10:30 Sydney on Christmas Day is 23:30 UTC on Christmas Eve
        _run("asx", tmp_path, monkeypatch, _at("asx", "2026-12-25", 10, 30))
    said = _said_shut(caplog)
    assert len(said) == 1 and "Christmas Day" in said[0] and "2026-12-25" in said[0]
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        # 10:05 Sydney on Tue 29 Dec (before the open) is still Mon 28 Dec, Boxing Day (observed), in UTC
        _run("asx", tmp_path, monkeypatch, _at("asx", "2026-12-29", 10, 5))
    assert _said_shut(caplog) == []


def test_an_emergency_hand_close_still_books_on_a_shut_day(tmp_path, monkeypatch, freeze_now):
    """The gate holds the RULES back, never the owner: an emergency close is
    his act and books on a closure like on any other day (the book dates it on
    the market's own calendar, so the decision pack lists it as a hand close,
    not a fault). The slot it frees is not filled until the next session."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(vr, "_earnings_within", lambda *a, **k: False)
    held = dict(_open_position("AAA", "nasdaq"), entry_date="2026-12-10")
    _write_market_book(tmp_path, "nasdaq", open_=[held])
    xmas = _at("nasdaq", "2026-12-25", 12, 0)
    assert not vj.market_open("nasdaq", xmas)                       # the gate is shut...
    freeze_now(vr, xmas)
    row = vr.close_bot_position("AAA", "nasdaq", 101.0)             # ...and the hand close books anyway
    assert (row["status"], row["exit_date"], row["exit_reason"]) == ("closed", "2026-12-25", "manual")
    assert row["exits"][-1] == {"reason": "manual", "price": 101.0, "pct": 1.0, "date": "2026-12-25"}
    book = json.loads(_mfile(tmp_path, "nasdaq").read_text(encoding="utf-8"))
    assert book["open"] == [] and [r["symbol"] for r in book["closed"]] == ["AAA"]
    assert decision_pack.shut_day_bookings(book["closed"]) == {
        ("nasdaq", "2026-12-25"): {"opened": [], "exits": ["AAA manual"], "fault": False}}
    uni = [{"symbol": "BBB", "yf": "BBB"}]
    after = vr.run_market("nasdaq", [_row("BBB")], {"BBB": _frame(dt.date(2026, 12, 24), 101.0)}, uni, now=xmas)
    assert after["open"] == []                                      # the freed slot waits for a session
    monday = _at("nasdaq", "2026-12-28", 12, 0)
    opened = vr.run_market("nasdaq", [_row("BBB")], {"BBB": _frame(monday.date(), 101.0)}, uni, now=monday)
    assert [r["symbol"] for r in opened["open"]] == ["BBB"]


# -- what the browser is handed --------------------------------------------------------

def test_bot_rules_publishes_the_closure_table_as_it_stands():
    rules = scanner_run.bot_rules_payload()
    assert rules["market_holidays"] == config.MARKET_HOLIDAYS
    assert rules["market_holidays"] is not config.MARKET_HOLIDAYS
    assert all(rules["market_holidays"][m] is not config.MARKET_HOLIDAYS[m] for m in config.MARKET_HOLIDAYS), \
        "the payload must not hand out config's own dicts"
    json.dumps(rules["market_holidays"])               # plain JSON: {market: {ISO day: name}}


def test_the_capacity_line_counts_a_time_stop_on_its_first_session(tmp_path, monkeypatch):
    """bot_rules.json capacity.time_stops_due is time_stop_due's day (read
    through next_slot_day, which only moves a day that has already gone by),
    so a row whose day 29 is Christmas Day is listed under Monday 28 Dec, the
    day the engine will act -- the deck and the digest print that list."""
    monkeypatch.setattr(vr, "BOOK_DIR", tmp_path)
    pos = _open_position("OLDROW", "nasdaq")
    pos["entry_date"] = "2026-11-26"
    _write_market_book(tmp_path, "nasdaq", open_=[pos])
    cap = scanner_run._capacity(today=dt.date(2026, 12, 22))
    assert cap["time_stops_due"] == [["2026-12-28", 1]]


def test_a_time_stop_missed_before_a_closure_waits_for_the_next_session(tmp_path, monkeypatch):
    """A row past its day and still open (no scan ran that day, or it had no
    price) is listed on the next day the engine can close it
    (time_stop.next_slot_day). Asked on Christmas Day or the weekend after it,
    that is Monday 28 Dec on NASDAQ and Tuesday 29 Dec on the ASX, where
    Boxing Day is observed on the Monday -- never the shut day itself."""
    late = {"entry_date": "2026-11-25"}                 # day 29 is Thu 24 Dec, a session
    for today in (dt.date(2026, 12, 25), dt.date(2026, 12, 26), dt.date(2026, 12, 27)):
        assert time_stop.next_slot_day(dict(late, market="nasdaq"), 28, today) == dt.date(2026, 12, 28)
        assert time_stop.next_slot_day(dict(late, market="asx"), 28, today) == dt.date(2026, 12, 29)
        assert time_stop.next_slot_day(dict(late, market="crypto"), 28, today) == today
    # a day still ahead is never moved
    assert time_stop.next_slot_day(dict(late, market="asx"), 28, dt.date(2026, 12, 22)) == dt.date(2026, 12, 24)
    # and the capacity line, which the deck and the digest print, names the same day
    monkeypatch.setattr(vr, "BOOK_DIR", tmp_path)
    pos = _open_position("LATEROW", "asx")
    pos["entry_date"] = "2026-11-25"
    _write_market_book(tmp_path, "asx", open_=[pos])
    assert scanner_run._capacity(today=dt.date(2026, 12, 25))["time_stops_due"] == [["2026-12-29", 1]]


# -- the table must not lapse quietly ----------------------------------------------------

def test_each_markets_listed_years_are_consecutive_and_end_in_december():
    """A closure table that has run out is silent: past its last year every
    weekday reads as a session and the bot trades Christmas again. No clock
    here (a date bomb helps nobody): the table simply has to list, for each
    market, a closure in every year it covers through its LAST, and those
    years have to be consecutive -- so extending it is one obvious edit, and a
    year dropped from the middle cannot hide. The dated alarm is the
    watchdog's (`holiday_table`, config
    WATCHDOG_HOLIDAY_TABLE_MIN_DAYS ahead; tests/test_watchdog.py)."""
    for market in STOCKS:
        years = sorted({int(day[:4]) for day in config.MARKET_HOLIDAYS[market]})
        assert years == list(range(years[0], years[-1] + 1)), (market, years)
        last = max(config.MARKET_HOLIDAYS[market])
        assert last[5:7] == "12", f"{market}: the table stops at {last}, before that year's Christmas closures"


# ── the stale probe stays quiet on a day nobody can act (owner, 2026-12-22) ──

@pytest.mark.parametrize("market,shut,nxt", SHUT, ids=SHUT_IDS)
def test_the_stale_probe_is_not_run_on_a_shut_day_and_runs_on_the_next_session(market, shut, nxt, tmp_path,
                                                                                monkeypatch):
    _enable(monkeypatch, tmp_path)
    probed = []
    monkeypatch.setattr(vr, "_stale_probe", lambda *a, **k: probed.append(a[2]) or [])
    _run(market, tmp_path, monkeypatch, _at(market, shut, 12, 0))
    assert probed == [], "a closure day pinged the stale probe"
    _run(market, tmp_path, monkeypatch, _at(market, nxt, 12, 0), seed=False)
    assert probed == [nxt]


def test_the_stale_probe_still_runs_at_the_closing_scan_outside_the_bots_window(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    probed = []
    monkeypatch.setattr(vr, "_stale_probe", lambda *a, **k: probed.append(a[2]) or [])
    _run("asx", tmp_path, monkeypatch, _at("asx", "2026-12-29", 16, 50))     # after the 16:45 window
    assert probed == ["2026-12-29"]


# ── no bar for the day = a shut market (owner, 2026-12-22, after the count) ──

def test_no_bar_today_reads_the_frames_and_only_for_a_stock_market(monkeypatch):
    day = dt.date(2026, 12, 29)
    old, new = _frame(dt.date(2026, 12, 24), 10.0), _frame(day, 10.0)
    assert vr.no_bar_today("asx", {"A": old, "B": old}, day) is True
    assert vr.no_bar_today("asx", {"A": old, "B": new}, day) is False, "one name with the bar is a session"
    assert vr.no_bar_today("asx", {}, day) is False and vr.no_bar_today("asx", {"A": None}, day) is False
    assert vr.no_bar_today("crypto", {"A": old}, day) is False
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    assert vr.no_bar_today("asx", {"A": old}, day) is False


@pytest.mark.parametrize("market,day", [("asx", "2026-12-29"), ("nasdaq", "2026-12-28")])
def test_a_session_with_no_bar_for_the_day_books_nothing_and_the_next_run_does(market, day, tmp_path,
                                                                                monkeypatch, caplog):
    """An unlisted one-off closure: the calendar says session, the feed has no
    bar for the day. The run behaves as on a listed closure."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(vr, "_earnings_within", lambda *a, **k: False)
    now = _at(market, day, 12, 0)
    _write_market_book(tmp_path, market, open_=_book_rows(market, day))
    before = json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))
    suffix = config.MARKETS[market].suffix
    uni = [{"symbol": s, "yf": s + suffix} for s in PRICES]
    stale = {s + suffix: _frame(now.date() - dt.timedelta(days=1), px) for s, px in PRICES.items()}
    with caplog.at_level("WARNING", logger="vivek_run"):
        vr.run_market(market, [_row(symbol="NEWCO")], stale, uni, now=now)
    after = json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))
    assert len(after["open"]) == len(before["open"]) and len(after["closed"]) == len(before["closed"])
    assert any("no price bar dated " + day in m for m in caplog.messages)
    bk, saved = _run(market, tmp_path, monkeypatch, now, seed=False)          # the same run with today's bars
    assert (len(saved["open"]), len(saved["closed"])) != (len(before["open"]), len(before["closed"]))
