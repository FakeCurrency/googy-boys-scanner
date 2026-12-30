"""best_buys.yml -- its own invariants, and the omissions that are DECISIONS.

The repo-wide workflow invariants already apply automatically, because
`tests/test_workflow_hardening.py` globs `.github/workflows/*.yml`: valid shell
in every `run:`, one pathspec per `git add`, a swallowed `git add` paired with a
must-change gate, a declared `permissions:` block, and the reviewed `actions/*`
set. `tests/test_push_paths.py` holds the push line.

What is pinned HERE is what is specific to this lens, plus the things it
deliberately does NOT do. An absence that is not pinned reads as an oversight
to the next person, and gets "fixed".
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zoneinfo

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
WFDIR = ROOT / ".github" / "workflows"
WF = WFDIR / "best_buys.yml"
KICK = ROOT / ".github" / "best-buys-kick"
SRC = WF.read_text(encoding="utf-8")
DOC = yaml.safe_load(SRC)
JOB = DOC["jobs"]["best_buys"]
# PyYAML parses a bare `on:` key as the boolean True.
ON = DOC.get("on") or DOC[True]
MARKETS = ("asx", "nasdaq")

needs_shell = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("timeout")),
                                 reason="bash and timeout are needed")


def _step(**match):
    key, value = next(iter(match.items()))
    return next(s for s in JOB["steps"] if s.get(key) == value)


def _gate():
    spec = importlib.util.spec_from_file_location(
        "best_buys_due", ROOT / "scripts" / "best_buys_due.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# shape
# ---------------------------------------------------------------------------

def test_it_is_one_job_named_for_the_lens():
    assert DOC["name"] == "Best buys scan"
    assert list(DOC["jobs"]) == ["best_buys"]
    names = [yaml.safe_load(p.read_text(encoding="utf-8")).get("name")
             for p in WFDIR.glob("*.yml")]
    assert names.count("Best buys scan") == 1, "workflow_run matches on names: keep them unique"


def test_it_has_its_own_concurrency_group_and_is_not_in_the_scan_mutex():
    """`group: scan` is the paper-book mutex. This lens writes no book, so it
    has no business in that queue: GitHub keeps only ONE pending run per group
    and cancels the previously-pending one, so joining it would start evicting
    scans. It would also make this workflow a member that
    test_workflow_mutex.py requires in close_position.yml's watch list."""
    assert JOB.get("concurrency") is None, "the group belongs at workflow level here"
    assert DOC["concurrency"]["group"] == "best_buys"
    assert DOC["concurrency"]["cancel-in-progress"] is False, (
        "cancelling in progress would drop a market's only scan of the day")


def test_it_declares_least_privilege_and_a_timeout():
    assert DOC["permissions"] == {"contents": "write"}
    assert JOB.get("permissions") is None
    assert isinstance(JOB.get("timeout-minutes"), int), (
        "an unbounded job holds a runner for six hours and, holding this "
        "group, stalls every later refresh rather than only itself")


def test_it_needs_no_secret_and_hands_none_to_any_step():
    """It reads public prices and pushes with the checkout's own credential. A
    secret in this file would be one more on a job nobody trades off."""
    assert "secrets." not in SRC
    assert "github.token" not in SRC and "GITHUB_TOKEN" not in SRC
    for step in JOB["steps"]:
        for key, value in (step.get("env") or {}).items():
            assert "secret" not in str(value).lower(), key


def test_the_actions_are_the_reviewed_ones():
    uses = [s["uses"] for s in JOB["steps"] if s.get("uses")]
    assert uses == ["actions/checkout@v5", "actions/setup-python@v6",
                    "actions/cache/restore@v5", "actions/cache/save@v5"]
    assert "ref" not in (JOB["steps"][0].get("with") or {}), (
        "only a `scan`-group writer checks out the branch tip; this one "
        "re-applies its own files through push_paths.sh")
    setup = _step(uses="actions/setup-python@v6")["with"]
    assert setup == {"python-version": "3.12", "cache": "pip"}
    install = _step(name="Install dependencies")["run"]
    assert install.strip() == "pip install -r requirements.txt", "production pins only"


# ---------------------------------------------------------------------------
# the gate
# ---------------------------------------------------------------------------

def test_no_scheduled_run_picks_its_market_off_the_cron_string():
    """2026-09-23: a cron was DROPPED by GitHub's scheduler -- no run, no
    failure, nothing to retry. The market is a property of the DATA: the gate
    reads main's files and names the one that is due."""
    assert "github.event.schedule" not in SRC
    assert _step(id="scan")["env"]["MARKET"] == "${{ steps.due.outputs.market }}"


def test_every_step_after_the_gate_is_skipped_when_nothing_is_due():
    """A no-op wake-up must stop before `pip install`: the piggyback fires ~18
    times a weekday and all but two of them find nothing due."""
    names = [s.get("id") or s.get("name") or s.get("uses") for s in JOB["steps"]]
    gate = names.index("due")
    assert gate == 1 and JOB["steps"][0]["uses"].startswith("actions/checkout"), names
    assert "if" not in JOB["steps"][gate], "the gate itself always runs"
    for step in JOB["steps"][gate + 1:]:
        cond = step.get("if", "")
        label = step.get("name") or step.get("uses")
        if step.get("name") == "Commit and push":
            # gated transitively: it needs the screen's published=true
            assert "steps.scan.outputs.published == 'true'" in cond, label
            continue
        assert cond == "steps.due.outputs.market != ''", label


