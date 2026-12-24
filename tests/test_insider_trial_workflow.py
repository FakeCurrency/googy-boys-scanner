"""insider_trial.yml -- the pins (24 Dec 2026).

The insider rule's exam on GitHub, in pieces. What is pinned: it changes nothing and commits nothing, the one thing
its button asks for is whose list of purchases to read, it is never handed the line that says who is asking at the SEC,
a lost piece can be run again without a report on part of the list, and the scans keep their runners. The workflow-wide
rules (valid shell, declared permissions, first-party actions) are tests/test_workflow_hardening.py's. The kick file is
NOT expected to exist: the pass mark allows one run, so pushing it is a decision, not a chore.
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

from scanner import config, insider_trial as it

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLDER = ROOT / ".github" / "workflows"
WF = (FOLDER / "insider_trial.yml").read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]                 # PyYAML reads a bare `on:` as True
JOBS = DOC["jobs"]
KICK = ".github/insider-trial-kick"
COMMAND = {"plan": "plan", "pieces": "piece", "pool": "pool"}
HEAD = re.sub(r"\n#\s*", " ", WF.split("\nname:")[0])


def _runs(job: str) -> list[str]:
    return [s["run"] for s in JOBS[job]["steps"] if "run" in s]


def _command(job: str) -> list[str]:
    """The one python line of a job as the module's main() is handed it."""
    folded = re.sub(r"\\\n\s*", " ", "\n".join(_runs(job)))
    found = re.findall(r"python -m scanner\.insider_trial ([^\n]*?) 2>&1 \| tee ", folded)
    assert len(found) == 1, f"{job} must run scanner.insider_trial once, through tee"
    return shlex.split(found[0])


def _uses(job: str, action: str) -> list[dict]:
    return [s for s in JOBS[job]["steps"] if str(s.get("uses", "")).startswith(action)]


def test_it_reads_only_and_commits_nothing():
    assert DOC["permissions"] == {"contents": "read", "actions": "read"}
    assert set(JOBS) == {"plan", "pieces", "pool"} and not any("permissions" in j for j in JOBS.values())
    code = "\n".join(line for line in WF.splitlines() if not line.lstrip().startswith("#"))
    for banned in ("git add", "git commit", "git push", ": write", "secrets."):
        assert banned not in code, banned
    assert DOC["concurrency"] == {"group": "insider-trial-${{ github.ref_name }}", "cancel-in-progress": False}
    for job in JOBS:
        guard = JOBS[job]["steps"][-1]
        assert guard["name"] == "Nothing under public/data moved" and guard["if"] == "always()", job
        assert "git status --porcelain -- public/data" in guard["run"] and "exit 1" in guard["run"], job


def test_it_never_sees_the_secs_line():
    assert "SEC_USER_AGENT" not in WF and "secrets" not in WF.split("\nname:")[1]
    assert "It asks the SEC for nothing" in HEAD
    code = pathlib.Path(it.__file__).read_text(encoding="utf-8")
    assert "sec.gov" not in code and "environ" not in code


def test_it_has_no_clock_so_the_watchdog_does_not_watch_it():
    assert "schedule" not in ON and "workflow_run" not in ON
    assert "insider_trial" not in str(config.WATCHDOG_RUNS) and "no WATCHDOG_RUNS entry" in HEAD


def test_it_starts_by_hand_or_by_its_own_kick_file_which_is_not_in_the_repo():
    assert set(ON) == {"push", "workflow_dispatch"} and ON["push"] == {"paths": [KICK]}
    for wf in FOLDER.glob("*.yml"):
        if wf.name != "insider_trial.yml":
            assert KICK not in wf.read_text(encoding="utf-8"), f"{wf.name} would fire with it"
    assert not (ROOT / KICK).exists(), "one run is allowed: pushing it is a decision"


