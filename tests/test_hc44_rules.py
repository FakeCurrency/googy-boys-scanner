"""Cycle hc4-4 (owner, 2026-12-24: "Yes on all", then "Start hc4-4 when built").

What changed for NEW entries, and one rule for every open row, each held to
the shipped code through a real ``run_market``:

  12a  a stock buy found after the bell is not booked at the close: the intent
       is kept on the market's book and filled at the next session's open
  12b  ASX confluence alerts wait for the final bar
  13   a buy needs the share's own price bar for the day
  14   so does a sale (every open row), with one way out after two full
       sessions without a trade
  15   a reclaim's R:R is measured again at the fill, like a break's
  8    SPYX and QQQX leave the crypto universe

The name rules (items 3 to 6) are held name by name in
tests/test_product_rule_universe.py. No date here is read off the clock.
"""
from __future__ import annotations

import datetime as dt
import json

import pandas as pd
import pytest

from scanner import config, confluence_alert as ca, universe
from scanner.broker import vivek_bot as vb
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import _aest, _enable, _held, _mfile, _plan, _row, _write_market_book

pytestmark = pytest.mark.risk

UNI = [{"symbol": "BHP", "yf": "BHP.AX"}, {"symbol": "RIO", "yf": "RIO.AX"},
       {"symbol": "OLD", "yf": "OLD.AX"}]
# Tue 2 Jan 2024 is day one; Wed 3 and Thu 4 Jan follow it. {date: (open, close)}
DAY1 = {"2023-12-27": (100.0, 100.0), "2023-12-28": (100.0, 100.0),
        "2023-12-29": (100.0, 100.0), "2024-01-01": (100.0, 100.0),
        "2024-01-02": (100.4, 101.0)}
BELL = _aest(2024, 1, 2, 16, 10)          # after the 16:00 bell, inside the bot's 16:15 window
NEXT = _aest(2024, 1, 3, 11, 0)           # the next session, open


def _bars(rows: dict, volume=1e6) -> pd.DataFrame:
    """A daily frame from {iso_date: (open, close)}; `volume` one number or
    {iso_date: volume} (a date it does not name trades 1e6)."""
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in rows])
    o = [float(v[0]) for v in rows.values()]
    c = [float(v[1]) for v in rows.values()]
    vol = [float(volume.get(d, 1e6)) if isinstance(volume, dict) else float(volume) for d in rows]
    return pd.DataFrame({"Open": o, "High": [max(a, b) for a, b in zip(o, c)],
                         "Low": [min(a, b) for a, b in zip(o, c)],
                         "Close": c, "Volume": vol}, index=idx)


def _day2(open_, close=None):
    return _bars({**DAY1, "2024-01-03": (open_, open_ if close is None else close)})


def _scan_row(symbol="BHP", **kw):
    return _row(symbol=symbol, plans={"1D": _plan(level=99.5, sma_window=200)}, **kw)


def _saved(tmp_path, market="asx"):
    return json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))


def _record(tmp_path, monkeypatch, **row):
    """Day one, after the bell: the run that records BHP's intent."""
    _enable(monkeypatch, tmp_path)
    return vr.run_market("asx", [_scan_row(**row)], {"BHP.AX": _bars(DAY1)}, UNI, now=BELL)


def _done(tmp_path):
    return [(d["symbol"], d["outcome"], d["code"]) for d in _saved(tmp_path).get("pending_done", [])]


# ── the cycle ────────────────────────────────────────────────────────────────

def test_the_cycle_is_hc4_4_and_new_fills_carry_it(tmp_path, monkeypatch):
    assert config.VIVEK_BOT_CYCLE_TAG == "hc4-4"
    assert "hc4-4" in config.VIVEK_PARITY_LIVE_CYCLES
    _enable(monkeypatch, tmp_path)
    bk = vr.run_market("asx", [_scan_row()], {"BHP.AX": _bars(DAY1)}, UNI,
                       now=_aest(2024, 1, 2, 11, 0))
    assert [p["cycle"] for p in bk["open"]] == ["hc4-4"]


# ── 12a: after the bell, the buy waits for the next open ─────────────────────

@pytest.mark.parametrize("rule_on", [True, False])
def test_12a_after_the_bell_nothing_is_filled_and_the_intent_is_kept(tmp_path, monkeypatch, rule_on):
    monkeypatch.setattr(config, "VIVEK_BOT_POST_BELL_NEXT_OPEN", rule_on)
    bk = _record(tmp_path, monkeypatch)
    disk = _saved(tmp_path)
    if not rule_on:                               # the old behaviour: filled at the close
        (pos,) = bk["open"]
        assert pos["entry"] == 101.0 and pos["post_bell"] is True and "pending" not in disk
        return
    assert bk["open"] == [] and disk["open"] == []
    (it,) = disk["pending"]
    assert (it["symbol"], it["market"], it["day"], it["due"], it["close"]) == (
        "BHP", "asx", "2024-01-02", "2024-01-03", 101.0)
    assert list(it["row"]["plans"]) == ["1D"] and it["row"]["plans"]["1D"]["stop"] == 96.0
    assert it["level_asof"] == "2024-01-02"
    assert vr.LAST_SKIPS["asx"]["reasons"] == {"BHP": "post_bell"}
    assert vr.pending_note("asx") == "next-open buys: 1 recorded"
    # the intent lives on the market's own book only, and the audit passes it
    for derived in (vr.BOOK_FILE, vr.PUBLIC_FILE):
        assert "pending" not in json.loads(derived.read_text(encoding="utf-8"))
    assert vr.verify_books(head=False) == []


