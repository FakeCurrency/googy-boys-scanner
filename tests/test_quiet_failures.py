"""The checks that got no answer, said out loud (2026-12-22).

Some of the bot's checks carry on when their answer cannot be had. That is
decided elsewhere and nothing here moves it; until now a green run was the only
trace of it. The watchdog reads three of them off what the runs already record
(watchdog.probe_unanswered):

  sector_cap_<market>      the run could not give its rows a sector, and a row
                           with no sector is outside the cap of
                           config.VIVEK_BOT_MAX_PER_SECTOR
  unpriced_<market>        a held position has had no price for several runs,
                           so neither its stop nor its time stop is tested
  earnings_blind_<market>  trade after trade was taken with the earnings lookup
                           failed, so the days-before-results rule was not
                           applied to any of them

Each is a WARNING first (a run-page note) and CRITICAL -- one red run, so
GitHub's email -- once it stands; each counts runs or trades, never hours, and
recovers when the next record says the check answered. A record nobody can read
is neither: it opens nothing and ends nothing. The runs here are the
shipped run_market, run._fail_open and watchdog functions on a temporary tree;
no date is the real one and nothing reaches the network.
"""
from __future__ import annotations

import datetime as dt
import json

import pytest

from scanner import config, data, run, sectorcache
from scanner import watchdog as wd
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import (_aest, _enable, _fake_yf, _frame, _held, _mfile, _ny, _row,
                                  _write_market_book)

pytestmark = pytest.mark.risk

NOW = dt.datetime(2024, 1, 2, 3, 0, tzinfo=dt.timezone.utc)
RAISE = {"WATCHDOG_RAISE": "1"}                    # kill_switch.yml, the host that goes red
UNI = [{"symbol": "BHP", "yf": "BHP.AX"}]


@pytest.fixture(autouse=True)
def _fixture_frames_end_on_fixed_days(monkeypatch):
    """The no-bar-today rule is held by its own tests (test_shut_days.py)."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    # hc4-4 (2026-12-24): the same goes for the two own-bar rules, which ask
    # each name for a bar dated today. Held by tests/test_hc44_rules.py.
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_NEEDS_OWN_BAR", False)
    monkeypatch.setattr(config, "VIVEK_BOT_SALE_NEEDS_OWN_BAR", False)


def _tree(tmp_path, fail_open=None, **books):
    """A repo tree the watchdog can read: bot_rules.json's fail_open and each
    market's canonical book. A str is written as it stands."""
    root = tmp_path / "root"
    (root / "journal").mkdir(parents=True, exist_ok=True)
    (root / "public" / "data").mkdir(parents=True, exist_ok=True)
    rules = fail_open if isinstance(fail_open, str) else json.dumps({"fail_open": fail_open})
    (root / "public" / "data" / "bot_rules.json").write_text(rules, encoding="utf-8")
    for market, book in books.items():
        (root / "journal" / f"vivek_bot_book.{market}.json").write_text(
            book if isinstance(book, str) else json.dumps(book), encoding="utf-8")
    return root


def _found(root) -> dict:
    found = wd.probe_unanswered(root)
    assert len({f["key"] for f in found}) == len(found)
    assert all(f["msg"].isascii() for f in found), "scanner logs are ASCII-only"
    return {f["key"]: f for f in found}


def _severity(root, key) -> str | None:
    return (_found(root).get(key) or {}).get("severity")


class _Watch:
    """kill_switch.yml's watchdog, remembering between checks as its cache does."""

    def __init__(self):
        self.state, self.now = {}, NOW

    def look(self, root, key):
        """(severity, the red runs this check raised, recovered)"""
        self.now += dt.timedelta(minutes=30)
        found = wd.probe_unanswered(root)
        state, _, recovered = wd.reconcile(self.state, found, self.now)
        raised = [f["key"] for f in wd.raise_alarm(state, found, self.now, env=RAISE)]
        self.state = json.loads(json.dumps(state))
        severity = next((f["severity"] for f in found if f["key"] == key), None)
        return severity, raised, recovered


# ── 1 · the sector cap ───────────────────────────────────────────────────────

def _broken_step():
    raise RuntimeError("sector map is not what it was")