def test_the_gate_reads_main_as_it_is_NOW_and_runs_before_any_install():
    """A run that waited behind the previous one was created at an older SHA;
    its checkout would call a market due that was published minutes ago."""
    body = _step(id="due")["run"]
    assert "git fetch --quiet --depth=1 origin main" in body
    assert 'git show "origin/main:public/data/best_buys/$m.json"' in body
    assert "for m in asx nasdaq; do" in body, "the gate's two markets (config.BEST_BUYS_MARKETS)"
    assert "python3 scripts/best_buys_due.py" in body, (
        "the gate runs on the runner's python3, before setup-python/pip")
    assert "set -euo pipefail" in body, "`| tee` would otherwise hide a gate failure"
    assert _gate().MARKETS == MARKETS


def test_nothing_from_the_event_enters_a_run_block_as_code():
    """Inputs, the event name and step outputs reach bash through `env` only.
    Pasted into a run block with ${{ }}, a quote or a `;` would be run by the
    shell; through env it is only ever a value (the 2026-07-20 security pass)."""
    for step in JOB["steps"]:
        assert "${{" not in step.get("run", ""), step.get("name")
    assert _step(id="due")["env"] == {"EVENT": "${{ github.event_name }}",
                                      "ASKED": "${{ inputs.market }}"}
    assert _step(id="scan")["env"] == {"MARKET": "${{ steps.due.outputs.market }}",
                                       "DRY_RUN": "${{ inputs.dry_run }}"}
    assert _step(name="Commit and push")["env"] == {"MARKET": "${{ steps.scan.outputs.market }}",
                                                    "WEEKLY": "${{ steps.scan.outputs.weekly }}"}
    inputs = ON["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"market", "dry_run"}
    assert inputs["market"]["type"] == "choice"
    assert inputs["market"]["options"] == ["asx", "nasdaq", "auto"]
    assert inputs["dry_run"]["type"] == "boolean" and inputs["dry_run"]["default"] is False


def _run_gate(tmp_path, *, event, asked="", kick=None, fetch_rc=0, stamp=None):
    """The gate step, run for real against a stub git and a kick file of the
    test's own. `stamp` is the generated_at main's two lists carry (None = no
    file on main)."""
    body = _step(id="due")["run"]
    work = tmp_path / "work"
    (work / ".github").mkdir(parents=True)
    (work / "scripts").mkdir()
    if kick is not None:
        (work / ".github" / "best-buys-kick").write_text(kick, encoding="utf-8")
    real = str(ROOT / "scripts" / "best_buys_due.py")
    shim = (f"import runpy, sys\nsys.argv[0] = {real!r}\n"
            f"runpy.run_path(sys.argv[0], run_name='__main__')\n")
    (work / "scripts" / "best_buys_due.py").write_text(shim, encoding="utf-8")
    show = "exit 1" if stamp is None else f"echo '{json.dumps({'generated_at': stamp})}'"
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, text in {
        "git": f'case "$1" in fetch) exit {fetch_rc};; show) {show};; *) exit 2;; esac',
        "python3": f'exec "{sys.executable}" "$@"',
    }.items():
        (stubs / name).write_text(f"#!/usr/bin/env bash\n{text}\n", encoding="utf-8")
        (stubs / name).chmod(0o755)
    out = tmp_path / "output"
    r = subprocess.run(["bash", "-e", "-c", body], cwd=work, capture_output=True, text=True,
                       timeout=60, env={**os.environ, "RUNNER_TEMP": str(tmp_path),
                                        "GITHUB_OUTPUT": str(out),
                                        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
                                        "EVENT": event, "ASKED": asked,
                                        "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"})
    written = out.read_text(encoding="utf-8").strip() if out.exists() else None
    return r, written


def _now() -> str:
    # A day ahead: "fresh" whatever instant the gate's own clock is read at.
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat()


@needs_shell
@pytest.mark.parametrize("fetch_rc", [0, 128])
def test_a_failed_fetch_does_not_turn_a_wake_up_red(tmp_path, fetch_rc):
    """2026-12-19: a fetch timed out after five minutes and a run went red
    before asking whether anything was due -- nothing was. The gate judges the
    files the checkout brought. Run for real: main's two lists were published
    just now, so nothing is due."""
    r, written = _run_gate(tmp_path, event="schedule", fetch_rc=fetch_rc, stamp=_now())
    assert r.returncode == 0, r.stdout + r.stderr
    assert ("::warning::fresh fetch of main failed" in r.stdout) is (fetch_rc != 0)
    assert written == "market=", "nothing is due"
    assert "picked: nothing due" in (tmp_path / "summary").read_text(encoding="utf-8")


@needs_shell
@pytest.mark.parametrize("asked", MARKETS)
def test_a_manual_dispatch_screens_the_market_it_names_with_no_due_check(tmp_path, asked):
    r, written = _run_gate(tmp_path, event="workflow_dispatch", asked=asked, stamp=_now())
    assert r.returncode == 0, r.stdout + r.stderr
    assert written == f"market={asked}"
    assert "no due check" in r.stdout


@needs_shell
@pytest.mark.parametrize("asked", ["auto", "", "crypto", "asx; touch pwned", "$(touch pwned)"])
def test_any_other_word_at_dispatch_leaves_it_to_the_gate(tmp_path, asked):
    """`auto` is the listed way to ask for it; the rest cannot come from the
    choice list, and if one ever did it is a value in a case statement."""
    r, written = _run_gate(tmp_path, event="workflow_dispatch", asked=asked, stamp=_now())
    assert r.returncode == 0, r.stdout + r.stderr
    assert written == "market=", "both lists are fresh"
    assert not (tmp_path / "work" / "pwned").exists()


@needs_shell
def test_with_no_list_on_main_an_automatic_wake_up_still_ends_green(tmp_path):
    """Missing files are due or not by the clock (a weekday session is never
    screened); either way the gate writes one of three answers and exits 0."""
    r, written = _run_gate(tmp_path, event="workflow_run", stamp=None)
    assert r.returncode == 0, r.stdout + r.stderr
    assert written in ("market=", "market=asx", "market=nasdaq")
    assert "wake-up: workflow_run" in r.stdout


# ---------------------------------------------------------------------------
# the kick file
# ---------------------------------------------------------------------------

def test_a_push_starts_it_only_from_main_and_only_for_the_kick_file():
    """A cloud session can push but cannot dispatch. The trigger is held to
    main: the run reads main's stamps and pushes to main, so a kick on a
    feature branch must not publish that branch's output there."""
    assert ON["push"] == {"branches": ["main"], "paths": [".github/best-buys-kick"]}
    assert KICK.is_file(), "the trigger names a file that must exist to be touched"


def test_the_committed_kick_file_names_a_market_or_leaves_it_to_the_gate():
    text = KICK.read_text(encoding="utf-8")
    assert text.isascii()
    words = [ln.strip() for ln in text.splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")]
    assert len(words) == 1, "one word, on its own line under the comments"
    assert words[0] in MARKETS + ("auto",), words
    assert "asx or nasdaq" in text, "the file says what its word may be"


@needs_shell
@pytest.mark.parametrize("kick, expected", [
    ("asx\n", "market=asx"),
    ("# a comment\n  # another\nnasdaq\n", "market=nasdaq"),
    ("NASDAQ\r\n", "market=nasdaq"),
    ("  asx  \n\n", "market=asx"),
    ("auto\n", "market="),
    ("", "market="),
    ("# only comments\n", "market="),
    ("crypto\n", "market="),
    ("asx\nnasdaq\n", "market="),
    ("asx; touch pwned\n", "market="),
    ("$(touch pwned)\n", "market="),
    (None, "market="),
])
def test_the_kick_word_is_validated_and_anything_else_is_the_gates_call(tmp_path, kick, expected):
    """The file is read as DATA: exactly `asx` or `nasdaq` names the market,
    with no due check. Two words, an unknown one, an empty or missing file all
    fall through to the gate, which here finds both lists fresh."""
    r, written = _run_gate(tmp_path, event="push", kick=kick, stamp=_now())
    assert r.returncode == 0, r.stdout + r.stderr
    assert written == expected
    assert not (tmp_path / "work" / "pwned").exists()
    assert ("no due check" in r.stdout) is (expected != "market=")


def test_both_case_statements_admit_exactly_the_two_markets():
    """The gate's and the screen step's. A third market is a config change, a
    gate change and a page change together, never a word typed into a file."""
    for sid in ("due", "scan"):
        arms = re.findall(r"^\s*([a-z|]+)\)", _step(id=sid)["run"], flags=re.M)
        assert arms[0] == "|".join(MARKETS), (sid, arms)
        assert not any("crypto" in a for a in arms), sid


# ---------------------------------------------------------------------------
# the wake-ups
# ---------------------------------------------------------------------------

def test_the_piggyback_rides_a_workflow_that_exists_and_is_not_githubs_cron():
    """workflow_run matches on the other workflow's `name:`; a typo is a
    trigger that silently never fires. The digest's runs are DISPATCHED by the
    external cron-job.org pinger, so they arrive even when GitHub's scheduler
    does not."""
    wr = ON["workflow_run"]
    assert wr == {"workflows": ["Morning plays (Discord)"], "types": ["completed"],
                  "branches": ["main"]}
    names = {}
    for path in WFDIR.glob("*.yml"):
        names[yaml.safe_load(path.read_text(encoding="utf-8")).get("name")] = path.name
    assert names["Morning plays (Discord)"] == "morning_plays.yml"
    mp = yaml.safe_load((WFDIR / "morning_plays.yml").read_text(encoding="utf-8"))
    assert "workflow_dispatch" in (mp.get("on") or mp[True]), (
        "the piggyback is only worth having while the digest is dispatched "
        "from outside GitHub's scheduler")


def _fires(cron: str, day: dt.date) -> list:
    """Every UTC instant on `day` a cron line fires, for the fields used here
    (minute N; hour N, a,b, */N or *; day-of-month and month *; day-of-week
    * or a-b)."""
    minute, hour, dom, month, dow = cron.split()
    assert dom == "*" and month == "*", cron
    if dow != "*":
        lo, hi = (int(x) for x in dow.split("-"))
        if not lo <= (day.isoweekday() % 7) <= hi:
            return []
    if hour == "*":
        hours = range(24)
    elif hour.startswith("*/"):
        hours = range(0, 24, int(hour[2:]))
    else:
        hours = [int(h) for h in hour.split(",")]
    return [dt.datetime(day.year, day.month, day.day, h, int(minute),
                        tzinfo=dt.timezone.utc) for h in hours]


CLOSES = {                       # market: (tz, local close hour)
    "asx": ("Australia/Sydney", 16),
    "nasdaq": ("America/New_York", 16),
}
OWN_CRONS = ("47 5,6 * * 1-5", "37 20,21 * * 1-5")


def _crons() -> list:
    return [c["cron"] for c in ON["schedule"]]


@pytest.mark.parametrize("market", MARKETS)
@pytest.mark.parametrize("probe", [dt.date(2026, 1, 14), dt.date(2026, 7, 15)])
@pytest.mark.parametrize("crons", ["all", "own"])
def test_the_crons_ALONE_still_deliver_each_market_IN_BOTH_HALVES_OF_THE_DST_YEAR(
        market, probe, crons):
    """COMPUTED against the shipped gate and the shipped crons.

    Take a Wednesday in each DST regime, stamp the market's list so it owes
    that day's close, and walk the workflow's own cron firings through
    `best_buys_due.pick`. One must pick the market within three hours of the
    instant it became due, and none may pick it before that -- a forming bar
    is never screened. The piggyback is not counted, so this holds on a day
    the external pinger is down; and it holds on the two market crons alone
    ("own"), so the backstop is a backstop and not the delivery.
    """
    due = _gate()
    tz = zoneinfo.ZoneInfo(CLOSES[market][0])
    close = dt.datetime.combine(probe, dt.time(CLOSES[market][1]), tzinfo=tz)
    owed = due.due_point(market, close + dt.timedelta(hours=9))
    assert owed.astimezone(tz).date() == probe
    stamps = {m: owed + dt.timedelta(days=3) for m in MARKETS}
    stamps[market] = due.due_point(market, owed - dt.timedelta(minutes=1))

    lines = _crons() if crons == "all" else list(OWN_CRONS)
    picks = []
    for offset in (-1, 0, 1):
        for cron in lines:
            for fire in _fires(cron, probe + dt.timedelta(days=offset)):
                if close - dt.timedelta(hours=12) <= fire < owed + dt.timedelta(hours=18):
                    if due.pick(stamps, fire)[0] == market:
                        picks.append(fire)
    assert picks, f"{market}: no cron picks it up after {owed:%Y-%m-%d %H:%MZ}"
    assert min(picks) >= owed > close, (
        f"{market}: a cron picked it at {min(picks):%Y-%m-%d %H:%MZ}, before "
        f"the {close:%H:%M %Z} close it owes")
    assert min(picks) - owed <= dt.timedelta(hours=3), (
        f"{market}: first cron pick {min(picks):%H:%MZ} is over 3h after it "
        f"became due at {owed:%H:%MZ}")
    if crons == "own":
        assert min(picks) - owed <= dt.timedelta(minutes=15), "shortly after the bar is final"


def test_each_market_has_a_cron_for_each_half_of_the_year_beside_a_sparse_backstop():
    crons = _crons()
    for cron in OWN_CRONS:
        assert crons.count(cron) == 1, crons
    backstops = [c for c in crons if c.split()[1].startswith("*/")]
    assert len(backstops) == 1 and len(crons) == 3, crons
    assert int(backstops[0].split()[1][2:]) >= 4, "sparse: the two market crons do the work"
    assert backstops[0].split()[4] == "*", "the weekend owes Friday's close too"
    assert all(c.split()[0] not in ("0", "00", "30") for c in crons), "away from the :00 pile-up"


# ---------------------------------------------------------------------------
# the screen and its exit codes
# ---------------------------------------------------------------------------

def test_the_screen_is_the_lens_s_own_cli_and_a_dry_run_is_passed_on():
    body = _step(id="scan")["run"]
    assert "python -m scanner.best_buys.run $ARGS || RC=$?" in body, (
        "the status must be neutralised WITHOUT appending to the output")
    assert 'ARGS="--market $MARKET"' in body
    assert 'if [ "$DRY_RUN" = "true" ]; then ARGS="$ARGS --dry-run"; fi' in body
    assert 'echo "market=$MARKET" >> "$GITHUB_OUTPUT"' in body
    assert "--limit" not in SRC, "a limited screen is never published; it has no place here"
    run_src = (ROOT / "scanner" / "best_buys" / "run.py").read_text(encoding="utf-8")
    for flag in ('"--market"', '"--dry-run"'):
        assert flag in run_src, f"the CLI lost {flag}"


def _run_scan_step(tmp_path, *, market, dry="", rc=0):
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "python").write_text(
        f'#!/usr/bin/env bash\necho "$@" > "{tmp_path}/argv"\nexit {rc}\n', encoding="utf-8")
    (stubs / "python").chmod(0o755)
    out = tmp_path / "output"
    r = subprocess.run(["bash", "-e", "-c", _step(id="scan")["run"]], cwd=tmp_path,
                       capture_output=True, text=True, timeout=60,
                       env={**os.environ, "GITHUB_OUTPUT": str(out), "MARKET": market,
                            "DRY_RUN": dry, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"})
    text = out.read_text(encoding="utf-8") if out.exists() else ""
    return r, dict(ln.split("=", 1) for ln in text.splitlines())


@needs_shell
@pytest.mark.parametrize("rc, dry, status, published, weekly", [
    (0, "", 0, "true", "true"),
    (0, "true", 0, "true", "true"),  # the commit step's own `if` stops a dry run
    (4, "", 0, "true", "false"),     # the daily pair lands; the commit step then ends red
    (4, "true", 0, "true", "false"),
    (3, "", 0, "false", None),
    (1, "", 1, None, None),
    (2, "", 2, None, None),
    (137, "", 137, None, None),
])
def test_exit_0_publishes_3_keeps_the_last_good_files_and_anything_else_is_red(
        tmp_path, rc, dry, status, published, weekly):
    """Exit 3 -- "the download came back empty, the last good files stand" --
    is a reported DECISION, not a fault: green, a warning on the run page, and
    no commit. Exit 4 -- the daily list is written, the weekly one is not --
    leaves this step green so the daily pair can be committed; the commit step
    is told (`weekly=false`) and carries the red. Run for real against a stub
    python."""
    r, outputs = _run_scan_step(tmp_path, market="nasdaq", dry=dry, rc=rc)
    assert r.returncode == status, r.stdout + r.stderr
    argv = (tmp_path / "argv").read_text(encoding="utf-8").split()
    assert argv == ["-m", "scanner.best_buys.run", "--market", "nasdaq"] + (
        ["--dry-run"] if dry else [])
    assert outputs.get("market") == "nasdaq"
    assert outputs.get("published") == published
    assert outputs.get("weekly") == weekly
    assert ("::warning::best buys nasdaq published nothing" in r.stdout) is (rc == 3)
    # "made", never "published": a dry run ends with 4 too and has written nothing
    assert ("::warning::best buys nasdaq: the daily list was made, the WEEKLY list was not"
            in r.stdout) is (rc == 4)
    assert "is published" not in r.stdout
    assert (f"::error::best buys nasdaq failed with exit {rc}" in r.stdout) is (rc not in (0, 3, 4))


@needs_shell
@pytest.mark.parametrize("market", ["", "crypto", "asx nasdaq", "asx --limit 5"])
def test_the_screen_step_refuses_a_market_the_gate_could_not_have_named(tmp_path, market):
    r, outputs = _run_scan_step(tmp_path, market=market)
    assert r.returncode == 1 and "::error::" in r.stdout
    assert not (tmp_path / "argv").exists(), "the screen ran"
    assert outputs == {}


def test_the_exit_codes_the_workflow_reads_are_the_ones_the_cli_documents():
    doc = (ROOT / "scanner" / "best_buys" / "run.py").read_text(encoding="utf-8")
    head = doc.split('"""')[1]
    assert re.search(r"^\s*0\s+screened and published", head, flags=re.M)
    assert re.search(r"^\s*3\s+published nothing ON PURPOSE", head, flags=re.M)
    assert re.search(r"^\s*4\s+the daily list was published and another timeframe's was NOT",
                     head, flags=re.M)
    assert re.search(r"^\s*1\s+failed", head, flags=re.M)
    body = _step(id="scan")["run"]
    arms = re.findall(r"^\s*(\S+)\)\s*$", body.split('case "$RC" in')[1], flags=re.M)
    assert arms == ["0", "4", "3", "*"]
    # every exit code the CLI can return is one of those arms or the catch-all's
    returns = set(re.findall(r"\b(\d)\b", " ".join(
        re.findall(r"^\s*return (.+)$", doc.split("def main(")[1], flags=re.M))))
    assert returns == {"0", "1", "3", "4"}, returns


# ---------------------------------------------------------------------------
# the commit
# ---------------------------------------------------------------------------

COMMIT = _step(name="Commit and push")


def _code(body: str) -> list:
    return [ln.strip() for ln in body.splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def test_the_commit_step_runs_ONLY_when_the_screen_really_published():
    """Letting exit 3 reach the commit step would fire `assert_staged` on a
    gate that is correctly unmet, and a must-change gate that cries wolf is
    one that gets deleted rather than fixed."""
    assert COMMIT["if"] == "steps.scan.outputs.published == 'true' && inputs.dry_run != true"
    assert JOB["steps"][-1] is COMMIT, "nothing runs after the push"


DAILY_PAIR = ["public/data/best_buys/$MARKET.json", "public/data/best_buys/${MARKET}_charts.json"]
WEEKLY_PAIR = ["public/data/best_buys/${MARKET}_weekly.json",
               "public/data/best_buys/${MARKET}_weekly_charts.json"]


def test_both_files_are_staged_one_pathspec_at_a_time_and_a_missing_one_is_an_error():
    code = _code(COMMIT["run"])
    daily, weekly = re.findall(r'PATHS="([^"]+)"', SRC)
    assert daily.split() == DAILY_PAIR
    # the weekly pair is ADDED to the daily one, and only on the screen's word
    assert weekly.split() == ["$PATHS"] + WEEKLY_PAIR
    at = code.index(f'PATHS="{weekly}"')
    assert code[at - 1] == 'if [ "$WEEKLY" = "true" ]; then' and code[at + 1] == "fi"
    assert COMMIT["env"] == {"MARKET": "${{ steps.scan.outputs.market }}",
                             "WEEKLY": "${{ steps.scan.outputs.weekly }}"}
    assert [ln for ln in code if "git add" in ln] == ['git add -- "$p"'], (
        "one `git add`, of one path, inside the loop")
    assert not any("|| true" in ln for ln in code)
    assert 'echo "::error::$p was reported published but is not present"' in code
    assert not any("::warning::" in ln for ln in code), (
        "a missing file is lost output here, never a shrug")


def test_the_must_change_gate_is_asked_once_for_EACH_path():
    """assert_staged.sh is ANY-OF: one call naming them all would pass on one
    list alone while the rest were lost. Every file changes on every publish
    (a list and its charts share generated_at, which is how the page pairs
    them)."""
    code = _code(COMMIT["run"])
    assert [ln for ln in code if "assert_staged.sh" in ln] == [
        'bash scripts/assert_staged.sh "best buys $p" "$p"'], "one call, inside the loop"
    assert code.count("for p in $PATHS; do") == 2
    at = {key: next(i for i, ln in enumerate(code) if key in ln) for key in (
        "git add -- ", "assert_staged.sh", "if git diff --cached --quiet; then", "push_paths.sh")}
    assert list(at.values()) == sorted(at.values()), at


def test_the_push_goes_through_the_shared_script_to_main():
    lines = [ln for ln in _code(COMMIT["run"]) if "push_paths.sh" in ln]
    assert lines == [
        'bash scripts/push_paths.sh "data: best buys $MARKET %Y-%m-%d %H:%M UTC" main $PATHS']
    assert "git push" not in SRC and "--rebuild-book" not in SRC


@pytest.fixture
def repo(tmp_path):
    """A real git repo holding last night's files, the real must-change gate
    and a push script that only records what it was handed."""
    if not shutil.which("git") or not shutil.which("bash"):
        pytest.skip("git and bash are needed")
    work = tmp_path / "repo"
    data = work / "public" / "data" / "best_buys"
    data.mkdir(parents=True)
    (work / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "assert_staged.sh", work / "scripts" / "assert_staged.sh")
    (work / "scripts" / "push_paths.sh").write_text(
        '#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$RECORD"\n'
        'git diff --cached --name-only >> "$RECORD"\n', encoding="utf-8")
    record = tmp_path / "pushed.txt"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
           "MARKET": "asx", "RECORD": str(record)}

    def sh(*cmd):
        return subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=60)

    assert sh("git", "init", "-q").returncode == 0
    for name in ("asx.json", "asx_charts.json", "asx_weekly.json", "asx_weekly_charts.json",
                 "nasdaq.json", "nasdaq_charts.json", "nasdaq_weekly.json",
                 "nasdaq_weekly_charts.json"):
        (data / name).write_text('{"generated_at": "old"}\n', encoding="utf-8")
    assert sh("git", "add", "-A").returncode == 0
    assert sh("git", "commit", "-q", "-m", "seed").returncode == 0

    class Repo:
        pass

    made = Repo()
    made.data = data
    made.record = record
    def run_commit_step(weekly="true"):
        env["WEEKLY"] = weekly
        return sh("bash", "-e", "-c", COMMIT["run"])

    made.run_commit_step = run_commit_step
    return made


NEW = '{"generated_at": "new"}\n'
TWO = ["asx.json", "asx_charts.json"]
FOUR = TWO + ["asx_weekly.json", "asx_weekly_charts.json"]
LENS_DIR = "public/data/best_buys/"


def test_a_publish_stages_and_pushes_exactly_its_markets_four_files(repo):
    for name in FOUR:
        (repo.data / name).write_text(NEW, encoding="utf-8")
    (repo.data / "nasdaq.json").write_text('{"generated_at": "nobody reported this"}\n',
                                           encoding="utf-8")
    (repo.data / "nasdaq_weekly.json").write_text('{"generated_at": "nor this"}\n',
                                                  encoding="utf-8")
    r = repo.run_commit_step()
    assert r.returncode == 0, r.stdout + r.stderr
    pushed = repo.record.read_text(encoding="utf-8").splitlines()
    assert pushed[0].startswith("data: best buys asx ")
    four = [LENS_DIR + n for n in FOUR]
    assert pushed[1:] == ["main"] + four + sorted(four), pushed


@pytest.mark.parametrize("lost", FOUR)
def test_a_publish_that_changed_all_but_one_of_the_four_is_red(repo, lost):
    """The reason for one gate call a path: with a single any-of call naming
    them all, this run would be green with part of its output gone."""
    for name in FOUR:
        if name != lost:
            (repo.data / name).write_text(NEW, encoding="utf-8")
    r = repo.run_commit_step()
    assert r.returncode == 1, r.stdout + r.stderr
    assert "ASSERT-STAGED FAILED" in r.stdout + r.stderr
    assert not repo.record.exists(), "nothing may be pushed"


@pytest.mark.parametrize("gone", ["asx_charts.json", "asx_weekly.json"])
def test_a_reported_publish_with_a_file_missing_is_red_before_anything_is_pushed(repo, gone):
    for name in FOUR:
        (repo.data / name).write_text(NEW, encoding="utf-8")
    (repo.data / gone).unlink()
    r = repo.run_commit_step()
    assert r.returncode == 1
    assert f"{gone} was reported published but is not present" in r.stdout
    assert not repo.record.exists()


@pytest.mark.parametrize("weekly", ["false", ""])
def test_with_no_weekly_list_the_daily_pair_lands_FIRST_and_then_the_run_is_red(repo, weekly):
    """The screen's exit 4. The weekly files on disk are last night's: they are
    not staged and not asked to have changed. The daily pair is pushed, and
    only then does the step end red, so a weekly fault never costs the daily
    page its list and is never a quiet green either."""
    for name in TWO:
        (repo.data / name).write_text(NEW, encoding="utf-8")
    r = repo.run_commit_step(weekly)
    pushed = repo.record.read_text(encoding="utf-8").splitlines()
    two = [LENS_DIR + n for n in TWO]
    assert pushed[1:] == ["main"] + two + two, pushed
    assert r.returncode == 1, r.stdout + r.stderr
    assert "::error::best buys asx: the daily list was published and the WEEKLY list was not" in r.stdout
    assert "ASSERT-STAGED FAILED" not in r.stdout + r.stderr


def test_a_weekly_file_nobody_reported_is_never_swept_into_the_commit(repo):
    """Exit 4 again, but a half-written weekly file is on disk: it stays out."""
    for name in TWO + ["asx_weekly.json"]:
        (repo.data / name).write_text(NEW, encoding="utf-8")
    r = repo.run_commit_step("false")
    assert r.returncode == 1
    pushed = repo.record.read_text(encoding="utf-8").splitlines()
    assert LENS_DIR + "asx_weekly.json" not in pushed, pushed


@pytest.mark.parametrize("half", [["asx_weekly.json"], ["tmpab12cd.tmp"],
                                  ["asx_weekly.json", "tmpab12cd.tmp"]])
@pytest.mark.parametrize("had", [[], ["asx_weekly.json", "asx_weekly_charts.json"]],
                         ids=["first weekly run", "a weekly pair on main"])
def test_a_half_written_weekly_list_never_reaches_main(tmp_path, had, half):
    """Exit 4 with the REAL push script, which stages whatever it finds
    (`git add -A`). Until main has a weekly file, one left half written, or the
    temporary file of a write that broke off, is untracked: it was pushed (found
    in review, 29 Dec 2026). Main ends with tonight's daily pair and whatever
    weekly pair it already had."""
    if not shutil.which("git") or not shutil.which("bash"):
        pytest.skip("git and bash are needed")
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
           "MARKET": "asx", "WEEKLY": "false"}

    def sh(*cmd, cwd=work):
        return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)

    assert sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path).returncode == 0
    assert sh("git", "clone", "-q", str(origin), str(work), cwd=tmp_path).returncode == 0
    data = work / "public" / "data" / "best_buys"
    data.mkdir(parents=True)
    (work / "scripts").mkdir()
    for name in ("assert_staged.sh", "push_paths.sh"):
        shutil.copy(ROOT / "scripts" / name, work / "scripts" / name)
    for name in TWO + had:
        (data / name).write_text("last night\n", encoding="utf-8")
    assert sh("git", "checkout", "-q", "-B", "main").returncode == 0
    assert sh("git", "add", "-A").returncode == 0
    assert sh("git", "commit", "-q", "-m", "seed").returncode == 0
    assert sh("git", "push", "-q", "origin", "main").returncode == 0
    for name in TWO + half:
        (data / name).write_text("tonight\n", encoding="utf-8")
    r = sh("bash", "-e", "-c", COMMIT["run"])
    assert r.returncode == 1 and "::error::best buys asx: the daily list was published" in r.stdout

    def on_main(path):
        return sh("git", f"--git-dir={origin}", "show", f"main:{path}", cwd=tmp_path).stdout

    files = sh("git", f"--git-dir={origin}", "ls-tree", "-r", "--name-only", "main",
               cwd=tmp_path).stdout.split()
    assert sorted(f for f in files if f.startswith(LENS_DIR)) == sorted(LENS_DIR + n for n in TWO + had)
    assert [on_main(LENS_DIR + n) for n in TWO] == ["tonight\n"] * 2
    assert [on_main(LENS_DIR + n) for n in had] == ["last night\n"] * len(had)


