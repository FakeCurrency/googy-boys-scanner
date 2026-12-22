"""scripts/cronjob_check.py + clock_check.yml: are the cron-job.org jobs still on?
(game plan phase 2, 2026-12-23)

Four things are held here:
  * config.CLOCK_JOBS is CLAUDE.md's job table, both ways, and names the ids
    the check-in skill and OPERATIONS.md name;
  * every verdict, with its exit code: red for a job that is not doing its work,
    "could not check" (green) for anything that is cron-job.org's trouble;
  * a healthy weekday job is never red over a weekend or a clock change, and a
    stopped one is found within days;
  * no text cron-job.org sends reaches the log, the summary or a file: the digest
    jobs' addresses carry a secret GitHub cannot mask.

Every time is passed in, every answer is made up: no wall clock, no network.
"""
from __future__ import annotations

import bisect
import copy
import datetime as dt
import http.client
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
from zoneinfo import ZoneInfo

import pytest
import yaml

from scanner import config
from scripts import cronjob_check as cc
from scripts import ops
from tests.test_vivek5_checkin import SCRIPT, SKILL

ROOT = pathlib.Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows"
UTC = dt.timezone.utc
API_KEY = "cronjob-key-FAKE-000021"
SECRET = "trigger-FAKE-000022"                     # the digest jobs' key=
ENV = {"CRONJOB_API_KEY": API_KEY}
JOBS = config.CLOCK_JOBS
# By name, so a job that is created again (a new id) needs no edit here.
ID = {job["name"]: job_id for job_id, job in JOBS.items()}
ASX_HOURLY, ASX_CLOSE = ID["ASX hourly scans"], ID["ASX closing scan"]
ASX_PROBE, CRYPTO = ID["ASX closing scan double-check"], ID["crypto hourly scans"]
NQ_OPEN, NQ_HOURLY = ID["NASDAQ first scan of the day"], ID["NASDAQ hourly scans"]
ASX_DIGEST, US_DIGEST = ID["ASX digest"], ID["US digest"]

# (minutes, hours) of each job in its own time zone, as cron-job.org listed them
# (ops.yml cronjob-list, 8 Oct 2026) and OPERATIONS.md's table says.
SCHEDULE = {
    ASX_HOURLY: ([10], range(11, 17)), ASX_CLOSE: ([40], [16]), ASX_PROBE: ([20], [17]),
    CRYPTO: ([22], range(24)), NQ_OPEN: ([40], [10]), NQ_HOURLY: ([10], range(11, 17)),
    ASX_DIGEST: ([15, 45], range(6, 11)), US_DIGEST: ([15, 45], range(20, 24)),
}
WED = dt.datetime(2026, 12, 23, 1, 33, tzinfo=UTC)          # the daily check on an ordinary Wednesday


def fires(job_id: int, first: dt.date, days: int) -> list[dt.datetime]:
    """Every call the job makes over `days` days from `first`, as UTC instants."""
    job, (minutes, hours) = JOBS[job_id], SCHEDULE[job_id]
    tz, out = ZoneInfo(job["tz"]), []
    for day in (first + dt.timedelta(days=n) for n in range(days)):
        if job["days"] == "daily" or day.weekday() < 5:
            out += [dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz).astimezone(UTC)
                    for h in hours for m in minutes]
    return out


def account(now: dt.datetime, changes: dict | None = None, stop: dict | None = None) -> dict:
    """cron-job.org's answer at `now`, every job healthy. `changes` = {id: {field:
    value}} (a value of `...` drops the field; the id mapped to None drops the job).
    `stop` = {id: instant after which the job has made no call}."""
    jobs = []
    for job_id, job in JOBS.items():
        calls = fires(job_id, now.date() - dt.timedelta(days=9), 19)
        last = calls[bisect.bisect_right(calls, min(now, (stop or {}).get(job_id, now))) - 1]
        path, param, value = job["calls"]
        key = f"&key={SECRET}" if param == "slot" else "&stale_min=15"
        row = {"jobId": job_id, "enabled": True, "title": f"whatever, key={SECRET}", "saveResponses": True,
               "url": f"{config.SITE_URL}{path}?{param}={value}{key}", "lastStatus": 1, "lastDuration": 900,
               "lastExecution": int(last.timestamp()) + 19, "type": 0, "requestMethod": 0,
               "nextExecution": int(calls[bisect.bisect_right(calls, now)].timestamp())}
        change = (changes or {}).get(job_id, {})
        if change is not None:
            row.update(change)
            jobs.append({k: v for k, v in row.items() if v is not ...})
    return {"jobs": jobs, "someFailed": False}


