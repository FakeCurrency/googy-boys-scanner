"""Workflow hardening — TOP100 #52/#54/#55/#56 (2026-07-28).

Four fixes with one shape in common: each removed a way for a scheduled job to
finish GREEN while doing less than it claimed. None of them has any Python to
exercise, all of them are a one-line edit away from coming back, and every
regression is invisible until the day you need the thing that stopped working.

The three mechanics being pinned, because the assertions below are unreadable
without them:

  1. `git add a b` is ALL-OR-NOTHING. With `b` missing it exits 128 with
     "pathspec did not match any files" and stages NEITHER — verified in a
     scratch repo, not inferred from the docs. Paired with `2>/dev/null ||
     true` (the form this repo used in two places) it swallows both the
     message and the status, and the next line finds an empty index.

  2. A tolerated step needs a DISCRIMINATOR, not just tolerance. "Specs was
     allowed to fail" and "Specs succeeded and wrote nothing" want opposite
     responses — a warning and a red job — and a step that only sets
     `continue-on-error` cannot tell a later step which one happened.

  3. `assert_staged` is the house answer to silent-failure, and it is the
     WRONG answer where a no-op is legitimate. Two places here prove it: a
     quiet confluence night. Asserting
     must-change in either would fail on the normal case, which is how a gate
     gets deleted rather than fixed.
"""

import copy
import functools
import pathlib
import re
import subprocess

import pytest

from scanner import config
from tests.test_push_paths import World, needs_shell

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows"
ALL_WF = sorted(WF.glob("*.yml"))


@functools.lru_cache(maxsize=None)
def _parsed(name):
    """Each workflow is parsed ONCE per run (REFINE200, 2026-10-14). The sweeps
    in this suite used to re-read and yaml.safe_load a workflow per call --
    1,771 parses of scan.yml for one test, 55s of a 0.4s test. Callers get a
    deep copy from `_load`, so a test that edits the doc cannot leak the edit
    into the next one."""
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))


def _load(name):
    return copy.deepcopy(_parsed(name))


def _text(name):
    return (WF / name).read_text(encoding="utf-8")


def _step(doc, job, name_fragment):
    for s in doc["jobs"][job]["steps"]:
        if name_fragment.lower() in str(s.get("name", "")).lower():
            return s
    raise AssertionError(f"no step matching {name_fragment!r} in {job}")


# --------------------------------------------------------------------------
# #52 / #54 — staging is per-path, everywhere
# --------------------------------------------------------------------------

def _code(text: str):
    """(lineno, line) for lines that are not comments.

    Every test below asks whether a workflow CALLS something or RUNS something.
    A plain substring search cannot answer that in this repo, because the
    reasoning for each of these decisions is written into the YAML beside it —
    so the comment explaining why `assert_staged` is deliberately absent from a
    step contains the string "assert_staged", and a naive `not in` reads the
    justification as the offence. Ask about code, read code.
    """
    for i, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if s and not s.startswith("#"):
            yield i, s


# Tokens that end the pathspec list on a `git add` line.
_ENDS_ARGS = ("|", "&&", ";", "2>/dev/null", ">/dev/null", "#")


def _git_add_paths(line: str):
    """Pathspecs a `git add` line stages, or None if the line is not one.

    Returns [] for the pathspec-free forms (`git add -A`, `git add -u`), which
    are a different construct with none of this failure mode: they cannot fail
    on a missing pathspec because they name none.
    """
    m = re.match(r"^git add\b(.*)$", line)
    if not m:
        return None
    out = []
    for tok in m.group(1).split():
        if tok in _ENDS_ARGS or tok.startswith(("2>", ">", "|", "#")):
            break
        if tok == "--" or tok.startswith("-"):
            continue
        out.append(tok)
    return out


@pytest.mark.parametrize("wf", [f.name for f in ALL_WF])
def test_every_run_block_is_valid_shell(wf):
    """`bash -n` on every step body — the cheapest gate this repo did not have.

    A YAML parse proves the file is well-formed YAML, which says nothing about
    the shell inside the `run:` scalars, and a broken `if`/`for`/`fi` in there
    is only discovered by dispatching the workflow. For the manual ones
    (close_position, test_alerts) that means discovering it at the
    moment you need them, which for a manual close is the moment you are
    already trying to record a real trade.
    """
    doc = _load(wf)
    broken = []
    for job, spec in (doc.get("jobs") or {}).items():
        for step in (spec.get("steps") or []):
            body = step.get("run")
            if not body or "bash" not in (step.get("shell") or "bash"):
                continue
            p = subprocess.run(["bash", "-n"], input=str(body),
                               text=True, capture_output=True)
            if p.returncode != 0:
                broken.append(f"{job}:{step.get('name', '?')}: "
                              f"{p.stderr.strip()}")
    assert not broken, "\n  ".join(broken)


def test_no_git_add_stages_more_than_one_path_at_a_time():
    """The all-or-nothing bug, banned repo-wide rather than fixed file by file.

    `git add a b` is ALL-OR-NOTHING: with `b` missing it exits 128 with
    "pathspec did not match any files" and stages NEITHER (verified in a
    scratch repo, not assumed). That construct took confluence.yml and
    phasemap.yml down.

    The ban is on the SHAPE, not on the spelling. The first version of this
    test matched `git add $PATHS` and passed while close_position.yml was
    staging two literal paths in one call, in the workflow that edits the only
    track record — the same bug with the list written out instead of held in a
    variable. Count pathspecs; do not pattern-match the variable.
    """
    offenders = []
    for f in ALL_WF:
        for i, line in _code(f.read_text(encoding="utf-8")):
            paths = _git_add_paths(line)
            if paths is not None and len(paths) > 1:
                offenders.append(f"{f.name}:{i}: {line}")
    assert not offenders, (
        "git add is all-or-nothing across its pathspecs — one missing path "
        "stages NONE of them. Stage one at a time:\n  " + "\n  ".join(offenders)
    )