def test_the_button_asks_whose_list_of_purchases_to_read_and_nothing_else():
    """The pass mark was fixed before the run: a list, a hold or a bar to pick on the form would be a second try."""
    inputs = ON["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"lines_run"} and (inputs["lines_run"]["type"], inputs["lines_run"]["required"]) == ("string", True)
    assert "--pieces 16" in "\n".join(_runs("plan")) and config.LENS_TRIAL_PIECES == 16


def _which(tmp_path, asked: str, kick: str | None = None) -> tuple[int, str, str]:
    """The step that finds the number, run the way GitHub runs it: (exit code, what it said, what it handed on)."""
    (tmp_path / ".github").mkdir(exist_ok=True)
    if kick is not None:
        (tmp_path / KICK).write_text(kick)
    step = next(s for s in JOBS["plan"]["steps"] if s.get("id") == "lines")
    assert step["env"] == {"IN_RUN": "${{ github.event.inputs.lines_run }}"}
    out = tmp_path / "out"
    out.write_text("")
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "IN_RUN": asked, "GITHUB_OUTPUT": str(out)})
    return r.returncode, r.stdout, out.read_text()


def test_the_run_number_comes_off_the_button_or_out_of_the_kick_file(tmp_path):
    assert _which(tmp_path, "51486281882")[::2] == (0, "run=51486281882\n")
    assert "digits at the end" in _which(tmp_path, "2")[1], "GitHub shows a run as #2 first"
    assert _which(tmp_path, "", "51486281883\n")[::2] == (0, "run=51486281883\n")
    assert _which(tmp_path, " 51486281882 ", "1")[::2] == (0, "run=51486281882\n"), "the button wins"
    (tmp_path / "gone").mkdir()
    code, said, handed = _which(tmp_path / "gone", "", None)                # the push that takes the kick file out
    assert (code, handed) == (1, "") and "takes the kick file out" in said
    for bad in ("", "go", "123", "51486281882; echo x", "$(id)", "51486281882/../x"):
        code, said, handed = _which(tmp_path, "", bad)
        assert (code, handed) == (1, "") and "::error::" in said, bad


def test_the_purchases_come_from_that_runs_own_artifact_once():
    fetch = next(s for s in JOBS["plan"]["steps"] if s.get("name") == "Fetch the list of purchases")
    assert fetch["uses"] == "actions/download-artifact@v7"
    assert fetch["with"] == {"name": "insider-lines-${{ steps.lines.outputs.run }}", "run-id": "${{ steps.lines.outputs.run }}",
                             "github-token": "${{ github.token }}", "path": "${{ runner.temp }}/insider-trial/list"}
    check = yaml.safe_load((FOLDER / "sec_data_check.yml").read_text(encoding="utf-8"))["jobs"]["check"]["steps"]
    left = next(s for s in check if s.get("name") == "Upload the list of purchases")["with"]
    assert left["name"] == "insider-lines-${{ github.run_id }}"
    file = re.search(r"--lines-out \"\$OUT/lines/(\S+)\"", "\n".join(s.get("run", "") for s in check))[1]
    assert f'--lines "$OUT/list/{file}"' in "\n".join(_runs("plan")) and f'--lines "$IN/list/{file}"' in "\n".join(_runs("pool"))
    assert WF.count("run-id:") == 1, "the pool reads the plan's copy of it"


@pytest.mark.parametrize("job", list(JOBS))
def test_the_module_takes_the_command_each_job_gives_it(job):
    """The step's own line through the module's own parser: a flag renamed on one side only stops here."""
    a = it.parser().parse_args(["3" if word == "$PIECE" else word for word in _command(job)])
    assert a.cmd == COMMAND[job]
    if job == "plan":
        assert (a.out, a.pieces, a.github_output) == ("$OUT/list/universe.json", "16", "$GITHUB_OUTPUT")
    else:
        assert a.universe.endswith("/list/universe.json")
    if job == "pieces":
        assert a.piece == 3
    if job == "pool":
        assert a.workers == 1 and a.summary_md == "$GITHUB_STEP_SUMMARY", "the report is read on the run's page too"


def test_the_pieces_run_side_by_side_leave_runners_free_and_keep_going():
    job = JOBS["pieces"]
    assert job["needs"] == "plan" and job["strategy"]["fail-fast"] is False
    assert job["strategy"]["max-parallel"] == 8, "the scans need runners too"
    assert job["strategy"]["matrix"] == {"piece": "${{ fromJSON(needs.plan.outputs.pieces) }}"}
    assert JOBS["plan"]["outputs"] == {"pieces": "${{ steps.list.outputs.pieces }}"}
    assert all(0 < JOBS[j]["timeout-minutes"] <= 120 for j in JOBS)


