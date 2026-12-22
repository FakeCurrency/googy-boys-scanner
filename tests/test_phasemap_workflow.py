"""phasemap.yml — every market's outcome travels as data (REFINE200 #198).

The scan step used to end `[ "$RC_ASX" -eq 0 ] && [ "$RC_NAS" -eq 0 ]`: one
market's crash turned the step red, so the Specs, schema-gate and commit
steps never ran and the healthy markets' fresh snapshots were discarded —
the run-#63 blast radius, one step earlier than the 2026-09-01 fix reached.
phasemap.run now names each outcome with its exit code (0 published,
3 carried, 4 refused, else failed) and the commit step turns those into the
must-change gate and the run's verdict. These tests EXECUTE the shipped
shell and Python blocks rather than grepping for them.

lens_backtest.yml, the weekly replays of the same two lenses, is at the end.
"""

import json
import os
import pathlib
import subprocess
import sys
from types import SimpleNamespace

import pytest
import yaml

from scanner.spec_run import MARKETS as SPECS_MARKETS
from tests.test_push_paths import World, needs_shell

ROOT = pathlib.Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows" / "phasemap.yml"


def _steps(wf=WF, job="phasemap"):
    return {s.get("name"): s for s in
            yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"][job]["steps"]}


def expr(text, event, market=None, after_close=None):
    """The value of a GitHub expression over `inputs`, `github.event_name` and
    format(): its && and || pick a value the way Python's and / or do."""
    text = text.strip().removeprefix("${{").removesuffix("}}")
    return eval(text.strip().replace("&&", "and").replace("||", "or"), {
        "inputs": SimpleNamespace(market=market, after_close=after_close),
        "github": SimpleNamespace(event_name=event), "format": lambda s, *a: s.format(*a)})


def test_the_scan_step_never_fails_and_reports_every_market():
    step = _steps()["Run PhaseMap scans"]
    assert step.get("id") == "scan"
    run = step["run"]
    assert '-eq 0 ] &&' not in run, "a red scan step discards the healthy markets"
    for m in ("asx", "nasdaq", "crypto"):
        assert f'echo "rc_{m}=' in run
    assert 'echo "rc_${MARKET}=$RC" >> "$GITHUB_OUTPUT"' in run
    assert run.rstrip().endswith("exit 0")


def test_specs_reads_the_bars_the_scan_step_just_downloaded(tmp_path):
    """Both lenses screen the same two stock lists. Asked twice in one job,
    Yahoo starved the second download (Specs') on 15 of 24 nights to 19 Dec
    2026, so the scan step leaves its bars in the job's own temp folder. Its
    list is ASX only since 22 Dec, so a run of NASDAQ or crypto alone has none
    for it; after a close it may not download at all."""
    (tmp_path / "python").write_text('#!/bin/sh\necho "$@" >> "$CALLS"\n', encoding="utf-8")
    (tmp_path / "python").chmod(0o755)
    calls = tmp_path / "calls.log"
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "RUNNER_TEMP": "/job/temp",
           "GITHUB_OUTPUT": str(tmp_path / "out"), "CALLS": str(calls), "ARGS": "--force"}

    def commands(market, **extra):
        calls.write_text("")
        for name in ("Run PhaseMap scans", "Run Specs scan"):
            step = _steps()[name]
            if not expr(step.get("if", "True"), "workflow_dispatch", market=market or None):
                continue
            run = step["run"].replace("${{ github.event.inputs.market }}", market)
            subprocess.run(["bash", "-e", "-c", run], env=env | extra, check=True, capture_output=True)
        return sorted(calls.read_text().splitlines())
    bars = "/job/temp/phasemap_bars"
    specs = f"-m scanner.spec_run --market all --frames-in {bars}"
    assert commands("") == [
        f"-m phasemap.run --market asx --frames-out {bars} --force",
        "-m phasemap.run --market crypto --force",
        f"-m phasemap.run --market nasdaq --frames-out {bars} --force", specs]
    asx = f"-m phasemap.run --market asx --frames-out {bars} --force"
    assert commands("asx") == [asx, specs]
    assert commands("asx", AFTER_CLOSE="true") == [asx, f"{specs} --no-download"]
    assert commands("asx", AFTER_CLOSE="false") == [asx, specs]
    assert commands("nasdaq") == commands("nasdaq", AFTER_CLOSE="true") == [
        f"-m phasemap.run --market nasdaq --frames-out {bars} --force"]
    assert commands("crypto") == [f"-m phasemap.run --market crypto --frames-out {bars} --force"]


