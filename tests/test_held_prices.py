"""Held shares whose price quietly stops coming (2026-12-22). REPORT ONLY.

Two ways a held row can look priced on every run and not be:

  * it has STOPPED TRADING. Yahoo fills each past day with a flat bar of volume
    0 and gives none for the current one, so every run marks the row at the last
    price it traded at. PPC did from 17 Dec 2026, and the journal blamed the
    scan. The run now stamps the day it last traded (`last_trade_day`), the
    watchdog warns (`no_trade_<market>`, never red) and the journal's badge
    reads it (test/journal_stale.test.js);
  * the feed serves MOST held names an older bar while one name anywhere has a
    fresh one, so the whole-market rule never fires: `behind_<market>`. The
    counts below are the ones the bot's own book recorded.

Nothing here may move a stop, a target, a time stop or a fill, and the first
test proves it. No date is the real one and nothing reaches the network.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner import watchdog as wd
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import _enable, _held, _mfile, _write_market_book

pytestmark = pytest.mark.risk

UTC = dt.timezone.utc


def _at(market: str, day: str, clock: str) -> dt.datetime:
    zone = {"asx": "Australia/Sydney", "nasdaq": "America/New_York"}.get(market, "UTC")
    return dt.datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=ZoneInfo(zone))


# ── 1 · the row stamp, through the real run ───────────────────────────────────

def _bars(*bars) -> pd.DataFrame:
    """(day, close, volume) -> a daily frame, flat on each day."""
    close = [float(c) for _, c, _ in bars]
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": [v for _, _, v in bars]},
                        index=pd.DatetimeIndex([pd.Timestamp(d) for d, _, _ in bars]))


BEFORE = [("2026-12-14", 1.75, 9e5), ("2026-12-15", 1.88, 8e5), ("2026-12-16", 1.85, 12_328_119)]


def _ppc(**kw) -> dict:
    row = _held("PPC", notional=2_500.0, entry=1.77, stop=1.3543, tp1=1.9577, tp2=2.6171, tp3=3.2485,
                risk=0.4157, entry_date="2026-12-11", timeframe="3D", entry_type="reclaim",
                last_mark=1.88, last_mark_day="2026-12-15")
    return {**row, **kw}


def _run(folder, day: str, bars, clock="11:10", market="asx", yf="PPC.AX") -> dict:
    """One run of `market` on `day`, with another name that HAS that day's bar
    (so the market itself is open). Returns the saved book."""
    held = yf.split(".")[0].split("-")[0]
    frames = {yf: bars, "TNE.AX": _bars((day, 30.0, 1e6))}
    uni = [{"symbol": held, "yf": yf}, {"symbol": "TNE", "yf": "TNE.AX"}]
    vr.run_market(market, [], frames, uni, now=_at(market, day, clock))
    return json.loads(_mfile(folder, market).read_text(encoding="utf-8"))


def _halted_to(day: str) -> list:
    """PPC's own feed as a run on `day` gets it: a flat bar of volume 0 for each
    past session since 16 Dec, and none for the day itself."""
    d, out = dt.date(2026, 12, 17), list(BEFORE)
    while d < dt.date.fromisoformat(day):
        if d.weekday() < 5 and d.isoformat() not in config.MARKET_HOLIDAYS["asx"]:
            out.append((d.isoformat(), 1.85, 0))
        d += dt.timedelta(days=1)
    return out


def test_a_halted_share_carries_the_day_it_last_traded_until_it_trades_again(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_ppc()])
    seen = []
    for day, bars in (("2026-12-16", BEFORE),                       # it traded
                      ("2026-12-17", _halted_to("2026-12-17")),     # no bar for the day: late, or halted
                      ("2026-12-18", _halted_to("2026-12-18")),     # the 17th came back with volume 0
                      ("2026-12-21", _halted_to("2026-12-21")),
                      ("2026-12-22", _halted_to("2026-12-22"))):
        (row,) = _run(tmp_path, day, _bars(*bars))["open"]
        seen.append((day[-2:], row.get("last_trade_day"), row["last_mark"], row["last_mark_day"][-2:]))
        assert "unpriced_runs" not in row, "the book calls it priced, which is why the stamp is needed"
    assert seen == [("16", None, 1.85, "16"), ("17", None, 1.85, "16"), ("18", "2026-12-16", 1.85, "17"),
                    ("21", "2026-12-16", 1.85, "18"), ("22", "2026-12-16", 1.85, "21")]
    # it trades again: the stamp goes with that run
    (row,) = _run(tmp_path, "2026-12-23", _bars(*_halted_to("2026-12-23"), ("2026-12-23", 1.70, 4e6)))["open"]
    assert "last_trade_day" not in row and (row["last_mark"], row["last_mark_day"]) == (1.7, "2026-12-23")


def test_the_stamp_moves_no_stop_no_time_stop_and_no_price(tmp_path, monkeypatch):
    """The same feed to the time stop's day and through a stop, with the stamp
    and without it: every other field of every row is the same. The row the time
    stop closes keeps the stamp, since its exit price was that day's."""
    def drive(folder):
        folder.mkdir()
        _enable(monkeypatch, folder)
        _write_market_book(folder, "asx", open_=[_ppc(), _ppc(id="LOW-1", symbol="LOW", stop=1.9, risk=0.2)])
        books = []
        for day in ("2026-12-18", "2026-12-22", "2027-01-08", "2027-01-11"):
            halted = _bars(*_halted_to(day))
            frames = {"PPC.AX": halted, "LOW.AX": halted, "TNE.AX": _bars((day, 30.0, 1e6))}
            uni = [{"symbol": s, "yf": s + ".AX"} for s in ("PPC", "LOW", "TNE")]
            vr.run_market("asx", [], frames, uni, now=_at("asx", day, "11:10"))
            books.append(json.loads(_mfile(folder, "asx").read_text(encoding="utf-8")))
        return books

    stamped = drive(tmp_path / "with")
    monkeypatch.setattr(vr, "_stamp_last_trade", lambda *a, **k: None)
    plain = drive(tmp_path / "without")

    exits = {t["symbol"]: t for t in stamped[-1]["closed"]}
    # hc4-4 (owner, 24 Dec 2026, item 14): a sale needs the share's own bar. On
    # 18 Dec LOW had gone one full session without a trade, so its stop waited;
    # by 22 Dec it was three, and the due stop was booked at the last traded
    # price with the mark. PPC's time stop on 11 Jan goes the same way.
    assert (exits["LOW"]["exit_reason"], exits["LOW"]["exit_date"]) == ("stop", "2026-12-22")
    assert exits["LOW"]["stale_close"] == {"price_date": "2026-12-16", "sessions": 3}
    assert exits["PPC"]["stale_close"]["price_date"] == "2026-12-16"
    assert (exits["PPC"]["exit_reason"], exits["PPC"]["exit_date"], exits["PPC"]["exit_price"],
            exits["PPC"]["last_trade_day"]) == ("time", "2027-01-11", 1.85, "2026-12-16")
    clock = ("updated_at", "closed_at")
    for a, b in zip(stamped, plain):
        a, b = copy.deepcopy(a), copy.deepcopy(b)
        for row in a["open"] + a["closed"]:
            assert row.pop("last_trade_day") == "2026-12-16"
        for book in (a, b):
            for thing in [book] + book["open"] + book["closed"]:
                for k in clock:
                    thing.pop(k, None)
        assert a == b


