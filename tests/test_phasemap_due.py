"""scripts/phasemap_due.py and phasemap_due.yml -- one market's PhaseMap scan
soon after its close, started once and never while another is going.

These drive the shipped functions and run the workflow's own shell. Nothing
reads the live public/data files or the clock: every case carries its instant.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest
import yaml

from tests.test_bare_python_jobs import _imports, _module_file, bare_python_scripts
from tests.test_phasemap_workflow import expr

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "phasemap_due.py"
WFDIR = ROOT / ".github" / "workflows"

_spec = importlib.util.spec_from_file_location("phasemap_due", SCRIPT)
due = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(due)


def Z(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def D(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def _run(market, at, status="completed", conclusion="success"):
    return {"display_title": due.TITLE.format(market), "created_at": at,
            "status": status, "conclusion": conclusion}


# 22 Dec 2026, the day this was written for: NASDAQ still read to Friday.
FOUND = {"asx": D("2026-12-21"), "nasdaq": D("2026-12-18"), "crypto": D("2026-12-20")}


# ---------------------------------------------------------------------------
# the newest bar there is, and the minute it can be read
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("market, now, bar, ready", [
    # the minute before and the minute of bar-final
    ("asx", "2026-12-22T05:44:59Z", "2026-12-21", "2026-12-21T05:45:00Z"),
    ("asx", "2026-12-22T05:45:00Z", "2026-12-22", "2026-12-22T05:45:00Z"),
    ("nasdaq", "2026-12-22T21:29:59Z", "2026-12-21", "2026-12-21T21:30:00Z"),
    ("nasdaq", "2026-12-22T21:30:00Z", "2026-12-22", "2026-12-22T21:30:00Z"),
    ("crypto", "2026-12-22T07:59:59Z", "2026-12-20", "2026-12-21T08:00:00Z"),
    ("crypto", "2026-12-22T08:00:00Z", "2026-12-21", "2026-12-22T08:00:00Z"),
    # the weekend owes Friday; crypto has a day of its own every day
    ("asx", "2026-12-20T12:00:00Z", "2026-12-18", "2026-12-18T05:45:00Z"),
    ("asx", "2026-12-21T03:00:00Z", "2026-12-18", "2026-12-18T05:45:00Z"),
    ("nasdaq", "2026-12-20T12:00:00Z", "2026-12-18", "2026-12-18T21:30:00Z"),
    ("crypto", "2026-12-20T12:00:00Z", "2026-12-19", "2026-12-20T08:00:00Z"),
    # Christmas Day (Fri) and the Boxing Day holiday (Mon 28 Dec, ASX only)
    ("asx", "2026-12-25T10:00:00Z", "2026-12-24", "2026-12-24T05:45:00Z"),
    ("asx", "2026-12-28T10:00:00Z", "2026-12-24", "2026-12-24T05:45:00Z"),
    ("asx", "2026-12-29T06:15:00Z", "2026-12-29", "2026-12-29T05:45:00Z"),
    ("nasdaq", "2026-12-25T22:00:00Z", "2026-12-24", "2026-12-24T21:30:00Z"),
    ("nasdaq", "2026-12-28T22:00:00Z", "2026-12-28", "2026-12-28T21:30:00Z"),
    ("crypto", "2026-12-25T10:00:00Z", "2026-12-24", "2026-12-25T08:00:00Z"),
    # Sydney's clocks go back on 4 Apr 2027 and forward on 3 Oct
    ("asx", "2027-04-01T07:00:00Z", "2027-04-01", "2027-04-01T05:45:00Z"),
    ("asx", "2027-04-05T06:44:59Z", "2027-04-02", "2027-04-02T05:45:00Z"),
    ("asx", "2027-04-05T07:00:00Z", "2027-04-05", "2027-04-05T06:45:00Z"),
    ("asx", "2027-10-01T07:00:00Z", "2027-10-01", "2027-10-01T06:45:00Z"),
    ("asx", "2027-10-04T06:00:00Z", "2027-10-04", "2027-10-04T05:45:00Z"),
    # New York's go forward on 14 Mar 2027 and back on 7 Nov
    ("nasdaq", "2027-03-12T22:00:00Z", "2027-03-12", "2027-03-12T21:30:00Z"),
    ("nasdaq", "2027-03-15T20:45:00Z", "2027-03-15", "2027-03-15T20:30:00Z"),
    ("nasdaq", "2027-11-05T20:45:00Z", "2027-11-05", "2027-11-05T20:30:00Z"),
    ("nasdaq", "2027-11-08T20:45:00Z", "2027-11-05", "2027-11-05T20:30:00Z"),
    ("nasdaq", "2027-11-08T21:45:00Z", "2027-11-08", "2027-11-08T21:30:00Z"),
])
def test_the_newest_bar_and_the_minute_it_is_ready(market, now, bar, ready):
    assert due.newest_bar(market, Z(now)) == (D(bar), Z(ready))


def test_the_gate_asks_what_the_scan_itself_asks():
    """One clock: a second table here could start a scan phasemap.run then
    refuses to do, or leave a market it would have scanned."""
    from phasemap import run
    from phasemap.data import session
    assert due.newest_bar.__code__ is session.newest_bar.__code__
    assert due.MARKETS == run.MARKETS
    src = SCRIPT.read_text(encoding="utf-8").split('"""', 2)[2]
    for typed in ("Australia/", "America/", "16", "BAR_FINAL", "HOLIDAYS"):
        assert typed not in src, typed