def test_the_red_for_a_missing_weekly_list_comes_after_the_push_in_the_step():
    code = _code(COMMIT["run"])
    at = {key: next(i for i, ln in enumerate(code) if key in ln) for key in (
        "push_paths.sh", 'if [ "$WEEKLY" != "true" ]; then')}
    assert at["push_paths.sh"] < at['if [ "$WEEKLY" != "true" ]; then'] == len(code) - 4
    assert code[-2:] == ["exit 1", "fi"] and code[-4] == 'if [ "$WEEKLY" != "true" ]; then', code[-4:]
    assert code[-3].startswith('echo "::error::best buys $MARKET: the daily list was published')
    assert "exit 0" not in code, "an early exit 0 would skip the weekly check"
    assert [ln for ln in code if ln.startswith("exit ")] == ["exit 1", "exit 1"], (
        "the two reds: a file reported and not there, and the missing weekly list")


def test_the_workflow_writes_nothing_outside_the_lens_directory():
    """The write-set fence, at the workflow layer. A path added here would
    bypass the one in tests/test_best_buys_fences.py, which reads the lens."""
    paths = re.findall(r'PATHS="([^"]+)"', SRC)
    assert paths, "no PATHS assignment found - has the commit step been rewritten?"
    for group in paths:
        for p in group.split():
            assert p == "$PATHS" or p.startswith("public/data/best_buys/"), p
    for forbidden in ("journal/", "public/data/phasemap", "_vivek.json", "_spec.json",
                      "bot_rules.json", "alert_history.json", "funnel_history.json",
                      "backups/", "sector_map", "universe_cache"):
        assert forbidden not in SRC, f"best_buys.yml names {forbidden}"