# what the newest bars look like, and what the row is stamped with
SHAPES = [
    ("a whole session with no trade", [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, 0)], "2026-12-21"),
    ("an integer volume column", [("2026-12-21", 1.9, 500), ("2026-12-22", 1.9, 0)], "2026-12-21"),
    ("it traded in the run's own session",
     [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, 0), ("2026-12-23", 1.8, 10)], None),
    ("no trade YET in the run's own session", [("2026-12-22", 1.9, 5e5), ("2026-12-23", 1.9, 0)], None),
    ("... but none in the one before it either",
     [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, 0), ("2026-12-23", 1.9, 0)], "2026-12-21"),
    ("only late: the newest bar traded", [("2026-12-21", 1.9, 5e5)], None),
    ("a volume that cannot be read", [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, float("nan"))], None),
    ("... or is missing", [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, None)], None),
    ("... or is words", [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, "n/a")], None),
    ("... or below zero", [("2026-12-21", 1.9, 5e5), ("2026-12-22", 1.9, -1)], None),
    ("an unreadable volume between the two",
     [("2026-12-18", 1.9, 5e5), ("2026-12-21", 1.9, float("nan")), ("2026-12-22", 1.9, 0)], None),
    ("a feed that never gives this name a volume", [("2026-12-21", 1.9, 0), ("2026-12-22", 1.9, 0)], None),
]