def _scan(tmp_path, monkeypatch, hour, step, market="asx", rows=None):
    """One in-session run of `market`, then what scanner/run.py publishes."""
    monkeypatch.setattr(sectorcache, "load_cache", step)
    vr.LAST_FAIL_OPEN.clear()                       # each scheduled run is its own process
    when = _aest(2024, 1, 2, hour, 0) if market == "asx" else _ny(2024, 1, 2, hour, 0)
    vr.run_market(market, rows or [_row()], {"BHP.AX": _frame(101.0)}, UNI, now=when)
    path = tmp_path / "root" / "public" / "data" / "bot_rules.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fail_open": run._fail_open(path)}), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))["fail_open"][market]


def test_a_broken_sector_step_warns_once_goes_red_on_the_second_run_and_clears_itself(
        tmp_path, monkeypatch):
    """The reviewer's worst case, through the real run, the real publish and
    the real watchdog. One failed run never emails him; a second in a row does,
    once; the first run whose step works again clears it."""
    _enable(monkeypatch, tmp_path)
    root, key, watch = tmp_path / "root", "sector_cap_asx", _Watch()

    rec = _scan(tmp_path, monkeypatch, 11, _broken_step)
    assert (rec["sector_cap_off_runs"], rec["sector_cap_off_since"]) == (1, "2024-01-02T00:00:00Z")
    assert (rec["sector_merge_failed"], rec["sector_rows"], rec["sector_rows_blank"]) == (True, 1, 1), \
        "a step that raised always says how many names it left out, however short the list"
    assert watch.look(root, key) == ("WARNING", [], [])
    assert watch.look(root, key) == ("WARNING", [], []), "the same run seen again is not a second one"

    rec = _scan(tmp_path, monkeypatch, 12, _broken_step)
    assert (rec["sector_cap_off_runs"], rec["sector_cap_off_since"]) == (2, "2024-01-02T00:00:00Z")
    assert watch.look(root, key) == ("CRITICAL", [key], [])
    assert _scan(tmp_path, monkeypatch, 13, _broken_step)["sector_cap_off_runs"] == 3
    assert watch.look(root, key) == ("CRITICAL", [], []), "one red run per episode"

    rec = _scan(tmp_path, monkeypatch, 14, lambda: {"asx:BHP": {"sector": "Materials"}})
    assert not [k for k in rec if k.startswith(("sector_cap_off", "sector_rows"))]
    assert watch.look(root, key) == (None, [], [key])

    # a later fault is a new episode: a warning again first, then its own red run
    assert _scan(tmp_path, monkeypatch, 15, _broken_step)["sector_cap_off_runs"] == 1
    assert watch.look(root, key) == ("WARNING", [], [])
    _scan(tmp_path, monkeypatch, 15, _broken_step)      # the same instant published twice ...
    assert watch.look(root, key) == ("WARNING", [], []), "... is still one run"


def test_the_message_says_what_is_let_down_where_since_when_and_what_to_do(tmp_path):
    rec = {"at": "2026-12-21T17:12:00Z", "fills": 3, "blank_sector": 2, "sector_merge_failed": True,
           "sector_rows": 219, "sector_rows_blank": 218, "sector_cap_off_runs": 4,
           "sector_cap_off_since": "2026-12-21T14:12:00Z"}
    f = _found(_tree(tmp_path, {"nasdaq": rec}))["sector_cap_nasdaq"]
    assert f["severity"] == "CRITICAL"
    for said in (f"NASDAQ: the cap of {config.VIVEK_BOT_MAX_PER_SECTOR} positions per sector cannot see "
                 "every name",
                 "failed on 4 in-session bot run(s) in a row",
                 "first 2026-12-21 14:12 UTC, latest 2026-12-21 17:12 UTC",
                 f"red from {config.WATCHDOG_SECTOR_CAP_MAX_RUNS}",
                 "a name with no sector is outside the cap",
                 "218 of the 219 names the latest run looked at had none",
                 "2 of the 3 trade(s) it opened went in outside it",
                 "One sector can be overfilled until that step works again, which clears this",
                 "search its log for 'sector merge skipped'", "ask Claude"):
        assert said in f["msg"], said
    # the words it sends him to look for are the ones the run logs
    import inspect
    assert "sector merge skipped (" in inspect.getsource(vr.run_market)
    def msg(**kw):
        return _found(_tree(tmp_path, {"nasdaq": {**rec, **kw}}))["sector_cap_nasdaq"]["msg"]
    assert "it opened no trade" in msg(fills=0, blank_sector=0)
    # a step that failed after the rows had their sectors, or a run with no
    # names at all, is said with its own figures and never as "not recorded"
    assert "0 of the 219 names" in msg(sector_rows_blank=0) and "0 of the 0 names" in msg(sector_rows=0, sector_rows_blank=0)
    assert "how many is not recorded" in msg(sector_rows=None, sector_rows_blank=None)