def test_it_uses_the_same_actions_as_the_four_way_test():
    """Those ran on GitHub on 23 Dec 2026, so the file hand-over is known to work with these versions."""
    used = lambda jobs: {s["uses"] for j in jobs.values() for s in j["steps"] if "uses" in s}
    assert used(JOBS) == used(yaml.safe_load((FOLDER / "lens_trial.yml").read_text(encoding="utf-8"))["jobs"])


def test_the_pool_only_runs_when_every_piece_succeeded():
    pool = JOBS["pool"]
    assert pool["needs"] == ["plan", "pieces"] and "if" not in pool


def test_the_files_pass_between_the_jobs_under_one_name_and_a_rerun_replaces_them():
    up = {j: _uses(j, "actions/upload-artifact")[0]["with"] for j in JOBS}
    down = {j: [s["with"] for s in _uses(j, "actions/download-artifact")] for j in JOBS}
    assert all(w["overwrite"] is True for w in up.values()), "a re-run may not trip over the first try"
    assert down["pieces"][0]["name"] == down["pool"][0]["name"] == up["plan"]["name"]
    assert up["pieces"]["name"] == "insider-trial-piece-${{ github.run_id }}-${{ matrix.piece }}"
    assert down["pool"][1] == {"pattern": "insider-trial-piece-${{ github.run_id }}-*", "merge-multiple": True,
                               "path": "${{ runner.temp }}/insider-trial/pieces"}
    assert up["plan"]["if-no-files-found"] == up["pieces"]["if-no-files-found"] == "error"
    assert up["plan"]["retention-days"] == up["pieces"]["retention-days"] == 7 and "kept 7 days" in HEAD
    report = _uses("pool", "actions/upload-artifact")[0]
    assert report["if"] == "always()" and report["with"]["retention-days"] == 90
    assert all(w["path"].startswith("${{ runner.temp }}/insider-trial/") for w in up.values())


def test_the_shell_is_valid_and_no_input_is_pasted_into_it():
    for job in JOBS:
        for run in _runs(job):
            assert "${{" not in run, f"{job}: a value reaches the shell through env only"
            assert "public/data/" not in run, job
            assert subprocess.run(["bash", "-n"], input=run, text=True, capture_output=True).returncode == 0
            assert "| tee" not in run or "set -o pipefail" in run, "a tee'd failure must stay a failure"


# `python -m scanner.insider_trial ...` as the steps call it, on the made-up market of tests/insider_made_up.py.
MADE_UP = """import sys
sys.path.insert(0, {root!r})
from scanner import config, insider_trial as it
from tests import insider_made_up as made_up
if __name__ == "__main__":
    made_up.replaced(made_up.market(45), setattr)
    config.LENS_TRIAL_ALIKE_MIN, config.INSIDER_TRIAL_BLIND_RUNS, config.LENS_TRIAL_LUCK_DRAWS = 3, 4, 300
    assert sys.argv[1:3] == ["-m", "scanner.insider_trial"]
    sys.exit(it.main(sys.argv[3:]))
"""