@pytest.mark.parametrize("bars,want", [s[1:] for s in SHAPES], ids=[s[0] for s in SHAPES])
def test_what_counts_as_not_trading(bars, want):
    for before in ({}, {"last_trade_day": "2026-12-01"}):              # a stamp that no longer holds goes
        row = dict(before)
        vr._stamp_last_trade(row, _bars(*bars), "asx", "2026-12-23")
        assert row == ({"last_trade_day": want} if want else {})


def test_a_day_the_market_was_shut_is_not_a_session_without_a_trade():
    """A feed that writes a flat bar for Christmas Day must not call the whole
    book halted on Tuesday morning; the 24th, a session, still counts."""
    shut = [("2026-12-25", 1.9, 0), ("2026-12-26", 1.9, 0), ("2026-12-28", 1.9, 0)]
    row: dict = {}
    vr._stamp_last_trade(row, _bars(("2026-12-24", 1.9, 5e5), *shut), "asx", "2026-12-29")
    assert row == {}
    vr._stamp_last_trade(row, _bars(("2026-12-23", 1.9, 5e5), ("2026-12-24", 1.9, 0), *shut), "asx", "2026-12-29")
    assert row == {"last_trade_day": "2026-12-23"}


def test_no_frame_no_volume_column_and_no_bars_stamp_nothing():
    for frame in (None, _bars(*BEFORE).drop(columns="Volume"), _bars(*BEFORE).iloc[:0]):
        row: dict = {}
        vr._stamp_last_trade(row, frame, "asx", "2026-12-23")
        assert row == {}


def test_crypto_is_outside_it(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "crypto", open_=[_ppc(market="crypto")])
    bars = _bars(("2026-12-20", 1.85, 5e5), ("2026-12-21", 1.85, 0), ("2026-12-22", 1.85, 0))
    (row,) = _run(tmp_path, "2026-12-22", bars, market="crypto", yf="PPC-USD")["open"]
    assert row["last_mark_day"] == "2026-12-22" and "last_trade_day" not in row


def test_a_run_with_no_price_leaves_the_stamp_as_it_was(tmp_path, monkeypatch):
    """The last run that saw the name saw it halted; one that saw nothing at
    all has no better answer (unpriced_<market> speaks for that one)."""
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_ppc(last_trade_day="2026-12-16")])
    monkeypatch.setattr("scanner.data.fetch", lambda *a, **k: ({}, []))
    (row,) = _run(tmp_path, "2026-12-22", None)["open"]
    assert row["unpriced_runs"] == 1 and row["last_trade_day"] == "2026-12-16"


def test_a_stamp_that_breaks_never_costs_the_run_its_book(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_ppc()])
    monkeypatch.setattr(vr, "_stamp_last_trade", lambda *a, **k: 1 / 0)
    (row,) = _run(tmp_path, "2026-12-16", _bars(*BEFORE))["open"]
    assert row["last_mark"] == 1.85
    assert any("last-trade stamp skipped for PPC-1" in r.getMessage() for r in caplog.records)


# ── 2 · the watchdog, off a saved book ────────────────────────────────────────

def _book(market: str, rows: list, day: str, clock: str, **kw) -> dict:
    return {"version": 2, "mode": "paper", "market": market, "open": rows, "closed": [],
            "updated_at": _at(market, day, clock).astimezone(UTC).isoformat(timespec="seconds"), **kw}


def _tree(root, books: dict):
    (root / "journal").mkdir(parents=True, exist_ok=True)
    for market, book in books.items():
        (root / "journal" / f"vivek_bot_book.{market}.json").write_text(
            book if isinstance(book, str) else json.dumps(book), encoding="utf-8")
    return root