@pytest.fixture
def run(monkeypatch, capsys):
    """run(answer, now) -> (exit code, printed lines, calls made). `answer` is the
    JSON of an HTTP 200, a (status, body) pair, or an exception to raise."""
    def _run(answer, now=WED, env=ENV):
        calls = []

        def fake(method, url, headers=None, body=None, raw_body=None):
            calls.append((method, url, headers, body, raw_body))
            if isinstance(answer, BaseException):
                raise answer
            return answer if isinstance(answer, tuple) else (200, copy.deepcopy(answer))

        monkeypatch.setattr(ops, "call", fake)
        code = cc.main(env, now)
        out = capsys.readouterr()
        assert out.err == "" and out.out.isascii()
        return code, out.out.splitlines(), calls
    return _run


def line_of(lines, job_id):
    """The one line about this job (the annotations are not lines about a job)."""
    (line,) = [ln for ln in lines if f" {JOBS[job_id]['name']}: " in ln and not ln.startswith("::")]
    return line


def notes(lines, kind):
    return [ln for ln in lines if ln.startswith(f"::{kind} title=Clock check::")]


# --------------------------------------------------------------------------
# the table
# --------------------------------------------------------------------------

def test_the_table_is_claude_mds_job_table_both_ways():
    """A job added, dropped, re-created (a new id) or re-pointed in one place and
    not the other fails here."""
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([89]\d{6}) \| (.+?) \| (.+?) \|$", text, re.M)
    zones = {"Sydney": "Australia/Sydney", "New York": "America/New_York", "UTC": "UTC"}
    doc = {}
    for job_id, schedule, hits in rows:
        (zone,) = [tz for word, tz in zones.items() if word in schedule]
        param, value = re.search(r"(market|slot)=(\w+)", hits).groups()
        path = re.search(r"/api/\w+", hits)          # "…market=" repeats the row above: the heartbeat
        doc[int(job_id)] = {"tz": zone, "calls": (path[0] if path else "/api/heartbeat", param, value),
                            "days": "weekdays" if re.search(r"weekdays|Mon.Fri", schedule) else "daily"}
        for title in re.findall(r"`(.+?)`", schedule):
            assert JOBS[int(job_id)]["title"].startswith(title), job_id
    assert len(rows) == len(doc) == len(JOBS)
    assert doc == {i: {k: job[k] for k in ("tz", "calls", "days")} for i, job in JOBS.items()}


def test_the_ids_are_the_ones_the_check_in_skill_and_the_runbook_name():
    """tests/test_vivek5_checkin.py keeps the skill's ids inside CLAUDE.md's; its
    schedule page and the runbook list all eight, so here they are one set. The
    ids climb, so one made in 2027 may start with a 9."""
    def ids(*docs):
        return {int(i) for d in docs for i in re.findall(r"\b[89]\d{6}\b", d.read_text(encoding="utf-8"))}
    skill = [SKILL / "SKILL.md", SCRIPT, *(SKILL / "references").glob("*.md")]
    assert ids(*skill) == ids(ROOT / "CLAUDE.md") == ids(ROOT / "OPERATIONS.md") == set(JOBS)


def test_the_table_names_no_address_and_no_key():
    for job_id, job in JOBS.items():
        assert set(job) == {"name", "title", "calls", "tz", "days", "quiet_max_h"}, job_id
        path, param, value = job["calls"]
        assert re.fullmatch(r"/api/[a-z_]+", path) and param in ("market", "slot"), job_id
        assert re.fullmatch(r"[a-z]+", value) and job["days"] in ("weekdays", "daily"), job_id
        said = job["name"] + job["title"]
        assert said.isascii() and "http" not in said and "key" not in said and "::" not in said, job_id
    assert len({job["name"] for job in JOBS.values()}) == len(JOBS)
    assert set(SCHEDULE) == set(JOBS)


# --------------------------------------------------------------------------
# the verdicts
# --------------------------------------------------------------------------

def test_a_healthy_account_is_ok_off_one_read(run):
    code, lines, calls = run(account(WED))
    assert code == 0 and lines[-1] == "CLOCK CHECK: OK"
    for job_id in JOBS:
        assert re.fullmatch(r"OK       .+: on, last fired \w{3} \d+ Dec \d\d:\d\d AEDT \(.+ ago\), "
                            r"last answer OK, next due \w{3} \d+ Dec \d\d:\d\d AEDT", line_of(lines, job_id))
    assert "last fired Tue 22 Dec 16:40 AEDT (20 h ago)" in line_of(lines, ASX_CLOSE)
    assert "next due Wed 23 Dec 16:40 AEDT" in line_of(lines, ASX_CLOSE)
    assert cc.when(dt.datetime(2026, 7, 1, 1, 33, tzinfo=UTC)) == "Wed 1 Jul 11:33 AEST"      # Melbourne's, all year
    assert not notes(lines, "error") + notes(lines, "warning") and len(lines) == 2 + len(JOBS)
    # the account allows only so many calls a day: one GET of the list and nothing else
    assert calls == [("GET", f"{ops.CRONJOB_API}/jobs", {"Authorization": f"Bearer {API_KEY}"}, None, None)]