def test_it_uses_its_own_frame_cache_namespace():
    """A separate namespace is one more thing that disappears cleanly when the
    lens does."""
    with_ = _step(uses="actions/cache/restore@v5")["with"]
    # Checked on the KEY VALUES, not on the file text.
    # the attempt too: a key is written once, so a "Re-run" needs one of its own
    assert with_["key"] == "best-buys-frames-${{ github.run_id }}-${{ github.run_attempt }}"
    assert str(with_["restore-keys"]).split() == ["best-buys-frames-"]
    assert with_["path"] == ".cache/frames"
    for path in WFDIR.glob("*.yml"):
        if path != WF:
            assert "best-buys-frames" not in path.read_text(encoding="utf-8"), path.name


def test_the_nights_prices_are_saved_before_anything_can_end_the_run_red():
    """A combined actions/cache step saves at the end of a GREEN job only
    (kill_switch.yml has the same note). A night whose weekly list was not made
    ends red, and its prices are what fill in the names Yahoo drops from the
    next night's DAILY list: they are saved straight after the screen."""
    steps = [s.get("id") or s.get("name") or s.get("uses") for s in JOB["steps"]]
    at = steps.index("scan")
    assert steps[at:] == ["scan", "Save frame cache", "Commit and push"], steps
    assert steps.index("Restore frame cache") < at
    save = JOB["steps"][at + 1]
    restore = _step(uses="actions/cache/restore@v5")
    assert save["uses"] == "actions/cache/save@v5"
    assert save["with"] == {k: restore["with"][k] for k in ("path", "key")}
    assert not any(str(s.get("uses", "")).startswith("actions/cache@") for s in JOB["steps"])
    # and it can never hold the night's lists off main: they are committed after it
    assert save["continue-on-error"] is True and save["timeout-minutes"] <= 5
    assert not any("continue-on-error" in s for s in JOB["steps"] if s is not save), (
        "nothing else in this job may fail quietly")