def _found(root, seen: dt.datetime | None = None) -> dict:
    """The findings; `seen` = when the watchdog first saw `behind` open."""
    state = {f"behind_{m}": {"first": seen.astimezone(UTC).isoformat()} for m in ("asx", "nasdaq")} if seen else None
    return {f["key"]: f for f in wd.probe_held_prices(root, state=state)}


# (market, last trade, the latest run, sessions without a trade in between)
QUIET = [
    ("asx", "2026-12-16", ("2026-12-17", "15:10"), 0),
    ("asx", "2026-12-16", ("2026-12-18", "16:40"), 1),
    ("asx", "2026-12-16", ("2026-12-21", "11:10"), 2),            # over a weekend
    ("asx", "2026-12-16", ("2026-12-22", "16:45"), 3),            # PPC the night it was found
    ("asx", "2026-12-23", ("2026-12-29", "11:10"), 1),            # Christmas and Boxing Day add nothing
    ("asx", "2026-12-23", ("2026-12-30", "11:10"), 2),
    ("nasdaq", "2026-12-23", ("2026-12-28", "10:40"), 1),
    ("nasdaq", "2026-12-23", ("2026-12-28", "20:00"), 1),         # already the 29th in UTC
    ("asx", "2026-12-16", ("2027-03-10", "11:10"), 55),
]


@pytest.mark.parametrize("market,last,run,sessions", QUIET, ids=[f"{m} {a} -> {b[0]}" for m, a, b, _ in QUIET])
def test_a_share_with_no_trade_for_two_full_sessions_is_one_warning(market, last, run, sessions, tmp_path):
    assert config.WATCHDOG_NO_TRADE_SESSIONS == 2
    rows = [_ppc(market=market, last_trade_day=last, last_mark=1.85), _held("TNE", market=market)]
    found = _found(_tree(tmp_path, {market: _book(market, rows, *run)}))
    if sessions < 2:
        assert found == {}
        return
    f = found.pop(f"no_trade_{market}")
    assert found == {} and f["severity"] == "WARNING", "it needs his eyes, never an alarm at night"
    assert "1 held share(s) show no trade for 2 full sessions or more: PPC (last trade " in f["msg"]
    assert f"{sessions} sessions without one since, marked at 1.85)" in f["msg"]
    assert "TNE" not in f["msg"]


def test_the_no_trade_line_names_the_longest_first_and_says_what_to_do(tmp_path):
    rows = [_ppc(symbol="NEW", last_trade_day="2026-12-17", last_mark=3.2),
            _ppc(last_trade_day="2026-12-16", last_mark=1.85000002),              # the feed's own float on the live row
            _ppc(symbol="NUL", last_trade_day="2026-12-17", last_mark=None), _held("TNE", last_trade_day="junk")]
    (f,) = _found(_tree(tmp_path, {"asx": _book("asx", rows, "2026-12-22", "11:10")})).values()
    assert f["msg"].isascii()
    assert f["msg"].startswith(
        "ASX: 3 held share(s) show no trade for 2 full sessions or more: "
        "PPC (last trade Wed 16 Dec, 3 sessions without one since, marked at 1.85), "
        "NEW (last trade Thu 17 Dec, 2 sessions without one since, marked at 3.2), "
        "NUL (last trade Thu 17 Dec, 2 sessions without one since, marked at None). ")
    for said in ("its stop cannot be hit until it trades again", "a time stop would sell it at that price",
                 "look up its announcements", "the first run that sees a trade clears this", "Emergency close"):
        assert said in f["msg"], said