SITE = config.SITE_URL
RED = {
    "off": (ASX_CLOSE, {"enabled": False, "nextExecution": None}, ": OFF, ", "switched OFF"),
    "gone": (NQ_OPEN, None, ": not on the account", "is not on the cron-job.org account"),
    "no next run": (US_DIGEST, {"nextExecution": None}, "nothing due", "no next run"),
    "no next run, as 0": (US_DIGEST, {"nextExecution": 0}, "nothing due", "no next run"),
    "another host": (CRYPTO, {"url": "https://example.com/api/heartbeat?market=crypto"}, ": on, ",
                     "calls another site"),
    "a preview build": (CRYPTO, {"url": f"https://x.{SITE[8:]}/api/heartbeat?market=crypto"}, ": on, ",
                        "calls another site"),
    "not https": (US_DIGEST, {"url": f"http://{SITE[8:]}/api/morning_plays?slot=us"}, ": on, ", "calls another site"),
    "another path": (ASX_HOURLY, {"url": f"{SITE}/api/health?market=asx"}, ": on, ", "calls another path"),
    "another market": (NQ_HOURLY, {"url": f"{SITE}/api/heartbeat?market=asx"}, ": on, ", "calls another market"),
    "no market": (NQ_HOURLY, {"url": f"{SITE}/api/heartbeat?stale_min=15"}, ": on, ", "calls another market"),
    "another slot": (US_DIGEST, {"url": f"{SITE}/api/morning_plays?slot=asx&key={SECRET}"}, ": on, ",
                     "calls another slot"),
    "a broken address": (ASX_PROBE, {"url": f"https://[{SECRET}/api"}, ": on, ",
                         "calls an address that cannot be read"),
    "quiet": (CRYPTO, {"lastExecution": int(WED.timestamp()) - int(6.2 * 3600)}, "(6 h ago)",
              "not fired for 6.2 hours (limit 6)"),
    "never fired": (ASX_DIGEST, {"lastExecution": 0, "lastStatus": 0}, "never fired", "never fired"),
}


@pytest.mark.parametrize("case", RED)
def test_each_fault_is_red_and_says_what_to_do(run, case):
    job_id, change, in_line, what = RED[case]
    code, lines, _ = run(account(WED, {job_id: change}))
    assert code == 1 and lines[-1] == "CLOCK CHECK: 1 PROBLEM(S)", lines
    assert line_of(lines, job_id).startswith("PROBLEM  ") and in_line in line_of(lines, job_id)
    (error,) = notes(lines, "error")
    assert what in error and JOBS[job_id]["name"] in error
    assert f'job "{JOBS[job_id]["title"]}" ({job_id})' in error, "he finds it on cron-job.org by this"
    assert re.search(r"[Oo]pen cron-job\.org|Create it again there", error)
    assert set(re.findall(r"cronjob-[a-z]+", error)) <= set(ops.ACTIONS), "each action it names is one ops.yml has"
    assert sum(ln.startswith("OK  ") for ln in lines) == len(JOBS) - 1       # the other seven are untouched


def test_the_switched_off_note_is_the_two_clicks(run):
    _, lines, _ = run(account(WED, {ASX_CLOSE: {"enabled": False, "nextExecution": None}}))
    assert notes(lines, "error") == [
        '::error title=Clock check::ASX closing scan: switched OFF. Open cron-job.org, switch job "scan ASX '
        f'close (Sydney)" ({ASX_CLOSE}) back on. Claude can do it with ops.yml cronjob-update.']


@pytest.mark.parametrize("change", [None, {"url": f"{SITE}/api/health?slot=us"}])
def test_a_digest_jobs_address_is_not_called_claudes_to_write(run, change):
    """It holds the digest's key, which only cron-job.org and Cloudflare have. A
    scan job's address holds none, so that one ops.yml can write."""
    (error,) = notes(run(account(WED, {US_DIGEST: change}))[1], "error")
    assert "key" in error and "ops.yml" not in error
    heartbeat = change and {"url": f"{SITE}/api/health?market=asx"}
    (error,) = notes(run(account(WED, {ASX_CLOSE: heartbeat}))[1], "error")
    assert "key" not in error and "Claude can do it with ops.yml cronjob-" in error


def test_every_fault_is_counted(run):
    code, lines, _ = run(account(WED, {ASX_CLOSE: {"enabled": False}, NQ_OPEN: None,
                                       US_DIGEST: {"enabled": False, "url": f"{SITE}/api/morning_plays?slot=asx"}}))
    assert code == 1 and len(notes(lines, "error")) == 4 and lines[-1] == "CLOCK CHECK: 4 PROBLEM(S)"
    # off is the reason it is quiet: one finding, not two
    old = int(WED.timestamp()) - 40 * 86400
    code, lines, _ = run(account(WED, {CRYPTO: {"enabled": False, "nextExecution": None, "lastExecution": old}}))
    assert code == 1 and lines[-1] == "CLOCK CHECK: 1 PROBLEM(S)"


