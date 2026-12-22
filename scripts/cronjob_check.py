"""Are the cron-job.org jobs that start the scans and the digest still on?
(game plan phase 2, 2026-12-23)

    python3 scripts/cronjob_check.py        # CRONJOB_API_KEY in the environment

The eight jobs in config.CLOCK_JOBS are the scanner's real clock. cron-job.org
switches a job off by itself after a run of failed calls, GitHub's own crons
then fill in late and thin, and nothing says why. clock_check.yml runs this once
a day: ONE read of the account's job list, one plain line per expected job.

  PROBLEM  (exit 1, the run goes red)  the job is missing, switched off, has no
           next run, calls another site, path, market or slot, or has not fired
           for longer than its limit (config quiet_max_h).
  WARNING  its last call failed. Not red: /api/heartbeat answers 503 by design
           when it cannot heal, and one failed call says little.
  COULD NOT CHECK  (exit 0, a ::warning::)  no key, no answer, an HTTP error (a
           429 included) or an answer this cannot read. A hiccup at cron-job.org
           is not a fault in the scanner's clock.

NO TEXT CRON-JOB.ORG SENDS IS EVER PRINTED. The digest jobs' addresses carry the
secret that fires the digest (key=); GitHub does not hold that secret, so it
cannot mask it, and the log of a public repo is public. Every word printed comes
from config or from this file: the answer only picks between them and gives the
times and the number of other jobs, an error gives its type or its HTTP number,
and ops.redact() still reads every line. tests/test_cronjob_check.py sends a fake
key down every path, the failures included.

Stdlib only: the job installs nothing.
"""
from __future__ import annotations

import datetime as dt
import os
import pathlib
import sys
import urllib.parse
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from scanner import config  # noqa: E402  (stdlib-only module)
from scripts import ops  # noqa: E402  (stdlib-only: the call, its key header, redact)

UTC = dt.timezone.utc
MELBOURNE = ZoneInfo("Australia/Melbourne")
TITLE = "Clock check"                    # the annotations' title; clock_check.yml's summary reads it
KEY = "CRONJOB_API_KEY"

# cron-job.org's lastStatus codes (its REST API's JobStatus).
ANSWERS = {
    0: "not recorded", 1: "OK", 2: "failed (DNS error)", 3: "failed (could not connect)",
    4: "failed (HTTP error)", 5: "failed (timeout)", 6: "failed (too much data)",
    7: "failed (bad address)", 8: "failed (an error at cron-job.org)", 9: "failed (unknown reason)",
}


class CouldNotCheck(Exception):
    """No verdict is possible. Its text is always this file's own words."""


# --------------------------------------------------------------------------
# the one read
# --------------------------------------------------------------------------

def read_jobs(key: str) -> tuple[dict, bool]:
    """({job id: its entry}, is that the whole list?)"""
    if not key:
        raise CouldNotCheck(f"the {KEY} secret is not set")
    try:
        status, answer = ops.run("cronjob-list", {}, {KEY: key})
    except Exception as e:  # noqa: BLE001 -- its text can quote an address, so only its type is said
        raise CouldNotCheck(f"cron-job.org did not answer ({type(e).__name__})") from None
    if status in (401, 403):
        raise CouldNotCheck(f"cron-job.org refused the key (HTTP {int(status)}); make a new one there "
                            f"(Settings, API) and store it as the {KEY} secret")
    if status == 429:
        raise CouldNotCheck("cron-job.org has had too many API calls from this account (HTTP 429)")
    if status != 200:
        raise CouldNotCheck(f"cron-job.org answered HTTP {int(status)}")
    jobs = answer.get("jobs") if isinstance(answer, dict) else None
    if not isinstance(jobs, list):
        raise CouldNotCheck("cron-job.org's answer was not a list of jobs")
    rows = {j["jobId"]: j for j in jobs if isinstance(j, dict) and type(j.get("jobId")) is int}
    # someFailed is cron-job.org's own word for "this list may be incomplete".
    return rows, not answer.get("someFailed") and len(rows) == len(jobs)