def _many(n, sectors=0):
    """n scan rows; the first `sectors` of them carry a sector of their own."""
    return [_row(f"T{i:03d}", sector="Technology" if i < sectors else "") for i in range(n)]


def test_an_unreadable_sector_map_raises_nothing_and_is_still_said(tmp_path, monkeypatch):
    """load_cache answers {} for a map it cannot read, so the step 'worked':
    sector_merge_failed stays false while no NASDAQ row has a sector. The
    record counts the rows, so the finding does not depend on the exception."""
    _enable(monkeypatch, tmp_path)
    broken = tmp_path / "sector_map.json"
    broken.write_text("<<<<<<< HEAD\n{}", encoding="utf-8")
    monkeypatch.setattr(sectorcache, "CACHE_FILE", broken)
    load, watch = sectorcache.load_cache, _Watch()
    assert load() == {}
    rows = _many(config.WATCHDOG_SECTOR_MIN_ROWS + 5)
    root, key = tmp_path / "root", "sector_cap_nasdaq"

    rec = _scan(tmp_path, monkeypatch, 11, load, "nasdaq", rows)
    assert rec["sector_merge_failed"] is False
    assert (rec["sector_rows"], rec["sector_rows_blank"], rec["sector_cap_off_runs"]) == (25, 25, 1)
    assert watch.look(root, key) == ("WARNING", [], [])
    _scan(tmp_path, monkeypatch, 12, load, "nasdaq", rows)
    assert watch.look(root, key) == ("CRITICAL", [key], [])
    msg = _found(root)[key]["msg"]
    assert "Most of the list came out with no sector on 2 in-session bot run(s)" in msg
    assert "25 of the 25 names" in msg
    assert "until most names have one again" in msg and "sector merge skipped" not in msg
    # NASDAQ's ticker list ships no sector, so it is never sent to look there
    assert "data/sector_map.json" in msg and "universe_cache" not in msg
    assert "put the last good copy back from git" in msg
    # the map put back: every row has its sector again
    good = {f"nasdaq:{r['symbol']}": {"sector": "Technology"} for r in rows}
    broken.write_text(json.dumps(good), encoding="utf-8")
    rec = _scan(tmp_path, monkeypatch, 13, load, "nasdaq", _many(25))
    assert "sector_rows" not in rec and watch.look(root, key) == (None, [], [key])


def test_the_asx_is_sent_to_its_own_list_and_never_to_the_nasdaq_map(tmp_path):
    """ASX sectors come with the exchange's company list (scanner/universe.py),
    fetched afresh every scan: putting a file back from git would not help."""
    rec = {"at": "2026-12-21T01:12:00Z", "sector_rows": 111, "sector_rows_blank": 111}
    f = _found(_tree(tmp_path, {"asx": rec}))["sector_cap_asx"]
    assert f["severity"] == "WARNING" and "111 of the 111 names" in f["msg"]
    assert "data/universe_cache/asx.json" in f["msg"] and "sector_map" not in f["msg"] and "git" not in f["msg"]


@pytest.mark.parametrize("rows,known,counted", [
    (20, 10, False), (20, 9, True), (20, 0, True),      # half is enough; one under it is not
    (19, 0, False), (1, 0, False), (0, 0, False),       # a thin list is never judged
    (111, 88, False),                                   # the ASX as it stands (79%)
])
def test_most_of_a_real_list(rows, known, counted):
    assert (config.WATCHDOG_SECTOR_MIN_SHARE, config.WATCHDOG_SECTOR_MIN_ROWS) == (0.5, 20)
    vr._record_fail_open("nasdaq", [], _ny(2024, 1, 2, 12, 0), rows=_many(rows, known), yf_map={},
                         earnings_on=False, sector_merge_ok=True)
    rec = vr.LAST_FAIL_OPEN["nasdaq"]
    assert (rec.get("sector_rows"), rec.get("sector_rows_blank")) == ((rows, rows - known) if counted
                                                                     else (None, None))