# ---------------------------------------------------------------------------
# the omissions, pinned as DECISIONS
# ---------------------------------------------------------------------------

def test_there_is_DELIBERATELY_no_watchdog_entry():
    """CLAUDE.md: a new committing workflow needs a `WATCHDOG_RUNS` entry
    "unless pinned otherwise". This is the pin.

    The watchdog alarms when a workflow has not RUN recently, and its CRITICAL
    findings end as a red run and an email. Best buys is REPORT-ONLY: a quiet
    day costs a watchlist one session old, with its own stamp on the page, and
    nothing else -- there is no book to mis-price and no trade to miss. The
    other report-only lenses carry no entry for the same reason.

    It is the owner's call, not a permanent ruling. If he wants the alarm, add
    `"best_buys.yml"` to WATCHDOG_RUNS beside phasemap's and DELETE THIS TEST
    in the same commit.
    """
    cfg = (ROOT / "scanner" / "config.py").read_text(encoding="utf-8")
    assert "best_buys.yml" not in cfg, (
        "a WATCHDOG_RUNS entry now exists - that is a fine change, but this "
        "test records its previous absence as deliberate and should be "
        "deleted in the same commit")
    from scanner import config
    assert not any("best" in name for name in config.WATCHDOG_RUNS)
    watchdog = (ROOT / "scanner" / "watchdog.py").read_text(encoding="utf-8")
    assert "best_buys" not in watchdog and "best-buys" not in watchdog