# ---------------------------------------------------------------------------
# which market, and how often
# ---------------------------------------------------------------------------

def test_the_day_it_was_written_for():
    assert due.pick(FOUND, [], Z("2026-12-21T21:46:00Z"))[0] == "nasdaq"
    assert due.pick(FOUND, [], Z("2026-12-22T06:16:00Z"))[0] == "asx"
    assert due.pick(FOUND, [], Z("2026-12-22T08:16:00Z"))[0] == "crypto"
    done = {"asx": D("2026-12-22"), "nasdaq": D("2026-12-21"), "crypto": D("2026-12-21")}
    market, lines = due.pick(done, [], Z("2026-12-22T10:46:00Z"))
    assert market is None and lines[-1] == "nothing to start"
    assert sum("up to date" in ln for ln in lines) == 3


def test_two_tries_a_session_then_the_nightly():
    now, tries = Z("2026-12-22T07:16:00Z"), []
    owed = dict(FOUND, nasdaq=D("2026-12-21"))
    for made in range(3):
        market, lines = due.pick(owed, tries, now)
        assert market == ("asx" if made < 2 else None), lines
        tries.append(_run("asx", f"2026-12-22T06:{16 + 30 * made}:00Z",
                          conclusion=("failure", "cancelled", "success")[made]))
    assert any(ln.startswith("asx") and "left to the nightly" in ln for ln in lines)
    # the next session starts again from none
    assert due.pick(owed, tries[:2], Z("2026-12-23T06:16:00Z"))[0] == "asx"


def test_only_this_markets_own_after_close_runs_use_up_its_tries():
    now, at = Z("2026-12-22T07:16:00Z"), "2026-12-22T06:16:00Z"
    others = [_run("nasdaq", at), _run("crypto", at),
              dict(_run("asx", at), display_title="PhaseMap nightly scan"),
              dict(_run("asx", at), display_title="PhaseMap by hand - asx"),
              _run("asx", "2026-12-22T05:44:59Z")]          # before the bar was final
    assert due.pick(FOUND, others * 2, now)[0] == "asx"
    undated = [dict(_run("asx", at), created_at=None)] * 2
    assert due.pick(dict(FOUND, nasdaq=D("2026-12-21")), undated, now)[0] is None


