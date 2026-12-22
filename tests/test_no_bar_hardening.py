"""NO BAR FOR THE DAY, hardened (2026-12-22, the day the rule went live).

The rule itself is held in tests/test_shut_days.py: a stock market's
in-session run whose frames hold not one price bar dated today is treated as
a shut market. This file holds what the first review of it found.

  * It is judged on the frames AFTER the held-name refetch. When the scan's
    own frames are yesterday's cache, that refetch is what brings a held
    name's bar for today; judged before it, the rule called a live session
    shut and a stop that bar was through went unbooked. On a real closure the
    refetched frames end at the last session too, and the rule still fires.
  * A frame whose newest index label is not a real date (NaT, junk) is
    ignored. It used to raise out of the rule and fail the bot run whenever
    it came first in the frames.
  * A close that is not a finite number above zero is not a price: the row is
    UNPRICED that run (counted, valued at its stop by the loss guard), never
    handed to mark-sanity to be "accepted" on the third run and closed at 0.
  * Every skip is counted on the market's own canonical book (top-level
    `no_bar`) and said in the run's log and on the scan's bot line; the first
    in-session run with a bar removes it; a weekend, a listed closure and an
    out-of-hours run neither write nor clear it. The watchdog's half
    (`no_bar_<market>`) is tests/test_no_bar_alarm.py.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sys
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config, scan
from scanner import data as sdata
from scanner import run as runmod
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import _enable, _mfile, _open_position, _write_market_book

pytestmark = pytest.mark.risk

UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def _the_rule_is_on_and_no_note_is_carried(monkeypatch):
    """The rule as it ships (other files switch it off for their fixed-date
    frames), and vivek_run.LAST_NO_BAR empty before and after every test."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", True)
    monkeypatch.setattr(vr, "_earnings_within", lambda *a, **k: False)   # NASDAQ's lookup is a network call
    vr.LAST_NO_BAR.clear()
    yield
    vr.LAST_NO_BAR.clear()


def _at(market: str, day: str, hh: int, mm: int) -> dt.datetime:
    y, m, d = (int(x) for x in day.split("-"))
    return dt.datetime(y, m, d, hh, mm, tzinfo=ZoneInfo(config.MARKETS[market].timezone))


def _frame(day: dt.date, close: float) -> pd.DataFrame:
    idx = pd.date_range(end=pd.Timestamp(day), periods=5, freq="D")
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": 1e6}, index=idx)


def _reused(df: pd.DataFrame, fetched_at: dt.datetime) -> pd.DataFrame:
    """A frame as merge_with_cache hands it back for a ticker the source dropped."""
    df.attrs[sdata.FETCHED_AT] = fetched_at.astimezone(UTC).isoformat(timespec="seconds")
    return sdata._as_reused(df)


def _held(market: str, day: dt.date, sym: str = "STOPME") -> dict:
    pos = _open_position(sym, market)                  # entry 100, stop 96
    pos["entry_date"] = (day - dt.timedelta(days=5)).isoformat()
    pos["opened_at"] = pos["entry_date"] + "T01:00:00+00:00"   # _snapshot stamps the real clock
    pos["last_mark"] = 100.0
    pos["units"], pos["notional"] = 25.0, 2500.0       # a row --verify accepts
    return pos


def _saved(tmp_path, market: str) -> dict:
    return json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))


def _prev_session(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=1 if day.weekday() else 3)


# ── 1. judged after the held-name refetch ────────────────────────────────────