@pytest.mark.parametrize("rc, ok", [(0, "true"), (5, "kept"), (3, "false"), (1, "false")])
def test_the_specs_step_reports_what_specs_did_and_never_fails(tmp_path, rc, ok):
    (tmp_path / "python").write_text(f"#!/bin/sh\nexit {rc}\n", encoding="utf-8")
    (tmp_path / "python").chmod(0o755)
    out = tmp_path / "out"
    p = subprocess.run(["bash", "-e", "-c", _steps()["Run Specs scan"]["run"]],
                       env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "RUNNER_TEMP": "/t",
                            "GITHUB_OUTPUT": str(out)}, capture_output=True, text=True)
    assert (p.returncode, out.read_text()) == (0, f"ok={ok}\n")
    assert ("::warning::" in p.stdout) is (ok == "false")


def test_a_run_that_waited_reads_main_as_it_is_now():
    """The nightly can sit behind an after-close run. On the commit it was
    created at, it would scan that market again and push older copies over it."""
    checkout = yaml.safe_load(WF.read_text(encoding="utf-8"))["jobs"]["phasemap"]["steps"][0]
    assert checkout == {"uses": "actions/checkout@v5", "with": {"ref": "${{ github.ref }}"}}


@pytest.mark.parametrize("name", ["Verify PhaseMap snapshots",
                                  "Commit & push fresh data (triggers Cloudflare deploy)"])
def test_the_gates_read_every_markets_outcome(name):
    env = _steps()[name]["env"]
    for m, key in (("asx", "RC_ASX"), ("nasdaq", "RC_NASDAQ"), ("crypto", "RC_CRYPTO")):
        assert env[key] == f"${{{{ steps.scan.outputs.rc_{m} }}}}"


def test_specs_gets_its_last_good_frames_back_before_it_runs():
    """A name Yahoo throttles out of the night is screened off its last good
    bars (scanner/spec_run.py), which only works when an earlier night's frames
    are restored first, from a chain of their own."""
    steps = _steps()
    cache = steps["Restore Specs frame cache"]["with"]
    assert cache["path"] == ".cache/frames"
    assert cache["key"] == "specs-frames-${{ github.run_id }}"
    assert cache["restore-keys"].strip() == "specs-frames-"
    names = list(steps)
    assert names.index("Restore Specs frame cache") < names.index("Run Specs scan")


# ── the commit step's per-market gate, executed ────────────────────────────

def _gate_block():
    run = _steps()["Commit & push fresh data (triggers Cloudflare deploy)"]["run"]
    start = run.index("GATE_FAILED=0")
    end = run.index("\ndone\n", start) + len("\ndone")
    return run[start:end]