@pytest.mark.parametrize("status", [*range(2, 10), 77])
def test_one_failed_call_is_a_warning_and_not_red(run, status):
    code, lines, _ = run(account(WED, {NQ_HOURLY: {"lastStatus": status}}))
    assert code == 0 and lines[-1] == "CLOCK CHECK: OK" and not notes(lines, "error")
    assert line_of(lines, NQ_HOURLY).startswith("WARNING  ") and "last answer failed (" in line_of(lines, NQ_HOURLY)
    (warning,) = notes(lines, "warning")
    assert JOBS[NQ_HOURLY]["name"] in warning and str(NQ_HOURLY) in warning


@pytest.mark.parametrize("url", [
    f"{SITE}/api/heartbeat/?market=nasdaq", f"{SITE}/api/heartbeat?stale_min=15&market=NASDAQ",
    f"{SITE.upper().replace('HTTPS', 'https')}/api/heartbeat?market=nasdaq", f"{SITE}:443/api/heartbeat?market=nasdaq"])
def test_the_same_address_written_another_way_is_not_a_fault(run, url):
    code, lines, _ = run(account(WED, {NQ_HOURLY: {"url": url}}))
    assert code == 0 and lines[-1] == "CLOCK CHECK: OK", lines


def test_other_jobs_on_the_account_are_counted_and_never_named(run):
    answer = account(WED)
    answer["jobs"] += [{"jobId": 1, "title": "my private job", "url": "https://example.com/x", "enabled": False},
                       {"jobId": 2, "title": "another", "url": "https://example.com/y", "enabled": True}]
    code, lines, _ = run(answer)
    assert code == 0 and "Also on the account, not part of this check: 2." in lines
    assert "private" not in "\n".join(lines) and "example" not in "\n".join(lines)


# --------------------------------------------------------------------------
# the clock: weekends and clock changes, on each job's own calendar
# --------------------------------------------------------------------------

def test_no_healthy_gap_of_a_whole_year_passes_a_limit():
    """2027 has all four clock changes (Sydney 4 Apr and 3 Oct, New York 14 Mar
    and 7 Nov). Every gap between two calls is measured at its very end."""
    longest, on_the_wall = {}, {}
    for job_id, job in JOBS.items():
        calls = fires(job_id, dt.date(2027, 1, 1), 365)
        gaps = [cc.quiet_hours(a, b, job) for a, b in zip(calls, calls[1:])]
        assert max(gaps) <= job["quiet_max_h"], job_id
        longest[job_id] = max(gaps)
        on_the_wall[job_id] = {(b - a).total_seconds() / 3600 for a, b in zip(calls, calls[1:])}
    # the figures config's comment gives, a weekend and a clock change adding nothing
    assert longest == {ASX_HOURLY: 19.0, ASX_CLOSE: 24.0, ASX_PROBE: 24.0, CRYPTO: 1.0, NQ_OPEN: 24.0,
                       NQ_HOURLY: 19.0, ASX_DIGEST: 19.5, US_DIGEST: 20.5}
    for job_id in (ASX_CLOSE, NQ_OPEN):              # the year does hold the short and the long weekend
        assert on_the_wall[job_id] == {24.0, 71.0, 72.0, 73.0}, job_id


@pytest.mark.parametrize("sunday", ["2027-03-14", "2027-04-04", "2027-10-03", "2027-11-07", "2026-12-27"])
def test_a_healthy_account_is_ok_all_through_a_clock_change_weekend(run, sunday):
    start = dt.datetime.fromisoformat(sunday).replace(tzinfo=UTC) - dt.timedelta(days=2)
    for h in range(0, 24 * 5, 3):                    # Friday to Tuesday, whenever GitHub starts it
        code, lines, _ = run(account(start + dt.timedelta(hours=h)), start + dt.timedelta(hours=h))
        assert (code, lines[-1]) == (0, "CLOCK CHECK: OK"), (h, lines)


# job -> the daily check (01:33 UTC) that first sees it, when its last call was on Tuesday 22 December
FOUND = {ASX_HOURLY: 24, ASX_CLOSE: 25, ASX_PROBE: 25, CRYPTO: 23, NQ_OPEN: 25, NQ_HOURLY: 24,
         ASX_DIGEST: 24, US_DIGEST: 24}


@pytest.mark.parametrize("job_id", JOBS)
def test_a_job_that_stops_on_a_tuesday_is_found_within_three_checks(run, job_id):
    """On and with a next run, but making no calls: the state `enabled` cannot show.
    The crypto job stops at midday here; an hourly job is found the next day."""
    calls = [c for c in fires(job_id, dt.date(2026, 12, 22), 1) if job_id != CRYPTO or c.hour < 12]
    for day in range(23, 26):
        now = dt.datetime(2026, 12, day, 1, 33, tzinfo=UTC)
        code, lines, _ = run(account(now, stop={job_id: calls[-1]}), now)
        assert code == (day >= FOUND[job_id]), (day, line_of(lines, job_id))
    assert "not fired for " in line_of(lines, job_id) and "OK  " not in line_of(lines, job_id)


