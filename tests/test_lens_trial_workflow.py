"""lens_trial.yml -- the pins (23 Dec 2026).

The four-way test on GitHub, in pieces. What is pinned: it changes nothing,
nothing on its button can change an answer, a lost piece can be run again
without a report on part of the list, every piece reads the one list, and the
scans keep their runners. The workflow-wide rules (valid shell, declared
permissions, first-party actions) are tests/test_workflow_hardening.py's. The
kick file is NOT expected to exist: the pass mark allows one run, so pushing it
is a decision, not a chore.
"""

from __future__ import annotations

import fnmatch
import json
import pathlib
import re
import shlex
import subprocess
import sys

import pytest
import yaml

from scanner import config, lens_trial as lt

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLDER = ROOT / ".github" / "workflows"
WF = (FOLDER / "lens_trial.yml").read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]                 # PyYAML reads a bare `on:` as True
JOBS = DOC["jobs"]
KICK = ".github/lens-trial-kick"
COMMAND = {"plan": "plan", "pieces": "piece", "pool": "pool"}


def _runs(job: str) -> list[str]:
    return [s["run"] for s in JOBS[job]["steps"] if "run" in s]


def _command(job: str) -> list[str]:
    """The one python line of a job as the module's main() is handed it."""
    folded = re.sub(r"\\\n\s*", " ", "\n".join(_runs(job)))
    found = re.findall(r"python -m scanner\.lens_trial ([^\n]*?) 2>&1 \| tee ", folded)
    assert len(found) == 1, f"{job} must run scanner.lens_trial once, through tee"
    return shlex.split(found[0])


def _uses(job: str, action: str) -> list[dict]:
    return [s for s in JOBS[job]["steps"] if str(s.get("uses", "")).startswith(action)]


def test_it_reads_only_and_commits_nothing():
    assert DOC["permissions"] == {"contents": "read"}
    assert set(JOBS) == {"plan", "pieces", "pool"}
    assert not any("permissions" in j for j in JOBS.values())
    code = "\n".join(line for line in WF.splitlines() if not line.lstrip().startswith("#"))
    for banned in ("git add", "git commit", "git push", "contents: write", "secrets."):
        assert banned not in code, banned
    group = str(DOC["concurrency"]["group"])
    assert group.startswith("lens-trial-") and DOC["concurrency"]["cancel-in-progress"] is False
    for job in JOBS:
        guard = JOBS[job]["steps"][-1]
        assert guard["name"] == "Nothing under public/data moved" and guard["if"] == "always()", job
        assert "git status --porcelain -- public/data" in guard["run"] and "exit 1" in guard["run"], job


def test_it_has_no_clock_so_the_watchdog_does_not_watch_it():
    assert "schedule" not in ON and "workflow_run" not in ON
    assert "lens_trial" not in str(config.WATCHDOG_RUNS)
    assert "no WATCHDOG_RUNS entry" in re.sub(r"\n# ", " ", WF.split("\nname:")[0])


def test_it_starts_by_hand_or_by_its_own_kick_file():
    assert set(ON) == {"push", "workflow_dispatch"}
    assert ON["push"] == {"paths": [KICK]}
    for wf in FOLDER.glob("*.yml"):
        if wf.name != "lens_trial.yml":
            assert KICK not in wf.read_text(encoding="utf-8"), f"{wf.name} would fire with it"