def _run_gate(tmp_path, event, rcs, assert_ok=True, **extra):
    scripts = tmp_path / "scripts"
    scripts.mkdir(exist_ok=True)
    (scripts / "assert_staged.sh").write_text(
        'echo "ASSERT $1 $2" >> asserts.log\n'
        f'exit {0 if assert_ok else 1}\n', encoding="utf-8")
    env = {"PATH": os.environ["PATH"], "GITHUB_EVENT_NAME": event,
           "RC_ASX": rcs[0], "RC_NASDAQ": rcs[1], "RC_CRYPTO": rcs[2], **extra}
    p = subprocess.run(["bash", "-e", "-c", _gate_block() + '\necho "GATE=$GATE_FAILED"'],
                       cwd=tmp_path, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    log = (tmp_path / "asserts.log")
    return p.stdout, (log.read_text().splitlines() if log.exists() else [])


def test_only_a_market_that_published_is_asserted(tmp_path):
    out, asserts = _run_gate(tmp_path, "schedule", ("0", "3", ""))
    assert "GATE=0" in out
    assert asserts == ["ASSERT phasemap asx public/data/phasemap/asx/latest.json",
                       "ASSERT phasemap asx confluence public/data/phasemap/asx/confluence.json"]
    assert "carried forward" in out and "crypto: not run" in out


@pytest.mark.parametrize("rc", ["4", "1", "137"])
def test_a_refused_or_failed_market_reddens_the_run_without_stopping_it(tmp_path, rc):
    out, asserts = _run_gate(tmp_path, "schedule", (rc, "0", "0"))
    assert "GATE=1" in out and "::error::phasemap asx" in out
    assert len(asserts) == 4, "the healthy markets are still gated"


def test_a_published_market_that_staged_nothing_trips_the_gate(tmp_path):
    out, _ = _run_gate(tmp_path, "schedule", ("0", "0", "0"), assert_ok=False)
    assert "GATE=1" in out


def test_by_hand_an_unstaged_publish_only_warns(tmp_path):
    out, _ = _run_gate(tmp_path, "workflow_dispatch", ("0", "", ""), assert_ok=False,
                       AFTER_CLOSE="false")
    assert "GATE=0" in out and "::warning::phasemap asx" in out


@pytest.mark.parametrize("rc, says", [("4", "REFUSED to publish"), ("1", "failed (exit 1)"),
                                      ("137", "failed (exit 137)")])
def test_after_a_close_a_starved_or_failed_scan_only_warns(tmp_path, rc, says):
    """The next wake-up tries again and the nightly is still the red alarm."""
    out, asserts = _run_gate(tmp_path, "workflow_dispatch", ("", rc, ""), AFTER_CLOSE="true")
    assert "GATE=0" in out and "::error::" not in out and not asserts
    assert f"::warning::phasemap nasdaq {says}" in out


def test_after_a_close_a_market_that_published_must_have_staged_it(tmp_path):
    out, asserts = _run_gate(tmp_path, "workflow_dispatch", ("", "", "0"), AFTER_CLOSE="true")
    assert "GATE=0" in out and len(asserts) == 2
    out, _ = _run_gate(tmp_path, "workflow_dispatch", ("", "", "0"), assert_ok=False,
                       AFTER_CLOSE="true")
    assert "GATE=1" in out


# ── the whole commit step, executed ─────────────────────────────────────────

@needs_shell
@pytest.mark.parametrize("crypto_rc,red", [("0", 0), ("4", 1)])
def test_a_starved_market_reddens_the_run_after_the_healthy_ones_land(tmp_path, crypto_rc, red):
    """Run #63 (2026-08-29) end to end: a market Yahoo starved must neither
    cost the healthy ones their commit nor leave the run green."""
    w = World(tmp_path)
    landed = [f"public/data/phasemap/{m}/{f}.json" for m in ("asx", "nasdaq")
              for f in ("latest", "confluence")] + [f"public/data/{m}_spec.json" for m in ("asx", "nasdaq")]
    if crypto_rc == "0":
        landed += [f"public/data/phasemap/crypto/{f}.json" for f in ("latest", "confluence")]
    w.write(w.runner, {rel: "tonight" for rel in landed})
    rc, out = w.sh(_steps()["Commit & push fresh data (triggers Cloudflare deploy)"]["run"],
                   GITHUB_EVENT_NAME="schedule", SPECS_OK="true",
                   RC_ASX="0", RC_NASDAQ="0", RC_CRYPTO=crypto_rc)
    assert rc == red, out
    assert [w.on_main(rel) for rel in landed] == ["tonight"] * len(landed), out
    assert ("::error::a must-change gate tripped" in out) is bool(red), out


COMMIT = "Commit & push fresh data (triggers Cloudflare deploy)"


@needs_shell
@pytest.mark.parametrize("rc_asx, specs, staged, red, says", [
    ("0", "true", ("latest", "confluence", "spec"), 0, "assert_staged(specs asx): OK"),
    ("0", "true", ("latest", "confluence"), 1, "must-change gate tripped"),
    ("0", "false", ("latest", "confluence"), 0, "Specs reported failure"),
    ("0", "kept", ("latest", "confluence"), 0, "its list stands"),
    ("4", "kept", (), 0, "No data changes to commit."),
    ("3", "kept", (), 0, "No data changes to commit.")])
def test_an_after_close_run_lands_one_market_and_is_red_only_for_lost_output(
        tmp_path, rc_asx, specs, staged, red, says):
    w = World(tmp_path)
    files = {"latest": "public/data/phasemap/asx/latest.json",
             "confluence": "public/data/phasemap/asx/confluence.json", "spec": "public/data/asx_spec.json"}
    w.write(w.runner, {files[k]: "after the close" for k in staged})
    rc, out = w.sh(_steps()[COMMIT]["run"], GITHUB_EVENT_NAME="workflow_dispatch", AFTER_CLOSE="true",
                   SPECS_OK=specs, RC_ASX=rc_asx, RC_NASDAQ="", RC_CRYPTO="")
    assert rc == red and says in out, out
    assert [w.on_main(files[k]) for k in staged] == ["after the close"] * len(staged), out


@needs_shell
@pytest.mark.parametrize("event, after_close", [("workflow_dispatch", "true"), ("schedule", "")])
def test_a_run_with_no_asx_scan_says_nothing_about_specs(tmp_path, event, after_close):
    w = World(tmp_path)
    w.write(w.runner, {f"public/data/phasemap/crypto/{f}.json": "new" for f in ("latest", "confluence")})
    rc, out = w.sh(_steps()[COMMIT]["run"], GITHUB_EVENT_NAME=event, AFTER_CLOSE=after_close,
                   SPECS_OK="", RC_ASX="", RC_NASDAQ="", RC_CRYPTO="0")
    assert rc == 0 and "specs" not in out.lower(), out


# ── the schema gate, executed ──────────────────────────────────────────────

def _schema_script():
    run = _steps()["Verify PhaseMap snapshots"]["run"]
    return run[run.index("<<'PY'\n") + len("<<'PY'\n"):run.rindex("\nPY")]


def _publish(tmp_path, market, ruleset=None, conf_rows=None):
    from phasemap.output.writer import build_snapshot, split_narrations
    from phasemap.narrate.templates import DISCLAIMER
    rec = {"ticker": "AAA", "direction": "bullish", "state": "SWEPT", "tier": "Watch",
           "tags": [], "regime": "ROTATION", "zones": [], "metrics": {}, "smt": None,
           "route_to": None, "narration": "x " + DISCLAIMER}
    snap = build_snapshot("2026-10-14", 1, [rec])
    if ruleset:
        snap["ruleset_version"] = ruleset
    slim, narr = split_narrations(snap)
    d = tmp_path / "public" / "data" / "phasemap" / market
    d.mkdir(parents=True)
    (d / "latest.json").write_text(json.dumps(slim), encoding="utf-8")
    (d / "narrations.json").write_text(json.dumps(narr), encoding="utf-8")
    rows = conf_rows if conf_rows is not None else \
        [{"ticker": "AAA", "direction": "bullish", "state": "SWEPT"}]
    (d / "confluence.json").write_text(json.dumps(
        {"schema_version": 1, "run_date": "2026-10-14", "generated_at": "x",
         "rows": rows}), encoding="utf-8")


def _schema(tmp_path, **rcs):
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT)}
    env.update({f"RC_{k.upper()}": v for k, v in rcs.items()})
    return subprocess.run([sys.executable, "-c", _schema_script()], cwd=tmp_path,
                          env=env, capture_output=True, text=True)