@pytest.mark.parametrize("job_id", [ASX_CLOSE, ASX_PROBE, NQ_OPEN])
def test_a_once_a_day_job_may_miss_one_call_and_not_two(job_id):
    job, calls = JOBS[job_id], fires(job_id, dt.date(2027, 1, 1), 365)
    for a, second, third in zip(calls, calls[2:], calls[3:]):
        assert cc.quiet_hours(a, second, job) <= job["quiet_max_h"] < cc.quiet_hours(a, third, job)


@pytest.mark.parametrize("job_id", [ASX_HOURLY, NQ_HOURLY, ASX_DIGEST, US_DIGEST])
def test_a_whole_day_without_a_call_is_over_the_line(job_id):
    """The day after next's first call is as late as a silent day can be seen."""
    job, tz = JOBS[job_id], ZoneInfo(JOBS[job_id]["tz"])
    by_day: dict = {}
    for c in fires(job_id, dt.date(2027, 1, 1), 365):
        by_day.setdefault(c.astimezone(tz).date(), []).append(c)
    days = list(by_day.values())
    for before, after in zip(days, days[2:]):
        assert cc.quiet_hours(before[-1], after[0], job) > job["quiet_max_h"]


def test_weekend_hours_count_for_the_job_that_runs_at_weekends(run):
    sunday = dt.datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    quiet = {i: sunday - dt.timedelta(hours=40) for i in (CRYPTO, ASX_HOURLY, NQ_HOURLY, US_DIGEST)}
    code, lines, _ = run(account(sunday, stop=quiet), sunday)
    assert code == 1 and lines[-1] == "CLOCK CHECK: 1 PROBLEM(S)"
    assert line_of(lines, CRYPTO).startswith("PROBLEM  ") and line_of(lines, ASX_HOURLY).startswith("OK  ")


def test_a_weekday_job_is_measured_on_its_own_calendar():
    """Monday 00:30 to 10:00 in Sydney is still Sunday in UTC and in New York."""
    a, b = dt.datetime(2026, 12, 27, 13, 30, tzinfo=UTC), dt.datetime(2026, 12, 27, 23, 0, tzinfo=UTC)
    assert cc.quiet_hours(a, b, JOBS[ASX_HOURLY]) == 9.5
    assert cc.quiet_hours(a, b, JOBS[NQ_HOURLY]) == cc.quiet_hours(a, b, JOBS[US_DIGEST]) == 0
    assert cc.quiet_hours(b, a, JOBS[ASX_HOURLY]) == cc.quiet_hours(b, a, JOBS[CRYPTO]) == 0


# --------------------------------------------------------------------------
# "could not check": cron-job.org's trouble is never the clock's
# --------------------------------------------------------------------------

ADDRESS = f"{SITE}/api/morning_plays?slot=us&key={SECRET}"
QUOTE = f"bad request for {ADDRESS} with Authorization: Bearer {API_KEY}"
NO_ANSWER = {
    "no route": urllib.error.URLError(QUOTE), "slow": TimeoutError(QUOTE), "reset": ConnectionResetError(QUOTE),
    "half an answer": http.client.IncompleteRead(QUOTE.encode()), "bad line": http.client.InvalidURL(QUOTE),
    "a bug in ops": KeyError(QUOTE), "ops' own refusal": ops.OpsError(QUOTE), "unicode": UnicodeError(QUOTE),
}
BAD_ANSWER = {
    **{f"HTTP {s}": (s, {"error": QUOTE}) for s in (400, 401, 403, 404, 429, 500, 503)},
    "HTTP 429, text": (429, QUOTE), "HTTP 200, text": (200, f"<html>{QUOTE}</html>"), "a list": (200, [QUOTE]),
    "nothing": (200, {}), "jobs is text": (200, {"jobs": QUOTE}), "jobs is one job": (200, {"jobs": {"url": ADDRESS}}),
}


@pytest.mark.parametrize("case", [*NO_ANSWER, *BAD_ANSWER])
def test_no_usable_answer_is_a_warning_and_a_green_run(run, case):
    code, lines, calls = run({**NO_ANSWER, **BAD_ANSWER}[case])
    assert code == 0 and lines[-1] == "CLOCK CHECK: COULD NOT CHECK" and len(calls) == 1
    assert len(lines) == 2 and lines[:1] == notes(lines, "warning")
    if case.startswith("HTTP 4") or case.startswith("HTTP 5"):
        assert f"HTTP {BAD_ANSWER[case][0]}" in lines[0]


