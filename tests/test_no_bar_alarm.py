"""`no_bar_<market>` -- a skipped session is LOUD (2026-12-22).

The bot treats a stock market's in-session run with no price bar dated today
as a shut market: nothing is opened, closed or time-stopped. Right for a
closure no calendar lists -- and exactly what a price feed that has stopped
returning the day's bar looks like, under which every stop sits untested
while every run is green and the book's updated_at keeps moving (so neither
scan_stale_<market> nor book_stale ever fires). The reviewer's probe drove
that feed for five sessions and nothing anywhere said so.

Now each skip is counted on the market's own book (tests/
test_no_bar_hardening.py) and the watchdog reads the count:

  * silent while the skipping has lasted under
    config.WATCHDOG_NO_BAR_WARN_SESSION_H hours of the market's own session;
  * a WARNING from there;
  * CRITICAL -- one red run per episode on kill_switch.yml -- once it has
    lasted more than config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H AND a second run
    has found the same. One skipped run with no run after it is a scan clock
    that stopped, and scan_stale_<market> goes red for that;
  * recovered when the first in-session run with a bar removes the record.

Hours are the watchdog's own market_session_hours, less the days
config.MARKET_HOLIDAYS lists (a run on one can neither add to the record nor
clear it): a second day counts, a night, a weekend and a listed closure do
not. No date here is the real one and nothing reaches the network.
"""
from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner import watchdog as wd
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import _enable, _mfile, _open_position, _write_market_book

pytestmark = pytest.mark.risk

UTC = dt.timezone.utc
RAISE = {"WATCHDOG_RAISE": "1"}                    # kill_switch.yml, the host that goes red