def _cached_scan_and_a_refetch(tmp_path, monkeypatch, refetched_day, rule_on=True):
    """The first scan of an ordinary ASX Wednesday whose bulk download came
    back empty: every frame is the copy cached by yesterday's closing scan.
    The small direct refetch of the one held name answers with a frame ending
    `refetched_day` at 95, through its 96 stop."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", rule_on)
    tmp_path.mkdir(parents=True, exist_ok=True)
    _enable(monkeypatch, tmp_path)
    market, day = "asx", "2026-12-23"
    now = _at(market, day, 11, 12)
    yday = now.date() - dt.timedelta(days=1)
    _write_market_book(tmp_path, market, open_=[_held(market, now.date())])
    names = ("STOPME", "OTHER1", "OTHER2")
    uni = [{"symbol": s, "yf": s + ".AX"} for s in names]
    cached_at = _at(market, yday.isoformat(), 16, 40)
    frames = {s + ".AX": _reused(_frame(yday, 100.0), cached_at) for s in names}
    calls = []

    def fake_fetch(mk, tickers, period=None, **kw):
        calls.append(list(tickers))
        return {t: _frame(yday if refetched_day == "yesterday" else now.date(), 95.0)
                for t in tickers}, {}

    monkeypatch.setattr(sdata, "fetch", fake_fetch)
    vr.run_market(market, [], frames, uni, now=now)
    assert calls == [["STOPME.AX"]], "the held name was refetched directly, once"
    return _saved(tmp_path, market), day, yday.isoformat()


def test_a_bar_for_today_that_the_refetch_brings_keeps_the_session_open_and_books_the_stop(
        tmp_path, monkeypatch, caplog):
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        saved, day, _ = _cached_scan_and_a_refetch(tmp_path, monkeypatch, "today")
    assert saved["open"] == [], "the stop the refetched bar was through went unbooked"
    row = saved["closed"][0]
    assert (row["symbol"], row["exit_reason"], row["exit_date"]) == ("STOPME", "stop", day)
    assert not any("no price bar dated" in m for m in caplog.messages)
    assert "no_bar" not in saved and vr.no_bar_note("asx") is None


def test_in_that_corner_the_run_is_exactly_the_run_the_bot_made_before_the_rule(tmp_path, monkeypatch):
    """The move restores the old behaviour there and adds nothing: the same
    feed with the rule switched OFF books the same close, field for field."""
    on, _, _ = _cached_scan_and_a_refetch(tmp_path / "on", monkeypatch, "today")
    off, _, _ = _cached_scan_and_a_refetch(tmp_path / "off", monkeypatch, "today", rule_on=False)
    assert on["closed"] == off["closed"] and on["open"] == off["open"] == []


def test_on_a_real_closure_the_refetched_frames_end_at_the_last_session_and_the_rule_still_fires(
        tmp_path, monkeypatch, caplog):
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        saved, day, yday = _cached_scan_and_a_refetch(tmp_path, monkeypatch, "yesterday")
    assert saved["closed"] == [] and [p["symbol"] for p in saved["open"]] == ["STOPME"]
    row = saved["open"][0]
    assert row["status"] == "open" and row["stop"] == 96.0 and not row.get("exits")
    # still PRICED off the refetched frame, as on a listed closure: marked, not managed
    assert row["last_mark"] == 95.0 and row["last_mark_day"] == yday
    assert any("no price bar dated " + day in m for m in caplog.messages)
    assert saved["no_bar"]["runs"] == 1 and saved["no_bar"]["day"] == day


def test_nothing_between_the_session_gate_and_the_rule_reads_the_gate():
    """The proof the move rests on, held as a pin: from the line that sets
    is_open to the line that judges the rule, run_market never reads is_open,
    so on a real closure the lines in between do what they always did."""
    import inspect
    src = inspect.getsource(vr.run_market)
    head, rest = src.split("is_open = market_open(market, now)", 1)
    between, after = rest.split("_no_bar_skip(book, market, frames, now) if is_open else None", 1)
    assert "is_open" not in between.replace("reads\n    # is_open", ""), \
        "something between the session gate and the no-bar rule now reads is_open"
    assert "frames = {**frames, **got}" in between, "the rule must be judged after the refetch merges in"
    assert "# 1) manage open positions" in after and "# 1) manage open positions" not in between


# ── 2. a label that is not a date ─────────────────────────────────────────────

def _nat_frame(close: float = 10.0) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-14"), pd.NaT])
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": 1e6}, index=idx)


def _junk_frames() -> dict:
    by_number = pd.DataFrame({"Close": [1.0, 2.0]})                       # a RangeIndex: 0, 1
    by_word = pd.DataFrame({"Close": [1.0, 2.0]}, index=["first", "garbage"])
    return {"NAT": _nat_frame(), "NUM": by_number, "WORD": by_word}


def test_a_frame_whose_newest_label_is_not_a_date_is_ignored_wherever_it_sits():
    day = dt.date(2026, 12, 29)
    old, new = _frame(dt.date(2026, 12, 24), 10.0), _frame(day, 10.0)
    for name, bad in _junk_frames().items():
        assert vr._last_bar_date(bad) is None, name
        # FIRST in the dict: this is the order that used to raise a TypeError
        assert vr.no_bar_today("asx", {"BAD": bad, "A": old}, day) is True, name
        assert vr.no_bar_today("asx", {"BAD": bad, "B": new}, day) is False, name
        assert vr.no_bar_today("asx", {"A": old, "BAD": bad}, day) is True, name
        # alone it is no readable frame at all: nothing to judge by, so no skip
        assert vr.no_bar_today("asx", {"BAD": bad}, day) is False, name
        assert vr._bars_today({"BAD": bad}, day) is None, name
    assert vr._last_bar_date(old) == dt.date(2026, 12, 24) and vr._last_bar_date(None) is None
    aware = _frame(day, 1.0)
    aware.index = aware.index.tz_localize("America/New_York")
    assert vr._last_bar_date(aware) == day


def test_a_run_with_such_a_frame_first_neither_fails_nor_trades(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    market, day = "nasdaq", "2026-12-15"
    now = _at(market, day, 11, 10)
    _write_market_book(tmp_path, market, open_=[_held(market, now.date())])
    uni = [{"symbol": s, "yf": s} for s in ("BADIDX", "STOPME")]
    frames = {"BADIDX": _nat_frame(), "STOPME": _frame(_prev_session(now.date()), 90.0)}
    assert list(frames)[0] == "BADIDX"
    with caplog.at_level(logging.WARNING, logger="vivek_run"):
        vr.run_market(market, [], frames, uni, now=now)            # raised TypeError before the fix
    saved = _saved(tmp_path, market)
    assert saved["closed"] == [] and saved["no_bar"]["runs"] == 1
    assert any("no price bar dated " + day in m for m in caplog.messages)


# ── 3. a close that is not a price ────────────────────────────────────────────

NOT_A_PRICE = [0.0, float("nan"), float("inf"), -5.0]


@pytest.mark.parametrize("bad", NOT_A_PRICE, ids=["zero", "nan", "inf", "negative"])
def test_a_close_that_is_not_a_price_leaves_the_row_open_and_unpriced(bad, tmp_path, monkeypatch, caplog):
    """Three in-session runs on the print mark-sanity used to accept on the
    third (config.VIVEK_MARK_SANITY_ACCEPT_RUNS) and close at, then a real
    price: the row is managed again as if nothing had happened."""
    assert int(config.VIVEK_MARK_SANITY_ACCEPT_RUNS) == 3
    _enable(monkeypatch, tmp_path)
    market, day = "nasdaq", "2026-12-15"
    start = _held(market, dt.date.fromisoformat(day))
    _write_market_book(tmp_path, market, open_=[start])
    uni = [{"symbol": s, "yf": s} for s in ("STOPME", "OTHER")]
    for n, hh in enumerate((11, 13, 15), start=1):
        now = _at(market, day, hh, 10)
        frames = {"STOPME": _frame(now.date(), bad), "OTHER": _frame(now.date(), 50.0)}
        with caplog.at_level(logging.WARNING, logger="vivek_run"):
            caplog.clear()
            vr.run_market(market, [], frames, uni, now=now)
        saved = _saved(tmp_path, market)
        assert saved["closed"] == [], f"run {n}: the row was closed on a print that is not a price"
        row = saved["open"][0]
        assert row["status"] == "open" and row["unpriced_runs"] == n
        assert row["last_mark"] == 100.0 and row["stop"] == 96.0 and not row.get("exits")
        assert "suspect_price_runs" not in row and "suspect_price" not in row, \
            "the print reached mark-sanity, which accepts it on the third run"
        assert "unreal_r" not in row
        assert saved["guard"][market]["unpriced"] == ["STOPME"], "the loss guard must count it unpriced"
        assert "no_bar" not in saved, "the frame HAS a bar for the day: this is not a no-bar skip"
        said = [m for m in caplog.messages if "[bad_price]" in m]
        assert len(said) == 1 and "STOPME" in said[0] and "UNPRICED" in said[0] and said[0].isascii()
    assert any("NO price for 3 consecutive runs" in m for m in caplog.messages)
    now = _at(market, "2026-12-16", 11, 10)
    vr.run_market(market, [], {"STOPME": _frame(now.date(), 101.0), "OTHER": _frame(now.date(), 50.0)},
                  uni, now=now)
    row = _saved(tmp_path, market)["open"][0]
    assert row["last_mark"] == 101.0 and "unpriced_runs" not in row and row["unreal_r"] == 0.25


def test_a_real_price_is_untouched_by_the_check(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    market = "nasdaq"
    now = _at(market, "2026-12-15", 11, 10)
    _write_market_book(tmp_path, market, open_=[_held(market, now.date()), _held(market, now.date(), "TINY")])
    uni = [{"symbol": s, "yf": s} for s in ("STOPME", "TINY")]
    # 101.37 for one, and the smallest positive float for the other: a price, however small
    frames = {"STOPME": _frame(now.date(), 101.37), "TINY": _frame(now.date(), 5e-324)}
    with caplog.at_level(logging.WARNING, logger="vivek_run"):
        vr.run_market(market, [], frames, uni, now=now)
    saved = _saved(tmp_path, market)
    row = {p["symbol"]: p for p in saved["open"]}["STOPME"]
    assert row["last_mark"] == 101.37 and "unpriced_runs" not in row
    assert not any("[bad_price]" in m for m in caplog.messages), "a positive finite close is a price"
    assert saved["guard"][market]["unpriced"] == []


# ── 4. a skip is counted and said ─────────────────────────────────────────────

def _skip_run(tmp_path, market, now, close=90.0, with_bar=False, dry_run=None):
    """One real run over the held STOPME (stop 96) on a FRESH download whose
    newest bar is the previous session's (or today's, `with_bar`), at `close`."""
    last = now.date() if with_bar else _prev_session(now.date())
    uni = [{"symbol": s, "yf": s + config.MARKETS[market].suffix} for s in ("STOPME", "OTHER")]
    frames = {u["yf"]: _frame(last, close if u["symbol"] == "STOPME" else 50.0) for u in uni}
    return vr.run_market(market, [], frames, uni, now=now, dry_run=dry_run)


def test_each_skip_is_counted_on_the_markets_own_book_and_a_bar_clears_it(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    market = "nasdaq"
    _write_market_book(tmp_path, market, open_=[_held(market, dt.date(2026, 12, 14))])
    first = "2026-12-14T16:10:00Z"                         # Mon 11:10 in New York
    for n, (day, hh) in enumerate([("2026-12-14", 11), ("2026-12-14", 13), ("2026-12-14", 15),
                                   ("2026-12-15", 11)], start=1):          # the fourth is a SECOND day
        now = _at(market, day, hh, 10)
        with caplog.at_level(logging.WARNING, logger="vivek_run"):
            caplog.clear()
            bk = _skip_run(tmp_path, market, now)
        saved = _saved(tmp_path, market)
        assert saved["no_bar"] == {"market": market, "day": day, "runs": n, "first": first,
                                   "last": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
        assert saved["closed"] == [] and saved["open"][0]["stop"] == 96.0
        # top level of THIS market's file only: never in a row, never in what the pages read
        assert "no_bar" not in json.dumps(saved["open"]) and "no_bar" not in json.dumps(bk)
        for derived in ("vivek_bot_book.json", "public_book.json"):
            assert "no_bar" not in (tmp_path / derived).read_text(encoding="utf-8"), derived
        assert vr.verify_books(head=False) == [], "the book verifier must tolerate the record"
        said = [m for m in caplog.messages if "no price bar dated " + day in m]
        assert len(said) == 1 and said[0].isascii()
        assert f"in-session run {n} in a row" in said[0] and f"the first was {first}" in said[0]
        assert "nothing is opened, closed or time-stopped" in said[0]
        note = vr.no_bar_note(market)
        assert note == (f"NASDAQ has no price bar for {day}: {n} in-session run{'' if n == 1 else 's'} "
                        f"in a row found none (the first at {first}), nothing opened, closed or "
                        f"time-stopped") and note.isascii()
    assert not _mfile(tmp_path, "asx").exists(), "a run writes only its own market's file"
    # ... and the first in-session run WITH a bar ends it and books what was waiting
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        caplog.clear()
        _skip_run(tmp_path, market, _at(market, "2026-12-15", 13, 10), with_bar=True)
    saved = _saved(tmp_path, market)
    assert "no_bar" not in saved and vr.no_bar_note(market) is None
    assert saved["open"] == [] and saved["closed"][0]["exit_reason"] == "stop"
    assert saved["closed"][0]["exit_date"] == "2026-12-15"
    assert any("a price bar for the day is back after 4 in-session run(s)" in m for m in caplog.messages)
    assert vr.verify_books(head=False) == []


def test_the_day_is_the_markets_own_date_and_the_stamps_are_utc(tmp_path, monkeypatch):
    """The one time the rule would have fired in the count that came before it:
    an ASX scan early in the bot's window, before any name has traded. In
    Sydney that is still the day BEFORE on the UTC calendar."""
    _enable(monkeypatch, tmp_path)
    market = "asx"
    now = _at(market, "2026-12-23", 10, 18)
    _write_market_book(tmp_path, market, open_=[_held(market, now.date())])
    _skip_run(tmp_path, market, now)
    assert _saved(tmp_path, market)["no_bar"] == {
        "market": "asx", "day": "2026-12-23", "runs": 1,
        "first": "2026-12-22T23:18:00Z", "last": "2026-12-22T23:18:00Z"}
    # the next scan has the day's bar: the record is gone before the watchdog's first line
    _skip_run(tmp_path, market, _at(market, "2026-12-23", 11, 10), close=99.0, with_bar=True)
    saved = _saved(tmp_path, market)
    assert "no_bar" not in saved and [p["symbol"] for p in saved["open"]] == ["STOPME"]


RECORD = {"market": "nasdaq", "day": "2026-12-24", "runs": 2,
          "first": "2026-12-24T18:10:00Z", "last": "2026-12-24T20:10:00Z"}

# (day, hour in New York, why the run is not in session); frames end the day before
NOT_IN_SESSION = [("2026-12-26", 12, "a Saturday"),
                  ("2026-12-25", 12, "a listed closure, Christmas Day"),
                  ("2026-12-23", 17, "after the bot's window on an ordinary day"),
                  ("2026-12-23", 8, "before it")]


@pytest.mark.parametrize("seed", [None, RECORD], ids=["no record", "a record"])
@pytest.mark.parametrize("day,hh,why", NOT_IN_SESSION, ids=[w for _, _, w in NOT_IN_SESSION])
def test_a_run_outside_the_session_neither_writes_nor_clears_the_record(day, hh, why, seed,
                                                                         tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    market = "nasdaq"
    book = {"version": 2, "mode": "paper", "market": market,
            "open": [_held(market, dt.date.fromisoformat(day))], "closed": []}
    if seed:
        book["no_bar"] = dict(seed)
    _mfile(tmp_path, market).write_text(json.dumps(book), encoding="utf-8")
    now = _at(market, day, hh, 0)
    uni = [{"symbol": "STOPME", "yf": "STOPME"}]
    frames = {"STOPME": _frame(now.date() - dt.timedelta(days=1), 90.0)}     # no bar dated today
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        vr.run_market(market, [], frames, uni, now=now)
    saved = _saved(tmp_path, market)
    assert saved.get("no_bar") == seed, why
    assert saved["closed"] == [] and vr.no_bar_note(market) is None, why
    assert not any("no price bar dated" in m for m in caplog.messages), why


def test_a_run_with_no_readable_frame_leaves_the_record_and_the_rule_switched_off_clears_it(
        tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    market = "nasdaq"
    now = _at(market, "2026-12-15", 11, 10)
    uni = [{"symbol": "STOPME", "yf": "STOPME"}]

    def run(frames):
        book = {"version": 2, "mode": "paper", "market": market, "open": [], "closed": [],
                "no_bar": dict(RECORD)}
        _mfile(tmp_path, market).write_text(json.dumps(book), encoding="utf-8")
        vr.run_market(market, [], frames, uni, now=now)
        return _saved(tmp_path, market).get("no_bar")

    assert run({}) == RECORD and run({"STOPME": None}) == RECORD      # nothing to judge by
    assert run({"STOPME": _frame(now.date(), 100.0)}) is None         # a bar for the day
    stale = {"STOPME": _frame(now.date() - dt.timedelta(days=1), 100.0)}
    assert run(stale)["runs"] == RECORD["runs"] + 1                   # still skipping: counted on
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    assert run(stale) is None, "with the rule off nothing is being skipped, so nothing is recorded"


def test_a_record_that_cannot_be_read_starts_the_count_again(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    market = "nasdaq"
    now = _at(market, "2026-12-15", 11, 10)
    at = "2026-12-15T16:10:00Z"
    for junk in ("yes", 7, [], {"runs": "many", "first": "2026-12-14T16:10:00Z"},
                 # a `first` that is no time: the watchdog cannot date the record, so
                 # carrying it would keep the alarm quiet for the whole episode
                 {"runs": 3, "first": None}, {"runs": 3, "first": "garbage"}, {"runs": 3, "first": ""},
                 {"runs": 3, "first": 1734300000}, {"runs": 3, "first": "2026-13-45T99:99:99Z"}, {"runs": 3},
                 {"runs": -2, "first": "2026-12-14T16:10:00Z"},
                 {"runs": float("inf"), "first": "2026-12-14T16:10:00Z"},
                 {"runs": float("nan"), "first": "2026-12-14T16:10:00Z"},
                 {"runs": [3], "first": "2026-12-14T16:10:00Z"}):
        book = {"version": 2, "mode": "paper", "market": market, "open": [], "closed": [], "no_bar": junk}
        _mfile(tmp_path, market).write_text(json.dumps(book), encoding="utf-8")
        _skip_run(tmp_path, market, now)
        rec = _saved(tmp_path, market)["no_bar"]
        assert rec == {"market": market, "day": "2026-12-15", "runs": 1, "first": at, "last": at}, junk


def test_a_dry_run_says_it_and_saves_nothing(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    market = "asx"
    now = _at(market, "2026-12-23", 11, 12)
    _write_market_book(tmp_path, market, open_=[_held(market, now.date())])
    before = _mfile(tmp_path, market).read_bytes()
    _skip_run(tmp_path, market, now, dry_run=True)
    assert _mfile(tmp_path, market).read_bytes() == before
    assert "ASX has no price bar for 2026-12-23: 1 in-session run in a row" in vr.no_bar_note(market)
    _skip_run(tmp_path, market, now, with_bar=True, dry_run=True)       # the note is the LAST run's only
    assert vr.no_bar_note(market) is None


def test_a_hand_close_keeps_the_record(tmp_path, monkeypatch):
    """close_bot_position loads the canonical file whole and writes it back
    whole, so an emergency close in the middle of a no-bar episode does not
    reset the count the watchdog is reading."""
    _enable(monkeypatch, tmp_path)
    market = "nasdaq"
    book = {"version": 2, "mode": "paper", "market": market, "closed": [], "no_bar": dict(RECORD),
            "open": [_held(market, dt.date(2026, 12, 24))]}
    _mfile(tmp_path, market).write_text(json.dumps(book), encoding="utf-8")
    assert vr.close_bot_position("STOPME", market, 97.0, day="2026-12-24") is not None
    saved = _saved(tmp_path, market)
    assert saved["no_bar"] == RECORD and saved["open"] == [] and len(saved["closed"]) == 1
    assert vr.verify_books(head=False) == []


def test_crypto_never_gets_a_record(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    now = dt.datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    uni = [{"symbol": "BTC", "yf": "BTC-USD"}]
    vr.run_market("crypto", [], {"BTC-USD": _frame(now.date() - dt.timedelta(days=2), 100.0)}, uni, now=now)
    assert "no_bar" not in _saved(tmp_path, "crypto") and vr.no_bar_note("crypto") is None


# ── the scan's own bot line ────────────────────────────────────────────────────

@pytest.fixture()
def scan_main(tmp_path, monkeypatch):
    """scanner.run.main() for NASDAQ with the network and the heavy layers
    stubbed out (the harness tests/test_run_bot_failure.py drives it with)."""
    uni = [{"symbol": "AAA", "name": "Alpha", "yf": "AAA", "sector": ""}]
    monkeypatch.setattr(runmod, "load_universe", lambda m, full=True: list(uni))
    monkeypatch.setattr(runmod, "identity_kwargs", lambda *a, **k: {})
    monkeypatch.setattr(runmod, "fetch", lambda m, t, **k: ({"AAA": pd.DataFrame({"Close": [1.0]})}, {}))
    monkeypatch.setattr(runmod, "merge_with_cache",
                        lambda m, fresh, t, **k: (dict(fresh), {"fresh": 1, "reused": 0}))
    monkeypatch.setattr(runmod, "tag_sources", lambda *a, **k: None)
    monkeypatch.setattr(runmod, "_scan_health", lambda *a, **k: 0)
    monkeypatch.setattr(runmod, "download", lambda *a, **k: {})

    def fake_scan(market_key, **kw):
        return {"market": market_key, "schema_version": config.VIVEK_SCHEMA_VERSION,
                "generated_at": "2026-12-14T16:10:00+00:00", "scanned": 1,
                "universe_size": 1, "results": [], "prices": {"AAA": 1.0}, "price_age": {}}
    monkeypatch.setattr(scan, "scan_vivek_market", fake_scan)
    from scanner import funnelhistory, history_archive, sectors
    monkeypatch.setattr(funnelhistory, "append", lambda *a, **k: None)
    monkeypatch.setattr(history_archive, "update", lambda *a, **k: {})
    monkeypatch.setattr(sectors, "fetch", lambda: {"markets": {"asx": {"sectors": []},
                                                              "us": {"sectors": []}}})
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", True)
    # the listed-closure note beside it reads the REAL clock: off, or the exact
    # lines below would grow a sentence on Christmas Day
    monkeypatch.setattr(vr, "shut_all_day", lambda market, now=None: None)
    monkeypatch.setattr(sys, "argv", ["scanner.run", "--market", "nasdaq", "--out", str(tmp_path)])
    return tmp_path


def _a_run_that(monkeypatch, note):
    """Stand in for run_market: one open row, and the note a skipping run leaves."""
    def fake(market, *a, **k):
        vr.LAST_NO_BAR.pop(market, None)
        if note:
            vr.LAST_NO_BAR[market] = dict(note)
        return {"open": [{"market": market, "direction": "long"}]}
    monkeypatch.setattr(vr, "run_market", fake)


def test_the_scan_bot_line_says_how_many_runs_found_no_bar(scan_main, monkeypatch, capsys):
    note = {"market": "nasdaq", "day": "2026-12-14", "runs": 3,
            "first": "2026-12-14T16:10:00Z", "last": "2026-12-14T20:10:00Z"}
    _a_run_that(monkeypatch, note)
    runmod.main()
    out = capsys.readouterr().out
    assert ("  bot book: 1 open | 0 short | NASDAQ has no price bar for 2026-12-14: 3 in-session "
            "runs in a row found none (the first at 2026-12-14T16:10:00Z), nothing opened, closed "
            "or time-stopped\n") in out
    out.encode("ascii")
    _a_run_that(monkeypatch, None)                     # every other run reads as it always has
    runmod.main()
    out = capsys.readouterr().out
    assert "  bot book: 1 open | 0 short\n" in out and "no price bar" not in out


def test_a_failure_in_the_no_bar_wording_never_fails_a_bot_run_that_worked(scan_main, monkeypatch, capsys):
    _a_run_that(monkeypatch, None)

    def boom(market):
        raise KeyError("display helper blew up")
    monkeypatch.setattr(vr, "no_bar_note", boom)
    runmod.main()                                      # no SystemExit
    out = capsys.readouterr().out
    assert "  bot book: 1 open | 0 short\n" in out and "FAILED" not in out