@pytest.mark.parametrize("env", [{}, {"CRONJOB_API_KEY": ""}, {"CRONJOB_API_KEY": " \n"}])
def test_a_missing_key_is_a_warning_and_makes_no_call(run, env):
    code, lines, calls = run(account(WED), env=env)
    assert (code, calls, lines[-1]) == (0, [], "CLOCK CHECK: COULD NOT CHECK")
    assert "CRONJOB_API_KEY secret is not set" in lines[0]


def test_a_key_pasted_with_stray_characters_is_cleaned(run):
    _, _, calls = run(account(WED), env={"CRONJOB_API_KEY": f"\ufeff{API_KEY}\u200b\n"})
    assert calls[0][2] == {"Authorization": f"Bearer {API_KEY}"}


def test_a_list_cron_job_org_calls_incomplete_never_reports_a_job_missing(run):
    short = {**account(WED, {NQ_OPEN: None}), "someFailed": True}
    code, lines, _ = run(short)
    assert code == 0 and lines[-1] == "CLOCK CHECK: COULD NOT CHECK" and not notes(lines, "error")
    assert line_of(lines, NQ_OPEN).startswith("UNREAD  ") and JOBS[NQ_OPEN]["name"] in notes(lines, "warning")[0]
    # an entry with no readable id may be the missing one, so it is not called another job either
    code, lines, _ = run({"jobs": account(WED, {NQ_OPEN: None})["jobs"] + [{"title": "?"}], "someFailed": False})
    assert code == 0 and lines[-1] == "CLOCK CHECK: COULD NOT CHECK" and "not part of" not in "\n".join(lines)
    # what it did send still counts: a job that is off is off
    short = {**account(WED, {NQ_OPEN: None, CRYPTO: {"enabled": False}}), "someFailed": True}
    code, lines, _ = run(short)
    assert code == 1 and lines[-1] == "CLOCK CHECK: 1 PROBLEM(S)" and notes(lines, "warning")


ODD_ENTRY = {
    "enabled gone": {"enabled": ...}, "enabled is text": {"enabled": ADDRESS}, "enabled is 0": {"enabled": 0},
    "url gone": {"url": ...}, "url is null": {"url": None}, "last gone": {"lastExecution": ...},
    "last is text": {"lastExecution": ADDRESS}, "last is a flag": {"lastExecution": False},
    "last in milliseconds": {"lastExecution": int(WED.timestamp()) * 1000},
    "last is tomorrow": {"lastExecution": int(WED.timestamp()) + 86400},
    "next gone": {"nextExecution": ...}, "next is text": {"nextExecution": ADDRESS},
    "next is absurd": {"nextExecution": 10**30},
}


@pytest.mark.parametrize("case", ODD_ENTRY)
def test_an_entry_in_another_shape_is_not_a_fault(run, case):
    """A renamed field must not read as eight jobs switched off."""
    code, lines, _ = run(account(WED, {ASX_CLOSE: ODD_ENTRY[case]}))
    assert code == 0 and lines[-1] == "CLOCK CHECK: COULD NOT CHECK", lines
    assert line_of(lines, ASX_CLOSE).startswith("UNREAD  ") and not notes(lines, "error")


def test_a_last_answer_in_another_shape_is_just_not_given(run):
    for odd in ({"lastStatus": ADDRESS}, {"lastStatus": None}, {"lastStatus": ...}):
        code, lines, _ = run(account(WED, {US_DIGEST: odd}))
        assert code == 0 and lines[-1] == "CLOCK CHECK: OK" and "last answer not given" in line_of(lines, US_DIGEST)


# --------------------------------------------------------------------------
# no text cron-job.org sends is ever printed
# --------------------------------------------------------------------------

# "?" and "&": the marks of an address's query, whatever is in it.
LEAKS = (SECRET, API_KEY, "FAKE", "Bearer", "http", "key=", "pages.dev", "whatever", "example", "?", "&")
# The secret down every leg of wrong_target: in the query, the path, the host, the slot itself.
KEYED = [f"http://{SITE[8:]}/api/morning_plays?slot=us&key={SECRET}", f"https://{SECRET}.example.com/x?key={SECRET}",
         f"{SITE}/api/health?slot=us&key={SECRET}", f"{SITE}/{SECRET}", f"{SITE}/api/morning_plays?slot={SECRET}",
         f"https://{SECRET}@[::1/x?key={SECRET}"]