# --------------------------------------------------------------------------
# judging one job
# --------------------------------------------------------------------------

def _time(value) -> dt.datetime | None:
    """A unix time from the answer; None when there is none (null or 0)."""
    if value is None or (type(value) is int and value <= 0):
        return None
    if type(value) is not int:
        raise ValueError("not a unix time")
    return dt.datetime.fromtimestamp(value, UTC)


def quiet_hours(last: dt.datetime, now: dt.datetime, job: dict) -> float:
    """Hours since `last`. For a weekday job Saturday and Sunday count as nothing,
    on the job's OWN calendar, so a weekend adds nothing and neither does the
    hour a clock change gives or takes (always on a Sunday)."""
    if job["days"] == "daily":
        return max(0.0, (now - last).total_seconds() / 3600)
    tz, seconds, t = ZoneInfo(job["tz"]), 0.0, last
    while t < now:
        local = t.astimezone(tz)
        midnight = dt.datetime.combine(local.date() + dt.timedelta(days=1), dt.time(), tz).astimezone(UTC)
        if local.weekday() < 5:
            seconds += (min(midnight, now) - t).total_seconds()
        t = midnight
    return seconds / 3600


def wrong_target(address: str, calls: tuple) -> str | None:
    """What the job's address gets wrong, in one of a few fixed words: never any
    part of the address. The key itself is not judged (a wrong one fails the call)."""
    path, param, want = calls
    try:
        got, site = urllib.parse.urlsplit(address), urllib.parse.urlsplit(config.SITE_URL)
        if (got.scheme, got.hostname, got.port or 443) != (site.scheme, site.hostname, site.port or 443):
            return "another site"
        if got.path.rstrip("/") != path:
            return "another path"
        value = urllib.parse.parse_qs(got.query).get(param, [""])[0]
    except ValueError:
        return "an address that cannot be read"
    return None if value.strip().lower() == want else f"another {param}"


def when(t: dt.datetime) -> str:
    t = t.astimezone(MELBOURNE)
    return f"{t:%a} {t.day} {t:%b %H:%M %Z}"


def ago(t: dt.datetime, now: dt.datetime) -> str:
    h = max(0.0, (now - t).total_seconds() / 3600)
    return f"{h * 60:.0f} min ago" if h < 2 else f"{h:.0f} h ago" if h < 48 else f"{h / 24:.1f} days ago"


def judge(job_id: int, job: dict, row: dict, now: dt.datetime) -> tuple[str, str, list]:
    """(level, the job's state in words, [(what is wrong, what to do)]). Raises on
    an entry that is not in the documented shape: that is "could not check"."""
    on, address = row["enabled"], row["url"]
    last, due = _time(row["lastExecution"]), _time(row["nextExecution"])
    if type(on) is not bool or type(address) is not str or (last and last > now + dt.timedelta(hours=1)):
        raise ValueError("not a job entry")
    find = f'job "{job["title"]}" ({job_id})'
    claude = "Claude can do it with ops.yml cronjob-update."
    wrong = []
    if not on:
        wrong.append(("switched OFF", f"Open cron-job.org, switch {find} back on. {claude}"))
    else:
        if due is None:
            wrong.append(("no next run", f"Open cron-job.org and correct the schedule of {find}. {claude}"))
        quiet = quiet_hours(last, now, job) if last else None
        if quiet is None or quiet > job["quiet_max_h"]:
            hours = "weekday hours" if job["days"] == "weekdays" else "hours"
            wrong.append(("never fired" if quiet is None else
                          f"not fired for {quiet:.1f} {hours} (limit {job['quiet_max_h']})",
                          "If it was only just switched on, this clears after its next call. If not, open "
                          f"cron-job.org and look at the history and the schedule of {find}; when every job is "
                          "quiet, cron-job.org itself is down. Claude can do it with ops.yml cronjob-history "
                          "and cronjob-update."))
    target = wrong_target(address, job["calls"])
    if target:
        path, param, want = job["calls"]
        wrong.append((f"calls {target}", f"Open cron-job.org and correct the address of {find}: it should call "
                                         f"{path} for {param} {want}. "
                                         # only cron-job.org and Cloudflare hold the digest's key
                                         + ("Leave the key in it as it is." if param == "slot" else claude)))
    code = row.get("lastStatus")
    answer = ANSWERS.get(code, "failed (a code this check does not know)") if type(code) is int else "not given"
    state = (f"{'on' if on else 'OFF'}, "
             + (f"last fired {when(last)} ({ago(last, now)})" if last else "never fired")
             + f", last answer {answer}, " + (f"next due {when(due)}" if due else "nothing due"))
    level = "PROBLEM" if wrong else "WARNING" if answer.startswith("failed") else "OK"
    return level, state, wrong