def test_a_share_whose_bars_simply_end_is_warned_about_too(tmp_path, monkeypatch):
    """The other way a feed drops a dead share: no flat bars, the series just
    ends. It is priced off its last bar on every run, so `unpriced_runs` never
    counts it, and it was the one shape nothing reported."""
    _enable(monkeypatch, tmp_path / "journal")
    (tmp_path / "journal").mkdir()
    _write_market_book(tmp_path / "journal", "asx", open_=[_ppc(), _held("TNE", entry=30.0, last_mark=30.0)])
    said = []
    for day in ("2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"):
        book = _run(tmp_path / "journal", day, _bars(*BEFORE))
        (row,) = [p for p in book["open"] if p["symbol"] == "PPC"]
        assert (row["last_mark_day"], row.get("unpriced_runs"), row.get("last_trade_day")) == ("2026-12-16", None, None)
        book["updated_at"] = _at("asx", day, "11:10").astimezone(UTC).isoformat()
        said.append(_found(_tree(tmp_path, {"asx": book})))
    assert [sorted(f) for f in said] == [[], [], ["no_trade_asx"], ["no_trade_asx"]]
    f = said[-1]["no_trade_asx"]
    assert f["severity"] == "WARNING"
    assert "PPC (last price bar Wed 16 Dec, 3 sessions without one since, marked at 1.85)" in f["msg"]


def test_bars_that_end_are_the_feeds_doing_while_the_feed_is_at_fault(tmp_path):
    """Eight of 24 names frozen for three sessions is behind_asx's to say, not
    eight shares that stopped trading; a stamped one still is. A row with no
    price at all is unpriced_asx's."""
    rows = _names(24, 8, "2026-12-22", "2026-12-16", also=("2026-12-17", "2026-12-18", "2026-12-21"))
    book = _book("asx", rows, "2026-12-22", "11:10")
    assert sorted(_found(_tree(tmp_path / "a", {"asx": book}))) == ["behind_asx"]
    unjudged: set = set()
    wd.probe_held_prices(tmp_path / "a", unjudged)
    assert "no_trade_asx" in unjudged and "behind_asx" not in unjudged, "it cannot be told, so an open one is not over"
    rows[0]["last_trade_day"] = "2026-12-16"
    f = _found(_tree(tmp_path / "b", {"asx": book}))["no_trade_asx"]
    assert "1 held share(s)" in f["msg"] and "N00 (last trade Wed 16 Dec" in f["msg"]
    gone = dict(book, open=_names(24, 24, "2026-12-22", "2026-12-16"), no_bar={"runs": 9})
    assert _found(_tree(tmp_path / "c", {"asx": gone})) == {}
    frozen = _names(24, 1, "2026-12-22", "2026-12-16")
    assert sorted(_found(_tree(tmp_path / "d", {"asx": dict(book, open=frozen)}))) == ["no_trade_asx"]
    frozen[0]["unpriced_runs"] = 20
    assert _found(_tree(tmp_path / "e", {"asx": dict(book, open=frozen)})) == {}


def test_a_hand_close_after_the_scans_died_adds_no_session_to_a_halt(tmp_path):
    """The close saves the book days after the last run looked at it. Nobody
    has looked since, so nothing is known of the days in between."""
    rows = _names(24, 0, "2026-12-17", "2026-12-16")
    rows[0]["last_trade_day"] = "2026-12-15"
    assert _found(_tree(tmp_path, {"asx": _book("asx", rows, "2026-12-22", "14:30")})) == {}


def _names(total: int, behind: int, day: str, was: str, ran: str | None = None, also: tuple = ()) -> list:
    """`total` held rows on `day`, the first `behind` of them last marked on `was`.
    A run marked the book on `was`, on `ran` (`day` unless said) and on `also`."""
    return [{"symbol": f"N{i:02d}", "last_mark": 1.0, "last_mark_day": was if i < behind else day,
             "day_marks": {d: 1.0 for d in (was, *also, ran or day)}} for i in range(total)]


# What the bot's own books recorded, run by run: how many of the open rows had no
# price from the day. 5 and 6 October are the throttled mornings it must catch;
# the rest are the worst ordinary runs of the 655 since 14 October.
HISTORY = [
    ("asx", ("2026-10-05", "13:55"), "2026-10-02", 24, 10, "WARNING"),
    ("asx", ("2026-10-06", "11:31"), "2026-10-05", 24, 9, "WARNING"),
    ("asx", ("2026-10-06", "13:13"), "2026-10-05", 24, 7, "WARNING"),
    ("asx", ("2026-10-06", "13:21"), "2026-10-05", 24, 6, "WARNING"),       # a quarter exactly
    ("asx", ("2026-10-06", "14:17"), "2026-10-05", 24, 4, None),            # it was passing
    ("asx", ("2026-12-14", "11:18"), "2026-12-11", 23, 2, None),            # the worst ordinary ASX run
    ("nasdaq", ("2026-10-26", "10:45"), "2026-10-23", 34, 2, None),         # the worst ordinary NASDAQ run
    ("asx", ("2026-12-22", "16:45"), "2026-12-21", 22, 1, None),            # PPC alone
    # before the scan window opens most names have no bar yet: judged on the day before
    ("asx", ("2026-10-05", "10:23"), "2026-10-02", 24, 21, None),
    ("asx", ("2026-09-25", "10:20"), "2026-09-24", 13, 12, None),
]