def test_12a_in_session_a_buy_is_still_filled_on_the_spot(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    bk = vr.run_market("asx", [_scan_row()], {"BHP.AX": _bars(DAY1)}, UNI,
                       now=_aest(2024, 1, 2, 15, 59))
    assert [p["entry"] for p in bk["open"]] == [101.0] and "pending" not in _saved(tmp_path)


def test_12a_the_intent_is_filled_at_the_next_sessions_open(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    # the next scan no longer lists the name: the intent alone carries the buy
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(100.5, 103.0)}, UNI, now=NEXT)
    (pos,) = bk["open"]
    assert pos["entry"] == 100.5, "filled at the session's open, not at its current price (103)"
    assert pos["entry_date"] == "2024-01-03" and pos["cycle"] == "hc4-4"
    assert pos["fill_bar"] == {"date": "2024-01-03", "open": 100.5}
    assert pos["intent"]["day"] == "2024-01-02" and pos["intent"]["close"] == 101.0
    assert pos["level_asof"] == "2024-01-02" and "post_bell" not in pos
    assert pos["stop"] == 96.0 and pos["risk"] == pytest.approx(4.5)
    # sized as every fill is: off the plan's own entry (100), not the fill price
    assert pos["units"] == pytest.approx(config.VIVEK_BOT_POSITION_NOTIONAL / 100.0)
    disk = _saved(tmp_path)
    assert "pending" not in disk and _done(tmp_path) == [("BHP", "filled", "OK")]
    assert vr.pending_note("asx") == "next-open buys: 1 filled"
    assert vr.verify_books(head=False) == []


@pytest.mark.parametrize("open_", [
    95.0,      # gapped under the stop
    96.0,      # at the stop
    107.0,     # past the first target: don't chase
    104.5,     # R:R from the open (112 - 104.5) / (104.5 - 96) = 0.88, under 1.5
])
def test_12a_an_open_outside_the_rules_is_refused_and_the_intent_ends(tmp_path, monkeypatch, open_):
    _record(tmp_path, monkeypatch)
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(open_, 101.0)}, UNI, now=NEXT)
    assert bk["open"] == [] and "pending" not in _saved(tmp_path)
    assert _done(tmp_path) == [("BHP", "refused", "open_refused")]
    assert vr.LAST_SKIPS["asx"]["reasons"].get("BHP") in (None, "open_refused")
    # and it is not tried again later that session
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(100.5)}, UNI, now=_aest(2024, 1, 3, 12, 0))
    assert bk["open"] == []


def test_12a_the_stop_floor_is_read_again_from_the_open(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    # the plan's own stop is 4% away (100 -> 96) and passes a 3.5% floor; from
    # an open of 99 it is 3.03% away and does not
    monkeypatch.setattr(config, "VIVEK_BOT_MIN_STOP_PCT", 3.5)
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(99.0)}, UNI, now=NEXT)
    assert bk["open"] == [] and _done(tmp_path) == [("BHP", "refused", "open_refused")]