def test_no_other_workflow_learned_about_the_lens():
    """Removability, checked at the workflow layer. Exactly one workflow may
    mention this lens, and it is this one. test.yml is the CI gate: it runs
    the page's own suite (test/best_buys.test.js) and starts nothing."""
    others = []
    for path in sorted(WFDIR.glob("*.yml")):
        if path == WF or path.name == "test.yml":
            continue
        if re.search(r"best[_-]buys|BEST_BUYS", path.read_text(encoding="utf-8")):
            others.append(path.name)
    assert others == [], others


OTHER_LENSES = re.compile(
    r"momentum|ignition|phasemap|confluence|spec_run|scanner[./]spec|vivek|conviction|"
    r"lens_trial|insider|plan_odds|sectorcache|EODHD|requirements-dev", re.I)


def test_this_workflow_names_no_other_lens_not_even_in_a_comment():
    """Each lens's own workflow test forbids its tokens everywhere else, and
    they match on plain text, comments included. So this file talks about
    itself only: no other lens, no trade-path module, no other job's cache."""
    hits = sorted({m.group(0) for m in OTHER_LENSES.finditer(SRC)})
    assert hits == [], hits
    modules = set(re.findall(r"python3? (?:-m )?(\S+)", SRC))
    assert modules == {"scanner.best_buys.run", "scripts/best_buys_due.py"}, modules
    scripts = set(re.findall(r"scripts/[\w.]+", SRC))
    assert scripts == {"scripts/best_buys_due.py", "scripts/assert_staged.sh",
                       "scripts/push_paths.sh"}, scripts


def test_the_docs_count_this_workflow_and_say_how_to_kick_it():
    """Two other suites hold CLAUDE.md and OPERATIONS.md to the file count;
    this one holds this workflow's own rows in the docs that list workflows."""
    count = len(list(WFDIR.glob("*.yml")))
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    ops = (ROOT / "OPERATIONS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"## Workflows ({count})" in claude
    assert f"### Workflows (all {count})" in ops
    assert f"{count} workflows" in readme
    for name, text in (("CLAUDE.md", claude), ("OPERATIONS.md", ops)):
        rows = [ln for ln in text.splitlines() if ln.startswith("| `best_buys.yml`")]
        assert len(rows) == 1, f"{name}: one table row for this workflow, found {len(rows)}"
        assert ".github/best-buys-kick" in rows[0], f"{name}: the row says how to kick a run"