@pytest.mark.parametrize("market,run,was,total,behind,want", HISTORY,
                         ids=[f"{h[0]} {h[1][0]} {h[1][1]} {h[4]} of {h[3]}" for h in HISTORY])
def test_it_would_have_said_5_and_6_october_and_nothing_on_an_ordinary_day(
        market, run, was, total, behind, want, tmp_path):
    found = _found(_tree(tmp_path, {market: _book(market, _names(total, behind, run[0], was), *run)}))
    assert {k: f["severity"] for k, f in found.items()} == ({f"behind_{market}": want} if want else {})


def test_the_behind_line_says_who_and_how_long_in_plain_words(tmp_path):
    book = _book("asx", _names(24, 10, "2026-10-06", "2026-10-05"), "2026-10-06", "13:12")
    (f,) = _found(_tree(tmp_path, {"asx": book}), seen=_at("asx", "2026-10-06", "11:12")).values()
    assert f["msg"].isascii()
    assert f["msg"].startswith(
        "ASX: 10 of 24 held names had no price from Tue 6 Oct at the latest run (2026-10-06 02:12 UTC): "
        "N00, N01, N02, N03, N04, N05, N06, N07 and 2 more. That run tested their stops on an earlier day's "
        "price or not at all (2.0 hours of the market's own session since this was first seen, red past 3h). "
        "What to do: ")
    assert "clears on the first run with fewer than 6 behind" in f["msg"]


# (when the watchdog first saw it, the latest run, expected): eight of 24 behind on each
STOOD = [
    (None, ("2026-12-22", "11:10"), "WARNING"),                           # first look
    (None, ("2026-12-22", "16:10"), "WARNING"),                           # ... late in the day is still a first look
    (("2026-12-22", "16:15"), ("2026-12-22", "16:10"), "WARNING"),        # the same run looked at again
    (("2026-12-22", "11:15"), ("2026-12-22", "14:15"), "WARNING"),        # 3.0 hours exactly
    (("2026-12-22", "11:15"), ("2026-12-22", "14:16"), "CRITICAL"),
    (("2026-12-21", "15:20"), ("2026-12-22", "11:10"), "WARNING"),        # the night adds nothing: 1.6 hours
    (("2026-12-21", "15:20"), ("2026-12-22", "12:40"), "CRITICAL"),
    (("2026-12-18", "11:15"), ("2026-12-20", "12:00"), None),             # a run at the weekend: Friday's names all have Friday
    (("2026-12-24", "15:20"), ("2026-12-28", "16:00"), None),             # nor is there anything to be behind of on a shut day
    (("2026-12-24", "15:20"), ("2026-12-29", "11:10"), "WARNING"),        # and Friday and Monday, shut, add nothing
    (("2026-12-21", "11:15"), ("2026-12-22", "10:20"), "CRITICAL"),       # Monday's fault, still there before Tuesday opens
]


@pytest.mark.parametrize("seen,run,want", STOOD, ids=[f"{s and ' '.join(s)} -> {' '.join(r)}" for s, r, _ in STOOD])
def test_it_goes_red_once_it_has_been_seen_for_more_than_three_session_hours(seen, run, want, tmp_path):
    assert {"2026-12-25", "2026-12-28"} <= set(config.MARKET_HOLIDAYS["asx"])
    was = {"2026-12-20": "2026-12-18", "2026-12-28": "2026-12-24", "2026-12-29": "2026-12-24"}.get(run[0], "2026-12-18")
    rows = _names(24, 8, run[0], was, also=tuple(d for d in ("2026-12-21", "2026-12-24") if was < d < run[0]))
    root = _tree(tmp_path, {"asx": _book("asx", rows, *run)})
    found = _found(root, seen=_at("asx", *seen) if seen else None)
    assert found.get("behind_asx", {}).get("severity") == want


