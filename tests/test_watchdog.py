"""Freshness watchdog (2026-07-20, Phase 5).

Pins the three things that make the watchdog trustworthy: the probe maths
(content + run-history), the noise discipline (first alert / 6h reminder /
recovery, never per-check spam), and the failure-suppression rule (a RED run
is GitHub's to email about — the watchdog only speaks for silent problems).
No network anywhere: the run-history fetcher and the endpoint probe's status
getter are both injected, and the two tests that exercise the real
"""

import datetime as dt
import json
import subprocess

import pytest

from scanner import config
from scanner import watchdog as wd

pytestmark = pytest.mark.risk

NOW = dt.datetime(2026, 7, 20, 12, 0, tzinfo=dt.timezone.utc)

# The real site getter, kept for the one test that drives it over a stubbed
# urlopen; every test gets the refusal below in its place.
_REAL_HEALTH = wd._default_health
# The real run-history probe, for a run over a stand-in GitHub (_live_run `github`).
_REAL_RUNS = wd.probe_runs


@pytest.fixture(autouse=True)
def _no_live_site_and_no_stray_verdict(monkeypatch):
    """Two probes read things outside the checkout (2026-12-22): the live
    /api/health and the kill switch's verdict file. Both are opt-in by env var;
    clear them, and make the real site getter a hard failure, so no test here
    can reach the network or read a file a developer's shell points at."""
    monkeypatch.delenv("KILL_SWITCH_RESULT", raising=False)
    monkeypatch.delenv("WATCHDOG_SITE_HEALTH", raising=False)
    monkeypatch.setattr(wd, "_default_health",
                        lambda url: pytest.fail(f"a test reached for the live site: {url}"))


def _iso(hours_ago: float) -> str:
    return (NOW - dt.timedelta(hours=hours_ago)).isoformat(timespec="seconds")


# ── content probes ─────────────────────────────────────────────────────────────

def _stamp_universe(root, stamps: dict) -> None:
    """stamps: market key -> saved_at ISO string, written as a roster cache."""
    d = root / "data" / "universe_cache"
    d.mkdir(parents=True, exist_ok=True)
    for m, ts in stamps.items():
        (d / f"{m}.json").write_text(
            json.dumps({"saved_at": ts, "items": []}), encoding="utf-8")


def _tree(tmp_path, book_age_h=1.0, crypto_age_h=1.0, pm_lag_days=0,
          backup_age_h=1.0, with_book=True, universe_age_h=1.0,
          combined_age_h=None, canonical=True):
    """combined_age_h defaults to book_age_h: the honest case, where the derived
    view is written by the same run that wrote the canonical files.
    canonical=False writes ONLY the derived combined book — the shape that used
    to pass every freshness check by itself (2026-07-28)."""
    (tmp_path / "journal").mkdir(parents=True)
    (tmp_path / "public" / "data").mkdir(parents=True)
    if with_book:
        (tmp_path / "journal" / "vivek_bot_book.json").write_text(
            json.dumps({"open": [], "closed": [],
                        "updated_at": _iso(book_age_h if combined_age_h is None
                                           else combined_age_h)}),
            encoding="utf-8")
        if canonical:
            # The CANONICAL per-market files are what a run actually writes;
            # the combined book is derived from them. probe_content reads these.
            for m in config.MARKETS:
                (tmp_path / "journal" / f"vivek_bot_book.{m}.json").write_text(
                    json.dumps({"version": 2, "market": m, "open": [], "closed": [],
                                "updated_at": _iso(book_age_h)}),
                    encoding="utf-8")
    (tmp_path / "public" / "data" / "crypto_vivek.json").write_text(
        json.dumps({"generated_at": _iso(crypto_age_h)}), encoding="utf-8")
    for m in config.MARKETS:
        d = tmp_path / "public" / "data" / "phasemap" / m
        d.mkdir(parents=True)
        (d / "latest.json").write_text(json.dumps(
            {"run_date": (NOW.date() - dt.timedelta(days=pm_lag_days)).isoformat()}),
            encoding="utf-8")
    b = tmp_path / "backups" / (NOW - dt.timedelta(hours=backup_age_h)).strftime(
        "%Y-%m-%dT%H-%M-%S")
    b.mkdir(parents=True)
    if universe_age_h is not None:
        _stamp_universe(tmp_path, {m: _iso(universe_age_h) for m in config.MARKETS})
    return tmp_path


def test_content_all_fresh_is_silent(tmp_path):
    assert wd.probe_content(_tree(tmp_path), NOW) == []


# ── ticker-roster freshness (2026-07-27: asx.com.au died silently for 3 days) ──

def test_weekday_age_skips_the_weekend():
    fri = dt.datetime(2026, 7, 17, 12, 0, tzinfo=dt.timezone.utc)
    mon = dt.datetime(2026, 7, 20, 12, 0, tzinfo=dt.timezone.utc)
    assert (mon - fri).total_seconds() / 3600 == 72.0        # wall clock
    # Fri 12:00->Sat 00:00 = 12h, Sat+Sun = 0, Mon 00:00->12:00 = 12h
    assert wd._weekday_age_h(fri, mon) == pytest.approx(24.0)
    assert wd._weekday_age_h(mon, mon) == 0.0
    assert wd._weekday_age_h(mon + dt.timedelta(hours=1), mon) == 0.0
    # A garbage/epoch stamp must short-circuit, not walk a thousand days.
    ancient = mon - dt.timedelta(days=400)
    assert wd._weekday_age_h(ancient, mon) == pytest.approx(400 * 24)


def test_content_no_universe_cache_is_silent(tmp_path):
    # A fresh clone, or a market never scanned here, has no roster cache. That
    # is not a fault - same rule the backups probe uses for an absent dir.
    assert wd.probe_content(_tree(tmp_path, universe_age_h=None), NOW) == []


def test_content_stale_asx_roster_is_warning(tmp_path):
    t = _tree(tmp_path)
    _stamp_universe(t, {"asx": "2026-07-16T12:00:00+00:00"})   # Thu -> 48 weekday-h
    probs = wd.probe_content(t, NOW)
    assert [p["key"] for p in probs] == ["universe_stale_asx"]
    assert probs[0]["severity"] == "WARNING"
    assert "frozen" in probs[0]["msg"]


def test_content_weekend_gap_does_not_flag_a_weekday_market(tmp_path):
    # THE false-alarm case this probe had to survive: ASX scans Mon-Fri, so a
    # roster stamped at Friday's close is ~77h old by Monday lunch through
    # nobody's fault. Charged in weekday hours it is 29h - inside the limit.
    t = _tree(tmp_path)
    _stamp_universe(t, {"asx": "2026-07-17T06:37:00+00:00"})   # Fri ASX close
    assert wd.probe_content(t, NOW) == []


def test_content_crypto_roster_is_judged_on_wall_clock(tmp_path):
    # Crypto scans hourly 24/7, so for it a weekend is real downtime, not an
    # off-hours gap: same 20h stamp is stale for crypto and fine for ASX.
    t = _tree(tmp_path, universe_age_h=None)
    _stamp_universe(t, {"crypto": _iso(20.0), "asx": _iso(20.0)})
    probs = wd.probe_content(t, NOW)
    assert [p["key"] for p in probs] == ["universe_stale_crypto"]
    assert probs[0]["severity"] == "WARNING"


def test_content_unreadable_universe_cache_is_warning(tmp_path):
    t = _tree(tmp_path, universe_age_h=None)
    d = t / "data" / "universe_cache"
    d.mkdir(parents=True)
    (d / "asx.json").write_text("{not json", encoding="utf-8")
    probs = wd.probe_content(t, NOW)
    assert [p["key"] for p in probs] == ["universe_unreadable_asx"]


def test_content_stale_book_is_critical(tmp_path):
    probs = wd.probe_content(_tree(tmp_path, book_age_h=5.0), NOW)
    assert [p["key"] for p in probs] == ["book_stale"]
    assert probs[0]["severity"] == "CRITICAL"


def test_content_missing_book_is_critical(tmp_path):
    probs = wd.probe_content(_tree(tmp_path, with_book=False), NOW)
    assert any(p["key"] == "book_missing" and p["severity"] == "CRITICAL"
               for p in probs)


def test_content_thresholds_exact(tmp_path):
    # just inside every limit -> silent; just past -> fires
    ok = _tree(tmp_path / "a", book_age_h=3.9, crypto_age_h=3.9,
               pm_lag_days=1, backup_age_h=25.0)
    assert wd.probe_content(ok, NOW) == []
    bad = _tree(tmp_path / "b", book_age_h=4.1, crypto_age_h=4.1,
                pm_lag_days=2, backup_age_h=27.0)
    keys = {p["key"] for p in wd.probe_content(bad, NOW)}
    assert keys == {"book_stale", "crypto_scan_stale", "phasemap_stale",
                    "backup_stale"}


def test_phasemap_is_judged_by_its_oldest_market_whatever_its_runs_say(tmp_path):
    """Each market is scanned after its own close since 22 Dec 2026, so three
    run_dates are the usual state, and one Yahoo starves stays behind while
    phasemap.yml's newest run is green."""
    t = _tree(tmp_path)

    def lag(**days):
        for m, n in days.items():
            (t / "public" / "data" / "phasemap" / m / "latest.json").write_text(json.dumps(
                {"run_date": (NOW.date() - dt.timedelta(days=n)).isoformat()}), encoding="utf-8")
        return [p["key"] for p in wd.probe_content(t, NOW)]
    assert lag(asx=0, nasdaq=1, crypto=0) == []
    assert lag(asx=0, nasdaq=2, crypto=0) == ["phasemap_stale"]
    # Friday's NASDAQ scan (21:46 UTC) to a Saturday nightly landing as late as 18:30
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS} | {"phasemap.yml": [_run(20.8)]}
    assert wd.probe_runs(_runs_fetch(by), NOW, repo="x/y") == []


# -- the exchange-closure table must not lapse quietly (2026-12-22) ------------
# The bot books nothing on a closure listed in config.MARKET_HOLIDAYS. A table
# nobody extended fails in silence (every weekday past its last year reads as
# a session), so the watchdog raises it while there is still time. The dates
# are set against NOW here, never against the real calendar: no date bomb.

def _closures(monkeypatch, **last_day_in):
    monkeypatch.setattr(config, "MARKET_HOLIDAYS", {
        m: {(NOW.date() + dt.timedelta(days=n)).isoformat(): "Christmas Day"}
        for m, n in last_day_in.items()})


def test_the_shipped_closure_table_is_quiet_far_from_its_end(tmp_path):
    assert wd.probe_content(_tree(tmp_path), NOW) == []
    # ... and the notice is long enough to act on: a month or more
    assert config.WATCHDOG_HOLIDAY_TABLE_MIN_DAYS >= 30


def test_the_closure_table_alarm_starts_min_days_ahead_and_is_one_finding(tmp_path, monkeypatch):
    """ONE finding for the table, from the day the EARLIER market's last listed
    closure is WATCHDOG_HOLIDAY_TABLE_MIN_DAYS away (that day included): the
    markets are extended together, so it names every market's last date and
    is one red run, not one per market."""
    root = _tree(tmp_path)
    lead = config.WATCHDOG_HOLIDAY_TABLE_MIN_DAYS
    _closures(monkeypatch, asx=lead + 4, nasdaq=lead + 1)
    assert wd.probe_content(root, NOW) == []                 # a day too early: quiet
    _closures(monkeypatch, asx=lead + 4, nasdaq=lead)
    probs = wd.probe_content(root, NOW)
    assert [(p["key"], p["severity"]) for p in probs] == [("holiday_table", "CRITICAL")]
    msg = probs[0]["msg"]
    assert f"runs out in {lead} day(s)" in msg, msg
    for m, n in (("ASX", lead + 4), ("NASDAQ", lead)):
        assert f"{m} {(NOW.date() + dt.timedelta(days=n)).isoformat()}" in msg, msg
    assert "for every market" in msg and "scanner/config.py" in msg and msg.isascii()
    assert "tests/" not in msg, "adding a year is ONE edit, in config (tests/test_time_stop_cases.py holds a subset)"
    _closures(monkeypatch, asx=3, nasdaq=0)                             # still listed today: not lapsed yet
    probs = wd.probe_content(root, NOW)
    assert [p["key"] for p in probs] == ["holiday_table"] and "runs out today" in probs[0]["msg"]


def test_the_closure_table_alarm_reads_the_last_listed_closure_not_the_first(tmp_path, monkeypatch):
    """A table whose FIRST date is long past and whose last is far ahead is
    quiet (the other closure tests use one-date tables, where first == last)."""
    far = (NOW.date() + dt.timedelta(days=400)).isoformat()
    gone = (NOW.date() - dt.timedelta(days=100)).isoformat()
    monkeypatch.setattr(config, "MARKET_HOLIDAYS", {"asx": {gone: "x", far: "y"}, "nasdaq": {gone: "x", far: "y"}})
    assert wd.probe_content(_tree(tmp_path), NOW) == []


def test_a_closure_table_that_has_run_out_is_a_second_finding_naming_the_market(tmp_path, monkeypatch):
    """Past a market's last listed closure the bot treats every weekday as a
    session again, so the lapse is its own key: a NEW episode and a second red
    run, weeks after the first one was (evidently) missed."""
    root = _tree(tmp_path)
    _closures(monkeypatch, asx=3, nasdaq=-1)
    probs = {p["key"]: p for p in wd.probe_content(root, NOW)}
    assert sorted(probs) == ["holiday_table", "holiday_table_lapsed"]
    lapsed = probs["holiday_table_lapsed"]["msg"]
    assert "cannot be read for NASDAQ (" in lapsed and "ASX and" not in lapsed, lapsed
    assert (NOW.date() - dt.timedelta(days=1)).isoformat() in lapsed
    assert "runs out in 3 day(s)" in probs["holiday_table"]["msg"]
    assert all(p["severity"] == "CRITICAL" and p["msg"].isascii() for p in probs.values())
    # the red run's message says what happened and the one file to edit
    assert " - only the no-price-bar check now keeps the bot from trading on days that market is shut. " in lapsed
    assert lapsed.endswith("Add the coming year's closures for every market to config.MARKET_HOLIDAYS "
                           "(scanner/config.py)"), lapsed
    _closures(monkeypatch, asx=-3, nasdaq=-10)                          # both behind us: only the lapse
    probs = wd.probe_content(root, NOW)
    assert [p["key"] for p in probs] == ["holiday_table_lapsed"]
    assert "cannot be read for ASX and NASDAQ (" in probs[0]["msg"]
    assert (" - only the no-price-bar check now keeps the bot from trading on days those markets are "
            "shut. ") in probs[0]["msg"]


def test_the_day_before_the_last_listed_closure_is_not_called_today(tmp_path, monkeypatch):
    _closures(monkeypatch, asx=300, nasdaq=1)
    (p,) = wd.probe_content(_tree(tmp_path), NOW)
    assert "runs out in 1 day(s)" in p["msg"] and "today" not in p["msg"], p["msg"]