@pytest.fixture(autouse=True)
def _the_rule_is_on_and_no_note_is_carried(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", True)
    monkeypatch.setattr(vr, "_earnings_within", lambda *a, **k: False)   # NASDAQ's lookup is a network call
    vr.LAST_NO_BAR.clear()
    yield
    vr.LAST_NO_BAR.clear()


def _at(market: str, day: str, hh: int, mm: int) -> dt.datetime:
    y, m, d = (int(x) for x in day.split("-"))
    return dt.datetime(y, m, d, hh, mm, tzinfo=ZoneInfo(config.MARKETS[market].timezone))


def _z(t: dt.datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _frame(day: dt.date, close: float) -> pd.DataFrame:
    idx = pd.date_range(end=pd.Timestamp(day), periods=5, freq="D")
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": 1e6}, index=idx)


def _root(tmp_path, books: dict, saved_at: dt.datetime, combined: bool = True):
    """A repo tree the watchdog can read: each market's canonical book as
    given, stamped as saved at `saved_at`, and the derived combined view."""
    root = tmp_path / "root"
    (root / "journal").mkdir(parents=True, exist_ok=True)
    stamp = saved_at.astimezone(UTC).isoformat(timespec="seconds")
    for market, book in books.items():
        text = book if isinstance(book, str) else json.dumps(dict(book, updated_at=stamp))
        (root / "journal" / f"vivek_bot_book.{market}.json").write_text(text, encoding="utf-8")
    if combined:
        (root / "journal" / "vivek_bot_book.json").write_text(
            json.dumps({"open": [], "closed": [], "updated_at": stamp}), encoding="utf-8")
    return root


def _book(market: str, record=None) -> dict:
    book = {"version": 2, "mode": "paper", "market": market, "open": [], "closed": []}
    if record is not None:
        book["no_bar"] = record
    return book


def _record(market: str, first: dt.datetime, runs: int = 1, last: dt.datetime | None = None) -> dict:
    return {"market": market, "day": (last or first).strftime("%Y-%m-%d"), "runs": runs,
            "first": _z(first), "last": _z(last or first)}


def _no_bar(findings: list[dict]) -> list[dict]:
    return [f for f in findings if f["key"].startswith("no_bar_")]


def _severity(tmp_path, market: str, first: dt.datetime, now: dt.datetime, runs: int = 2) -> str | None:
    root = _root(tmp_path, {market: _book(market, _record(market, first, runs=runs))}, now)
    found = _no_bar(wd.probe_no_bar(root, now.astimezone(UTC)))
    assert len(found) <= 1
    if found:
        assert found[0]["key"] == f"no_bar_{market}"
    return found[0]["severity"] if found else None


# ── the reviewer's feed, end to end ───────────────────────────────────────────

def test_the_feed_with_no_bar_goes_from_a_record_to_a_warning_to_a_red_run_and_a_bar_clears_it(
        tmp_path, monkeypatch):
    """A fresh download that ends on the previous session, on ordinary NASDAQ
    sessions, with a held row whose stop the last close is through. Every
    in-session run skips. The watchdog (every half hour on kill_switch.yml)
    stays silent for the first session hour, warns, then goes red; the first
    run with a bar clears the record, books the stop and the finding recovers."""
    book_dir = tmp_path / "book"
    book_dir.mkdir()
    _enable(monkeypatch, book_dir)
    market = "nasdaq"
    pos = _open_position("STOPME", market)                 # entry 100, stop 96
    pos["entry_date"], pos["last_mark"] = "2026-12-10", 100.0
    _write_market_book(book_dir, market, open_=[pos])
    uni = [{"symbol": s, "yf": s} for s in ("STOPME", "OTHER")]
    state: dict = {}
    saved_at: list[dt.datetime] = []

    def run(day, hh, with_bar=False):
        now = _at(market, day, hh, 10)
        last = now.date() if with_bar else now.date() - dt.timedelta(days=1 if now.weekday() else 3)
        vr.run_market(market, [], {"STOPME": _frame(last, 90.0), "OTHER": _frame(last, 50.0)}, uni, now=now)
        saved_at[:] = [now]
        return json.loads(_mfile(book_dir, market).read_text(encoding="utf-8"))

    def look(day, hh, mm):
        """One watchdog pass on the committed book: (severity, alerted, recovered, red run)."""
        nonlocal state
        now = _at(market, day, hh, mm).astimezone(UTC)
        saved = json.loads(_mfile(book_dir, market).read_text(encoding="utf-8"))
        findings = wd.probe_content(_root(tmp_path, {market: saved}, saved_at[0]), now)
        # the probes that were there before are satisfied by the skipped run's own save
        assert not any(f["key"].startswith(("scan_stale", "book_stale")) for f in findings), findings
        state, to_alert, recovered = wd.reconcile(state, findings, now)
        alarm = wd.raise_alarm(state, findings, now, env=RAISE)
        mine = _no_bar(findings)
        assert len(mine) <= 1
        return (mine[0]["severity"] if mine else None, [f["key"] for f in _no_bar(to_alert)],
                [k for k in recovered if k.startswith("no_bar_")], [f["key"] for f in _no_bar(alarm)])

    key = "no_bar_nasdaq"
    saved = run("2026-12-14", 11)                                          # Mon 11:10: the first skip
    assert saved["no_bar"]["runs"] == 1 and saved["closed"] == []
    assert look("2026-12-14", 11, 15) == (None, [], [], [])                # 5 minutes in
    assert look("2026-12-14", 11, 45) == (None, [], [], [])
    assert look("2026-12-14", 12, 15) == ("WARNING", [key], [], [])        # 1.08 session hours: said, not red
    saved = run("2026-12-14", 13)
    assert saved["no_bar"]["runs"] == 2
    assert look("2026-12-14", 13, 15) == ("WARNING", [], [], [])           # the same episode: no repeat
    assert look("2026-12-14", 14, 15) == ("CRITICAL", [], [], [key])       # 3.08: the red run, at once
    assert look("2026-12-14", 14, 45) == ("CRITICAL", [], [], [])          # once per episode
    saved = run("2026-12-14", 15)
    assert saved["no_bar"]["runs"] == 3 and saved["open"][0]["stop"] == 96.0 and saved["closed"] == []
    assert look("2026-12-14", 15, 15) == ("CRITICAL", [], [], [])
    # Tuesday: the feed is back. The first in-session run has a bar.
    saved = run("2026-12-15", 11, with_bar=True)
    assert "no_bar" not in saved
    assert saved["open"] == [] and saved["closed"][0]["exit_reason"] == "stop"
    assert saved["closed"][0]["exit_date"] == "2026-12-15"
    assert look("2026-12-15", 11, 15) == (None, [], [key], [])             # recovered
    assert key not in state, "recovery must drop the entry, so a new episode goes red again"


def test_the_message_names_both_causes_in_plain_words(tmp_path):
    market = "nasdaq"
    first, last = _at(market, "2026-12-14", 11, 10), _at(market, "2026-12-14", 15, 10)
    root = _root(tmp_path, {market: _book(market, _record(market, first, runs=3, last=last))}, last)
    (f,) = wd.probe_no_bar(root, _at(market, "2026-12-14", 15, 15).astimezone(UTC))
    assert (f["key"], f["severity"]) == ("no_bar_nasdaq", "CRITICAL")
    msg = f["msg"]
    assert msg.isascii(), "scanner logs are ASCII-only (cp1252 consoles)"
    assert msg.startswith("NASDAQ: 3 in-session bot run(s) in a row found no price bar for the day")
    assert "first 2026-12-14 16:10 UTC, latest 2026-12-14 20:10 UTC" in msg
    assert "4.1 hours of its own trading session" in msg
    assert f"red past {config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H:.0f}h" in msg
    assert "nothing is opened, closed or time-stopped while it lasts" in msg
    # cause one, and what to do about it
    assert "the market is shut on a day the closure table does not list" in msg
    assert "add the date to config.MARKET_HOLIDAYS in scanner/config.py" in msg
    # cause two, and what it costs
    assert "the price feed is not returning the day's bar" in msg
    assert "stops are untested until it does" in msg


# ── the clock ──────────────────────────────────────────────────────────────────

def test_the_two_lines_are_the_config_constants_and_in_order():
    assert config.WATCHDOG_NO_BAR_WARN_SESSION_H == 1.0
    assert 0 < config.WATCHDOG_NO_BAR_WARN_SESSION_H < config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H == 3.0


# (market, first skip, the watchdog's clock, expected) -- every time market-local
CLOCK = [
    # under the first line: silent; ON it: a warning; ON the second: still a warning; past it: red
    ("nasdaq", ("2026-12-14", 11, 10), ("2026-12-14", 12, 9), None),
    ("nasdaq", ("2026-12-14", 11, 10), ("2026-12-14", 12, 10), "WARNING"),
    ("nasdaq", ("2026-12-14", 11, 10), ("2026-12-14", 14, 10), "WARNING"),
    ("nasdaq", ("2026-12-14", 11, 10), ("2026-12-14", 14, 11), "CRITICAL"),
    # the night never counts: 1.58 session hours at the close, and still at 23:00 ...
    ("nasdaq", ("2026-12-14", 15, 10), ("2026-12-14", 23, 0), "WARNING"),
    # ... and a SECOND day does: 1.58 + 1.42 = 3.0 at 11:55 on Tuesday
    ("nasdaq", ("2026-12-14", 15, 10), ("2026-12-15", 11, 55), "WARNING"),
    ("nasdaq", ("2026-12-14", 15, 10), ("2026-12-15", 11, 56), "CRITICAL"),
    # one skip in Friday's last half hour: 0.58, silent all weekend
    ("nasdaq", ("2026-12-18", 16, 10), ("2026-12-20", 12, 0), None),
    # the weekend never counts either
    ("nasdaq", ("2026-12-18", 15, 10), ("2026-12-20", 12, 0), "WARNING"),
    ("nasdaq", ("2026-12-18", 15, 10), ("2026-12-21", 11, 54), "WARNING"),
    ("nasdaq", ("2026-12-18", 15, 10), ("2026-12-21", 11, 56), "CRITICAL"),
    # a LISTED closure is a second weekend to the record: Christmas Day adds nothing
    ("nasdaq", ("2026-12-24", 15, 10), ("2026-12-25", 16, 40), "WARNING"),
    ("nasdaq", ("2026-12-24", 15, 10), ("2026-12-28", 11, 54), "WARNING"),
    ("nasdaq", ("2026-12-24", 15, 10), ("2026-12-28", 11, 56), "CRITICAL"),
    # ASX on its own clock. A first scan before any name has traded (10:20,
    # inside the bot's window, ahead of the 11:00 scan window) is silent to noon
    ("asx", ("2026-12-23", 10, 20), ("2026-12-23", 11, 59), None),
    ("asx", ("2026-12-23", 10, 20), ("2026-12-23", 12, 0), "WARNING"),
    # Thu 24 Dec 15:40 -> Fri 25 and Mon 28 are listed -> Tue 29: 1.08 + 1.9 = 2.98 at 12:54
    ("asx", ("2026-12-24", 15, 40), ("2026-12-28", 16, 0), "WARNING"),
    ("asx", ("2026-12-24", 15, 40), ("2026-12-29", 12, 54), "WARNING"),
    ("asx", ("2026-12-24", 15, 40), ("2026-12-29", 12, 56), "CRITICAL"),
]


@pytest.mark.parametrize("market,first,now,want", CLOCK,
                         ids=[f"{m} {a[0]} {a[1]:02d}:{a[2]:02d} -> {b[0]} {b[1]:02d}:{b[2]:02d}"
                              for m, a, b, _ in CLOCK])
def test_the_session_clock(market, first, now, want, tmp_path):
    for day in ("2026-12-25", "2026-12-28"):           # what the table says the cases above rest on
        assert (day in config.MARKET_HOLIDAYS[market]) == (market == "asx" or day == "2026-12-25")
    assert _severity(tmp_path, market, _at(market, *first), _at(market, *now)) == want


@pytest.mark.parametrize("market,first,now,want", [c for c in CLOCK if c[3]],
                         ids=[f"{m} {a[0]} {a[1]:02d}:{a[2]:02d} -> {b[0]} {b[1]:02d}:{b[2]:02d}"
                              for m, a, b, want in CLOCK if want])
def test_one_skipped_run_alone_warns_and_never_goes_red(market, first, now, want, tmp_path):
    """One skip and then no scan at all was reported as a price feed that had
    been failing for hours. The hours are the dead clock's, not the feed's."""
    assert _severity(tmp_path, market, _at(market, *first), _at(market, *now), runs=1) == "WARNING"


def test_one_skip_and_a_dead_clock_blames_the_clock_not_the_feed(tmp_path):
    """The hunter's case: a skip at 10:18 Sydney, then no run at all. By 14:15
    only the scan clock's own alarm is red, and the no-bar line says that one
    run looked and none has since. A second skip is what turns it red."""
    first, now = _at("asx", "2026-12-14", 10, 18), _at("asx", "2026-12-14", 14, 15)

    def found(runs, last):
        root = _root(tmp_path / str(runs), {"asx": _book("asx", _record("asx", first, runs, last))}, last)
        return {f["key"]: f for f in wd.probe_content(root, now.astimezone(UTC))}

    one = found(1, first)
    assert one["scan_stale_asx"]["severity"] == "CRITICAL"
    assert one["no_bar_asx"]["severity"] == "WARNING"
    msg = one["no_bar_asx"]["msg"]
    assert msg.isascii() and "in a row" not in msg
    assert msg.startswith("ASX: 1 in-session bot run found no price bar for the day (2026-12-13 23:18 UTC) "
                          "and none has looked again in the 3.2 hours of its own trading session since")
    assert "red past 3h only once a second run finds the same" in msg
    assert "nothing is opened, closed or time-stopped while it lasts" in msg
    assert "the market is shut on a day the closure table does not list" in msg
    two = found(2, _at("asx", "2026-12-14", 14, 10))
    assert two["no_bar_asx"]["severity"] == "CRITICAL" and "scan_stale_asx" not in two


def test_the_closure_table_is_the_only_thing_holding_christmas_day_back(tmp_path, monkeypatch):
    """The control for the listed-closure rows above: the same record at the
    same instant with the table emptied counts Christmas Day as a session."""
    first, now = _at("nasdaq", "2026-12-24", 15, 10), _at("nasdaq", "2026-12-25", 16, 40)
    assert _severity(tmp_path / "a", "nasdaq", first, now) == "WARNING"
    monkeypatch.setattr(config, "MARKET_HOLIDAYS", {})
    assert _severity(tmp_path / "b", "nasdaq", first, now) == "CRITICAL"
    # a table that cannot be read gives the plain reading too: louder, never quieter
    for junk in (None, "closed", {"nasdaq": 7}):
        monkeypatch.setattr(config, "MARKET_HOLIDAYS", junk)
        assert _severity(tmp_path / repr(junk)[:6].strip("'{"), "nasdaq", first, now) == "CRITICAL", junk


def test_open_session_hours_is_the_session_clock_less_the_listed_days():
    first = _at("nasdaq", "2026-12-24", 15, 10).astimezone(UTC)
    for day, hh, mm in (("2026-12-24", 16, 0), ("2026-12-26", 9, 0), ("2026-12-28", 13, 0)):
        end = _at("nasdaq", day, hh, mm).astimezone(UTC)
        plain = wd.market_session_hours("nasdaq", first, end)
        christmas = 6.25 if end > _at("nasdaq", "2026-12-25", 16, 45) else 0.0     # 10:30 to 16:45
        assert wd._open_session_hours("nasdaq", first, end) == pytest.approx(plain - christmas)
    assert wd._open_session_hours("nasdaq", first, first) == 0.0
    assert wd._open_session_hours("nowhere", first, first + dt.timedelta(days=3)) == 0.0


# ── what it must never do ─────────────────────────────────────────────────────

def test_a_record_that_cannot_be_read_is_ignored_never_raised_on(tmp_path):
    now = _at("nasdaq", "2026-12-14", 15, 15)
    good_first = _z(_at("nasdaq", "2026-12-14", 11, 10))
    for i, junk in enumerate(["yes", 7, [], {}, {"first": "garbage", "runs": 3}, {"first": None},
                              {"first": 12}, {"first": ["2026-12-14"]}, {"runs": 9}]):
        root = _root(tmp_path / f"j{i}", {"nasdaq": _book("nasdaq", junk)}, now)
        assert wd.probe_no_bar(root, now.astimezone(UTC)) == [], junk
        assert _no_bar(wd.probe_content(root, now.astimezone(UTC))) == [], junk
    # a missing book, a book that will not parse, a book that is not an object
    for i, text in enumerate(["{", "[]", "null"]):
        root = _root(tmp_path / f"t{i}", {"nasdaq": text}, now)
        assert wd.probe_no_bar(root, now.astimezone(UTC)) == [], text
    assert wd.probe_no_bar(tmp_path / "nothing-here", now.astimezone(UTC)) == []
    # a `first` the session clock cannot even place (year 1, year 9999) is skipped, not raised on
    for i, first in enumerate(["0001-01-01T00:00:00+14:00", "0001-01-01T00:00:00Z",
                               "9999-12-31T23:59:59-12:00"]):
        root = _root(tmp_path / f"x{i}", {"nasdaq": _book("nasdaq", {"first": first, "runs": 2}),
                                          "asx": _book("asx", _record("asx", _at("asx", "2026-12-14", 11, 10)))}, now)
        found = wd.probe_no_bar(root, now.astimezone(UTC))
        # ... and it never costs the OTHER market its finding
        assert [f["key"] for f in found if f["key"] != "no_bar_nasdaq"] == ["no_bar_asx"], first
        assert all(f["msg"].isascii() for f in found)
    # a first skip stamped in the future (a clock slip) is silent, not negative
    ahead = _record("nasdaq", _at("nasdaq", "2026-12-16", 11, 10))
    root = _root(tmp_path / "ahead", {"nasdaq": _book("nasdaq", ahead)}, now)
    assert wd.probe_no_bar(root, now.astimezone(UTC)) == []
    # ... while a usable `first` with the rest junk still speaks, in ASCII
    rec = {"first": good_first, "runs": "lots", "last": "?", "day": "caf\u00e9"}
    (f,) = wd.probe_no_bar(_root(tmp_path / "half", {"nasdaq": _book("nasdaq", rec)}, now), now.astimezone(UTC))
    assert f["severity"] == "CRITICAL" and f["msg"].isascii()
    assert "NASDAQ: ? in-session bot run(s)" in f["msg"] and "latest unknown" in f["msg"]


def test_no_record_no_finding_and_crypto_never_has_one(tmp_path):
    now = _at("nasdaq", "2026-12-14", 15, 15)
    first = _at("nasdaq", "2026-12-14", 11, 10)
    books = {"nasdaq": _book("nasdaq"), "asx": _book("asx"),
             "crypto": _book("crypto", _record("crypto", first, runs=40))}
    root = _root(tmp_path, books, now)
    assert _no_bar(wd.probe_content(root, now.astimezone(UTC))) == []
    assert "crypto" not in config.MARKET_SCAN_WINDOWS


def test_it_is_part_of_the_content_probe_and_each_market_is_its_own_finding(tmp_path):
    """Wired as every other finding is: probe_content returns it, so run()
    reconciles, annotates and raises it with the rest. It does not lean on the
    combined book being there."""
    now = _at("nasdaq", "2026-12-14", 15, 15)
    books = {"nasdaq": _book("nasdaq", _record("nasdaq", _at("nasdaq", "2026-12-14", 11, 10), runs=3)),
             "asx": _book("asx", _record("asx", _at("asx", "2026-12-14", 11, 10), runs=5))}
    root = _root(tmp_path, books, now, combined=False)
    found = {f["key"]: f["severity"] for f in wd.probe_content(root, now.astimezone(UTC))}
    assert found["no_bar_nasdaq"] == "CRITICAL" and found["no_bar_asx"] == "CRITICAL"
    state, to_alert, _ = wd.reconcile({}, wd.probe_content(root, now.astimezone(UTC)), now.astimezone(UTC))
    raised = wd.raise_alarm(state, wd.probe_content(root, now.astimezone(UTC)), now.astimezone(UTC), env=RAISE)
    assert {"no_bar_nasdaq", "no_bar_asx"} <= {f["key"] for f in raised}
    assert wd.raise_alarm(state, wd.probe_content(root, now.astimezone(UTC)), now.astimezone(UTC), env={}) == []