def test_a_swallowed_git_add_always_has_something_downstream_that_can_tell():
    """`|| true` on a `git add` is allowed — but only where it stays legible.

    It was never the `git add` that was fatal, it was the PAIRING: the status
    is discarded, so the empty index that follows reads as "nothing changed",
    and in these workflows that is also the true and common outcome. One icon,
    two questions.

    Swallowing is sometimes right. close_position.yml stages ten paths of which
    roughly six are legitimately absent on any given close (a bot close never
    touches scalp_journal), so announcing each absentee would print six lines
    of noise every run. What makes it survivable there is not the silence but
    what comes after it: an `assert_staged` that fires when the close really
    did edit the book and nothing reached the index. This test requires that
    pairing rather than banning half of it.
    """
    offenders = []
    for f in ALL_WF:
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        for job, spec in (doc.get("jobs") or {}).items():
            for step in (spec.get("steps") or []):
                body = str(step.get("run", "") or "")
                swallowed = [
                    line for _, line in _code(body)
                    if _git_add_paths(line) is not None and "|| true" in line
                ]
                if swallowed and "assert_staged.sh" not in body:
                    offenders.append(
                        f"{f.name}:{job}:{step.get('name', '?')}: "
                        + "; ".join(swallowed))
    assert not offenders, (
        "a git add whose failure is swallowed needs a must-change gate in the "
        "same step, or an empty index is indistinguishable from a clean "
        "no-op:\n  " + "\n  ".join(offenders)
    )


@pytest.mark.parametrize("wf,job", [("confluence.yml", "confluence"),
                                    ("phasemap.yml", "phasemap")])
def test_the_repaired_workflows_stage_one_path_at_a_time(wf, job):
    """Positive form: they loop, and they SAY when a path is absent."""
    body = "\n".join(
        str(s.get("run", "")) for s in _load(wf)["jobs"][job]["steps"])
    assert "for p in $PATHS; do" in body
    assert 'git add -- "$p"' in body
    assert "::warning::" in body, (
        "a path that is not there must be announced — silence is what made "
        "the original bug survive"
    )


def test_confluence_gates_on_unstaged_rather_than_on_changed():
    """The invariant had to be INVERTED here, and that is the interesting part.

    A night with no new alignment legitimately stages nothing, so the house
    `assert_staged` (must-change) would fail most runs and get deleted. The
    question that IS always answerable: after the per-path adds, anything still
    showing an unstaged diff in those paths is a staging bug by construction.
    Silent on a quiet night, loud on a real one.
    """
    body = "\n".join(
        str(s.get("run", "")) for s in _load("confluence.yml")["jobs"]["confluence"]["steps"])
    assert "if ! git diff --quiet -- $PATHS; then" in body
    assert "::error::" in body
    assert not [l for _, l in _code(body) if "assert_staged.sh" in l], (
        "a must-change gate here fails on every quiet night, which is the "
        "normal case for this workflow"
    )


def test_confluence_wakes_when_the_phasemap_nightly_completes():
    """2026-10-05 audit: the 08:45 cron alone ran BEFORE phasemap.yml's commit
    on 12 of 15 nights (both crons fire hours late, squeezing the 15-min gap
    to 3-6 min while phasemap takes 6-14), so it read the previous night's
    files and the alignments waited for the next scan.yml. workflow_run on the
    nightly's completion fixes the ORDER; the cron stays as the backstop.

    workflow_run matches the other workflow's `name:` - a typo or a rename is
    a trigger that silently never fires, hence the lookup against the tree."""
    doc = _load("confluence.yml")
    on = doc.get("on") or doc[True]
    wr = on["workflow_run"]
    assert wr["types"] == ["completed"], (
        "completed, not success: phasemap's gate commits whatever staged and "
        "THEN goes red, so a failed run can still carry fresh data")
    assert "branches" not in wr, (
        "phasemap pushes to main from any branch, and this run reads main")
    names = {_load(f.name).get("name"): f.name for f in ALL_WF}
    assert [names.get(w) for w in wr["workflows"]] == ["phasemap.yml"]
    assert [c["cron"] for c in on["schedule"]] == ["45 8 * * *"], (
        "the cron is the backstop for a dropped workflow_run event")
    assert "workflow_dispatch" in on


def test_a_workflow_run_confluence_reads_main_not_the_nightlys_start_commit():
    """Under workflow_run GitHub sets github.ref to the DEFAULT branch, so the
    `${{ github.ref }}` checkout reads main's tip once the run holds the scan
    mutex - exactly as under schedule. The tempting 'precise' edit, checking
    out github.event.workflow_run.head_sha, would read the commit phasemap
    STARTED from: before the data it just pushed, and (in the push loop)
    replayed over newer confluence state. Pinned so nobody makes it."""
    steps = _load("confluence.yml")["jobs"]["confluence"]["steps"]
    cos = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout")]
    assert cos and all((s.get("with") or {}).get("ref") in ("main", "${{ github.ref }}")
                       for s in cos)
    code = "\n".join(l for _, l in _code(_text("confluence.yml")))
    assert "github.event.workflow_run" not in code