def test_a_quarter_of_a_small_book_is_not_enough_by_itself(tmp_path):
    assert (config.WATCHDOG_BEHIND_MIN_SHARE, config.WATCHDOG_BEHIND_MIN_NAMES) == (0.25, 3)
    for n, (total, behind, says) in enumerate([(4, 1, 0), (4, 2, 0), (8, 2, 0), (8, 3, 1), (3, 3, 1),
                                               (12, 3, 1), (13, 3, 0), (13, 4, 1), (0, 0, 0)]):
        book = _book("asx", _names(total, behind, "2026-12-22", "2026-12-21"), "2026-12-22", "11:30")
        assert len(_found(_tree(tmp_path / str(n), {"asx": book}))) == says, (total, behind)


def test_a_hand_close_is_not_a_run_that_found_no_prices(tmp_path):
    """A close saves the book, so its stamp says today with no price behind it.
    With the scan clock dead, every row would read as behind."""
    rows = _names(24, 24, "2026-12-22", "2026-12-21", ran="2026-12-21")
    assert _found(_tree(tmp_path / "a", {"asx": _book("asx", rows, "2026-12-22", "14:30")})) == {}
    rows[0]["day_marks"]["2026-12-22"] = 1.0                    # a run did mark the book that day
    assert _found(_tree(tmp_path / "b", {"asx": _book("asx", rows, "2026-12-22", "14:30")}))


def test_a_book_nobody_can_read_makes_no_finding_and_costs_no_other_market_its_own(tmp_path):
    good = _book("nasdaq", _names(24, 8, "2026-12-22", "2026-12-21"), "2026-12-22", "11:30")
    for i, junk in enumerate(["{", "[]", "null", "{}", json.dumps({"open": None, "updated_at": good["updated_at"]}),
                              json.dumps({"open": [], "updated_at": "soon"}), json.dumps({"open": []}),
                              json.dumps(dict(good, open=[{"day_marks": 7, "last_mark_day": 4}]))]):
        unjudged: set = set()
        root = _tree(tmp_path / str(i), {"asx": junk, "nasdaq": good})
        assert [f["key"] for f in wd.probe_held_prices(root, unjudged)] == ["behind_nasdaq"], junk
        assert unjudged == {"no_trade_asx", "behind_asx", "no_trade_nasdaq"}, junk
    unjudged = set()                                             # and one that is not there at all
    assert wd.probe_held_prices(_tree(tmp_path / "gone", {"nasdaq": good}), unjudged)
    assert unjudged == {"no_trade_asx", "behind_asx", "no_trade_nasdaq"}
    # rows with nothing readable on them are not behind, and crypto is never looked at
    odd = [{"symbol": "A"}, {"last_mark_day": None}, {"last_mark_day": "soon"}, "row", None]
    books = {"asx": _book("asx", odd, "2026-12-22", "11:30"),
             "crypto": _book("crypto", _names(9, 9, "2026-12-22", "2026-12-01"), "2026-12-22", "11:30")}
    assert _found(_tree(tmp_path / "odd", books)) == {}


# ── 3 · the watchdog's whole run ──────────────────────────────────────────────

@pytest.fixture
def watch(tmp_path, monkeypatch):
    """kill_switch.yml's watchdog, remembering between checks as its cache does:
    look(books, clock) -> ({key: severity}, the red runs raised, recovered)."""
    monkeypatch.setattr(wd, "probe_runs", lambda *a, **k: [])
    monkeypatch.setattr(wd, "probe_token", lambda *a, **k: [])
    monkeypatch.setattr(wd, "_dispatch", lambda *a, **k: [])
    monkeypatch.setenv("WATCHDOG_STATE", str(tmp_path / "state.json"))
    monkeypatch.setenv("WATCHDOG_RAISE", "1")
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "KILL_SWITCH_RESULT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(wd, "ROOT", tmp_path / "root")

    def mine(keys):
        return [k for k in keys if k.startswith(("no_trade_", "behind_"))]

    def look(book, day, clock):
        _tree(tmp_path / "root", {"asx": book})
        res = wd.run(now=_at("asx", day, clock).astimezone(UTC))
        found = {f["key"]: f["severity"] for f in res["findings"] if mine([f["key"]])}
        return found, mine(a["key"] for a in res["alarm"]), mine(res["recovered"])
    return look


