"""scripts/push_paths.sh - how a workflow saves what it computed (2026-12-21).

Eleven workflow steps commit through it, the bot's book included, so it is RUN
here: a real bare origin, the runner's shallow clone, and a `git` on PATH that
can drop a fetch or let a sibling job win the push. The callers are then held
to the rules the script leaves to them, and the loops that are deliberately
NOT this one are run with a failing fetch too: on 2026-12-19 a fetch of main
hung and failed, and under `bash -e` a bare fetch ends the step there, with
everything the run had made.
"""

from __future__ import annotations

import datetime as dt
import os
import pathlib
import re
import shutil
import subprocess

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WFDIR = ROOT / ".github" / "workflows"
SCRIPT = (ROOT / "scripts" / "push_paths.sh").read_text(encoding="utf-8")
GATE = (ROOT / "scripts" / "assert_staged.sh").read_text(encoding="utf-8")
BASH, GIT = shutil.which("bash"), shutil.which("git")

needs_shell = pytest.mark.skipif(
    not (BASH and GIT and shutil.which("timeout")), reason="bash, git and timeout are needed")

# The first $WORLD/fail_fetches fetches die; the sibling lands a commit just
# before each of our first $WORLD/lose_pushes pushes.
_GIT_STUB = r'''
due() { n=$(cat "$WORLD/$1"); [ "$n" -gt 0 ] && echo $((n - 1)) > "$WORLD/$1"; }
case "$1" in
  fetch) if due fail_fetches; then echo "fatal: unable to access origin: Connection timed out" >&2; exit 128; fi ;;
  push)  if due lose_pushes; then PATH="$REAL_PATH" bash "$WORLD/sibling.sh"; fi ;;
esac
exec "$REAL_GIT" "$@"
'''
_SIBLING = r'''set -e
cd "$WORLD/sibling"
git fetch -q origin main
git reset -q --hard origin/main
cp -R "$WORLD/payload/." .
echo x >> sibling.log
git add -A
git commit -qm "sibling"
git push -q origin HEAD:main
'''
FILES = {"data/a.json": "v0", "data/charts/x.json": "v0", "data/charts/gone.json": "v0",
         "other.txt": "v0", "scripts/push_paths.sh": SCRIPT, "scripts/assert_staged.sh": GATE}