@pytest.mark.parametrize("status", ["queued", "in_progress", "waiting", "pending", "requested"])
@pytest.mark.parametrize("title", ["PhaseMap nightly scan", "PhaseMap after the close - crypto"])
def test_nothing_is_started_while_a_run_is_queued_or_going(status, title):
    going = [{"display_title": title, "created_at": "2026-12-22T06:00:00Z", "status": status}]
    market, lines = due.pick(FOUND, going + [_run("nasdaq", "2026-12-21T21:46:00Z")],
                             Z("2026-12-22T06:16:00Z"))
    assert market is None and f"is {status}: nothing is started" in lines[-1]


def test_a_list_of_runs_that_cannot_be_read_starts_nothing_and_says_so(tmp_path):
    f = tmp_path / "runs.json"
    for junk in (None, "", "<html>", "[]", '{"message": "rate limited"}',
                 '{"workflow_runs": null}', '{"workflow_runs": [7]}'):
        if junk is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(junk, encoding="utf-8")
        assert due.read_runs(f) is None, junk
    market, lines = due.pick(FOUND, None, Z("2026-12-22T06:16:00Z"))
    assert market is None and lines[-1].startswith("::warning::")
    # with nothing owed there is nothing to warn about
    done = dict.fromkeys(due.MARKETS, D("2026-12-24"))
    assert due.pick(done, None, Z("2026-12-22T06:16:00Z"))[1][-1] == "nothing to start"


def test_a_market_that_keeps_failing_does_not_hold_up_one_that_just_closed():
    stuck = dict(FOUND, crypto=D("2026-12-21"))
    assert due.pick(stuck, [], Z("2026-12-22T05:30:00Z"))[0] == "nasdaq"
    assert due.pick(stuck, [], Z("2026-12-22T06:16:00Z"))[0] == "asx"
    # ...and it has the gaps
    stuck["asx"] = D("2026-12-22")
    assert due.pick(stuck, [], Z("2026-12-22T06:46:00Z"))[0] == "nasdaq"


@pytest.mark.parametrize("body", [None, "{not json", "[]", "{}", '{"as_of": null}',
                                  '{"as_of": "soon"}', '{"as_of": 20261222}'])
def test_a_missing_or_unreadable_file_is_owed_a_scan(tmp_path, body):
    folder = tmp_path / "public" / "data" / "phasemap" / "asx"
    folder.mkdir(parents=True)
    if body is not None:
        (folder / "latest.json").write_text(body, encoding="utf-8")
    assert due.read_as_of(tmp_path) == dict.fromkeys(due.MARKETS)
    market, lines = due.pick(dict(FOUND, asx=None), [], Z("2026-12-22T06:16:00Z"))
    assert market == "asx" and "(no readable file)" in lines[0]


# ---------------------------------------------------------------------------
# whole weeks on cron-job.org's ladder
# ---------------------------------------------------------------------------

def _weeks(first: str, days: int, scan_min=25, fails=()):
    """[(instant, market)] started over `days` from `first`: a wake-up a minute
    after every rung (06:15-10:45 and 20:15-23:45 UTC, Mon-Fri), each scan done
    after `scan_min` minutes, the nightly of all three landing at 16:46 every
    day, a market in `fails` never publishing."""
    as_of = {m: due.newest_bar(m, Z(f"{first}T00:00:00Z"))[0] for m in due.MARKETS}
    runs, going, started = [], None, []
    for minute in range(0, days * 24 * 60, 30):
        now = Z(f"{first}T00:16:00Z") + dt.timedelta(minutes=minute)
        hour = now.hour + now.minute / 60
        if f"{now:%H:%M}" == "16:46":
            as_of |= {m: due.newest_bar(m, now)[0] for m in due.MARKETS if m not in fails}
        if now.weekday() > 4 or not (6.2 < hour < 10.8 or 20.2 < hour < 23.8):
            continue
        if going and (now - going[0]).total_seconds() >= scan_min * 60:
            at, market, bar = going
            runs[0]["status"], going = "completed", None
            if market not in fails:
                as_of[market] = bar
        market, _ = due.pick(as_of, runs, now)
        if market:
            assert going is None, "started while another was going"
            going = (now, market, due.newest_bar(market, now)[0])
            runs.insert(0, _run(market, f"{now:%Y-%m-%dT%H:%M:%SZ}", status="in_progress"))
            started.append((now, market))
    return started