def test_a_dead_scan_clock_adds_nothing_to_either(watch):
    """One throttled run at 11:31 and then no scan for days. That is
    scan_stale_asx's to say; these stay where the last run left them."""
    rows = _names(24, 9, "2026-10-06", "2026-10-05")
    rows[0]["last_trade_day"] = "2026-10-01"
    book = _book("asx", rows, "2026-10-06", "11:31")
    want = {"no_trade_asx": "WARNING", "behind_asx": "WARNING"}
    for day, clock in (("2026-10-06", "11:45"), ("2026-10-06", "16:00"), ("2026-10-09", "12:00")):
        assert watch(book, day, clock) == (want, [], [])


def _late(clock: str, behind: int = 9, **kw) -> dict:
    return _book("asx", _names(24, behind, "2026-12-22", "2026-12-21"), "2026-12-22", clock, **kw)


def test_one_odd_run_in_the_afternoon_is_a_warning_not_a_red_run(watch):
    """The names had the day's bar all morning, one run at 15:10 did not get it
    for nine of them, and the next one did. The book of that run looks the same
    as one that has been behind since the open: only the memory can tell."""
    assert watch(_late("14:10", behind=0), "2026-12-22", "14:15") == ({}, [], [])
    assert watch(_late("15:10"), "2026-12-22", "15:15") == ({"behind_asx": "WARNING"}, [], [])
    assert watch(_late("15:10"), "2026-12-22", "15:45") == ({"behind_asx": "WARNING"}, [], [])
    assert watch(_late("16:10", behind=0), "2026-12-22", "16:15") == ({}, [], ["behind_asx"])


def test_one_red_run_for_the_episode_even_through_a_book_nobody_could_read(watch, capsys):
    assert watch(_late("11:10"), "2026-12-22", "11:15") == ({"behind_asx": "WARNING"}, [], [])
    assert "9 of 24 held names had no price from Tue 22 Dec" in capsys.readouterr().out
    assert watch(_late("14:10"), "2026-12-22", "14:15") == ({"behind_asx": "WARNING"}, [], [])
    assert watch(_late("14:20"), "2026-12-22", "14:25") == ({"behind_asx": "CRITICAL"}, ["behind_asx"], [])
    assert watch("{", "2026-12-22", "14:45") == ({}, [], []), "unreadable is not recovered"
    assert watch(_late("14:20"), "2026-12-22", "14:50") == ({"behind_asx": "CRITICAL"}, [], [])
    # the feed goes altogether: no_bar_asx's own alarm, and this one neither ends nor repeats
    gone = {"market": "asx", "runs": 2, "first": "2026-12-22T04:10:00Z", "last": "2026-12-22T05:10:00Z"}
    assert watch(_late("15:10", 24, no_bar=gone), "2026-12-22", "15:15") == ({}, [], [])
    assert watch(_late("16:10"), "2026-12-22", "16:15") == ({"behind_asx": "CRITICAL"}, [], [])
    assert watch(_late("16:40", behind=2), "2026-12-22", "16:45") == ({}, [], ["behind_asx"])


def test_a_share_that_stopped_trading_never_raises_a_red_run_however_long_it_lasts(watch):
    rows = [_ppc(last_trade_day="2026-12-16", last_mark=1.85, last_mark_day="2027-03-09", day_marks={"2027-03-10": 1.85})]
    assert watch(_book("asx", rows, "2027-03-10", "11:10"), "2027-03-10", "11:15") == (
        {"no_trade_asx": "WARNING"}, [], [])
    rows[0].pop("last_trade_day")                                        # it traded
    assert watch(_book("asx", rows, "2027-03-10", "12:10"), "2027-03-10", "12:15") == ({}, [], ["no_trade_asx"])