class World:
    def __init__(self, tmp: pathlib.Path):
        self.tmp, self.origin = tmp, tmp / "origin.git"
        self.runner, self.sibling = tmp / "runner", tmp / "sibling"
        (tmp / "bin").mkdir()
        (tmp / "payload").mkdir()
        (tmp / "sibling.sh").write_text(_SIBLING, encoding="utf-8")
        self.lose(fetches=0, pushes=0)
        self.env = {
            "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "REAL_PATH": os.environ["PATH"], "REAL_GIT": GIT, "WORLD": str(tmp),
            # a runner has no developer config: no signing, hooks or aliases
            "HOME": str(tmp), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "TZ": "Australia/Melbourne"}      # so a stamp that forgot `date -u` shows
        self.stub("git", _GIT_STUB)
        self.stub("sleep", 'echo "$1" >> "$WORLD/slept"\n')
        self.stub("python", 'echo "python must not run here: $*" >&2; exit 97\n')
        self.git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self._clone(self.sibling, "sibling")
        self.write(self.sibling, FILES)
        self.git(self.sibling, "add", "-A")
        self.git(self.sibling, "commit", "-qm", "seed")
        self.git(self.sibling, "push", "-q", "origin", "HEAD:main")
        # actions/checkout's shallow clone; a file:// URL so --depth is honoured
        self._clone(self.runner, "github-actions[bot]", "--depth", "1", "--branch", "main")

    def _clone(self, to: pathlib.Path, who: str, *args) -> None:
        self.git(self.tmp, "clone", "-q", *args, self.origin.as_uri(), str(to))
        self.git(to, "config", "user.name", who)
        self.git(to, "config", "user.email", "x@example.invalid")

    def git(self, cwd, *args) -> str:
        p = subprocess.run([GIT, *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        assert p.returncode == 0, f"git {' '.join(args)}: {p.stderr}"
        return p.stdout.strip()

    def stub(self, name: str, body: str) -> None:
        f = self.tmp / "bin" / name
        f.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
        f.chmod(0o755)

    @staticmethod
    def write(repo: pathlib.Path, files: dict) -> None:
        for rel, text in files.items():
            f = repo / rel
            if text is None:
                f.unlink()
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text, encoding="utf-8")

    def made(self, files: dict) -> None:
        """What this run generated, staged one path at a time as every caller does."""
        self.write(self.runner, files)
        for rel in files:
            self.git(self.runner, "add", "--", rel)

    def lose(self, *, fetches=0, pushes=0) -> None:
        (self.tmp / "fail_fetches").write_text(str(fetches))
        (self.tmp / "lose_pushes").write_text(str(pushes))

    def sibling_pushes(self, files: dict) -> None:
        """Another job's commit reaches main while this run is still working."""
        self.write(self.tmp / "payload", files)
        subprocess.run([BASH, str(self.tmp / "sibling.sh")], check=True, capture_output=True,
                       env={**self.env, "PATH": self.env["REAL_PATH"]})

    def sh(self, body: str, **env) -> tuple[int, str]:
        """A step body, run the way Actions runs it."""
        p = subprocess.run([BASH, "-e", "-c", body], cwd=self.runner, env={**self.env, **env},
                           capture_output=True, text=True, timeout=100)
        return p.returncode, p.stdout + p.stderr

    def push(self, *paths, flag="", message="data: scan %Y-%m-%d %H:%M UTC") -> tuple[int, str]:
        return self.sh(f'bash scripts/push_paths.sh {flag} "{message}" main {" ".join(paths)}')

    def on_main(self, path: str):
        p = subprocess.run([GIT, "show", f"main:{path}"], cwd=self.origin, env=self.env,
                           capture_output=True, text=True)
        return p.stdout if p.returncode == 0 else None

    def log(self) -> list[str]:
        """main's commits after the seed, newest first."""
        return self.git(self.origin, "log", "--format=%an|%s", "main").splitlines()[:-1]

    def slept(self) -> list[str]:
        f = self.tmp / "slept"
        return f.read_text().split() if f.exists() else []


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# -- the script, run ----------------------------------------------------------

@needs_shell
def test_what_the_step_staged_reaches_main_in_one_stamped_commit(world):
    world.made({"data/a.json": "ours"})
    rc, out = world.push("data/a.json", "data/never_written.json")
    assert rc == 0, out
    assert "Pushed to main." in out
    assert world.on_main("data/a.json") == "ours"
    [top] = world.log()
    stamp = re.fullmatch(r"github-actions\[bot\]\|data: scan (\d{4}-\d\d-\d\d \d\d:\d\d) UTC", top)
    assert stamp, top
    age = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.datetime.strptime(
        stamp[1], "%Y-%m-%d %H:%M")
    assert dt.timedelta(0) <= age < dt.timedelta(minutes=5), "the stamp is UTC, and now"
    assert world.slept() == []


@needs_shell
def test_a_lost_race_is_run_again_on_the_newer_main_and_keeps_the_siblings_work(world):
    world.made({"data/a.json": "ours"})
    world.write(world.tmp / "payload", {"data/a.json": "sibling", "other.txt": "sibling"})
    world.lose(pushes=1)
    rc, out = world.push("data/a.json")
    assert rc == 0, out
    assert "Push race - retry 1" in out and world.slept() == ["3"]
    assert world.on_main("data/a.json") == "ours", "the latest run wins its own files"
    assert world.on_main("other.txt") == "sibling", "and only its own files"
    assert [line.split("|")[0] for line in world.log()] == ["github-actions[bot]", "sibling"]


@needs_shell
@pytest.mark.parametrize("failed,slept", [(1, ["3"]), (4, ["3", "6", "9", "12"])])
def test_a_failed_fetch_costs_one_try_not_the_run(world, failed, slept):
    world.made({"data/a.json": "ours"})
    world.lose(fetches=failed)
    rc, out = world.push("data/a.json")
    assert rc == 0, out
    assert f"git fetch failed (try {failed} of 5)" in out and world.slept() == slept
    assert world.on_main("data/a.json") == "ours"


@needs_shell
def test_a_listed_path_this_run_did_not_write_stays_as_the_sibling_left_it(world):
    """TOP100 #42: several listed paths exist only sometimes (the unassigned
    book). Not in this run's commit means this run did not make it, so main's
    copy is the newer one."""
    world.made({"data/a.json": "ours"})
    world.sibling_pushes({"data/sometimes.json": "sibling"})
    rc, out = world.push("data/a.json", "data/sometimes.json")
    assert rc == 0, out
    assert world.on_main("data/sometimes.json") == "sibling", "a sibling's file was deleted"
    assert world.on_main("data/a.json") == "ours"


@needs_shell
def test_a_listed_folder_loses_the_files_the_run_pruned(world):
    world.write(world.runner, {"data/charts/x.json": "ours", "data/charts/gone.json": None})
    world.git(world.runner, "add", "-A", "--", "data/charts")
    rc, out = world.push("data/charts")
    assert rc == 0, out
    assert world.on_main("data/charts/x.json") == "ours"
    assert world.on_main("data/charts/gone.json") is None, "a pruned file came back"


@needs_shell
@pytest.mark.parametrize("lost", [{"pushes": 5}, {"fetches": 5}])
def test_five_lost_tries_end_red_with_none_of_our_work_on_main(world, lost):
    world.made({"data/a.json": "ours"})
    world.lose(**lost)
    rc, out = world.push("data/a.json")
    assert rc == 1, out
    assert "Could not push after retries" in out
    assert world.slept() == ["3", "6", "9", "12", "15"]
    assert not [line for line in world.log() if not line.startswith("sibling|")]


@needs_shell
def test_a_main_that_already_has_it_is_a_green_no_op(world):
    world.made({"data/a.json": "ours"})
    world.sibling_pushes({"data/a.json": "ours"})
    rc, out = world.push("data/a.json")
    assert rc == 0, out
    assert "Nothing new vs main." in out
    assert world.log() == ["sibling|sibling"]


@needs_shell
def test_the_combined_book_is_rebuilt_on_the_tree_each_try_lands_on(world):
    """A derived file shared by every scan-group workflow (2026-07-20): this
    run's own copy was computed beside an older sibling, so it is regenerated
    after every reset, and never committed as it was."""
    world.stub("python", '[ "$*" = "-m scanner.broker.vivek_run --rebuild-combined" ] || exit 97\n'
                         'echo run >> "$WORLD/rebuilds"\n'
                         'cat data/a.json other.txt > data/combined.json\n')
    world.made({"data/a.json": "ours", "data/combined.json": "STALE"})
    world.write(world.tmp / "payload", {"other.txt": "+sibling"})
    world.lose(pushes=1)
    rc, out = world.push("data/a.json", "data/combined.json", flag="--rebuild-book")
    assert rc == 0, out
    assert world.on_main("data/combined.json") == "ours+sibling"
    assert (world.tmp / "rebuilds").read_text().split() == ["run", "run"]


@needs_shell
def test_a_sibling_that_rewrites_the_script_does_not_derail_a_run_in_flight(world):
    """`git reset --hard` replaces the very file bash is running."""
    world.made({"data/a.json": "ours"})
    world.sibling_pushes({"scripts/push_paths.sh": "#!/usr/bin/env bash\nexit 99\n" * 200})
    rc, out = world.push("data/a.json")
    assert rc == 0, out
    assert world.on_main("data/a.json") == "ours"
    # What makes that hold whatever git does to the file: bash has read all of
    # it before the first command runs, and never goes back for more.
    code = [line for line in SCRIPT.splitlines() if line.strip() and not line.startswith("#")]
    assert code[:2] == ["set -eu", "main() {"] and code[-2:] == ["}", 'main "$@"; exit $?']


@needs_shell
def test_a_call_that_names_no_paths_is_refused(world):
    """With an empty list every try would end on "Nothing new" - a green run
    that saved nothing."""
    world.made({"data/a.json": "ours"})
    rc, out = world.push()
    assert rc == 2 and "::error::usage" in out, out
    assert world.log() == []


# -- the callers --------------------------------------------------------------

def _code(body: str) -> list[str]:
    return [line.strip() for line in body.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def _steps(text: str) -> list[str]:
    """Every run block of a workflow."""
    return [str(step["run"]) for job in (yaml.safe_load(text).get("jobs") or {}).values()
            for step in job.get("steps") or [] if step.get("run")]


CALLERS = {(f.name, i): body for f in sorted(WFDIR.glob("*.yml"))
           for i, body in enumerate(_steps(f.read_text(encoding="utf-8")))
           if "scripts/push_paths.sh" in "\n".join(_code(body))}


@pytest.mark.parametrize("where", CALLERS, ids=lambda w: w[0])
def test_every_caller_stages_and_gates_before_it_pushes(where):
    code = _code(CALLERS[where])
    [at] = [i for i, line in enumerate(code) if "scripts/push_paths.sh" in line]
    call = re.fullmatch(r'bash scripts/push_paths\.sh (--rebuild-book )?"data: [^"]+" '
                        r'(main|"\$BRANCH") (\$PATHS|"\$OUT")', code[at])
    assert call, code[at]
    if call[2] != "main":
        assert 'BRANCH="${GITHUB_REF_NAME}"' in code, "a kick writes the branch it came from"
    # the combined book is derived: whoever commits it rebuilds it, and nobody else
    assert bool(call[1]) == ("journal/vivek_bot_book.json" in "\n".join(code)), code[at]
    assert any(line.startswith("git add ") or "; do git add " in line for line in code[:at])
    assert not any(line.startswith("git add ") for line in code[at:]), "staged after the push"
    assert any(line.startswith("if git diff --cached --quiet; then") for line in code[:at]), (
        "with an empty index `git commit` fails, and a quiet night goes red")
    gates = [i for i, line in enumerate(code)
             if "scripts/assert_staged.sh" in line or line.startswith("if ! git diff --quiet -- ")]
    assert not gates or max(gates) < at, "the must-change gate has to run before the push"


def test_no_workflow_carries_its_own_copy_of_the_loop():
    """Four loops are deliberately different: resize_book regenerates the book
    on every try, close_position and backup_book rebase their one commit, and
    alert_returns stages its own files only (the script's `git add -A` takes
    in whatever else a job left in the tree)."""
    own = {f.name for f in WFDIR.glob("*.yml")
           if any(line.startswith(("git push", "if git push")) for body in
                  _steps(f.read_text(encoding="utf-8")) for line in _code(body))}
    assert own == {"alert_returns.yml", "backup_book.yml", "close_position.yml",
                   "resize_book.yml"}, "push through scripts/push_paths.sh instead"
    assert len(CALLERS) == 12, sorted(CALLERS)


# -- two whole steps, run -----------------------------------------------------

def _step(wf: str, fragment: str) -> str:
    [body] = [b for b in _steps((WFDIR / wf).read_text(encoding="utf-8")) if fragment in b]
    return body


BACKTEST_OUT = "public/data/vivek_backtest_longonly.json"


@pytest.fixture
def backtest(world):
    """vivek_backtest.yml's step, with a python that writes the market's leg."""
    world.stub("python", 'mkdir -p public/data; echo "$4" >> ' + BACKTEST_OUT + "\n")
    world.made({BACKTEST_OUT: "seed\n"})
    return world


@needs_shell
def test_the_monthly_backtest_publishes_each_market_as_it_finishes(backtest):
    backtest.lose(fetches=1)
    rc, out = backtest.sh(_step("vivek_backtest.yml", "commit_push()"))
    assert rc == 0, out
    assert backtest.on_main(BACKTEST_OUT) == "seed\nnasdaq\nasx\ncrypto\n"
    assert [re.sub(r" \d{4}-.*", "", line) for line in backtest.log()] == [
        f"github-actions[bot]|data: VIVEK backtest (long-only) [{m}]"
        for m in ("crypto", "asx", "nasdaq")]


@needs_shell
def test_a_backtest_that_never_pushed_stops_red_at_that_market(backtest):
    """TOP100 #43: it used to go green with the result only on a deleted runner."""
    backtest.lose(fetches=5)
    rc, out = backtest.sh(_step("vivek_backtest.yml", "commit_push()"))
    assert rc == 1, out
    assert "Could not push after retries" in out
    assert (backtest.runner / BACKTEST_OUT).read_text() == "seed\nnasdaq\n", (
        "the remaining markets ran against a tree that could not be published")


@needs_shell
def test_a_failed_fetch_does_not_lose_the_nights_edge_ledgers(world):
    body = _step("alert_returns.yml", 'git commit -m "data: edge ledgers')
    ledgers = ["data/alert_forward_returns.json", "data/edge_rosters.json",
               "data/edge_rosters/2026-12.json", "public/data/book_stress.json",
               "public/data/edge_summary.json"]
    world.write(world.runner, {**{rel: "ours" for rel in ledgers}, "stray.txt": "x"})
    world.lose(fetches=1, pushes=1)
    rc, out = world.sh(body.replace("/tmp/", f"{world.tmp}/"))
    assert rc == 0, out
    assert "git fetch failed (try 1 of 5)" in out and "Push race - retry 2" in out
    assert [world.on_main(rel) for rel in ledgers] == ["ours"] * 5
    assert world.on_main("stray.txt") is None, "only its own files"
    assert [line.split("|")[0] for line in world.log()] == ["github-actions[bot]", "sibling"]