def _close_commit_body() -> str:
    return _step(_load("close_position.yml"), "close", "Commit updated journal")["run"]


def test_a_bot_close_that_stages_nothing_is_a_failure_not_a_no_op():
    """The highest-stakes instance of the whole family, and it read as green.

    `Nothing to commit (position not found or already closed).` + `exit 0` was
    describing, for journal_type=bot, a state that cannot occur: the close step
    above exits non-zero when no open position matches, and the default shell
    is `bash -e`, so reaching the commit step at all means the book WAS edited.
    An empty index there is a staging bug wearing the no-op's message — in the
    workflow whose input is a deliberate human act on the only track record,
    and whose loss is the hardest in the repo to notice.
    """
    body = _close_commit_body()
    assert "assert_staged.sh" in body
    lines = [l for _, l in _code(body)]
    gate = next(i for i, l in enumerate(lines) if "assert_staged.sh" in l)
    quiet = next(i for i, l in enumerate(lines) if "git diff --cached --quiet" in l)
    assert gate < quiet, (
        "the must-change gate has to run BEFORE the quiet check, or the "
        "`exit 0` it exists to prevent has already happened"
    )


def test_the_bot_close_gate_names_the_canonical_files_not_the_derived_ones():
    """The combined book is `_write_combined()` OUTPUT, so it proves nothing.

    A gate that accepted the derived pair would pass on a run that regenerated
    a view while the per-market file the close actually edited failed to stage.
    `assert_staged` is any-of semantics, so listing the derived twin alongside
    would be enough to satisfy it on its own.
    """
    body = _close_commit_body()
    gate = next(l for _, l in _code(body) if "assert_staged.sh" in l)
    tail = body[body.index(gate):body.index("if git diff --cached --quiet")]
    for market in ("asx", "nasdaq", "crypto"):
        assert f"journal/vivek_bot_book.{market}.json" in tail
    assert "public/data/vivek_bot_book.json" not in tail, (
        "the public twin is a derived view; staging it says nothing about "
        "whether the close reached the canonical book"
    )


def test_the_swing_and_scalp_paths_stay_a_green_no_op():
    """The asymmetry is deliberate and is the reason the gate is conditional.

    `journal.py --close-manual` prints "no open X found - nothing changed" and
    returns 0, so for swing/scalp an empty index really is the honest no-op the
    message describes. Blanket-applying the bot gate would turn a legitimate
    outcome red on the legacy pages; a test that only checked "there is a gate"
    would not notice.
    """
    body = _close_commit_body()
    lines = [l for _, l in _code(body)]
    gate = next(i for i, l in enumerate(lines) if "assert_staged.sh" in l)
    guard = next(i for i, l in enumerate(lines)
                 if '[ "$JOURNAL_TYPE" = "bot" ]' in l)
    assert guard < gate, "the assert must sit INSIDE the journal_type=bot branch"
    assert gate - guard <= 3, (
        "the gate drifted out of the branch it was meant to be inside"
    )
    assert 'echo "Nothing to commit' in body and "exit 0" in body


# --------------------------------------------------------------------------
# #54 — the Specs discriminator
# --------------------------------------------------------------------------

def test_the_specs_step_records_its_outcome_as_an_output():
    """Tolerated, but no longer silent — and the outcome has to be READABLE.

    Specs is a confluence LENS: confluence_alert reads {market}_spec.json with
    no freshness check, so a frozen file keeps voting and a "triple-lens
    agreement" @here ping can be two live lenses plus a week-old Specs row.
    The tolerance stays; what changed is that the result travels.
    """
    step = _step(_load("phasemap.yml"), "phasemap", "Run Specs scan")
    assert step.get("id") == "specs"
    assert "continue-on-error" not in step, (
        "continue-on-error makes the else-branch unreachable under the default "
        "`bash -e` — the failure message would never run"
    )
    run = step["run"]
    assert 'echo "ok=true" >> "$GITHUB_OUTPUT"' in run
    assert 'echo "ok=false" >> "$GITHUB_OUTPUT"' in run
    assert "::warning::" in run


def test_the_spec_must_change_gate_is_gated_on_the_specs_outcome():
    """Asserting the spec files unconditionally would REVERSE the tolerance.

    A throttled Yahoo fetch would become a red nightly, i.e. the decision not
    to fail the PhaseMap publish over the third lens, undone by the back door.
    Gated, the assert catches the case tolerance never covered: Specs exited 0
    and still wrote nothing.
    """
    step = _step(_load("phasemap.yml"), "phasemap", "Commit & push fresh data")
    assert step.get("env", {}).get("SPECS_OK") == "${{ steps.specs.outputs.ok }}", (
        "without this wiring $SPECS_OK is the empty string and the gate below "
        "never fires — the fix would be present and inert"
    )
    run = step["run"]
    assert '[ "$SPECS_OK" = "true" ]' in run
    for label in ("specs asx",):      # NASDAQ Specs was dropped 2026-12-22
        assert f'assert_staged.sh "{label}"' in run
    # The gate must sit INSIDE the schedule branch and INSIDE the SPECS_OK
    # branch. Cheapest structural proof: the SPECS_OK test appears before the
    # first spec assert, and the schedule test before that.
    assert (run.index('= "schedule"')
            < run.index('[ "$SPECS_OK" = "true" ]')
            < run.index('assert_staged.sh "specs asx"'))