def test_the_count_of_runs_is_carried_on_the_record_it_replaces():
    bad = {"at": "t9", "sector_merge_failed": True}
    since = "sector_cap_off_since"

    def streak(prev, rec=bad):
        got = run._sector_cap_streak(prev, rec)
        return got["sector_cap_off_runs"], got[since]

    assert streak(None) == streak({"at": "t1", "sector_merge_failed": False}) == (1, "t9")
    assert streak({"at": "t1", "sector_merge_failed": True}) == (2, "t1")     # one written before the count
    assert streak({"at": "t8", "sector_merge_failed": True, "sector_cap_off_runs": 6, since: "t1"}) == (7, "t1")
    # either cause carries the other on: the cap has been blind all along
    assert streak({"at": "t8", "sector_rows_blank": 30, "sector_cap_off_runs": 2, since: "t1"}) == (3, "t1")
    # the same run again adds nothing; junk in the count reads as one run, never a crash
    assert streak({"at": "t9", "sector_merge_failed": True, "sector_cap_off_runs": 4, since: "t1"}) == (4, "t1")
    for junk in ("lots", [], {}, float("nan"), float("inf"), -5, None):
        assert streak({"at": "t8", "sector_merge_failed": True, "sector_cap_off_runs": junk}) == (2, "t8"), junk
    for prev in ("x", 5, [], ["sector_merge_failed"]):
        assert streak(prev) == (1, "t9"), prev
    # a run that saw its rows is published exactly as it was recorded
    ok = {"at": "t9", "sector_merge_failed": False}
    assert run._sector_cap_streak({"at": "t8", "sector_merge_failed": True}, ok) is ok


def test_a_market_that_did_not_run_keeps_its_count(tmp_path, monkeypatch):
    path = tmp_path / "bot_rules.json"
    nasdaq = {"at": "t1", "sector_merge_failed": True, "sector_cap_off_runs": 2, "sector_cap_off_since": "t0"}
    path.write_text(json.dumps({"fail_open": {"nasdaq": nasdaq}}), encoding="utf-8")
    monkeypatch.setattr(vr, "LAST_FAIL_OPEN", {"asx": {"at": "t2", "sector_merge_failed": False}})
    assert run._fail_open(path) == {"asx": {"at": "t2", "sector_merge_failed": False}, "nasdaq": nasdaq}
    monkeypatch.setattr(vr, "LAST_FAIL_OPEN", {})
    assert run._fail_open(path)["nasdaq"] == nasdaq, "a republish with no run adds nothing"


def test_crypto_has_no_sector_finding_because_nothing_is_let_down_there(tmp_path):
    from scanner.broker import vivek_bot
    assert vivek_bot._sector_key("BTC", "", "crypto") and vivek_bot._sector_key("XYZ", None, "crypto")
    rec = {"at": "2026-12-21T17:12:00Z", "sector_merge_failed": True, "sector_rows": 30,
           "sector_rows_blank": 30, "sector_cap_off_runs": 9}
    root = _tree(tmp_path, {m: rec for m in config.MARKETS})
    assert sorted(_found(root)) == ["sector_cap_asx", "sector_cap_nasdaq"]


# ── 2 · a held position with no price ────────────────────────────────────────

def _unpriced(tmp_path, *rows, market="asx"):
    held = [{"symbol": s, "unpriced_runs": n, "last_mark_day": "2026-12-18"} for s, n in rows]
    return _tree(tmp_path, None, **{market: {"open": held, "closed": []}})


@pytest.mark.parametrize("runs,want", [(None, None), (0, None), (2, None), (3, "WARNING"),
                                       (9, "WARNING"), (10, "CRITICAL"), (400, "CRITICAL")])
def test_the_two_lines_for_a_position_with_no_price(tmp_path, runs, want):
    assert (config.WATCHDOG_UNPRICED_WARN_RUNS, config.WATCHDOG_UNPRICED_MAX_RUNS) == (3, 10)
    for market in config.MARKETS:                       # crypto too: a dead feed shows nowhere else
        root = _unpriced(tmp_path / market, ("BHP", 1), ("PMT", runs), market=market)
        assert _severity(root, f"unpriced_{market}") == want


