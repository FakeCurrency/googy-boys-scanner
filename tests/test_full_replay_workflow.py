"""full_replay.yml -- the pins (22 Dec 2026).

The decision replay over every name, in pieces. What is pinned: it stays
read-only, a lost piece can be run again without a report on part of the list,
every piece reads the one list, and the scans keep their runners. The
workflow-wide rules (valid shell, declared permissions, first-party actions)
are tests/test_workflow_hardening.py's. The kick file is NOT expected to
exist: pushing one starts hours of work, and that is the owner's call.
"""

from __future__ import annotations

import pathlib
import re
import subprocess

import pytest
import yaml

from scanner import config, replay_pieces as rp

ROOT = pathlib.Path(__file__).resolve().parents[1]
WF = (ROOT / ".github" / "workflows" / "full_replay.yml").read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]                 # PyYAML reads a bare `on:` as True
JOBS = DOC["jobs"]
KICK = ".github/full-replay-kick"


def _runs(job: str) -> str:
    return "\n".join(s["run"] for s in JOBS[job]["steps"] if "run" in s)


def _command(job: str, cmd: str) -> str:
    """The one python line of a job, its continuations folded."""
    folded = re.sub(r"\\\n\s*", " ", _runs(job))
    found = re.findall(rf"python -m scanner\.replay_pieces {cmd} [^\n]*", folded)
    assert len(found) == 1, f"{job} must run `replay_pieces {cmd}` once"
    return found[0]


def _uses(job: str, action: str) -> list[dict]:
    return [s for s in JOBS[job]["steps"] if str(s.get("uses", "")).startswith(action)]


def test_it_reads_only_and_commits_nothing():
    assert DOC["name"] == "Full replay"
    assert DOC["permissions"] == {"contents": "read"}
    assert set(JOBS) == {"plan", "pieces", "pool"}
    assert not any("permissions" in j for j in JOBS.values())
    code = "\n".join(line for line in WF.splitlines() if not line.lstrip().startswith("#"))
    for banned in ("git add", "git commit", "git push", "contents: write", "secrets."):
        assert banned not in code, banned
    assert "full_replay.yml" not in str(config.WATCHDOG_RUNS), "it has no clock, so nothing to watch"
    group = str(DOC["concurrency"]["group"])
    assert group.startswith("full-replay-") and "scan" not in group
    assert DOC["concurrency"]["cancel-in-progress"] is False
    for job in JOBS:
        guard = next(s for s in JOBS[job]["steps"]
                     if "git status --porcelain -- public/data" in s.get("run", ""))
        assert guard["if"] == "always()" and "exit 1" in guard["run"], job


def test_it_starts_by_hand_or_by_its_own_kick_file_and_never_on_a_clock():
    assert ON["push"] == {"paths": [KICK]}
    assert "schedule" not in ON
    inputs = ON["workflow_dispatch"]["inputs"]
    assert {k: v["default"] for k, v in inputs.items()} == {"markets": "all", "period": "5y", "pieces": "auto"}
    assert all(v["type"] == "choice" for v in inputs.values()), "a fixed choice, never free text"
    for mk in config.VIVEK_PARITY_PASS_MARKETS:       # the form says what a one-market run cannot do
        assert mk in inputs["markets"]["description"]
    # each choice is one the module takes, so the form and the table cannot part
    assert inputs["markets"]["options"] == ["all", *config.MARKETS]
    assert inputs["period"]["options"] == list(config.VIVEK_PARITY_PIECES)
    assert inputs["pieces"]["options"] == ["auto", *map(str, config.VIVEK_PARITY_PIECE_CHOICES)]
    for mk in inputs["markets"]["options"]:
        for per in inputs["period"]["options"]:
            for n in inputs["pieces"]["options"]:
                assert rp.pieces_for(mk, per, n) >= 1
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        if wf.name != "full_replay.yml":
            assert KICK not in wf.read_text(encoding="utf-8"), f"{wf.name} would fire with it"


def test_the_plan_makes_one_list_and_the_matrix():
    plan = JOBS["plan"]
    cmd = _command("plan", "plan")
    for want in ('--market "$MKT"', '--period "$PER"', '--pieces "$CUT"', '--out "$OUT/universe.json"',
                 '--github-output "$GITHUB_OUTPUT"'):
        assert want in cmd, want
    step = next(s for s in plan["steps"] if s.get("id") == "list")
    assert "replay_pieces plan" in step["run"]
    assert plan["outputs"] == {"pieces": "${{ steps.list.outputs.pieces }}"}
    for default in ('"${IN_MARKETS:-all}"', '"${IN_PERIOD:-5y}"', '"${IN_PIECES:-auto}"'):
        assert default in step["run"], "a push of the kick file has no inputs"
    # the matrix the pieces job reads is the line the module writes
    assert '"pieces={json.dumps' in pathlib.Path(rp.__file__).read_text(encoding="utf-8")