# --------------------------------------------------------------------------
# the report
# --------------------------------------------------------------------------

def check(key: str, now: dt.datetime) -> tuple[list[str], int]:
    """(every line to print, the exit code)."""
    rows, whole = read_jobs(key)
    lines = [f"The {len(config.CLOCK_JOBS)} cron-job.org jobs that start the scans and the digest, read {when(now)}:"]
    errors, warnings, unread = [], [], []
    for job_id, job in config.CLOCK_JOBS.items():
        name, row = job["name"], rows.get(job_id)
        if row is None and whole:
            level, state = "PROBLEM", "not on the account"
            errors.append(f'{name}: job "{job["title"]}" ({job_id}) is not on the cron-job.org account. Create it '
                          "again there (OPERATIONS.md has its schedule), then have Claude put its new id "
                          "wherever the old one is written (config.CLOCK_JOBS says where). "
                          + ("Its address also needs the digest's key (MORNING_PLAYS_TRIGGER_SECRET on Cloudflare)."
                             if job["calls"][1] == "slot" else "Claude can do it with ops.yml cronjob-create."))
        else:
            try:
                level, state, wrong = judge(job_id, job, row, now)
            except Exception:  # noqa: BLE001 -- an entry it cannot read is not a fault in the job
                level, state, wrong = "UNREAD", "cron-job.org's entry for it is missing or could not be read", []
                unread.append(name)
            errors += [f"{name}: {what}. {todo}" for what, todo in wrong]
            if wrong:
                state += f" -- {'; '.join(what for what, _ in wrong)}"
            if level == "WARNING":
                warnings.append(f"{name}: its last call failed. That is not a fault by itself (the site answers "
                                "with an error when it cannot start the work). If tomorrow's check says it "
                                f'again, look at job "{job["title"]}" ({job_id}) on cron-job.org.')
        lines.append(f"{level:<8} {name}: {state}")
    others = len(rows.keys() - config.CLOCK_JOBS.keys())     # an entry with no readable id may be one of ours
    if others:
        lines.append(f"Also on the account, not part of this check: {others}.")
    if unread:
        warnings.append(f"Could not check {', '.join(unread)}: missing from cron-job.org's answer, or not readable.")
    lines += [f"::error title={TITLE}::{e}" for e in errors]
    lines += [f"::warning title={TITLE}::{w}" for w in warnings]
    lines.append("CLOCK CHECK: " + (f"{len(errors)} PROBLEM(S)" if errors else
                                    "COULD NOT CHECK" if unread else "OK"))
    return lines, 1 if errors else 0


def main(env=None, now: dt.datetime | None = None) -> int:
    key = config.clean_secret((os.environ if env is None else env).get(KEY))
    try:
        lines, code = check(key, now or dt.datetime.now(UTC))
    except Exception as e:  # noqa: BLE001 -- a traceback could quote the answer
        why = str(e) if isinstance(e, CouldNotCheck) else f"the answer could not be read ({type(e).__name__})"
        lines, code = [f"::warning title={TITLE}::Could not check the cron-job.org jobs: {why}.",
                       "CLOCK CHECK: COULD NOT CHECK"], 0
    for line in lines:
        print(ops.redact(line, env={KEY: key}))
    return code


if __name__ == "__main__":
    sys.exit(main())