def test_a_failed_specs_run_still_says_what_it_costs():
    """The skip branch must not be a bare `else: :`.

    A skipped gate that says nothing is indistinguishable from a gate that
    passed, which is the whole failure mode being repaired.
    """
    run = _step(_load("phasemap.yml"), "phasemap", "Commit & push fresh data")["run"]
    tail = run[run.index('[ "$SPECS_OK" = "true" ]'):]
    assert "::warning::" in tail
    assert "freshness" in tail.lower()


# (#55 — the backfill merge's postcondition tests — left with
#  scripts/backfill_sector_history.py and backfill_history.yml on 2026-09-20,
#  when HORIZON was removed entirely.)

# --------------------------------------------------------------------------
# #56 — least privilege, and the pin rule that actually matters
# --------------------------------------------------------------------------

@pytest.mark.parametrize("wf", [f.name for f in ALL_WF])
def test_every_workflow_declares_its_permissions(wf):
    """An absent block means "whatever the repo default is", which is a setting
    nobody reads and which grants WRITE on repos created before the read-only
    default. test.yml — widest trigger surface in the repo, runs on every push
    and every PR — was the one without it."""
    assert "permissions" in _load(wf), (
        f"{wf} inherits the repository default token scope; declare it"
    )


def test_the_test_workflow_cannot_push():
    doc = _load("test.yml")
    assert doc["permissions"] == {"contents": "read"}


def test_the_scan_gate_job_does_not_inherit_write():
    """The workflow needs write for the SCAN job. The gate reads a sparse
    checkout and writes only $GITHUB_OUTPUT — and it runs on every scheduled
    fire, so it is the most frequently executed job here. crypto_bot.yml's
    gate reads one public web address and needs no token at all."""
    doc = _load("scan.yml")
    assert doc["permissions"] == {"contents": "write"}, (
        "the scan job commits; this is expected to stay write"
    )
    assert doc["jobs"]["gate"]["permissions"] == {"contents": "read"}
    assert _load("crypto_bot.yml")["jobs"]["gate"]["permissions"] == {}


def _uses():
    out = []
    for f in ALL_WF:
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            m = re.search(r"uses:\s*(\S+)", line)
            if m and not m.group(1).startswith("./"):
                out.append((f.name, i, m.group(1)))
    return out


def test_third_party_actions_must_be_pinned_to_a_commit_sha():
    """The supply-chain rule, aimed at the case that has actually happened.

    A mutable tag on a THIRD-party action is the tj-actions class of incident:
    one maintainer credential repoints v4, and every job running it hands over
    the secrets in its env — here that is DISCORD_WEBHOOK_URL, BYBIT_*,
    TELEGRAM_*, GBS_SMTP_* and GH_DISPATCH_TOKEN.

    `actions/*` is deliberately exempt and it is not laziness: those tags are
    moved by GitHub itself, in the same trust domain as the runner and the
    token service, so a compromise deep enough to repoint them already owns
    the environment a SHA pin was meant to protect. The cost is not symmetric
    either — a frozen SHA on a first-party action stops receiving patch fixes
    and this repo has no Dependabot to bump it.

    So the gate is on the boundary that matters: the first non-actions/* entry
    added to this repo has to arrive SHA-pinned.
    """
    bad = [f"{f}:{i}: {u}" for f, i, u in _uses()
           if not u.startswith("actions/")
           and not re.search(r"@[0-9a-f]{40}$", u)]
    assert not bad, (
        "third-party actions must be pinned to a full commit SHA "
        "(uses: owner/repo@<40-hex>  # vX.Y.Z):\n  " + "\n  ".join(bad)
    )


def test_no_action_floats_on_a_branch():
    """`@main` / `@master` is a mutable tag with no version at all — it is not
    a pin in any sense, and it applies to first-party actions too."""
    bad = [f"{f}:{i}: {u}" for f, i, u in _uses()
           if u.rsplit("@", 1)[-1] in ("main", "master", "latest")]
    assert not bad, "\n  ".join(bad)


def test_the_first_party_actions_are_the_five_we_reviewed():
    """A tripwire, not a style rule.

    The exemption above is an argument about `actions/*` specifically. If the
    set ever grows, the new entry should be looked at rather than inherit an
    exemption reasoned about five others.
    """
    seen = {u.split("@")[0] for _, _, u in _uses() if u.startswith("actions/")}
    # actions/download-artifact joined on 2026-11-03 (NEXT100 #14): the
    # decision replay's commit-summary job reads the replay's own small
    # artifact with it. Same publisher and trust domain as upload-artifact,
    # reviewed under the argument above.
    # actions/cache/restore and actions/cache/save are the two halves of
    # actions/cache, the same repository at the same tag (crypto_bot.yml only
    # reads the watchdog's memory; best_buys.yml saves its prices before a
    # step that may end the run red).
    assert seen == set(FIRST_NODE24_MAJOR), sorted(seen)


# The first major of each that runs on Node 24.
FIRST_NODE24_MAJOR = {
    "actions/checkout": 5, "actions/setup-python": 6, "actions/setup-node": 5,
    "actions/cache": 5, "actions/cache/restore": 5, "actions/cache/save": 5,
    "actions/upload-artifact": 6, "actions/download-artifact": 7,
}