def test_the_button_can_change_how_the_work_is_cut_and_nothing_else():
    """The pass mark was fixed before the run. A market, a period or a bar to pick
    on the form would be a second try with a kinder setting."""
    inputs = ON["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"pieces"}
    assert inputs["pieces"]["type"] == "choice" and inputs["pieces"]["default"] == "auto"
    assert inputs["pieces"]["options"] == ["auto", *map(str, config.LENS_TRIAL_PIECE_CHOICES)]
    assert f"auto is {config.LENS_TRIAL_PIECES}" in inputs["pieces"]["description"]
    assert [lt.pieces_for(n) for n in inputs["pieces"]["options"]] == [
        config.LENS_TRIAL_PIECES, *config.LENS_TRIAL_PIECE_CHOICES]
    for flag in _command("plan")[1:]:
        assert not flag.startswith("--") or flag in ("--out", "--pieces", "--github-output", "--exam"), flag
    # which exam is not on the form either: the button always sits the four-way test, and only a push whose
    # kick file names an exam by its one word runs that one (tests/test_small_trial_more.py runs the step)
    plan = "\n".join(_runs("plan"))
    assert 'EXAM="four"' in plan and "github.event.inputs" not in plan.split('EXAM="four"', 1)[1]
    assert 'if [ "$GITHUB_EVENT_NAME" = "push" ]; then' in plan and "[ -f .github/lens-trial-kick ]" in plan


@pytest.mark.parametrize("job", list(JOBS))
def test_the_module_takes_the_command_each_job_gives_it(job):
    """The step's own line through the module's own parser: a flag renamed on one
    side only stops here, not an hour into the run."""
    line = [{"$PIECE": "3", "$EXAM": "small"}.get(word, word) for word in _command(job)]
    a = lt.parser().parse_args(line)
    assert a.cmd == COMMAND[job]
    if job == "plan":
        assert (a.out, a.pieces, a.github_output, a.exam) == ("$OUT/universe.json", "$CUT", "$GITHUB_OUTPUT", "small")
    else:
        assert a.universe.endswith("/universe.json")
    if job == "pieces":
        assert a.piece == 3 and a.workers == 0, "every core of the runner"
    if job == "pool":
        assert a.workers == 1, "each extra process is handed 1 GB of shares, to save seconds"
        assert a.summary_md == "$GITHUB_STEP_SUMMARY", "the report is read on the run's page too"


def test_the_plan_makes_one_list_and_the_matrix():
    plan = JOBS["plan"]
    step = next(s for s in plan["steps"] if s.get("id") == "list")
    assert "scanner.lens_trial plan" in step["run"]
    assert plan["outputs"] == {"pieces": "${{ steps.list.outputs.pieces }}", "go": "${{ steps.list.outputs.go }}"}
    assert 'CUT="${IN_PIECES:-auto}"' in step["run"], "a push of the kick file has no inputs"
    assert '"pieces={json.dumps' in pathlib.Path(lt.__file__).read_text(encoding="utf-8")


def test_the_pieces_run_side_by_side_leave_runners_free_and_keep_going():
    job = JOBS["pieces"]
    assert job["needs"] == "plan"
    assert job["strategy"]["fail-fast"] is False, "one lost piece must not stop the others"
    assert job["strategy"]["max-parallel"] == 8, "the scans need runners too"
    assert job["strategy"]["matrix"] == {"piece": "${{ fromJSON(needs.plan.outputs.pieces) }}"}
    assert all(0 < JOBS[j]["timeout-minutes"] <= 120 for j in JOBS)


def test_it_uses_the_same_actions_as_the_full_replay():
    """Those ran on GitHub on 23 Dec 2026, so the file hand-over is known to work with these versions."""
    used = lambda jobs: {s["uses"] for j in jobs.values() for s in j["steps"] if "uses" in s}
    assert used(JOBS) == used(yaml.safe_load((FOLDER / "full_replay.yml").read_text(encoding="utf-8"))["jobs"])


def test_the_pool_only_runs_when_every_piece_succeeded():
    """The default condition (no ``if:``) is the point: it lets "Re-run failed
    jobs" heal a lost piece, and it can never report on part of the list."""
    pool = JOBS["pool"]
    assert pool["needs"] == ["plan", "pieces"] and "if" not in pool


def test_the_files_pass_between_the_jobs_under_one_name_and_a_rerun_replaces_them():
    up = {j: _uses(j, "actions/upload-artifact")[0]["with"] for j in JOBS}
    down = {j: [s["with"] for s in _uses(j, "actions/download-artifact")] for j in JOBS}
    assert all(w["overwrite"] is True for w in up.values()), "a re-run may not trip over the first try"
    assert down["pieces"][0]["name"] == down["pool"][0]["name"] == up["plan"]["name"]
    assert up["pieces"]["name"] == "lens-trial-piece-${{ github.run_id }}-${{ matrix.piece }}"
    assert down["pool"][1] == {"pattern": "lens-trial-piece-${{ github.run_id }}-*", "merge-multiple": True,
                               "path": "${{ runner.temp }}/lens-trial/pieces"}
    assert up["plan"]["if-no-files-found"] == up["pieces"]["if-no-files-found"] == "error"
    # a lost piece can be healed for as long as the other jobs' files are kept
    assert up["plan"]["retention-days"] == up["pieces"]["retention-days"] == 7
    assert "kept 7 days" in WF.split("\nname:")[0]
    report = _uses("pool", "actions/upload-artifact")[0]
    assert report["if"] == "always()" and report["with"]["retention-days"] == 90
    # what is uploaded is where the commands write
    where = {"plan": '"$OUT/universe.json"', "pieces": '"$OUT/piece"', "pool": '"$OUT/lens_trial.json"'}
    for job, path in where.items():
        assert f"--out {path}" in "\n".join(_runs(job)), job
        assert up[job]["path"].startswith("${{ runner.temp }}/lens-trial/"), job


def test_the_shell_is_valid_and_no_input_is_pasted_into_it():
    for job in JOBS:
        for run in _runs(job):
            assert "${{" not in run, f"{job}: a value reaches the shell through env only"
            assert "public/data/" not in run, job
            assert subprocess.run(["bash", "-n"], input=run, text=True, capture_output=True).returncode == 0
            assert "| tee" not in run or "set -o pipefail" in run, "a tee'd failure must stay a failure"


@pytest.mark.parametrize("job", list(JOBS))
def test_a_refusal_turns_the_step_red(job, tmp_path):
    """Run the step's own shell the way GitHub does (bash -e) with a python that
    refuses: exit 2 must come through the pipe to tee."""
    (tmp_path / "python").write_text("#!/bin/sh\necho refused\nexit 2\n")
    (tmp_path / "python").chmod(0o755)
    (tmp_path / "lens-trial").mkdir()
    step = next(r for r in _runs(job) if "scanner.lens_trial" in r)
    r = subprocess.run(["bash", "-e", "-c", step], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "PIECE": "1",
                            "GITHUB_OUTPUT": str(tmp_path / "o"), "GITHUB_STEP_SUMMARY": str(tmp_path / "s")})
    assert r.returncode == 2 and "refused" in r.stdout
    if job == "plan":                      # no inputs, as on a push of the kick file
        assert "pieces=auto" in r.stdout