@pytest.mark.parametrize("table,who", [
    ({"asx": {}, "nasdaq": {"not a date": "x"}}, "ASX and NASDAQ"),
    ({}, "ASX and NASDAQ"),                                             # the whole table emptied
    (None, "ASX and NASDAQ"),
    ({"nasdaq": {"GOOD": "Christmas Day"}}, "ASX"),                     # a stock market's key gone
    ({"asx": None, "nasdaq": {"GOOD": "Christmas Day"}}, "ASX"),
    # one key the gate can never match is enough: it tests day.isoformat() membership
    ({"asx": {"1999-99-99": "x", "GOOD": "Christmas Day"}, "nasdaq": {"GOOD": "Christmas Day"}}, "ASX"),
    ({"asx": {"COMPACT": "New Year", "GOOD": "Christmas Day"}, "nasdaq": {"GOOD": "Christmas Day"}}, "ASX"),
    ({"asx": {20281225: "Christmas Day"}, "nasdaq": {"GOOD": "Christmas Day"}}, "ASX"),
    # a LIST of good dates still passes the gate's membership test; shut_all_day and
    # bot_rules.json cannot read it
    ({"asx": ["2099-12-25"], "nasdaq": {"GOOD": "Christmas Day"}}, "ASX"),
    (["2099-12-25"], "ASX and NASDAQ"),                                 # the table itself is not a dict
    ("asx", "ASX and NASDAQ"),
    (5, "ASX and NASDAQ"),
    (("asx", "nasdaq"), "ASX and NASDAQ"),
], ids=["empty + malformed", "whole table {}", "table None", "asx key missing", "asx None",
        "a malformed key that sorts first", "a compact date key", "a key that is not text",
        "a market that is a list of dates", "table a list", "table a string", "table a number", "table a tuple"])
def test_an_empty_or_unreadable_closure_table_is_critical_not_a_crash(tmp_path, monkeypatch, table, who):
    """The alarm walks the markets that HAVE A SESSION, not the table's own
    keys: an emptied table, a market dropped from it, or a key the gate's
    string test can never match would otherwise read as nothing to check while
    the bot trades every closure of that market again."""
    far = NOW.date() + dt.timedelta(days=400)

    def real(v):
        if not isinstance(v, dict):
            return v
        return {{"GOOD": far.isoformat(), "COMPACT": far.strftime("%Y%m%d")}.get(k, k): n for k, n in v.items()}

    monkeypatch.setattr(config, "MARKET_HOLIDAYS",
                        {m: real(v) for m, v in table.items()} if isinstance(table, dict) else table)
    probs = wd.probe_content(_tree(tmp_path), NOW)
    assert [(p["key"], p["severity"]) for p in probs] == [("holiday_table_lapsed", "CRITICAL")], probs
    msg = probs[0]["msg"]
    assert f"has run out or cannot be read for {who} (" in msg, msg
    assert "ASX none readable" in msg and msg.isascii()
    assert ("NASDAQ none readable" in msg) == ("NASDAQ" in who), msg


def test_the_closure_table_alarm_covers_every_market_with_a_session():
    """Crypto has no session gate and no closures; every other market in
    VIVEK_JOURNAL_SESSION is one the alarm must walk (a new stock market
    without a table entry is a lapse from its first day)."""
    stock = [m for m, hours in config.VIVEK_JOURNAL_SESSION.items() if hours]
    assert stock == ["asx", "nasdaq"] and config.VIVEK_JOURNAL_SESSION["crypto"] is None
    assert sorted(config.MARKET_HOLIDAYS) == sorted(stock)


def test_the_closure_table_alarm_is_raised_once_as_a_red_run_and_again_on_the_lapse(tmp_path, monkeypatch):
    """CRITICAL, so kill_switch.yml's watchdog-alarm job turns it into the one
    alarm that reaches the owner today (a red run): once for the whole table
    in November, and once more if it is left to run out."""
    root = _tree(tmp_path)
    _closures(monkeypatch, asx=14, nasdaq=10)
    findings = wd.probe_content(root, NOW)
    state, _, _ = wd.reconcile({}, findings, NOW)
    env = {"WATCHDOG_RAISE": "1"}
    assert [f["key"] for f in wd.raise_alarm(state, findings, NOW, env=env)] == ["holiday_table"]
    assert wd.raise_alarm(state, findings, NOW, env=env) == []          # the same episode: not again
    _closures(monkeypatch, asx=3, nasdaq=-1)                            # eleven days on, nobody extended it
    findings = wd.probe_content(root, NOW)
    state, _, _ = wd.reconcile(state, findings, NOW)
    assert [f["key"] for f in wd.raise_alarm(state, findings, NOW, env=env)] == ["holiday_table_lapsed"]
    assert wd.raise_alarm(state, findings, NOW, env=env) == []


# ── run-history probes ─────────────────────────────────────────────────────────

def _runs_fetch(by_wf):
    def fetch(url):
        for wf, runs in by_wf.items():
            if f"/workflows/{wf}/runs" in url:
                return {"workflow_runs": runs}
        return {"workflow_runs": []}
    return fetch


def _run(hours_ago, conclusion="success"):
    return {"conclusion": conclusion, "run_started_at": _iso(hours_ago)}


def test_runs_fresh_success_is_silent():
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    assert wd.probe_runs(_runs_fetch(by), NOW, repo="x/y") == []


def test_runs_old_success_fires_with_config_severity(monkeypatch):
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by["backup_book.yml"] = [_run(30.0)]         # limit 26h, CRITICAL
    by["scan.yml"] = [_run(30.0)]                # limit 12h IN-SESSION, WARNING
    # scan.yml is session_aware since 2026-09-21: wall-clock age no longer
    # decides it (that is the whole point -- a weekend is 52 wall hours and
    # zero session hours). Stub the session clock so this test keeps asking its
    # own question, which is whether the SEVERITY comes from config.
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 30.0)
    probs = wd.probe_runs(_runs_fetch(by), NOW, repo="x/y")
    got = {p["key"]: p["severity"] for p in probs}
    assert got == {"run_backup_book.yml": "CRITICAL", "run_scan.yml": "WARNING"}


def test_a_nightly_job_that_started_late_is_not_called_skipped_but_a_missed_one_is():
    """GitHub starts these three crons hours late. `late` is the oldest the last
    good run ever got before the next one had finished, over each one's last 100
    to 22 Dec 2026; at 26 h a check after every scan would have called one of them
    skipped on 15 of the 49 days to then. A night taken out of PhaseMap's or
    confluence's record leaves 35.4 h or more."""
    late = {"phasemap.yml": 32.53, "confluence.yml": 32.39, "alert_returns.yml": 30.47}
    by = {wf: [_run(late.get(wf, 0.5))] for wf in config.WATCHDOG_RUNS}
    assert wd.probe_runs(_runs_fetch(by), NOW, repo="x/y") == []
    by |= {wf: [_run(35.4)] for wf in late}
    assert {p["key"]: p["severity"] for p in wd.probe_runs(_runs_fetch(by), NOW, repo="x/y")} == {
        f"run_{wf}": "WARNING" for wf in late}


def test_a_weekend_never_alarms_the_scan_workflow_but_a_lost_session_does():
    """The reason session_hours_between exists (owner, 2026-09-21: scans stop
    outside market hours). Friday's last scan to Sunday night is ~50 wall hours
    and ZERO session hours, so the watchdog must stay silent; the same wall
    gap across a weekday IS a missed session and must fire."""
    import datetime as dt
    U = dt.timezone.utc
    fri_last = dt.datetime(2026, 9, 18, 21, 10, tzinfo=U)   # after the NASDAQ post-close scan
    sun_night = dt.datetime(2026, 9, 20, 22, 0, tzinfo=U)
    assert (sun_night - fri_last).total_seconds() / 3600 > 48, "fixture is not a weekend gap"
    assert wd.session_hours_between(fri_last, sun_night) == 0.0

    tue = dt.datetime(2026, 9, 15, 0, 0, tzinfo=U)
    wed = dt.datetime(2026, 9, 16, 0, 0, tzinfo=U)
    assert wd.session_hours_between(tue, wed) > config.WATCHDOG_RUNS["scan.yml"]["max_age_h"], \
        "a whole weekday with no scan must still breach the limit"


def test_session_hours_fails_QUIET_on_unusable_input():
    """A tz error inventing an outage is worse than missing one."""
    import datetime as dt
    U = dt.timezone.utc
    n = dt.datetime(2026, 9, 15, 0, 0, tzinfo=U)
    assert wd.session_hours_between(None, n) == 0.0
    assert wd.session_hours_between(n, None) == 0.0
    assert wd.session_hours_between(n, n) == 0.0
    assert wd.session_hours_between(n, n - dt.timedelta(hours=5)) == 0.0


def test_runs_latest_failure_is_suppressed_but_noted():
    """A red run already emailed via GitHub — the watchdog must stay quiet."""
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by["phasemap.yml"] = [_run(1.0, "failure"), _run(40.0)]
    notes = []
    probs = wd.probe_runs(_runs_fetch(by), NOW, repo="x/y", notes=notes)
    assert not any(p["key"] == "run_phasemap.yml" for p in probs)
    assert any("phasemap.yml" in n and "FAILED" in n for n in notes)


def test_runs_in_progress_is_ignored_when_picking_latest():
    """conclusion=None (running now) must not mask an old success."""
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by["backup_book.yml"] = [{"conclusion": None, "run_started_at": _iso(0.1)},
                             _run(30.0)]
    probs = wd.probe_runs(_runs_fetch(by), NOW, repo="x/y")
    assert any(p["key"] == "run_backup_book.yml" and p["severity"] == "CRITICAL"
               for p in probs)


def test_runs_never_ran_is_note_not_breach():
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by["confluence.yml"] = []
    notes = []
    probs = wd.probe_runs(_runs_fetch(by), NOW, repo="x/y", notes=notes)
    assert not any("confluence" in p["key"] for p in probs)
    assert any("confluence.yml" in n for n in notes)


def test_runs_fetch_error_is_note_not_crash():
    def boom(url):
        raise RuntimeError("api down")
    notes = []
    assert wd.probe_runs(boom, NOW, repo="x/y", notes=notes) == []
    assert len(notes) == len(config.WATCHDOG_RUNS)


# (The /api/tick endpoint probes lived here. The cloud stop/target watcher and
#  the manual journal it served were removed 2026-09-21, and probe_endpoints
#  with them — a service that no longer exists needs no liveness test.)

# ── alert state machine (the anti-spam core) ───────────────────────────────────

def _f(key, sev="WARNING"):
    return {"key": key, "severity": sev, "msg": key}


def test_state_first_detection_alerts_once():
    state, alerts, rec = wd.reconcile({}, [_f("a")], NOW)
    assert [a["key"] for a in alerts] == ["a"] and rec == []
    # 5 minutes later, still breached -> NO new alert
    later = NOW + dt.timedelta(minutes=5)
    state2, alerts2, _ = wd.reconcile(state, [_f("a")], later)
    assert alerts2 == []
    assert state2["a"]["first"] == state["a"]["first"]   # breach start kept


def test_state_renotifies_after_interval():
    state, _, _ = wd.reconcile({}, [_f("a")], NOW)
    later = NOW + dt.timedelta(hours=config.WATCHDOG_RENOTIFY_HOURS + 0.1)
    _, alerts, _ = wd.reconcile(state, [_f("a")], later)
    assert [a["key"] for a in alerts] == ["a"]


def test_state_recovery_reported_once_then_forgotten():
    state, _, _ = wd.reconcile({}, [_f("a")], NOW)
    state2, alerts, rec = wd.reconcile(state, [], NOW + dt.timedelta(hours=1))
    assert alerts == [] and rec == ["a"] and state2 == {}
    _, _, rec2 = wd.reconcile(state2, [], NOW + dt.timedelta(hours=2))
    assert rec2 == []                                    # no repeat


def test_state_mixed_new_ongoing_recovered():
    state, _, _ = wd.reconcile({}, [_f("old"), _f("gone")], NOW)
    later = NOW + dt.timedelta(hours=1)
    state2, alerts, rec = wd.reconcile(state, [_f("old"), _f("new")], later)
    assert [a["key"] for a in alerts] == ["new"]         # only the new one
    assert rec == ["gone"]
    assert set(state2) == {"old", "new"}


# ── job-judged run history (REFINE200 #80) ─────────────────────────────────────

def _jobs_fetch(by_wf, jobs_by_id, boom_jobs=False):
    """Runs per workflow plus a jobs API: {run id: {job name: conclusion}}."""
    def fetch(url):
        if "/actions/runs/" in url and "/jobs" in url:
            if boom_jobs:
                raise RuntimeError("jobs api down")
            rid = int(url.split("/actions/runs/")[1].split("/")[0])
            return {"jobs": [{"name": n, "conclusion": c}
                             for n, c in jobs_by_id.get(rid, {}).items()]}
        for wf, runs in by_wf.items():
            if f"/workflows/{wf}/runs" in url:
                return {"workflow_runs": runs}
        return {"workflow_runs": []}
    return fetch


def _rid(rid, hours_ago, conclusion="success"):
    return {"id": rid, "conclusion": conclusion, "run_started_at": _iso(hours_ago)}


def _fresh_except(**over):
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by.update(over)
    return by


def test_a_gate_skipped_scan_run_is_not_a_successful_scan(monkeypatch):
    """THE #80 BUG: scan.yml's gate skips the `scan` job on most superset
    crons and the RUN still concludes success, so a scan that has not run for
    30 session-hours read as healthy off a skip from half an hour ago."""
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: _age_h_of(a, b))
    by = _fresh_except(**{"scan.yml": [_rid(1, 0.5), _rid(2, 1.5), _rid(3, 30.0)]})
    jobs = {1: {"gate": "success", "scan": "skipped"},
            2: {"gate": "success", "scan": "skipped"},
            3: {"gate": "success", "scan": "success"}}
    probs = wd.probe_runs(_jobs_fetch(by, jobs), NOW, repo="x/y")
    assert [p["key"] for p in probs] == ["run_scan.yml"]
    assert "30.0h ago" in probs[0]["msg"]
    # the same history with a real scan half an hour ago is silent
    jobs[1]["scan"] = "success"
    assert wd.probe_runs(_jobs_fetch(by, jobs), NOW, repo="x/y") == []


def _age_h_of(a, b):
    return (b - a).total_seconds() / 3600.0


def test_a_jobs_api_error_falls_back_to_the_runs_own_conclusion():
    """Fail-quiet, like the runs API: an outage must not invent a finding."""
    by = _fresh_except(**{"scan.yml": [_rid(1, 0.5), _rid(3, 30.0)]})
    notes = []
    probs = wd.probe_runs(_jobs_fetch(by, {}, boom_jobs=True), NOW, repo="x/y",
                          notes=notes)
    assert probs == []
    assert any("scan.yml" in n and "jobs lookup failed" in n for n in notes)


def test_a_run_that_lists_no_such_job_keeps_its_own_conclusion():
    by = _fresh_except(**{"scan.yml": [_rid(1, 0.5)]})
    assert wd.probe_runs(_jobs_fetch(by, {1: {"other": "success"}}), NOW, repo="x/y") == []


def test_a_window_with_no_real_run_alarms_only_when_its_own_age_breaches(monkeypatch):
    """No run in the window did the work, so the newest real one is OLDER than
    the window: its age is a lower bound. Breach -> finding; else a note."""
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: _age_h_of(a, b))
    skipped = {i: {"scan": "skipped"} for i in range(1, 4)}
    old = _fresh_except(**{"scan.yml": [_rid(1, 1.0), _rid(2, 5.0), _rid(3, 20.0)]})
    probs = wd.probe_runs(_jobs_fetch(old, skipped), NOW, repo="x/y")
    assert [p["key"] for p in probs] == ["run_scan.yml"]
    assert "no run of its `scan` job succeeded in the last 3 runs" in probs[0]["msg"]
    young = _fresh_except(**{"scan.yml": [_rid(1, 1.0), _rid(2, 2.0), _rid(3, 3.0)]})
    notes = []
    assert wd.probe_runs(_jobs_fetch(young, skipped), NOW, repo="x/y", notes=notes) == []
    assert any("inside the limit so far" in n for n in notes)


def test_the_jobs_lookups_are_capped(monkeypatch):
    monkeypatch.setattr(config, "WATCHDOG_JOB_LOOKUPS", 2)
    calls = []
    runs = [_rid(i, 0.1 * i) for i in range(1, 9)]
    base = _jobs_fetch(_fresh_except(**{"scan.yml": runs}),
                       {i: {"scan": "skipped"} for i in range(1, 9)})

    def fetch(url):
        if "/jobs" in url and "/runs/" in url:
            calls.append(url)
        return base(url)
    wd.probe_runs(fetch, NOW, repo="x/y")
    assert len([u for u in calls if "/runs/" in u]) == 2