@pytest.mark.parametrize("monday", ["2027-01-11", "2026-07-06"])      # summer and winter time
@pytest.mark.parametrize("scan_min", [5, 25, 55])
def test_each_market_is_scanned_once_a_session_within_half_an_hour(monday, scan_min):
    started = _weeks(monday, 7, scan_min)
    for market in due.MARKETS:
        mine = [at for at, m in started if m == market]
        assert len({at.date() for at in mine}) == len(mine) == 5, (market, mine)
        waits = [(at - due.newest_bar(market, at)[1]).total_seconds() / 60 for at in mine]
        # a 55-minute ASX scan can still be going at crypto's first rung
        assert max(waits) <= (31 if scan_min < 55 else 61), (market, waits)


def test_a_shut_day_starts_no_scan():
    started = [(f"{at:%d}", m) for at, m in _weeks("2026-12-21", 12)]
    days = {m: [d for d, got in started if got == m] for m in due.MARKETS}
    assert days["asx"] == ["21", "22", "23", "24", "29", "30", "31"]     # not 25, 28 Dec, 1 Jan
    assert days["nasdaq"] == ["21", "22", "23", "24", "28", "29", "30", "31"]
    assert days["crypto"] == ["21", "22", "23", "24", "25", "28", "29", "30", "31", "01"]


def test_a_dead_market_costs_two_starts_a_session_and_no_other_market_a_minute():
    healthy, sick = (_weeks("2027-01-11", 7, fails=f) for f in ((), ("nasdaq",)))
    assert [s for s in sick if s[1] != "nasdaq"] == [s for s in healthy if s[1] != "nasdaq"]
    tries = [at.date() for at, m in sick if m == "nasdaq"]
    assert len(tries) == due.AFTER_CLOSE_MAX_TRIES * 5 and max(map(tries.count, tries)) == 2


# ---------------------------------------------------------------------------
# the command the workflow runs
# ---------------------------------------------------------------------------

def _checkout(tmp_path, as_of):
    for m, day in as_of.items():
        d = tmp_path / "public" / "data" / "phasemap" / m
        d.mkdir(parents=True)
        (d / "latest.json").write_text(json.dumps({"as_of": day.isoformat()}), encoding="utf-8")
    (tmp_path / "runs.json").write_text('{"workflow_runs": []}', encoding="utf-8")


@pytest.mark.parametrize("now, line", [("2026-12-22T06:16:00Z", "market=asx\n"),
                                       ("2026-12-21T07:59:00Z", "market=\n")])