def test_the_count_is_the_runs_own_and_the_first_price_clears_it(tmp_path, monkeypatch):
    """Through the real run: the feed drops a held name (its refetch comes back
    empty too), its stop is not tested, and the watchdog says so from the third
    run on. The run with a price books the stop, and the finding is over."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(sectorcache, "load_cache", lambda: {})
    monkeypatch.setattr(data, "fetch", lambda *a, **k: ({}, {}))
    _write_market_book(tmp_path, "asx", open_=[_held("BHP")])          # entry 100, stop 96
    key, watch, seen = "unpriced_asx", _Watch(), []

    def scan(hour, frames):
        vr.run_market("asx", [], frames, UNI, now=_aest(2024, 1, 2, hour, 0))
        book = json.loads(_mfile(tmp_path, "asx").read_text(encoding="utf-8"))
        return book, watch.look(_tree(tmp_path, None, asx=book), key)

    for hour in range(11, 15):
        book, look = scan(hour, {})
        assert book["open"][0]["stop"] == 96.0 and book["closed"] == []
        seen.append(look[0])
    assert seen == [None, None, "WARNING", "WARNING"]
    book, look = scan(15, {"BHP.AX": _frame(90.0)})
    assert book["open"] == [] and book["closed"][0]["exit_reason"] == "stop"
    assert look == (None, [], [key])


def test_a_position_that_never_gets_a_price_does_not_silence_the_next_one(tmp_path):
    """One finding per market and one red run per episode. A holding that has
    been delisted keeps its finding open for good, so a SECOND name reaching
    the line is a red run of its own; the same names again are not."""
    key, watch = "unpriced_asx", _Watch()
    assert watch.look(_unpriced(tmp_path, ("PMT", 10)), key) == ("CRITICAL", [key], [])
    assert watch.look(_unpriced(tmp_path, ("PMT", 11), ("ORG", 9)), key) == ("CRITICAL", [], [])
    assert watch.look(_unpriced(tmp_path, ("PMT", 12), ("ORG", 10)), key) == ("CRITICAL", [key], [])
    assert watch.look(_unpriced(tmp_path, ("PMT", 13), ("ORG", 11)), key) == ("CRITICAL", [], [])
    # ORG is priced again and freezes again later, with PMT still holding the finding open
    assert watch.look(_unpriced(tmp_path, ("PMT", 14)), key) == ("CRITICAL", [], [])
    assert watch.look(_unpriced(tmp_path, ("PMT", 23), ("ORG", 9)), key) == ("CRITICAL", [], [])
    assert watch.look(_unpriced(tmp_path, ("PMT", 24), ("ORG", 10)), key) == ("CRITICAL", [key], []), "ORG's own"
    # the first is priced while another is only at a warning; that one's turn is still a red run
    assert watch.look(_unpriced(tmp_path, ("SUL", 9)), key) == ("WARNING", [], [])
    assert watch.look(_unpriced(tmp_path, ("SUL", 10)), key) == ("CRITICAL", [key], [])
    assert watch.look(_unpriced(tmp_path), key) == (None, [], [key])
    assert watch.look(_unpriced(tmp_path, ("PMT", 10)), key) == ("CRITICAL", [key], []), "a new episode"


def test_the_message_names_each_position_the_worst_first(tmp_path):
    rows = [("ORG", 4), ("PMT", 11), ("ABC", 4), ("OK", 2)] + [(f"Z{i}", 3) for i in range(7)]
    f = _found(_unpriced(tmp_path, *rows))["unpriced_asx"]
    assert f["severity"] == "CRITICAL" and f["names"] == ["PMT"]
    assert _found(_unpriced(tmp_path, ("ORG", 4)))["unpriced_asx"]["names"] == [], "judged, and none past the line"
    assert "tap SCAN" in f["msg"] and "ask Claude" in f["msg"]
    assert f["msg"].startswith("ASX: 10 held position(s) have had no price, so their stops and time "
                               "stops are not being tested: PMT (11 runs in a row, last priced 2026-12-18), "
                               "ABC (4 runs in a row, last priced 2026-12-18), ORG (4")
    assert "and 2 more" in f["msg"] and "OK (" not in f["msg"]
    assert f"Red from {config.WATCHDOG_UNPRICED_MAX_RUNS} runs in a row" in f["msg"]
    assert "on the first run that gets a price" in f["msg"] and "Emergency close" in f["msg"]


# ── 3 · the earnings lookup ──────────────────────────────────────────────────

def _fill(symbol, day, lookup, hour="15"):
    return {"symbol": symbol, "entry_date": day, "opened_at": f"{day}T{hour}:00:00+00:00",
            "earnings": {"next": None, "lookup": lookup}}


def _blind(tmp_path, open_, closed=(), market="nasdaq"):
    return _severity(_tree(tmp_path, None, **{market: {"open": list(open_), "closed": list(closed)}}),
                     f"earnings_blind_{market}")


def test_trades_taken_with_no_answer_on_earnings(tmp_path):
    assert (config.WATCHDOG_EARNINGS_BLIND_FILLS, config.WATCHDOG_EARNINGS_BLIND_DAYS) == (3, 2)
    a, b, c = (_fill(s, "2026-12-11", "failed", h) for s, h in (("AAA", "15"), ("BBB", "15"), ("CCC", "16")))
    later = _fill("DDD", "2026-12-14", "failed")
    # two in one run is what the book has really seen (11 Dec: GIII, MMSI)
    assert _blind(tmp_path, [a, b]) is None
    # three off one bad day: said, never emailed
    assert _blind(tmp_path, [a, b, c]) == "WARNING"
    # still failing on another day: a standing fault
    assert _blind(tmp_path, [a, b, later]) == "CRITICAL"
    # a trade already closed counts the same, and the order in the file does not matter
    assert _blind(tmp_path, [later, b], closed=[a]) == _blind(tmp_path, [b], closed=[later, a]) == "CRITICAL"
    # the newest trade got its answer: over, whatever went before
    assert _blind(tmp_path, [a, b, c, later, _fill("EEE", "2026-12-15", "ok")]) is None
    # an older answer only ends the count, it does not hide the newer failures
    assert _blind(tmp_path, [_fill("OLD", "2026-12-10", "ok"), a, b, later]) == "CRITICAL"
    # a trade with no stamp (opened before it existed) is not judged either way
    assert _blind(tmp_path, [a, {"symbol": "NEW", "opened_at": "2026-12-20"}, b, later]) == "CRITICAL"


def test_only_a_market_with_the_earnings_rule_and_only_while_it_is_on(tmp_path, monkeypatch):
    rows = [_fill(s, d, "failed") for s, d in (("A", "2026-12-11"), ("B", "2026-12-14"), ("C", "2026-12-15"))]
    assert "asx" not in config.VIVEK_BOT_EARNINGS_MARKETS
    assert _blind(tmp_path, rows, market="asx") is None
    assert _blind(tmp_path, rows) == "CRITICAL"
    f = _found(_tree(tmp_path, None, nasdaq={"open": rows}))["earnings_blind_nasdaq"]
    for said in ("NASDAQ: the last 3 trades in a row were taken without knowing when the company reports",
                 "(C, B, A; 2026-12-11 to 2026-12-15)",
                 f"keeps it out for {config.VIVEK_BOT_EARNINGS_BUFFER_DAYS} days before results was not applied",
                 "The next trade whose lookup works clears this", "nothing to the trades already open",
                 "requirements.txt"):
        assert said in f["msg"], said
    monkeypatch.setattr(config, "VIVEK_BOT_EARNINGS_BUFFER_DAYS", 0)
    assert _blind(tmp_path, rows) is None


def test_the_stamp_it_reads_is_the_one_a_failed_lookup_leaves(tmp_path, monkeypatch):
    """Three NASDAQ fills with Yahoo's calendar refusing every request."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(sectorcache, "load_cache", lambda: {})
    monkeypatch.setattr(vr, "_EARNINGS_CACHE", {})
    _fake_yf(monkeypatch, RuntimeError, [])
    names = ("AAPL", "MSFT", "NVDA")
    vr.run_market("nasdaq", [_row(s) for s in names], {s: _frame(101.0) for s in names},
                  [{"symbol": s, "yf": s} for s in names], now=_ny(2024, 1, 2, 12, 0))
    book = json.loads(_mfile(tmp_path, "nasdaq").read_text(encoding="utf-8"))
    assert {p["symbol"] for p in book["open"]} == set(names), "the buffer fails open: all three are taken"
    assert _severity(_tree(tmp_path, None, nasdaq=book), "earnings_blind_nasdaq") == "WARNING"


