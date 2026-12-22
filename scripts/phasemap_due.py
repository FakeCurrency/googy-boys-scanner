"""After-close gate for PhaseMap: which market does this wake-up start?

phasemap.yml's one cron (08:30 UTC, all three markets) lands 2 to 22 hours late,
so on 22 Dec 2026 the NASDAQ page still read to Friday and the ASX page to the
day before. phasemap_due.yml wakes on every finished "Morning plays (Discord)"
run -- cron-job.org starts those every 30 minutes after each close -- and this
script names the ONE market to scan then, or none.

DUE = latest.json as committed on main reads to an older bar (`as_of`) than the
newest one a scan could have now. That bar, and since when it can be read, come
from phasemap.data.session.newest_bar, which phasemap.run's own carry asks too,
so this never starts a scan that would only carry: ASX from 16:45 Sydney, NASDAQ
from 16:30 New York, on weekdays less the exchange's shut days; crypto's last UTC
day from 08:00 UTC, because Yahoo serves it hours after it closes.

ONE MARKET PER WAKE-UP, the one whose bar was ready last, so a market that keeps
failing cannot hold up one that has just closed. At most AFTER_CLOSE_MAX_TRIES a
market and session, counted off phasemap.yml's own runs by their title, and none
while a run of it is queued or going. When GitHub's list of runs cannot be read
nothing is started: a gate that cannot count its tries must not add one. What is
still behind after that is the 08:30 UTC run's, the one that goes red.

    python3 scripts/phasemap_due.py --runs runs.json [--root DIR] [--now ISO]

`--runs` is GitHub's answer for phasemap.yml's recent runs, asked for BEFORE the
files were fetched: the other way round, a scan that lands in between is finished
on the list beside its old file, and starts again. Prints one line per market and
the pick; in Actions the pick goes to $GITHUB_OUTPUT as `market=`, empty when
there is nothing to start. STDLIB ONLY: the job installs nothing
(tests/test_bare_python_jobs.py).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from phasemap.config import AFTER_CLOSE_MAX_TRIES  # noqa: E402
from phasemap.data.session import newest_bar  # noqa: E402

MARKETS = ("asx", "nasdaq", "crypto")
# phasemap.yml's run-name for an after-close run: GitHub's list carries nothing
# else that says which market a run was for.
TITLE = "PhaseMap after the close - {}"


def read_as_of(root) -> dict:
    """{market: the bar its latest.json reads to, None when that cannot be read}."""
    got = {}
    for m in MARKETS:
        path = pathlib.Path(root, "public", "data", "phasemap", m, "latest.json")
        try:
            got[m] = dt.date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["as_of"])
        except (OSError, ValueError, KeyError, TypeError):
            got[m] = None
    return got


def read_runs(path) -> list | None:
    """phasemap.yml's recent runs, or None when GitHub's answer cannot be read."""
    try:
        runs = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["workflow_runs"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return runs if isinstance(runs, list) and all(isinstance(r, dict) for r in runs) else None


def tries(runs: list, market: str, ready: dt.datetime) -> int:
    """After-close runs started for `market` since its bar was ready, however they
    ended (a run with no date counts: the limit errs towards starting fewer)."""
    since = ready.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return sum(r.get("display_title") == TITLE.format(market)
               and str(r.get("created_at") or "9") >= since for r in runs)


def pick(as_of: dict, runs: list | None, now: dt.datetime) -> tuple[str | None, list[str]]:
    """(the market to start or None, one line per market and the verdict)."""
    lines, owed = [], []
    for order, m in enumerate(MARKETS):
        bar, ready = newest_bar(m, now)
        have = as_of.get(m)
        text = (f"{m:<7} reads to {have or '(no readable file)'}, newest bar {bar} "
                f"(ready {ready.astimezone(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)")
        made = tries(runs or [], m, ready)
        if have and have >= bar:
            lines.append(f"{text} - up to date")
        elif made >= AFTER_CLOSE_MAX_TRIES:
            lines.append(f"{text} - behind after {made} tries, left to the nightly")
        else:
            lines.append(f"{text} - DUE, try {made + 1} of {AFTER_CLOSE_MAX_TRIES}")
            owed.append((ready, -order, m))
    busy = next((r.get("status") for r in runs or [] if r.get("status") != "completed"), None)
    if not owed:
        return None, lines + ["nothing to start"]
    if runs is None:
        return None, lines + ["::warning::phasemap.yml's runs could not be read, so nothing "
                              "is started (the next wake-up looks again)"]
    if busy:
        return None, lines + [f"a phasemap.yml run is {busy}: nothing is started (the next "
                              "wake-up looks again)"]
    market = max(owed)[2]
    return market, lines + [f"starting: {market}"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", required=True, help="GitHub's list of phasemap.yml's runs, as JSON")
    ap.add_argument("--root", default=str(ROOT), help="the checkout to read public/data from")
    ap.add_argument("--now", help="ISO time to judge at instead of the clock")
    args = ap.parse_args(argv)
    now = (dt.datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
           else dt.datetime.now(dt.timezone.utc))
    market, lines = pick(read_as_of(args.root), read_runs(args.runs), now)
    print("\n".join(lines))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"market={market or ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