def test_the_command_needs_no_installed_package_and_hands_over_one_market(tmp_path, now, line):
    """-S -I: no site-packages and nothing off the path, the runner's python3
    before any install. Run, not read: an import inside a function counts too."""
    _checkout(tmp_path, FOUND)
    out = tmp_path / "out"
    p = subprocess.run([sys.executable, "-S", "-I", str(SCRIPT), "--root", str(tmp_path),
                        "--runs", str(tmp_path / "runs.json"), "--now", now],
                       cwd=tmp_path, env={"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(out)},
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert out.read_text(encoding="utf-8") == line
    assert p.stdout.isascii() and [ln.split()[0] for ln in p.stdout.splitlines()][:3] == list(due.MARKETS)


# ---------------------------------------------------------------------------
# phasemap_due.yml
# ---------------------------------------------------------------------------

def _wf(name):
    wf = yaml.safe_load((WFDIR / name).read_text(encoding="utf-8"))
    return wf, wf.get("on", wf.get(True))


def _step(name):
    return next(s for s in _wf("phasemap_due.yml")[0]["jobs"]["due"]["steps"] if s.get("name") == name)


def test_the_workflow_wakes_after_every_digest_run_and_installs_nothing():
    wf, on = _wf("phasemap_due.yml")
    assert on["workflow_run"] == {"workflows": [_wf("morning_plays.yml")[0]["name"]],
                                  "types": ["completed"], "branches": ["main"]}
    assert "workflow_dispatch" in on and "schedule" not in on
    assert wf["permissions"] == {"contents": "read", "actions": "write"}
    assert wf["concurrency"] == {"group": "phasemap-due", "cancel-in-progress": False}
    (job,) = wf["jobs"].values()
    assert job["timeout-minutes"] <= 10 and "if" not in job
    (checkout,) = [s for s in job["steps"] if "uses" in s]
    assert (checkout["uses"], checkout["with"]) == ("actions/checkout@v5", {"ref": "main"})
    assert bare_python_scripts()["scripts/phasemap_due.py"] == "phasemap_due.yml::due"


@pytest.mark.parametrize("lands", range(4))
def test_a_scan_that_lands_while_the_gate_reads_is_not_started_again(tmp_path, monkeypatch, lands):
    """The job's steps in the file's own order, with the ASX scan going until just
    before step `lands`: GitHub's list says so, main has its file from then on."""
    now, out = "2026-12-22T06:46:00Z", tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    done = {m: due.newest_bar(m, Z(now))[0] for m in due.MARKETS}
    for i, step in enumerate(_wf("phasemap_due.yml")[0]["jobs"]["due"]["steps"][:3]):
        landed = i >= lands
        if step.get("uses", "").startswith("actions/checkout@"):
            _checkout(tmp_path, done if landed else dict(done, asx=D("2026-12-21")))
        elif "gh api" in step["run"]:
            going = _run("asx", "2026-12-22T06:16:00Z", "completed" if landed else "in_progress")
            (tmp_path / "list").write_text(json.dumps({"workflow_runs": [going]}), encoding="utf-8")
        else:
            assert "scripts/phasemap_due.py" in step["run"]
            due.main(["--runs", str(tmp_path / "list"), "--root", str(tmp_path), "--now", now])
    assert out.read_text(encoding="utf-8") == "market=\n"


def test_it_is_outside_the_book_writers_queue_and_the_watchdog():
    """It writes nothing, so it needs no must-change gate and no run probe; the
    PhaseMap files it is for have both."""
    from scanner import config
    text = (WFDIR / "phasemap_due.yml").read_text(encoding="utf-8")
    assert "phasemap_due.yml" not in config.WATCHDOG_RUNS and "phasemap.yml" in config.WATCHDOG_RUNS
    assert "group: scan" not in text and "git push" not in text and "push_paths" not in text


def test_what_it_starts_is_a_run_phasemap_yml_accepts_and_the_gate_can_count():
    wf, on = _wf("phasemap.yml")
    inputs = on["workflow_dispatch"]["inputs"]
    assert set(due.MARKETS) < set(inputs["market"]["options"])
    assert (inputs["after_close"]["type"], inputs["after_close"]["default"]) == ("boolean", False)
    for m in due.MARKETS:
        assert expr(wf["run-name"], "workflow_dispatch", market=m, after_close=True) == due.TITLE.format(m)
    titles = {due.TITLE.format(m) for m in due.MARKETS}
    assert expr(wf["run-name"], "schedule") == "PhaseMap nightly scan" not in titles
    assert expr(wf["run-name"], "workflow_dispatch", market="asx", after_close=False) \
        == "PhaseMap by hand - asx" not in titles
    # the nightly still scans everything and confluence.yml still finds it
    assert on["schedule"] == [{"cron": "30 8 * * *"}]
    assert _wf("confluence.yml")[1]["workflow_run"]["workflows"] == [wf["name"]] == ["PhaseMap nightly scan"]


def _shell(tmp_path, step, stubs, **env):
    for name, body in {"sleep": "", **stubs}.items():
        (tmp_path / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r", "T": str(tmp_path),
           "RUNNER_TEMP": str(tmp_path), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), **env}
    p = subprocess.run(["bash", "-e", "-c", _step(step)["run"]], cwd=tmp_path, env=env,
                       capture_output=True, text=True)
    log = tmp_path / "calls"
    return p.returncode, p.stdout, log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("gh, seen", [("echo '{}'", "{}"), ("echo '{\"half'; exit 1", "no file")])
def test_the_gate_step_hands_over_githubs_answer_or_none_at_all(tmp_path, gh, seen):
    assert _shell(tmp_path, "PhaseMap's recent runs", {
        "gh": f'echo "gh $*" >> "$T/calls"; {gh}'})[:2] == (0, "")
    assert _step("PhaseMap's recent runs")["env"] == {"GH_TOKEN": "${{ github.token }}"}
    python3 = 'echo "$@" >> "$T/calls"; if [ -e "$3" ]; then cat "$3"; else echo "no file"; fi'
    rc, out, calls = _shell(tmp_path, "Which market is due", {"python3": python3})
    assert (rc, out.strip()) == (0, seen)
    assert calls == ["gh api repos/o/r/actions/workflows/phasemap.yml/runs?per_page=100",
                     f"scripts/phasemap_due.py --runs {tmp_path}/phasemap_runs.json"]
    assert (tmp_path / "summary").read_text().strip() == seen
    assert _shell(tmp_path, "Which market is due", {"python3": "exit 1"})[0] == 1, \
        "tee must not hide a crash"


@pytest.mark.parametrize("refused, rc", [(0, 0), (2, 0), (3, 1)])
def test_the_start_is_tried_three_times_and_a_lost_one_is_red(tmp_path, refused, rc):
    step = _step("Start PhaseMap for that market")
    assert step["if"] == "steps.due.outputs.market != ''"
    assert step["env"]["MARKET"] == "${{ steps.due.outputs.market }}"
    gh = f'echo "$@" >> "$T/calls"; [ "$(wc -l < "$T/calls")" -gt {refused} ]'
    got, out, calls = _shell(tmp_path, "Start PhaseMap for that market", {"gh": gh}, MARKET="asx")
    assert got == rc and ("::error::" in out) is bool(rc)
    assert calls == ["workflow run phasemap.yml --repo o/r --ref main -f market=asx "
                     "-f after_close=true"] * min(refused + 1, 3)


# ---------------------------------------------------------------------------
# nothing that trades reads any of it
# ---------------------------------------------------------------------------

def test_nothing_in_the_trade_path_reads_a_phasemap_file():
    """The scan, the bot and the kill switch, with everything they import: what
    PhaseMap publishes, and when, can move no trade. (scanner/config.py names
    phasemap.yml once, for the watchdog.)"""
    import ast
    todo = [_module_file(m) for m in ("scanner.run", "scanner.broker.vivek_run",
                                      "scanner.broker.vivek_bot", "scanner.broker.kill_switch")]
    seen, reads = set(), []
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        for name, _ in _imports(path):
            if name.split(".")[0] in ("scanner", "scripts", "phasemap") and _module_file(name):
                todo.append(_module_file(name))
        reads += [f"{path.name}:{n.lineno}" for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                  if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and "phasemap" in n.value and path.name != "config.py"]
    assert {"scan.py", "vivek.py", "vivek_bot.py", "time_stop.py"} <= {p.name for p in seen}
    assert not reads and not [p for p in seen if "phasemap" in p.parts[len(ROOT.parts):]], reads