# `python -m scanner.lens_trial ...` as the steps call it, on made-up prices and with the stand-ins of
# test_lens_trial_run.py. "auto" is two pieces here, and "every core" is two.
MADE_UP = """import sys
sys.path.insert(0, {root!r})
from tests import test_lens_trial_run as made_up
if __name__ == "__main__":
    lt, marking = made_up.lt, made_up.Marking()
    made_up.replaced(made_up.made_up_prices(), setattr)
    lt._score, lt.vp.default_workers, lt.config.LENS_TRIAL_PIECES = (lambda: marking), (lambda: 2), 2
    assert sys.argv[1:3] == ["-m", "scanner.lens_trial"]
    sys.exit(lt.main(sys.argv[3:]))
"""


def test_the_three_jobs_hand_each_other_the_right_files(tmp_path):
    """The jobs' own shell, one after another, each on a machine of its own, with the files carried exactly as the
    upload and download steps say. A wrong folder shows here, not after sixteen pieces."""
    (tmp_path / "made_up.py").write_text(MADE_UP.format(root=str(ROOT)))
    (tmp_path / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path}/made_up.py" "$@"\n')
    (tmp_path / "python").chmod(0o755)
    kept: dict[str, dict[str, bytes]] = {}                  # the files the jobs leave behind, by the name they give them

    def run(job: str, piece: int = 0) -> dict:
        at = tmp_path / f"machine-{job}-{piece}"
        at.mkdir()
        means = {"runner.temp": str(at), "github.run_id": "77", "matrix.piece": str(piece),
                 "github.event.inputs.pieces": ""}          # a push of the kick file has no inputs
        fill = lambda text: re.sub(r"\$\{\{ (.*?) \}\}", lambda m: means[m[1]], str(text))
        out = {"GITHUB_OUTPUT": at / "output", "GITHUB_STEP_SUMMARY": at / "summary"}
        for step in JOBS[job]["steps"]:
            uses, asked = str(step.get("uses", "")), step.get("with", {})
            if uses.startswith("actions/download-artifact"):
                names = [fill(asked["name"])] if "name" in asked else fnmatch.filter(sorted(kept), fill(asked["pattern"]))
                assert names and ("name" in asked or asked["merge-multiple"] is True)
                for inside, raw in (x for name in names for x in kept[name].items()):
                    to = pathlib.Path(fill(asked["path"])) / inside
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(raw)
            elif uses.startswith("actions/upload-artifact"):
                path = pathlib.Path(fill(asked["path"]))
                files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
                assert files, f"{job} has nothing to upload at {asked['path']}"
                kept[fill(asked["name"])] = {p.name: p.read_bytes() for p in files}
            elif "scanner.lens_trial" in step.get("run", ""):
                env = {k: fill(v) for k, v in step.get("env", {}).items()} | {k: str(v) for k, v in out.items()}
                r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=ROOT, capture_output=True, text=True,
                                   env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(at), **env})
                assert r.returncode == 0, r.stdout + r.stderr
        return {k: v.read_text() for k, v in out.items() if v.exists()}

    said = dict(line.split("=", 1) for line in run("plan")["GITHUB_OUTPUT"].splitlines())
    pieces = json.loads(said["pieces"])                     # what the matrix is made of
    assert pieces == [1, 2]
    for piece in reversed(pieces):                          # they finish in any order
        run("pieces", piece)
    page = run("pool")["GITHUB_STEP_SUMMARY"]
    assert sorted(kept) == ["lens-trial-list-77", "lens-trial-piece-77-1", "lens-trial-piece-77-2", "lens-trial-report-77"]
    assert sorted(kept["lens-trial-piece-77-2"]) == ["piece-02.json", "piece-02.npz"]
    report = kept["lens-trial-report-77"]
    assert sorted(report) == ["lens_trial.json", "lens_trial.log"]
    assert len(json.loads(report["lens_trial.json"])["answer"]["cells"]) == 12
    assert page.startswith("# The four-way test\n") and page.strip() in report["lens_trial.log"].decode()


def test_the_header_says_what_it_is_that_it_changes_nothing_and_how_to_heal_it():
    head = re.sub(r"\n#\s*", " ", WF.split("\nname:")[0])
    for want in ("It changes nothing", "One run, no second try", "Re-run failed jobs", "NO ANSWER",
                 "RUNTIME, the sum"):
        assert want in head, want
    # the sum is worked out, and with the number of pieces in force
    names, each, pieces, cores, makes = re.search(
        r"([\d,]+) x ([\d.]+) s / (\d+) pieces / (\d+) cores = (\d+) s a piece", head).groups()
    assert int(pieces) == config.LENS_TRIAL_PIECES
    assert round(int(names.replace(",", "")) * float(each) / int(pieces) / int(cores)) == int(makes)


def test_the_manuals_list_it_once_each():
    for name in ("CLAUDE.md", "OPERATIONS.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        rows = [line for line in text.splitlines() if line.startswith("| `lens_trial.yml` | manual; push ")]
        assert len(rows) == 1 and "READ-ONLY" in rows[0] and "NO ANSWER" in rows[0], name