def _every_path():
    yield from ((k, v) for k, v in {**NO_ANSWER, **BAD_ANSWER}.items())
    yield "healthy", account(WED)
    for case, (job_id, change, _, _) in RED.items():
        yield case, account(WED, {job_id: change})
    for case, odd in ODD_ENTRY.items():
        for job_id in (ASX_DIGEST, US_DIGEST):
            yield f"{case} {job_id}", account(WED, {job_id: odd})
    for field in ("jobId", "enabled", "url", "title", "lastStatus", "lastExecution", "nextExecution", "schedule"):
        for value in (ADDRESS, {"url": ADDRESS}, [ADDRESS]):
            yield f"{field} = {type(value).__name__}", account(WED, {US_DIGEST: {field: value}})
    for n, address in enumerate(KEYED):
        yield f"address {n}", account(WED, {US_DIGEST: {"url": address}})
    for status in range(-1, 12):
        yield f"answer {status}", account(WED, {US_DIGEST: {"lastStatus": status}})
    yield "someFailed = address", {"jobs": [], "someFailed": ADDRESS}
    yield "entries are addresses", {"jobs": [ADDRESS, [ADDRESS], {ADDRESS: ADDRESS}], "someFailed": False}
    yield "all off", account(WED, {i: {"enabled": False} for i in JOBS})
    yield "all gone", {"jobs": [{"jobId": 5, "title": ADDRESS, "url": ADDRESS}], "someFailed": False}


@pytest.mark.parametrize("case,answer", list(_every_path()), ids=lambda v: v if isinstance(v, str) else "")
def test_no_part_of_an_answer_or_an_error_is_printed(run, case, answer):
    _, lines, _ = run(answer)
    text = "\n".join(lines)
    assert lines[-1].startswith("CLOCK CHECK: ")
    assert not [leak for leak in LEAKS if leak in text], (case, text)
    # one line each, whatever came in: no answer can start a workflow command of its own
    assert all(re.match(r"::(error|warning) title=Clock check::[^:]", ln) for ln in lines if ln.startswith("::"))


def test_the_keyed_addresses_reach_every_leg_of_the_address_check():
    said = [cc.wrong_target(a, JOBS[US_DIGEST]["calls"]) for a in KEYED]
    assert said == ["another site", "another site", "another path", "another path", "another slot",
                    "an address that cannot be read"]


def test_the_fake_answers_do_carry_the_secret():
    """Or the tests above would prove nothing."""
    assert json.dumps(account(WED)).count(SECRET) == len(JOBS) + 2           # every title, both digest addresses
    assert all(SECRET in repr(e.args) for e in NO_ANSWER.values())
    assert all(SECRET in json.dumps(body) for _, body in BAD_ANSWER.values() if body)


@pytest.mark.parametrize("sent,last", [
    (json.dumps(account(WED)), "OK"), (f"<html>{QUOTE}</html>", "COULD NOT CHECK"), ("", "COULD NOT CHECK"),
    (429, "COULD NOT CHECK"), (500, "COULD NOT CHECK"), (urllib.error.URLError(QUOTE), "COULD NOT CHECK"),
], ids=["the list", "a web page", "nothing", "429", "500", "no route"])
def test_the_same_holds_through_ops_own_call(monkeypatch, capsys, sent, last):
    """No stand-in for ops.call here: only the wire under it is made up."""
    asked = []

    def urlopen(req, timeout=None):
        asked.append((req.get_method(), req.full_url, req.get_header("Authorization")))
        if isinstance(sent, BaseException):
            raise sent
        if isinstance(sent, int):
            raise urllib.error.HTTPError(ADDRESS, sent, QUOTE, {}, io.BytesIO(QUOTE.encode()))
        reply = io.BytesIO(sent.encode())
        reply.status = 200
        return reply

    monkeypatch.setattr(ops.urllib.request, "urlopen", urlopen)
    assert cc.main(ENV, WED) == 0
    out, err = capsys.readouterr()
    assert out.splitlines()[-1] == f"CLOCK CHECK: {last}" and not [leak for leak in LEAKS if leak in out + err]
    assert asked == [("GET", f"{ops.CRONJOB_API}/jobs", f"Bearer {API_KEY}")]


def test_a_line_that_did_quote_an_address_would_still_be_masked(run, monkeypatch):
    """The two nets under the wording: ops.redact reads every line, and an error
    nobody foresaw is told by its type."""
    monkeypatch.setattr(cc, "check", lambda key, now: ([f"{ADDRESS} {API_KEY}"], 0))
    _, lines, _ = run(account(WED))
    assert SECRET not in lines[0] and API_KEY not in lines[0] and "key=***" in lines[0]
    monkeypatch.setattr(cc, "check", lambda key, now: {}[QUOTE])
    code, lines, _ = run(account(WED))
    assert code == 0 and lines[-1] == "CLOCK CHECK: COULD NOT CHECK" and "(KeyError)" in lines[0]
    assert not [leak for leak in LEAKS if leak in "\n".join(lines)]


# --------------------------------------------------------------------------
# the workflow
# --------------------------------------------------------------------------

DOC = yaml.safe_load((WF / "clock_check.yml").read_text(encoding="utf-8"))
CODE = "\n".join(ln for ln in (WF / "clock_check.yml").read_text(encoding="utf-8").splitlines()
                 if not ln.lstrip().startswith("#"))
STEPS = DOC["jobs"]["check"]["steps"]