def test_the_pieces_run_side_by_side_leave_runners_free_and_keep_going():
    job = JOBS["pieces"]
    assert job["needs"] == "plan"
    assert job["strategy"]["fail-fast"] is False, "one lost piece must not stop the others"
    assert job["strategy"]["max-parallel"] == 8, "the scans need runners too"
    assert job["strategy"]["matrix"] == {"piece": "${{ fromJSON(needs.plan.outputs.pieces) }}"}
    assert job["timeout-minutes"] == 330
    cmd = _command("pieces", "piece")
    assert '--piece "$PIECE"' in cmd and "--workers 0" in cmd and '--universe "$OUT/universe.json"' in cmd


def test_the_pool_only_runs_when_every_piece_succeeded():
    """The default condition (no ``if:``) is the point: it lets "Re-run failed
    jobs" heal a lost piece, and it can never report on part of the list."""
    pool = JOBS["pool"]
    assert pool["needs"] == ["plan", "pieces"] and "if" not in pool
    cmd = _command("pool", "pool")
    for want in ('--summary-md "$GITHUB_STEP_SUMMARY"', '--out "$OUT/full_replay.json"', "--pieces "):
        assert want in cmd, want


def test_the_files_pass_between_the_jobs_under_one_name_and_a_rerun_replaces_them():
    up = {j: _uses(j, "actions/upload-artifact")[0]["with"] for j in JOBS}
    down = {j: [s["with"] for s in _uses(j, "actions/download-artifact")] for j in JOBS}
    assert all(w["overwrite"] is True for w in up.values()), "a re-run may not trip over the first try"
    assert down["pieces"][0]["name"] == down["pool"][0]["name"] == up["plan"]["name"]
    assert up["pieces"]["name"] == "full-replay-piece-${{ github.run_id }}-${{ matrix.piece }}"
    assert down["pool"][1] == {"pattern": "full-replay-piece-${{ github.run_id }}-*", "merge-multiple": True,
                               "path": "${{ runner.temp }}/full-replay/pieces"}
    assert up["plan"]["if-no-files-found"] == up["pieces"]["if-no-files-found"] == "error"
    # a lost piece can be healed for as long as the other jobs' files are kept
    assert up["plan"]["retention-days"] == up["pieces"]["retention-days"] == 7
    assert "kept 7 days" in WF.split("\nname:")[0]
    report = _uses("pool", "actions/upload-artifact")[0]
    assert report["if"] == "always()" and report["with"]["retention-days"] == 90
    assert report["with"]["path"].startswith("${{ runner.temp }}/full-replay/report")


def test_the_shell_is_valid_and_no_input_is_pasted_into_it():
    for job in JOBS:
        run = _runs(job)
        assert "${{" not in run, f"{job}: a value reaches the shell through env only"
        assert "public/data/" not in run.replace("cp public/data/fx.json", ""), job
        for s in (s["run"] for s in JOBS[job]["steps"] if "run" in s):
            assert subprocess.run(["bash", "-n"], input=s, text=True, capture_output=True).returncode == 0
            assert "| tee" not in s or "set -o pipefail" in s, "a tee'd failure must stay a failure"


@pytest.mark.parametrize("job", ["plan", "pieces", "pool"])
def test_a_refusal_turns_the_step_red(job, tmp_path):
    """Run the step's own shell the way GitHub does (bash -e) with a python that
    refuses: exit 2 must come through the pipe to tee."""
    (tmp_path / "python").write_text("#!/bin/sh\necho refused\nexit 2\n")
    (tmp_path / "python").chmod(0o755)
    (tmp_path / "full-replay").mkdir()
    step = next(s["run"] for s in JOBS[job]["steps"] if "scanner.replay_pieces" in s.get("run", ""))
    r = subprocess.run(["bash", "-e", "-c", step], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "PIECE": "1",
                            "GITHUB_OUTPUT": str(tmp_path / "o"), "GITHUB_STEP_SUMMARY": str(tmp_path / "s")})
    assert r.returncode == 2 and "refused" in r.stdout
    if job == "plan":                      # no inputs, as on a push of the kick file
        assert "markets=all period=5y pieces=auto" in r.stdout


def test_the_header_carries_the_sum():
    head = WF.split("\nname:")[0]
    for want in ("3,256 x 400 x 55 ms / 4 = 298 min", "3,256 x 159 x", "27 ms / 4 = 58 min", "Re-run failed jobs"):
        assert want in head, want