def test_the_schema_gate_passes_a_matching_pair(tmp_path):
    _publish(tmp_path, "asx")
    p = _schema(tmp_path, asx="0")
    assert p.returncode == 0, p.stdout + p.stderr


def test_the_schema_gate_rejects_a_confluence_file_that_drifted(tmp_path):
    _publish(tmp_path, "asx", conf_rows=[{"ticker": "AAA", "direction": "bullish",
                                          "state": "RUNNING"}])
    p = _schema(tmp_path, asx="0")
    assert p.returncode == 1 and "confluence.json: does not match" in p.stdout


def test_a_refused_markets_old_ruleset_does_not_block_the_commit(tmp_path):
    _publish(tmp_path, "asx", ruleset="0.0.1")
    assert _schema(tmp_path, asx="4").returncode == 0
    assert _schema(tmp_path, asx="0").returncode == 1


# ── lens_backtest.yml: the weekly replays, executed ────────────────────────

PM_STEP = "PhaseMap backtests (5y, all markets)"
SPECS_STEP = "Specs backtests (5y, ASX)"


def _weekly(tmp_path, step, **rcs):
    """Run one replay step with a python that only logs its arguments and exits
    `rcs[market]`: (the step's exit code, its output, the commands it ran)."""
    run = _steps(WF.with_name("lens_backtest.yml"), "backtest")[step]["run"]
    (tmp_path / "python").write_text(
        '#!/bin/sh\necho "$@" >> "$CALLS"\ncase "$4" in\n'
        + "".join(f"{m}) exit {rc};;\n" for m, rc in rcs.items()) + "esac\n", encoding="utf-8")
    (tmp_path / "python").chmod(0o755)
    calls = tmp_path / "calls.log"
    p = subprocess.run(["bash", "-e", "-c", run], capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "CALLS": str(calls),
                            "RUNNER_TEMP": "/job/temp"})
    return p.returncode, p.stdout, calls.read_text().splitlines()