# ── 4 · all three ────────────────────────────────────────────────────────────

def test_they_are_part_of_the_content_probe(tmp_path):
    """Wired as every other finding is, so run() reconciles, annotates and
    raises them with the rest."""
    fills = [_fill(s, d, "failed") for s, d in (("A", "2026-12-11"), ("B", "2026-12-14"), ("C", "2026-12-15"))]
    root = _tree(tmp_path, {"asx": {"at": "2026-12-21T01:00:00Z", "sector_merge_failed": True,
                                    "sector_cap_off_runs": 2}},
                 asx={"open": [{"symbol": "PMT", "unpriced_runs": 10}]}, nasdaq={"open": fills})
    want = {"sector_cap_asx", "unpriced_asx", "earnings_blind_nasdaq"}
    found = wd.probe_content(root, NOW)
    assert want == {f["key"] for f in found if f["key"].startswith(("sector_cap", "unpriced", "earnings"))}
    state, _, _ = wd.reconcile({}, found, NOW)
    assert want <= {f["key"] for f in wd.raise_alarm(state, found, NOW, env=RAISE)}
    assert wd.raise_alarm(state, found, NOW, env={}) == []


def test_junk_says_nothing_and_never_costs_another_market_its_finding(tmp_path):
    good = {"open": [{"symbol": "PMT", "unpriced_runs": 10}]}
    rec = {"at": "2026-12-21T01:00:00Z", "sector_merge_failed": True}
    for i, junk in enumerate(["{", "[]", "null", "7", '"x"', '{"open": 5}', '{"open": {"a": 1}, "closed": "x"}',
                              '{"open": [null, 3, "x", []]}', '{"open": [{"unpriced_runs": "lots"}]}',
                              '{"open": [{"symbol": "A", "earnings": "failed"}]}']):
        root = _tree(tmp_path / f"b{i}", {"asx": rec}, asx=good, nasdaq=junk, crypto=junk)
        assert sorted(_found(root)) == ["sector_cap_asx", "unpriced_asx"], junk
    for i, junk in enumerate(["{", "[]", "null", '{"fail_open": 5}', '{"fail_open": null}', "{}",
                              '{"fail_open": {"asx": 5, "nasdaq": "x"}}', '{"fail_open": {"asx": {}}}']):
        assert sorted(_found(_tree(tmp_path / f"r{i}", junk, asx=good))) == ["unpriced_asx"], junk
    assert wd.probe_unanswered(tmp_path / "nothing-here") == []
    # a real failure whose other fields are junk is still said, in ASCII
    root = _tree(tmp_path / "half", {"asx": {"sector_merge_failed": True, "at": 7, "sector_rows": "?",
                                             "sector_cap_off_runs": "lots", "sector_cap_off_since": "0001-01-01"}},
                 asx={"open": [{"symbol": "caf\u00e9", "unpriced_runs": "12", "last_mark_day": None}]})
    found = _found(root)
    assert found["sector_cap_asx"]["severity"] == "WARNING" and "unknown" in found["sector_cap_asx"]["msg"]
    assert found["unpriced_asx"]["severity"] == "CRITICAL" and "last priced unknown" in found["unpriced_asx"]["msg"]