def test_the_kill_switch_workflow_is_not_watched():
    """Owner, 2026-10-14 ("drop it"): GitHub runs kill_switch.yml every 4-7h,
    so a run-age probe on it alarmed from its own run on nearly every run --
    a scheduler drop, not an outage. Re-adding it brings the emails back."""
    assert "kill_switch.yml" not in config.WATCHDOG_RUNS
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by["kill_switch.yml"] = [_run(30.0)]
    assert wd.probe_runs(_runs_fetch(by), NOW, repo="x/y") == []


def test_the_crypto_bot_workflow_is_not_watched_either():
    """The same false alarm (2026-12-21). The hourly crypto scan is
    cron-job.org's ping running scan.yml; crypto_bot.yml is GitHub's late
    backup and mostly skips, so a 3h limit on its own runs warned on most days
    about a market scanned every hour. Crypto itself is measured by its book
    and its scan file (test_crypto_that_really_stops_still_raises_the_alarm)."""
    assert "crypto_bot.yml" not in config.WATCHDOG_RUNS
    by = {wf: [_run(0.5)] for wf in config.WATCHDOG_RUNS}
    by["crypto_bot.yml"] = [_run(9.7)]
    assert wd.probe_runs(_runs_fetch(by), NOW, repo="x/y") == []