def test_the_three_jobs_hand_each_other_the_right_files(tmp_path):
    """The jobs' own shell, one after another, each on a machine of its own, with the files carried exactly as the
    upload and download steps say. A wrong folder shows here, not after sixteen pieces."""
    from tests import insider_made_up as made_up
    (tmp_path / "made_up.py").write_text(MADE_UP.format(root=str(ROOT)))
    (tmp_path / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path}/made_up.py" "$@"\n')
    (tmp_path / "python").chmod(0o755)
    lines = made_up.write_lines(tmp_path / "l.gz", made_up.lines_doc(made_up.market(45)))
    kept = {"insider-lines-51486281882": {"insider_lines.json.gz": lines.read_bytes()}}      # what the SEC data check left

    def run(job: str, piece: int = 0) -> dict:
        at = tmp_path / f"machine-{job}-{piece}"
        at.mkdir()
        means = {"runner.temp": str(at), "github.run_id": "77", "matrix.piece": str(piece), "github.token": "t",
                 "github.event.inputs.lines_run": "51486281882"}
        fill = lambda text: re.sub(r"\$\{\{ (.*?) \}\}", lambda m: means[m[1]], str(text))
        out = {"GITHUB_OUTPUT": at / "output", "GITHUB_STEP_SUMMARY": at / "summary"}
        for step in JOBS[job]["steps"]:
            uses, asked = str(step.get("uses", "")), step.get("with", {})
            if uses.startswith("actions/download-artifact"):
                names = [fill(asked["name"])] if "name" in asked else fnmatch.filter(sorted(kept), fill(asked["pattern"]))
                assert names
                for inside, raw in (x for name in names for x in kept[name].items()):
                    to = pathlib.Path(fill(asked["path"])) / inside
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(raw)
            elif uses.startswith("actions/upload-artifact"):
                files = sorted(p for p in pathlib.Path(fill(asked["path"])).rglob("*") if p.is_file())
                assert files, f"{job} has nothing to upload at {asked['path']}"
                kept[fill(asked["name"])] = {p.name: p.read_bytes() for p in files}
            elif "scanner.insider_trial" in step.get("run", "") or step.get("id") == "lines":
                env = {k: fill(v) for k, v in step.get("env", {}).items()} | {k: str(v) for k, v in out.items()}
                r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=ROOT, capture_output=True, text=True,
                                   env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(at), **env})
                assert r.returncode == 0, r.stdout + r.stderr
                if step.get("id") == "lines":
                    means["steps.lines.outputs.run"] = out["GITHUB_OUTPUT"].read_text().strip().split("=")[1]
        return {k: v.read_text() for k, v in out.items() if v.exists()}

    said = dict(line.split("=", 1) for line in run("plan")["GITHUB_OUTPUT"].splitlines())
    pieces = json.loads(said["pieces"])                     # what the matrix is made of
    assert pieces == list(range(1, 17))
    assert sorted(kept["insider-trial-list-77"]) == ["insider_lines.json.gz", "universe.json"]
    for piece in reversed(pieces):                          # they finish in any order
        run("pieces", piece)
    page = run("pool")["GITHUB_STEP_SUMMARY"]
    assert sorted(kept["insider-trial-piece-77-2"]) == ["piece-02.json", "piece-02.npz"]
    report = kept["insider-trial-report-77"]
    assert sorted(report) == ["insider_trial.json", "insider_trial.log", "insider_trial.md", "marks.json"]
    log = report["insider_trial.log"].decode()
    assert page.startswith("# The insider rule's exam\n") and page.strip() in log and "@@END trades" in log
    assert set(json.loads(report["marks.json"])["lists"]) == {"scanner", "us"}


@pytest.mark.parametrize("job", list(JOBS))
def test_a_refusal_turns_the_step_red(job, tmp_path):
    """The step's own shell the way GitHub runs it (bash -e) with a python that refuses: exit 2 comes through tee."""
    (tmp_path / "python").write_text("#!/bin/sh\necho refused\nexit 2\n")
    (tmp_path / "python").chmod(0o755)
    (tmp_path / "insider-trial").mkdir()
    step = next(r for r in _runs(job) if "scanner.insider_trial" in r)
    r = subprocess.run(["bash", "-e", "-c", step], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "PIECE": "1",
                            "GITHUB_OUTPUT": str(tmp_path / "o"), "GITHUB_STEP_SUMMARY": str(tmp_path / "s")})
    assert r.returncode == 2 and "refused" in r.stdout


def test_the_header_says_what_it_is_that_it_changes_nothing_and_how_to_heal_it():
    for want in ("It changes nothing", "One run, no second try", "Re-run failed jobs", "NO ANSWER", "RUNTIME, the sum",
                 "no fallback list", "take the file out before merging"):
        assert want in HEAD, want
    names, pieces, each = re.search(r"([\d,]+) names / (\d+) pieces = (\d+) bars", HEAD).groups()
    assert int(pieces) == config.LENS_TRIAL_PIECES and -(-int(names.replace(",", "")) // int(pieces)) == int(each)


def test_the_manuals_list_it_once_each_and_count_it():
    for name in ("CLAUDE.md", "OPERATIONS.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        rows = [line for line in text.splitlines() if line.startswith("| `insider_trial.yml` | manual; push ")]
        assert len(rows) == 1 and "READ-ONLY" in rows[0] and "NO ANSWER" in rows[0] and KICK in rows[0], name
        assert "insider-lines-" in rows[0] and "One run" in rows[0], name
        assert re.search(rf"Workflows \((?:all )?{len(list(FOLDER.glob('*.yml')))}\)", text), name