def test_no_action_still_runs_on_node_20():
    """GitHub has retired Node 20: an action built for it is forced onto Node
    24 and prints a deprecation warning on every run, until the day it stops
    working. The two artifact actions did (upload v5, download v5) until
    2026-12-21."""
    old = [f"{f}:{i}: {u}" for f, i, u in _uses() if u.startswith("actions/")
           and int(re.search(r"@v(\d+)", u).group(1)) < FIRST_NODE24_MAJOR[u.split("@")[0]]]
    assert not old, "\n  ".join(old)


# --------------------------------------------------------------------------
# 2026-07-28 incident - the skip marker, EXERCISED rather than pattern-matched
# --------------------------------------------------------------------------
# This is principle 2 of the header ("a tolerated step needs a DISCRIMINATOR")
# applied to the case that actually shipped a failure email. `run.py` has one
# path where a market publishes nothing and exits 0 on purpose: the download
# came back fully empty AND the frame cache had nothing to fall back on, so it
# keeps yesterday's JSON rather than clobbering it. That is a reported decision,
# not a fault. `scan.yml`'s per-market `assert_staged` could not see the
# decision - "no staged diff" is byte-identical to the 2026-07-20 silent-staging
# bug - so an upstream outage failed the whole cycle.
#
# The fix is a marker file, and a marker file is exactly the kind of thing that
# rots quietly: rename it on one side, and the gate silently goes back to
# failing on outages (or, far worse, silently stops gating at all). So these
# tests EXTRACT the gate's shell out of the YAML and RUN it against a stub
# `assert_staged` - the same "verify in a scratch repo, don't infer" standard
# the rest of this file was written to.


def _scan_commit_body() -> str:
    return str(_step(_load("scan.yml"), "scan", "Commit & push fresh data")["run"])


def _gate_block() -> str:
    """The staging gate only: from the marker read to the end of its if/else.

    Sliced rather than copied, so the thing under test is the shipping YAML and
    an edit to it cannot leave these tests passing against a stale duplicate.
    """
    lines = _scan_commit_body().splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip() == 'SKIPPED=""')
    manual = next(i for i, l in enumerate(lines) if "scan output (manual)" in l)
    end = next(i for i in range(manual, len(lines)) if lines[i].strip() == "fi")
    return "\n".join(lines[start:end + 1])