def test_the_judged_jobs_exist_in_their_workflows():
    """A renamed job would read as 'no such job' and silently fall back to the
    run's conclusion -- the very bug #80 fixed."""
    import yaml
    for wf, spec in config.WATCHDOG_RUNS.items():
        if spec.get("job"):
            doc = yaml.safe_load((wd.ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8"))
            job = doc["jobs"].get(spec["job"])
            assert job is not None, f"{wf} has no job {spec['job']!r}"
            assert "name" not in job, f"{wf}:{spec['job']} has a display name; the API reports that"


def test_the_backtest_workflows_are_watched_at_their_cadence():
    """REFINE200 #79: a weekly and a monthly evidence refresh, each alarming
    about a day after a dropped run -- never inside its own cadence."""
    import yaml
    for wf, cadence_h in (("lens_backtest.yml", 7 * 24), ("vivek_backtest.yml", 31 * 24)):
        spec = config.WATCHDOG_RUNS[wf]
        assert cadence_h < spec["max_age_h"] <= cadence_h + 48, wf
        doc = yaml.safe_load((wd.ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8"))
        crons = [c["cron"] for c in doc[True]["schedule"]]
        want = "0 8 * * 0" if wf == "lens_backtest.yml" else "0 8 1 * *"
        assert crons == [want], f"{wf} cadence moved: re-check its WATCHDOG_RUNS limit"


# ── the run page carries it (REFINE200 #77) ────────────────────────────────────

def _live_run(monkeypatch, tmp_path, findings, state=None, env=None, now=NOW, said=None, dry_run=False,
              delivers=(), github=None):
    st = tmp_path / "state.json"
    if state is not None:
        st.write_text(json.dumps(state), encoding="utf-8")
    out = tmp_path / "gh_output"
    out.write_text("", encoding="utf-8")
    monkeypatch.setenv("WATCHDOG_STATE", str(st))
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("WATCHDOG_RAISE", raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(wd, "probe_content", lambda root, n: list(findings))
    # `github`: what answers for GitHub's API, read by the real probe. None = no run history.
    monkeypatch.setattr(wd, "probe_runs", _REAL_RUNS if github else lambda *a, **k: [])
    monkeypatch.setattr(wd, "_default_fetch", github)
    # `delivers`: the channels the stubbed dispatch says accepted each message (none by default).
    monkeypatch.setattr(wd, "_dispatch",
                        lambda sev, text: (said.append(text) if said is not None else None) or list(delivers))
    # The findings are the ones handed in. The two readers left would open THIS checkout's
    # book, which every scan rewrites: a halted share in it is a finding of its own.
    monkeypatch.setattr(wd, "probe_held_prices", lambda *a: [])
    monkeypatch.setattr(wd, "unanswered_unread", lambda root: set())
    res = wd.run(dry_run=dry_run, now=now)
    return res, json.loads(st.read_text(encoding="utf-8")), out.read_text(encoding="utf-8")


def test_the_last_market_running_out_is_not_announced_as_a_recovery(monkeypatch, tmp_path, capsys):
    """The early warning (holiday_table) stops being emitted on the day the
    last market's list runs out. That is the table lapsing, so no "recovered"
    notice for it while the lapse is open; once the table is extended both
    keys recover, truthfully."""
    state = {"holiday_table": {"first": _iso(100), "last_alert": _iso(1), "raised": _iso(100)},
             "holiday_table_lapsed": {"first": _iso(90), "last_alert": _iso(1), "raised": _iso(90)}}
    res, new_state, _ = _live_run(monkeypatch, tmp_path, [_f("holiday_table_lapsed", "CRITICAL")], state=state)
    assert res["recovered"] == [] and "Watchdog recovered" not in capsys.readouterr().out
    assert sorted(new_state) == ["holiday_table_lapsed"]
    res, _, _ = _live_run(monkeypatch, tmp_path, [], state=state)          # the table extended: both recover
    assert res["recovered"] == ["holiday_table", "holiday_table_lapsed"]
    assert "::notice title=Watchdog recovered::holiday_table, holiday_table_lapsed" in capsys.readouterr().out
    # any other key recovering beside an open lapse is still announced, and the TEXT a
    # channel is sent says the same: one recovery message, never naming the early warning
    said = []
    res, _, _ = _live_run(monkeypatch, tmp_path, [_f("holiday_table_lapsed", "CRITICAL")], said=said,
                          state=dict(state, book_stale={"first": _iso(5), "last_alert": _iso(1)}))
    assert res["recovered"] == ["book_stale"]
    rec = [t for t in said if "recovered" in t]
    assert len(rec) == 1 and "book_stale" in rec[0] and "holiday_table" not in rec[0], said
    # a dry run reports the same thing (the filter is not part of the sending)
    capsys.readouterr()
    res, _, _ = _live_run(monkeypatch, tmp_path, [_f("holiday_table_lapsed", "CRITICAL")], state=state, dry_run=True)
    assert res["recovered"] == [] and " 0 recovered" in capsys.readouterr().out


def test_a_due_finding_is_annotated_on_the_run_page(monkeypatch, tmp_path, capsys):
    _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL"), _f("pm", "WARNING")])
    out = capsys.readouterr().out
    assert "::error title=Watchdog CRITICAL::book_stale" in out
    assert "::warning title=Watchdog WARNING::pm" in out


def test_a_finding_not_due_a_reminder_is_not_re_annotated(monkeypatch, tmp_path, capsys):
    state = {"book_stale": {"first": _iso(1), "last_alert": _iso(1)}}
    _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")], state=state)
    assert "::error" not in capsys.readouterr().out


def test_the_annotation_escapes_what_github_would_read_as_commands():
    a = wd._annotation("error", "a: b, c", "50% done\nnext")
    assert a == "::error title=a%3A b%2C c::50%25 done%0Anext"


def test_an_undelivered_alert_names_the_missing_secrets(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", True)  # secrets-path test; the real flag is the owner's mute
    res, _, _ = _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")])
    out = capsys.readouterr().out
    assert "CRITICAL alert NOT delivered: telegram (secret(s) not set: " \
           "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)" in out
    assert "GBS_SMTP_HOST" in out


# ── the red-run alarm (REFINE200 #77) ──────────────────────────────────────────

RAISE = {"WATCHDOG_RAISE": "1"}


def test_a_critical_is_raised_once_per_episode(monkeypatch, tmp_path):
    crit = [_f("book_stale", "CRITICAL")]
    res, state, out = _live_run(monkeypatch, tmp_path, crit, env=RAISE)
    assert [a["key"] for a in res["alarm"]] == ["book_stale"]
    assert out == "alarm=book_stale\n"
    assert state["book_stale"]["raised"] == NOW.isoformat(timespec="seconds")
    # next run: same episode -> no alarm, and the stamp survives a REMINDER
    later = NOW + dt.timedelta(hours=config.WATCHDOG_RENOTIFY_HOURS + 1)
    res2, state2, out2 = _live_run(monkeypatch, tmp_path, crit, env=RAISE, now=later)
    assert res2["alarm"] == [] and out2 == "alarm=\n"
    assert state2["book_stale"]["raised"] == state["book_stale"]["raised"]
    # recovery, then a NEW episode raises again
    _live_run(monkeypatch, tmp_path, [], env=RAISE, now=later)
    res3, _, _ = _live_run(monkeypatch, tmp_path, crit, env=RAISE, now=later)
    assert [a["key"] for a in res3["alarm"]] == ["book_stale"]


def test_the_closure_table_alarm_repeats_weekly_and_no_other_alarm_does(monkeypatch, tmp_path):
    """Owner, 2026-12-22: the holiday-list reminder is a red run every 7 days
    while it stays open; every other CRITICAL keeps one red run per episode.
    The GitHub key's expiry (phase 2, the same day) is the only other weekly
    one; its own cadence is pinned in test_the_key_alarm_repeats_weekly_..."""
    assert config.WATCHDOG_ALARM_REPEAT_DAYS == {
        "holiday_table": 7, "holiday_table_lapsed": 7,
        "dispatch_token": 7, "dispatch_token_expired": 7}
    both = [_f("holiday_table", "CRITICAL"), _f("book_stale", "CRITICAL")]
    res, _, _ = _live_run(monkeypatch, tmp_path, both, env=RAISE)
    assert sorted(a["key"] for a in res["alarm"]) == ["book_stale", "holiday_table"]
    almost = NOW + dt.timedelta(days=7) - dt.timedelta(minutes=1)
    res, _, _ = _live_run(monkeypatch, tmp_path, both, env=RAISE, now=almost)
    assert res["alarm"] == []
    week = NOW + dt.timedelta(days=7)
    res, state, _ = _live_run(monkeypatch, tmp_path, both, env=RAISE, now=week)
    assert [a["key"] for a in res["alarm"]] == ["holiday_table"]
    assert state["holiday_table"]["raised"] == week.isoformat(timespec="seconds")
    res, _, _ = _live_run(monkeypatch, tmp_path, both, env=RAISE, now=week + dt.timedelta(days=1))
    assert res["alarm"] == []


def test_a_critical_first_seen_by_the_other_host_is_raised_by_this_one(monkeypatch, tmp_path):
    seen = {"book_stale": {"first": _iso(0.4), "last_alert": _iso(0.4)}}   # crypto_bot alerted
    res, _, _ = _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")],
                          state=seen, env=RAISE)
    assert [a["key"] for a in res["alarm"]] == ["book_stale"]


def test_only_the_raising_host_and_only_criticals_raise(monkeypatch, tmp_path):
    res, _, out = _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")])
    assert res["alarm"] == [] and out == "alarm=\n"          # no WATCHDOG_RAISE
    res, _, _ = _live_run(monkeypatch, tmp_path, [_f("pm", "WARNING")], env=RAISE)
    assert res["alarm"] == []


def test_a_channel_that_took_the_alert_carries_it_instead(monkeypatch, tmp_path):
    """A CRITICAL a channel ACCEPTED is not raised as a red run too; the state
    remembers it (`told`), so no later check raises it either.

    RULE CHANGED 2026-12-22 (the phone push). This test used to hold "a
    CONFIGURED critical channel carries it": secrets set, a dispatch that
    delivered nothing, and no alarm. That was harmless while no channel was
    ever configured. The day one is, a send the service refuses would have
    told nobody and switched the failure email off as well; see the next test."""
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", True)  # secrets-path test; the real flag is the owner's mute
    env = dict(RAISE, TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_CHAT_ID="-9")
    crit = [_f("book_stale", "CRITICAL")]
    res, state, out = _live_run(monkeypatch, tmp_path, crit, env=env, delivers=["telegram"])
    assert res["alarm"] == [] and out == "alarm=\n"
    assert state["book_stale"]["told"] == NOW.isoformat(timespec="seconds") and "raised" not in state["book_stale"]
    # still open at the next reminder, and the channel is down by then: it was told, so still no red run
    later = NOW + dt.timedelta(hours=config.WATCHDOG_RENOTIFY_HOURS + 1)
    res, state2, _ = _live_run(monkeypatch, tmp_path, crit, env=env, now=later)
    assert res["alarm"] == [] and state2["book_stale"]["told"] == state["book_stale"]["told"]


def test_a_configured_channel_that_did_not_deliver_does_not_stop_the_red_run(monkeypatch, tmp_path, capsys):
    """Configured is not delivered. With the secrets set and the send refused,
    the failure email is the only thing left that can reach the owner."""
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", True)
    env = dict(RAISE, TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_CHAT_ID="-9")
    res, state, out = _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")], env=env)
    assert [a["key"] for a in res["alarm"]] == ["book_stale"] and out == "alarm=book_stale\n"
    assert "told" not in state["book_stale"] and state["book_stale"]["raised"] == NOW.isoformat(timespec="seconds")
    assert "telegram (configured, but the send failed - see the log)" in capsys.readouterr().out


def test_a_dry_run_raises_nothing_and_writes_nothing(monkeypatch, tmp_path):
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("WATCHDOG_RAISE", "1")
    monkeypatch.setenv("WATCHDOG_STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(wd, "probe_content", lambda root, n: [_f("book_stale", "CRITICAL")])
    monkeypatch.setattr(wd, "probe_runs", lambda *a, **k: [])
    res = wd.run(dry_run=True, now=NOW)
    assert res["alarm"] == [] and not out.exists()
    assert not (tmp_path / "state.json").exists()


def test_the_kill_switch_workflow_raises_from_a_separate_job():
    """The alarm must fail a job that is NOT the kill-switch check: a red
    `check` would read as a failed kill switch and skip actions/cache's
    post-save, so the once-per-episode state would never persist."""
    import yaml
    doc = yaml.safe_load((wd.ROOT / ".github" / "workflows" / "kill_switch.yml").read_text(encoding="utf-8"))
    check = doc["jobs"]["check"]
    step = next(s for s in check["steps"] if s.get("name") == "Freshness watchdog")
    assert step["id"] == "watchdog" and step["env"]["WATCHDOG_RAISE"] == "1"
    assert step is check["steps"][-1], "the watchdog runs after the kill-switch check"
    assert check["outputs"]["watchdog_alarm"] == "${{ steps.watchdog.outputs.alarm }}"
    alarm = doc["jobs"]["watchdog-alarm"]
    assert alarm["needs"] == "check"
    assert alarm["if"] == "needs.check.outputs.watchdog_alarm != ''"
    assert alarm["permissions"] == {} and alarm["timeout-minutes"] <= 5
    assert "exit 1" in alarm["steps"][-1]["run"]
    crypto = (wd.ROOT / ".github" / "workflows" / "crypto_bot.yml").read_text(encoding="utf-8")
    assert "WATCHDOG_RAISE" not in crypto, "one raising host, so one red run per episode"


# ── the alarm rides the scans (NEXT100 #74) ────────────────────────────────────
#
# GitHub ran the kill switch's half-hourly cron about 3 times a day, and that
# workflow is the only one that can turn a CRITICAL finding into a failure
# email. Every finished scan wakes it now, about 45 on a weekday and 30 at a
# weekend.

def _workflow(name: str) -> dict:
    import yaml
    return yaml.safe_load((wd.ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def test_every_finished_scan_wakes_the_kill_switch():
    """workflow_run matches the other workflow's `name:`: a typo or a rename
    there is a wake-up that silently never fires."""
    on = _workflow("kill_switch.yml")[True]
    wake = on["workflow_run"]
    names = {_workflow(p.name)["name"]: p.name
             for p in (wd.ROOT / ".github" / "workflows").glob("*.yml")}
    assert sorted(names.get(w) for w in wake["workflows"]) == ["crypto_bot.yml", "scan.yml"]
    assert wake["types"] == ["completed"], "a failed scan is when the check is wanted most"
    assert [c["cron"] for c in on["schedule"]] == ["15,45 * * * *"], "GitHub's cron stays, as the fallback"


def test_a_wake_up_brings_nothing_from_outside_to_the_broker_keys():
    """The check holds the broker keys, and the repository is public. Nobody
    outside can start the two scans that wake it; a pull request that brings
    its own workflow under the same name, from a fork's branch called main,
    does not count; and the code that runs is always this repository's own."""
    for wf in ("scan.yml", "crypto_bot.yml"):
        assert set(_workflow(wf)[True]) == {"schedule", "workflow_dispatch"}, wf
    doc = _workflow("kill_switch.yml")
    assert set(doc[True]) == {"schedule", "workflow_run", "workflow_dispatch"}
    assert doc[True]["workflow_run"]["branches"] == ["main"]
    check = doc["jobs"]["check"]
    assert check["if"] == (
        "github.event_name != 'workflow_run' || "
        "github.event.workflow_run.head_repository.full_name == github.repository")
    checkout = next(s for s in check["steps"]
                    if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"] == {"ref": "${{ github.ref }}"}, (
        "main's tip on a wake-up: the book the scan has just pushed")
    assert json.dumps(doc["jobs"]).count("github.event.workflow_run") == 1, (
        "nothing from the run that finished is read, except whose it was")


def test_one_check_at_a_time_and_none_is_cut_short():
    doc = _workflow("kill_switch.yml")
    assert doc["concurrency"] == {"group": "kill-switch", "cancel-in-progress": False}
    assert not any("concurrency" in job for job in doc["jobs"].values())


def test_a_days_wake_ups_raise_one_episode_once(monkeypatch, tmp_path):
    """45 checks a day must not mean 45 red runs."""
    crit = [_f("book_stale", "CRITICAL")]
    raised = []
    for i in range(45):
        res, _, _ = _live_run(monkeypatch, tmp_path, crit, env=RAISE,
                              now=NOW + dt.timedelta(minutes=32 * i))
        raised += [(i, a["key"]) for a in res["alarm"]]
    assert raised == [(0, "book_stale")]


def test_a_crypto_run_in_progress_cannot_make_the_alarm_go_off_twice(monkeypatch, tmp_path):
    """crypto_bot.yml reads the watchdog's memory minutes before it ends, and
    the scan it queued behind has just woken the kill switch. If it saved its
    copy too, the newest memory would be the one from before the alarm, and the
    next check would raise the same episode again. So the kill switch is the
    only one that saves (actions/cache saves when the job ends;
    actions/cache/restore never does)."""
    memory = [{"book_stale": {"first": _iso(1), "last_alert": _iso(1)}}]

    def host(wf, job):
        step = next(s for s in _workflow(wf)["jobs"][job]["steps"]
                    if (s.get("with") or {}).get("path") == ".cache/watchdog_state.json")
        assert step["with"]["restore-keys"].split() == ["watchdog-state-"], wf
        return step["uses"].split("@")[0] == "actions/cache"

    def check(state, env, saves):
        res, new, _ = _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")],
                                state=state, env=env)
        if saves:
            memory.append(new)
        return [a["key"] for a in res["alarm"]]

    crypto_saves, kill_saves = host("crypto_bot.yml", "crypto"), host("kill_switch.yml", "check")
    crypto_read = memory[-1]                                  # the crypto job starts
    assert check(memory[-1], RAISE, kill_saves) == ["book_stale"]
    assert check(crypto_read, {"WATCHDOG_RAISE": ""}, crypto_saves) == []       # and ends
    assert check(memory[-1], RAISE, kill_saves) == [], "one episode, one red run"


# ── channel diagnostics (REFINE200 #127) ──────────────────────────────────────

def test_the_telegram_mute_is_named_not_hidden(monkeypatch):
    """TELEGRAM_ENABLED stays the owner's mute (kept False in REFINE200), but a
    NOT-delivered line must name it rather than blame the secrets alone."""
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", False)
    env = {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "42"}
    assert wd.channel_problem("telegram", env) == "muted by config.TELEGRAM_ENABLED = False"
    assert wd.channel_problem("telegram", {}) == (
        "muted by config.TELEGRAM_ENABLED = False; "
        "secret(s) not set: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID")


def test_channel_problem_names_the_real_reason(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", True)
    env = {}
    assert wd.channel_problem("telegram", env) == \
        "secret(s) not set: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID"
    env = {"TELEGRAM_BOT_TOKEN": "﻿123:abc", "TELEGRAM_CHAT_ID": " "}
    assert wd.channel_problem("telegram", env) == "secret(s) not set: TELEGRAM_CHAT_ID"
    env["TELEGRAM_CHAT_ID"] = "-9"
    assert wd.channel_problem("telegram", env) == ""
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", False)
    assert "TELEGRAM_ENABLED" in wd.channel_problem("telegram", env)
    assert wd.channel_problem("pigeon", env) == "no sender for this channel"


def test_the_self_test_says_why_each_channel_did_not_deliver(monkeypatch, capsys):
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", True)  # secrets-path test; the real flag is the owner's mute
    monkeypatch.setattr(wd, "_dispatch", lambda sev, text: [])
    wd.test_alert()
    out = capsys.readouterr().out
    assert "NOT delivered: telegram (secret(s) not set: TELEGRAM_BOT_TOKEN, " \
           "TELEGRAM_CHAT_ID)" in out
    assert "unconfigured or failing" not in out
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-9")
    wd.test_alert()
    assert "telegram (configured, but the send failed" in capsys.readouterr().out


# ── assert_staged.sh (the must-change gate) ────────────────────────────────────

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _gate(cwd, script, *args):
    return subprocess.run(["bash", str(script), *args],
                          cwd=cwd, capture_output=True, text=True)


def test_assert_staged_gate(tmp_path):
    import pathlib
    script = pathlib.Path(wd.ROOT) / "scripts" / "assert_staged.sh"
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-q", "--allow-empty", "-m", "init")
    (repo / "book.json").write_text("{}", encoding="utf-8")

    # nothing staged -> hard fail with the loud marker
    r = _gate(repo, script, "test", "book.json")
    assert r.returncode == 1 and "ASSERT-STAGED FAILED" in r.stdout

    # staged NEW file -> pass; staged MODIFICATION -> pass
    _git(repo, "add", "book.json")
    assert _gate(repo, script, "test", "book.json").returncode == 0
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-q", "-m", "add")
    (repo / "book.json").write_text('{"x": 1}', encoding="utf-8")
    _git(repo, "add", "book.json")
    assert _gate(repo, script, "test", "book.json").returncode == 0

    # any-of semantics: second path staged is enough
    r = _gate(repo, script, "test", "missing.json", "book.json")
    assert r.returncode == 0



# ── NEXT100 #13: each stock market on its own session clock ────────────────────
#
# The book probe's min() age is satisfied by crypto's hourly run 24/7, so a dead
# ASX or NASDAQ clock never reached it. Each stock market is now judged on its
# OWN canonical book, in hours of its own trading session.

UTC = dt.timezone.utc


def _at(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def _books(root, stamps: dict):
    """Canonical per-market books stamped as given (UTC ISO) + the combined view."""
    j = root / "journal"
    j.mkdir(parents=True, exist_ok=True)
    (j / "vivek_bot_book.json").write_text(json.dumps(
        {"open": [], "closed": [], "updated_at": max(stamps.values())}), encoding="utf-8")
    for m, ts in stamps.items():
        (j / f"vivek_bot_book.{m}.json").write_text(json.dumps(
            {"version": 2, "market": m, "open": [], "closed": [], "updated_at": ts}),
            encoding="utf-8")
    return root


# Tue 3 Nov 2026 03:00 UTC = 14:00 AEDT (ASX in session) = Mon 22:00 EST.
ASX_IN_SESSION = _at("2026-11-03T03:00:00Z")


def test_a_quiet_asx_is_critical_while_crypto_keeps_the_combined_book_fresh(tmp_path):
    root = _books(tmp_path, {
        "asx": "2026-11-02T05:00:00+00:00",      # Mon 16:00 AEDT: 0.75 + 3.0 session h
        "nasdaq": "2026-11-02T21:45:00+00:00",   # Mon 16:45 EST: no session since
        "crypto": "2026-11-03T02:48:00+00:00",   # 12 minutes ago
    })
    probs = wd.probe_content(root, ASX_IN_SESSION)
    assert [p["key"] for p in probs] == ["scan_stale_asx"], probs
    f = probs[0]
    assert f["severity"] == "CRITICAL"
    assert "ASX" in f["msg"] and "3.8 hours of its own trading session" in f["msg"], f["msg"]
    assert f"limit {config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H:.0f}h" in f["msg"]
    assert f["msg"].isascii(), "scanner logs are ASCII-only (cp1252 consoles)"


def test_exactly_at_the_line_is_silent_and_one_minute_past_it_is_not(tmp_path):
    base = {"nasdaq": "2026-11-02T21:45:00+00:00", "crypto": "2026-11-03T02:48:00+00:00"}
    at_line = _books(tmp_path / "a", {**base, "asx": "2026-11-02T05:45:00+00:00"})   # 3.0h
    assert wd.probe_content(at_line, ASX_IN_SESSION) == []
    past = _books(tmp_path / "b", {**base, "asx": "2026-11-02T05:44:00+00:00"})      # 3.02h
    assert [p["key"] for p in wd.probe_content(past, ASX_IN_SESSION)] == ["scan_stale_asx"]


def test_the_weekend_and_the_night_never_count(tmp_path):
    # Mon 2 Nov 00:30 UTC = 11:30 AEDT Monday; Friday's 16:45 close was 66h of
    # wall clock ago but only 0.5h of ASX session. NASDAQ: Sunday evening.
    root = _books(tmp_path, {
        "asx": "2026-10-30T05:45:00+00:00",
        "nasdaq": "2026-10-30T20:45:00+00:00",
        "crypto": "2026-11-02T00:10:00+00:00",
    })
    assert wd.probe_content(root, _at("2026-11-02T00:30:00Z")) == []


def test_nasdaq_is_judged_on_its_own_clock(tmp_path):
    # Tue 3 Nov 19:00 UTC = 14:00 EST: NASDAQ last saved Monday's 16:45 close,
    # so 10:30-14:00 today = 3.5 session h. ASX saved its own close (Tue 16:45
    # AEDT) and is shut now (Wed 06:00 AEDT).
    root = _books(tmp_path, {
        "asx": "2026-11-03T05:45:00+00:00",
        "nasdaq": "2026-11-02T21:45:00+00:00",
        "crypto": "2026-11-03T18:40:00+00:00",
    })
    probs = wd.probe_content(root, _at("2026-11-03T19:00:00Z"))
    assert [p["key"] for p in probs] == ["scan_stale_nasdaq"], probs
    assert "3.5 hours" in probs[0]["msg"]


def test_crypto_keeps_its_own_rule_and_gets_no_session_finding(tmp_path):
    # A day-old crypto book behind fresh stock books: the min() rule stays
    # satisfied (unchanged), and no session finding is ever raised for crypto.
    root = _books(tmp_path, {
        "asx": "2026-11-03T02:10:00+00:00",
        "nasdaq": "2026-11-02T21:45:00+00:00",
        "crypto": "2026-11-02T03:00:00+00:00",
    })
    keys = {p["key"] for p in wd.probe_content(root, ASX_IN_SESSION)}
    assert not any(k.endswith("crypto") for k in keys), keys
    assert "book_stale" not in keys


def test_crypto_that_really_stops_still_raises_the_alarm(monkeypatch, tmp_path):
    """crypto_bot.yml's own runs are not watched, so this is what is left to
    see a dead crypto scan, whichever workflow should have run it: its scan
    file, and on a weekend (both stock markets shut, nothing else saving a
    book) the CRITICAL that goes red."""
    saturday = _at("2026-11-07T06:00:00Z")

    def found(hours):
        at = (saturday - dt.timedelta(hours=hours)).isoformat()
        root = _books(tmp_path / f"{hours}h", {
            "asx": "2026-11-06T05:45:00+00:00",          # Friday's closes
            "nasdaq": "2026-11-06T21:45:00+00:00",
            "crypto": at})
        (root / "public" / "data").mkdir(parents=True)
        (root / "public" / "data" / "crypto_vivek.json").write_text(
            json.dumps({"generated_at": at}), encoding="utf-8")
        return wd.probe_content(root, saturday)

    limits = (config.WATCHDOG_CRYPTO_SCAN_MAX_AGE_H, config.WATCHDOG_BOOK_MAX_AGE_H)
    assert found(min(limits) - 0.1) == []
    stopped = found(max(limits) + 0.1)
    assert {f["key"]: f["severity"] for f in stopped} == {
        "book_stale": "CRITICAL", "crypto_scan_stale": "WARNING"}
    res, _, _ = _live_run(monkeypatch, tmp_path, stopped, env=RAISE, now=saturday)
    assert [a["key"] for a in res["alarm"]] == ["book_stale"]


def test_a_stock_market_with_no_book_is_not_invented_into_a_finding(tmp_path):
    root = _books(tmp_path, {"nasdaq": "2026-11-02T21:45:00+00:00",
                             "crypto": "2026-11-03T02:48:00+00:00"})
    assert wd.probe_content(root, ASX_IN_SESSION) == []


def test_market_session_hours_runs_the_cases_health_js_runs():
    """tests/fixtures/session_hours_cases.json is read by test/health.test.js
    too, so the watchdog and the site's lamp cannot disagree about a market."""
    import pathlib
    fx = pathlib.Path(__file__).parent / "fixtures" / "session_hours_cases.json"
    cases = json.loads(fx.read_text(encoding="utf-8"))["cases"]
    assert len(cases) >= 10
    for c in cases:
        got = wd.market_session_hours(c["market"], _at(c["start"]), _at(c["end"]))
        assert abs(got - c["hours"]) < 1e-9, (c["name"], got, c["hours"], c["why"])


def test_market_session_hours_fails_quiet():
    a, b = _at("2026-11-02T00:00:00Z"), _at("2026-11-02T03:00:00Z")
    assert wd.market_session_hours("crypto", a, b) == 0.0       # no session window
    assert wd.market_session_hours("asx", None, b) == 0.0
    assert wd.market_session_hours("asx", b, a) == 0.0


def test_the_stale_market_rides_the_watchdog_cadence_and_the_alarm(monkeypatch, tmp_path, capsys):
    """First detection annotates and raises the red-run alarm ONCE; a run
    inside the reminder window says nothing new; the fresh scan recovers it."""
    stale = _books(tmp_path / "t1", {
        "asx": "2026-11-02T05:00:00+00:00", "nasdaq": "2026-11-02T21:45:00+00:00",
        "crypto": "2026-11-03T02:48:00+00:00"})
    found = wd.probe_content(stale, ASX_IN_SESSION)
    raise_env = {"WATCHDOG_RAISE": "1"}
    res, state, out = _live_run(monkeypatch, tmp_path, found, env=raise_env, now=ASX_IN_SESSION)
    printed = capsys.readouterr().out
    assert "::error title=Watchdog CRITICAL::ASX book last saved" in printed
    assert [a["key"] for a in res["alarm"]] == ["scan_stale_asx"]
    assert out.startswith("alarm=ASX book last saved")
    later = ASX_IN_SESSION + dt.timedelta(minutes=30)
    res2, state2, _ = _live_run(monkeypatch, tmp_path, found, state=state, env=raise_env, now=later)
    assert res2["alarm"] == [] and "::error" not in capsys.readouterr().out, "one alarm per episode"
    res3, _, _ = _live_run(monkeypatch, tmp_path, [], state=state2, env=raise_env, now=later)
    assert res3["recovered"] == ["scan_stale_asx"]
    assert "::notice title=Watchdog recovered::scan_stale_asx" in capsys.readouterr().out


# ── a loss-guard halt is a finding (2026-12-22, game plan phase 2) ─────────────
#
# A breached guard halts new entries for its market. It was a green scan run
# and, with no alert channel configured, it reached nobody. The watchdog reads
# the stamp the scan commits, so kill_switch.yml's alarm job goes red for it.

GUARD_DAY = "2026-07-20"


def _guard_stamp(monkeypatch, kind, market="nasdaq"):
    """A REAL verdict from vivek_guard.check -- the shape the runner stamps --
    on a $10,000 book ($300 daily, $600 weekly): an $800 loss booked on the
    day (daily), three days earlier (weekly), an open position with no price
    whose own stop is past the daily limit (unmeasured), or nothing (clear)."""
    from scanner.broker import vivek_guard as vg
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_DAILY_LOSS_PCT", 3.0)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_WEEKLY_LOSS_PCT", 6.0)
    book = {"open": [], "closed": []}
    loss = {"symbol": "LOSS", "market": market, "realized_r": -2.0, "risk_usd": 400.0}
    if kind == "daily":
        book["closed"].append(dict(loss, exit_date=GUARD_DAY))
    elif kind == "weekly":
        book["closed"].append(dict(loss, exit_date="2026-07-17"))
    elif kind == "unmeasured":
        book["open"].append({
            "symbol": "BLIND", "market": market, "direction": "long", "status": "open",
            "entry": 100.0, "risk": 5.0, "stop": 95.0, "risk_usd": 400.0, "booked_pct": 0.0,
            "realized_r": 0.0, "entry_date": "2026-07-01", "last_mark": 100.0,
            "day_marks": {GUARD_DAY: 100.0}})
    stamp = vg.check(book, market, GUARD_DAY, 10_000, lambda symbol: None)
    assert stamp["breach_kind"] == (None if kind == "clear" else kind), stamp
    return stamp


def _set_guard(root, market, stamp):
    """Put `stamp` in the market's canonical book, as a scan's save does."""
    f = root / "journal" / f"vivek_bot_book.{market}.json"
    doc = json.loads(f.read_text(encoding="utf-8"))
    doc["guard"] = {market: stamp}
    f.write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize("kind, says", [
    ("daily", "session P&L -$800.00 against a daily limit of -$300.00"),
    ("weekly", "trailing-week P&L -$800.00 against a weekly limit of -$600.00"),
    ("unmeasured", "1 open position(s) could not be priced (BLIND); valued at their stops "
                   "the day could read -$400.00 (limit -$300.00)"),
])
def test_a_loss_guard_halt_is_a_critical_finding_for_its_market(tmp_path, monkeypatch, kind, says):
    tree = _tree(tmp_path)
    _set_guard(tree, "nasdaq", _guard_stamp(monkeypatch, kind))
    found = wd.probe_content(tree, NOW)
    assert [(f["key"], f["severity"]) for f in found] == [("loss_guard_nasdaq", "CRITICAL")]
    msg = found[0]["msg"]
    assert msg.startswith(f"NASDAQ loss guard has HALTED new entries ({kind}, stamped by the "
                          f"{GUARD_DAY} scan): ") and says in msg, msg
    assert msg.isascii() and "\n" not in msg and "|" not in msg, "one ASCII line: it is an output and a table cell"


def test_a_week_the_guard_could_not_measure_is_not_called_a_pricing_problem(monkeypatch):
    """vivek_guard fails closed when the trailing week cannot be read at all
    (REFINE200 #17): an `unmeasured` halt with nothing unpriced. The message
    must say that, not "0 position(s) could not be priced"."""
    from scanner.broker import vivek_guard as vg
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_DAILY_LOSS_PCT", 3.0)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_WEEKLY_LOSS_PCT", 6.0)
    stamp = vg.check({"open": [], "closed": []}, "asx", "not-a-day", 10_000, lambda symbol: None)
    assert (stamp["breach_kind"], stamp["week_measured"], stamp["unpriced"]) == ("unmeasured", False, [])
    msg = wd._guard_halt("asx", {"guard": {"asx": stamp}})["msg"]
    assert "the trailing week could not be measured, so the weekly limit of -$600.00 cannot be ruled out" in msg
    assert "could not be priced" not in msg and "a measuring problem, not a measured loss" in msg


def test_a_guard_inside_its_limits_is_silent_and_every_market_is_read(tmp_path, monkeypatch):
    tree = _tree(tmp_path)
    for m in config.MARKETS:
        _set_guard(tree, m, _guard_stamp(monkeypatch, "clear", m))
    assert wd.probe_content(tree, NOW) == []
    for m in config.MARKETS:
        _set_guard(tree, m, _guard_stamp(monkeypatch, "daily", m))
    assert sorted(f["key"] for f in wd.probe_content(tree, NOW)) == sorted(
        f"loss_guard_{m}" for m in config.MARKETS)


def test_a_halt_is_reported_however_old_its_book_is(tmp_path, monkeypatch):
    """A stale book raises its own finding; the halt it records is still the
    guard's last word on that market and is reported beside it."""
    tree = _tree(tmp_path, book_age_h=config.WATCHDOG_BOOK_MAX_AGE_H + 2)
    _set_guard(tree, "crypto", _guard_stamp(monkeypatch, "daily", "crypto"))
    keys = {f["key"] for f in wd.probe_content(tree, NOW)}
    assert {"loss_guard_crypto", "book_stale"} <= keys


def test_the_severity_is_the_routers_own_for_a_guard_breach(tmp_path, monkeypatch):
    """Not a second opinion: config.ALERT_SEVERITY['vivek_guard'] is the one home."""
    assert config.ALERT_SEVERITY["vivek_guard"] == "CRITICAL"
    tree = _tree(tmp_path)
    _set_guard(tree, "asx", _guard_stamp(monkeypatch, "daily", "asx"))
    monkeypatch.setitem(config.ALERT_SEVERITY, "vivek_guard", "WARNING")
    assert [f["severity"] for f in wd.probe_content(tree, NOW)] == ["WARNING"]


@pytest.mark.parametrize("stamp", [
    {"breached": True},                                             # nothing else recorded
    {"breached": 1, "breach_kind": 7, "session_usd": "x", "limit_usd": float("nan"),
     "week_usd": None, "unpriced": "ABC"},
    {"breached": True, "breach_kind": "unmeasured", "unpriced": [None, {"a": 1}, "caf\u00e9"],
     "worst_session_usd": 10 ** 400, "day": ["x"]},
    {"breached": True, "breach_kind": "unmeasured", "week_measured": False, "unpriced": []},
])
def test_a_breached_stamp_is_always_a_finding_whatever_else_it_holds(stamp):
    """A junk figure costs the message a '?', never the finding and never a
    crash: the watchdog step must not fail, and a halt must not go unsaid."""
    f = wd._guard_halt("asx", {"guard": {"asx": stamp}})
    assert f["key"] == "loss_guard_asx" and f["severity"] == "CRITICAL"
    assert f["msg"].startswith("ASX loss guard has HALTED new entries") and f["msg"].isascii()


def test_a_figure_is_printed_as_money_or_as_a_question_mark():
    assert wd._usd(-4812.333) == "-$4,812.33" and wd._usd(120) == "$120.00" and wd._usd(0) == "$0.00"
    assert wd._usd(4500.0, -1) == "-$4,500.00", "a limit is stored positive and printed as the loss it is"
    assert wd._usd("12.5") == "$12.50"
    for junk in (None, "x", [], {}, float("nan"), float("inf"), -float("inf"), 10 ** 400):
        assert wd._usd(junk) == "?", junk


def test_a_stamp_whose_detail_cannot_be_read_at_all_still_says_halted(monkeypatch):
    monkeypatch.setattr(wd, "_guard_halt_detail", lambda name, g: 1 / 0)
    f = wd._guard_halt("asx", {"guard": {"asx": {"breached": True}}})
    assert f["key"] == "loss_guard_asx" and "HALTED new entries" in f["msg"]


@pytest.mark.parametrize("doc", [
    None, [], {}, {"guard": None}, {"guard": []}, {"guard": {"asx": []}}, {"guard": {"asx": None}},
    {"guard": {"asx": {"breached": False}}}, {"guard": {"asx": {"breached": 0}}},
    {"guard": {"asx": {}}}, {"guard": {"nasdaq": {"breached": True}}},      # another market's
])
def test_no_guard_block_or_a_clear_one_is_never_a_finding(doc):
    assert wd._guard_halt("asx", doc) is None


def test_the_watchdog_and_the_lamp_read_the_same_field():
    """health.js lists a market as breached on a truthy guard[m].breached (the
    lamp's amber); the watchdog must open and close its finding on the same
    reading, or the two would disagree about a halt."""
    import re
    js = (wd.ROOT / "functions" / "api" / "health.js").read_text(encoding="utf-8")
    reader = js[js.index("const breachedOf"):js.index("const json")]
    assert re.search(r"filter\(\(m\) => g\[m\] && g\[m\]\.breached\)", reader), \
        "health.js no longer lists a market on a truthy guard[m].breached"
    assert re.search(r'breach_kind\s*\|\|\s*"loss limit"', reader)
    assert wd._guard_halt("asx", {"guard": {"asx": {"breached": "yes"}}}) is not None    # truthy, as in JS
    assert "(loss limit, " in wd._guard_halt("asx", {"guard": {"asx": {"breached": True}}})["msg"]


def test_a_halt_is_one_red_run_per_episode_and_recovers_when_a_scan_clears_it(monkeypatch, tmp_path, capsys):
    probe = wd.probe_content                 # _live_run swaps the module's for a stub
    tree = _tree(tmp_path / "t")
    _set_guard(tree, "nasdaq", _guard_stamp(monkeypatch, "daily"))
    halted = probe(tree, NOW)
    res, state, out = _live_run(monkeypatch, tmp_path, halted, env=RAISE)
    assert [a["key"] for a in res["alarm"]] == ["loss_guard_nasdaq"]
    assert out.startswith("alarm=NASDAQ loss guard has HALTED new entries (daily")
    assert "::error title=Watchdog CRITICAL::NASDAQ loss guard has HALTED" in capsys.readouterr().out
    # every later check of the same halt: no second red run, no second annotation
    later = NOW + dt.timedelta(minutes=30)
    res, state, out = _live_run(monkeypatch, tmp_path, halted, state=state, env=RAISE, now=later)
    assert res["alarm"] == [] and out == "alarm=\n" and "::error" not in capsys.readouterr().out
    # the next scan measures the market back inside its limits: one recovery
    _set_guard(tree, "nasdaq", _guard_stamp(monkeypatch, "clear"))
    assert probe(tree, later) == []
    res, state, _ = _live_run(monkeypatch, tmp_path, [], state=state, env=RAISE, now=later)
    assert res["recovered"] == ["loss_guard_nasdaq"] and state == {}
    assert "::notice title=Watchdog recovered::loss_guard_nasdaq" in capsys.readouterr().out
    # and a halt after that is a new episode
    res, _, _ = _live_run(monkeypatch, tmp_path, halted, state=state, env=RAISE, now=later)
    assert [a["key"] for a in res["alarm"]] == ["loss_guard_nasdaq"]


# ── a fired kill switch is a finding (2026-12-22, phase 2) ─────────────────────
#
# The kill switch decides in its own step and commits nothing. It leaves its
# verdict in the file KILL_SWITCH_RESULT names (kill_switch._write_result) and
# the watchdog step of the SAME job reads it. These build that file with the
# real writer, so the two halves cannot drift apart.

def _verdict(path, at=NOW, dry_run=False, **over):
    """What kill_switch.main leaves behind, written by its own writer."""
    from scanner.broker import kill_switch as ks
    result = {"triggered": [], "checked": list(config.MARKETS), "flattened": [],
              "sessions": {m: {"session_usd": -12.5, "limit_usd": 4500.0} for m in config.MARKETS}}
    result.update(over)
    ks._write_result(result, dry_run, now=at)
    return {"KILL_SWITCH_RESULT": str(path)}


def _ks_probe(path, now=NOW, env=None):
    notes, unjudged = [], set()
    env = {"KILL_SWITCH_RESULT": str(path)} if env is None else env
    return wd.probe_kill_switch(now, env=env, notes=notes, unjudged=unjudged), notes, unjudged


ALL_KS = {f"kill_switch_{m}" for m in config.MARKETS}


def test_a_fired_kill_switch_is_a_critical_finding_for_its_market(tmp_path, monkeypatch):
    path = tmp_path / "ks.json"
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    _verdict(path, triggered=["nasdaq"], flattened=[],
             sessions={"nasdaq": {"session_usd": -4812.333, "limit_usd": 4500.0}})
    found, notes, unjudged = _ks_probe(path)
    assert [(f["key"], f["severity"]) for f in found] == [("kill_switch_nasdaq", "CRITICAL")]
    msg = found[0]["msg"]
    assert msg.startswith("KILL SWITCH FIRED for NASDAQ: session P&L -$4,812.33 is past the "
                          "daily loss limit of -$4,500.00 - "), msg
    assert "no broker was flattened (a paper-only market, or no API keys set here)" in msg
    assert "the paper book is unchanged" in msg and msg.isascii() and "|" not in msg
    assert unjudged == set() and notes == [], "every market was checked, so every key was judged"


def test_the_finding_says_what_the_switch_did(tmp_path, monkeypatch):
    """Each market's line names only the account that holds it (the switch's
    own map): a paper-only market beside a flattened one must not claim it."""
    path = tmp_path / "ks.json"
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    monkeypatch.setattr(config, "VIVEK_KILL_SWITCH_BROKERS",
                        {"asx": (), "nasdaq": ("alpaca",), "crypto": ("bybit",)})
    _verdict(path, triggered=["asx", "crypto", "nasdaq"], flattened=["bybit", "alpaca"])
    said = {f["key"]: f["msg"] for f in _ks_probe(path)[0]}
    assert list(said) == ["kill_switch_asx", "kill_switch_nasdaq", "kill_switch_crypto"]
    assert "broker flatten + cancel-all attempted on: alpaca;" in said["kill_switch_nasdaq"]
    assert "broker flatten + cancel-all attempted on: bybit;" in said["kill_switch_crypto"]
    assert "no broker was flattened" in said["kill_switch_asx"] and "bybit" not in said["kill_switch_asx"]
    # a market the map does not name falls back to every broker, as the switch does
    monkeypatch.setattr(config, "VIVEK_KILL_SWITCH_BROKERS", {"asx": ()})
    said = {f["key"]: f["msg"] for f in _ks_probe(path)[0]}
    assert "attempted on: bybit, alpaca;" in said["kill_switch_crypto"]
    _verdict(path, dry_run=True, triggered=["asx"])
    found, _, _ = _ks_probe(path)
    assert [f["key"] for f in found] == ["kill_switch_asx"], "a dry run that breached is still a breach"
    assert "a DRY RUN, so nothing was flattened" in found[0]["msg"]


def test_the_severity_is_the_routers_own_for_a_kill_switch(tmp_path, monkeypatch):
    assert config.ALERT_SEVERITY["kill_switch"] == "CRITICAL"
    path = tmp_path / "ks.json"
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    _verdict(path, triggered=["asx"])
    monkeypatch.setitem(config.ALERT_SEVERITY, "kill_switch", "WARNING")
    assert [f["severity"] for f in _ks_probe(path)[0]] == ["WARNING"]


def test_a_quiet_check_judges_every_market_and_finds_nothing(tmp_path, monkeypatch):
    path = tmp_path / "ks.json"
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    _verdict(path)
    assert _ks_probe(path) == ([], [], set())


def test_no_verdict_is_not_judged_and_never_a_finding(tmp_path, monkeypatch):
    """The other host (crypto_bot.yml) runs no kill switch: no env var, nothing
    said. A file that is missing, unreadable, not a mapping or undated: a note."""
    assert _ks_probe(None, env={}) == ([], [], ALL_KS)
    assert _ks_probe(None, env={"KILL_SWITCH_RESULT": "  "}) == ([], [], ALL_KS)
    path = tmp_path / "ks.json"
    found, notes, unjudged = _ks_probe(path)
    assert found == [] and unjudged == ALL_KS
    assert notes == ["kill-switch verdict unreadable (FileNotFoundError) - not judged this run"]
    for junk in ('{"triggered": [', "[1, 2]", '{"triggered": ["asx"]}', '{"at": "soon", "triggered": ["asx"]}'):
        path.write_text(junk, encoding="utf-8")
        found, notes, unjudged = _ks_probe(path)
        assert found == [] and unjudged == ALL_KS and len(notes) == 1, junk


def test_only_this_jobs_verdict_is_believed(tmp_path, monkeypatch):
    """A verdict older than the job could be is another run's: it must never be
    read as this run's answer, fired or clear. Exactly at the limit still
    counts; a stamp from the future (a skewed clock) is refused the same way."""
    path = tmp_path / "ks.json"
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    limit = dt.timedelta(minutes=config.WATCHDOG_KILL_SWITCH_RESULT_MAX_AGE_MIN)
    assert config.WATCHDOG_KILL_SWITCH_RESULT_MAX_AGE_MIN == 30
    _verdict(path, at=NOW - limit, triggered=["asx"])
    assert [f["key"] for f in _ks_probe(path)[0]] == ["kill_switch_asx"]
    for at in (NOW - limit - dt.timedelta(minutes=1), NOW + limit + dt.timedelta(minutes=1)):
        _verdict(path, at=at, triggered=["asx"])
        found, notes, unjudged = _ks_probe(path)
        assert found == [] and unjudged == ALL_KS, at
        assert "not this run's" in notes[0], notes


def test_a_market_the_switch_could_not_check_is_not_judged(tmp_path, monkeypatch):
    """An unreadable book: the switch checked nothing. That is not "no market
    fired" (the book's own CRITICAL says the rest)."""
    path = tmp_path / "ks.json"
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    _verdict(path, checked=[], sessions={}, unreadable="JSONDecodeError: boom")
    found, notes, unjudged = _ks_probe(path)
    assert found == [] and unjudged == ALL_KS
    assert notes == ["the kill switch could not read the bot book - no market was checked"]
    _verdict(path, checked=["asx", "crypto"], triggered=["crypto"])
    found, _, unjudged = _ks_probe(path)
    assert [f["key"] for f in found] == ["kill_switch_crypto"] and unjudged == {"kill_switch_nasdaq"}


def test_a_verdict_of_the_wrong_shape_cannot_crash_the_probe(tmp_path):
    path = tmp_path / "ks.json"
    path.write_text(json.dumps({"at": NOW.isoformat(), "checked": "asx", "triggered": {"asx": 1},
                                "flattened": 7, "sessions": ["x"], "dry_run": None}), encoding="utf-8")
    found, _, unjudged = _ks_probe(path)
    assert found == [] and unjudged == ALL_KS
    path.write_text(json.dumps({"at": NOW.isoformat(), "checked": ["asx"], "triggered": ["asx"],
                                "sessions": {"asx": "junk"}}), encoding="utf-8")
    found, _, _ = _ks_probe(path)
    assert "session P&L ? is past the daily loss limit of ?" in found[0]["msg"]


def test_a_relative_verdict_path_is_read_from_the_repo_root(tmp_path, monkeypatch):
    """kill_switch.yml names it `.cache/kill_switch_result.json`: both halves
    resolve a relative path against the repo root, not the working directory."""
    from scanner.broker import kill_switch as ks
    monkeypatch.setattr(ks, "ROOT", tmp_path)
    monkeypatch.setattr(wd, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path.parent)
    monkeypatch.setenv("KILL_SWITCH_RESULT", ".cache/ks.json")
    ks._write_result({"triggered": ["asx"], "checked": ["asx"], "flattened": []}, False, now=NOW)
    assert (tmp_path / ".cache" / "ks.json").exists()
    found, _, _ = _ks_probe(None, env={"KILL_SWITCH_RESULT": ".cache/ks.json"})
    assert [f["key"] for f in found] == ["kill_switch_asx"]


def test_a_fired_switch_is_one_red_run_per_episode_and_recovers(monkeypatch, tmp_path, capsys):
    path = tmp_path / "ks.json"
    env = dict(RAISE, KILL_SWITCH_RESULT=str(path))
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    _verdict(path, triggered=["nasdaq"])
    res, state, out = _live_run(monkeypatch, tmp_path, [_f("pm", "WARNING")], env=env)
    assert [a["key"] for a in res["alarm"]] == ["kill_switch_nasdaq"]
    assert out.startswith("alarm=KILL SWITCH FIRED for NASDAQ: ")
    assert res["findings"][0]["key"] == "kill_switch_nasdaq", "the fire leads the log and the table"
    assert "::error title=Watchdog CRITICAL::KILL SWITCH FIRED for NASDAQ" in capsys.readouterr().out
    # half an hour on the switch is still firing: the same episode, no second red run
    later = NOW + dt.timedelta(minutes=30)
    _verdict(path, at=later, triggered=["nasdaq"])
    res, state, out = _live_run(monkeypatch, tmp_path, [], state=state, env=env, now=later)
    assert res["alarm"] == [] and out == "alarm=\n" and res["recovered"] == ["pm"]
    # the session rolls over: the next check finds the market inside its limit
    next_day = NOW + dt.timedelta(hours=20)
    _verdict(path, at=next_day)
    res, state, _ = _live_run(monkeypatch, tmp_path, [], state=state, env=env, now=next_day)
    assert res["recovered"] == ["kill_switch_nasdaq"] and state == {}


def test_a_run_that_could_not_look_neither_recovers_nor_forgets(monkeypatch, tmp_path, capsys):
    """THE CARRY. crypto_bot.yml's copy of the watchdog has no verdict, and a
    verdict can be unreadable. Reading "no finding" there as "recovered" would
    announce a recovery nobody measured and drop the `raised` stamp, so the
    next check that CAN look would raise a second red run for the same fire."""
    path = tmp_path / "ks.json"
    env = dict(RAISE, KILL_SWITCH_RESULT=str(path))
    monkeypatch.setenv("KILL_SWITCH_RESULT", str(path))
    _verdict(path, triggered=["nasdaq"])
    _, state, _ = _live_run(monkeypatch, tmp_path, [], env=env)
    entry = dict(state["kill_switch_nasdaq"])
    assert entry["raised"]
    capsys.readouterr()
    # the other host: no verdict file at all
    monkeypatch.delenv("KILL_SWITCH_RESULT")
    res, state, _ = _live_run(monkeypatch, tmp_path, [], state=state, now=NOW + dt.timedelta(minutes=10))
    assert res["recovered"] == [] and state == {"kill_switch_nasdaq": entry}
    assert "Watchdog recovered" not in capsys.readouterr().out
    # this host, but the verdict could not be read
    path.write_text("{", encoding="utf-8")
    res, state, out = _live_run(monkeypatch, tmp_path, [], state=state, env=env,
                                now=NOW + dt.timedelta(minutes=30))
    assert res["recovered"] == [] and res["alarm"] == [] and out == "alarm=\n"
    assert state == {"kill_switch_nasdaq": entry}
    assert any("kill-switch verdict unreadable" in n for n in res["notes"])
    # the switch still firing on the next readable check: the SAME episode, no second red run
    later = NOW + dt.timedelta(minutes=60)
    _verdict(path, at=later, triggered=["nasdaq"])
    res, state, _ = _live_run(monkeypatch, tmp_path, [], state=state, env=env, now=later)
    assert res["alarm"] == [] and state["kill_switch_nasdaq"]["raised"] == entry["raised"]
    # a key that WAS judged recovers normally beside a held one
    _verdict(path, at=later, triggered=["nasdaq"], checked=["nasdaq"])
    seeded = dict(state, kill_switch_asx={"first": _iso(1), "last_alert": _iso(1)},
                  book_stale={"first": _iso(1), "last_alert": _iso(1)})
    res, state, _ = _live_run(monkeypatch, tmp_path, [], state=seeded, env=env, now=later)
    assert res["recovered"] == ["book_stale"], "asx was not checked, so it is held; book_stale was judged"
    assert sorted(state) == ["kill_switch_asx", "kill_switch_nasdaq"]


def test_a_probe_that_crashes_costs_a_note_never_the_run(monkeypatch, tmp_path, capsys):
    """The watchdog step must not fail: a bug in either new probe becomes a
    note, its keys are held, and the other findings, the state and the alarm
    still go out."""
    def boom(*a, **k):
        raise RuntimeError("probe bug")
    monkeypatch.setattr(wd, "probe_kill_switch", boom)
    monkeypatch.setattr(wd, "probe_token", boom)
    state = {"kill_switch_asx": {"first": _iso(1), "last_alert": _iso(1), "raised": _iso(1)},
             "dispatch_token": {"first": _iso(1), "last_alert": _iso(1), "raised": _iso(1)}}
    res, new_state, out = _live_run(monkeypatch, tmp_path, [_f("book_stale", "CRITICAL")],
                                    state=state, env=RAISE)
    assert [a["key"] for a in res["alarm"]] == ["book_stale"] and out == "alarm=book_stale\n"
    assert res["recovered"] == [] and sorted(new_state) == ["book_stale", "dispatch_token", "kill_switch_asx"]
    assert new_state["kill_switch_asx"] == state["kill_switch_asx"]
    notes = "\n".join(res["notes"])
    assert "kill-switch probe crashed (RuntimeError: probe bug)" in notes
    assert "GitHub key probe crashed (RuntimeError: probe bug)" in notes


# ── the GitHub key's expiry is an alarm (2026-12-22, phase 2) ──────────────────
#
# One token starts almost every scan. Its expiry showed only on the site lamp,
# inside 14 days. The watchdog reads the same number off /api/health and makes
# it a red run from 30 days out, weekly, then a second one when it lapses.

SITE = {"WATCHDOG_SITE_HEALTH": "1"}
TOKEN_KEYS = {"dispatch_token", "dispatch_token_expired"}
# The live answer of 22 Dec 2026, verbatim but for the day count under test.
HEALTH = {"ok": True, "age_h": 0.25, "max_h": 4, "updated_at": "2026-12-22T09:24:29+00:00",
          "open": 60, "breached": [], "token_expires": "2027-06-17T14:00:00Z",
          "token_days_left": 177, "kv_read_ok": True, "token_expiring": False, "token_warn_days": 14}


def _token(doc, env=SITE):
    notes, unjudged, asked = [], set(), []

    def fetch(url):
        asked.append(url)
        if isinstance(doc, Exception):
            raise doc
        return doc
    return wd.probe_token(fetch, NOW, env=env, notes=notes, unjudged=unjudged), notes, unjudged, asked


def test_the_key_alarm_starts_thirty_days_out_and_names_the_date():
    assert config.WATCHDOG_DISPATCH_TOKEN_MIN_DAYS == 30
    found, notes, unjudged, _ = _token(HEALTH)
    assert (found, unjudged) == ([], set()), "177 days left: judged, and no finding"
    assert notes == ["GitHub key: 177 days left (expires 2027-06-17 UTC); the alarm starts at 30"], \
        "a quiet probe still says it looked"
    assert _token(dict(HEALTH, token_days_left=31))[0] == []
    found, notes, unjudged, _ = _token(dict(HEALTH, token_days_left=30))
    assert [(f["key"], f["severity"]) for f in found] == [("dispatch_token", "CRITICAL")]
    assert "(GH_DISPATCH_TOKEN) expires in 30 day(s) (on 2027-06-17 UTC)" in found[0]["msg"]
    assert "Renew it" in found[0]["msg"] and found[0]["msg"].isascii() and "|" not in found[0]["msg"]
    assert unjudged == set() and notes == []
    found = _token(dict(HEALTH, token_days_left=0))[0]
    assert found[0]["key"] == "dispatch_token" and "expires within a day (on 2027-06-17 UTC)" in found[0]["msg"]


def test_a_key_past_its_date_is_a_second_finding():
    """Its own key, so its own episode and its own red run on the day."""
    found, _, unjudged, _ = _token(dict(HEALTH, token_days_left=-1))
    assert [(f["key"], f["severity"]) for f in found] == [("dispatch_token_expired", "CRITICAL")]
    assert "has EXPIRED (on 2027-06-17 UTC)" in found[0]["msg"] and unjudged == set()


def test_only_the_host_that_asks_reads_the_site_and_only_health(monkeypatch):
    """One GET of /api/health. Never the endpoints that DO something."""
    for env in ({}, {"WATCHDOG_SITE_HEALTH": "0"}, {"WATCHDOG_SITE_HEALTH": "true"}):
        found, notes, unjudged, asked = _token(HEALTH, env=env)
        assert (found, notes, unjudged, asked) == ([], [], TOKEN_KEYS, []), env
    assert _token(HEALTH)[3] == ["https://googy-boys-scanner.pages.dev/api/health"]
    assert config.WATCHDOG_HEALTH_PATH == "/api/health"
    src = (wd.ROOT / "scanner" / "watchdog.py").read_text(encoding="utf-8")
    for path in ("/api/heartbeat", "/api/scan", "/api/close", "/api/morning_plays"):
        assert path not in src, f"the watchdog must never call {path}"


@pytest.mark.parametrize("doc, why", [
    (OSError("network is unreachable"), "/api/health did not answer (OSError: network is unreachable)"),
    (ValueError("not json"), "/api/health did not answer (ValueError: not json)"),
    ([], "answered without token_days_left"),
    ({"ok": True}, "answered without token_days_left"),
    (dict(HEALTH, token_days_left=None, token_expires=None, kv_read_ok=False), "could not read the stored date"),
    (dict(HEALTH, token_days_left=None, token_expires=None, kv_read_ok=None), "could not read the stored date"),
    (dict(HEALTH, token_days_left="12"), "token_days_left is not a number"),
    (dict(HEALTH, token_days_left=True), "token_days_left is not a number"),
    (dict(HEALTH, token_days_left=float("nan")), "token_days_left is not a number"),
])
def test_an_answer_the_probe_cannot_use_fails_soft(doc, why):
    """Never a finding out of an outage, and never a recovery either."""
    found, notes, unjudged, _ = _token(doc)
    assert found == [] and unjudged == TOKEN_KEYS
    assert len(notes) == 1 and notes[0].startswith("GitHub key expiry not judged this run: ") and why in notes[0]


def test_a_readable_site_with_no_date_stored_is_an_answer():
    """A token that does not expire, or none dispatched since it was set."""
    found, notes, unjudged, _ = _token(dict(HEALTH, token_days_left=None, token_expires=None))
    assert found == [] and unjudged == set() and len(notes) == 1 and "holds no expiry date" in notes[0]


def test_the_probe_reads_the_fields_the_site_writes_and_warns_before_the_lamp():
    """The names come from functions/api/_token_expiry.js; a rename there would
    turn the alarm into a note for ever. The watchdog's line is its own number
    and must stay EARLIER than the lamp's, or the email arrives after the amber."""
    import re
    js = (wd.ROOT / "functions" / "api" / "_token_expiry.js").read_text(encoding="utf-8")
    reader = js[js.index("export async function tokenExpiryOf"):]
    assert re.search(r"token_expires:\s*iso,\s*token_days_left:\s*days,\s*kv_read_ok:\s*true", reader)
    assert re.search(r"token_expires:\s*null,\s*token_days_left:\s*null,\s*kv_read_ok:\s*ok", reader)
    assert "Math.floor(" in reader, "whole days, floored: 30 means under 31 days left"
    health = (wd.ROOT / "functions" / "api" / "health.js").read_text(encoding="utf-8")
    lamp = int(re.search(r"^const TOKEN_WARN_DAYS = (\d+);", health, re.M).group(1))
    assert config.WATCHDOG_DISPATCH_TOKEN_MIN_DAYS > lamp


def test_the_site_getter_is_one_named_get_and_reads_a_503s_body(monkeypatch):
    """/api/health answers 503 with the same JSON when the book is stale -- and
    a lapsed key is one way a book goes stale, so that body must be read."""
    import io
    import urllib.error
    import urllib.request
    seen = {}

    def ok(req, timeout=None):
        seen.update(method=req.get_method(), ua=req.get_header("User-agent"), url=req.full_url,
                    timeout=timeout, data=req.data)
        return io.BytesIO(json.dumps(HEALTH).encode())
    monkeypatch.setattr(urllib.request, "urlopen", ok)
    assert _REAL_HEALTH("https://example.test/api/health") == HEALTH
    assert seen == {"method": "GET", "ua": "vivek5-watchdog/1.0 (+github-actions)", "data": None,
                    "url": "https://example.test/api/health", "timeout": config.WATCHDOG_HEALTH_TIMEOUT_S}

    def stale(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None,
                                     io.BytesIO(json.dumps(dict(HEALTH, ok=False, token_days_left=-3)).encode()))
    monkeypatch.setattr(urllib.request, "urlopen", stale)
    assert _REAL_HEALTH("https://example.test/api/health")["token_days_left"] == -3

    def html(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", None, io.BytesIO(b"<html>"))
    monkeypatch.setattr(urllib.request, "urlopen", html)
    with pytest.raises(ValueError):
        _REAL_HEALTH("https://example.test/api/health")


def test_the_key_alarm_repeats_weekly_then_the_lapse_raises_at_once(monkeypatch, tmp_path, capsys):
    def at(days_on, left, state):
        """A real wd.run on the host that reads the site, `days_on` days after
        NOW, the site answering `left` days (an Exception = it did not answer)."""
        def health(url):
            if isinstance(left, Exception):
                raise left
            return dict(HEALTH, token_days_left=left)
        monkeypatch.setattr(wd, "_default_health", health)
        return _live_run(monkeypatch, tmp_path, [], state=state, env=dict(RAISE, **SITE),
                         now=NOW + dt.timedelta(days=days_on))
    res, state, out = at(0, 30, None)
    assert [a["key"] for a in res["alarm"]] == ["dispatch_token"]
    assert out.startswith("alarm=the GitHub key that starts the scans (GH_DISPATCH_TOKEN) expires in 30 day(s)")
    res, state, _ = at(6.99, 24, state)
    assert res["alarm"] == [], "inside the week: annotations only"
    res, state, _ = at(7, 23, state)
    assert [a["key"] for a in res["alarm"]] == ["dispatch_token"], "a red run every 7 days while it stays open"
    # the site does not answer for a while: nothing is recovered, nothing is forgotten
    capsys.readouterr()
    res, held, out = at(8, OSError("down"), state)
    assert res["recovered"] == [] and res["alarm"] == [] and held == state and out == "alarm=\n"
    assert "Watchdog recovered" not in capsys.readouterr().out
    res, state, _ = at(9, 21, held)
    assert res["alarm"] == [], "the same episode after the outage: no extra red run"
    # the date passes: the lapse is a new key and raises on the day; the early
    # warning is not announced as recovered while the lapse is open
    res, state, _ = at(31, -1, state)
    assert [a["key"] for a in res["alarm"]] == ["dispatch_token_expired"]
    assert res["recovered"] == [] and sorted(state) == ["dispatch_token_expired"]
    res, state, _ = at(38, -8, state)
    assert [a["key"] for a in res["alarm"]] == ["dispatch_token_expired"], "weekly, like the warning"
    # renewed: the next dispatch stores the new date and the finding recovers
    res, state, _ = at(39, 364, state)
    assert res["recovered"] == ["dispatch_token_expired"] and state == {}


# ── how long a scan waited for GitHub to start it (2026-12-22, phase 2) ────────
#
# Run 50688006593: created 20 Dec 22:22:17Z, its first job started 23:00:28Z.
# Every component was green. The wait is read off the jobs the run-history
# probe already fetches, so it costs no API call.

LATE = {"id": 50688006593, "conclusion": "success",                 # the real run's stamps
        "created_at": "2026-12-20T22:22:17Z", "run_started_at": "2026-12-20T22:22:17Z"}
LATE_JOBS = [
    {"name": "gate", "conclusion": "success",
     "created_at": "2026-12-20T23:00:22Z", "started_at": "2026-12-20T23:00:28Z",
     "completed_at": "2026-12-20T23:00:36Z"},
    {"name": "scan", "conclusion": "success",
     "created_at": "2026-12-20T23:00:22Z", "started_at": "2026-12-20T23:00:41Z",
     "completed_at": "2026-12-20T23:03:20Z"},
]
LATE_NOW = dt.datetime(2026, 12, 20, 23, 10, tzinfo=dt.timezone.utc)


def test_the_wait_is_measured_from_the_run_to_its_first_jobs_start():
    wait = wd._start_wait_min(LATE, LATE_JOBS, "gate")
    assert wait == pytest.approx(38 + 11 / 60)
    # NOT the job's own created_at -> started_at, which read six seconds here
    job = LATE_JOBS[0]
    assert (wd._parse_ts(job["started_at"]) - wd._parse_ts(job["created_at"])).total_seconds() == 6


@pytest.mark.parametrize("run, jobs", [
    (LATE, []),                                                            # the jobs could not be read
    (LATE, [{"name": "scan", "started_at": "2026-12-20T23:00:41Z"}]),      # no such job
    (LATE, [{"name": "gate", "conclusion": "skipped", "started_at": "2026-12-20T23:00:28Z"}]),
    (LATE, [{"name": "gate", "conclusion": "cancelled", "started_at": "2026-12-20T23:00:28Z"}]),
    (LATE, [{"name": "gate", "conclusion": "success"}]),                   # no stamp (the older test stubs)
    (LATE, [{"name": "gate", "conclusion": "success", "started_at": "soon"}]),
    ({"id": 1, "conclusion": "success"}, LATE_JOBS),                       # an undated run
    # a re-run that kept the first attempt's job: it started before THIS attempt did
    (dict(LATE, run_started_at="2026-12-21T01:00:00Z"), LATE_JOBS),
])
def test_a_wait_that_cannot_be_measured_is_none_never_a_guess(run, jobs):
    assert wd._start_wait_min(run, jobs, "gate") is None


def test_a_re_run_is_measured_from_its_own_start():
    rerun = dict(LATE, run_started_at="2026-12-20T22:58:28Z")
    assert wd._start_wait_min(rerun, LATE_JOBS, "gate") == pytest.approx(2.0)
    assert wd._start_wait_min({"created_at": "2026-12-20T22:22:17Z"}, LATE_JOBS, "gate") == pytest.approx(38 + 11 / 60)


def _timed_fetch(runs, jobs_by_id, calls=None):
    """scan.yml's runs plus a jobs API that carries the stamps; every other
    workflow is fresh and green."""
    def fetch(url):
        if calls is not None:
            calls.append(url)
        if "/actions/runs/" in url and "/jobs" in url:
            rid = int(url.split("/actions/runs/")[1].split("/")[0])
            return {"jobs": jobs_by_id.get(rid, [])}
        if "/workflows/scan.yml/runs" in url:
            return {"workflow_runs": runs}
        return {"workflow_runs": [{"conclusion": "success",
                                   "run_started_at": (LATE_NOW - dt.timedelta(minutes=30)).isoformat()}]}
    return fetch


def _on_time(rid, created, scan="success", gate_after_s=7):
    made = wd._parse_ts(created)
    start = (made + dt.timedelta(seconds=gate_after_s)).isoformat()
    run = {"id": rid, "conclusion": "success", "created_at": created, "run_started_at": created}
    return run, [{"name": "gate", "conclusion": "success", "started_at": start},
                 {"name": "scan", "conclusion": scan, "started_at": start}]


def test_a_scan_that_waited_too_long_is_a_warning_naming_the_run(monkeypatch):
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 0.0)
    assert config.WATCHDOG_QUEUE_WAIT_MAX_MIN == 10.0
    assert config.WATCHDOG_RUNS["scan.yml"]["queue_job"] == "gate"
    notes = []
    found = wd.probe_runs(_timed_fetch([LATE], {LATE["id"]: LATE_JOBS}), LATE_NOW, repo="x/y", notes=notes)
    assert [(f["key"], f["severity"]) for f in found] == [("queue_wait_scan.yml", "WARNING")]
    msg = found[0]["msg"]
    assert msg.startswith("scan.yml: run 50688006593 waited 38 min for GitHub to start it "
                          "(its `gate` job, created 2026-12-20 22:22 UTC; limit 10 min)"), msg
    assert msg.isascii() and "|" not in msg
    assert "scan.yml: its newest run waited 38.2 min for its `gate` job to start (limit 10 min)" in notes


def test_an_on_time_scan_is_noted_and_silent(monkeypatch):
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 0.0)
    run, jobs = _on_time(7, "2026-12-20T23:00:00Z")
    notes = []
    assert wd.probe_runs(_timed_fetch([run], {7: jobs}), LATE_NOW, repo="x/y", notes=notes) == []
    assert "scan.yml: its newest run waited 0.1 min for its `gate` job to start (limit 10 min)" in notes


def test_the_line_itself_is_not_late(monkeypatch):
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 0.0)
    at, past = _on_time(7, "2026-12-20T22:00:00Z", gate_after_s=600), _on_time(8, "2026-12-20T22:00:00Z", gate_after_s=601)
    assert wd.probe_runs(_timed_fetch([at[0]], {7: at[1]}), LATE_NOW, repo="x/y") == []
    found = wd.probe_runs(_timed_fetch([past[0]], {8: past[1]}), LATE_NOW, repo="x/y")
    assert [f["key"] for f in found] == ["queue_wait_scan.yml"]


def test_a_late_run_is_seen_behind_skipped_runs_and_not_behind_a_real_one(monkeypatch):
    """The probe walks back from the newest run to the newest one that did the
    work. A late run inside that window is reported (the worst of them, not
    just the newest); one behind it has been superseded and the finding
    recovers."""
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 0.0)
    skip, skip_jobs = _on_time(9, "2026-12-20T23:05:00Z", scan="skipped")
    notes = []
    found = wd.probe_runs(_timed_fetch([skip, LATE], {9: skip_jobs, LATE["id"]: LATE_JOBS}),
                          LATE_NOW, repo="x/y", notes=notes)
    assert [f["key"] for f in found] == ["queue_wait_scan.yml"] and "run 50688006593 waited 38 min" in found[0]["msg"]
    assert any("its newest run waited 0.1 min" in n for n in notes), "the note is the NEWEST run's"
    real, real_jobs = _on_time(10, "2026-12-20T23:06:00Z")
    assert wd.probe_runs(_timed_fetch([real, LATE], {10: real_jobs, LATE["id"]: LATE_JOBS}),
                         LATE_NOW, repo="x/y") == []


def test_a_late_run_that_then_failed_is_still_reported(monkeypatch):
    """GitHub emails the failure; nothing says the run also started late."""
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 0.0)
    jobs = [LATE_JOBS[0], dict(LATE_JOBS[1], conclusion="failure")]
    notes = []
    found = wd.probe_runs(_timed_fetch([dict(LATE, conclusion="failure")], {LATE["id"]: jobs}),
                          LATE_NOW, repo="x/y", notes=notes)
    assert [f["key"] for f in found] == ["queue_wait_scan.yml"]
    assert any("latest run FAILED" in n for n in notes)


def test_a_bug_in_the_wait_reading_never_costs_the_staleness_verdict(monkeypatch):
    """The wait is a WARNING-level reading riding a CRITICAL monitor's probe:
    whatever goes wrong in it, the run-history verdict still comes out and
    the watchdog step does not fail."""
    monkeypatch.setattr(wd, "session_hours_between", _age_h_of)
    old, old_jobs = _on_time(11, "2026-12-19T10:00:00Z")          # started on time, 37h ago
    fetch = _timed_fetch([old], {11: old_jobs})
    want = [f["key"] for f in wd.probe_runs(fetch, LATE_NOW, repo="x/y")]
    assert want == ["run_scan.yml"], "the staleness finding alone: nothing was late to start"

    def boom(*a, **k):
        raise RuntimeError("wait bug")
    with monkeypatch.context() as m:
        m.setattr(wd, "_start_wait_min", boom)
        assert [f["key"] for f in wd.probe_runs(fetch, LATE_NOW, repo="x/y")] == want
    with monkeypatch.context() as m:
        m.setattr(wd, "_queue_wait", boom)
        notes, unjudged = [], set()
        assert [f["key"] for f in wd.probe_runs(fetch, LATE_NOW, repo="x/y", notes=notes, unjudged=unjudged)] == want
        assert "scan.yml: start wait not judged (RuntimeError)" in notes
        assert "queue_wait_scan.yml" in unjudged, "not judged, so an open one is not over"


def test_measuring_the_wait_costs_no_api_call(monkeypatch):
    monkeypatch.setattr(wd, "session_hours_between", lambda a, b: 0.0)
    skip, skip_jobs = _on_time(9, "2026-12-20T23:05:00Z", scan="skipped")
    jobs = {9: skip_jobs, LATE["id"]: LATE_JOBS}
    with_wait, without = [], []
    wd.probe_runs(_timed_fetch([skip, LATE], jobs, with_wait), LATE_NOW, repo="x/y")
    spec = dict(config.WATCHDOG_RUNS["scan.yml"])
    spec.pop("queue_job")
    monkeypatch.setitem(config.WATCHDOG_RUNS, "scan.yml", spec)
    assert wd.probe_runs(_timed_fetch([skip, LATE], jobs, without), LATE_NOW, repo="x/y") == []
    assert with_wait == without and len([u for u in with_wait if "/jobs" in u]) == 2


def test_the_queue_job_is_the_runs_first_job_outside_every_mutex():
    """The wait is 'run created -> this job started'. A job that needs another,
    or sits in a concurrency group, would also be waiting for our own mutex,
    and that is not GitHub being slow. The jobs API matches on the display
    name, so the job must not carry one either."""
    seen = 0
    for wf, spec in config.WATCHDOG_RUNS.items():
        if not spec.get("queue_job"):
            continue
        seen += 1
        assert spec.get("job"), f"{wf}: the wait rides the job-judged lookups"
        doc = _workflow(wf)
        assert "concurrency" not in doc, f"{wf}: a workflow-level group queues the whole run"
        job = doc["jobs"][spec["queue_job"]]
        assert "needs" not in job and "concurrency" not in job and "name" not in job, wf
    assert seen == 1, "only scan.yml is measured today"


# ── an alarm is not over because GitHub did not say (2026-12-22) ──────────────
#
# run_<workflow> is about the last SUCCESS, queue_wait_<workflow> about a run that
# started late. Each is over on the one thing that ends it. Whatever else GitHub
# answers, or does not, leaves it as it was: the hold the files have, further down.

GITHUB = dict(RAISE, GITHUB_REPOSITORY="x/y")
EVERY = {f"run_{wf}" for wf in config.WATCHDOG_RUNS}
OLD = _rid(1, 40 * 24.0)                                  # past every limit there is, the monthly one too
DID = {"gate": "success", "scan": "success"}


def _all(*runs, **scan):
    """The same runs, newest first, for every watched workflow; `scan` = its own."""
    return {wf: list(runs) for wf in config.WATCHDOG_RUNS} | {"scan.yml": scan.get("scan", list(runs))}


def _down(url):
    raise OSError("HTTP Error 502: Bad Gateway")


LATE_ALL = _jobs_fetch(_all(OLD), {1: DID})
GOOD_ALL = _jobs_fetch(_all(_rid(3, 0.2)), {3: DID})
SAYS_NOTHING = {
    "the API is down": _down,
    "a page with no runs": lambda url: {"workflow_runs": []},
    "a page that is null": lambda url: {"workflow_runs": None},
    "a reply of another shape": lambda url: {"message": "Not Found"},
    "one run, still going": _jobs_fetch(_all(_rid(2, 0.1, None)), {}),
    **{f"the newest run: {c}": _jobs_fetch(_all(_rid(2, 0.5, c), OLD), {2: {"scan": c}, 1: DID})
       for c in sorted(wd._NOISY_CONCLUSIONS)},
    # a success is behind it, and still not a word while the newest run is red: the next good run says it
    "a failed run on top of a good one": _jobs_fetch(
        _all(_rid(4, 0.3, "failure"), _rid(3, 0.6), OLD), {4: {"scan": "failure"}, 3: DID, 1: DID}),
    # scan.yml's gate skips the work and the run still says "success": only its `scan` job can end this one
    "the jobs call alone is down": _jobs_fetch(_all(OLD, scan=[_rid(2, 0.5), OLD]), {}, boom_jobs=True),
    "the jobs without that job": _jobs_fetch(_all(OLD, scan=[_rid(2, 0.5), OLD]), {2: {"gate": "success"}}),
    "no run in the window did the work": _jobs_fetch(
        _all(OLD, scan=[_rid(i, 0.2 * i) for i in range(2, 20)] + [OLD]),
        {i: {"gate": "success", "scan": "skipped"} for i in range(2, 20)}),
}


@pytest.mark.parametrize("answer", SAYS_NOTHING)
def test_an_open_run_alarm_is_over_on_a_success_and_on_nothing_less(monkeypatch, tmp_path, answer):
    """A call GitHub did not answer announced that workflow's open run_<workflow>
    alarm as over, and the next answer raised the CRITICAL one again: a second red
    run and a second email for one outage. A newest run that FAILED did the same,
    beside GitHub's own email about it."""
    def check(github, minutes):
        res, state, _ = _live_run(monkeypatch, tmp_path, [], env=GITHUB, github=github,
                                  now=NOW + dt.timedelta(minutes=minutes))
        return state, [a["key"] for a in res["alarm"]], res["recovered"]
    opened, red, over = check(LATE_ALL, 0)
    assert (set(opened), red, over) == (EVERY, ["run_backup_book.yml"], [])
    assert check(SAYS_NOTHING[answer], 30) == (opened, [], [])
    assert check(LATE_ALL, 60) == (opened, [], []), "the same outage: no second red run"
    assert check(GOOD_ALL, 90) == ({}, [], sorted(EVERY)), "a success inside the limit"


def test_each_run_alarm_is_held_or_over_on_its_own(monkeypatch, tmp_path):
    for wf in config.WATCHDOG_RUNS:
        def one_is_silent(url, wf=wf):
            return (_down if f"/workflows/{wf}/" in url else GOOD_ALL)(url)
        _live_run(monkeypatch, tmp_path, [], state={}, env=GITHUB, github=LATE_ALL)
        res, state, _ = _live_run(monkeypatch, tmp_path, [], env=GITHUB, github=one_is_silent)
        assert set(state) == {f"run_{wf}"} and res["recovered"] == sorted(EVERY - {f"run_{wf}"})


def test_a_late_start_is_over_when_a_newer_run_did_the_work_on_time(monkeypatch, tmp_path):
    """queue_wait_scan.yml is read off the runs' JOBS, one call a run, and any of
    them can go unanswered while the list of runs is answered."""
    late, key = LATE["id"], "queue_wait_scan.yml"
    skip, skip_jobs = _on_time(9, "2026-12-20T23:05:00Z", scan="skipped")
    real, real_jobs = _on_time(10, "2026-12-20T23:06:00Z")
    fail, fail_jobs = _on_time(11, "2026-12-20T23:07:00Z", scan="failure")
    jobs = {late: LATE_JOBS, 9: skip_jobs, 10: real_jobs, 11: fail_jobs}

    def unread(rid, *runs):
        return lambda url: (_down if f"/actions/runs/{rid}/" in url else _timed_fetch(list(runs), jobs))(url)

    def over(github):
        first = _live_run(monkeypatch, tmp_path, [], state={}, env=GITHUB, now=LATE_NOW,
                          github=_timed_fetch([LATE], jobs))[1]
        assert set(first) == {key}
        res, state, _ = _live_run(monkeypatch, tmp_path, [], env=GITHUB, github=github,
                                  now=LATE_NOW + dt.timedelta(minutes=15))
        assert (state, res["recovered"]) in [(first, []), ({}, [key])]
        return res["recovered"] == [key]

    assert not over(_down)
    assert not over(unread(10, real, LATE)), "the newer run's jobs did not come"
    assert not over(unread(late, skip, LATE)), "nor the late run's own, behind a skip that was on time"
    assert not over(_timed_fetch([real, LATE], jobs | {10: real_jobs[:1]})), "on time, but its `scan` job is not listed"
    for scan in ("skipped", "failure"):               # more of them than the probe looks back over
        many = [_on_time(i, f"2026-12-20T23:08:{i}Z", scan=scan) for i in range(20, 40)]
        assert not over(_timed_fetch([r for r, _ in many] + [LATE], jobs | {r["id"]: j for r, j in many})), \
            f"newer runs, on time, and none did the work: {scan}"
    assert not over(_timed_fetch([dict(LATE, run_started_at="2026-12-20T23:09:00Z")], jobs)), "re-run: not measured"
    assert not over(_timed_fetch([fail, LATE], jobs)), "the newer run failed: the late one still did the work last"
    assert over(_timed_fetch([real, LATE], jobs))
    assert over(_timed_fetch([fail, skip, real, LATE], jobs)), "a failed run on top says nothing about a start"


def test_every_run_key_is_not_judged_until_github_has_been_read(monkeypatch):
    """So a workflow added to WATCHDOG_RUNS, or a new way out of the probe, holds
    an open alarm with nothing to remember."""
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    unjudged = {"kill_switch_asx"}
    assert wd.probe_runs(pytest.fail, NOW, unjudged=unjudged) == []
    assert unjudged == {"kill_switch_asx", "queue_wait_scan.yml"} | EVERY


# ── the workflow wiring for the three above ───────────────────────────────────

def test_the_kill_switch_step_and_the_watchdog_step_share_one_verdict_file():
    doc = _workflow("kill_switch.yml")
    check = doc["jobs"]["check"]
    path = check["env"]["KILL_SWITCH_RESULT"]
    assert path == ".cache/kill_switch_result.json"
    for step in check["steps"]:
        assert "KILL_SWITCH_RESULT" not in (step.get("env") or {}), "set once, on the job: one file for both steps"
    names = [s.get("name") for s in check["steps"]]
    assert names.index("Run kill-switch check") < names.index("Freshness watchdog")
    # never cached, so it cannot outlive the run that wrote it; never committed either
    cache = next(s for s in check["steps"] if s.get("name") == "Restore watchdog state")
    assert cache["with"]["path"] == ".cache/watchdog_state.json"
    assert ".cache/" in (wd.ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert "contents: write" not in (wd.ROOT / ".github" / "workflows" / "kill_switch.yml").read_text(encoding="utf-8")


def test_only_the_raising_host_reads_the_site_and_has_a_verdict():
    step = next(s for s in _workflow("kill_switch.yml")["jobs"]["check"]["steps"]
                if s.get("name") == "Freshness watchdog")
    assert step["env"]["WATCHDOG_SITE_HEALTH"] == "1"
    crypto = (wd.ROOT / ".github" / "workflows" / "crypto_bot.yml").read_text(encoding="utf-8")
    assert "WATCHDOG_SITE_HEALTH" not in crypto and "KILL_SWITCH_RESULT" not in crypto


def test_the_alarm_job_no_longer_says_the_kill_switch_passed():
    """GitHub's email shows the failed job's NAME. The alarm can now be a fired
    kill switch, so a name or a log line saying the check passed would mislead."""
    alarm = _workflow("kill_switch.yml")["jobs"]["watchdog-alarm"]
    said = alarm["name"] + "\n" + alarm["steps"][-1]["run"]
    assert "passed" not in said.lower()
    assert "kill switch" in alarm["name"] and "loss-guard halt" in alarm["name"]
    assert "${{" not in alarm["name"], "a static name: a skipped job shows an expression raw"


# ── an alarm is not over because its file could not be read (2026-12-22) ──────
#
# Every finding probe_content reads off a file in the checkout, through the real
# run(). The ones tests/test_quiet_failures.py, test_no_bar_alarm.py and
# test_held_prices.py hold in the same way are not repeated here.

JUNK_STAMPS = json.dumps({k: "soon" for k in ("updated_at", "generated_at", "saved_at", "run_date", "guard")})
UNREADABLE = (None, "", "<<<<<<< HEAD", "[]", "{}", JUNK_STAMPS)      # None = the file is not there


def test_a_file_nobody_can_read_ends_no_alarm_and_raises_none_twice(monkeypatch, tmp_path):
    """Until 2026-12-22 a book that did not read for one check announced a
    standing loss-guard halt as over, then raised it again as a second red run.
    One file at a time, then the three books, then all of them, every way a
    file can fail to answer."""
    root = _tree(tmp_path / "root", book_age_h=100, combined_age_h=0, crypto_age_h=100,
                 backup_age_h=100, universe_age_h=400)
    (root / "public" / "data" / "phasemap" / "nasdaq" / "latest.json").write_text(
        json.dumps({"run_date": "2026-07-15"}), encoding="utf-8")            # one market of the three
    for m in config.MARKETS:
        _set_guard(root, m, {"breached": True})
    memory = tmp_path / "state.json"
    monkeypatch.setattr(wd, "ROOT", root)
    monkeypatch.setattr(wd, "probe_runs", lambda *a, **k: [])
    monkeypatch.setattr(wd, "_dispatch", lambda *a, **k: [])
    monkeypatch.setenv("WATCHDOG_STATE", str(memory))
    monkeypatch.setenv("WATCHDOG_RAISE", "1")
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "WATCHDOG_SITE_HEALTH", "KILL_SWITCH_RESULT"):
        monkeypatch.delenv(name, raising=False)

    def check(minutes):
        res = wd.run(now=NOW + dt.timedelta(minutes=minutes))
        return set(json.loads(memory.read_text(encoding="utf-8"))), \
            {f["key"] for f in res["alarm"]}, set(res["recovered"])

    def each(*kinds, of=config.MARKETS):
        return {f"{k}_{m}" for k in kinds for m in of}

    standing, red, _ = check(0)
    assert standing == {"book_stale", "book_combined_ahead", "crypto_scan_stale", "phasemap_stale", "backup_stale",
                        *each("loss_guard", "universe_stale"), *each("scan_stale", of=config.MARKET_SCAN_WINDOWS)}
    assert red == {"book_stale", "backup_stale", *each("loss_guard"),
                   *each("scan_stale", of=config.MARKET_SCAN_WINDOWS)}

    before = memory.read_text(encoding="utf-8")
    good = {f: f.read_text(encoding="utf-8") for f in sorted(root.rglob("*.json"))}
    assert len(good) == 11, "the combined book, three books, the crypto scan, three PhaseMap, three rosters"
    books = [root / "journal" / f"vivek_bot_book.{m}.json" for m in config.MARKETS]
    for broken in [*([f] for f in good), books, list(good)]:
        for text in UNREADABLE:
            for f in broken:
                f.unlink() if text is None else f.write_text(text, encoding="utf-8")
            still, _, over = check(15)
            assert (over, standing - still) == (set(), set()), (text, broken)
            for f in broken:
                f.write_text(good[f], encoding="utf-8")
            still, red, over = check(30)
            assert (red & standing, over & standing, standing - still) == (set(), set(), set()), (text, broken)
            memory.write_text(before, encoding="utf-8")

    # the backups folder: gone, empty, or its newest name is not a time
    held = root / "backups"
    held.rename(tmp_path / "away")
    assert "backup_stale" not in check(15)[2]
    held.mkdir()
    assert "backup_stale" not in check(20)[2]
    (held / "2026-99-99T99-99-99").mkdir()
    assert "backup_stale" not in check(25)[2]

    # the ones that SAY a file does not read are over when it reads, not when it has gone
    for f in good:
        f.write_text("<<<<<<< HEAD", encoding="utf-8")
    says = {"book_unreadable", "crypto_scan_unreadable", *each("book_unreadable", "universe_unreadable")}
    assert says <= check(30)[0]
    for f in good:
        f.unlink()
    still, _, over = check(35)
    assert (says - still, over & (says | standing)) == (set(), set())
    was = still

    # and files that read, with nothing wrong in them, end every one -- each market on its own
    fine = _tree(tmp_path / "fine")
    for m in config.MARKETS:
        _set_guard(fine, m, {"breached": False})
    asx = fine / "journal" / "vivek_bot_book.asx.json"
    reads = asx.read_text(encoding="utf-8")
    asx.write_text("{", encoding="utf-8")
    monkeypatch.setattr(wd, "ROOT", fine)
    still, _, over = check(40)
    assert still == {"loss_guard_asx", "scan_stale_asx", "book_unreadable_asx"} and over == was - still
    asx.write_text(reads, encoding="utf-8")
    assert check(45) == (set(), set(), still)


def test_a_missing_combined_book_hides_no_halt_and_no_dead_clock(tmp_path):
    """The combined book is only a view of the per-market ones. While it was the
    way in to them, a day without it was a day no halt could be announced."""
    root = _tree(tmp_path, book_age_h=100)
    _set_guard(root, "asx", {"breached": True})
    _set_guard(root, "nasdaq", {"breached": False})
    (root / "journal" / "vivek_bot_book.json").unlink()
    assert {f["key"] for f in wd.probe_content(root, NOW)} == {
        "book_missing", "book_stale", "loss_guard_asx", "scan_stale_asx", "scan_stale_nasdaq"}


def test_an_alarm_that_is_held_is_named_and_the_page_is_no_all_clear(monkeypatch, tmp_path, capsys):
    """Held is not over. With nothing else wrong the run page said "All monitored
    pipelines fresh." over an alarm that was still standing."""
    page = tmp_path / "page.md"

    def said(state):
        page.write_text("", encoding="utf-8")
        _live_run(monkeypatch, tmp_path, [], state=state, env={"GITHUB_STEP_SUMMARY": str(page)})
        return page.read_text(encoding="utf-8"), capsys.readouterr().out

    shown, log = said({"kill_switch_asx": {"first": _iso(1), "last_alert": _iso(1)}})     # no verdict on this host
    line = "still open, could not be checked this run: kill_switch_asx"
    assert f"- note: {line}" in shown and f"(note) {line}" in log and "fresh" not in shown
    shown, log = said({})
    assert "All monitored pipelines fresh." in shown and "still open" not in shown + log


def test_three_books_that_do_not_read_are_not_called_missing(tmp_path):
    """The alarm for the per-market books said none of them "exists", and told him
    to rebuild from files that were there and could not be read."""
    root = _tree(tmp_path)
    for m in config.MARKETS:
        (root / "journal" / f"vivek_bot_book.{m}.json").write_text("{", encoding="utf-8")
    msg = {f["key"]: f["msg"] for f in wd.probe_content(root, NOW)}["book_canonical_missing"]
    assert "is there, or none can be read" in msg and "--rebuild-combined" not in msg