def test_a_check_that_breaks_says_so_and_is_never_taken_for_the_all_clear(tmp_path, monkeypatch):
    """A probe about quiet failures may not fail quietly: its finding keeps
    its own key, so an open episode is not announced as over, and the other
    checks and the other markets are still read."""
    books = {m: {"open": [{"symbol": "PMT", "unpriced_runs": 10}]} for m in ("asx", "nasdaq")}
    root = _tree(tmp_path, {"asx": {"at": "2026-12-21T01:00:00Z", "sector_merge_failed": True}}, **books)
    watch = _Watch()
    assert watch.look(root, "unpriced_asx")[1] == ["unpriced_asx", "unpriced_nasdaq"]
    real = wd._unpriced_finding

    def broken(market, rows):
        if market == "asx":
            raise KeyError("caf\u00e9")
        return real(market, rows)
    monkeypatch.setattr(wd, "_unpriced_finding", broken)
    assert watch.look(root, "unpriced_asx") == ("WARNING", [], [])
    found = _found(root)
    assert sorted(found) == ["sector_cap_asx", "unpriced_asx", "unpriced_nasdaq"]
    assert "unpriced check failed" in found["unpriced_asx"]["msg"] and "KeyError" in found["unpriced_asx"]["msg"]
    assert found["unpriced_nasdaq"]["severity"] == "CRITICAL"
    # working again: the same position is not a second red run
    monkeypatch.setattr(wd, "_unpriced_finding", real)
    assert watch.look(root, "unpriced_asx") == ("CRITICAL", [], [])