def test_it_runs_once_a_day_well_away_from_every_close():
    (cron,) = [c["cron"] for c in DOC[True]["schedule"]]
    minute, hour, *rest = cron.split()
    assert rest == ["*", "*", "*"] and int(minute) % 2 == 1 and "workflow_dispatch" in DOC[True]
    at = int(hour) * 60 + int(minute)
    for day in (dt.date(2026, 7, 1), dt.date(2026, 12, 23)):         # both sides of both clock changes
        for gate in config.MORNING_PLAYS_SLOT_GATE.values():
            close = dt.datetime(day.year, day.month, day.day, gate["hour"], gate["minute"],
                                tzinfo=ZoneInfo(gate["tz"])).astimezone(UTC)
            apart = abs(at - (close.hour * 60 + close.minute))
            assert min(apart, 1440 - apart) >= 180, (gate["market"], day)


def test_it_is_read_only_and_reads_one_secret_in_one_step():
    assert DOC["permissions"] == {"contents": "read"} and list(DOC["jobs"]) == ["check"]
    assert "permissions" not in DOC["jobs"]["check"] and 1 <= DOC["jobs"]["check"]["timeout-minutes"] <= 10
    assert re.findall(r"\$\{\{(.*?)\}\}", CODE) == [" secrets.CRONJOB_API_KEY "]
    assert [s["name"] for s in STEPS if s.get("env")] == ["Read the job list once"]
    assert CODE.count("cronjob_check.py") == 1, "one read a day: the account's API calls are limited"
    for banned in ("git ", "assert_staged", "pip install", "upload-artifact", "actions/cache"):
        assert banned not in CODE, banned
    assert "clock_check.yml" not in config.WATCHDOG_RUNS, "it commits nothing (evidence_brief.yml's pattern)"


def test_it_has_a_concurrency_group_of_its_own():
    assert DOC["concurrency"] == {"group": "clock-check", "cancel-in-progress": False}
    others = [f.name for f in WF.glob("*.yml") if f.name != "clock_check.yml"
              and re.search(r"group:\s*clock-check\b", f.read_text(encoding="utf-8"))]
    assert not others


def test_only_ops_and_this_check_are_given_the_key():
    holders = {f.name for f in WF.glob("*.yml") if "secrets.CRONJOB_API_KEY" in f.read_text(encoding="utf-8")}
    assert holders == {"ops.yml", "clock_check.yml"}


STUB = f"""
import datetime, json, os, sys
sys.path.insert(0, {str(ROOT)!r})
from scripts import cronjob_check as cc
answer = json.loads(os.environ["ANSWER"])
cc.ops.call = lambda *a, **k: tuple(answer)
sys.exit(cc.main(now=datetime.datetime.fromisoformat({WED.isoformat()!r})))
"""


@pytest.mark.parametrize("answer,code,last,todo", [
    ([200, account(WED)], 0, "OK", None),
    ([200, account(WED, {US_DIGEST: {"enabled": False, "lastStatus": 4}})], 1, "1 PROBLEM(S)", "TO DO: US digest: "),
    ([429, {"error": QUOTE}], 0, "COULD NOT CHECK", "NOTE: Could not check "),
], ids=["ok", "off", "429"])
def test_the_real_steps_go_red_only_for_a_fault_and_leave_no_secret_behind(tmp_path, answer, code, last, todo):
    """Both run blocks, under GitHub's own shell (bash -e), against a made-up
    answer: the exit code survives the tee, and the key reaches neither the log,
    nor the summary, nor any file."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "cronjob_check.py").write_text(STUB, encoding="utf-8")
    summary = tmp_path / "summary.md"
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "RUNNER_TEMP": str(tmp_path), **ENV,
           "PYTHONDONTWRITEBYTECODE": "1", "GITHUB_STEP_SUMMARY": str(summary), "ANSWER": json.dumps(answer)}
    seen = []
    for step in (s for s in STEPS if "run" in s):
        p = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True, text=True)
        seen.append((p.returncode, p.stdout + p.stderr))
    (rc, log), (rc2, log2) = seen
    assert (rc, rc2, log2) == (code, 0, ""), seen
    assert log.splitlines()[-1] == f"CLOCK CHECK: {last}"
    text = summary.read_text(encoding="utf-8")
    assert f"CLOCK CHECK: {last}\n```\n" in text and "\n::" not in text and (not todo or f"\n{todo}" in text)
    assert STEPS[-1]["if"] == "always()", "the summary is wanted most when the check went red"
    for f in tmp_path.rglob("*"):
        assert not f.is_file() or not [x for x in (SECRET, API_KEY) if x in f.read_text(encoding="utf-8")], f
    assert not [leak for leak in LEAKS if leak in log]


def test_the_script_runs_as_the_workflow_starts_it(tmp_path):
    """No key, so no call: the real file, from another folder, with no packages."""
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "cronjob_check.py")], cwd=tmp_path,
                       env={"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
    assert (p.returncode, p.stderr) == (0, "") and p.stdout.endswith("CLOCK CHECK: COULD NOT CHECK\n")
