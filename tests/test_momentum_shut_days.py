"""MOMENTUM over an exchange closure: the last session's list stays on the page,
stamped once a weekday, and is never called STALE (2026-12-22).

The ASX shuts Fri 25 and Mon 28 Dec 2026. On that Monday the newest bar there is
is Thursday's, 4 days old and one past MAX_DATA_AGE_DAYS. Every name was dropped
and the run wrote nothing (exit 3), so each later timer found no new file and
downloaded the market again, 17 times in the rehearsal, while the page called a
right list STALE until Tuesday evening. A bar from the newest finished session
is now never too old (run.newest_session, through time_stop.no_session). Once a
session has finished since, the limit is the plain one again: a download blocked
on the first day back keeps the old file and its stamp, and the page says STALE.

The clock is injected everywhere: nothing here reads the real date.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import shutil
import subprocess
import types
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from scanner import config as scfg
from scanner.momentum import run as R
from scanner.time_stop import no_session
from scripts import momentum_due as due

PAGE = pathlib.Path(__file__).resolve().parents[1] / "public" / "js" / "momentum.js"
# Two series that fire on the 24 Dec 2026 bar, and one that does not.
SEEDS = {"AAA.AX": 62, "BBB.AX": 85, "CCC.AX": 1}
ROWS = [{"symbol": t[:3], "name": f"{t[:3]} Limited", "sector": "Materials", "yf": t} for t in SEEDS]


def Z(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def _bars(market: str, last: str, seed: int = 1, n: int = 320) -> pd.DataFrame:
    """The `n` sessions `market` had up to `last`, its shut days left out."""
    days, d = [], dt.date.fromisoformat(last)
    while len(days) < n:
        if not no_session(market, d):
            days.append(d)
        d -= dt.timedelta(days=1)
    c = 50 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.025, n)))
    prev = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"Open": prev, "High": np.maximum(c, prev) * 1.004,
                         "Low": np.minimum(c, prev) * 0.996, "Close": c, "Volume": 1e9},
                        index=pd.DatetimeIndex(days[::-1]))


# ---------------------------------------------------------------------------
# which bar is too old
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("market, now, last, screened", [
    # Mon 28 Dec, shut. Thursday 24's bar is the newest there is; a name last
    # seen on the 23rd missed a session the ASX did hold.
    ("asx", "2026-12-28T06:16Z", "2026-12-24", True),
    ("asx", "2026-12-28T06:16Z", "2026-12-23", False),
    # 2:41 am on Tue 29 Dec in Sydney, after a Monday that failed all evening
    ("asx", "2026-12-28T15:41Z", "2026-12-24", True),
    # Tuesday's session is over: Thursday's bar means that session is missing
    ("asx", "2026-12-29T06:16Z", "2026-12-24", False),
    # an ordinary Monday, as before: a weekend counts
    ("asx", "2026-12-21T06:16Z", "2026-12-18", True),
    ("asx", "2026-12-21T06:16Z", "2026-12-17", False),
    # each exchange has its own shut days: New York traded on Mon 28 Dec
    ("nasdaq", "2026-12-28T21:46Z", "2026-12-24", False),
    ("nasdaq", "2026-12-28T07:41Z", "2026-12-24", True),
    # crypto never shuts
    ("crypto", "2026-12-28T08:20Z", "2026-12-24", False),
])
def test_only_the_newest_finished_bar_is_let_past_the_limit(freeze_now, market, now, last, screened):
    freeze_now(R, Z(now))
    freeze_now(R.sdata, Z(now))
    got = R.screen_market(market, frames={"X": _bars(market, last)}, rows=[{"symbol": "X", "yf": "X"}])
    assert (got is not None) is screened, f"{market} at {now}, last bar {last}"


@pytest.mark.parametrize("market, day", [(m, d) for m, days in scfg.MARKET_HOLIDAYS.items() for d in days])
def test_over_every_listed_closure_the_newest_bar_changes_when_a_session_finishes(market, day):
    """Easter, next Christmas and the rest: the session before the closure stays
    the newest, hour by hour, until the first one after it is final."""
    last = back = dt.date.fromisoformat(day)
    while no_session(market, last):
        last -= dt.timedelta(days=1)
    while no_session(market, back):
        back += dt.timedelta(days=1)
    zone, hh, mm = scfg.BAR_FINAL[market]
    now = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(0, 1), ZoneInfo(zone)).astimezone(dt.timezone.utc)
    final = dt.datetime.combine(back, dt.time(hh, mm), ZoneInfo(zone)).astimezone(dt.timezone.utc)
    while now < final:
        assert R.newest_session(market, now) == last, now
        now += dt.timedelta(hours=1)
    assert R.newest_session(market, final - dt.timedelta(minutes=1)) == last
    assert R.newest_session(market, final) == back


# ---------------------------------------------------------------------------
# the four days, end to end
# ---------------------------------------------------------------------------

@pytest.fixture
def site(tmp_path, monkeypatch, freeze_now):
    """The real due check and the real run, over one folder standing in for
    main's public/data/momentum. `wake(now)` is one timer: it returns the run's
    exit code, or None when nothing was due. `download(now)` is Yahoo."""
    out, picked = tmp_path / "momentum", tmp_path / "github_output"
    out.mkdir()
    for other in ("nasdaq", "crypto"):              # never due: this is about the ASX
        (out / f"{other}.json").write_text('{"generated_at": "2099-01-01T00:00:00Z"}')
    tape = {t: _bars("asx", "2026-12-30", seed) for t, seed in SEEDS.items()}
    s = types.SimpleNamespace(tape=tape, raw=lambda: (out / "asx.json").read_text(encoding="utf-8"))
    s.file = lambda: json.loads(s.raw())

    def download(now):                              # what has traded by `now`, Sydney time
        day = pd.Timestamp(now.astimezone(ZoneInfo("Australia/Sydney")).date())
        return {t: f[f.index <= day] for t, f in tape.items()}

    def wake(now):
        picked.write_text("")
        assert due.main(["--dir", str(out), "--now", now.isoformat()]) == 0
        if picked.read_text() != "market=asx\n":
            return None
        freeze_now(R, now)
        freeze_now(R.sdata, now)
        monkeypatch.setattr(R.sdata, "download", lambda tickers, **kw: s.download(now))
        return R.main(["--market", "asx"])

    s.download, s.wake = download, wake
    monkeypatch.setenv("GITHUB_OUTPUT", str(picked))
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(R, "OUT_DIR", out)
    monkeypatch.setattr(R.suniverse, "load_universe", lambda market: ROWS)
    return s


def _walk(site):
    """A timer every quarter hour from Thursday's close to Wednesday's: the runs
    it started as (day, exit code, file left), and the stamp on the page at each."""
    runs, stamps, now = [], [], Z("2026-12-24T05:45Z")
    while now <= Z("2026-12-30T05:45Z"):
        rc = site.wake(now)
        if rc is not None:
            runs.append((now.date().isoformat(), rc, site.file()))
        stamps.append((site.file()["generated_at"], now.isoformat()))
        now += dt.timedelta(minutes=15)
    return runs, stamps


def test_over_a_four_day_close_each_weekday_is_screened_once(site):
    runs, _ = _walk(site)
    assert [(day, rc) for day, rc, _ in runs] == [
        ("2026-12-24", 0), ("2026-12-25", 0), ("2026-12-28", 0), ("2026-12-29", 0), ("2026-12-30", 0)]
    thu, fri, mon, tue, _ = (doc for _, _, doc in runs)
    assert [d["last_closed_bar"] for d in (thu, fri, mon, tue)] == ["2026-12-24"] * 3 + ["2026-12-29"]
    names = [r["symbol"] for r in thu["results"]]
    assert sorted(names) == ["AAA", "BBB"] and names == [r["symbol"] for r in mon["results"]], \
        "Monday's file is Thursday's list"
    # the published age is the plain count of days, not the limit's
    assert [{r["data_age_days"] for r in d["results"]} for d in (thu, fri, mon)] == [{0}, {1}, {4}]


def _page_says(asked):
    """momentum.js's own staleOf for each (stamp on the page, now): why the ASX
    list is old, or None."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node on this machine (GitHub's runners have it)")
    code = r"""
      const src = require("fs").readFileSync(process.argv[1], "utf8");
      const fn = (name) => {                        // the parser finds the function's end
        const a = src.indexOf(`function ${name}(`);
        for (let b = src.indexOf("}", a); b > 0; b = src.indexOf("}", b + 1)) {
          try { new Function(src.slice(a, b + 1)); return src.slice(a, b + 1); } catch (_) { /* longer */ }
        }
      };
      const limits = src.match(/const STALE_WEEKDAY_H = [\s\S]*?const BAR_24_7 = .*\n/)[0];
      const staleOf = new Function("fmtMelb", `${limits}${fn("weekdayHours")}\n${fn("staleOf")}\nreturn staleOf;`)(String);
      const asked = JSON.parse(require("fs").readFileSync(0, "utf8"));
      console.log(JSON.stringify(asked.map(([at, now]) => staleOf({ generated_at: at }, "asx", Date.parse(now)))));
    """
    said = subprocess.run([node, "-e", code, str(PAGE)], input=json.dumps(asked),
                          capture_output=True, text=True, timeout=60)
    assert said.returncode == 0, said.stderr
    return json.loads(said.stdout)