def test_a_record_nobody_can_read_is_not_a_recovery_and_not_a_second_red_run(tmp_path, monkeypatch):
    """The rule every probe keeps: one that could not LOOK leaves its open
    findings as they were. Through the real run(), on its own state file: a
    file that is missing, empty, cut short or from before the record existed
    used to announce a standing fault as over, and to raise it again on the
    next check that could read it. no_bar_<market> is read off the same book and
    keeps the same rule."""
    monkeypatch.setattr(wd, "ROOT", tmp_path / "root")
    monkeypatch.setattr(wd, "probe_runs", lambda *a, **k: [])
    monkeypatch.setattr(wd, "_dispatch", lambda severity, text: [])
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "WATCHDOG_SITE_HEALTH", "KILL_SWITCH_RESULT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WATCHDOG_RAISE", "1")
    monkeypatch.setenv("WATCHDOG_STATE", str(tmp_path / "state.json"))
    clock = iter(NOW + dt.timedelta(minutes=30 * i) for i in range(99))

    def check(rules, book, gone=()):
        """[the red runs this check raised, what it announced as over]: ours only"""
        root = _tree(tmp_path, rules, nasdaq=book)
        for path in gone:
            root.joinpath(*path).unlink()
        res = wd.run(now=next(clock))
        return [sorted(k for k in keys
                       if k.startswith(("sector_cap", "unpriced", "earnings_blind", "no_bar")))
                for keys in ([f["key"] for f in res["alarm"]], res["recovered"])]

    bad = {"nasdaq": {"at": "2026-12-21T17:12:00Z", "sector_merge_failed": True, "sector_cap_off_runs": 2}}
    fills = [_fill(s, d, "failed") for s, d in (("A", "2026-12-11"), ("B", "2026-12-14"), ("C", "2026-12-15"))]
    # Four runs in a row with no price bar for the day, from Thursday 11:10 in New York.
    skips = {"runs": 4, "first": "2023-12-28T16:10:00Z", "last": "2023-12-29T16:10:00Z"}
    book = {"open": [{"symbol": "PMT", "unpriced_runs": 10}, *fills], "closed": [], "no_bar": skips}
    ours = ["earnings_blind_nasdaq", "no_bar_nasdaq", "sector_cap_nasdaq", "unpriced_nasdaq"]
    assert check(bad, book) == [ours, []]
    for rules in ("", "{", "[]", '{"max_per_sector": 6}', '{"fail_open": {}}'):
        assert check(rules, book) == [[], []], rules
    for broken in ("", "<<<<<<< HEAD", "[]", "{}", '{"open": 5}'):
        assert check(bad, broken) == [[], []], broken
    for junk in ("yes", 7, [], {}, {"runs": 4}, {"runs": 4, "first": "garbage"}):
        assert check(bad, {**book, "no_bar": junk}) == [[], []], junk
    assert check(bad, book, gone=[("public", "data", "bot_rules.json"),
                                  ("journal", "vivek_bot_book.nasdaq.json")]) == [[], []]
    assert check(bad, book) == [[], []], "readable again: the same episode"
    fine = {"nasdaq": {"at": "2026-12-22T17:12:00Z", "sector_merge_failed": False}}
    assert check(fine, {"open": [], "closed": []}) == [[], ours], "answered: over"


# ── 5 · the red run's own line ───────────────────────────────────────────────

def test_the_red_run_does_not_say_that_no_channel_is_configured():
    """The job runs for a CRITICAL no channel CARRIED: none is switched on, or
    the phone push was refused. "No alert channel is configured" is false in
    the second case, so neither the line it prints nor the comment above it may
    say so."""
    import re
    import yaml
    text = (wd.ROOT / ".github" / "workflows" / "kill_switch.yml").read_text(encoding="utf-8")
    said = yaml.safe_load(text)["jobs"]["watchdog-alarm"]["steps"][-1]["run"]
    assert 'echo "Watchdog CRITICAL (no channel carried it): $ALARM"' in said
    prose = re.sub(r"\s*\n\s*#?\s*", " ", text).lower()
    assert not re.search(r"no (alert )?channel is configured", prose)
