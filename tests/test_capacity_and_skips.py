"""bot_rules.json `capacity` + `skips` (the owner's "20 more", 2 Nov): when
slots free up, each market's GICS sector load, and why each A/A+ cell row was
not taken at the last in-session run. DISPLAY ONLY -- nothing decides on any
of it; the deck and the journal render it, the digest reads the same day."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re

from scanner import run
from scanner.broker import vivek_bot as vb
from scanner.broker import vivek_run
from scanner.time_stop import time_stop_due
from tests.test_vivek_bot_global_cap import _plan, _rows

ROOT = pathlib.Path(__file__).resolve().parents[1]


# -- the one Python definition of the time stop's day ----------------------------

def test_the_time_stop_falls_due_on_day_29_and_a_stock_weekend_rolls_to_monday():
    assert time_stop_due({"entry_date": "2026-10-13", "market": "asx"}, 28) == dt.date(2026, 11, 11)
    # Fri 9 Oct + 29 = Sat 7 Nov: Monday on a stock market, Saturday on crypto
    assert time_stop_due({"entry_date": "2026-10-09", "market": "nasdaq"}, 28) == dt.date(2026, 11, 9)
    assert time_stop_due({"entry_date": "2026-10-09", "market": "crypto"}, 28) == dt.date(2026, 11, 7)
    assert time_stop_due({"entry_date": "2026-10-09", "tp1_hit": True}, 28) is None
    assert time_stop_due({"entry_date": "2026-10-09"}, 0) is None
    assert time_stop_due({"entry_date": ""}, 28) is None


# -- capacity ---------------------------------------------------------------------

def _books(tmp_path, monkeypatch, by_market):
    for m, rows in by_market.items():
        (tmp_path / f"{m}.json").write_text(json.dumps({"open": rows, "closed": []}))
    monkeypatch.setattr(vivek_run, "_market_book_file", lambda m: tmp_path / f"{m}.json")


def test_capacity_counts_the_days_slots_free_and_the_gics_sector_load(tmp_path, monkeypatch):
    _books(tmp_path, monkeypatch, {
        "asx": [{"symbol": "NAB", "sector": "Banks", "entry_date": "2026-10-13"},
                {"symbol": "ASX", "sector": "Financial Services", "entry_date": "2026-10-13"},
                {"symbol": "BHP", "sector": "Materials", "entry_date": "2026-09-01"},   # overdue: today
                {"symbol": "WOW", "sector": "Consumer Staples Distribution & Retail",
                 "entry_date": "2026-10-13", "tp1_hit": True}],                          # runner
        "crypto": [{"symbol": "BTC", "entry_date": "2026-10-09"}]})
    cap = run._capacity(today=dt.date(2026, 11, 3))
    assert cap["time_stops_due"] == [["2026-11-03", 1], ["2026-11-07", 1], ["2026-11-11", 2]]
    assert cap["sector_load"]["asx"] == {"financials": 2, "consumer staples": 1, "materials": 1}
    assert cap["sector_load"]["crypto"] == {"crypto-major": 1}


def test_a_time_stop_missed_on_its_day_still_counts_on_the_next_run_day(tmp_path, monkeypatch):
    """Due Fri 13 Nov and still open on the Saturday (no scan ran, or there was
    no price). The row used to drop off the list although it is next to close."""
    row = {"symbol": "BHP", "entry_date": "2026-10-15"}
    assert time_stop_due(dict(row, market="asx"), 28) == dt.date(2026, 11, 13)
    _books(tmp_path, monkeypatch, {"asx": [row], "crypto": [dict(row, symbol="BTC")]})
    due = run._capacity(today=dt.date(2026, 11, 14))["time_stops_due"]
    assert due == [["2026-11-14", 1], ["2026-11-16", 1]]     # crypto that day, a stock on Monday


def test_an_unreadable_book_gives_null_never_a_guess(tmp_path, monkeypatch):
    (tmp_path / "asx.json").write_text("{nope")
    monkeypatch.setattr(vivek_run, "_market_book_file", lambda m: tmp_path / f"{m}.json")
    assert run._capacity() is None


# -- skips --------------------------------------------------------------------------

def test_a_full_book_records_why_each_row_was_not_taken():
    rows = _rows(3)
    d = vb.decide(rows, equity=10_000, market="asx", open_book=[],
                  max_open_total=30, open_elsewhere=30)
    vivek_run._record_skips("asx", d, {}, False, dt.datetime(2026, 11, 3, 1, 10, tzinfo=dt.timezone.utc),
                            rows=rows, gated=[])
    rec = vivek_run.LAST_SKIPS.pop("asx")
    assert rec == {"at": "2026-11-03T01:10:00Z",
                   "reasons": {"S00": "global_cap", "S01": "global_cap", "S02": "global_cap"}}


def test_a_breached_guard_and_a_refused_fill_name_their_own_reason():
    rows = _rows(2)
    d = vb.decide(rows, equity=10_000, market="nasdaq", open_book=[],
                  max_open_total=30, open_elsewhere=0)
    assert len(d["plans"]) == 2
    now = dt.datetime(2026, 11, 3, 15, 40, tzinfo=dt.timezone.utc)
    vivek_run._record_skips("nasdaq", d, {}, True, now, rows=rows, gated=[])
    assert vivek_run.LAST_SKIPS.pop("nasdaq")["reasons"] == {"S00": "loss_guard", "S01": "loss_guard"}
    vivek_run._record_skips("nasdaq", d, {"S01": "earnings"}, False, now, rows=rows, gated=[])
    assert vivek_run.LAST_SKIPS.pop("nasdaq")["reasons"] == {"S01": "earnings"}


def test_a_refusal_with_no_symbol_on_it_is_named_from_its_own_row():
    """Only decide()'s capacity checks write the symbol on their record; the
    refusals before them (stop, grade, side, fund...) do not, and until
    2026-12 those rows wore the tag with no reason at all."""
    rows = _rows(8)
    rows[1]["plans"] = {"1W": _plan(stop=50.0)}                        # wide_stop
    rows[2].update(dir="SHORT")                                        # shorts_disabled
    rows[4].update(grade_raw="B+")                                     # a held-over A+
    rows[5].update(grade="WATCH", plans={"1W": _plan(stop=50.0)})      # no tag: not recorded
    rows[6].update(name="S06 Property Trust")                          # fund_reit
    rows[7].update(symbol=rows[0]["symbol"])                           # the same name twice
    d = vb.decide(rows, equity=10_000, market="asx", open_book=[],
                  max_open_total=30, open_elsewhere=0)
    assert [p["plan"]["symbol"] for p in d["plans"]] == ["S00", "S03"]
    gated = _rows(10)[8:]
    gated[1]["plans"] = {"1W": _plan(entry_trigger="retest")}          # no tag: not recorded
    vivek_run._record_skips("asx", d, {}, False, dt.datetime(2026, 11, 3, 1, 10, tzinfo=dt.timezone.utc),
                            rows=rows, gated=gated)
    assert vivek_run.LAST_SKIPS.pop("asx")["reasons"] == {
        "S00": "dup_symbol", "S01": "wide_stop", "S02": "shorts_disabled",
        "S04": "grade_excluded", "S06": "fund_reit", "S08": "level_gate"}


def test_every_code_the_record_can_hold_has_words_on_the_deck():
    """A code NOT_TAKEN (app.js) does not list shows as the bare code."""
    bot = (ROOT / "scanner" / "broker" / "vivek_bot.py").read_text(encoding="utf-8")
    runner = (ROOT / "scanner" / "broker" / "vivek_run.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'\bskip\(\s*"(\w+)"|\bdrop\(out,\s*"(\w+)"|"code": "(\w+)"', bot))
    codes = {c for groups in codes for c in groups if c}
    codes |= set(re.findall(r'fill_codes\[[^\n]+\] = "(\w+)"', runner))
    codes |= set(re.findall(r'"(loss_guard|level_gate)"', runner))
    # hc4-4: a next-open intent that ends is recorded through _end_intent, which
    # hands its code to fill_codes (bad_intent is shown as open_refused there)
    ended = set(re.findall(r'_end_intent\(it, "\w+", "(\w+)"', runner))
    assert {"open_refused", "intent_lapsed", "loss_guard", "earnings", "bad_intent"} == ended
    assert 'shown = "open_refused" if code == "bad_intent" else code' in runner
    codes |= ended - {"bad_intent"}
    assert {"wide_stop", "sector_cap", "size_vs_adv", "earnings", "loss_guard", "level_gate"} <= codes
    # never on a tagged row: a take, a review flag, and the two refusals that
    # mean the row has no plan armed on a trigger an entry cell lists
    codes -= {"OK", "heavy_risk", "no_cell_plan", "unknown_entry_type"}
    app = (ROOT / "public" / "js" / "app.js").read_text(encoding="utf-8")
    table = app[app.index("const NOT_TAKEN = {"):]
    worded = set(re.findall(r'^    (\w+): \["', table[:table.index("\n  };")], flags=re.M))
    assert worded == codes


def test_the_published_skips_keep_a_market_that_did_not_run(tmp_path, monkeypatch):
    prev = tmp_path / "bot_rules.json"
    prev.write_text(json.dumps({"skips": {"asx": {"at": "old", "reasons": {"NAB": "book_full"}},
                                          "nasdaq": {"at": "old", "reasons": {"AAPL": "sector_cap"}}}}))
    monkeypatch.setattr(vivek_run, "LAST_SKIPS", {"nasdaq": {"at": "new", "reasons": {}}})
    out = run._skips(prev)
    assert out == {"asx": {"at": "old", "reasons": {"NAB": "book_full"}},
                   "nasdaq": {"at": "new", "reasons": {}}}
    assert run._skips(tmp_path / "missing.json") == {"nasdaq": {"at": "new", "reasons": {}}}


def test_bot_rules_publishes_both_and_never_the_ignition_word():
    p = run.bot_rules_payload()
    assert "capacity" in p and "skips" in p
    assert "ignit" not in json.dumps(p).lower()