def test_and_the_page_never_calls_that_list_stale(site):
    """Asked every quarter hour about the file then on the site."""
    _, stamps = _walk(site)
    verdicts = _page_says(stamps)
    assert len(verdicts) == len(stamps) > 500
    assert [(at, now, v) for (at, now), v in zip(stamps, verdicts) if v is not None] == []


# ---------------------------------------------------------------------------
# a real outage
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("last", [None, "2026-12-23"], ids=["a blocked download", "nothing since Wednesday"])
def test_a_monday_with_nothing_to_screen_still_keeps_the_last_good_file(site, last):
    """No bars at all, or none from Thursday, when the ASX did trade: nothing is
    written, and the next timer tries again until the bars are back."""
    assert site.wake(Z("2026-12-25T06:16Z")) == 0
    good, yahoo = site.raw(), site.download
    R.sdata._cache_path("momentum-asx").unlink()    # no earlier copy to fall back on
    site.download = lambda now: {t: f[f.index <= last] for t, f in site.tape.items()} if last else {}
    assert [site.wake(Z(f"2026-12-28T{at}Z")) for at in ("06:16", "06:46")] == [3, 3]
    assert site.raw() == good
    site.download = yahoo
    assert site.wake(Z("2026-12-28T07:16Z")) == 0 and site.wake(Z("2026-12-28T07:46Z")) is None


@pytest.mark.parametrize("cached", [True, False], ids=["Thursday's bars cached", "nothing cached"])
def test_a_download_blocked_on_the_first_day_back_is_not_hidden(site, cached):
    """Tue 29 Dec is a real session. Thursday's bars are still in the cache, but a
    new stamp on them would show a missed session as a fresh list: the file stays
    as it was, every timer tries again, and that night the page says STALE."""
    assert site.wake(Z("2026-12-28T06:16Z")) == 0
    monday, stamp, yahoo = site.raw(), site.file()["generated_at"], site.download
    if not cached:
        R.sdata._cache_path("momentum-asx").unlink()
    site.download = lambda now: {}
    assert [site.wake(Z(f"2026-12-29T{at}Z")) for at in ("06:16", "06:46", "12:41")] == [3, 3, 3]
    assert site.raw() == monday
    site.download = yahoo
    assert site.wake(Z("2026-12-29T15:41Z")) == 0 and site.wake(Z("2026-12-29T18:41Z")) is None
    assert site.file()["last_closed_bar"] == "2026-12-29"
    assert "weekday hours ago" in (_page_says([(stamp, "2026-12-29T12:41:00Z")])[0] or "")