def test_the_specs_replay_reads_the_bars_phasemaps_just_downloaded(tmp_path):
    """For the markets the nightly Specs screens, and no other: NASDAQ was dropped
    from the screen on 22 Dec 2026 and this weekly half was missed, so the next
    Sunday would still have replayed a market nothing reads."""
    rc, out, pm = _weekly(tmp_path, PM_STEP)
    assert (rc, "::warning::" in out) == (0, False)
    bars = "/job/temp/backtest_bars"
    assert pm == [f"-m phasemap.backtest --market {m} --period 5y --write-stats"
                  + (f" --frames-out {bars}" if m in SPECS_MARKETS else "")
                  for m in ("nasdaq", "crypto", "asx")]
    (tmp_path / "calls.log").unlink()
    rc, out, specs = _weekly(tmp_path, SPECS_STEP)
    assert (rc, out) == (0, "")
    assert specs == [f"-m scanner.spec_backtest --market {m} --period 5y --frames-in {bars}"
                     for m in SPECS_MARKETS]


@pytest.mark.parametrize("market, rc, step_rc", [
    ("asx", 4, 0), ("nasdaq", 4, 0), ("crypto", 4, 0),      # refused: the others still land
    ("crypto", 1, 0),                                       # as before, but now said
    ("asx", 1, 1), ("nasdaq", 137, 1)])                     # a crash is the code's
def test_a_starved_weekly_replay_warns_and_only_a_crash_stops_the_job(tmp_path, market, rc, step_rc):
    got, out, calls = _weekly(tmp_path, PM_STEP, **{market: rc})
    assert got == step_rc and len(calls) == 3
    assert (f"::warning::PhaseMap backtest {market}" in out) == (step_rc == 0)


def test_a_specs_replay_that_wrote_nothing_is_said(tmp_path):
    rc, out, calls = _weekly(tmp_path, SPECS_STEP, asx=4)
    assert rc == 0 and len(calls) == len(SPECS_MARKETS)
    assert "::warning::Specs backtest asx wrote nothing (exit 4)" in out and "nasdaq" not in out