def test_12a_an_intent_waits_for_the_shares_own_bar_then_lapses(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    # next session, RIO has a bar (the session is open) and BHP has none yet
    frames = {"BHP.AX": _bars(DAY1), "RIO.AX": _day2(50.0)}
    bk = vr.run_market("asx", [], frames, UNI, now=NEXT)
    assert bk["open"] == [] and len(_saved(tmp_path)["pending"]) == 1, "it waits, it is not dropped"
    assert vr.pending_note("asx") == "next-open buys: 1 waiting"
    # the session ends without the bar: the intent lapses, on a run out of session
    bk = vr.run_market("asx", [], frames, UNI, now=_aest(2024, 1, 3, 16, 30))
    assert bk["open"] == [] and "pending" not in _saved(tmp_path)
    assert _done(tmp_path) == [("BHP", "lapsed", "intent_lapsed")]


def test_12a_an_intent_nobody_ran_for_lapses_the_day_after(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    late = _bars({**DAY1, "2024-01-03": (100.5, 100.5), "2024-01-04": (100.5, 100.5)})
    bk = vr.run_market("asx", [], {"BHP.AX": late}, UNI, now=_aest(2024, 1, 4, 11, 0))
    assert bk["open"] == [] and _done(tmp_path) == [("BHP", "lapsed", "intent_lapsed")]


def test_12a_the_due_day_skips_a_weekend(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    fri = {"2024-01-03": (100.0, 100.0), "2024-01-04": (100.0, 100.0), "2024-01-05": (100.4, 101.0)}
    vr.run_market("asx", [_scan_row()], {"BHP.AX": _bars(fri)}, UNI, now=_aest(2024, 1, 5, 16, 10))
    assert _saved(tmp_path)["pending"][0]["due"] == "2024-01-08"
    # a weekend run neither fills nor drops it
    vr.run_market("asx", [], {"BHP.AX": _bars(fri)}, UNI, now=_aest(2024, 1, 6, 11, 0))
    assert len(_saved(tmp_path)["pending"]) == 1
    mon = _bars({**fri, "2024-01-08": (100.6, 100.6)})
    bk = vr.run_market("asx", [], {"BHP.AX": mon}, UNI, now=_aest(2024, 1, 8, 11, 0))
    assert [p["entry"] for p in bk["open"]] == [100.6]


def _halt(monkeypatch):
    real = vr.vivek_guard.check
    monkeypatch.setattr(vr.vivek_guard, "check", lambda *a, **k: {
        **real(*a, **k), "breached": True, "breach_kind": "daily"})
    monkeypatch.setattr(vr, "_notify_guard", lambda *a, **k: None, raising=False)
    return real


def test_12a_an_intent_holds_no_slot_and_a_full_book_at_the_open_ends_it(tmp_path, monkeypatch):
    """The caps are read again at the open, ONCE: an intent reserved nothing,
    and with no room on the run that has its bar it ends. It does not wait
    for room: a later run could not get the open."""
    _record(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 1)
    book = _saved(tmp_path)
    book["open"] = [_held("RIO", entry=50.0)]                # someone else took the slot
    _mfile(tmp_path, "asx").write_text(json.dumps(book), encoding="utf-8")
    frames = {"BHP.AX": _day2(100.5), "RIO.AX": _day2(50.0)}
    bk = vr.run_market("asx", [], frames, UNI, now=NEXT)
    assert [p["symbol"] for p in bk["open"]] == ["RIO"]
    assert "pending" not in _saved(tmp_path)
    ((sym, outcome, code),) = _done(tmp_path)
    assert (sym, outcome) == ("BHP", "refused") and code in ("global_cap", "book_full")
    assert vr.LAST_SKIPS["asx"]["reasons"].get("BHP") == code
    # room comes an hour later (the cap is lifted): the open is gone, nothing is bought
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 60)
    bk = vr.run_market("asx", [_scan_row()], frames, UNI, now=_aest(2024, 1, 3, 12, 0))
    assert [p["symbol"] for p in bk["open"]] == ["RIO"]


def test_12a_a_refusal_at_the_open_ends_the_intent(tmp_path, monkeypatch):
    """One position per company, read again at the open."""
    _record(tmp_path, monkeypatch, name="BHP Group")
    book = _saved(tmp_path)
    book["open"] = [_held("RIO", entry=50.0, name="BHP Group - Class B")]
    _mfile(tmp_path, "asx").write_text(json.dumps(book), encoding="utf-8")
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(100.5), "RIO.AX": _day2(50.0)}, UNI, now=NEXT)
    assert [p["symbol"] for p in bk["open"]] == ["RIO"]
    assert _done(tmp_path) == [("BHP", "refused", "dup_company")]


def test_12a_a_halted_book_ends_the_intent_at_its_open(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    real = _halt(monkeypatch)
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(100.5)}, UNI, now=NEXT)
    assert bk["open"] == [] and "pending" not in _saved(tmp_path)
    assert _done(tmp_path) == [("BHP", "refused", "loss_guard")]
    monkeypatch.setattr(vr.vivek_guard, "check", real)        # the halt lifts: still nothing
    bk = vr.run_market("asx", [_scan_row()], {"BHP.AX": _day2(100.5)}, UNI,
                       now=_aest(2024, 1, 3, 12, 0))
    assert bk["open"] == []


def test_12a_a_halted_book_with_no_bar_yet_leaves_the_intent_waiting(tmp_path, monkeypatch):
    """Before the run that has the share's own bar nothing is decided."""
    _record(tmp_path, monkeypatch)
    real = _halt(monkeypatch)
    frames = {"BHP.AX": _bars(DAY1), "RIO.AX": _day2(50.0)}
    vr.run_market("asx", [], frames, UNI, now=NEXT)
    assert len(_saved(tmp_path)["pending"]) == 1 and _done(tmp_path) == []
    monkeypatch.setattr(vr.vivek_guard, "check", real)
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(100.5)}, UNI, now=_aest(2024, 1, 3, 12, 0))
    assert [p["entry"] for p in bk["open"]] == [100.5]


def test_12a_an_intent_never_fills_once_the_regular_session_is_shut(tmp_path, monkeypatch):
    """Its bar turns up only after the bell (the bot's window is open to
    16:15): the morning's open is not a price an order sent now could get."""
    _record(tmp_path, monkeypatch)
    frames = {"BHP.AX": _bars(DAY1), "RIO.AX": _day2(50.0)}
    vr.run_market("asx", [], frames, UNI, now=NEXT)                      # no bar all session
    late = {"BHP.AX": _day2(100.5, 101.0), "RIO.AX": _day2(50.0)}
    bk = vr.run_market("asx", [], late, UNI, now=_aest(2024, 1, 3, 16, 10))
    assert bk["open"] == [], "no fill at 16:10 at the 10:00 open"
    assert len(_saved(tmp_path)["pending"]) == 1
    bk = vr.run_market("asx", [], late, UNI, now=_aest(2024, 1, 3, 16, 30))
    assert bk["open"] == [] and _done(tmp_path) == [("BHP", "lapsed", "intent_lapsed")]