def _run_gate(tmp_path, *, skipped=(), staged_ok=False,
              market="asx nasdaq crypto", mk="asx nasdaq crypto", event="schedule",
              reason=""):
    """Run the real gate shell with a stubbed assert_staged. Returns (rc, out).

    `staged_ok` is what the stub reports for EVERY path, which is the only two
    states that matter here: a run where everything landed, and a run where
    nothing did. The gate's whole job is deciding whether the second one is a
    bug or a reported outage, and the marker is the only input it has.
    """
    (tmp_path / "scripts").mkdir(parents=True, exist_ok=True)
    stub = tmp_path / "scripts" / "assert_staged.sh"
    stub.write_text(
        '#!/usr/bin/env bash\necho "ASSERT-CALLED: $1"\nexit %d\n'
        % (0 if staged_ok else 1),
        encoding="utf-8",
    )
    if skipped:
        (tmp_path / config.SCAN_SKIP_MARKER).write_text(
            "".join(f"{m}\n" for m in skipped), encoding="ascii")
    script = tmp_path / "gate.sh"
    script.write_text(
        f'GITHUB_EVENT_NAME="{event}"\nREASON="{reason}"\nM="{market}"\nMK="{mk}"\n'
        + _gate_block(),
        encoding="utf-8",
    )
    # `bash -e` is what GitHub Actions runs `run:` blocks under (default shell
    # is `bash -e {0}`; pipefail is NOT set). Testing under anything else would
    # test a gate that does not exist.
    p = subprocess.run(["bash", "-e", str(script)], cwd=tmp_path,
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def test_the_gate_still_fails_a_run_that_staged_nothing_and_claimed_nothing(tmp_path):
    """The 2026-07-20 bug, unchanged. If this ever goes green the fix has eaten
    the gate it was meant to narrow, which is the failure mode that matters
    more than the one being fixed."""
    rc, out = _run_gate(tmp_path, staged_ok=False)
    assert rc != 0, out
    assert "ASSERT-CALLED: scan output [asx]" in out


def test_a_market_that_deliberately_published_nothing_does_not_fail_the_cycle(tmp_path):
    """The incident itself: every market's source blocked, nothing staged,
    nothing wrong. run.py already exited 0; the gate now agrees."""
    rc, out = _run_gate(tmp_path, skipped=("asx", "nasdaq", "crypto"), staged_ok=False)
    assert rc == 0, out
    assert "ASSERT-CALLED" not in out, (
        "a market named in the marker must not be asserted at all:\n" + out)
    assert "UNCHANGED from the previous run" in out


def test_a_skip_excuses_only_the_market_that_skipped(tmp_path):
    """The narrowing that makes this a discriminator and not just tolerance.

    ASX blocked does not buy NASDAQ an excuse - and NASDAQ silently staging
    nothing is precisely the bug the gate exists for, so it must still be red
    on the same run where ASX is forgiven.
    """
    rc, out = _run_gate(tmp_path, skipped=("asx",), staged_ok=False)
    assert rc != 0, out
    assert "ASSERT-CALLED: scan output [nasdaq]" in out
    assert "ASSERT-CALLED: scan output [asx]" not in out


def test_only_an_all_skipped_cycle_relaxes_the_combined_books(tmp_path):
    """`_write_combined()` re-stamps the books whenever ANY market's bot layer
    runs, so a partial skip leaves the markets that DID scan obliged to move
    them. Only a cycle where every market skipped leaves them legitimately
    untouched. Crypto is the sharp case: its own asserts are tolerated, so if
    the all-skipped test were written as "no hard failure" it would pass here
    too and the combined-book gate would be gone on every crypto-blocked run.
    """
    rc, out = _run_gate(tmp_path, skipped=("asx", "nasdaq"), staged_ok=False)
    assert rc != 0, out
    assert "ASSERT-CALLED: combined book (journal)" in out


@pytest.mark.parametrize("market,hard", [("crypto", True), ("nasdaq crypto", False),
                                         ("asx nasdaq crypto", False)])
def test_crypto_is_best_effort_beside_a_stock_market_and_gating_alone(tmp_path, market, hard):
    """The same rule as the scan step's exit code. Keyed on `all` until
    2026-10-05, when the gate stopped emitting `all` -- which made the
    exemption unreachable and a flaky crypto leg discard a fail-open run's
    ASX and NASDAQ output."""
    stub = tmp_path / "scripts" / "assert_staged.sh"
    stub.parent.mkdir(parents=True)
    stub.write_text('#!/usr/bin/env bash\necho "ASSERT-CALLED: $1"\n'
                    'case "$1" in *crypto*) exit 1 ;; esac\nexit 0\n', encoding="utf-8")
    script = tmp_path / "gate.sh"
    script.write_text(f'GITHUB_EVENT_NAME="schedule"\nM="{market}"\nMK="{market}"\n'
                      + _gate_block(), encoding="utf-8")
    p = subprocess.run(["bash", "-e", str(script)], cwd=tmp_path, capture_output=True, text=True)
    assert "ASSERT-CALLED: scan output [crypto]" in p.stdout, p.stdout + p.stderr
    assert (p.returncode != 0) is hard, p.stdout + p.stderr


def test_a_normal_run_is_untouched_by_any_of_this(tmp_path):
    rc, out = _run_gate(tmp_path, staged_ok=True)
    assert rc == 0, out
    for label in ("scan output [asx]", "bot book [nasdaq]",
                  "combined book (journal)", "combined book (public twin)"):
        assert f"ASSERT-CALLED: {label}" in out


@pytest.mark.parametrize("event,reason,hard", [
    ("schedule", "", True),
    ("workflow_dispatch", "heartbeat", True),
    ("workflow_dispatch", "manual", False),     # the SCAN button, a person
    ("workflow_dispatch", "", False),
])
def test_a_heartbeat_scan_is_gated_like_a_scheduled_one(tmp_path, event, reason, hard):
    """NEXT100 #77. cron-job.org's heartbeat arrives as a workflow_dispatch, so
    it took the by-hand branch, which only warns - and it starts nearly every
    production scan (92 of the 100 runs to 21 Dec 2026). A heal that lost a
    market's book stayed green."""
    rc, out = _run_gate(tmp_path, staged_ok=False, market="crypto", mk="crypto",
                        event=event, reason=reason)
    assert (rc != 0) is hard, out
    assert ("ASSERT-CALLED: bot book [crypto]" in out or
            "ASSERT-CALLED: scan output [crypto]" in out) is hard, out
    assert ("::warning::book not staged (manual run" in out) is not hard, out
    env = _step(_load("scan.yml"), "scan", "Commit & push fresh data").get("env") or {}
    assert env.get("REASON") == "${{ github.event.inputs.reason }}", (
        "without this wiring $REASON is always empty and a heartbeat only warns")


def test_a_heartbeat_scan_of_a_blocked_market_stays_green(tmp_path):
    """The marker excuses a heal exactly as it excuses a cron."""
    rc, out = _run_gate(tmp_path, skipped=("crypto",), staged_ok=False, market="crypto",
                        mk="crypto", event="workflow_dispatch", reason="heartbeat")
    assert rc == 0, out
    assert "ASSERT-CALLED" not in out, out


def test_the_workflow_reads_the_exact_path_the_scanner_writes():
    """Two files, one filename, no import between them - the classic way a
    marker-file contract dies silently. Renaming it in config.py without
    touching scan.yml sends the gate back to failing on outages."""
    body = _scan_commit_body()
    assert config.SCAN_SKIP_MARKER in body, (
        f"scan.yml must read {config.SCAN_SKIP_MARKER!r} "
        "(scanner/config.py SCAN_SKIP_MARKER)")
    src = (ROOT / "scanner" / "run.py").read_text(encoding="utf-8")
    assert "config.SCAN_SKIP_MARKER" in src, (
        "run.py must write the marker via config, not a second literal")


def test_the_scanner_records_the_skip_on_the_path_that_takes_it():
    """The other half of the contract. If run.py stops writing the marker the
    gate is not wrong, it is just uninformed - and the symptom is identical to
    the incident, so it would be re-diagnosed from scratch."""
    src = (ROOT / "scanner" / "run.py").read_text(encoding="utf-8").splitlines()
    guard = next(i for i, l in enumerate(src) if l.strip() == "if not deep_frames:")
    stop = next(i for i in range(guard, len(src)) if src[i].strip() == "continue")
    assert any("_record_skip(market_key)" in l for l in src[guard:stop]), (
        "the deliberate no-data skip must record itself BEFORE it continues, "
        "or scan.yml cannot tell it apart from a staging bug")


def test_the_skip_marker_is_never_committed():
    """It describes ONE run. Committed, an outage on Monday would silence
    Tuesday's gate - a marker file that survives its run is worse than none."""
    # Ask git, not the file. The first version of this read .gitignore and
    # substring-matched, which passed against a COMMENTED-OUT rule - the exact
    # mutation it was written to catch. git is the only thing whose opinion on
    # what is ignored actually counts.
    p = subprocess.run(["git", "check-ignore", "-q", config.SCAN_SKIP_MARKER],
                       cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, (
        f"{config.SCAN_SKIP_MARKER} is not gitignored (git check-ignore "
        f"rc={p.returncode}); one run's outage would silence the next run's gate"
    )
    staged = [l for _, l in _code(_scan_commit_body())
              if l.startswith("SHARED=") or l.startswith("PATHS=")]
    assert staged, "staging scope moved; re-point this test"
    assert not [l for l in staged if config.SCAN_SKIP_MARKER in l]


@needs_shell
@pytest.mark.parametrize("wf, job", [("scan.yml", "scan"), ("crypto_bot.yml", "crypto")])
def test_every_scan_saves_the_bot_rules(tmp_path, wf, job):
    """public/data/bot_rules.json is where the site and the watchdog read the bot's
    rules and state. The staging loop drops a path git refuses without a word and
    no gate asks for this one, so losing it from the list would freeze the file
    under green runs. The step's own lines as far as the staging, with a git that
    only says what it was asked to add."""
    staging, then, _ = _step(_load(wf), job, "Commit & push")["run"].partition("git diff --cached --stat")
    assert then, "the staging moved; re-point this test"
    p = subprocess.run(["bash", "-e"], input='git() { if [ "$1" = add ]; then echo "ADD ${@: -1}"; fi; }\n' + staging,
                       cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    assert "ADD public/data/bot_rules.json" in p.stdout.splitlines(), p.stdout


# --------------------------------------------------------------------------
# crypto_bot.yml's own save (2026-12-22), run whole in a scratch repo
# --------------------------------------------------------------------------
#
# Its gate asserted the combined book alone, a file derived from the others, and
# knew nothing of the marker above: a run that had lost the crypto scan would have
# gone green, and a blocked run red, with its count thrown away.

CRYPTO_SCAN = "public/data/crypto_vivek.json"
CRYPTO_BOOK = "journal/vivek_bot_book.crypto.json"
COMBINED = "journal/vivek_bot_book.json"
MUST_SAVE = (CRYPTO_SCAN, CRYPTO_BOOK, COMBINED)
DRY_COUNT = "data/scan_health.json"


def _crypto_save(tmp_path, changed, *, skipped="", event="schedule"):
    """The shipped commit step after a run that rewrote only `changed`:
    (exit code, output, the files that reached main)."""
    w = World(tmp_path)
    w.stub("python", "exit 0\n")            # the combined book's rebuild, before the push
    w.write(w.runner, {p: "last run" for p in (*MUST_SAVE, DRY_COUNT)})
    w.git(w.runner, "add", "-A")
    w.git(w.runner, "commit", "-qm", "last run")
    w.git(w.runner, "push", "-q", "origin", "HEAD:main")
    w.write(w.runner, {p: "this run" for p in changed})
    if skipped:
        w.write(w.runner, {config.SCAN_SKIP_MARKER: skipped,
                           ".git/info/exclude": config.SCAN_SKIP_MARKER})   # as .gitignore does
    rc, out = w.sh(_step(_load("crypto_bot.yml"), "crypto", "Commit & push")["run"],
                   GITHUB_EVENT_NAME=event)
    return rc, out, [p for p in (*MUST_SAVE, DRY_COUNT) if w.on_main(p) == "this run"]


@needs_shell
def test_a_crypto_run_that_wrote_everything_is_saved_without_a_word(tmp_path):
    rc, out, saved = _crypto_save(tmp_path, MUST_SAVE)
    assert (rc, saved) == (0, list(MUST_SAVE)) and "::" not in out, out


@needs_shell
@pytest.mark.parametrize("lost", MUST_SAVE)
def test_a_crypto_run_that_lost_a_file_it_must_write_is_red(tmp_path, lost):
    """Each on its own: the other two moving is no proof that this one did."""
    rc, out, saved = _crypto_save(tmp_path, [p for p in MUST_SAVE if p != lost])
    assert rc != 0 and saved == [], out
    assert f"none of [{lost}] has staged changes" in out, out


@needs_shell
@pytest.mark.parametrize("skipped, event, says", [
    ("crypto\n", "schedule", "UNCHANGED from the previous run"),
    ("crypto\n", "workflow_dispatch", "UNCHANGED from the previous run"),
    ("", "workflow_dispatch", "book not staged (manual run"),
    ("", "schedule", None),                 # nothing said why: the staging bug
    ("nasdaq\n", "schedule", None),         # another market's excuse is not crypto's
])
def test_a_blocked_crypto_run_is_said_and_its_count_still_lands(tmp_path, skipped, event, says):
    """Every price source blocked and nothing cached: run.py publishes nothing on
    purpose, names crypto in the marker, counts the run and exits 0. scan.yml has
    treated that as a note since 28 Jul; here it would have been a red run that
    threw the count away."""
    rc, out, saved = _crypto_save(tmp_path, [DRY_COUNT], skipped=skipped, event=event)
    assert (rc == 0, saved) == ((True, [DRY_COUNT]) if says else (False, [])), out
    assert ("::warning::" in out and says in out) if says else "ASSERT-STAGED FAILED" in out, out


# (The stop_watcher.yml verdict suite lived here — the curl-exit-code guard,
#  the 401/500/502 fatal cases, the 503 green branch, the 4-tick loop and the
#  piggyback ticks. stop_watcher.yml and /api/tick were removed 2026-09-21 with
#  the manual journal they served; nothing is left to pin.)

def test_the_phasemap_gate_collects_failures_instead_of_discarding_siblings():
    """2026-08-29, phasemap run #63: Yahoo starved crypto so its latest.json
    came out byte-unchanged, the crypto assert_staged exited the commit step
    under bash -e BEFORE the commit ran, and ASX's + NASDAQ's freshly staged
    snapshots were discarded with it — one starved market threw away two
    healthy ones (the turtle.yml 2026-08-21 blast-radius class). The gate now
    COLLECTS failures and the step exits with the verdict at the END, after
    the commit/push of whatever did stage. Three properties, all load-bearing:
    every scheduled assert is `|| GATE_FAILED=1` (an unguarded one re-aborts
    the step), the verdict variable is initialised, and every success exit
    carries it (an `exit 0` there un-reds the alarm entirely)."""
    body = _load("phasemap.yml")["jobs"]["phasemap"]["steps"][-1]["run"]
    assert "GATE_FAILED=0" in body, "the verdict variable lost its initialisation"
    # Every assert in the step, joined with its `\` continuation line, must be
    # guarded: `|| GATE_FAILED=1` (scheduled) or `|| echo "::warning::` (by
    # hand). (The old slice `body[index('= "schedule"'):index("else")]` was
    # EMPTY — the first "else" sits in the staging loop above the schedule
    # test — so this assertion had been vacuous. REFINE200 #198.)
    lines = body.splitlines()
    asserts = [(l + (lines[i + 1] if l.rstrip().endswith("\\") else ""))
               for i, l in enumerate(lines)
               if "assert_staged.sh" in l and not l.strip().startswith("#")]
    assert len(asserts) >= 4, "the must-change asserts went missing"
    unguarded = [a.strip() for a in asserts
                 if "|| GATE_FAILED=1" not in a and '|| echo "::warning::' not in a]
    assert not unguarded, (
        "these scheduled asserts abort the step before the commit again, "
        f"re-opening the run-#63 discard: {unguarded}")
    at = body.index('echo "No data changes to commit."')
    assert 'exit "$GATE_FAILED"' in body[at:at + 120], (
        "the exit for an empty index no longer carries the gate verdict")
    # push_paths.sh ends 0 both when it pushed and when main already had the
    # files, so the verdict has to be the step's last word after it. The whole
    # step is run in tests/test_phasemap_workflow.py.
    code = [l for _, l in _code(body)]
    push = next(i for i, l in enumerate(code) if l.startswith("bash scripts/push_paths.sh "))
    assert code[-1] == 'exit "$GATE_FAILED"' and code[push + 1:].count("fi") == 1, (
        "a successful push must still redden the run when a gate tripped")
    assert "exit 0" not in code


def test_the_daily_writers_carry_scheduler_drop_backstops():
    """2026-08-26: GitHub's scheduler dropped the 21:35 backup and 22:20 edge
    crons ENTIRELY — no run of any conclusion — while delaying evidence_brief
    3h; third documented drop of this class (2026-07-24, 2026-07-30). Each
    daily writer now carries a second cron ~2h later behind a freshness gate,
    so a healthy scheduler costs zero extra runs and a ghosted cron heals the
    same night instead of leaving a silent day-sized hole."""
    ar = (WF / "alert_returns.yml").read_text(encoding="utf-8")
    assert '"50 23 * * *"' in ar, "alert_returns lost its backstop cron"
    assert "Backstop freshness gate" in ar
    # 2026-10-05: the gate keys on a pass that LANDED ON MAIN (the ledgers'
    # updated_at), never on "a scheduled run succeeded" - a backstop skip-run
    # is one of those too - and on the 22:00 UTC slot, never the UTC calendar
    # date the late-landing previous slot shares. A failed 22:20 pushes
    # nothing, so it still leaves the backstop due. Executed in
    # tests/test_alert_returns.py.
    gate = _step(_load("alert_returns.yml"), "returns", "Backstop freshness gate")["run"]
    assert 'git show "origin/main:$p"' in gate and "updated_at" in gate
    assert "(NOW - 22 * 3600) % 86400" in gate, "the gate lost its 22:00 UTC slot anchor"
    assert "date -u +%Y-%m-%d" not in gate and "status=success" not in gate
    bb = (WF / "backup_book.yml").read_text(encoding="utf-8")
    assert '"35 23 * * *"' in bb, "backup_book lost its backstop cron"
    assert "Backstop freshness gate" in bb
    # The local snapshot-exists check is the gate; without it the backstop
    # doubles every night's snapshot. It keys on the 21:00Z SLOT, not the UTC
    # date (2026-10-05: both crons land after midnight, so a date match read
    # the previous cycle's snapshot) - executed against a faked clock in
    # tests/test_backup_completeness.py.
    assert "SLOT_H=21" in bb and "ls backups" in bb
    assert "date -u +%Y-%m-%d)T" not in bb, (
        "the UTC calendar-date match is back; see test_backup_completeness")