@pytest.mark.parametrize("open_", [95.0, 107.0])
def test_12a_a_name_refused_at_its_open_is_not_bought_fresh_that_day(tmp_path, monkeypatch, open_):
    """The scan lists the name again on the due day. Its buy was the intent's,
    at the open, or nothing: not a fresh fill at the current price, on the
    run that refused it or on a later one. The next day is a new day."""
    _record(tmp_path, monkeypatch)
    frame = {"BHP.AX": _day2(open_, 101.0)}                  # the open is refused; 101 would fill
    bk = vr.run_market("asx", [_scan_row()], frame, UNI, now=NEXT)
    assert bk["open"] == [], "refused at its open, then bought fresh at 101 in the same run"
    assert _done(tmp_path) == [("BHP", "refused", "open_refused")]
    assert vr.LAST_SKIPS["asx"]["reasons"] == {"BHP": "open_refused"}
    bk = vr.run_market("asx", [_scan_row()], frame, UNI, now=_aest(2024, 1, 3, 13, 0))
    assert bk["open"] == [], "bought fresh on a later run of the same day"
    assert vr.LAST_SKIPS["asx"]["reasons"] == {"BHP": "open_refused"}
    nxt = _bars({**DAY1, "2024-01-03": (open_, 101.0), "2024-01-04": (100.8, 101.0)})
    bk = vr.run_market("asx", [_scan_row()], {"BHP.AX": nxt}, UNI, now=_aest(2024, 1, 4, 11, 0))
    assert [p["entry"] for p in bk["open"]] == [101.0]


def test_12a_a_blocked_name_takes_no_slot_from_another_row(tmp_path, monkeypatch):
    """The name whose intent ended never reaches decide(): the one slot goes
    to the next row."""
    _record(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 1)
    frames = {"BHP.AX": _day2(95.0, 101.0), "RIO.AX": _day2(100.4, 101.0)}
    bk = vr.run_market("asx", [_scan_row(), _scan_row("RIO")], frames, UNI, now=NEXT)
    assert [p["symbol"] for p in bk["open"]] == ["RIO"]


def test_12a_the_name_is_not_bought_twice_while_its_intent_is_live(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    # the next scan lists it again, in session, with a bar: ONE fill, at the open
    bk = vr.run_market("asx", [_scan_row()], {"BHP.AX": _day2(100.5, 101.5)}, UNI, now=NEXT)
    assert [(p["symbol"], p["entry"]) for p in bk["open"]] == [("BHP", 100.5)]


def test_12a_a_second_run_after_the_same_bell_records_nothing_twice(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    vr.run_market("asx", [_scan_row()], {"BHP.AX": _bars(DAY1)}, UNI, now=_aest(2024, 1, 2, 16, 13))
    disk = _saved(tmp_path)
    assert [it["symbol"] for it in disk["pending"]] == ["BHP"] and disk["open"] == []
    assert vr.verify_books(head=False) == []


@pytest.mark.parametrize("bad,says", [
    ({"symbol": "BHP"}, "market"),
    ("BHP", "not an object"),
    (None, "listed twice"),
])
def test_12a_verify_fails_on_a_pending_entry_that_does_not_read(tmp_path, monkeypatch, bad, says):
    _record(tmp_path, monkeypatch)
    assert vr.verify_books(head=False) == []
    book = _saved(tmp_path)
    book["pending"].append(book["pending"][0] if bad is None else bad)
    _mfile(tmp_path, "asx").write_text(json.dumps(book), encoding="utf-8")
    problems = vr.verify_books(head=False)
    assert len(problems) == 1 and "pending" in problems[0] and says in problems[0], problems


def test_12a_verify_fails_on_an_intent_for_a_held_symbol_and_the_run_drops_a_bad_one(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    book = _saved(tmp_path)
    book["pending"][0]["row"]["plans"]["1D"]["stop"] = float("nan")
    _mfile(tmp_path, "asx").write_text(json.dumps(book), encoding="utf-8")
    assert any("finite" in p for p in vr.verify_books(head=False))
    bk = vr.run_market("asx", [], {"BHP.AX": _day2(100.5)}, UNI, now=NEXT)
    assert bk["open"] == [] and _done(tmp_path) == [("BHP", "refused", "bad_intent")]
    assert vr.verify_books(head=False) == []


@pytest.mark.parametrize("field,value", [
    ("due", 20240103),                 # an int
    ("due", "20240103"),               # reads as a date, is not its own ISO form
    ("due", "2024-01-03T00:00:00"),
    ("due", "2024-02-01"),             # not the first session after the day
    ("due", "2024-01-02"),
    ("day", 20240102),
    ("day", "2024-01-01"),             # its next session is 2 Jan, not the 3rd
    ("due", None),
])
def test_12a_a_pending_date_that_is_not_canonical_fails_verify_and_is_dropped(
        tmp_path, monkeypatch, field, value):
    _record(tmp_path, monkeypatch)
    book = _saved(tmp_path)
    book["pending"][0][field] = value
    _mfile(tmp_path, "asx").write_text(json.dumps(book), encoding="utf-8")
    problems = vr.verify_books(head=False)
    assert len(problems) == 1 and "pending intent BHP" in problems[0], problems
    # the run neither raises nor fills it: dropped as bad_intent, and the book
    # saves; the name is not bought fresh on that run either
    bk = vr.run_market("asx", [_scan_row()], {"BHP.AX": _day2(100.5)}, UNI, now=NEXT)
    assert bk["open"] == [] and "pending" not in _saved(tmp_path)
    assert [(d["outcome"], d["code"]) for d in _saved(tmp_path)["pending_done"]] == [
        ("refused", "bad_intent")]
    assert vr.verify_books(head=False) == []


# ── 13: a buy needs the share's own bar for the day ──────────────────────────

@pytest.mark.parametrize("rule_on", [True, False])
def test_13_no_buy_without_the_shares_own_bar_and_the_next_run_tries_again(tmp_path, monkeypatch, rule_on):
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_NEEDS_OWN_BAR", rule_on)
    _enable(monkeypatch, tmp_path)
    when = _aest(2024, 1, 3, 11, 0)
    rows = [_scan_row("BHP"), _scan_row("RIO")]
    # BHP has traded today; RIO's newest bar is yesterday's
    frames = {"BHP.AX": _day2(100.5, 101.0), "RIO.AX": _bars(DAY1)}
    bk = vr.run_market("asx", rows, frames, UNI, now=when)
    got = sorted(p["symbol"] for p in bk["open"])
    if not rule_on:
        assert got == ["BHP", "RIO"], "with the rule off RIO is bought at yesterday's close"
        return
    assert got == ["BHP"]
    assert vr.LAST_SKIPS["asx"]["reasons"].get("RIO") == "no_own_bar"
    frames["RIO.AX"] = _day2(100.6, 101.2)
    bk = vr.run_market("asx", rows, frames, UNI, now=_aest(2024, 1, 3, 12, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["BHP", "RIO"]


# ── 14: a sale needs it too, with one way out ────────────────────────────────

def _hold(tmp_path, monkeypatch, **kw):
    """An open row from an EARLIER cycle (the rule covers every open row)."""
    _enable(monkeypatch, tmp_path)
    row = _held("OLD", cycle="hc4-2", **kw)
    _write_market_book(tmp_path, "asx", open_=[row])
    return row


def _manage(frame, when=None, extra=None):
    frames = {"OLD.AX": frame, "RIO.AX": _day2(50.0), **(extra or {})}    # RIO keeps the session open
    bk = vr.run_market("asx", [], frames, UNI, now=when or NEXT)
    return bk


THROUGH = {**DAY1, "2024-01-02": (97.0, 95.0)}          # closed 2 Jan under the 96 stop


@pytest.mark.parametrize("rule_on", [True, False])
def test_14_no_stop_is_booked_off_an_earlier_days_close(tmp_path, monkeypatch, rule_on):
    monkeypatch.setattr(config, "VIVEK_BOT_SALE_NEEDS_OWN_BAR", rule_on)
    _hold(tmp_path, monkeypatch)
    bk = _manage(_bars(THROUGH))                         # 3 Jan, no bar of its own yet
    if not rule_on:
        assert bk["open"] == [] or [p["symbol"] for p in bk["open"]] == []
        (closed,) = [c for c in bk["closed"] if c["symbol"] == "OLD"]
        assert closed["exit_reason"] == "stop"
        return
    (row,) = bk["open"]
    assert row["status"] == "open" and row["exits"] == [] and row["cycle"] == "hc4-2"
    assert "stale_close" not in row
    # its own bar arrives: the stop is booked, and the close is an ordinary one
    bk = _manage(_bars({**THROUGH, "2024-01-03": (95.0, 95.0)}), _aest(2024, 1, 3, 12, 0))
    (closed,) = bk["closed"]
    assert closed["exit_reason"] == "stop" and "stale_close" not in closed and bk["open"] == []


def test_14_no_time_stop_and_no_target_without_the_own_bar(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch, entry_date="2023-11-20")           # far past day 28
    bk = _manage(_bars({**DAY1, "2024-01-02": (100.0, 107.0)}))     # last close past TP1 (106)
    (row,) = bk["open"]
    assert row["tp1_hit"] is False and row["exits"] == []


# Last traded Thu 28 Dec; Fri 29 Dec and Mon 1 Jan are two full sessions without
# a trade (the closure table starts in Sep 2026), and Tue 2 Jan is the run.
HALTED = {"2023-12-27": (100.0, 100.0), "2023-12-28": (100.0, 95.0)}
RUN = _aest(2024, 1, 2, 11, 0)
RIO_TODAY = {"RIO.AX": _bars(DAY1)}


def test_14_after_two_sessions_without_a_trade_a_due_stop_is_booked_and_marked(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch)
    bk = _manage(_bars(HALTED), RUN, RIO_TODAY)
    (closed,) = bk["closed"]
    assert closed["exit_reason"] == "stop", "the marker is a separate field, never the reason"
    assert closed["stale_close"] == {"price_date": "2023-12-28", "sessions": 2}
    assert closed["exits"][-1]["price"] <= 95.0 and bk["open"] == []
    assert vr.verify_books(head=False) == []


def test_14_one_session_without_a_trade_is_not_enough(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch)
    one = {**HALTED, "2023-12-28": (100.0, 100.0), "2023-12-29": (100.0, 95.0)}
    bk = _manage(_bars(one), RUN, RIO_TODAY)
    assert [p["symbol"] for p in bk["open"]] == ["OLD"] and bk["closed"] == []


def test_14_flat_bars_of_no_volume_are_not_trades(tmp_path, monkeypatch):
    """Yahoo fills a halted share's days with flat bars of volume 0: the last
    TRADE is still 28 Dec, and the bar dated 1 Jan is not the share's own bar
    for 2 Jan either."""
    _hold(tmp_path, monkeypatch)
    flat = {**HALTED, "2023-12-29": (95.0, 95.0), "2024-01-01": (95.0, 95.0)}
    bk = _manage(_bars(flat, volume={"2023-12-29": 0, "2024-01-01": 0}), RUN, RIO_TODAY)
    (closed,) = bk["closed"]
    assert closed["stale_close"] == {"price_date": "2023-12-28", "sessions": 2}


def test_14_the_way_out_books_a_due_time_stop_and_never_a_target(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch, entry_date="2023-11-20")
    quiet = {"2023-12-27": (100.0, 100.0), "2023-12-28": (100.0, 107.0)}     # last trade past TP1
    bk = _manage(_bars(quiet), RUN, RIO_TODAY)
    (closed,) = bk["closed"]
    assert closed["exit_reason"] == "time" and closed["tp1_hit"] is False
    assert closed["stale_close"]["sessions"] == 2


def test_14_with_nothing_due_a_halted_row_just_stays(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch, entry_date="2023-12-20")
    quiet = {"2023-12-27": (100.0, 100.0), "2023-12-28": (100.0, 107.0)}
    bk = _manage(_bars(quiet), RUN, RIO_TODAY)
    (row,) = bk["open"]
    assert row["exits"] == [] and row["tp1_hit"] is False and "stale_close" not in row


def _lagging(upto: str, close=95.0, volume=1e6):
    """A feed one session behind: real bars to `upto`, never today's."""
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2023-12-27", upto)]
    return _bars({d: (100.0, 100.0 if d < "2024-01-02" else close) for d in days}, volume=volume)


def _rio(day: str):
    return {"RIO.AX": _bars({d.strftime("%Y-%m-%d"): (50.0, 50.0)
                             for d in pd.bdate_range("2023-12-27", day)})}


def test_14_the_hold_is_bounded_when_the_feed_stays_a_session_behind(tmp_path, monkeypatch):
    """The newest bar keeps advancing (each with volume) and never reaches
    today, so "sessions since the last trade" stays 0. The first day the due
    stop is held is stamped; two full sessions after it the way out fires."""
    _hold(tmp_path, monkeypatch)
    bk = _manage(_lagging("2024-01-02"), _aest(2024, 1, 3, 11, 0), _rio("2024-01-03"))
    assert bk["open"][0]["sale_hold"] == {"since": "2024-01-03", "runs": 1}
    bk = _manage(_lagging("2024-01-02"), _aest(2024, 1, 3, 13, 0), _rio("2024-01-03"))
    assert bk["open"][0]["sale_hold"] == {"since": "2024-01-03", "runs": 2}
    bk = _manage(_lagging("2024-01-03"), _aest(2024, 1, 4, 11, 0), _rio("2024-01-04"))
    bk = _manage(_lagging("2024-01-04"), _aest(2024, 1, 5, 11, 0), _rio("2024-01-05"))
    assert [p["symbol"] for p in bk["open"]] == ["OLD"], "one full session since: still held"
    assert bk["open"][0]["sale_hold"] == {"since": "2024-01-03", "runs": 4}
    bk = _manage(_lagging("2024-01-05"), _aest(2024, 1, 8, 11, 0), _rio("2024-01-08"))
    assert bk["open"] == [], "held for good: the hold had no upper bound"
    (closed,) = bk["closed"]
    assert closed["exit_reason"] == "stop" and "sale_hold" not in closed
    assert closed["stale_close"] == {"price_date": "2024-01-05", "sessions": 0,
                                     "since": "2024-01-03"}
    assert vr.verify_books(head=False) == []


def test_14_the_hold_clock_ends_when_the_shares_own_bar_is_seen(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch, entry_date="2023-11-20")           # the time stop is due
    bk = _manage(_lagging("2024-01-02", close=100.0), _aest(2024, 1, 3, 11, 0), _rio("2024-01-03"))
    assert bk["open"][0]["sale_hold"]["since"] == "2024-01-03"
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_HOLD_DAYS", 0)       # nothing due any more
    bk = _manage(_lagging("2024-01-04", close=100.0), _aest(2024, 1, 4, 11, 0), _rio("2024-01-04"))
    (row,) = bk["open"]
    assert "sale_hold" not in row and row["exits"] == []


def test_14_a_row_with_nothing_due_carries_no_hold_clock(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch, entry_date="2023-12-28")
    bk = _manage(_lagging("2024-01-02", close=100.0), _aest(2024, 1, 3, 11, 0), _rio("2024-01-03"))
    assert "sale_hold" not in bk["open"][0]


@pytest.mark.parametrize("kind", ["nan_volume", "no_volume"])
def test_14_a_volume_that_does_not_read_never_extends_the_hold(tmp_path, monkeypatch, kind):
    """Halted since 28 Dec and padded with flat bars to yesterday; the volume
    is NaN, or the frame has no volume column. The due time stop is held two
    full sessions from the first day it was held, then booked."""
    _hold(tmp_path, monkeypatch, entry_date="2023-11-20")
    days = pd.bdate_range("2023-12-20", "2024-01-10")

    def run(i):
        f = _bars({d.strftime("%Y-%m-%d"): (100.0, 100.0) for d in days[:i]})
        if kind == "nan_volume":
            f.loc[f.index[5:], "Volume"] = float("nan")
        else:
            f = f.drop(columns=["Volume"])
        t = days[i]
        return _manage(f, _aest(t.year, t.month, t.day, 15, 0), _rio(t.strftime("%Y-%m-%d")))

    first = list(days).index(pd.Timestamp("2024-01-02"))
    for i in (first, first + 1, first + 2):
        bk = run(i)
        assert [p["symbol"] for p in bk["open"]] == ["OLD"]
    bk = run(first + 3)                                             # Fri 5 Jan
    assert bk["open"] == [], "held every run for good"
    (closed,) = bk["closed"]
    assert closed["exit_reason"] == "time"
    assert closed["stale_close"]["since"] == "2024-01-02"
    assert closed["stale_close"]["price_date"] == "2024-01-04"      # the last finite close's bar
    assert closed["exits"][-1]["price"] == pytest.approx(100.0, rel=0.01)


# Last traded Thu 28 Dec at 97, over the 96 stop; then flat padding bars of no
# volume at 90, under it.
PADDED = {"2023-12-27": (100.0, 100.0), "2023-12-28": (100.0, 97.0),
          "2023-12-29": (90.0, 90.0), "2024-01-01": (90.0, 90.0)}
NO_VOL = {"2023-12-29": 0, "2024-01-01": 0}


def test_14_a_stale_stop_is_tested_at_the_last_traded_close_not_a_padding_bars(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch)
    bk = _manage(_bars(PADDED, volume=NO_VOL), RUN, RIO_TODAY)
    assert bk["closed"] == [], "a stop the last traded price (97) never hit was booked off a pad bar (90)"
    assert [p["symbol"] for p in bk["open"]] == ["OLD"]


def test_14_a_stale_time_stop_is_booked_at_the_last_traded_close(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch, entry_date="2023-11-20")
    bk = _manage(_bars(PADDED, volume=NO_VOL), RUN, RIO_TODAY)
    (closed,) = bk["closed"]
    assert closed["exit_reason"] == "time"
    assert closed["stale_close"] == {"price_date": "2023-12-28", "sessions": 2}
    assert closed["exits"][-1]["price"] == pytest.approx(97.0, rel=0.01), "not the pad bar's 90"


def test_14_a_hand_close_is_never_held_back(tmp_path, monkeypatch):
    _hold(tmp_path, monkeypatch)
    _manage(_bars(THROUGH))                               # the rules hold the sale...
    done = vr.close_bot_position("OLD", "asx", 95.0, day="2024-01-03")
    assert done is not None and done["status"] == "closed"         # ...the owner does not wait
    assert _saved(tmp_path)["open"] == []


def test_14_crypto_has_no_session_and_is_not_gated():
    old = _bars(DAY1)
    assert vr._sale_gate("crypto", old, dt.date(2024, 1, 9)) == ("ok", None)
    assert vr._sale_gate("asx", old, dt.date(2024, 1, 3))[0] == "hold"
    assert vr._sale_gate("asx", old, dt.date(2024, 1, 2)) == ("ok", None)


def test_an_open_row_of_an_earlier_cycle_with_its_own_bar_is_managed_as_before(tmp_path, monkeypatch):
    before = _hold(tmp_path, monkeypatch, entry_date="2023-12-28")
    bk = _manage(_day2(100.0, 101.0))
    (row,) = bk["open"]
    for key in ("cycle", "entry", "stop", "tp1", "tp2", "tp3", "units", "notional", "risk",
                "entry_date", "exits", "id"):
        assert row[key] == before[key], key
    assert row["last_mark"] == 101.0


# ── 15: a reclaim's R:R is measured again at the fill ────────────────────────

@pytest.mark.parametrize("triggers,filled", [(("break", "reclaim"), False), (("break",), True)])
def test_15_a_reclaim_filled_too_far_up_is_refused(tmp_path, monkeypatch, triggers, filled):
    assert config.VIVEK_BOT_FILL_RECHECK_TRIGGERS == ("break", "reclaim")
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_RECHECK_TRIGGERS", triggers)
    _enable(monkeypatch, tmp_path)
    row = _row(plans={"1W": _plan(entry_trigger="reclaim")}, entry_types=["reclaim"])
    # the fill is 104.5: under TP1 (106), and (112 - 104.5) / (104.5 - 96) = 0.88
    frame = _bars({**DAY1, "2024-01-02": (100.4, 104.5)})
    bk = vr.run_market("asx", [row], {"BHP.AX": frame}, UNI, now=_aest(2024, 1, 2, 11, 0))
    assert [p["entry"] for p in bk["open"]] == ([104.5] if filled else [])
    if not filled:
        assert vr.LAST_SKIPS["asx"]["reasons"] == {"BHP": "refused_at_fill"}


# ── 12b: ASX alerts wait for the final bar ───────────────────────────────────

SYD_1620 = dt.datetime(2024, 1, 2, 5, 20, tzinfo=dt.timezone.utc)      # 16:20 Sydney, Tue 2 Jan


@pytest.mark.parametrize("market,stamp,now,waits", [
    ("asx", "2024-01-02T16:10:00+11:00", SYD_1620, True),      # after the bell, before 16:40
    ("asx", "2024-01-02T05:10:00+00:00", SYD_1620, True),      # the same minute, said in UTC
    ("asx", "2024-01-02T16:00:00+11:00", SYD_1620, True),
    ("asx", "2024-01-02T16:40:00+11:00", SYD_1620, False),     # the bar is final
    ("asx", "2024-01-02T15:59:00+11:00", SYD_1620, False),     # in session
    ("nasdaq", "2024-01-02T16:10:00-05:00", SYD_1620, False),  # ASX only
    ("asx", None, SYD_1620, False), ("asx", "not a time", SYD_1620, False),
    ("asx", "2024-01-02T16:10:00", SYD_1620, False),
    # the clock NOW decides too, not the stamp's time of day alone:
    ("asx", "2024-01-02T16:10:00+11:00", dt.datetime(2024, 1, 2, 5, 39, tzinfo=dt.timezone.utc), True),
    ("asx", "2024-01-02T16:10:00+11:00", dt.datetime(2024, 1, 2, 5, 40, tzinfo=dt.timezone.utc), False),
    ("asx", "2024-01-02T16:10:00+11:00", dt.datetime(2024, 1, 2, 9, 0, tzinfo=dt.timezone.utc), False),
    # a stamp from an earlier day never waits (the overnight pass must log it)
    ("asx", "2024-01-01T16:10:00+11:00", SYD_1620, False),
    ("asx", "2024-01-02T16:10:00+11:00", dt.datetime(2024, 1, 2, 23, 0, tzinfo=dt.timezone.utc), False),
    ("asx", "2024-01-02T16:10:00+11:00", dt.datetime(2024, 1, 3, 5, 20, tzinfo=dt.timezone.utc), False),
    ("asx", "2024-01-02T16:10:00+11:00", dt.datetime(2024, 1, 2, 5, 20), False),   # a clock with no zone
])
def test_12b_which_scans_the_alert_pass_sits_out(market, stamp, now, waits):
    assert config.CONF_ALERT_WAIT_BAR_FINAL == ("asx",)
    assert ca.waits_for_final_bar(market, stamp, now=now) is waits


def test_12b_with_no_clock_handed_in_the_real_one_is_read(monkeypatch):
    monkeypatch.setattr(ca, "_utcnow", lambda: SYD_1620)
    assert ca.waits_for_final_bar("asx", "2024-01-02T16:10:00+11:00") is True
    monkeypatch.setattr(ca, "_utcnow", lambda: SYD_1620 + dt.timedelta(days=1))
    assert ca.waits_for_final_bar("asx", "2024-01-02T16:10:00+11:00") is False


def test_12b_the_pass_computes_nothing_for_a_waiting_market(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(ca, "_utcnow", lambda: SYD_1620)
    monkeypatch.setattr(ca, "DATA", tmp_path)
    monkeypatch.setattr(ca, "compute_alignments", lambda m: seen.append(m) or [])
    (tmp_path / "asx_vivek.json").write_text(json.dumps({"generated_at": "2024-01-02T05:10:00+00:00"}))
    (tmp_path / "nasdaq_vivek.json").write_text(json.dumps({"generated_at": "2024-01-02T05:10:00+00:00"}))
    for stop_at in ("load_state", "_load_state"):
        if hasattr(ca, stop_at):
            monkeypatch.setattr(ca, stop_at, lambda *a, **k: (_ for _ in ()).throw(SystemExit(0)))
    try:
        ca.main(["--market", "asx,nasdaq", "--dry-run"])
    except SystemExit:
        pass
    assert seen == ["nasdaq"]
    seen.clear()
    monkeypatch.setattr(config, "CONF_ALERT_WAIT_BAR_FINAL", ())
    try:
        ca.main(["--market", "asx,nasdaq", "--dry-run"])
    except SystemExit:
        pass
    assert seen == ["asx", "nasdaq"]


# ── 8, and the name rules' switches ──────────────────────────────────────────

def test_8_the_two_tokenised_funds_are_out_of_the_crypto_universe():
    for sym in ("SPYX", "QQQX"):
        assert universe._is_stable(sym), sym
    for sym in ("BTC", "SPX", "QQQ", "SPY"):
        assert not universe._is_stable(sym), sym


def test_the_refuse_list_is_per_market_and_behind_its_switch(monkeypatch):
    assert vb.refused_symbol("EQIX", "nasdaq") == "fund_reit"
    assert vb.refused_symbol("cswc", "nasdaq") == "listed_product"
    assert vb.refused_symbol("REG", "asx") is None, "the ASX has its own REG"
    assert vb.refused_symbol("EQIX", "crypto") is None and vb.refused_symbol("AAPL", "nasdaq") is None
    row = _row(symbol="EQIX", name="Equinix, Inc. - Common Stock")
    assert vb.plan_trade(row, 150_000.0, market="nasdaq")["code"] == "fund_reit"
    assert vb.plan_trade(row, 150_000.0, market="asx")["take"] is True
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)
    assert vb.plan_trade(row, 150_000.0, market="nasdaq")["take"] is True


def test_the_rules_file_publishes_hc4_4s_switches(tmp_path, monkeypatch):
    from scanner import run
    monkeypatch.setattr(vr, "BOOK_DIR", tmp_path)
    monkeypatch.setattr(vr, "UNASSIGNED_FILE", tmp_path / "vivek_bot_book.unassigned.json")
    p = run.bot_rules_payload()
    assert p["cycle_tag"] == "hc4-4" and p["fill_recheck_triggers"] == ["break", "reclaim"]
    assert (p["post_bell_next_open"], p["fill_needs_own_bar"], p["sale_needs_own_bar"],
            p["stale_sale_sessions"]) == (True, True, True, 2)
    assert p["refuse_symbols"]["nasdaq"] == sorted(config.VIVEK_BOT_REFUSE_SYMBOLS["nasdaq"])
    assert len(p["refuse_symbols"]["nasdaq"]) == 12
